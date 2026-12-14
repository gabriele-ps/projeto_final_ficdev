"""Portas de persistência do domínio (``Protocol``) e implementação em memória.

O domínio fala só com estas interfaces; a máquina de estados abre uma
:class:`UnidadeDeTrabalho`, lê e grava pelos repositórios dela e chama ``commit()`` uma vez.
Sem ``commit()`` (ou com exceção) nada é gravado: histórico, auditoria e situação andam juntos.

A implementação **em memória** serve aos testes unitários e à demonstração. Ela imita o que o
Postgres fará: verificação otimista por ``versao`` (``UPDATE ... WHERE versao = :esperada``) e
cadeia de auditoria sem bifurcação (no Postgres, *advisory lock* ao anexar em ``audit.evento``).

A implementação Postgres fica em :mod:`seplag_ia.dominio.repositorios_postgres`
(``app.solicitacao.versao``, ``app.historico_situacao``, ``app.transicao_permitida`` e
``audit.evento``). Nas duas, ``atualizar_situacao`` também confere a tabela de transições, como o
*trigger* do banco: a recusa é ``TransicaoInvalida`` (409).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, replace
from datetime import datetime
from types import TracebackType
from typing import Protocol, Self
from uuid import UUID

from seplag_ia.core.erros import Conflito, NaoEncontrado, TransicaoInvalida
from seplag_ia.dominio.auditoria import HASH_GENESIS, EventoAuditoria, calcular_hash, json_canonico
from seplag_ia.dominio.estados import SituacaoSolicitacao, transicao_solicitacao

MSG_VERSAO_DESATUALIZADA = "A solicitação foi alterada por outra pessoa. Recarregue e tente de novo."


def mensagem_transicao_invalida(atual: SituacaoSolicitacao, para: SituacaoSolicitacao) -> str:
    """Texto do 409 quando ``atual → para`` não é permitida (domínio e *trigger* do banco)."""
    return f'A solicitação está em "{atual.value}" e não pode ir para "{para.value}".'


@dataclass(frozen=True, slots=True)
class Solicitacao:
    """Recorte de ``app.solicitacao`` de que a máquina de estados precisa.

    ``versao`` sobe 1 a cada mudança de situação (concorrência otimista).
    """

    id: UUID
    usuario_id: UUID
    situacao: SituacaoSolicitacao
    versao: int = 1


@dataclass(frozen=True, slots=True)
class RegistroHistorico:
    """Uma linha de ``app.historico_situacao`` (quem, quando, de onde, para onde e por quê).

    ``motivo`` já vem mascarado; ``ator_id`` é ``None`` quando o ator é o sistema.
    """

    solicitacao_id: UUID
    de: SituacaoSolicitacao
    para: SituacaoSolicitacao
    ator_id: UUID | None
    ator_papel: str
    motivo: str | None
    automatica: bool
    correlation_id: str | None
    ocorrido_em: datetime


class RepositorioSolicitacao(Protocol):
    """Leitura e mudança de situação de solicitações."""

    def obter(self, solicitacao_id: UUID) -> Solicitacao | None:
        """Devolve a solicitação ou ``None`` se não existir."""
        ...

    def atualizar_situacao(
        self, solicitacao_id: UUID, nova: SituacaoSolicitacao, versao_esperada: int
    ) -> Solicitacao:
        """Grava ``nova`` e incrementa ``versao`` se a versão atual for ``versao_esperada``.

        Erros: ``NaoEncontrado`` se não existir; ``TransicaoInvalida`` (409) se a versão mudou ou se
        ``atual → nova`` não está na tabela de transições (no Postgres, recusa do *trigger*).
        """
        ...


class RepositorioHistorico(Protocol):
    """``app.historico_situacao`` (somente inclusão)."""

    def registrar(self, registro: RegistroHistorico) -> None:
        """Inclui um registro."""
        ...

    def listar(self, solicitacao_id: UUID) -> list[RegistroHistorico]:
        """Registros da solicitação, do mais antigo para o mais novo."""
        ...


class RepositorioAuditoria(Protocol):
    """``audit.evento`` (somente inclusão, cadeia de hash)."""

    def ultimo(self) -> EventoAuditoria | None:
        """Último evento da cadeia (``None`` se vazia).

        Postgres: chame ``pg_advisory_xact_lock(<chave fixa da cadeia>)`` **antes** de ler o
        último evento, na mesma transação; senão duas transações leem o mesmo elo e a cadeia
        bifurca. O lock é liberado no commit/rollback.
        """
        ...

    def anexar(self, evento: EventoAuditoria) -> None:
        """Inclui o próximo elo. ``Conflito`` se ele não continuar a cadeia atual.

        Confere sequência, ``hash_anterior`` (``HASH_GENESIS`` no primeiro) e recalcula o
        ``hash`` com :func:`~seplag_ia.dominio.auditoria.calcular_hash`.
        Postgres: guarde o JSON canônico (:func:`~seplag_ia.dominio.auditoria.json_canonico`)
        numa coluna ``text``, **não** ``jsonb``: o ``jsonb`` reordena chaves e normaliza
        números/espaços, e o hash deixaria de ser reprodutível. Use o mesmo advisory lock de
        :meth:`ultimo`.

        A cadeia de auditoria não é versão de recurso do cliente: por isso o erro é ``Conflito``
        e não ``TransicaoInvalida`` (que fica para a versão da solicitação).
        """
        ...

    def listar(self) -> list[EventoAuditoria]:
        """A cadeia inteira em ordem de ``sequencia``."""
        ...


class UnidadeDeTrabalho(Protocol):
    """Transação: tudo o que for gravado pelos repositórios vale só depois de ``commit()``.

    Uso::

        with fabrica_uow() as uow:
            ...
            uow.commit()

    Sair do bloco sem ``commit()``, ou com exceção, desfaz tudo.
    """

    solicitacoes: RepositorioSolicitacao
    historico: RepositorioHistorico
    auditoria: RepositorioAuditoria

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        erro: BaseException | None,
        tb: TracebackType | None,
    ) -> None: ...

    def commit(self) -> None:
        """Torna definitivo o que foi gravado.

        Gravação concorrente da solicitação → ``TransicaoInvalida`` (409, versão desatualizada,
        com ``situacao_atual``); cadeia de auditoria estendida por outra unidade → ``Conflito``.
        """
        ...

    def rollback(self) -> None:
        """Descarta o que foi gravado nesta unidade."""
        ...


# ---------------------------------------------------------------- em memória


class ArmazenamentoEmMemoria:
    """O "banco" em memória, compartilhado pelas unidades de trabalho (seguro entre threads)."""

    def __init__(self) -> None:
        self.solicitacoes: dict[UUID, Solicitacao] = {}
        self.historico: list[RegistroHistorico] = []
        self.eventos: list[EventoAuditoria] = []
        self.trava = threading.Lock()

    def adicionar_solicitacao(self, solicitacao: Solicitacao) -> None:
        """Semeia uma solicitação (a criação com protocolo fica em ``dominio.solicitacoes``)."""
        with self.trava:
            self.solicitacoes[solicitacao.id] = solicitacao

    def unidade_de_trabalho(self) -> UnidadeDeTrabalhoEmMemoria:
        """Fábrica de unidades de trabalho sobre este armazenamento."""
        return UnidadeDeTrabalhoEmMemoria(self)


class _SolicitacoesEmMemoria:
    def __init__(self, dados: dict[UUID, Solicitacao]) -> None:
        self._dados = dados
        self.alteradas: dict[UUID, int] = {}  # id -> versão lida antes da 1ª alteração

    def obter(self, solicitacao_id: UUID) -> Solicitacao | None:
        return self._dados.get(solicitacao_id)

    def atualizar_situacao(
        self, solicitacao_id: UUID, nova: SituacaoSolicitacao, versao_esperada: int
    ) -> Solicitacao:
        atual = self._dados.get(solicitacao_id)
        if atual is None:
            raise NaoEncontrado("Solicitação não encontrada.")
        if atual.versao != versao_esperada:
            raise TransicaoInvalida(MSG_VERSAO_DESATUALIZADA, situacao_atual=atual.situacao.value)
        if transicao_solicitacao(atual.situacao, nova) is None:
            raise TransicaoInvalida(
                mensagem_transicao_invalida(atual.situacao, nova), situacao_atual=atual.situacao.value
            )
        self.alteradas.setdefault(solicitacao_id, atual.versao)
        nova_solicitacao = replace(atual, situacao=nova, versao=atual.versao + 1)
        self._dados[solicitacao_id] = nova_solicitacao
        return nova_solicitacao


class _HistoricoEmMemoria:
    def __init__(self, base: list[RegistroHistorico]) -> None:
        self._base = base
        self.novos: list[RegistroHistorico] = []

    def registrar(self, registro: RegistroHistorico) -> None:
        self.novos.append(registro)

    def listar(self, solicitacao_id: UUID) -> list[RegistroHistorico]:
        return [r for r in (*self._base, *self.novos) if r.solicitacao_id == solicitacao_id]


class _AuditoriaEmMemoria:
    def __init__(self, base: list[EventoAuditoria]) -> None:
        self._base = base
        self.novos: list[EventoAuditoria] = []

    def ultimo(self) -> EventoAuditoria | None:
        if self.novos:
            return self.novos[-1]
        return self._base[-1] if self._base else None

    def anexar(self, evento: EventoAuditoria) -> None:
        ultimo = self.ultimo()
        esperado = 1 if ultimo is None else ultimo.sequencia + 1
        hash_anterior = HASH_GENESIS if ultimo is None else ultimo.hash
        if evento.sequencia != esperado or evento.hash_anterior != hash_anterior:
            raise Conflito("O evento de auditoria não continua a cadeia atual.")
        if calcular_hash(evento.hash_anterior, json_canonico(evento)) != evento.hash:
            raise Conflito("O hash do evento de auditoria não confere com o conteúdo.")
        self.novos.append(evento)

    def listar(self) -> list[EventoAuditoria]:
        return [*self._base, *self.novos]


class UnidadeDeTrabalhoEmMemoria:
    """Unidade de trabalho sobre :class:`ArmazenamentoEmMemoria`.

    Trabalha numa cópia; ``commit()`` confere, sob trava, que nenhuma outra unidade alterou as
    mesmas solicitações (senão ``TransicaoInvalida``, versão desatualizada) nem estendeu a cadeia
    de auditoria no meio tempo (senão ``Conflito``, pois não é versão de recurso)
    e só então aplica tudo de uma vez.
    """

    def __init__(self, armazenamento: ArmazenamentoEmMemoria) -> None:
        self._armazenamento = armazenamento
        self._ativa = False

    def __enter__(self) -> Self:
        with self._armazenamento.trava:
            self._solicitacoes = _SolicitacoesEmMemoria(dict(self._armazenamento.solicitacoes))
            self._historico = _HistoricoEmMemoria(list(self._armazenamento.historico))
            self._auditoria = _AuditoriaEmMemoria(list(self._armazenamento.eventos))
        self.solicitacoes: RepositorioSolicitacao = self._solicitacoes
        self.historico: RepositorioHistorico = self._historico
        self.auditoria: RepositorioAuditoria = self._auditoria
        self._ativa = True
        return self

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        erro: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._ativa:
            self.rollback()

    def commit(self) -> None:
        if not self._ativa:
            raise RuntimeError("unidade de trabalho já encerrada")
        arm = self._armazenamento
        with arm.trava:
            for sid, versao_lida in self._solicitacoes.alteradas.items():
                if arm.solicitacoes[sid].versao != versao_lida:
                    raise TransicaoInvalida(
                        MSG_VERSAO_DESATUALIZADA, situacao_atual=arm.solicitacoes[sid].situacao.value
                    )
            novos_eventos = self._auditoria.novos
            if novos_eventos:
                ultimo_hash = arm.eventos[-1].hash if arm.eventos else None
                if novos_eventos[0].sequencia != len(arm.eventos) + 1 or (
                    ultimo_hash is not None and novos_eventos[0].hash_anterior != ultimo_hash
                ):
                    raise Conflito("A cadeia de auditoria mudou durante a operação. Tente de novo.")
            for sid in self._solicitacoes.alteradas:
                gravada = self._solicitacoes.obter(sid)
                if gravada is None:
                    raise RuntimeError("solicitação alterada sumiu da unidade de trabalho")
                arm.solicitacoes[sid] = gravada
            arm.historico.extend(self._historico.novos)
            arm.eventos.extend(novos_eventos)
        self._ativa = False

    def rollback(self) -> None:
        self._ativa = False
