"""Limites de tempo e de upload da web (pedido do Squad Dados, 15/12): a tela não desiste antes da API.

Sem rede: o `httpx.MockTransport` recebe o pedido e o timeout usado fica em `extensions["timeout"]`.
"""

import tomllib

import httpx
from cliente_api import TAMANHO_MAXIMO_ANEXO, TIMEOUT_CHAT, TIMEOUT_PADRAO, TIMEOUT_RELATORIO
from test_web_cliente_api import RAIZ, cliente_http

ID = "11111111-1111-4111-8111-111111111111"
FILTROS = {"inicio": "2026-11-01", "fim": "2026-11-30"}


def _leitura(timeout: dict) -> float:
    return timeout["read"]


def test_chat_e_relatorio_esperam_180_segundos():
    assert TIMEOUT_CHAT.read == 180.0
    assert TIMEOUT_RELATORIO.read == 180.0
    assert TIMEOUT_PADRAO.read == 10.0


def test_gerar_e_regerar_relatorio_usam_o_timeout_longo_e_o_resto_o_padrao():
    usados: dict[str, float] = {}

    def rota(pedido: httpx.Request) -> httpx.Response:
        usados[f"{pedido.method} {pedido.url.path}"] = _leitura(pedido.extensions["timeout"])
        return httpx.Response(200, json={})

    cliente = cliente_http(rota)
    cliente.relatorios_gerar(FILTROS, "chave-de-teste-0123456789")
    cliente.relatorios_regerar(ID)
    cliente.relatorios_obter(ID)
    assert usados == {
        "POST /v1/relatorios": 180.0,
        f"POST /v1/relatorios/{ID}/regeracao": 180.0,
        f"GET /v1/relatorios/{ID}": 10.0,
    }


def test_limite_de_upload_do_streamlit_e_o_mesmo_da_api():
    config = tomllib.loads((RAIZ / ".streamlit" / "config.toml").read_text(encoding="utf-8"))
    assert config["server"]["maxUploadSize"] * 1024 * 1024 == TAMANHO_MAXIMO_ANEXO
