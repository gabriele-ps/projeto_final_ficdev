"""Modelos e portas (``Protocol``) da revisão humana da minuta individual (#31; RF09, RF10, RN08, RN10).

A revisão grava, **numa só transação** com a mudança de situação da máquina de estados (#29):

* as versões do DicionarioResposta (``app.dicionario_resposta``; toda edição cria outra);
* as decisões humanas (``app.revisao``: revisor, data, justificativa e versão revisada);
* os pedidos de complementação (``app.pedido_complementacao``), sempre **depois** da transição
  para ``aguardando_complementacao`` (invariante da #28);
* a publicação da versão aprovada (``publicado_em``) e o aviso na outbox (``app.notificacao``).

Por isso a unidade de trabalho da revisão (:class:`UnidadeDeTrabalhoRevisao`) é a mesma
:class:`~seplag_ia.dominio.repositorios.UnidadeDeTrabalho` da máquina, com o repositório
``revisao`` a mais. Implementações: :mod:`~seplag_ia.dominio.revisao_memoria` e
:mod:`~seplag_ia.dominio.revisao_postgres`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol
from uuid import UUID

from seplag_ia.dominio.contratos import projetar_publico
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.repositorios import UnidadeDeTrabalho
from seplag_ia.dominio.solicitacoes_modelos import (
    CodigoPendencia,
    PedidoComplementacaoRegistrado,
    PendenciaRegistrada,
    RespostaPublicadaRegistro,
)


class Decisao(StrEnum):
    """Decisões da revisão (``DecisaoEntrada.decisao`` e ``app.revisao.decisao``)."""

    APROVAR = "aprovar"
    REPROVAR = "reprovar"
    CORRIGIR = "corrigir"


class OrigemVersao(StrEnum):
    """Quem produziu a versão (``VersaoResumo.origem`` e ``app.dicionario_resposta.origem``)."""

    IA = "ia"
    EDICAO_HUMANA = "edicao_humana"


class TipoNotificacao(StrEnum):
    """Avisos que a revisão grava na outbox (subconjunto do CHECK de ``app.notificacao.tipo``)."""

    RESPOSTA_APROVADA = "resposta_aprovada"
    COMPLEMENTACAO_PEDIDA = "complementacao_pedida"


@dataclass(frozen=True, slots=True)
class VersaoDicionario:
    """Uma versão gravada do DicionarioResposta (linha de ``app.dicionario_resposta``).

    ``conteudo`` é o JSON do contrato v1 (``mode="json"``). ``editado_por`` é o último editor
    para a segregação de funções (RN10): ``None`` = versão só da IA, sem pessoa.
    ``situacao`` é a situação registrada para a versão; ``publicada_em`` só existe na aprovada.
    """

    id: UUID
    solicitacao_id: UUID
    versao: int
    conteudo: Mapping[str, Any]
    origem: OrigemVersao
    editado_por: UUID | None
    situacao: SituacaoSolicitacao
    criada_em: datetime
    publicada_em: datetime | None = None


@dataclass(frozen=True, slots=True)
class DecisaoRegistrada:
    """Uma decisão humana (linha de ``app.revisao`` com ``alvo_tipo = dicionario_resposta``)."""

    alvo_id: UUID
    solicitacao_id: UUID
    versao: int
    decisao: Decisao
    revisor_id: UUID
    justificativa: str | None
    decidida_em: datetime


@dataclass(frozen=True, slots=True)
class NotificacaoNova:
    """Aviso para a outbox (``app.notificacao``). Título e texto sem dado pessoal."""

    usuario_id: UUID
    tipo: TipoNotificacao
    solicitacao_id: UUID
    titulo: str
    texto: str


@dataclass(frozen=True, slots=True)
class ItemFilaRegistro:
    """O que a fila precisa de cada solicitação (o prazo e a máscara são calculados no serviço)."""

    solicitacao_id: UUID
    protocolo: str
    servico: str
    situacao: SituacaoSolicitacao
    recebida_em: datetime
    solicitante_nome: str | None
    responsavel_nome: str | None
    alertas: tuple[str, ...] = ()


class RepositorioRevisao(Protocol):
    """Versões, decisões, pedidos, publicação e outbox, dentro da unidade de trabalho."""

    def travar(self, solicitacao_id: UUID) -> None:
        """Trava a solicitação até o fim da transação (Postgres: ``SELECT ... FOR UPDATE``).

        Tudo o que mexe na minuta chama isto **antes** de ler a versão atual: assim uma edição e
        uma decisão simultâneas não leem a mesma versão (sem TOCTOU, exigência da #29).
        """
        ...

    def versoes(self, solicitacao_id: UUID) -> list[VersaoDicionario]:
        """Todas as versões, em ordem crescente."""
        ...

    def versao_atual(self, solicitacao_id: UUID) -> VersaoDicionario | None:
        """A versão mais nova, ou ``None`` se a IA ainda não gerou a minuta."""
        ...

    def inserir_versao(self, versao: VersaoDicionario) -> None:
        """Grava uma versão nova. Ela nunca nasce aprovada nem publicada (*trigger* do banco)."""
        ...

    def marcar_versao(
        self,
        solicitacao_id: UUID,
        versao: int,
        situacao: SituacaoSolicitacao,
        publicada_em: datetime | None = None,
    ) -> None:
        """Muda só a situação da versão (e grava ``publicado_em`` na publicação). O conteúdo não muda."""
        ...

    def registrar_decisao(self, decisao: DecisaoRegistrada) -> None:
        """Grava a decisão em ``app.revisao``."""
        ...

    def decisoes(self, solicitacao_id: UUID) -> list[DecisaoRegistrada]:
        """Decisões da solicitação, da mais antiga para a mais nova."""
        ...

    def registrar_pedido(self, pedido: PedidoComplementacaoRegistrado) -> None:
        """Grava o pedido de complementação (a mensagem vai cifrada no Postgres)."""
        ...

    def notificar(self, notificacao: NotificacaoNova) -> None:
        """Grava o aviso na outbox; o envio do e-mail é depois do commit (fora desta issue)."""
        ...

    def fila(
        self,
        situacoes: frozenset[SituacaoSolicitacao],
        servicos: frozenset[str] | None,
        responsavel_id: UUID | None,
    ) -> list[ItemFilaRegistro]:
        """Solicitações nas ``situacoes`` (e nos ``servicos``, se informados), mais antigas primeiro."""
        ...

    def nomes(self, usuario_ids: Iterable[UUID]) -> dict[UUID, str]:
        """Nome de exibição de cada usuário encontrado (sem e-mail, CPF ou telefone)."""
        ...


class UnidadeDeTrabalhoRevisao(UnidadeDeTrabalho, Protocol):
    """A unidade de trabalho da máquina de estados com o repositório da revisão."""

    revisao: RepositorioRevisao


def pendencias_do_conteudo(conteudo: Mapping[str, Any]) -> tuple[PendenciaRegistrada, ...]:
    """Pendências do dicionário como o domínio das solicitações as registra."""
    return tuple(
        PendenciaRegistrada(CodigoPendencia(p["codigo"]), p["descricao"])
        for p in conteudo.get("pendencias") or ()
    )


def resposta_publicada_de(versao: VersaoDicionario) -> RespostaPublicadaRegistro:
    """Só os ``campos_publicos`` da versão aprovada (RF10), pela lista de permissão do contrato.

    Erros: ``pydantic.ValidationError`` se o conteúdo não seguir o contrato (nada é publicado);
    ``ValueError`` se a versão ainda não tiver ``publicada_em``.
    """
    if versao.publicada_em is None:
        raise ValueError("só a versão publicada vira resposta ao solicitante")
    publico = projetar_publico(versao.conteudo)
    return RespostaPublicadaRegistro(
        versao=versao.versao,
        minuta_resposta=publico["minuta_resposta"],
        fontes=tuple(publico["fontes"]),
        pendencias=pendencias_do_conteudo(publico) if "pendencias" in publico else (),
        publicada_em=versao.publicada_em,
    )
