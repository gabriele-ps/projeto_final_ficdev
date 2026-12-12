"""Rota operacional ``GET /health`` (fora do prefixo /v1, contrato §decisão 5)."""

from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version
from typing import Literal

from fastapi import APIRouter, Request
from pydantic import BaseModel

router = APIRouter(tags=["health"])


class Saude(BaseModel):
    """Schema ``Saude`` do contrato (+ ``ambiente``)."""

    status: Literal["ok", "degradado"]
    versao: str
    ambiente: str


def versao_instalada() -> str:
    """Versão do pacote ``seplag-ia`` instalado (pyproject), ou ``desconhecida``."""
    try:
        return version("seplag-ia")
    except PackageNotFoundError:
        return "desconhecida"


@router.get("/health", response_model=Saude, operation_id="health", summary="Saúde da API e versão")
def health(request: Request) -> Saude:
    """Sem dependência de banco: responde rápido mesmo com o Neon frio (permissão: ``publico``)."""
    return Saude(status="ok", versao=versao_instalada(), ambiente=request.app.state.config.ambiente)
