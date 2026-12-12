"""Serviço de transição de estado da solicitação (§10, RN08, RF12, RNF-SEG-12).

:meth:`MaquinaEstados.transicionar` é o **único** caminho para mudar a situação de uma
solicitação. Numa só unidade de trabalho ele:

1. lê a solicitação e confere a versão esperada (concorrência otimista → ``TransicaoInvalida``);
2. confere que a situação atual é ``de`` e que ``de → para`` está na tabela de
   :mod:`seplag_ia.dominio.estados` (senão ``TransicaoInvalida``, 409, com ``situacao_atual``);
3. confere o ator (sistema, dono da solicitação ou permissão exigida → ``PermissaoNegada``);
4. grava a nova situação, o histórico e o evento de auditoria encadeado;
5. dispara as automáticas encadeadas: ``reprovada → em_correcao`` e, depois de publicar a
   versão aprovada, ``aprovada → respondida``;
6. faz ``commit()``. Qualquer falha antes disso desfaz tudo.

O LLM nunca chama este serviço para aprovar: a aprovação exige a permissão
``minuta:aprovar`` de um humano (CLAUDE.md, regra 5). A segregação de funções (RN10) depende do
último editor da versão da minuta e é verificada pelo serviço de revisão antes de chamar aqui.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from seplag_ia.core.erros import (
    ErroDominio,
    NaoEncontrado,
    PermissaoNegada,
    TransicaoInvalida,
)
from seplag_ia.core.privacidade import mascarar
from seplag_ia.dominio.auditoria import novo_evento
from seplag_ia.dominio.estados import (
    SituacaoSolicitacao,
    TipoAtor,
    Transicao,
    transicao_automatica,
    transicao_solicitacao,
)
from seplag_ia.dominio.permissoes import Permissao
from seplag_ia.dominio.repositorios import RegistroHistorico, Solicitacao, UnidadeDeTrabalho

log = logging.getLogger("seplag_ia.dominio.maquina_estados")

TIPO_EVENTO_TRANSICAO = "solicitacao.transicao"


@dataclass(frozen=True, slots=True)
class Ator:
    """Quem pede a transição. O ``id`` vem sempre do token, nunca do corpo da requisição.

    Atributos:
        tipo: ``sistema``, ``solicitante`` ou ``equipe``.
        id: UUID do usuário (``None`` só para o sistema).
        papel: rótulo para histórico e auditoria (ex.: ``revisor``); padrão = ``tipo``.
        permissoes: permissões efetivas do usuário (lidas de ``app.papel_permissao``).
    """

    tipo: TipoAtor
    id: UUID | None = None
    papel: str = ""
    permissoes: frozenset[Permissao] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if (self.tipo is TipoAtor.SISTEMA) != (self.id is None):
            raise ValueError("o sistema não tem id; usuários sempre têm")
        if not self.papel:
            object.__setattr__(self, "papel", self.tipo.value)

    @classmethod
    def sistema(cls) -> Ator:
        """O próprio domínio (Workflow, job diário)."""
        return cls(TipoAtor.SISTEMA)

    @classmethod
    def solicitante(cls, usuario_id: UUID) -> Ator:
        """Usuário agindo sobre a própria solicitação."""
        return cls(TipoAtor.SOLICITANTE, usuario_id)

    @classmethod
    def equipe(cls, usuario_id: UUID, papel: str, permissoes: frozenset[Permissao]) -> Ator:
        """Usuário interno da SEPLAG com as permissões dos seus papéis."""
        return cls(TipoAtor.EQUIPE, usuario_id, papel, permissoes)


def ator_autorizado(transicao: Transicao[SituacaoSolicitacao], ator: Ator, dono_id: UUID) -> bool:
    """Diz se ``ator`` pode disparar ``transicao`` numa solicitação de ``dono_id``.

    - ``sistema`` autoriza só o ator do tipo sistema;
    - ``solicitante`` autoriza só o dono da solicitação (qualquer tipo de usuário);
    - uma permissão autoriza usuário da equipe que a tenha.
    """
    for item in transicao.autorizados:
        if item is TipoAtor.SISTEMA and ator.tipo is TipoAtor.SISTEMA:
            return True
        if item is TipoAtor.SOLICITANTE and ator.tipo is not TipoAtor.SISTEMA and ator.id == dono_id:
            return True
        if isinstance(item, Permissao) and ator.tipo is TipoAtor.EQUIPE and item in ator.permissoes:
            return True
    return False


class Publicador(Protocol):
    """Publica os campos públicos da versão aprovada e grava o e-mail na outbox (RN08).

    É chamado **dentro** da unidade de trabalho, antes de ``aprovada → respondida``; se levantar
    exceção, nada é gravado e a solicitação continua em ``aguardando_revisao``.
    A implementação real é do serviço de revisão/notificações (versões do DicionarioResposta).
    """

    def __call__(
        self, solicitacao: Solicitacao, uow: UnidadeDeTrabalho, correlation_id: str | None
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class ResultadoTransicao:
    """Saída de :meth:`MaquinaEstados.transicionar`.

    ``solicitacao`` é o estado final (depois das automáticas); ``registros`` traz, em ordem,
    cada transição gravada no histórico (a pedida e as automáticas).
    """

    solicitacao: Solicitacao
    registros: tuple[RegistroHistorico, ...]


def _agora_utc() -> datetime:
    return datetime.now(UTC)


def _mensagem_invalida(atual: SituacaoSolicitacao, para: SituacaoSolicitacao) -> str:
    return f'A solicitação está em "{atual.value}" e não pode ir para "{para.value}".'


class MaquinaEstados:
    """Aplica as transições da solicitação com histórico e auditoria na mesma transação.

    Args:
        unidade_de_trabalho: fábrica de :class:`UnidadeDeTrabalho` (uma por chamada).
        publicar: ação executada antes de toda gravação de ``aprovada → respondida``.
        relogio: fonte de data e hora com fuso (injetável nos testes).
    """

    def __init__(
        self,
        unidade_de_trabalho: Callable[[], UnidadeDeTrabalho],
        publicar: Publicador,
        relogio: Callable[[], datetime] = _agora_utc,
    ) -> None:
        self._uow = unidade_de_trabalho
        self._publicar = publicar
        self._relogio = relogio

    def transicionar(
        self,
        solicitacao_id: UUID,
        de: SituacaoSolicitacao,
        para: SituacaoSolicitacao,
        ator: Ator,
        motivo: str | None = None,
        correlation_id: str | None = None,
        *,
        versao_esperada: int | None = None,
    ) -> ResultadoTransicao:
        """Muda a situação de ``de`` para ``para`` e dispara as automáticas encadeadas.

        Entrada:
            solicitacao_id: id da solicitação.
            de: situação que o chamador viu (precisa ser a atual).
            para: situação desejada.
            ator: quem pede (ver :class:`Ator`).
            motivo: justificativa; obrigatória em reprovar e pedir correção. Vai mascarada
                para o histórico e a auditoria.
            correlation_id: id da requisição, gravado no histórico e na auditoria.
            versao_esperada: versão que o chamador leu; se informada e diferente → ``TransicaoInvalida``.

        Saída: :class:`ResultadoTransicao`.

        Erros (nada é gravado em nenhum deles):
            ``NaoEncontrado`` (404): a solicitação não existe.
            ``TransicaoInvalida`` (409): versão diferente da esperada, gravação concorrente da
                solicitação, situação atual ≠ ``de`` ou ``de → para`` não permitida;
                ``extensoes["situacao_atual"]`` traz a situação atual quando disponível.
            ``Conflito`` (409): só a cadeia de auditoria foi estendida por outra unidade
                (não é versão de recurso).
            ``PermissaoNegada`` (403): o ator não pode disparar essa transição.
            ``ErroDominio`` (400): motivo obrigatório ausente.
            Qualquer exceção do ``publicar`` ou da gravação é propagada.
        """
        motivo_limpo = mascarar(motivo.strip()) if motivo and motivo.strip() else None
        with self._uow() as uow:
            solicitacao = uow.solicitacoes.obter(solicitacao_id)
            if solicitacao is None:
                raise NaoEncontrado("Solicitação não encontrada.")
            if versao_esperada is not None and solicitacao.versao != versao_esperada:
                raise TransicaoInvalida(
                    "A solicitação foi alterada por outra pessoa. Recarregue e tente de novo.",
                    situacao_atual=solicitacao.situacao.value,
                )
            if solicitacao.situacao is not de:
                raise TransicaoInvalida(
                    _mensagem_invalida(solicitacao.situacao, para),
                    situacao_atual=solicitacao.situacao.value,
                )
            transicao = transicao_solicitacao(de, para)
            if transicao is None:
                raise TransicaoInvalida(_mensagem_invalida(de, para), situacao_atual=de.value)
            if not ator_autorizado(transicao, ator, solicitacao.usuario_id):
                permissoes = sorted(p.value for p in transicao.autorizados if isinstance(p, Permissao))
                extras = {"permissao": permissoes[0]} if permissoes else {}
                raise PermissaoNegada("Você não tem permissão para esta mudança de situação.", **extras)
            if transicao.exige_motivo and motivo_limpo is None:
                raise ErroDominio("Informe a justificativa para esta decisão.")

            registros = [self._aplicar(uow, solicitacao, transicao, ator, motivo_limpo, correlation_id)]
            solicitacao = self._atual(uow, solicitacao_id)
            while (automatica := transicao_automatica(solicitacao.situacao)) is not None:
                registros.append(
                    self._aplicar(uow, solicitacao, automatica, Ator.sistema(), None, correlation_id)
                )
                solicitacao = self._atual(uow, solicitacao_id)
            uow.commit()

        for r in registros:
            log.info(
                "transicao",
                extra={
                    "dados": {
                        "solicitacao_id": str(r.solicitacao_id),
                        "de": r.de.value,
                        "para": r.para.value,
                        "automatica": r.automatica,
                        "ator_papel": r.ator_papel,
                    }
                },
            )
        return ResultadoTransicao(solicitacao, tuple(registros))

    @staticmethod
    def _atual(uow: UnidadeDeTrabalho, solicitacao_id: UUID) -> Solicitacao:
        atual = uow.solicitacoes.obter(solicitacao_id)
        assert atual is not None  # acabou de ser gravada nesta unidade
        return atual

    def _aplicar(
        self,
        uow: UnidadeDeTrabalho,
        solicitacao: Solicitacao,
        transicao: Transicao[SituacaoSolicitacao],
        ator: Ator,
        motivo: str | None,
        correlation_id: str | None,
    ) -> RegistroHistorico:
        """Grava situação, histórico e evento de auditoria de uma transição (sem commit).

        Chegar em ``respondida`` exige publicar antes (RN08), seja pela automática depois de
        aprovar, seja pela retomada de uma ``aprovada`` parada.
        """
        if transicao.para is SituacaoSolicitacao.RESPONDIDA:
            self._publicar(solicitacao, uow, correlation_id)
        agora = self._relogio()
        uow.solicitacoes.atualizar_situacao(solicitacao.id, transicao.para, solicitacao.versao)
        registro = RegistroHistorico(
            solicitacao_id=solicitacao.id,
            de=transicao.de,
            para=transicao.para,
            ator_id=ator.id,
            ator_papel=ator.papel,
            motivo=motivo,
            automatica=transicao.automatica,
            correlation_id=correlation_id,
            ocorrido_em=agora,
        )
        uow.historico.registrar(registro)
        uow.auditoria.anexar(
            novo_evento(
                uow.auditoria.ultimo(),
                tipo=TIPO_EVENTO_TRANSICAO,
                entidade="solicitacao",
                entidade_id=str(solicitacao.id),
                ator_id=str(ator.id) if ator.id else None,
                ator_papel=ator.papel,
                dados={
                    "de": transicao.de.value,
                    "para": transicao.para.value,
                    "automatica": transicao.automatica,
                    "motivo": motivo,
                },
                correlation_id=correlation_id,
                ocorrido_em=agora.isoformat(),
            )
        )
        return registro
