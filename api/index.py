"""Entrada da Vercel (runtime Python): expõe o ASGI ``app`` da API.

O ``vercel.json`` reescreve todas as rotas para esta função. Se o pacote não
estiver instalado no build, ``src/`` entra no ``sys.path`` (layout src).
"""

import sys
from pathlib import Path

_SRC = Path(__file__).resolve().parent.parent / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from seplag_ia.api.main import app  # noqa: E402

__all__ = ["app"]
