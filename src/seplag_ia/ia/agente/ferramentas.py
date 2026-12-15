"""Ferramentas do chat T1 ``buscar_acervo`` e T2 ``consultar_servico`` (docs/ia/ferramentas.md §4, #54).

São funções puras de entrada e saída tipadas, prontas para registrar num ``agno.Agent`` (ADR-003)
ou para o motor determinístico do :mod:`seplag_ia.ia.agente.assistente`. Nunca devolvem exceção
crua: falha vira :class:`ErroFerramenta` com um código do contrato (§2.9).
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from seplag_ia.dominio.catalogo import Catalogo
from seplag_ia.ia.llm.tipos import ErroLLM
from seplag_ia.ia.rag.busca import BuscadorMemoria

CodigoServico = Literal[
    "GERAL", "SEP01", "SEP02", "SEP03", "SEP04", "SEP05", "SEP06", "SEP07", "SEP08", "SEP09", "SEP10"
]
CodigoErro = Literal["ARGUMENTO_INVALIDO", "NAO_ENCONTRADO", "TEMPO_ESGOTADO", "FALHA_EXTERNA"]
MAX_TEXTO_TRECHO = 1500


class ErroFerramenta(Exception):
    """Erro tipado de ferramenta; ``codigo`` segue a tabela §2.9 do contrato (sem conteúdo)."""

    def __init__(self, codigo: CodigoErro, motivo: str = "") -> None:
        super().__init__(f"{codigo}: {motivo}" if motivo else codigo)
        self.codigo = codigo
        self.motivo = motivo


# ------------------------------------------------------------------ T1 buscar_acervo


class EntradaBuscaAcervo(BaseModel):
    """Entrada de T1. ``consulta`` é mascarada pelo ``ClienteLLM`` antes do embedding."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    consulta: Annotated[str, StringConstraints(min_length=3, max_length=500)]
    servicos: list[CodigoServico] = Field(default_factory=list, max_length=3)
    k: int = Field(default=6, ge=1, le=10)


class TrechoRecuperado(BaseModel):
    """Trecho devolvido por T1 (metadados iguais aos de ``Citacao``)."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str
    documento_id: str
    titulo: str
    url: str
    pagina: int | None = None
    data_acesso: date
    servicos: list[str]
    revogado: bool
    score: float
    texto: str = Field(max_length=MAX_TEXTO_TRECHO)


class ResultadoBuscaAcervo(BaseModel):
    """Saída de T1. Não achar nada não é erro: ``trechos=[]`` e ``evidencia_suficiente=False``."""

    model_config = ConfigDict(frozen=True)

    trechos: list[TrechoRecuperado]
    evidencia_suficiente: bool
    limiar: float
    versao_indice: str


def buscar_acervo(
    dados: dict[str, object] | EntradaBuscaAcervo, buscador: BuscadorMemoria
) -> ResultadoBuscaAcervo:
    """T1: busca híbrida no acervo autorizado (RF05, RN06, RN07).

    Entrada: :class:`EntradaBuscaAcervo` (ou ``dict`` vindo do modelo, validado aqui).
    Saída: :class:`ResultadoBuscaAcervo`; trecho revogado nunca conta como evidência.
    Erros: ``ARGUMENTO_INVALIDO`` (entrada fora dos limites), ``FALHA_EXTERNA`` (embedding falhou).
    """
    try:
        entrada = dados if isinstance(dados, EntradaBuscaAcervo) else EntradaBuscaAcervo.model_validate(dados)
    except ValidationError:
        raise ErroFerramenta("ARGUMENTO_INVALIDO") from None
    try:
        resultado = buscador.buscar(entrada.consulta, servicos=entrada.servicos, k=entrada.k)
    except ErroLLM as erro:
        raise ErroFerramenta("FALHA_EXTERNA", erro.tipo) from None
    trechos = [
        TrechoRecuperado(
            chunk_id=e.item.chunk.chunk_id,
            documento_id=e.item.chunk.documento_id,
            titulo=e.item.titulo,
            url=e.item.url,
            data_acesso=e.item.data_acesso,
            servicos=list(e.item.servicos),
            revogado=e.item.revogado,
            score=round(e.score_rrf, 6),
            texto=e.item.chunk.texto[:MAX_TEXTO_TRECHO],
        )
        for e in resultado.encontrados
    ]
    primeiro = resultado.encontrados[0].item if resultado.encontrados else None
    return ResultadoBuscaAcervo(
        trechos=trechos,
        evidencia_suficiente=resultado.encontrado and any(not t.revogado for t in trechos),
        limiar=buscador.limiar_similaridade,
        versao_indice=f"{primeiro.versao_chunker}+{primeiro.modelo_embedding}" if primeiro else "",
    )


# ------------------------------------------------------------------ T2 consultar_servico


class FontePrazo(BaseModel):
    model_config = ConfigDict(frozen=True)

    documento_id: str
    trecho: str
    url: str | None = None


class InformacaoServico(BaseModel):
    """Saída de T2 (recorte v1 do contrato: o catálogo v1 ainda não tem requisitos com fonte).

    ``requisitos_levantados=False`` → o agente diz que os requisitos **ainda não foram levantados**,
    nunca "nada é exigido". A informação do catálogo **não é fonte citável** (regra 4).
    """

    model_config = ConfigDict(frozen=True)

    codigo: str
    nome: str
    ativo: bool
    aceita_solicitacao_formal: bool
    requisitos_levantados: bool
    prazo_complementacao_dias: int
    prazo_interno_simulacao: bool
    fonte_prazo: FontePrazo | None


def consultar_servico(codigo: str, catalogo: Catalogo) -> InformacaoServico:
    """T2: dados do catálogo de um serviço (código puro, sem LLM e sem banco).

    Erros: ``ARGUMENTO_INVALIDO`` (código fora do enum), ``NAO_ENCONTRADO`` (fora do catálogo).
    """
    if codigo not in get_args(CodigoServico):
        raise ErroFerramenta("ARGUMENTO_INVALIDO", "codigo")
    servico = catalogo.obter(codigo)
    if servico is None:
        raise ErroFerramenta("NAO_ENCONTRADO", codigo)
    prazo = servico.prazo_complementacao
    return InformacaoServico(
        codigo=servico.codigo,
        nome=servico.nome,
        ativo=servico.ativo,
        aceita_solicitacao_formal=servico.aceita_solicitacao_formal,
        requisitos_levantados=False,  # catálogo v1: listas vazias (contrato §T2, D21)
        prazo_complementacao_dias=prazo.dias,
        prazo_interno_simulacao=prazo.prazo_interno_simulacao,
        fonte_prazo=FontePrazo(**prazo.fonte) if prazo.fonte else None,
    )
