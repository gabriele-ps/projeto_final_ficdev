"""Configuração da aplicação lida de variáveis de ambiente.

Usa só Pydantic v2 + ``os.environ`` (pydantic-settings não está na stack, ADR-001).
Este módulo **não** carrega ``.env``: em desenvolvimento use ``uvicorn --env-file .env``;
na Vercel as variáveis vêm do painel do projeto.

Variáveis:
    AMBIENTE: ``desenvolvimento`` (padrão), ``teste``, ``preview`` ou ``producao``. Na Vercel
        (``VERCEL`` ou ``VERCEL_ENV`` presentes) é obrigatória: sem ela a API não sobe, em vez
        de cair em ``desenvolvimento`` com chave efêmera e persistência em memória (fail-closed).
    WEB_ORIGEM: origens permitidas no CORS, separadas por vírgula
        (padrão ``http://localhost:8501``). ``*`` é recusado.
    NIVEL_LOG: nível do log (padrão ``INFO``).
    JWT_SEGREDO: chave HS256 dos access tokens (≥ 32 bytes). Obrigatória em ``preview`` e
        ``producao``; em ``desenvolvimento``/``teste``, se faltar, a API usa uma chave efêmera
        (ver ``core.seguranca.tokens``). Guardada como ``SecretStr`` (não aparece em repr/log).
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from typing import Literal

from pydantic import BaseModel, ConfigDict, SecretStr, field_validator

Ambiente = Literal["desenvolvimento", "teste", "preview", "producao"]

ORIGEM_PADRAO = "http://localhost:8501"
MARCAS_DE_HOSPEDAGEM = ("VERCEL", "VERCEL_ENV")
"""Variáveis que a Vercel define em toda implantação: com elas, ``AMBIENTE`` é obrigatória."""


class ErroConfiguracao(ValueError):
    """Configuração que não permite subir a API com segurança."""


class Configuracao(BaseModel):
    """Configuração imutável da API."""

    model_config = ConfigDict(frozen=True)

    ambiente: Ambiente = "desenvolvimento"
    web_origens: tuple[str, ...] = (ORIGEM_PADRAO,)
    nivel_log: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    jwt_segredo: SecretStr | None = None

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


def carregar_configuracao(ambiente: Mapping[str, str] | None = None) -> Configuracao:
    """Monta a :class:`Configuracao` a partir de um mapeamento (padrão: ``os.environ``).

    Raises:
        pydantic.ValidationError: valor inválido (ex.: ``WEB_ORIGEM=*``).
        ErroConfiguracao: hospedado na Vercel sem ``AMBIENTE`` definido.
    """
    env = os.environ if ambiente is None else ambiente
    hospedado = any(env.get(nome, "").strip() for nome in MARCAS_DE_HOSPEDAGEM)
    if hospedado and not env.get("AMBIENTE", "").strip():
        raise ErroConfiguracao("AMBIENTE é obrigatória na Vercel (preview ou producao).")
    return Configuracao(
        ambiente=env.get("AMBIENTE", "desenvolvimento").strip().lower(),
        web_origens=_separar_origens(env.get("WEB_ORIGEM", ORIGEM_PADRAO)),
        nivel_log=env.get("NIVEL_LOG", "INFO").strip().upper(),
        jwt_segredo=env.get("JWT_SEGREDO", "").strip() or None,
    )
