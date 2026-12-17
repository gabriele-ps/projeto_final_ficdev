"""QA da issue #9: respostas contra o contrato (schemas Problema/Saude) e casos de borda.

Os schemas abaixo são cópia fiel de ``components.schemas`` de ``contracts/openapi.yaml``
(``Problema`` e ``Saude``); validar com ``jsonschema`` evita depender do YAML nos testes.
Sem rede, sem relógio, dados fictícios.
"""

import asyncio
import io
import json
import logging

import pytest
from apoio_auth import servico_teste
from fastapi import Body
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.correlacao import validar_ou_gerar
from seplag_ia.core.logs import LOGGER_RAIZ, FormatadorJson

# Chave fictícia só para testes (≥ 32 bytes); não é segredo.
JWT_SEGREDO_TESTE = "chave-ficticia-de-teste-" + "0" * 16

CID = "0b8f3c2e-5d1a-4c6b-9e7f-112233445566"
ORIGEM = "https://web.exemplo.streamlit.app"
CPF_FICTICIO = "999.456.789-65"

SCHEMA_PROBLEMA = {
    "type": "object",
    "required": ["type", "title", "status", "correlation_id"],
    "properties": {
        "type": {"type": "string", "format": "uri"},
        "title": {"type": "string"},
        "status": {"type": "integer", "minimum": 400, "maximum": 599},
        "detail": {"type": "string"},
        "instance": {"type": "string"},
        "correlation_id": {"type": "string", "format": "uuid"},
        "erros": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["campo", "mensagem"],
                "properties": {"campo": {"type": "string"}, "mensagem": {"type": "string"}},
            },
        },
    },
    "additionalProperties": True,
}
SCHEMA_SAUDE = {
    "type": "object",
    "required": ["status", "versao"],
    "properties": {
        "status": {"enum": ["ok", "degradado"]},
        "versao": {"type": "string"},
        "banco": {"enum": ["ok", "indisponivel"]},
    },
}


def _erros_schema(schema: dict, corpo: dict) -> list[str]:
    validador = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    return [e.message for e in validador.iter_errors(corpo)]


@pytest.fixture
def app():
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste", "WEB_ORIGEM": ORIGEM}))

    @app.post(PREFIXO_V1 + "/_teste/cpf")
    def _cpf(cpf: int = Body(..., embed=True)):
        return {}

    @app.get(PREFIXO_V1 + "/_teste/lista")
    def _lista(pagina: int = 1):
        return {}

    @app.get(PREFIXO_V1 + "/_teste/quebra")
    def _quebra():
        raise RuntimeError(f"falha com {CPF_FICTICIO}")

    return app


@pytest.fixture
def cliente(app):
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def logs():
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(FormatadorJson())
    logger = logging.getLogger(LOGGER_RAIZ)
    logger.addHandler(handler)
    yield buffer
    logger.removeHandler(handler)


# --------------------------------------------------------------- contrato


def test_health_bate_com_schema_saude(cliente):
    resp = cliente.get("/health")
    assert _erros_schema(SCHEMA_SAUDE, resp.json()) == []


@pytest.mark.parametrize(
    ("metodo", "caminho", "kwargs", "status"),
    [
        ("get", "/nao-existe", {}, 404),
        ("delete", "/health", {}, 405),
        ("post", PREFIXO_V1 + "/_teste/cpf", {"json": {"cpf": "abc"}}, 422),
        (
            "post",
            PREFIXO_V1 + "/_teste/cpf",
            {"content": b'{"cpf": ', "headers": {"content-type": "application/json"}},
            400,
        ),
        ("get", PREFIXO_V1 + "/_teste/lista?pagina=abc", {}, 400),
        ("get", PREFIXO_V1 + "/_teste/quebra", {}, 500),
    ],
)
def test_erros_batem_com_schema_problema(cliente, metodo, caminho, kwargs, status):
    resp = getattr(cliente, metodo)(caminho, **kwargs)
    assert resp.status_code == status
    assert _erros_schema(SCHEMA_PROBLEMA, resp.json()) == []
    assert resp.headers["content-type"].startswith("application/problem+json")


# --------------------------------------------------------------- correlation_id


def test_correlation_id_maiusculo_e_normalizado(cliente):
    resp = cliente.get("/health", headers={"X-Correlation-ID": CID.upper()})
    assert resp.headers["X-Correlation-ID"] == CID


def test_correlation_id_vazio_gera_novo(cliente):
    resp = cliente.get("/health", headers={"X-Correlation-ID": ""})
    assert resp.status_code == 200
    assert resp.headers["X-Correlation-ID"] != ""
    assert len(resp.headers["X-Correlation-ID"]) == 36


def test_correlation_id_de_10kb_e_descartado(cliente):
    resp = cliente.get("/health", headers={"X-Correlation-ID": "a" * 10_240})
    assert resp.status_code == 200
    assert len(resp.headers["X-Correlation-ID"]) == 36


@pytest.mark.parametrize(
    "valor",
    [CID + "\r\nSet-Cookie: x=1", CID + "\n", "\r\n" + CID, CID[:-1] + "\r"],
)
def test_correlation_id_com_crlf_nunca_e_ecoado(valor):
    """Injeção de cabeçalho: valor com CR/LF é descartado, nunca devolvido."""
    novo = validar_ou_gerar(valor)
    assert "\r" not in novo
    assert "\n" not in novo
    assert novo != valor
    assert len(novo) == 36


def test_correlation_id_crlf_chega_ao_middleware_e_nao_vaza_na_resposta(app):
    """Chega pelo ASGI cru (o cliente HTTP recusaria CRLF); a resposta não contém o valor."""
    enviadas: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(msg):
        enviadas.append(msg)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/health",
        "raw_path": b"/health",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"x-correlation-id", b"abc\r\nSet-Cookie: x=1")],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
    }
    asyncio.run(app(scope, receive, send))
    inicio = next(m for m in enviadas if m["type"] == "http.response.start")
    cabecalhos = {k.decode().lower(): v.decode() for k, v in inicio["headers"]}
    assert "set-cookie" not in cabecalhos
    assert "\r" not in cabecalhos["x-correlation-id"]
    assert len(cabecalhos["x-correlation-id"]) == 36


# --------------------------------------------------------------- CORS


def test_cors_preflight_metodo_nao_permitido(cliente):
    resp = cliente.options("/health", headers={"Origin": ORIGEM, "Access-Control-Request-Method": "TRACE"})
    assert resp.status_code == 400
    assert "TRACE" not in resp.headers.get("access-control-allow-methods", "")
    assert "X-Correlation-ID" in resp.headers


def test_cors_preflight_cabecalho_nao_permitido(cliente):
    resp = cliente.options(
        "/health",
        headers={
            "Origin": ORIGEM,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Cabecalho-Estranho",
        },
    )
    assert resp.status_code == 400
    assert "X-Correlation-ID" in resp.headers


def test_cors_nunca_usa_curinga(cliente):
    resp = cliente.get("/health", headers={"Origin": ORIGEM})
    assert resp.headers["access-control-allow-origin"] == ORIGEM
    assert resp.headers["access-control-allow-origin"] != "*"


# --------------------------------------------------------------- vazamento


def test_422_nao_ecoa_cpf_no_corpo_nem_no_log(cliente, logs):
    resp = cliente.post(PREFIXO_V1 + "/_teste/cpf", json={"cpf": CPF_FICTICIO})
    assert resp.status_code == 422
    assert CPF_FICTICIO not in resp.text
    assert "123456789" not in resp.text
    assert CPF_FICTICIO not in logs.getvalue()


def test_500_nao_vaza_cpf_da_excecao_no_corpo_nem_no_log(cliente, logs):
    resp = cliente.get(PREFIXO_V1 + "/_teste/quebra", headers={"X-Correlation-ID": CID})
    assert resp.status_code == 500
    assert resp.headers["X-Correlation-ID"] == CID
    assert CPF_FICTICIO not in resp.text
    assert "Traceback" not in resp.text
    assert CPF_FICTICIO not in logs.getvalue()
    assert "Traceback" not in logs.getvalue()


def test_log_json_nunca_contem_pii_em_nenhum_campo(cliente, logs):
    cliente.get("/consulta/fulano.teste@exemplo.gov.br/65999991234")
    cliente.get("/consulta/" + CPF_FICTICIO)
    linhas = [json.loads(linha) for linha in logs.getvalue().splitlines()]
    assert linhas
    texto = json.dumps(linhas)
    assert "fulano.teste@exemplo.gov.br" not in texto
    assert CPF_FICTICIO not in texto
    assert "65999991234" not in texto


# --------------------------------------------------------------- docs por ambiente


@pytest.mark.parametrize(("ambiente", "esperado"), [("desenvolvimento", 200), ("producao", 404)])
def test_docs_e_openapi_por_ambiente(ambiente, esperado):
    cli = TestClient(
        criar_app(
            carregar_configuracao({"AMBIENTE": ambiente, "JWT_SEGREDO": JWT_SEGREDO_TESTE}),
            autenticacao=servico_teste(),
        )
    )
    assert cli.get("/docs").status_code == esperado
    assert cli.get("/openapi.json").status_code == esperado
    assert cli.get("/health").status_code == 200
