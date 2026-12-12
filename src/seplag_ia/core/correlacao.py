"""Identificador de correlação da requisição (RNF-QUA-05).

O valor vive num ``ContextVar`` para que logs e camadas internas o leiam sem
recebê-lo por parâmetro. Formato aceito: UUID canônico (contrato ``format: uuid``).
"""

from __future__ import annotations

import re
import uuid
from contextvars import ContextVar

CABECALHO = "X-Correlation-ID"

_UUID_CANONICO = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

correlation_id_atual: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def gerar() -> str:
    """Gera um correlation_id novo (UUID4)."""
    return str(uuid.uuid4())


def validar_ou_gerar(valor: str | None) -> str:
    """Devolve ``valor`` normalizado se for um UUID canônico; senão, um UUID4 novo.

    Valores ausentes, longos ou fora do formato são descartados (evita injeção em log).
    """
    if valor and len(valor) == 36 and _UUID_CANONICO.fullmatch(valor):
        return valor.lower()
    return gerar()
