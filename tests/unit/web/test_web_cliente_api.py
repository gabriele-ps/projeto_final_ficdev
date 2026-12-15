"""`web/cliente_api.py`: MOCK válido contra o contracts/openapi.yaml, erros RFC 7807 e sessão.

Sem rede: o cliente HTTP usa `httpx.MockTransport`.
"""

import json
import logging
import threading
from pathlib import Path

import httpx
import pytest
import yaml
from cliente_api import (
    PERFIS,
    SITUACOES_PUBLICAS,
    TAMANHO_MAXIMO_ANEXO,
    ClienteHttp,
    ClienteMock,
    ConfiguracaoInvalida,
    ErroApi,
    criar_cliente,
    modo_mock,
    url_da_api,
)
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

RAIZ = Path(__file__).resolve().parents[3]
CORRELACAO = "0b8f3c2e-5d1a-4c6b-9e7f-112233445566"
PREFIXO = "https://seplag-ia.exemplo.gov.br/problemas/"


# ------------------------------------------------------------------ validação contra o contrato
@pytest.fixture(scope="module")
def contrato() -> Registry:
    documento = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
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


RESPOSTA_NOTIFICACOES = "/paths/~1v1~1notificacoes/get/responses/200/content/application~1json/schema"
RESPOSTA_SERVICOS = "/paths/~1v1~1servicos/get/responses/200/content/application~1json/schema"


@pytest.mark.parametrize("perfil", PERFIS)
def test_mock_auth_eu_valido_contra_usuario_sessao(contrato, perfil):
    tokens = ClienteMock.entrar_como(perfil)
    validar(contrato, tokens, schema("Tokens"))
    usuario = ClienteMock(tokens).auth_eu()
    validar(contrato, usuario, schema("UsuarioSessao"))
    assert usuario["papeis"] == [perfil]
    assert usuario["email_mascarado"].endswith("@exemplo.gov.br")
    assert "***" in usuario["email_mascarado"]


@pytest.mark.parametrize("perfil", PERFIS)
def test_mock_notificacoes_valido_contra_resposta_do_contrato(contrato, perfil):
    cliente = ClienteMock(ClienteMock.entrar_como(perfil))
    pagina = cliente.listar_notificacoes()
    validar(contrato, pagina, RESPOSTA_NOTIFICACOES)
    nao_lidas = cliente.listar_notificacoes(nao_lidas=True, por_pagina=1)
    validar(contrato, nao_lidas, RESPOSTA_NOTIFICACOES)
    assert len(nao_lidas["itens"]) == 1
    assert cliente.contar_notificacoes_nao_lidas() == pagina["nao_lidas"] == nao_lidas["total"]


def test_mock_servicos_valido_e_com_os_rotulos_do_catalogo(contrato):
    servicos = ClienteMock().listar_servicos()
    validar(contrato, servicos, RESPOSTA_SERVICOS)
    for servico in servicos:
        validar(contrato, servico, schema("Servico"))
    assert {s["codigo"]: s["tag"] for s in servicos} == {
        "SEP01": "Concursos",
        "SEP02": "Posse",
        "SEP03": "Remuneração",
        "SEP04": "Holerite",
        "SEP05": "Rendimentos",
        "SEP06": "Progressão",
        "SEP07": "Licenças",
        "SEP08": "Consignação",
        "SEP09": "Cadastro",
        "SEP10": "Andamento",
        "GERAL": "Geral",
    }


def test_mock_devolve_copia(contrato):
    cliente = ClienteMock()
    cliente.listar_servicos()[0]["tag"] = "alterado"
    assert cliente.listar_servicos()[0]["tag"] == "Concursos"


def test_permissoes_do_mock_estao_no_catalogo_do_contrato():
    documento = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
    catalogo = set(documento["x-catalogo-permissoes"]) - {"publico", "cron"}
    usuarios = json.loads((RAIZ / "web" / "mock" / "usuarios.json").read_text(encoding="utf-8"))
    for perfil in PERFIS:
        assert set(usuarios[perfil]["permissoes"]) <= catalogo


def test_mock_sem_token_ou_com_token_estranho_responde_401():
    for tokens in (None, {"access_token": "mock-acesso-chefe"}):
        with pytest.raises(ErroApi) as erro:
            ClienteMock(tokens).auth_eu()
        assert erro.value.status == 401
        assert erro.value.tipo_curto == "nao-autenticado"


def test_mock_entrar_como_perfil_desconhecido():
    with pytest.raises(ValueError):
        ClienteMock.entrar_como("superusuario")


def test_mock_registra_correlation_id():
    vistos: list[str] = []
    ClienteMock(ao_registrar_correlacao=vistos.append).listar_servicos()
    assert len(vistos) == 1
    assert len(vistos[0]) == 36


# ------------------------------------------------------------------ fábrica e MOCK
@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("1", True),
        ("1 ", True),
        ("0", False),
        ("true", False),
        ("yes", False),
        (" ", False),
        ("01", False),
        ("", False),
    ],
)
def test_modo_mock_so_com_1(valor, esperado):
    assert modo_mock({"MOCK": valor}) is esperado


def test_modo_mock_sem_variavel():
    assert not modo_mock({})


def test_criar_cliente_escolhe_pelo_ambiente():
    assert isinstance(criar_cliente(ambiente={"MOCK": "1"}), ClienteMock)
    http = criar_cliente(ambiente={"API_URL": "https://api.exemplo.gov.br/"})
    assert isinstance(http, ClienteHttp)
    assert http._url_base == "https://api.exemplo.gov.br"
    assert criar_cliente(ambiente={})._url_base == "http://localhost:8000"


def test_mock_descricao_e_a_do_catalogo_do_dominio_e_sem_perguntas_inventadas():
    """Perguntas de exemplo do MOCK (S08, #66): só as do acervo de pesquisa com `respondivel: true`."""
    dominio = json.loads((RAIZ / "config" / "dominio" / "servicos.json").read_text(encoding="utf-8"))
    descricoes = {s["codigo"]: s["descricao"] for s in dominio["servicos"]}
    for servico in ClienteMock().listar_servicos():
        assert servico["descricao"] == descricoes[servico["codigo"]]
        acervo = json.loads(
            (RAIZ / "data" / "acervo" / "gemini" / f"{servico['codigo']}.json").read_text(encoding="utf-8")
        )
        respondiveis = {q["pergunta"] for q in acervo["perguntas_exemplo"] if q.get("respondivel") is True}
        assert 1 <= len(servico["perguntas_exemplo"]) <= 2, servico["codigo"]
        assert set(servico["perguntas_exemplo"]) <= respondiveis, servico["codigo"]


@pytest.mark.parametrize(
    "url",
    ["http://localhost:8000", "http://127.0.0.1:8000/", "https://api.exemplo.gov.br", "https://localhost"],
)
def test_api_url_aceita_https_ou_local(url):
    assert url_da_api({"API_URL": url}) == url


@pytest.mark.parametrize(
    "url", ["http://api.exemplo.gov.br", "http://10.0.0.5:8000", "ftp://api.exemplo.gov.br", "api.exemplo"]
)
def test_api_url_sem_https_fora_do_local_e_recusada(url):
    with pytest.raises(ConfiguracaoInvalida):
        url_da_api({"API_URL": url})
    with pytest.raises(ConfiguracaoInvalida):
        criar_cliente(ambiente={"API_URL": url})


def test_mock_e_recusado_em_producao():
    with pytest.raises(ConfiguracaoInvalida):
        modo_mock({"MOCK": "1", "AMBIENTE": "producao"})
    with pytest.raises(ConfiguracaoInvalida):
        criar_cliente(ambiente={"MOCK": "1", "AMBIENTE": " Producao "})
    assert modo_mock({"MOCK": "1", "AMBIENTE": "desenvolvimento"})
    assert not modo_mock({"MOCK": "0", "AMBIENTE": "producao"})


def test_criar_cliente_le_os_tokens_a_cada_chamada():
    sessao = Sessao(None)
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(200, json=USUARIO)

    cliente = criar_cliente(sessao.obter, guardar_tokens=sessao.guardar, ambiente={})
    cliente._transporte = httpx.MockTransport(rota)
    sessao.tokens = TOKENS  # login depois de o cliente existir
    cliente.auth_eu()
    assert pedidos[0].headers["Authorization"] == "Bearer token-de-acesso-ficticio"


# ------------------------------------------------------------------ cliente HTTP
TOKENS = {
    "access_token": "token-de-acesso-ficticio",
    "token_type": "Bearer",
    "expires_in": 900,
    "refresh_token": "r" * 40,
    "refresh_expires_in": 604800,
}
USUARIO = {
    "id": "00000000-0000-4000-8000-000000000001",
    "nome_exibicao": "Pessoa Ficticia de Teste",
    "papeis": ["solicitante"],
    "permissoes": ["conta:propria"],
}


def problema(status: int, tipo: str, **extras) -> httpx.Response:
    corpo = {
        "type": f"{PREFIXO}{tipo}",
        "title": tipo,
        "status": status,
        "detail": "Detalhe da API.",
        "correlation_id": CORRELACAO,
        **extras,
    }
    return httpx.Response(
        status,
        json=corpo,
        headers={"Content-Type": "application/problem+json", "X-Correlation-ID": CORRELACAO},
    )


class Sessao:
    """Imita o `st.session_state`: os clientes leem e gravam os tokens aqui."""

    def __init__(self, tokens=TOKENS) -> None:
        self.tokens = tokens
        self.gravados: list = []
        self.trava = threading.Lock()

    def obter(self):
        return self.tokens

    def guardar(self, tokens) -> None:
        self.gravados.append(tokens)
        self.tokens = tokens


def cliente_http(rota, sessao: Sessao | None = None, **kwargs) -> ClienteHttp:
    sessao = sessao or Sessao()
    return ClienteHttp(
        "http://api.teste",
        sessao.obter,
        guardar_tokens=sessao.guardar,
        trava=sessao.trava,
        transporte=httpx.MockTransport(rota),
        **kwargs,
    )


def test_http_envia_token_e_correlation_id_e_le_json():
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(200, json=USUARIO)

    assert cliente_http(rota).auth_eu() == USUARIO
    assert pedidos[0].headers["Authorization"] == "Bearer token-de-acesso-ficticio"
    assert len(pedidos[0].headers["X-Correlation-ID"]) == 36
    assert pedidos[0].url.path == "/v1/auth/eu"


def test_http_catalogo_e_publico_sem_token():
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(200, json=[])

    assert cliente_http(rota).listar_servicos() == []
    assert "Authorization" not in pedidos[0].headers


def test_http_sino_pede_so_nao_lidas_com_uma_por_pagina():
    def rota(pedido: httpx.Request) -> httpx.Response:
        assert dict(pedido.url.params) == {"nao_lidas": "true", "pagina": "1", "por_pagina": "1"}
        return httpx.Response(
            200, json={"itens": [], "total": 4, "pagina": 1, "por_pagina": 1, "nao_lidas": 4}
        )

    assert cliente_http(rota).contar_notificacoes_nao_lidas() == 4


def test_http_erro_7807_vira_excecao_tipada(contrato):
    resposta = problema(403, "sem-permissao", permissao="minuta:aprovar")
    validar(contrato, resposta.json(), schema("Problema"))
    with pytest.raises(ErroApi) as erro:
        cliente_http(lambda _: resposta).auth_eu()
    e = erro.value
    assert (e.status, e.type, e.title, e.detail, e.correlation_id) == (
        403,
        f"{PREFIXO}sem-permissao",
        "sem-permissao",
        "Detalhe da API.",
        CORRELACAO,
    )
    assert e.tipo_curto == "sem-permissao"
    assert e.extras == {"permissao": "minuta:aprovar"}
    assert e.mensagem_amigavel == "Você não tem acesso a esta área. Se precisar, fale com o administrador."
    assert "minuta:aprovar" not in e.mensagem_amigavel  # nunca mostra a permissão técnica
    assert not e.tecnico


def test_http_422_guarda_erros_por_campo():
    resposta = problema(422, "validacao", erros=[{"campo": "descricao", "mensagem": "Curta demais."}])
    with pytest.raises(ErroApi) as erro:
        cliente_http(lambda _: resposta).listar_notificacoes()
    assert erro.value.erros == [{"campo": "descricao", "mensagem": "Curta demais."}]
    assert erro.value.mensagem_amigavel == "Detalhe da API."


def test_http_429_le_retry_after():
    resposta = problema(429, "muitas-requisicoes")
    resposta.headers["Retry-After"] = "30"
    with pytest.raises(ErroApi) as erro:
        cliente_http(lambda _: resposta).auth_eu()
    assert erro.value.retry_after == 30
    assert erro.value.mensagem_amigavel == "Muitas tentativas seguidas. Tente de novo em 30 segundos."


def test_http_413_da_vercel_sem_corpo_usa_o_correlation_id_enviado():
    enviados: list[str] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        enviados.append(pedido.headers["X-Correlation-ID"])
        return httpx.Response(413, text="FUNCTION_PAYLOAD_TOO_LARGE")

    with pytest.raises(ErroApi) as erro:
        cliente_http(rota).auth_eu()
    assert erro.value.status == 413
    assert erro.value.type == "about:blank"
    assert erro.value.correlation_id == enviados[0]
    assert "4 MB" in erro.value.mensagem_amigavel


def test_http_5xx_e_tecnico_com_codigo_para_suporte():
    with pytest.raises(ErroApi) as erro:
        cliente_http(lambda _: problema(500, "erro-interno")).auth_eu()
    assert erro.value.tecnico
    assert erro.value.codigo_suporte == "0b8f3c2e"
    assert erro.value.mensagem_amigavel.startswith("Não conseguimos falar com o servidor agora.")


def test_http_sem_conexao_vira_status_0():
    vistos: list[str] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("recusada", request=pedido)

    with pytest.raises(ErroApi) as erro:
        cliente_http(rota, ao_registrar_correlacao=vistos.append).listar_servicos()
    assert erro.value.status == 0
    assert erro.value.tecnico
    assert erro.value.correlation_id == vistos[0]
    assert len(erro.value.codigo_suporte) == 8


NOVOS = {**TOKENS, "access_token": "token-novo", "refresh_token": "n" * 40}


def test_http_401_renova_o_token_uma_vez_e_repete():
    novos = NOVOS
    sessao = Sessao()
    chamadas: list[str] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        chamadas.append(f"{pedido.url.path} {pedido.headers.get('Authorization', '-')}")
        if pedido.url.path == "/v1/auth/refresh":
            assert json.loads(pedido.content) == {"refresh_token": "r" * 40}
            return httpx.Response(200, json=novos)
        if pedido.headers.get("Authorization") == "Bearer token-novo":
            return httpx.Response(200, json=USUARIO)
        return problema(401, "nao-autenticado")

    assert cliente_http(rota, sessao).auth_eu() == USUARIO
    assert chamadas == [
        "/v1/auth/eu Bearer token-de-acesso-ficticio",
        "/v1/auth/refresh -",
        "/v1/auth/eu Bearer token-novo",
    ]
    assert sessao.gravados == [novos]
    assert sessao.tokens == novos


def _rota_refresh(resposta_refresh):
    """Rota com 401 em `/v1/auth/eu` e `resposta_refresh` (Response ou exceção) no refresh."""

    def rota(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.path == "/v1/auth/refresh":
            if isinstance(resposta_refresh, Exception):
                raise resposta_refresh
            return resposta_refresh
        return problema(401, "nao-autenticado")

    return rota


@pytest.mark.parametrize(
    "resposta_refresh",
    [
        problema(401, "nao-autenticado"),
        problema(400, "refresh-invalido"),
        problema(422, "validacao"),
        httpx.Response(200, json={"access_token": "so-o-acesso", "token_type": "Bearer"}),
        httpx.Response(200, json={**NOVOS, "refresh_token": ""}),
        httpx.Response(200, text="nao e json"),
    ],
    ids=["401", "400", "422", "200-sem-chaves", "200-refresh-vazio", "200-sem-json"],
)
def test_http_refresh_recusado_ou_invalido_encerra_a_sessao(resposta_refresh):
    sessao = Sessao()
    with pytest.raises(ErroApi) as erro:
        cliente_http(_rota_refresh(resposta_refresh), sessao).auth_eu()
    assert erro.value.status == 401
    assert sessao.gravados == [None]
    assert sessao.tokens is None
    assert "Entre de novo" in erro.value.mensagem_amigavel


@pytest.mark.parametrize(
    ("resposta_refresh", "status"),
    [
        (problema(503, "servico-indisponivel"), 503),
        (problema(429, "muitas-requisicoes"), 429),
        (problema(500, "erro-interno"), 500),
        (httpx.Response(502, text="Bad Gateway"), 502),
        (httpx.ConnectError("recusada"), 0),
        (httpx.ReadTimeout("demorou"), 0),
    ],
    ids=["503", "429", "500", "502-sem-corpo", "sem-conexao", "timeout"],
)
def test_http_refresh_com_falha_passageira_mantem_os_tokens(resposta_refresh, status):
    sessao = Sessao()
    with pytest.raises(ErroApi) as erro:
        cliente_http(_rota_refresh(resposta_refresh), sessao).auth_eu()
    assert erro.value.status == status
    assert sessao.gravados == []
    assert sessao.tokens == TOKENS


def test_http_refresh_503_no_login_mostra_login_indisponivel():
    sessao = Sessao()
    with pytest.raises(ErroApi) as erro:
        cliente_http(_rota_refresh(problema(503, "servico-indisponivel")), sessao).auth_eu()
    assert erro.value.mensagem_amigavel == "Login temporariamente indisponível. Tente de novo mais tarde."


def test_http_sem_tokens_na_sessao_nao_tenta_refresh():
    chamadas: list[str] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        chamadas.append(pedido.url.path)
        return problema(401, "nao-autenticado")

    with pytest.raises(ErroApi):
        cliente_http(rota, Sessao(None)).auth_eu()
    assert chamadas == ["/v1/auth/eu"]


def test_http_outro_cliente_ja_renovou_usa_os_tokens_novos_sem_refresh():
    sessao = Sessao()
    chamadas: list[str] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        chamadas.append(f"{pedido.url.path} {pedido.headers.get('Authorization', '-')}")
        if pedido.headers.get("Authorization") == "Bearer token-novo":
            return httpx.Response(200, json=USUARIO)
        sessao.tokens = NOVOS  # outro cliente renovou enquanto esta chamada estava no ar
        return problema(401, "nao-autenticado")

    assert cliente_http(rota, sessao).auth_eu() == USUARIO
    assert chamadas == ["/v1/auth/eu Bearer token-de-acesso-ficticio", "/v1/auth/eu Bearer token-novo"]


def test_http_dois_clientes_da_mesma_sessao_fazem_um_unico_refresh():
    sessao = Sessao()
    barreira = threading.Barrier(2, timeout=5)
    refreshes: list[str] = []
    contador = threading.Lock()

    def rota(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.path == "/v1/auth/refresh":
            with contador:
                refreshes.append(json.loads(pedido.content)["refresh_token"])
            return httpx.Response(200, json=NOVOS)
        if pedido.headers.get("Authorization") == "Bearer token-novo":
            return httpx.Response(200, json=USUARIO)
        barreira.wait()  # os dois recebem 401 com o token antigo antes de qualquer refresh
        return problema(401, "nao-autenticado")

    clientes = [cliente_http(rota, sessao), cliente_http(rota, sessao)]
    resultados: list = []
    falhas: list[BaseException] = []

    def chamar(cliente: ClienteHttp) -> None:
        try:
            resultados.append(cliente.auth_eu())
        except BaseException as erro:  # a falha da thread aparece no assert abaixo
            falhas.append(erro)

    threads = [threading.Thread(target=chamar, args=(c,)) for c in clientes]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert falhas == []
    assert resultados == [USUARIO, USUARIO]
    assert refreshes == ["r" * 40]  # UM único POST de refresh, com o refresh original
    assert sessao.gravados == [NOVOS]


def test_http_sair_aceita_204():
    assert cliente_http(lambda _: httpx.Response(204)).sair() is None


def test_log_nunca_tem_token(caplog):
    caplog.set_level(logging.DEBUG, logger="cliente_api")
    cliente_http(lambda _: httpx.Response(200, json=USUARIO)).auth_eu()
    assert caplog.records
    for registro in caplog.records:
        assert "token-de-acesso-ficticio" not in str(registro.__dict__)
        assert "Pessoa Ficticia de Teste" not in str(registro.__dict__)


def test_segregacao_mostra_o_detail_da_api():
    resposta = problema(403, "segregacao-de-funcoes", detail="Outro revisor precisa aprovar.")
    with pytest.raises(ErroApi) as erro:
        cliente_http(lambda _: resposta).auth_eu()
    assert erro.value.mensagem_amigavel == "Outro revisor precisa aprovar."
    assert "não tem acesso" not in erro.value.mensagem_amigavel


def test_segregacao_sem_detail_usa_o_texto_dos_fluxos():
    erro = ErroApi(403, type=f"{PREFIXO}segregacao-de-funcoes", title="Segregação de funções")
    assert erro.mensagem_amigavel == (
        "Quem editou a última versão não pode aprová-la. Peça a outro revisor ou ao gestor."
    )


def test_servico_indisponivel_vem_antes_do_texto_tecnico():
    tipo = f"{PREFIXO}servico-indisponivel"
    no_login = ErroApi(503, type=tipo, caminho="/v1/auth/login")
    outra_tela = ErroApi(503, type=tipo, caminho="/v1/servicos")
    assert no_login.tecnico and outra_tela.tecnico  # continua mostrando o código para suporte
    assert no_login.mensagem_amigavel == "Login temporariamente indisponível. Tente de novo mais tarde."
    assert outra_tela.mensagem_amigavel == (
        "Este serviço está temporariamente indisponível. Tente de novo mais tarde."
    )
    # 503 sem o `type` do contrato continua com o texto técnico
    assert ErroApi(503, caminho="/v1/auth/login").mensagem_amigavel.startswith("Não conseguimos")


def test_http_503_no_auth_guarda_o_caminho(contrato):
    resposta = problema(503, "servico-indisponivel")
    validar(contrato, resposta.json(), schema("Problema"))
    with pytest.raises(ErroApi) as erro:
        cliente_http(lambda _: resposta).auth_eu()
    assert erro.value.caminho == "/v1/auth/eu"
    assert erro.value.mensagem_amigavel == "Login temporariamente indisponível. Tente de novo mais tarde."


def test_409_versao_desatualizada_usa_o_texto_dos_fluxos(contrato):
    resposta = problema(409, "versao-desatualizada", versao_atual=4)
    validar(contrato, resposta.json(), schema("Problema"))
    with pytest.raises(ErroApi) as erro:
        cliente_http(lambda _: resposta).auth_eu()
    assert erro.value.extras == {"versao_atual": 4}
    assert erro.value.mensagem_amigavel == (
        "Alguém salvou uma versão nova enquanto você editava. Seu texto foi mantido aqui."
    )


def test_tipos_de_problema_da_web_existem_no_contrato():
    texto = (RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
    for tipo in ("servico-indisponivel", "versao-desatualizada", "transicao-invalida", "sem-permissao"):
        assert f"{PREFIXO}{tipo}" in texto


def test_texto_longo_para_audio():
    erro = ErroApi(422, type=f"{PREFIXO}texto-longo-para-audio", detail="Texto acima do limite.")
    assert erro.mensagem_amigavel == (
        "Esta resposta é longa demais para ouvir. Leia o texto ou use o leitor de tela."
    )


def test_transporte_real_do_httpx_esta_bloqueado_nos_testes():
    # RuntimeError (e não httpx.HTTPError) para o teste quebrar em vez de virar "sem conexão".
    with pytest.raises(RuntimeError, match="teste tentou acessar a rede"):
        ClienteHttp("http://127.0.0.1:9").listar_servicos()


# ------------------------------------------------------------------ solicitações e anexos (#67)
RESPOSTA_SOLICITACOES = "/paths/~1v1~1solicitacoes/get/responses/200/content/application~1json/schema"
PROTOCOLO_ALHEIO = "SEPLAG-2026-000301"  # semente do perfil atendente no MOCK
CHAVE_IDEMPOTENCIA = "chave-ficticia-0000000001"


def cliente_mock(perfil: str = "solicitante", estado: dict | None = None) -> ClienteMock:
    return ClienteMock(ClienteMock.entrar_como(perfil), estado={} if estado is None else estado)


@pytest.mark.parametrize("perfil", PERFIS)
def test_mock_solicitacoes_validas_contra_o_contrato(contrato, perfil):
    cliente = cliente_mock(perfil)
    pagina = cliente.solicitacoes_listar_minhas()
    validar(contrato, pagina, RESPOSTA_SOLICITACOES)
    assert pagina["itens"], "todo perfil tem pelo menos uma solicitação fictícia"
    for item in pagina["itens"]:
        detalhe = cliente.solicitacoes_obter(item["protocolo"])
        validar(contrato, detalhe, schema("SolicitacaoDetalhe"))
        for evento in detalhe["linha_do_tempo"]:
            validar(contrato, evento, schema("EventoLinhaTempoPublico"))
        for pendencia in detalhe["pendencias"]:
            validar(contrato, pendencia, schema("PendenciaPublica"))


def test_mock_do_solicitante_tem_os_casos_da_tela():
    cliente = cliente_mock()
    situacoes = {i["situacao"] for i in cliente.solicitacoes_listar_minhas()["itens"]}
    assert {"aguardando_complementacao", "respondida", "cancelada_por_decurso"} <= situacoes
    pendente = cliente.solicitacoes_listar_minhas(["aguardando_complementacao"])["itens"][0]
    detalhe = cliente.solicitacoes_obter(pendente["protocolo"])
    assert pendente["prazo"] and detalhe["pendencias"] and detalhe["mensagem_complementacao"]
    respondida = cliente.solicitacoes_listar_minhas(["respondida"])["itens"][0]
    resposta = cliente.solicitacoes_obter(respondida["protocolo"])["resposta"]
    assert resposta and resposta["fontes"]
    # A resposta só existe em `respondida` (RF10, RN08).
    for item in cliente.solicitacoes_listar_minhas()["itens"]:
        if item["situacao"] != "respondida":
            assert not cliente.solicitacoes_obter(item["protocolo"]).get("resposta")


def test_mock_so_usa_a_situacao_publica():
    cliente = cliente_mock()
    for item in cliente.solicitacoes_listar_minhas()["itens"]:
        detalhe = cliente.solicitacoes_obter(item["protocolo"])
        situacoes = {detalhe["situacao"], *(e["situacao"] for e in detalhe["linha_do_tempo"])}
        assert situacoes <= set(SITUACOES_PUBLICAS)


def test_mock_filtro_e_paginacao_em_ordem_decrescente():
    cliente = cliente_mock()
    todas = cliente.solicitacoes_listar_minhas()["itens"]
    assert [i["criada_em"] for i in todas] == sorted((i["criada_em"] for i in todas), reverse=True)
    encerradas = cliente.solicitacoes_listar_minhas(["cancelada", "cancelada_por_decurso"])
    assert {i["situacao"] for i in encerradas["itens"]} == {"cancelada", "cancelada_por_decurso"}
    segunda = cliente.solicitacoes_listar_minhas(pagina=2, por_pagina=4)
    assert (segunda["total"], len(segunda["itens"]), segunda["pagina"]) == (len(todas), len(todas) - 4, 2)


def test_mock_protocolo_de_outro_perfil_e_404():
    with pytest.raises(ErroApi) as erro:
        cliente_mock("solicitante").solicitacoes_obter(PROTOCOLO_ALHEIO)
    assert erro.value.status == 404
    assert cliente_mock("atendente").solicitacoes_obter(PROTOCOLO_ALHEIO)["protocolo"] == PROTOCOLO_ALHEIO


def test_mock_criar_valida_descricao_e_repete_pela_chave(contrato):
    estado: dict = {}
    cliente = cliente_mock(estado=estado)
    with pytest.raises(ErroApi) as erro:
        cliente.solicitacoes_criar({"servico": "SEP07", "descricao": "curta"}, CHAVE_IDEMPOTENCIA)
    assert erro.value.status == 422
    assert erro.value.erros == [
        {"campo": "descricao", "mensagem": "Descreva o pedido com pelo menos 20 caracteres."}
    ]
    anexo = cliente.anexos_enviar("pedido.pdf", b"%PDF-1.4 ficticio", "application/pdf")
    validar(contrato, anexo, schema("Anexo"))
    corpo = {
        "servico": "SEP07",
        "descricao": "Pedido fictício com mais de vinte letras.",
        "anexo_ids": [anexo["id"]],
    }
    validar(contrato, corpo, schema("SolicitacaoEntrada"))
    criada = cliente.solicitacoes_criar(corpo, CHAVE_IDEMPOTENCIA)
    validar(contrato, criada, schema("SolicitacaoDetalhe"))
    assert criada["situacao"] == "recebida" and criada["anexos"][0]["protocolo"] == criada["protocolo"]
    total = cliente.solicitacoes_listar_minhas()["total"]
    assert cliente.solicitacoes_criar(corpo, CHAVE_IDEMPOTENCIA)["protocolo"] == criada["protocolo"]
    assert cliente.solicitacoes_listar_minhas()["total"] == total  # repetição não cria outra
    with pytest.raises(ErroApi) as conflito:
        cliente.solicitacoes_criar({**corpo, "descricao": corpo["descricao"] + " Outra."}, CHAVE_IDEMPOTENCIA)
    assert conflito.value.status == 409
    with pytest.raises(ErroApi) as ligado:
        cliente.anexos_excluir(anexo["id"])
    assert ligado.value.status == 409  # anexo já faz parte da solicitação


def test_mock_reabertura_so_de_cancelada_por_decurso():
    cliente = cliente_mock()
    decurso = cliente.solicitacoes_listar_minhas(["cancelada_por_decurso"])["itens"][0]["protocolo"]
    corpo = {"servico": "SEP01", "descricao": "Reabertura fictícia com mais de vinte letras."}
    nova = cliente.solicitacoes_criar({**corpo, "protocolo_origem": decurso}, "chave-ficticia-0000000002")
    assert nova["protocolo_origem"] == decurso
    respondida = cliente.solicitacoes_listar_minhas(["respondida"])["itens"][0]["protocolo"]
    with pytest.raises(ErroApi) as erro:
        cliente.solicitacoes_criar({**corpo, "protocolo_origem": respondida}, "chave-ficticia-0000000003")
    assert erro.value.status == 422


def test_mock_complementar_e_cancelar_respeitam_a_situacao(contrato):
    cliente = cliente_mock()
    pendente = cliente.solicitacoes_listar_minhas(["aguardando_complementacao"])["itens"][0]["protocolo"]
    with pytest.raises(ErroApi) as vazio:
        cliente.solicitacoes_complementar(pendente, {}, CHAVE_IDEMPOTENCIA)
    assert vazio.value.status == 422
    feita = cliente.solicitacoes_complementar(pendente, {"texto": "Segue a informação."}, CHAVE_IDEMPOTENCIA)
    validar(contrato, feita, schema("SolicitacaoDetalhe"))
    assert (feita["situacao"], feita["pendencias"], feita["linha_do_tempo"][-1]["situacao"]) == (
        "em_processamento",
        [],
        "em_processamento",
    )
    with pytest.raises(ErroApi) as fora:
        cliente.solicitacoes_complementar(pendente, {"texto": "De novo."}, "chave-ficticia-0000000009")
    assert (fora.value.status, fora.value.extras["situacao_atual"]) == (409, "em_processamento")
    with pytest.raises(ErroApi) as nao_cancela:
        cliente.solicitacoes_cancelar(pendente)
    assert nao_cancela.value.status == 409
    recebida = cliente.solicitacoes_listar_minhas(["recebida"])["itens"][0]["protocolo"]
    cancelada = cliente.solicitacoes_cancelar(recebida)
    validar(contrato, cancelada, schema("SolicitacaoDetalhe"))
    assert cancelada["situacao"] == "cancelada"


def test_mock_anexos_em_memoria_da_sessao():
    estado: dict = {}
    cliente = cliente_mock(estado=estado)
    with pytest.raises(ErroApi) as tipo:
        cliente.anexos_enviar("script.exe", b"MZ", "application/x-msdownload")
    assert tipo.value.tipo_curto == "tipo-arquivo-nao-permitido"
    with pytest.raises(ErroApi) as grande:
        cliente.anexos_enviar("grande.pdf", b"0" * (TAMANHO_MAXIMO_ANEXO + 1), "application/pdf")
    assert grande.value.status == 413
    anexo = cliente.anexos_enviar("../nota fiscal<1>.pdf", b"%PDF ficticio", "application/pdf")
    assert anexo["nome_arquivo"] == "nota fiscal_1_.pdf"  # nome sanitizado, sem pasta
    assert (
        cliente.anexos_enviar("copia.pdf", b"%PDF ficticio", "application/pdf")["id"] == anexo["id"]
    )  # RN05
    assert cliente.anexos_baixar(anexo["id"]) == b"%PDF ficticio"
    with pytest.raises(ErroApi) as alheio:
        cliente_mock("gestor", estado).anexos_baixar(anexo["id"])
    assert alheio.value.status == 404
    cliente.anexos_excluir(anexo["id"])
    with pytest.raises(ErroApi):
        cliente.anexos_baixar(anexo["id"])
    assert estado["anexos"] == {}  # o arquivo ficou só no dicionário da sessão e saiu dele


def test_http_solicitacoes_caminhos_cabecalhos_e_filtro():
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        if pedido.url.path.endswith("/conteudo"):
            return httpx.Response(200, content=b"%PDF", headers={"Content-Type": "application/octet-stream"})
        if pedido.method == "DELETE":
            return httpx.Response(204)
        if pedido.url.path == "/v1/solicitacoes" and pedido.method == "GET":
            return httpx.Response(200, json={"itens": [], "total": 0, "pagina": 1, "por_pagina": 20})
        return httpx.Response(200, json={"protocolo": "SEPLAG-2026-000123"})

    cliente = cliente_http(rota)
    cliente.solicitacoes_listar_minhas(["cancelada", "cancelada_por_decurso"], pagina=2)
    assert pedidos[-1].url.params.get_list("situacao") == ["cancelada", "cancelada_por_decurso"]
    assert pedidos[-1].url.params["pagina"] == "2"
    cliente.solicitacoes_criar({"servico": "SEP07", "descricao": "x" * 20}, CHAVE_IDEMPOTENCIA)
    assert pedidos[-1].headers["Idempotency-Key"] == CHAVE_IDEMPOTENCIA
    assert json.loads(pedidos[-1].content)["servico"] == "SEP07"
    cliente.solicitacoes_obter("SEPLAG-2026-000123")
    assert pedidos[-1].url.path == "/v1/solicitacoes/SEPLAG-2026-000123"
    cliente.solicitacoes_complementar("SEPLAG-2026-000123", {"texto": "ok"}, CHAVE_IDEMPOTENCIA)
    assert pedidos[-1].url.path.endswith("/complementacao")
    assert pedidos[-1].headers["Idempotency-Key"] == CHAVE_IDEMPOTENCIA
    cliente.solicitacoes_cancelar("SEPLAG-2026-000123")
    assert pedidos[-1].url.path.endswith("/cancelamento")
    cliente.anexos_enviar("a.pdf", b"%PDF", "application/pdf")
    assert pedidos[-1].headers["Content-Type"].startswith("multipart/form-data")
    assert b'name="arquivo"; filename="a.pdf"' in pedidos[-1].content
    anexo_id = "00000000-0000-4000-a000-000000000001"
    assert cliente.anexos_baixar(anexo_id) == b"%PDF"
    cliente.anexos_excluir(anexo_id)
    assert pedidos[-1].method == "DELETE" and pedidos[-1].url.path == f"/v1/anexos/{anexo_id}"
    assert all("/v1/revisao" not in p.url.path for p in pedidos)  # o solicitante nunca usa a revisão


def test_http_repete_a_mesma_chave_depois_do_refresh():
    chaves: list[str] = []
    respostas = iter([httpx.Response(401), _tokens_novos(), httpx.Response(201, json={"protocolo": "x"})])

    def rota(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.path == "/v1/solicitacoes":
            chaves.append(pedido.headers["Idempotency-Key"])
        return next(respostas)

    cliente_http(rota).solicitacoes_criar({"servico": "SEP07", "descricao": "x" * 20}, CHAVE_IDEMPOTENCIA)
    assert chaves == [CHAVE_IDEMPOTENCIA, CHAVE_IDEMPOTENCIA]


def _tokens_novos() -> httpx.Response:
    return httpx.Response(200, json={**TOKENS, "access_token": "novo", "refresh_token": "novo-refresh"})


@pytest.mark.parametrize("protocolo", ["../v1/revisao/fila", "SEPLAG-26-1", "", "SEPLAG-2026-000123/x"])
def test_http_recusa_protocolo_fora_do_formato_sem_chamar_a_api(protocolo):
    def rota(pedido: httpx.Request) -> httpx.Response:  # pragma: no cover - não pode ser chamada
        raise AssertionError(pedido.url)

    with pytest.raises(ValueError):
        cliente_http(rota).solicitacoes_obter(protocolo)


def test_409_em_andamento_pede_para_esperar():
    erro = ErroApi(409, type=f"{PREFIXO}em-andamento", retry_after=2)
    assert erro.mensagem_amigavel == "Ainda estamos registrando. Não feche esta página."


def test_mock_idempotencia_separada_por_perfil():
    estado: dict = {}
    corpo = {"servico": "SEP07", "descricao": "Pedido fictício com mais de vinte letras."}
    do_cidadao = cliente_mock("solicitante", estado).solicitacoes_criar(corpo, CHAVE_IDEMPOTENCIA)
    do_gestor = cliente_mock("gestor", estado).solicitacoes_criar(corpo, CHAVE_IDEMPOTENCIA)
    assert do_cidadao["protocolo"] != do_gestor["protocolo"]


# ------------------------------------------------------------------ revisão: fila e mesa (#68)
RESPOSTA_FILA = "/paths/~1v1~1revisao~1fila/get/responses/200/content/application~1json/schema"
PERFIS_FILA = ("atendente", "revisor", "gestor", "auditor", "admin")


@pytest.mark.parametrize("perfil", PERFIS_FILA)
def test_mock_fila_e_mesa_validas_contra_o_contrato(contrato, perfil):
    cliente = cliente_mock(perfil)
    pagina = cliente.revisao_fila()
    validar(contrato, pagina, RESPOSTA_FILA)
    assert {i["faixa_sla"] for i in pagina["itens"]} == {"no_prazo", "vence_d2", "vencida"}
    for item in pagina["itens"]:
        validar(contrato, item, schema("ItemFila"))
        mesa = cliente.revisao_detalhe(item["protocolo"])
        validar(contrato, mesa, schema("ItemRevisao"))
        for evento in mesa["solicitacao"]["linha_do_tempo"]:
            validar(contrato, evento, schema("EventoLinhaTempo"))


def test_mock_fila_cobre_os_casos_da_tela():
    itens = cliente_mock("revisor").revisao_fila()["itens"]
    assert [i["prazo_sla"] for i in itens] == sorted(i["prazo_sla"] for i in itens)
    assert any(i["responsavel"] for i in itens) and any(not i["responsavel"] for i in itens)
    alertas = {a for i in itens for a in i["alertas"]}
    assert {"duplicidade", "possivel_injecao_prompt"} <= alertas
    assert len({i["situacao"] for i in itens}) >= 5 and len({i["servico"] for i in itens}) >= 5
    # Só dados fictícios e mascarados: nenhum CPF completo.
    assert all("***" in i["solicitante_mascarado"] for i in itens)


def test_mock_fila_filtros_e_atribuicao():
    estado: dict = {}
    ana = cliente_mock("atendente", estado)
    assert {i["situacao"] for i in ana.revisao_fila(["em_correcao"])["itens"]} == {"em_correcao"}
    assert {i["servico"] for i in ana.revisao_fila(servicos=["SEP07"])["itens"]} == {"SEP07"}
    assert {i["faixa_sla"] for i in ana.revisao_fila(sla="vencida")["itens"]} == {"vencida"}
    minhas = ana.revisao_fila(atribuidas_a_mim=True)["total"]
    livre = next(i for i in ana.revisao_fila()["itens"] if not i["responsavel"])["protocolo"]
    assert ana.revisao_atribuir(livre)["responsavel"] == "Ana"
    assert ana.revisao_fila(atribuidas_a_mim=True)["total"] == minhas + 1
    with pytest.raises(ErroApi) as inexistente:
        ana.revisao_atribuir("SEPLAG-2026-999999")
    assert inexistente.value.status == 404


@pytest.mark.parametrize("perfil", ["gestor", "auditor", "admin"])
def test_mock_atribuir_exige_minuta_editar(perfil):
    with pytest.raises(ErroApi) as erro:
        cliente_mock(perfil).revisao_atribuir("SEPLAG-2026-000201")
    assert (erro.value.status, erro.value.tipo_curto) == (403, "sem-permissao")


@pytest.mark.parametrize("perfil", ["solicitante", "curador_acervo"])
def test_mock_fila_exige_fila_ver(perfil):
    with pytest.raises(ErroApi) as erro:
        cliente_mock(perfil).revisao_fila()
    assert erro.value.status == 403


def test_mock_mesa_mascara_e_segregacao():
    auditor = cliente_mock("auditor").revisao_detalhe("SEPLAG-2026-000201")
    assert {d["valor"] for d in auditor["dicionario"]["dados_extraidos"].values()} == {"***"}
    trechos = [d["origem"].get("trecho") for d in auditor["dicionario"]["dados_extraidos"].values()]
    assert {t for t in trechos if t is not None} == {"***"}  # como `mascarar_dados_extraidos`
    assert "descricao" not in auditor["solicitacao"]  # a API omite (não manda nula)
    assert cliente_mock("revisor").revisao_detalhe("SEPLAG-2026-000201")["solicitacao"]["descricao"]
    assert auditor["pode_aprovar"] is False
    ana = cliente_mock("atendente").revisao_detalhe("SEPLAG-2026-000205")
    assert ana["pode_aprovar"] is False  # atendente não tem minuta:aprovar
    assert cliente_mock("revisor").revisao_detalhe("SEPLAG-2026-000205")["pode_aprovar"] is True


def test_http_fila_envia_os_filtros_do_contrato():
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(200, json={"itens": [], "total": 0, "pagina": 2, "por_pagina": 20})

    cliente_http(rota).revisao_fila(["aguardando_revisao", "em_correcao"], ["SEP07"], "vencida", True, 2)
    url = pedidos[0].url
    assert url.path == "/v1/revisao/fila"
    assert url.params.get_list("situacao") == ["aguardando_revisao", "em_correcao"]
    assert url.params.get_list("servico") == ["SEP07"]
    assert (url.params["sla"], url.params["atribuidas_a_mim"], url.params["pagina"]) == (
        "vencida",
        "true",
        "2",
    )
    cliente_http(rota).revisao_fila()
    assert set(pedidos[1].url.params) == {"pagina", "por_pagina"}


def test_http_atribuir_e_put_sem_corpo_e_detalhe_e_get():
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(200, json={})

    cliente_http(rota).revisao_atribuir("SEPLAG-2026-000201")
    cliente_http(rota).revisao_detalhe("SEPLAG-2026-000201")
    assert (pedidos[0].method, pedidos[0].url.path, pedidos[0].content) == (
        "PUT",
        "/v1/revisao/SEPLAG-2026-000201/atribuicao",
        b"",
    )
    assert (pedidos[1].method, pedidos[1].url.path) == ("GET", "/v1/revisao/SEPLAG-2026-000201")


@pytest.mark.parametrize("protocolo", ["../v1/admin/usuarios", "SEPLAG-2026-000201/x"])
def test_http_revisao_recusa_protocolo_fora_do_formato(protocolo):
    def rota(pedido: httpx.Request) -> httpx.Response:  # pragma: no cover - não pode ser chamada
        raise AssertionError(pedido.url)

    with pytest.raises(ValueError):
        cliente_http(rota).revisao_detalhe(protocolo)
    with pytest.raises(ValueError):
        cliente_http(rota).revisao_atribuir(protocolo)


# ------------------------------------------------------------------ revisão: mesa completa (#69)
CAMPOS = ["protocolo", "categoria", "minuta_resposta", "fontes"]


def edicao(versao_base: int, texto: str = "Texto FICTÍCIO da minuta.") -> dict:
    return {"versao_base": versao_base, "minuta_resposta": texto, "campos_publicos": CAMPOS}


def test_mock_versoes_e_diff_validos_contra_o_contrato(contrato):
    estado: dict = {}
    ana = cliente_mock("atendente", estado)
    nova = ana.revisao_criar_versao("SEPLAG-2026-000201", edicao(1))
    validar(contrato, nova, schema("ItemRevisao"))
    assert nova["versoes"][-1]["editado_por"] == "Ana" and nova["dicionario"]["versao"] == 2
    validar(contrato, edicao(1), schema("EdicaoMinuta"))
    for numero in (1, 2):
        validar(
            contrato, ana.revisao_obter_versao("SEPLAG-2026-000201", numero), schema("DicionarioResposta")
        )
    diff = ana.revisao_diff("SEPLAG-2026-000201", 1, 2)
    validar(contrato, diff, schema("Diff"))
    assert "+Texto FICTÍCIO da minuta." in diff["diff_unificado"]
    with pytest.raises(ErroApi) as inexistente:
        ana.revisao_obter_versao("SEPLAG-2026-000201", 9)
    assert inexistente.value.status == 404


def test_mock_edicao_segue_a_ordem_do_dominio():
    estado: dict = {}
    ana = cliente_mock("atendente", estado)
    with pytest.raises(ErroApi) as vazio:
        ana.revisao_criar_versao("SEPLAG-2026-000201", edicao(1, "   "))
    assert vazio.value.status == 422
    with pytest.raises(ErroApi) as velha:
        ana.revisao_criar_versao("SEPLAG-2026-000205", edicao(1))
    assert (velha.value.status, velha.value.tipo_curto, velha.value.extras.get("versao_atual")) == (
        409,
        "versao-desatualizada",
        2,
    )
    with pytest.raises(ErroApi) as fora:
        ana.revisao_criar_versao("SEPLAG-2026-000207", edicao(1))  # aguardando_complementacao
    assert (fora.value.status, fora.value.tipo_curto) == (409, "transicao-invalida")
    with pytest.raises(ErroApi) as gestor:
        cliente_mock("gestor", estado).revisao_criar_versao("SEPLAG-2026-000201", edicao(1))
    assert gestor.value.status == 403
    # em_correcao → aguardando_revisao ao salvar
    assert ana.revisao_criar_versao("SEPLAG-2026-000203", edicao(2))["solicitacao"]["situacao"] == (
        "aguardando_revisao"
    )


def test_mock_decisoes_validas_contra_o_contrato_e_com_rn10(contrato):
    estado: dict = {}
    bruno = cliente_mock("revisor", estado)
    bruno.revisao_criar_versao("SEPLAG-2026-000201", edicao(1))
    detalhe = bruno.revisao_detalhe("SEPLAG-2026-000201")
    assert detalhe["pode_aprovar"] is False
    assert detalhe["motivo_nao_pode_aprovar"].startswith("Você editou a última versão.")
    with pytest.raises(ErroApi) as segregacao:
        bruno.revisao_decidir("SEPLAG-2026-000201", "aprovar", 2)
    assert (segregacao.value.status, segregacao.value.tipo_curto) == (403, "segregacao-de-funcoes")
    carla = cliente_mock("gestor", estado)
    resultado = carla.revisao_decidir("SEPLAG-2026-000201", "aprovar", 2)
    validar(contrato, resultado, schema("DecisaoResultado"))
    assert resultado["situacao"] == "respondida"
    with pytest.raises(ErroApi) as de_novo:
        carla.revisao_decidir("SEPLAG-2026-000201", "aprovar", 2)
    assert (de_novo.value.status, de_novo.value.tipo_curto) == (409, "transicao-invalida")


@pytest.mark.parametrize("decisao", ["reprovar", "corrigir"])
def test_mock_reprovar_e_corrigir_exigem_justificativa(contrato, decisao):
    bruno = cliente_mock("revisor")
    for justificativa in (None, "", "ruim"):
        with pytest.raises(ErroApi) as erro:
            bruno.revisao_decidir("SEPLAG-2026-000201", decisao, 1, justificativa)
        assert erro.value.status == 422
    resultado = bruno.revisao_decidir("SEPLAG-2026-000201", decisao, 1, "Justificativa FICTÍCIA.")
    validar(contrato, resultado, schema("DecisaoResultado"))
    assert resultado["situacao"] == "em_correcao"


def test_mock_complementacao_e_reprocessamento(contrato):
    estado: dict = {}
    ana = cliente_mock("atendente", estado)
    pendencias = [{"codigo": "DOC_ILEGIVEL", "descricao": "Envie o comprovante FICTÍCIO."}]
    with pytest.raises(ErroApi) as sem:
        ana.revisao_pedir_complementacao("SEPLAG-2026-000201", 1, [])
    assert sem.value.status == 422
    resultado = ana.revisao_pedir_complementacao("SEPLAG-2026-000201", 1, pendencias, "Olá (fictício).")
    validar(contrato, resultado, schema("DecisaoResultado"))
    assert resultado["situacao"] == "aguardando_complementacao"
    regerada = ana.revisao_reprocessar("SEPLAG-2026-000203", "Cite a norma (fictício).")
    validar(contrato, regerada, schema("DecisaoResultado"))
    assert regerada["situacao"] == "em_processamento"
    assert ana.revisao_reprocessar("SEPLAG-2026-000202")["situacao"] == "em_processamento"
    with pytest.raises(ErroApi) as fora:
        ana.revisao_reprocessar("SEPLAG-2026-000205")
    assert fora.value.status == 409


def test_mock_cpf_completo_exige_permissao_e_motivo():
    with pytest.raises(ErroApi) as sem_permissao:
        cliente_mock("atendente").revisao_ver_cpf("SEPLAG-2026-000201", "Motivo FICTÍCIO suficiente.")
    assert sem_permissao.value.status == 403
    bruno = cliente_mock("revisor")
    with pytest.raises(ErroApi) as curto:
        bruno.revisao_ver_cpf("SEPLAG-2026-000201", "curto")
    assert curto.value.status == 422
    cpf = bruno.revisao_ver_cpf("SEPLAG-2026-000201", "Conferir o documento FICTÍCIO anexado.")
    assert len(cpf) == 14 and cpf[3:11] == ".230.123"  # o meio é o mesmo da máscara


def test_http_mesa_usa_os_caminhos_e_corpos_do_contrato():
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(200, json={"cpf": "000.000.000-00"})

    cliente = cliente_http(rota)
    protocolo = "SEPLAG-2026-000201"
    cliente.revisao_obter_versao(protocolo, 2)
    cliente.revisao_criar_versao(protocolo, edicao(2))
    cliente.revisao_diff(protocolo, 1, 2)
    cliente.revisao_decidir(protocolo, "aprovar", 2)
    cliente.revisao_decidir(protocolo, "reprovar", 2, "Justificativa FICTÍCIA.")
    cliente.revisao_pedir_complementacao(protocolo, 2, [{"codigo": "OUTRO", "descricao": "x"}])
    cliente.revisao_reprocessar(protocolo)
    assert cliente.revisao_ver_cpf(protocolo, "Motivo FICTÍCIO suficiente.") == "000.000.000-00"
    base = f"/v1/revisao/{protocolo}"
    assert [(p.method, p.url.path) for p in pedidos] == [
        ("GET", f"{base}/versoes/2"),
        ("POST", f"{base}/versoes"),
        ("GET", f"{base}/diff"),
        ("POST", f"{base}/decisao"),
        ("POST", f"{base}/decisao"),
        ("POST", f"{base}/complementacao"),
        ("POST", f"{base}/reprocessamento"),
        ("POST", f"{base}/solicitante/cpf"),
    ]
    corpos = [json.loads(p.content) if p.content else None for p in pedidos]
    assert corpos[1] == edicao(2)
    assert (pedidos[2].url.params["de"], pedidos[2].url.params["para"]) == ("1", "2")
    assert corpos[3] == {"decisao": "aprovar", "versao": 2}  # aprovar não manda justificativa
    assert corpos[4] == {"decisao": "reprovar", "versao": 2, "justificativa": "Justificativa FICTÍCIA."}
    assert corpos[5] == {"versao": 2, "pendencias": [{"codigo": "OUTRO", "descricao": "x"}]}
    assert corpos[6] == {}
    assert corpos[7] == {"motivo": "Motivo FICTÍCIO suficiente."}


@pytest.mark.parametrize("versao", [0, -1, "2/../x", True])
def test_http_mesa_recusa_versao_invalida(versao):
    def rota(pedido: httpx.Request) -> httpx.Response:  # pragma: no cover - não pode ser chamada
        raise AssertionError(pedido.url)

    with pytest.raises(ValueError):
        cliente_http(rota).revisao_obter_versao("SEPLAG-2026-000201", versao)


def test_capacidades_da_mesa_so_no_mock():
    for flag in ("diff_disponivel", "reprocessamento_disponivel", "cpf_completo_disponivel"):
        assert getattr(ClienteHttp, flag) is False
        assert getattr(ClienteMock, flag) is True


def test_mock_complementacao_recusa_a_pendencia_interna():
    interna = [{"codigo": "FUNDAMENTACAO_INSUFICIENTE", "descricao": "Interna (fictício)."}]
    with pytest.raises(ErroApi) as erro:
        cliente_mock("atendente").revisao_pedir_complementacao("SEPLAG-2026-000201", 1, interna)
    assert erro.value.status == 422


def test_mock_justificativa_curta_da_422_tambem_ao_aprovar():
    with pytest.raises(ErroApi) as erro:
        cliente_mock("revisor").revisao_decidir("SEPLAG-2026-000205", "aprovar", 2, "ok")
    assert erro.value.status == 422


@pytest.mark.parametrize(
    ("decisao", "justificativa", "situacao_da_versao"),
    [
        ("aprovar", None, "respondida"),
        ("reprovar", "Motivo FICTÍCIO.", "reprovada"),
        ("corrigir", "Motivo FICTÍCIO.", "em_correcao"),
    ],
)
def test_mock_grava_a_situacao_na_versao_como_o_dominio(decisao, justificativa, situacao_da_versao):
    estado: dict = {}
    bruno = cliente_mock("revisor", estado)
    bruno.revisao_decidir("SEPLAG-2026-000205", decisao, 2, justificativa)
    detalhe = bruno.revisao_detalhe("SEPLAG-2026-000205")
    assert detalhe["versoes"][-1]["situacao"] == situacao_da_versao
    assert bruno.revisao_obter_versao("SEPLAG-2026-000205", 2)["situacao"] == situacao_da_versao


def test_mock_complementacao_grava_a_situacao_na_versao():
    estado: dict = {}
    ana = cliente_mock("atendente", estado)
    pendencias = [{"codigo": "OUTRO", "descricao": "Detalhe FICTÍCIO."}]
    ana.revisao_pedir_complementacao("SEPLAG-2026-000201", 1, pendencias)
    assert ana.revisao_detalhe("SEPLAG-2026-000201")["versoes"][-1]["situacao"] == "aguardando_complementacao"


@pytest.mark.parametrize("corpo", [{}, {"cpf": ""}, {"cpf": None}, []])
def test_http_cpf_sem_o_campo_vira_erro_tecnico(corpo):
    def rota(pedido: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=corpo)

    with pytest.raises(ErroApi) as erro:
        cliente_http(rota).revisao_ver_cpf("SEPLAG-2026-000201", "Motivo FICTÍCIO suficiente.")
    assert erro.value.tecnico
