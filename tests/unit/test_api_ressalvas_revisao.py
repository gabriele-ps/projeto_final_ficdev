"""Regressões dos achados da revisão e do QA da #9."""

import asyncio
import io
import json
import logging

import pytest
from fastapi import BackgroundTasks, Body, Query
from fastapi.testclient import TestClient
from pydantic import BaseModel, field_validator, model_validator

from seplag_ia.api.erros import BASE_TIPO, MENSAGEM_PADRAO, _mensagem_validacao
from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.api.middleware import CorrelacaoMiddleware
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.erros import ErroValidacaoPublica
from seplag_ia.core.logs import LOGGER_RAIZ, FormatadorJson

CPF_FICTICIO = "123.456.789-09"


class Pedido(BaseModel):
    codigo: str

    @field_validator("codigo")
    @classmethod
    def _valida(cls, valor: str) -> str:
        if not valor.startswith("SEP"):
            raise ErroValidacaoPublica("O código deve começar com SEP.")
        return valor


class PedidoQueEcoa(BaseModel):
    codigo: str

    @field_validator("codigo")
    @classmethod
    def _valida(cls, valor: str) -> str:
        raise ValueError(f"código {valor} não existe")  # proibido: interpola o valor


class PessoaNormalizada(BaseModel):
    nome: str

    @field_validator("nome")
    @classmethod
    def _valida(cls, valor: str) -> str:
        raise ValueError(f"nome {valor.upper()} não confere")  # valor normalizado


class PessoaModelo(BaseModel):
    nome: str
    apelido: str

    @model_validator(mode="after")
    def _valida(self):
        raise ValueError(f"{self.nome} e {self.apelido} não combinam")


@pytest.fixture
def cliente():
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste"}))

    @app.get(PREFIXO_V1 + "/_teste/lista")
    def _lista(pagina: int = Query(1, ge=1)):
        return {"pagina": pagina}

    @app.post(PREFIXO_V1 + "/_teste/campos")
    def _campos(
        nome: str = Body(..., embed=True, min_length=3, max_length=5),
        nota: float = Body(..., embed=True, le=10),
        ativo: bool = Body(..., embed=True),
    ):
        return {}

    @app.post(PREFIXO_V1 + "/_teste/pedido")
    def _pedido(pedido: Pedido):
        return {}

    @app.post(PREFIXO_V1 + "/_teste/pedido-ecoa")
    def _pedido_ecoa(pedido: PedidoQueEcoa):
        return {}

    @app.post(PREFIXO_V1 + "/_teste/pessoa-normalizada")
    def _pessoa_normalizada(pessoa: PessoaNormalizada):
        return {}

    @app.post(PREFIXO_V1 + "/_teste/pessoa-modelo")
    def _pessoa_modelo(pessoa: PessoaModelo):
        return {}

    def _tarefa_que_falha():
        raise RuntimeError(f"falha com {CPF_FICTICIO}")

    @app.get(PREFIXO_V1 + "/_teste/background")
    def _background(tarefas: BackgroundTasks):
        tarefas.add_task(_tarefa_que_falha)
        return {"ok": True}

    return TestClient(app, raise_server_exceptions=False)


# ------------------------------------------------------------ item 1: query → 400


def test_query_invalida_da_400_com_erros(cliente):
    resp = cliente.get(PREFIXO_V1 + "/_teste/lista?pagina=xyzw")
    assert resp.status_code == 400
    corpo = resp.json()
    assert corpo["type"] == BASE_TIPO + "requisicao-invalida"
    assert corpo["erros"] == [{"campo": "pagina", "mensagem": "Informe um número inteiro."}]
    assert "xyzw" not in resp.text  # fora do alfabeto hex do correlation_id


def test_query_fora_do_limite_da_400(cliente):
    resp = cliente.get(PREFIXO_V1 + "/_teste/lista?pagina=0")
    assert resp.status_code == 400
    assert resp.json()["erros"][0]["mensagem"] == "Informe um valor maior ou igual a 1."


# ------------------------------------------------------------ item 2: mensagens em PT


def test_corpo_invalido_mensagens_em_portugues(cliente):
    resp = cliente.post(PREFIXO_V1 + "/_teste/campos", json={"nome": "ab", "nota": 11, "ativo": "talvez"})
    assert resp.status_code == 422
    mensagens = {e["campo"]: e["mensagem"] for e in resp.json()["erros"]}
    assert mensagens == {
        "nome": "Use pelo menos 3 caractere(s).",
        "nota": "Informe um valor menor ou igual a 10.",
        "ativo": "Informe verdadeiro ou falso.",
    }
    assert "talvez" not in resp.text


def test_campo_obrigatorio_e_texto_longo(cliente):
    resp = cliente.post(PREFIXO_V1 + "/_teste/campos", json={"nome": "abcdefgh", "ativo": True})
    mensagens = {e["campo"]: e["mensagem"] for e in resp.json()["erros"]}
    assert mensagens == {"nome": "Use no máximo 5 caractere(s).", "nota": "Campo obrigatório."}


def test_value_error_publico_usa_mensagem_do_validador(cliente):
    resp = cliente.post(PREFIXO_V1 + "/_teste/pedido", json={"codigo": "XYZ-1"})
    assert resp.status_code == 422
    assert resp.json()["erros"] == [{"campo": "codigo", "mensagem": "O código deve começar com SEP."}]


def test_value_error_comum_nao_e_repassado(cliente):
    resp = cliente.post(PREFIXO_V1 + "/_teste/pedido-ecoa", json={"codigo": CPF_FICTICIO})
    assert resp.json()["erros"] == [{"campo": "codigo", "mensagem": MENSAGEM_PADRAO}]
    assert CPF_FICTICIO not in resp.text


@pytest.mark.parametrize(
    ("erro", "esperado"),
    [
        ({"type": "float_parsing"}, "Informe um número."),
        ({"type": "greater_than", "ctx": {"gt": 0}}, "Informe um valor maior que 0."),
        ({"type": "less_than", "ctx": {"lt": 5}}, "Informe um valor menor que 5."),
        ({"type": "less_than", "ctx": {"lt": 2.5}}, "Informe um valor menor que 2,5."),
        ({"type": "enum", "ctx": {"expected": "'a' ou 'b'"}}, "Escolha uma das opções: 'a' ou 'b'."),
        ({"type": "literal_error", "ctx": {"expected": "'x'"}}, "Escolha uma das opções: 'x'."),
        ({"type": "json_invalid"}, "O corpo não é um JSON válido."),
        ({"type": "url_parsing"}, MENSAGEM_PADRAO),
        ({"type": "greater_than"}, MENSAGEM_PADRAO),  # ctx ausente
        ({"type": "value_error", "ctx": {"error": ValueError("mensagem comum")}}, MENSAGEM_PADRAO),
        ({"type": "value_error", "ctx": {"error": ErroValidacaoPublica("")}}, MENSAGEM_PADRAO),
        ({"type": "value_error", "ctx": {"error": ErroValidacaoPublica("escreva a@b.com")}}, MENSAGEM_PADRAO),
        (
            {"type": "value_error", "ctx": {"error": ErroValidacaoPublica("Use SEP.")}, "input": "S"},
            "Use SEP.",
        ),
        ({"type": "assertion_error", "ctx": {"error": AssertionError("x")}}, MENSAGEM_PADRAO),
        ({"type": "value_error"}, MENSAGEM_PADRAO),
    ],
)
def test_mensagens_por_tipo(erro, esperado):
    assert _mensagem_validacao(erro) == esperado


def test_value_error_com_valor_normalizado_nao_vaza(cliente):
    resp = cliente.post(PREFIXO_V1 + "/_teste/pessoa-normalizada", json={"nome": "Maria Fictícia"})
    assert resp.status_code == 422
    assert resp.json()["erros"] == [{"campo": "nome", "mensagem": MENSAGEM_PADRAO}]
    assert "MARIA" not in resp.text.upper()


def test_model_validator_nao_vaza(cliente):
    resp = cliente.post(
        PREFIXO_V1 + "/_teste/pessoa-modelo", json={"nome": "Maria Fictícia", "apelido": "Mari"}
    )
    assert resp.status_code == 422
    assert [e["mensagem"] for e in resp.json()["erros"]] == [MENSAGEM_PADRAO]
    assert "Maria" not in resp.text


# ------------------------------------------------------------ item 6: cabeçalhos de segurança


@pytest.mark.parametrize("caminho", ["/health", "/nao-existe"])
def test_cabecalhos_de_seguranca(cliente, caminho):
    resp = cliente.get(caminho)
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert resp.headers["referrer-policy"] == "no-referrer"


# ------------------------------------------------------------ item 4: middleware


def _rodar(app_asgi, scope):
    enviados: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        enviados.append(message)

    asyncio.run(CorrelacaoMiddleware(app_asgi)(scope, receive, send))
    return enviados


def _scope_http():
    return {"type": "http", "method": "GET", "path": "/stream", "headers": [], "query_string": b""}


def test_excecao_depois_do_inicio_encerra_corpo_sem_relancar():
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(FormatadorJson())
    logger = logging.getLogger(LOGGER_RAIZ)
    logger.addHandler(handler)

    async def app_quebra_no_meio(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"parte", "more_body": True})
        raise RuntimeError(f"falha com {CPF_FICTICIO}")

    try:
        enviados = _rodar(app_quebra_no_meio, _scope_http())
    finally:
        logger.removeHandler(handler)

    assert enviados[-1] == {"type": "http.response.body", "body": b"", "more_body": False}
    assert sum(m["type"] == "http.response.start" for m in enviados) == 1
    registros = [json.loads(linha) for linha in buffer.getvalue().splitlines()]
    erro = next(r for r in registros if r["mensagem"] == "excecao_nao_tratada")
    assert erro["excecao"] == "RuntimeError"
    assert CPF_FICTICIO not in buffer.getvalue()
    assert next(r for r in registros if r["mensagem"] == "requisicao")["status"] == 200


def test_escopo_nao_http_passa_direto():
    recebidos = []

    async def app_lifespan(scope, receive, send):
        recebidos.append(scope["type"])
        await send({"type": "lifespan.startup.complete"})

    enviados = _rodar(app_lifespan, {"type": "lifespan"})
    assert recebidos == ["lifespan"]
    assert enviados == [{"type": "lifespan.startup.complete"}]


def test_lifespan_do_app_real(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)  # o lifespan não pode chamar a OpenAI (#244)
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste"}))
    with TestClient(app) as cli:  # o context manager dispara o lifespan
        assert cli.get("/health").status_code == 200


def test_background_task_que_falha_nao_envia_nada_apos_o_fim(cliente, caplog, capsys):
    """Regressão: exceção depois da resposta concluída não gera body extra nem vaza PII."""
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(FormatadorJson())
    logger = logging.getLogger(LOGGER_RAIZ)
    logger.addHandler(handler)
    caplog.set_level(logging.DEBUG)
    try:
        resp = cliente.get(PREFIXO_V1 + "/_teste/background")
    finally:
        logger.removeHandler(handler)
    assert resp.status_code == 200
    assert resp.json() == {"ok": True}
    registros = [json.loads(linha) for linha in buffer.getvalue().splitlines()]
    erro = next(r for r in registros if r["mensagem"] == "excecao_nao_tratada")
    assert erro["excecao"] == "RuntimeError"
    saida = capsys.readouterr()
    for texto in (buffer.getvalue(), caplog.text, saida.out, saida.err, resp.text):
        assert CPF_FICTICIO not in texto
        assert "12345678909" not in texto


def test_middleware_nao_envia_body_apos_o_fim():
    async def app_falha_apos_fim(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok", "more_body": False})
        raise RuntimeError(f"falha com {CPF_FICTICIO}")

    enviados = _rodar(app_falha_apos_fim, _scope_http())
    assert [m["type"] for m in enviados] == ["http.response.start", "http.response.body"]
    assert enviados[-1]["body"] == b"ok"


def test_middleware_ignora_falha_ao_encerrar_corpo():
    async def app_quebra(scope, receive, send):
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("x")

    chamadas = []

    async def receive():
        return {"type": "http.request"}

    async def send(message):
        chamadas.append(message["type"])
        if message["type"] == "http.response.body":
            raise OSError("conexão fechada")

    asyncio.run(CorrelacaoMiddleware(app_quebra)(_scope_http(), receive, send))
    assert chamadas == ["http.response.start", "http.response.body"]
