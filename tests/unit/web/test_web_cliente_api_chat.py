"""`web/cliente_api.py` do chat (#66): MOCK válido contra o contrato 1.4.1, SSE e feedback.

Sem rede: o cliente HTTP usa `httpx.MockTransport`. Dados FICTÍCIOS de `web/mock/assistente.json`.
"""

import json
import threading
from pathlib import Path

import httpx
import pytest
import yaml
from cliente_api import (
    PERFIS,
    TIPOS_EVENTO_CHAT,
    ClienteHttp,
    ClienteMock,
    ErroApi,
    ler_eventos_sse,
)
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

RAIZ = Path(__file__).resolve().parents[3]
CORRELACAO = "0b8f3c2e-5d1a-4c6b-9e7f-112233445566"
PREFIXO = "https://seplag-ia.exemplo.gov.br/problemas/"
CONVERSA_ID = "6f1c2a3b-4d5e-4f60-8a71-0b2c3d4e5f61"  # semente do solicitante
MENSAGEM_ID = "7a2d3e4f-5a6b-4c7d-8e9f-1a2b3c4d5e02"
LISTA = "/paths/~1v1~1conversas/get/responses/200/content/application~1json/schema"
MENSAGENS = (
    "/paths/~1v1~1conversas~1{conversa_id}~1mensagens/get/responses/200/content/application~1json/schema"
)


@pytest.fixture(autouse=True)
def _sem_pausa(monkeypatch):
    monkeypatch.setattr(ClienteMock, "PAUSA_STREAMING_S", 0)


@pytest.fixture(scope="module")
def documento() -> dict:
    return yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def contrato(documento) -> Registry:
    recurso = Resource.from_contents(documento, default_specification=DRAFT202012)
    return Registry().with_resource("urn:openapi", recurso)


def validar(contrato: Registry, instancia, ponteiro: str) -> None:
    validador = Draft202012Validator(
        {"$ref": f"urn:openapi#{ponteiro}"},
        registry=contrato,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )
    validador.validate(instancia)


def schema(nome: str) -> str:
    return f"/components/schemas/{nome}"


def cliente(perfil: str = "solicitante", estado: dict | None = None) -> ClienteMock:
    return ClienteMock(ClienteMock.entrar_como(perfil), estado={} if estado is None else estado)


# ------------------------------------------------------------------ MOCK × contrato
@pytest.mark.parametrize("perfil", PERFIS)
def test_mock_conversas_e_mensagens_validas_contra_o_contrato(contrato, perfil):
    mock = cliente(perfil)
    for arquivadas in (False, True):
        pagina = mock.conversas_listar(arquivadas=arquivadas)
        validar(contrato, pagina, LISTA)
        for conversa in pagina["itens"]:
            validar(contrato, conversa, schema("Conversa"))
            validar(contrato, mock.mensagens_listar(conversa["id"]), MENSAGENS)
    nova = mock.conversas_criar(tags=["SEP07"])
    validar(contrato, nova, schema("Conversa"))
    eventos = list(mock.mensagens_enviar(nova["id"], {"texto": "Como peço licença para capacitação?"}))
    for evento in eventos:
        validar(contrato, evento, schema("EventoChat"))
    mensagens = mock.mensagens_listar(nova["id"])
    validar(contrato, mensagens, MENSAGENS)
    for mensagem in mensagens["itens"]:
        validar(contrato, mensagem, schema("Mensagem"))


def test_mock_transmite_na_ordem_do_contrato_e_cita_o_acervo_ficticio(contrato):
    mock = cliente()
    conversa = mock.conversas_criar(tags=["SEP02"])
    eventos = list(mock.mensagens_enviar(conversa["id"], {"texto": "Qual o prazo para tomar posse?"}))
    tipos = [e["tipo"] for e in eventos]
    assert tipos[0] == "inicio" and tipos[-2:] == ["citacoes", "fim"]
    assert tipos.count("delta") > 3  # vários pedaços: o streaming aparece na tela
    assert set(tipos) <= set(TIPOS_EVENTO_CHAT)
    texto = "".join(e["texto"] for e in eventos if e["tipo"] == "delta")
    assert "FICTÍCIA" in texto and "[1]" in texto
    citacoes = eventos[-2]["citacoes"]
    assert citacoes and all(c["url"].startswith("https://example.org/") for c in citacoes)
    fim = eventos[-1]
    assert (fim["teve_evidencia"], fim["oferta_solicitacao"], fim["servico_sugerido"]) == (
        True,
        False,
        "SEP02",
    )
    assert fim["mensagem_id"] == eventos[0]["mensagem_id"]
    assert mock.conversas_obter(conversa["id"])["titulo"] == "Qual o prazo para tomar posse?"


def test_mock_fora_do_acervo_responde_nao_encontrei_com_oferta():
    mock = cliente()
    conversa = mock.conversas_criar(tags=["SEP09"])
    eventos = list(
        mock.mensagens_enviar(conversa["id"], {"texto": "Pergunta sem resposta?", "tags": ["SEP09"]})
    )
    texto = "".join(e["texto"] for e in eventos if e["tipo"] == "delta")
    assert texto.startswith("Não encontrei isso nas fontes oficiais que consulto.")
    assert eventos[-2]["citacoes"] == []
    fim = eventos[-1]
    assert (fim["teve_evidencia"], fim["oferta_solicitacao"], fim["servico_sugerido"]) == (
        False,
        True,
        "SEP09",
    )
    guardada = mock.mensagens_listar(conversa["id"])["itens"][-1]
    assert guardada["papel"] == "assistente" and guardada["teve_evidencia"] is False


def test_mock_renomeia_fixa_arquiva_e_exclui(contrato):
    mock = cliente()
    conversa = mock.conversas_criar()
    assert mock.conversas_atualizar(conversa["id"], {"titulo": "Novo nome"})["titulo"] == "Novo nome"
    mock.conversas_atualizar(conversa["id"], {"fixada": True})
    assert mock.conversas_listar()["itens"][0]["id"] == conversa["id"]  # fixadas primeiro
    validar(contrato, mock.conversas_atualizar(conversa["id"], {"arquivada": True}), schema("Conversa"))
    assert conversa["id"] in [c["id"] for c in mock.conversas_listar(arquivadas=True)["itens"]]
    assert conversa["id"] not in [c["id"] for c in mock.conversas_listar()["itens"]]
    for corpo in ({}, {"titulo": ""}, {"titulo": "x" * 121}):
        with pytest.raises(ErroApi) as erro:
            mock.conversas_atualizar(conversa["id"], corpo)
        assert erro.value.status == 422
    mock.conversas_excluir(conversa["id"])
    with pytest.raises(ErroApi) as erro:
        mock.conversas_obter(conversa["id"])
    assert erro.value.status == 404


def test_mock_conversa_de_outra_pessoa_responde_404():
    estado: dict = {}
    conversa = cliente("solicitante", estado).conversas_criar()
    intruso = cliente("atendente", estado)
    for chamada in (
        lambda: intruso.conversas_obter(conversa["id"]),
        lambda: intruso.mensagens_listar(conversa["id"]),
        lambda: next(intruso.mensagens_enviar(conversa["id"], {"texto": "oi"})),
        lambda: intruso.conversas_excluir(conversa["id"]),
    ):
        with pytest.raises(ErroApi) as erro:
            chamada()
        assert erro.value.status == 404


def test_mock_valida_a_mensagem_como_a_api():
    mock = cliente()
    conversa = mock.conversas_criar()
    for entrada in (
        {"texto": "   "},
        {"texto": "x" * 4001},
        {"texto": "ok", "tags": ["SEP01", "SEP02", "SEP03", "SEP04"]},
    ):
        with pytest.raises(ErroApi) as erro:
            next(mock.mensagens_enviar(conversa["id"], entrada))
        assert erro.value.status == 422


def test_mock_feedback_valido_substitui_o_anterior(contrato):
    estado: dict = {}
    mock = cliente(estado=estado)
    for feedback in (
        {"avaliacao": "positivo"},
        {"avaliacao": "negativo", "motivo": "incompleta", "comentario": "Faltou o prazo."},
    ):
        validar(contrato, feedback, schema("Feedback"))
        mock.mensagens_registrar_feedback(CONVERSA_ID, MENSAGEM_ID, feedback)
    guardada = mock.mensagens_listar(CONVERSA_ID)["itens"][-1]
    assert guardada["feedback"]["motivo"] == "incompleta"
    validar(contrato, guardada, schema("Mensagem"))
    with pytest.raises(ErroApi) as erro:
        mock.mensagens_registrar_feedback(CONVERSA_ID, MENSAGEM_ID, {"avaliacao": "talvez"})
    assert erro.value.status == 422
    pergunta = mock.mensagens_listar(CONVERSA_ID)["itens"][0]["id"]
    with pytest.raises(ErroApi) as erro:  # só resposta do assistente recebe avaliação
        mock.mensagens_registrar_feedback(CONVERSA_ID, pergunta, {"avaliacao": "positivo"})
    assert erro.value.status == 404


def test_acervo_ficticio_do_mock_e_marcado_como_ficticio():
    dados = json.loads((RAIZ / "web" / "mock" / "assistente.json").read_text(encoding="utf-8"))
    for resposta in dados["respostas"]:
        assert "FICTÍCIA" in resposta["texto"]
        for citacao in resposta["citacoes"]:
            assert citacao["url"].startswith("https://example.org/")
            assert "FICTÍCIO" in citacao["trecho"]


# ------------------------------------------------------------------ SSE
def test_ler_sse_do_exemplo_do_contrato(documento, contrato):
    exemplo = documento["paths"]["/v1/conversas/{conversa_id}/mensagens"]["post"]["responses"]["200"][
        "content"
    ]["text/event-stream"]["example"]
    eventos = list(ler_eventos_sse(exemplo.splitlines()))
    assert [e["tipo"] for e in eventos] == ["inicio", "delta", "citacoes", "fim"]
    for evento in eventos:
        validar(contrato, evento, schema("EventoChat"))


def test_ler_sse_ignora_comentario_evento_invalido_e_junta_linhas_de_dados():
    linhas = [
        ": comentário do servidor",
        "event: delta",
        'data: {"tipo":"delta",',
        'data: "texto":"oi"}',
        "",
        "data: não é json",
        "",
        'data: {"tipo":"desconhecido"}',
        "",
        'data: {"tipo":"fim","mensagem_id":"7b1d1f3e-2c4a-4f6e-9a1b-1c2d3e4f5a6b",'
        '"teve_evidencia":true,"oferta_solicitacao":false}',
    ]
    eventos = list(ler_eventos_sse(linhas))
    assert [e["tipo"] for e in eventos] == ["delta", "fim"]
    assert eventos[0]["texto"] == "oi"


TOKENS = {
    "access_token": "token-de-acesso-ficticio",
    "token_type": "Bearer",
    "expires_in": 900,
    "refresh_token": "r" * 40,
    "refresh_expires_in": 604800,
}
CORPO_SSE = (
    'event: inicio\ndata: {"tipo":"inicio","mensagem_id":"7b1d1f3e-2c4a-4f6e-9a1b-1c2d3e4f5a6b"}\n\n'
    'event: delta\ndata: {"tipo":"delta","texto":"Olá"}\n\n'
    'event: citacoes\ndata: {"tipo":"citacoes","citacoes":[]}\n\n'
    'event: fim\ndata: {"tipo":"fim","mensagem_id":"7b1d1f3e-2c4a-4f6e-9a1b-1c2d3e4f5a6b",'
    '"teve_evidencia":false,"oferta_solicitacao":true}\n\n'
)


class Sessao:
    def __init__(self) -> None:
        self.tokens = dict(TOKENS)
        self.trava = threading.Lock()

    def obter(self):
        return self.tokens

    def guardar(self, tokens) -> None:
        self.tokens = tokens


def http(rota, sessao: Sessao | None = None) -> ClienteHttp:
    sessao = sessao or Sessao()
    return ClienteHttp(
        "http://api.teste",
        sessao.obter,
        guardar_tokens=sessao.guardar,
        trava=sessao.trava,
        transporte=httpx.MockTransport(rota),
    )


def sse(corpo: str = CORPO_SSE) -> httpx.Response:
    return httpx.Response(200, text=corpo, headers={"Content-Type": "text/event-stream"})


def test_http_envia_a_pergunta_e_le_o_sse():
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return sse()

    eventos = list(http(rota).mensagens_enviar(CONVERSA_ID, {"texto": "Pergunta?", "tags": ["SEP02"]}))
    assert [e["tipo"] for e in eventos] == ["inicio", "delta", "citacoes", "fim"]
    pedido = pedidos[0]
    assert pedido.method == "POST" and pedido.url.path == f"/v1/conversas/{CONVERSA_ID}/mensagens"
    assert pedido.headers["Accept"] == "text/event-stream"
    assert pedido.headers["Authorization"] == "Bearer token-de-acesso-ficticio"
    assert json.loads(pedido.content) == {"texto": "Pergunta?", "tags": ["SEP02"]}


def test_http_sse_renova_o_token_uma_vez_no_401():
    sessao = Sessao()
    caminhos: list[str] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        caminhos.append(pedido.url.path)
        if pedido.url.path == "/v1/auth/refresh":
            return httpx.Response(200, json={**TOKENS, "access_token": "novo", "refresh_token": "n" * 40})
        if pedido.headers["Authorization"] == "Bearer novo":
            return sse()
        return httpx.Response(401, json={"type": f"{PREFIXO}nao-autenticado", "status": 401})

    eventos = list(http(rota, sessao).mensagens_enviar(CONVERSA_ID, {"texto": "Pergunta?"}))
    assert eventos[-1]["tipo"] == "fim"
    assert caminhos == [f"/v1/conversas/{CONVERSA_ID}/mensagens", "/v1/auth/refresh", caminhos[0]]
    assert sessao.tokens["access_token"] == "novo"


def test_http_sse_erro_antes_do_fluxo_vira_erro_api_com_codigo():
    def rota(pedido: httpx.Request) -> httpx.Response:
        corpo = {
            "type": f"{PREFIXO}servico-indisponivel",
            "title": "x",
            "status": 503,
            "correlation_id": CORRELACAO,
        }
        return httpx.Response(503, json=corpo, headers={"X-Correlation-ID": CORRELACAO})

    with pytest.raises(ErroApi) as erro:
        next(http(rota).mensagens_enviar(CONVERSA_ID, {"texto": "Pergunta?"}))
    assert erro.value.status == 503 and erro.value.codigo_suporte == "0b8f3c2e"


def test_http_sse_sem_conexao_vira_status_zero():
    def rota(pedido: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("sem rede (teste)")

    with pytest.raises(ErroApi) as erro:
        next(http(rota).mensagens_enviar(CONVERSA_ID, {"texto": "Pergunta?"}))
    assert erro.value.status == 0 and erro.value.tecnico


def test_http_id_da_conversa_so_uuid():
    with pytest.raises(ValueError):
        next(http(lambda p: sse()).mensagens_enviar("../v1/admin", {"texto": "x"}))
    with pytest.raises(ValueError):
        http(lambda p: sse()).conversas_obter("../../segredo")


def test_http_operacoes_de_conversa_usam_os_caminhos_do_contrato():
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        if pedido.method == "DELETE" or pedido.url.path.endswith("/feedback"):
            return httpx.Response(204)
        return httpx.Response(200, json={"itens": [], "total": 0, "pagina": 1, "por_pagina": 10})

    cliente_http = http(rota)
    cliente_http.conversas_listar(arquivadas=True, por_pagina=10)
    cliente_http.conversas_criar(tags=["SEP01"])
    cliente_http.conversas_atualizar(CONVERSA_ID, {"titulo": "Novo"})
    cliente_http.conversas_excluir(CONVERSA_ID)
    cliente_http.mensagens_listar(CONVERSA_ID)
    cliente_http.mensagens_registrar_feedback(CONVERSA_ID, MENSAGEM_ID, {"avaliacao": "positivo"})
    feitos = [(p.method, p.url.path) for p in pedidos]
    assert feitos == [
        ("GET", "/v1/conversas"),
        ("POST", "/v1/conversas"),
        ("PATCH", f"/v1/conversas/{CONVERSA_ID}"),
        ("DELETE", f"/v1/conversas/{CONVERSA_ID}"),
        ("GET", f"/v1/conversas/{CONVERSA_ID}/mensagens"),
        ("PUT", f"/v1/conversas/{CONVERSA_ID}/mensagens/{MENSAGEM_ID}/feedback"),
    ]
    assert pedidos[0].url.params["arquivadas"] == "true"
    assert json.loads(pedidos[1].content) == {"tags": ["SEP01"]}
    assert json.loads(pedidos[5].content) == {"avaliacao": "positivo"}
