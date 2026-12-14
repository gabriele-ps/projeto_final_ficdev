"""Testes do esqueleto da API: /health, correlation_id, RFC 7807, CORS (#9)."""

import io
import json
import logging
import uuid

import pytest
from apoio_auth import servico_teste
from fastapi import Body
from fastapi.testclient import TestClient

import seplag_ia
from seplag_ia.api.erros import BASE_TIPO, MEDIA_TYPE
from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.erros import Conflito, NaoEncontrado, PermissaoNegada, TransicaoInvalida
from seplag_ia.core.logs import LOGGER_RAIZ, FormatadorJson

# Chave fictícia só para testes (≥ 32 bytes); não é segredo.
JWT_SEGREDO_TESTE = "chave-ficticia-de-teste-" + "0" * 16

CID = "0b8f3c2e-5d1a-4c6b-9e7f-112233445566"
ORIGEM = "https://web.exemplo.streamlit.app"
SEGREDO_INTERNO = "senha-do-banco-fake 123.456.789-09"


@pytest.fixture
def app():
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste", "WEB_ORIGEM": ORIGEM}))

    @app.get(PREFIXO_V1 + "/_teste/transicao")
    def _transicao():
        raise TransicaoInvalida("A solicitação está em respondida.", situacao_atual="respondida")

    @app.get(PREFIXO_V1 + "/_teste/conflito")
    def _conflito():
        raise Conflito("Chave de idempotência já usada com outro corpo.")

    @app.get(PREFIXO_V1 + "/_teste/nao-encontrado")
    def _nao_encontrado():
        raise NaoEncontrado("Solicitação não encontrada.")

    @app.get(PREFIXO_V1 + "/_teste/proibido")
    def _proibido():
        raise PermissaoNegada("Seu perfil não permite esta ação.", permissao="minuta:aprovar")

    @app.get(PREFIXO_V1 + "/_teste/quebra")
    def _quebra():
        raise RuntimeError(SEGREDO_INTERNO)

    @app.post(PREFIXO_V1 + "/_teste/eco")
    def _eco(idade: int = Body(..., embed=True), email: str = Body(..., embed=True)):
        return {"ok": True}

    return app


@pytest.fixture
def cliente(app):
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture
def logs():
    """Captura as linhas JSON do logger da aplicação."""
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(FormatadorJson())
    logger = logging.getLogger(LOGGER_RAIZ)
    logger.addHandler(handler)
    yield lambda: [json.loads(linha) for linha in buffer.getvalue().splitlines()]
    logger.removeHandler(handler)


def _assert_problema(resp, status, tipo):
    assert resp.status_code == status
    assert resp.headers["content-type"].startswith(MEDIA_TYPE)
    corpo = resp.json()
    assert corpo["type"] == BASE_TIPO + tipo
    assert corpo["status"] == status
    assert corpo["title"]
    assert corpo["detail"]
    assert corpo["instance"] == resp.request.url.path
    assert corpo["correlation_id"] == resp.headers["X-Correlation-ID"]
    return corpo


def test_health_200_com_versao(cliente):
    resp = cliente.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "versao": seplag_ia.__version__, "ambiente": "teste"}
    uuid.UUID(resp.headers["X-Correlation-ID"])


def test_health_fora_do_v1(cliente):
    assert cliente.get(PREFIXO_V1 + "/health").status_code == 404


def test_versao_correta_sem_pacote_instalado(cliente, monkeypatch):
    """Regressão B1: na Vercel o pacote pode não ter metadados instalados."""
    import importlib.metadata

    def _falha(_):
        raise importlib.metadata.PackageNotFoundError

    monkeypatch.setattr(importlib.metadata, "version", _falha)
    assert cliente.get("/health").json()["versao"] == seplag_ia.__version__


def test_versao_bate_com_metadados_instalados():
    import importlib.metadata

    assert importlib.metadata.version("seplag-ia") == seplag_ia.__version__


def test_correlation_id_propagado(cliente):
    resp = cliente.get("/health", headers={"X-Correlation-ID": CID})
    assert resp.headers["X-Correlation-ID"] == CID


@pytest.mark.parametrize("invalido", ["nao-e-uuid", "x" * 300, "<script>"])
def test_correlation_id_invalido_substituido(cliente, invalido):
    resp = cliente.get("/health", headers={"X-Correlation-ID": invalido})
    novo = resp.headers["X-Correlation-ID"]
    assert novo != invalido
    assert uuid.UUID(novo).version == 4


def test_correlation_id_gerado_e_unico(cliente):
    a = cliente.get("/health").headers["X-Correlation-ID"]
    b = cliente.get("/health").headers["X-Correlation-ID"]
    assert a != b


def test_404_rota_inexistente(cliente):
    corpo = _assert_problema(
        cliente.get("/nao-existe", headers={"X-Correlation-ID": CID}), 404, "nao-encontrado"
    )
    assert corpo["correlation_id"] == CID
    assert corpo["detail"] == "O recurso pedido não existe."


def test_405_preserva_allow(cliente):
    resp = cliente.delete("/health")
    _assert_problema(resp, 405, "metodo-nao-permitido")
    assert "GET" in resp.headers["allow"]


def test_422_sem_ecoar_valores(cliente):
    resp = cliente.post(PREFIXO_V1 + "/_teste/eco", json={"idade": "fulano@exemplo.gov.br"})
    corpo = _assert_problema(resp, 422, "validacao")
    campos = {e["campo"] for e in corpo["erros"]}
    assert campos == {"idade", "email"}
    assert all(set(e) == {"campo", "mensagem"} for e in corpo["erros"])
    assert "fulano" not in resp.text


def test_400_json_malformado(cliente):
    resp = cliente.post(
        PREFIXO_V1 + "/_teste/eco", content=b'{"idade": ', headers={"content-type": "application/json"}
    )
    _assert_problema(resp, 400, "requisicao-invalida")


def test_409_transicao_invalida(cliente):
    corpo = _assert_problema(cliente.get(PREFIXO_V1 + "/_teste/transicao"), 409, "transicao-invalida")
    assert corpo["situacao_atual"] == "respondida"
    assert corpo["title"] == "Transição de estado inválida"


def test_409_conflito(cliente):
    _assert_problema(cliente.get(PREFIXO_V1 + "/_teste/conflito"), 409, "conflito")


def test_404_dominio(cliente):
    corpo = _assert_problema(cliente.get(PREFIXO_V1 + "/_teste/nao-encontrado"), 404, "nao-encontrado")
    assert corpo["detail"] == "Solicitação não encontrada."


def test_403_dominio_com_permissao(cliente):
    corpo = _assert_problema(cliente.get(PREFIXO_V1 + "/_teste/proibido"), 403, "sem-permissao")
    assert corpo["permissao"] == "minuta:aprovar"


def test_500_nao_vaza_detalhe_interno(cliente, logs):
    resp = cliente.get(PREFIXO_V1 + "/_teste/quebra", headers={"X-Correlation-ID": CID})
    corpo = _assert_problema(resp, 500, "erro-interno")
    assert corpo["correlation_id"] == CID
    assert "senha" not in resp.text
    assert "RuntimeError" not in resp.text
    assert "Traceback" not in resp.text
    registros = logs()
    erro = next(r for r in registros if r["mensagem"] == "excecao_nao_tratada")
    assert erro["excecao"] == "RuntimeError"
    assert erro["correlation_id"] == CID
    assert "senha" not in json.dumps(registros)
    acesso = next(r for r in registros if r["mensagem"] == "requisicao")
    assert acesso["status"] == 500


def test_log_de_acesso_estruturado(cliente, logs):
    cliente.get("/health", headers={"X-Correlation-ID": CID})
    acesso = next(r for r in logs() if r["mensagem"] == "requisicao")
    assert acesso["correlation_id"] == CID
    assert acesso["metodo"] == "GET"
    assert acesso["caminho"] == "/health"
    assert acesso["status"] == 200
    assert acesso["duracao_ms"] >= 0
    assert acesso["nivel"] == "INFO"


def test_log_de_acesso_mascara_pii_no_caminho(cliente, logs):
    cliente.get("/consulta/123.456.789-09")
    saida = json.dumps(logs())
    assert "123.456.789-09" not in saida
    assert "/consulta/[CPF]" in saida


def test_cors_preflight_origem_permitida(cliente):
    resp = cliente.options(
        "/health",
        headers={
            "Origin": ORIGEM,
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-Correlation-ID",
        },
    )
    assert resp.status_code == 200
    assert resp.headers["access-control-allow-origin"] == ORIGEM
    assert "access-control-allow-credentials" not in resp.headers
    assert "X-Correlation-ID" in resp.headers


def test_cors_origem_nao_permitida(cliente):
    resp = cliente.options(
        "/health", headers={"Origin": "https://malicioso.exemplo", "Access-Control-Request-Method": "GET"}
    )
    assert resp.status_code == 400
    assert "access-control-allow-origin" not in resp.headers
    resp = cliente.get("/health", headers={"Origin": "https://malicioso.exemplo"})
    assert "access-control-allow-origin" not in resp.headers


def test_cors_expoe_correlation_id(cliente):
    resp = cliente.get("/health", headers={"Origin": ORIGEM})
    assert resp.headers["access-control-allow-origin"] == ORIGEM
    assert "X-Correlation-ID" in resp.headers["access-control-expose-headers"]


def test_docs_desligadas_em_producao():
    cli = TestClient(
        criar_app(
            carregar_configuracao({"AMBIENTE": "producao", "JWT_SEGREDO": JWT_SEGREDO_TESTE}),
            autenticacao=servico_teste(),
        )
    )
    assert cli.get("/docs").status_code == 404
    assert cli.get("/openapi.json").status_code == 404
    assert cli.get("/health").json()["ambiente"] == "producao"


def test_entrada_vercel_exporta_app():
    import importlib.util
    from pathlib import Path

    caminho = Path(__file__).resolve().parents[2] / "api" / "index.py"
    spec = importlib.util.spec_from_file_location("vercel_index", caminho)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    assert modulo.app.title == "API Assistente Inteligente SEPLAG-MT"


def test_vercel_json_reescreve_para_api_index():
    from pathlib import Path

    config = json.loads((Path(__file__).resolve().parents[2] / "vercel.json").read_text(encoding="utf-8"))
    assert {"source": "/(.*)", "destination": "/api/index"} in config["rewrites"]


def test_logger_seplag_nao_propaga():
    assert logging.getLogger("seplag_ia").propagate is False
