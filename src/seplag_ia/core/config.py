"""Configuração da aplicação lida de variáveis de ambiente.

Usa só Pydantic v2 + ``os.environ`` (pydantic-settings não está na stack, ADR-001).
Este módulo **não** carrega ``.env``: em desenvolvimento use ``uvicorn --env-file .env``.

Variáveis:
    AMBIENTE: ``desenvolvimento`` (padrão), ``teste``, ``preview`` ou ``producao``.
    WEB_ORIGEM: origens permitidas no CORS, separadas por vírgula
        (padrão ``http://localhost:8501``). ``*`` é recusado.
    NIVEL_LOG: nível do log (padrão ``INFO``).
    JWT_SEGREDO: chave HS256 dos access tokens (≥ 32 bytes). Obrigatória em ``preview`` e
        ``producao``; em ``desenvolvimento``/``teste``, se faltar, a API usa uma chave efêmera
        (ver ``core.seguranca.tokens``). Guardada como ``SecretStr`` (não aparece em repr/log).
    DATABASE_URL: Postgres (``postgresql://`` ou ``postgresql+psycopg://``). Com ela, autenticação
        e solicitações usam os repositórios Postgres; sem ela, em ``desenvolvimento``/``teste``,
        ficam em memória (em ``preview``/``producao`` sem banco, as rotas respondem 503).
        Guardada como ``SecretStr``.
    DATABASE_PAPEL: papel que a API assume em cada conexão (padrão ``seplag_app``, o papel de
        direitos mínimos das migrações). Vazio = o do próprio usuário da URL (não recomendado).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr, field_validator

Ambiente = Literal["desenvolvimento", "teste", "preview", "producao"]

ORIGEM_PADRAO = "http://localhost:8501"
AMBIENTES_PUBLICADOS = frozenset({"preview", "producao"})
"""Ambientes acessíveis de fora: exigem persistência e segredos de verdade."""


class Configuracao(BaseModel):
    """Configuração imutável da API."""

    model_config = ConfigDict(frozen=True)

    ambiente: Ambiente = "desenvolvimento"
    web_origens: tuple[str, ...] = (ORIGEM_PADRAO,)
    nivel_log: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    jwt_segredo: SecretStr | None = None
    database_url: SecretStr | None = None
    database_papel: str | None = "seplag_app"

    @field_validator("web_origens")
    @classmethod
    def _sem_curinga(cls, origens: tuple[str, ...]) -> tuple[str, ...]:
        if not origens:
            raise ValueError("WEB_ORIGEM precisa de ao menos uma origem")
        for origem in origens:
            if origem == "*" or not origem.startswith(("http://", "https://")):
                raise ValueError(f"origem de CORS inválida: {origem!r} (use http(s)://host[:porta])")
        return origens


def _separar_origens(valor: str) -> tuple[str, ...]:
    return tuple(o.strip().rstrip("/") for o in valor.split(",") if o.strip())


def resolver_ambiente(env: Mapping[str, str]) -> str:
    """``AMBIENTE`` efetivo: o declarado (sem espaços, minúsculo) ou ``desenvolvimento``."""
    return env.get("AMBIENTE", "").strip().lower() or "desenvolvimento"


def carregar_configuracao(ambiente: Mapping[str, str] | None = None) -> Configuracao:
    """Monta a :class:`Configuracao` a partir de um mapeamento (padrão: ``os.environ``).

    Raises:
        pydantic.ValidationError: valor inválido (ex.: ``WEB_ORIGEM=*``).
    """
    env = os.environ if ambiente is None else ambiente
    return Configuracao(
        ambiente=resolver_ambiente(env),
        web_origens=_separar_origens(env.get("WEB_ORIGEM", ORIGEM_PADRAO)),
        nivel_log=env.get("NIVEL_LOG", "INFO").strip().upper(),
        jwt_segredo=env.get("JWT_SEGREDO", "").strip() or None,
        database_url=env.get("DATABASE_URL", "").strip() or None,
        database_papel=env.get("DATABASE_PAPEL", "seplag_app").strip() or None,
    )
