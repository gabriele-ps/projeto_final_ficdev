"""Classificação da solicitação em SEP01–SEP10 (ou GERAL), com confiança (RF03, T6).

Dois métodos:
    * ``palavras``: pontuação por palavras-chave (``regras.PALAVRAS``), sem LLM, sempre disponível;
    * ``llm``: saída estruturada do ``gpt-5.6-luna`` (prompt ``classificacao_solicitacao``), sobre o
      texto **mascarado** pelo cliente. Se o LLM falhar, cai para ``palavras`` (não derruba).

A classificação **não muda** a categoria da solicitação (o serviço é informado pelo solicitante):
se divergir com confiança alta, vira o alerta interno ``classificacao_divergente`` para o revisor.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from seplag_ia.dominio.contratos import CodigoServico
from seplag_ia.ia.carregador_prompts import carregar_prompt
from seplag_ia.ia.delimitador import delimitar_nao_confiavel
from seplag_ia.ia.llm.registro import RegistroExecucao
from seplag_ia.ia.llm.tipos import ClienteLLM, ErroLLM, Mensagem
from seplag_ia.ia.solicitacao.campos import sem_acento
from seplag_ia.ia.solicitacao.regras import PALAVRAS

MAX_CARACTERES_CLASSIFICACAO = 20_000


class SaidaClassificacao(BaseModel):
    """Formato pedido ao LLM."""

    model_config = ConfigDict(extra="forbid")

    codigo: CodigoServico
    confianca: float = Field(ge=0, le=1)
    justificativa: str = Field(max_length=300)


class Classificacao(BaseModel):
    """Resultado da classificação. ``codigo`` ``None`` = não foi possível classificar."""

    model_config = ConfigDict(frozen=True)

    codigo: CodigoServico | None
    confianca: float = Field(ge=0, le=1)
    metodo: Literal["palavras", "llm"]
    pontuacao: dict[str, int] = Field(default_factory=dict)
    registro: RegistroExecucao | None = None


def classificar_por_palavras(texto: str) -> Classificacao:
    """Pontua cada serviço pelas palavras inteiras encontradas; confiança = fatia do vencedor."""
    t = sem_acento(texto)
    pontos = {
        codigo: sum(len(re.findall(rf"\b{re.escape(p)}\b", t)) for p in palavras)
        for codigo, palavras in PALAVRAS.items()
    }
    pontos = {k: v for k, v in pontos.items() if v}
    if not pontos:
        return Classificacao(codigo=None, confianca=0.0, metodo="palavras")
    melhor = max(pontos, key=lambda k: pontos[k])
    confianca = round(pontos[melhor] / sum(pontos.values()), 2)
    return Classificacao(
        codigo=CodigoServico(melhor), confianca=confianca, metodo="palavras", pontuacao=pontos
    )


def classificar(texto: str, cliente: ClienteLLM | None = None) -> Classificacao:
    """Classifica ``texto`` (descrição + textos extraídos). Nunca levanta por falha do LLM."""
    texto = texto[:MAX_CARACTERES_CLASSIFICACAO]
    por_palavras = classificar_por_palavras(texto)
    if cliente is None or not texto.strip():
        return por_palavras
    prompt = carregar_prompt("classificacao_solicitacao")
    try:
        resposta = cliente.completar_estruturado(
            [
                Mensagem(papel="system", conteudo=prompt.renderizar()),
                Mensagem(papel="user", conteudo=delimitar_nao_confiavel(texto, "solicitacao")),
            ],
            SaidaClassificacao,
            prompt_versao=prompt.prompt_versao,
            temperatura=0,
        )
    except ErroLLM:
        return por_palavras
    saida = resposta.dados
    return Classificacao(
        codigo=saida.codigo,
        confianca=round(saida.confianca, 2),
        metodo="llm",
        pontuacao=por_palavras.pontuacao,
        registro=resposta.registro,
    )
