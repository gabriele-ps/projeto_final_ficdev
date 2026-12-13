"""Tabela de preços de LLM para o cálculo de custo (RNF-QUA-04).

ATENÇÃO — valores PROVISÓRIOS. Nenhum preço abaixo foi conferido na tabela oficial da OpenAI.
Antes de usar números de custo no relatório técnico, confira em https://openai.com/api/pricing
e atualize ``VERSAO_TABELA`` e ``conferido``. Modelos ausentes da tabela geram ``custo_usd=None``
(o custo não é inventado). A tabela pode ser substituída ao construir o cliente.
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

VERSAO_TABELA = "2026-12-12-provisoria"
UM_MILHAO = Decimal(1_000_000)


class PrecoModelo(BaseModel):
    """Preço em US$ por 1 milhão de tokens."""

    model_config = ConfigDict(frozen=True)

    entrada_por_1m: float = Field(ge=0)
    saida_por_1m: float = Field(ge=0)
    conferido: bool = Field(default=False, description="True só após conferir na tabela oficial")
    observacao: str = ""


class TabelaPrecos(BaseModel):
    """Preços por modelo, com data/versão de referência."""

    model_config = ConfigDict(frozen=True)

    versao: str = VERSAO_TABELA
    modelos: dict[str, PrecoModelo]

    def custo_usd(self, modelo: str, tokens_entrada: int, tokens_saida: int) -> float | None:
        """Custo em US$ (8 casas) ou ``None`` se o modelo não está na tabela."""
        preco = self.modelos.get(modelo)
        if preco is None:
            return None
        total = (
            Decimal(str(preco.entrada_por_1m)) * tokens_entrada
            + Decimal(str(preco.saida_por_1m)) * tokens_saida
        ) / UM_MILHAO
        return float(round(total, 8))


TABELA_PADRAO = TabelaPrecos(
    modelos={
        # Provisório: mesma ordem de grandeza usada no protótipo anterior (gpt-4o-mini). Conferir.
        "gpt-5.6-luna": PrecoModelo(
            entrada_por_1m=0.15,
            saida_por_1m=0.60,
            observacao="provisório, herdado do protótipo anterior; conferir",
        ),
        # Provisório: referência pública do text-embedding-3-small. Conferir.
        "text-embedding-3-small": PrecoModelo(
            entrada_por_1m=0.02, saida_por_1m=0.0, observacao="provisório; conferir"
        ),
        # gpt-5.6-terra e gpt-4o-mini-transcribe (cobrança por minuto) ficam de fora: sem preço
        # conferido, o custo é None em vez de um número inventado.
    }
)
