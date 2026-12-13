"""Fixtures compartilhadas dos testes unitários."""

import json
import logging

import pytest

from seplag_ia.core.logs import LOGGER_RAIZ, FormatadorJson


class _Coletor(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.registros: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.registros.append(record)

    def texto_bruto(self) -> str:
        """Mensagem + ``dados`` de cada registro, ANTES do mascaramento do formatador."""
        partes = []
        for r in self.registros:
            partes.append(r.getMessage())
            partes.append(json.dumps(getattr(r, "dados", {}), ensure_ascii=False, default=str))
        return "\n".join(partes)

    def texto_json(self) -> str:
        """Linhas JSON como sairiam no stdout (com o formatador do projeto)."""
        formatador = FormatadorJson()
        return "\n".join(formatador.format(r) for r in self.registros)

    def mensagens(self) -> list[str]:
        return [r.getMessage() for r in self.registros]


@pytest.fixture
def registros_log():
    """Coleta os registros do logger ``seplag_ia`` (que não propaga para o root/caplog)."""
    logger = logging.getLogger(LOGGER_RAIZ)
    coletor = _Coletor()
    nivel = logger.level
    logger.addHandler(coletor)
    logger.setLevel(logging.DEBUG)
    try:
        yield coletor
    finally:
        logger.removeHandler(coletor)
        logger.setLevel(nivel)
