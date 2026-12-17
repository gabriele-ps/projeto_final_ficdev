"""Logs estruturados em JSON com correlation_id e PII mascarada (CONTRIBUTING.md §3).

Uso::

    configurar_logs("INFO")
    log = logging.getLogger("seplag_ia.api")
    log.info("requisicao", extra={"dados": {"status": 200}})

Toda string (mensagem e valores de ``dados``) passa por :func:`mascarar`.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from seplag_ia.core.correlacao import correlation_id_atual
from seplag_ia.core.privacidade import mascarar

LOGGER_RAIZ = "seplag_ia"


def _limpar(valor: Any) -> Any:
    if isinstance(valor, str):
        return mascarar(valor)
    if isinstance(valor, dict):
        return {str(k): _limpar(v) for k, v in valor.items()}
    if isinstance(valor, list | tuple):
        return [_limpar(v) for v in valor]
    if isinstance(valor, int | float | bool) or valor is None:
        return valor
    return mascarar(str(valor))


class FormatadorJson(logging.Formatter):
    """Formata cada registro como uma linha JSON."""

    def format(self, record: logging.LogRecord) -> str:
        registro: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(),
            "nivel": record.levelname,
            "logger": record.name,
            "mensagem": mascarar(record.getMessage()),
            "correlation_id": correlation_id_atual.get(),
        }
        dados = getattr(record, "dados", None)
        if isinstance(dados, dict):
            registro.update(_limpar(dados))
        if record.exc_info and record.exc_info[0] is not None:
            # Só o tipo da exceção: a mensagem e o stacktrace podem conter dado pessoal.
            registro["excecao"] = record.exc_info[0].__name__
        return json.dumps(registro, ensure_ascii=False)


def configurar_logs(nivel: str = "INFO") -> logging.Logger:
    """Configura o logger ``seplag_ia`` com saída JSON em stdout (idempotente)."""
    logger = logging.getLogger(LOGGER_RAIZ)
    logger.setLevel(nivel)
    logger.propagate = False
    if not any(getattr(h, "_seplag_json", False) for h in logger.handlers):
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(FormatadorJson())
        handler._seplag_json = True  # type: ignore[attr-defined]
        logger.addHandler(handler)
    return logger
