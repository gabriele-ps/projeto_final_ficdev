"""Tabela de preços de LLM para o cálculo de custo (RNF-QUA-04).

Preços conferidos na tabela oficial da OpenAI (https://openai.com/api/pricing) em 13/12/2026,
vigentes desde 30/07/2026; ``text-embedding-3-small`` conferido no mesmo dia (US$ 0,02 por 1 M de
tokens de entrada, sem custo de saída). Ao mudar um preço, atualize ``VERSAO_TABELA`` e ``conferido``.
Modelos ausentes da tabela geram ``custo_usd=None``: o custo não é inventado. A tabela pode ser
substituída ao construir o cliente.

**Limitação conhecida (#150, item 5):** a transcrição (``gpt-4o-mini-transcribe``) é cobrada por
minuto de áudio, e não há no repositório um preço conferido na tabela oficial nem a duração do
áudio no registro. Por isso ela fica fora da tabela e o custo dessas chamadas é ``None``
(desconhecido) em ``audit.chamada_llm``. Para incluir: conferir o preço oficial, guardar a data aqui
e calcular pelo tempo do áudio (o ``RegistroExecucao`` só tem tokens).
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

VERSAO_TABELA = "2026-07-30-conferida-2026-12-13-r2"  # r2: + text-embedding-3-small
UM_MILHAO = Decimal(1_000_000)


class PrecoModelo(BaseModel):
    """Preço em US$ por 1 milhão de tokens."""

    model_config = ConfigDict(frozen=True)

    entrada_por_1m: float = Field(ge=0)
    saida_por_1m: float = Field(ge=0)
    entrada_cache_por_1m: float | None = Field(
        default=None, ge=0, description="Entrada lida do cache; None = cobra o preço de entrada"
    )
    conferido: bool = Field(default=False, description="True só após conferir na tabela oficial")
    observacao: str = ""


class TabelaPrecos(BaseModel):
    """Preços por modelo, com data/versão de referência."""

    model_config = ConfigDict(frozen=True)

    versao: str = VERSAO_TABELA
    modelos: dict[str, PrecoModelo]

    def custo_usd(
        self, modelo: str, tokens_entrada: int, tokens_saida: int, tokens_entrada_cache: int = 0
    ) -> float | None:
        """Custo em US$ (8 casas) ou ``None`` se o modelo não está na tabela.

        ``tokens_entrada_cache`` é a parte de ``tokens_entrada`` lida do cache (como no ``usage``
        da OpenAI); é limitada a ``tokens_entrada`` e cobrada a ``entrada_cache_por_1m``.
        """
        preco = self.modelos.get(modelo)
        if preco is None:
            return None
        cache = min(max(tokens_entrada_cache, 0), tokens_entrada)
        preco_cache = (
            preco.entrada_por_1m if preco.entrada_cache_por_1m is None else preco.entrada_cache_por_1m
        )
        total = (
            Decimal(str(preco.entrada_por_1m)) * (tokens_entrada - cache)
            + Decimal(str(preco_cache)) * cache
            + Decimal(str(preco.saida_por_1m)) * tokens_saida
        ) / UM_MILHAO
        return float(round(total, 8))


TABELA_PADRAO = TabelaPrecos(
    modelos={
        "gpt-5.6-luna": PrecoModelo(
            entrada_por_1m=0.20,
            saida_por_1m=1.20,
            entrada_cache_por_1m=0.02,
            conferido=True,
            observacao="tabela oficial OpenAI, vigente desde 30/07/2026, conferida em 13/12/2026",
        ),
        "gpt-5.6-terra": PrecoModelo(
            entrada_por_1m=2.0,
            saida_por_1m=12.0,
            conferido=True,
            observacao="tabela oficial OpenAI, vigente desde 30/07/2026, conferida em 13/12/2026",
        ),
        "text-embedding-3-small": PrecoModelo(
            entrada_por_1m=0.02,
            saida_por_1m=0.0,
            conferido=True,
            observacao="tabela oficial OpenAI, conferida em 13/12/2026; embeddings não cobram saída",
        ),
        # gpt-4o-mini-transcribe (cobrança por minuto) fica de fora: sem preço conferido, o custo
        # é None em vez de um número inventado (limitação documentada no topo do módulo).
    }
)
