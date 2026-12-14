"""Configuração dos testes da web (Squad Experiência).

A web roda com ``streamlit run web/Inicio.py``, que coloca a pasta ``web/`` no
``sys.path``; por isso os módulos são importados como ``componentes.*`` e
``estilo.*``. Aqui os testes imitam esse comportamento sem alterar o
``pyproject.toml`` (arquivo do Squad Núcleo).
"""

import sys
from pathlib import Path

import httpx
import pytest

PASTA_WEB = Path(__file__).resolve().parents[3] / "web"

if str(PASTA_WEB) not in sys.path:
    sys.path.insert(0, str(PASTA_WEB))


@pytest.fixture(autouse=True)
def _sem_rede(monkeypatch):
    """Nenhum teste da web acessa a rede: o transporte real do httpx falha na hora.

    No Windows, conexão recusada em localhost leva ~4 s por chamada; além de lento, seria rede de
    verdade. `httpx.MockTransport` é outra classe e continua funcionando.
    """

    def bloquear(self, pedido):
        raise RuntimeError(f"teste tentou acessar a rede: {pedido.method} {pedido.url}")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", bloquear)
