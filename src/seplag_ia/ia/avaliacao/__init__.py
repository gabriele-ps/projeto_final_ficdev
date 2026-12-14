"""Avaliação do RAG com gabarito reduzido (#61): hit@5, fidelidade de citação e recusa correta.

Veja ``docs/ia/avaliacao.md`` e ``scripts/avaliar.py``.
"""

from seplag_ia.ia.avaliacao.executor import RelatorioAvaliacao, avaliar, montar_rag, responder_rag
from seplag_ia.ia.avaliacao.gabarito import ItemGabarito, carregar_gabarito, gerar_gabarito_reduzido
from seplag_ia.ia.avaliacao.metricas import METAS, CitacaoAvaliada, ResultadoPergunta, calcular_metricas

__all__ = [
    "METAS",
    "CitacaoAvaliada",
    "ItemGabarito",
    "RelatorioAvaliacao",
    "ResultadoPergunta",
    "avaliar",
    "calcular_metricas",
    "carregar_gabarito",
    "gerar_gabarito_reduzido",
    "montar_rag",
    "responder_rag",
]
