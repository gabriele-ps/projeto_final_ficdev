"""Configuração do cliente LLM, lida de variáveis de ambiente (mesmo padrão do ``core.config``).

Variáveis:
    OPENAI_API_KEY: chave da OpenAI (obrigatória só para o cliente real; nunca logada).
    LLM_MODELO: modelo de chat padrão (padrão ``gpt-5.6-luna``).
    LLM_MODELO_EMBEDDING: modelo de embeddings (padrão ``text-embedding-3-small``).
    LLM_TIMEOUT_S: timeout por tentativa em segundos (padrão 30, RF12).
    LLM_TENTATIVAS_EXTRAS: novas tentativas após falha transitória (padrão 2, RF12).
    LLM_PRAZO_TOTAL_S: teto de tempo de uma chamada inteira, somando tentativas, esperas e o
        streaming (padrão 60; a função da Vercel morre aos 300 s).
    LLM_MAX_TOKENS_SAIDA: teto padrão de tokens de saída (``max_completion_tokens``) quando quem
        chama não informa ``max_tokens_saida``. Vazio = sem teto (o do modelo). Nos modelos de
        raciocínio o teto inclui os tokens de raciocínio: um valor baixo trunca a resposta.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from pydantic import BaseModel, ConfigDict, Field, SecretStr


class ConfiguracaoLLM(BaseModel):
    """Configuração imutável do cliente OpenAI. ``repr`` não expõe a chave."""

    model_config = ConfigDict(frozen=True)

    api_key: SecretStr | None = None
    modelo: str = "gpt-5.6-luna"
    modelo_embedding: str = "text-embedding-3-small"
    timeout_s: float = Field(default=30.0, gt=0)
    tentativas_extras: int = Field(default=2, ge=0, le=5)
    prazo_total_s: float = Field(default=60.0, gt=0, le=240)
    tamanho_lote_embeddings: int = Field(default=100, ge=1, le=2048)
    max_tokens_saida: int | None = Field(default=None, ge=1)


def carregar_configuracao_llm(ambiente: Mapping[str, str] | None = None) -> ConfiguracaoLLM:
    """Monta a :class:`ConfiguracaoLLM` a partir de um mapeamento (padrão: ``os.environ``).

    Raises:
        pydantic.ValidationError: valor numérico inválido.
    """
    env = os.environ if ambiente is None else ambiente
    campos: dict[str, object] = {}
    if chave := env.get("OPENAI_API_KEY", "").strip():
        campos["api_key"] = SecretStr(chave)
    if modelo := env.get("LLM_MODELO", "").strip():
        campos["modelo"] = modelo
    if emb := env.get("LLM_MODELO_EMBEDDING", "").strip():
        campos["modelo_embedding"] = emb
    if timeout := env.get("LLM_TIMEOUT_S", "").strip():
        campos["timeout_s"] = timeout
    if extras := env.get("LLM_TENTATIVAS_EXTRAS", "").strip():
        campos["tentativas_extras"] = extras
    if prazo := env.get("LLM_PRAZO_TOTAL_S", "").strip():
        campos["prazo_total_s"] = prazo
    if teto := env.get("LLM_MAX_TOKENS_SAIDA", "").strip():
        campos["max_tokens_saida"] = teto
    return ConfiguracaoLLM.model_validate(campos)
