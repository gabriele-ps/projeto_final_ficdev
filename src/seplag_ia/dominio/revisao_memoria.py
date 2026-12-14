"""Revisão em memória (#31): testes e demonstração sem banco.

:class:`ArmazenamentoRevisaoEmMemoria` fica ao lado da
:class:`~seplag_ia.dominio.solicitacoes_memoria.PersistenciaSolicitacoesEmMemoria` e usa o mesmo
:class:`~seplag_ia.dominio.repositorios.ArmazenamentoEmMemoria` da máquina de estados. A unidade
de trabalho trabalha numa cópia e só aplica no ``commit()``, imitando o Postgres:

* versão gravada não muda de conteúdo; nunca nasce aprovada nem publicada; ``aprovada`` só a
  partir de ``aguardando_revisao`` e ``respondida`` só a partir de ``aprovada``
  (*trigger* ``app.proteger_dicionario``);
* edição concorrente: se outra unidade gravou versão da mesma solicitação no meio tempo, o
  ``commit()`` recusa com ``VersaoDesatualizada`` (no Postgres, a trava da solicitação serializa);
* a publicação e o pedido de complementação vão para a persistência das solicitações só no
  ``commit()``: sem ele, o cidadão não vê nada.

Limite aceito (só memória): a conferência das versões e o ``commit()`` da máquina usam travas
diferentes; o Postgres não tem essa janela.
"""

from __future__ import annotations

import copy
import threading
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime
from types import TracebackType
from typing import Self
from uuid import UUID

from seplag_ia.core.erros import NaoEncontrado, TransicaoInvalida, VersaoDesatualizada
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.repositorios import RepositorioAuditoria, RepositorioHistorico, RepositorioSolicitacao
from seplag_ia.dominio.revisao_portas import (
    DecisaoRegistrada,
    ItemFilaRegistro,
    NotificacaoNova,
    RepositorioRevisao,
    VersaoDicionario,
    resposta_publicada_de,
)
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_modelos import PedidoComplementacaoRegistrado, RespostaPublicadaRegistro

S = SituacaoSolicitacao
MSG_VERSAO_CONCORRENTE = "Outra pessoa salvou uma versão nova. Veja as diferenças antes de continuar."
_ORIGEM_EXIGIDA = {S.APROVADA: S.AGUARDANDO_REVISAO, S.RESPONDIDA: S.APROVADA}


class ArmazenamentoRevisaoEmMemoria:
    """Versões, decisões e outbox em memória, sobre a persistência das solicitações em memória.

    ``nomes_exibicao`` faz o papel de ``app.usuario.nome_exibicao`` (preencha nos testes).
    """

    def __init__(self, persistencia: PersistenciaSolicitacoesEmMemoria) -> None:
        self.persistencia = persistencia
        self.trava = threading.Lock()
        self.versoes: dict[UUID, list[VersaoDicionario]] = {}
        self.decisoes: list[DecisaoRegistrada] = []
        self.notificacoes: list[NotificacaoNova] = []
        self.nomes_exibicao: dict[UUID, str] = {}
        self.responsaveis: dict[UUID, UUID] = {}

    def unidade_de_trabalho(self) -> UnidadeDeTrabalhoRevisaoEmMemoria:
        """Fábrica das unidades de trabalho da revisão."""
        return UnidadeDeTrabalhoRevisaoEmMemoria(self)


class _RevisaoEmMemoria:
    def __init__(self, base: ArmazenamentoRevisaoEmMemoria) -> None:
        self._base = base
        self.copias: dict[UUID, list[VersaoDicionario]] = {}
        self.lidas: dict[UUID, int] = {}
        self.alteradas: set[UUID] = set()
        self.decisoes_novas: list[DecisaoRegistrada] = []
        self.pedidos_novos: list[PedidoComplementacaoRegistrado] = []
        self.notificacoes_novas: list[NotificacaoNova] = []
        self.publicacoes: list[tuple[UUID, RespostaPublicadaRegistro]] = []

    def _lista(self, solicitacao_id: UUID) -> list[VersaoDicionario]:
        if solicitacao_id not in self.copias:
            with self._base.trava:
                originais = list(self._base.versoes.get(solicitacao_id, ()))
            self.copias[solicitacao_id] = originais
            self.lidas[solicitacao_id] = len(originais)
        return self.copias[solicitacao_id]

    def travar(self, solicitacao_id: UUID) -> None:
        self._lista(solicitacao_id)

    def versoes(self, solicitacao_id: UUID) -> list[VersaoDicionario]:
        return [replace(v, conteudo=copy.deepcopy(v.conteudo)) for v in self._lista(solicitacao_id)]

    def versao_atual(self, solicitacao_id: UUID) -> VersaoDicionario | None:
        lista = self._lista(solicitacao_id)
        return replace(lista[-1], conteudo=copy.deepcopy(lista[-1].conteudo)) if lista else None

    def inserir_versao(self, versao: VersaoDicionario) -> None:
        if versao.situacao in _ORIGEM_EXIGIDA or versao.publicada_em is not None:
            raise TransicaoInvalida(
                "Versão de resposta não pode nascer aprovada nem publicada.",
                situacao_atual=versao.situacao.value,
            )
        lista = self._lista(versao.solicitacao_id)
        esperada = (lista[-1].versao if lista else 0) + 1
        if versao.versao != esperada:
            raise VersaoDesatualizada(MSG_VERSAO_CONCORRENTE, versao_atual=esperada - 1)
        lista.append(replace(versao, conteudo=copy.deepcopy(versao.conteudo)))
        self.alteradas.add(versao.solicitacao_id)

    def marcar_versao(
        self,
        solicitacao_id: UUID,
        versao: int,
        situacao: SituacaoSolicitacao,
        publicada_em: datetime | None = None,
    ) -> None:
        lista = self._lista(solicitacao_id)
        posicao = next((i for i, v in enumerate(lista) if v.versao == versao), None)
        if posicao is None:
            raise NaoEncontrado("Versão não encontrada.")
        atual = lista[posicao]
        origem = _ORIGEM_EXIGIDA.get(situacao)
        if situacao is not atual.situacao and origem is not None and atual.situacao is not origem:
            raise TransicaoInvalida(
                "Transição não permitida na versão da resposta.", situacao_atual=atual.situacao.value
            )
        if atual.publicada_em is not None and publicada_em not in (None, atual.publicada_em):
            raise TransicaoInvalida(
                "A data de publicação não pode ser alterada.", situacao_atual=situacao.value
            )
        nova = replace(atual, situacao=situacao, publicada_em=atual.publicada_em or publicada_em)
        lista[posicao] = nova
        self.alteradas.add(solicitacao_id)
        if publicada_em is not None and atual.publicada_em is None:
            self.publicacoes.append((solicitacao_id, resposta_publicada_de(nova)))

    def registrar_decisao(self, decisao: DecisaoRegistrada) -> None:
        self.decisoes_novas.append(decisao)

    def decisoes(self, solicitacao_id: UUID) -> list[DecisaoRegistrada]:
        with self._base.trava:
            gravadas = [d for d in self._base.decisoes if d.solicitacao_id == solicitacao_id]
        return gravadas + [d for d in self.decisoes_novas if d.solicitacao_id == solicitacao_id]

    def registrar_pedido(self, pedido: PedidoComplementacaoRegistrado) -> None:
        self.pedidos_novos.append(pedido)

    def notificar(self, notificacao: NotificacaoNova) -> None:
        self.notificacoes_novas.append(notificacao)

    def fila(
        self,
        situacoes: frozenset[SituacaoSolicitacao],
        servicos: frozenset[str] | None,
        responsavel_id: UUID | None,
    ) -> list[ItemFilaRegistro]:
        persistencia = self._base.persistencia
        with persistencia.armazenamento.trava:
            ids = list(persistencia.armazenamento.solicitacoes)
        itens: list[ItemFilaRegistro] = []
        for sid in ids:
            registro = persistencia.obter(sid)
            if registro is None or registro.situacao not in situacoes:
                continue
            if servicos is not None and registro.servico not in servicos:
                continue
            with self._base.trava:
                responsavel = self._base.responsaveis.get(sid)
                versoes = self._base.versoes.get(sid, [])
                alertas = tuple(versoes[-1].conteudo.get("alertas") or ()) if versoes else ()
                solicitante = self._base.nomes_exibicao.get(registro.usuario_id)
                nome_responsavel = self._base.nomes_exibicao.get(responsavel) if responsavel else None
            if responsavel_id is not None and responsavel != responsavel_id:
                continue
            itens.append(
                ItemFilaRegistro(
                    solicitacao_id=sid,
                    protocolo=registro.protocolo,
                    servico=registro.servico,
                    situacao=registro.situacao,
                    recebida_em=registro.criada_em,
                    solicitante_nome=solicitante,
                    responsavel_nome=nome_responsavel,
                    alertas=alertas,
                )
            )
        return sorted(itens, key=lambda i: (i.recebida_em, i.protocolo))

    def nomes(self, usuario_ids: Iterable[UUID]) -> dict[UUID, str]:
        with self._base.trava:
            return {u: self._base.nomes_exibicao[u] for u in usuario_ids if u in self._base.nomes_exibicao}


class UnidadeDeTrabalhoRevisaoEmMemoria:
    """Unidade de trabalho da máquina (memória) com o repositório da revisão."""

    def __init__(self, armazenamento: ArmazenamentoRevisaoEmMemoria) -> None:
        self._armazenamento = armazenamento
        self._base = armazenamento.persistencia.armazenamento.unidade_de_trabalho()
        self._ativa = False

    def __enter__(self) -> Self:
        self._base.__enter__()
        self.solicitacoes: RepositorioSolicitacao = self._base.solicitacoes
        self.historico: RepositorioHistorico = self._base.historico
        self.auditoria: RepositorioAuditoria = self._base.auditoria
        self._revisao = _RevisaoEmMemoria(self._armazenamento)
        self.revisao: RepositorioRevisao = self._revisao
        self._ativa = True
        return self

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        erro: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._ativa = False
        self._base.__exit__(tipo, erro, tb)

    def commit(self) -> None:
        if not self._ativa:
            raise RuntimeError("unidade de trabalho já encerrada")
        arm, rev = self._armazenamento, self._revisao
        with arm.trava:
            for sid in rev.alteradas:
                gravadas = arm.versoes.get(sid, [])
                if len(gravadas) != rev.lidas[sid]:
                    raise VersaoDesatualizada(MSG_VERSAO_CONCORRENTE, versao_atual=gravadas[-1].versao)
        self._base.commit()
        with arm.trava:
            for sid in rev.alteradas:
                arm.versoes[sid] = list(rev.copias[sid])
            arm.decisoes.extend(rev.decisoes_novas)
            arm.notificacoes.extend(rev.notificacoes_novas)
        for pedido in rev.pedidos_novos:
            arm.persistencia.registrar_pedido_complementacao(pedido)
        for sid, resposta in rev.publicacoes:
            arm.persistencia.publicar_resposta(sid, resposta)
        self._ativa = False

    def rollback(self) -> None:
        self._ativa = False
        self._base.rollback()
