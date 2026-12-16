"""T3 ``consultar_andamento`` (SEP10): situação **pública** dos protocolos do próprio usuário.

Contrato: ``docs/ia/ferramentas.md`` T3 (PR #147). Atende RF06, RF19, RN11.

Entrada (argumento do LLM): ``protocolo`` (``SEPLAG-AAAA-NNNNNN``) ou ``None`` para listar.
Saída: :class:`Andamento` (com protocolo) ou :class:`ListaAndamento` (até 5 mais recentes e o total).
Erros: :class:`ErroFerramenta` com ``ARGUMENTO_INVALIDO``, ``NAO_ENCONTRADO``, ``LIMITE_EXCEDIDO``
ou ``FALHA_EXTERNA``.

Regras de segurança (RN11):
    1. ``usuario_id`` vem **do token** (fixado na construção), nunca do LLM. A consulta é a do
       domínio (``ServicoSolicitacoes.obter``/``listar_minhas``, a mesma do ``GET /v1/solicitacoes``),
       que filtra pelo dono. Protocolo de outro usuário e protocolo inexistente dão o **mesmo**
       ``NAO_ENCONTRADO``.
    2. Nunca devolve minuta (nem a aprovada), dicionário, descrição, campos, anexos, mensagem do
       revisor nem nome de servidor. A situação é a **pública** (ADR-006), nunca o estado interno.
       Com ``resposta_disponivel``, o agente indica a página "Minhas solicitações".
    3. Textos de pendência e da linha do tempo passam por ``mascarar()``.
    4. Barreira G2: o protocolo precisa aparecer numa mensagem do usuário desta conversa ou numa
       listagem feita antes nesta mesma execução; senão, ``ARGUMENTO_INVALIDO`` (``sem_fundamento``).
    5. Anti-enumeração: no máximo 3 chamadas por mensagem.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal, Protocol
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from seplag_ia.core.erros import NaoEncontrado
from seplag_ia.core.privacidade import mascarar
from seplag_ia.dominio.contratos import CodigoPendencia
from seplag_ia.dominio.situacao_publica import SituacaoPublica
from seplag_ia.dominio.solicitacoes_modelos import DetalhePublico, PaginaResumos, ResumoPublico
from seplag_ia.ia.ferramentas.auditoria import chamar_auditada

LOGGER = logging.getLogger("seplag_ia.ia.ferramentas")

PROTOCOLO = re.compile(r"SEPLAG-\d{4}-\d{6}")
_ESCRITO = re.compile(r"(?<![A-Z0-9])SEPLAG[ \-‐‑–—]{0,3}(\d{4})[ \-‐‑–—]{1,3}(\d{6})(?!\d)")
MAX_CHAMADAS_POR_MENSAGEM = 3
MAX_LISTADOS = 5


def citar_protocolos(texto: str) -> list[str]:
    """Protocolos escritos no texto, no formato canônico (aceita minúsculas, espaço e travessão)."""
    return [f"SEPLAG-{ano}-{numero}" for ano, numero in _ESCRITO.findall(texto.upper())]


class CodigoErroFerramenta(StrEnum):
    """Códigos de erro das ferramentas (tabela de erros de ``docs/ia/ferramentas.md``)."""

    ARGUMENTO_INVALIDO = "ARGUMENTO_INVALIDO"
    NAO_ENCONTRADO = "NAO_ENCONTRADO"
    LIMITE_EXCEDIDO = "LIMITE_EXCEDIDO"
    FALHA_EXTERNA = "FALHA_EXTERNA"


class ErroFerramenta(Exception):
    """Erro tipado de ferramenta. A mensagem nunca traz dado de outro usuário nem estado interno."""

    def __init__(self, codigo: CodigoErroFerramenta, motivo: str = "") -> None:
        super().__init__(f"{codigo.value}{': ' + motivo if motivo else ''}")
        self.codigo = codigo
        self.motivo = motivo


class _Fechado(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class EventoAndamento(_Fechado):
    situacao: SituacaoPublica
    quando: datetime
    descricao_publica: str


class PendenciaAndamento(_Fechado):
    codigo: CodigoPendencia
    descricao: str
    prazo: date | None = None


class ResumoAndamento(_Fechado):
    protocolo: str
    servico: str
    situacao: SituacaoPublica
    criada_em: datetime
    atualizada_em: datetime
    prazo: date | None = None


class Andamento(ResumoAndamento):
    """Saída com protocolo. Sem minuta, descrição, campos, anexos nem dados de servidor."""

    tipo: Literal["andamento"] = "andamento"
    linha_do_tempo: tuple[EventoAndamento, ...]
    pendencias: tuple[PendenciaAndamento, ...]
    resposta_disponivel: bool


class ListaAndamento(_Fechado):
    """Saída sem protocolo: os mais recentes do usuário."""

    tipo: Literal["lista"] = "lista"
    protocolos: tuple[ResumoAndamento, ...]
    total: int


class FonteAndamento(Protocol):
    """O que a ferramenta usa do domínio (``ServicoSolicitacoes`` satisfaz)."""

    def obter(self, usuario_id: UUID, protocolo: str) -> DetalhePublico:
        """Detalhe público; ``NaoEncontrado`` se for de outro dono ou não existir."""
        ...

    def listar_minhas(
        self,
        usuario_id: UUID,
        situacoes: frozenset[SituacaoPublica] | None = None,
        pagina: int = 1,
        por_pagina: int = 20,
    ) -> PaginaResumos:
        """Página de resumos públicos do usuário, mais novos primeiro."""
        ...


def _resumo_auditoria(saida: Andamento | ListaAndamento) -> dict[str, Any]:
    """Metadados da saída para ``audit.chamada_ferramenta`` (sem protocolo nem texto)."""
    if isinstance(saida, ListaAndamento):
        return {"tipo": saida.tipo, "protocolos": len(saida.protocolos), "total": saida.total}
    return {
        "tipo": saida.tipo,
        "situacao": saida.situacao.value,
        "eventos": len(saida.linha_do_tempo),
        "pendencias": len(saida.pendencias),
        "resposta_disponivel": saida.resposta_disponivel,
    }


def _resumo(r: ResumoPublico) -> ResumoAndamento:
    return ResumoAndamento(
        protocolo=r.protocolo,
        servico=r.servico,
        situacao=r.situacao,
        criada_em=r.criada_em,
        atualizada_em=r.atualizada_em,
        prazo=r.prazo,
    )


class ConsultarAndamento:
    """Ferramenta T3 ligada a **um** usuário e a **uma** mensagem do chat.

    Crie uma instância por mensagem (o contador de chamadas e os protocolos listados valem
    só para a execução atual).

    Args:
        fonte: domínio das solicitações (``ServicoSolicitacoes``).
        usuario_id: id do usuário **do token** (``ContextoRequisicao``), nunca do LLM.
        mensagens_usuario: textos das mensagens do usuário nesta conversa (inclui a atual),
            usados pela barreira G2.
    """

    def __init__(self, fonte: FonteAndamento, usuario_id: UUID, mensagens_usuario: Sequence[str]) -> None:
        self._fonte = fonte
        self._usuario_id = usuario_id
        self._citados = {p for m in mensagens_usuario for p in citar_protocolos(m)}
        self._listados: set[str] = set()
        self._chamadas = 0

    @property
    def chamadas(self) -> int:
        """Consultas feitas nesta mensagem (vai para ``passos`` da auditoria)."""
        return self._chamadas

    def __call__(self, protocolo: str | None = None) -> Andamento | ListaAndamento:
        """Consulta o andamento. Raises: :class:`ErroFerramenta`.

        Cada chamada, inclusive a recusada, vira uma linha de ``audit.chamada_ferramenta`` (#280),
        só com metadados: se veio protocolo, a situação pública e as contagens (nunca o número).
        """
        entrada = {"com_protocolo": protocolo is not None, "chamada": self._chamadas + 1}
        return chamar_auditada(
            "consultar_andamento",
            lambda: self._consultar(protocolo),
            entrada=entrada,
            resumir=_resumo_auditoria,
        )

    def _consultar(self, protocolo: str | None) -> Andamento | ListaAndamento:
        self._chamadas += 1
        if self._chamadas > MAX_CHAMADAS_POR_MENSAGEM:
            raise ErroFerramenta(CodigoErroFerramenta.LIMITE_EXCEDIDO, "máximo de 3 consultas por mensagem")
        if protocolo is None:
            return self._listar()
        protocolo = protocolo.strip().upper()
        if not PROTOCOLO.fullmatch(protocolo):
            raise ErroFerramenta(CodigoErroFerramenta.ARGUMENTO_INVALIDO, "formato")
        if protocolo not in self._citados and protocolo not in self._listados:
            raise ErroFerramenta(CodigoErroFerramenta.ARGUMENTO_INVALIDO, "sem_fundamento")
        try:
            detalhe = self._fonte.obter(self._usuario_id, protocolo)
        except NaoEncontrado:
            raise ErroFerramenta(CodigoErroFerramenta.NAO_ENCONTRADO) from None
        except Exception as erro:
            LOGGER.warning("falha_consultar_andamento", extra={"dados": {"erro_tipo": type(erro).__name__}})
            raise ErroFerramenta(CodigoErroFerramenta.FALHA_EXTERNA) from None
        return self._andamento(detalhe)

    def como_json(self, protocolo: str | None = None) -> dict[str, Any]:
        """Versão para o LLM: saída ou ``{"erro": CODIGO}`` (nunca levanta)."""
        try:
            return self(protocolo).model_dump(mode="json")
        except ErroFerramenta as erro:
            return {"erro": erro.codigo.value, "motivo": erro.motivo}

    def _listar(self) -> ListaAndamento:
        try:
            pagina = self._fonte.listar_minhas(self._usuario_id, None, 1, MAX_LISTADOS)
        except Exception as erro:
            LOGGER.warning("falha_listar_andamento", extra={"dados": {"erro_tipo": type(erro).__name__}})
            raise ErroFerramenta(CodigoErroFerramenta.FALHA_EXTERNA) from None
        itens = tuple(_resumo(r) for r in pagina.itens[:MAX_LISTADOS])
        self._listados.update(i.protocolo for i in itens)
        return ListaAndamento(protocolos=itens, total=pagina.total)

    @staticmethod
    def _andamento(d: DetalhePublico) -> Andamento:
        r = d.resumo
        return Andamento(
            **_resumo(r).model_dump(),
            linha_do_tempo=tuple(
                EventoAndamento(
                    situacao=e.situacao, quando=e.quando, descricao_publica=mascarar(e.descricao_publica)
                )
                for e in d.linha_do_tempo
            ),
            pendencias=tuple(
                PendenciaAndamento(codigo=p.codigo, descricao=mascarar(p.descricao), prazo=p.prazo)
                for p in d.pendencias
                if p.codigo is not CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE
            ),
            resposta_disponivel=r.situacao is SituacaoPublica.RESPONDIDA and d.resposta is not None,
        )
