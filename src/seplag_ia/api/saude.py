"""Rota operacional ``GET /health`` (fora do prefixo /v1, contrato §decisão 5)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

import seplag_ia
from seplag_ia.core.config import Ambiente

router = APIRouter(tags=["health"])


class Saude(BaseModel):
    """Schema ``Saude`` do contrato (+ ``ambiente``)."""

    status: Literal["ok", "degradado"]
    versao: str
    ambiente: Ambiente


def versao_api() -> str:
    """Versão da API: fonte única em ``seplag_ia.__version__``.

    O pyproject lê a versão do mesmo atributo (``dynamic = ["version"]``), então
    ``importlib.metadata.version("seplag-ia")`` devolve o mesmo valor quando instalado.
    Não depende de metadados do pacote: funciona na Vercel mesmo sem ``pip install``.
    """
    return seplag_ia.__version__


@router.get("/health", response_model=Saude, operation_id="health", summary="Saúde da API e versão")
def health(request: Request) -> Saude:
    """Sem dependência de banco: responde rápido mesmo com o Neon frio (permissão: ``publico``)."""
    return Saude(status="ok", versao=versao_api(), ambiente=request.app.state.config.ambiente)
