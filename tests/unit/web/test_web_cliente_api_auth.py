"""`cliente_api` da entrada (#65): MOCK simulado (S02–S07) válido contra o contrato e rotas HTTP.

Sem rede: o HTTP usa `httpx.MockTransport`. O relógio do MOCK é trocado com `monkeypatch`.
"""

import json
from datetime import UTC, datetime, timedelta

import cliente_api
import httpx
import pytest
import yaml
from cliente_api import ClienteHttp, ClienteMock, ErroApi
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012
from test_web_cliente_api import RAIZ, schema, validar

CPF_MARIA = "999.230.123-60"  # exemplo fictício do contrato
CPF_NOVO = "999.412.821-37"  # gerado ao acaso com dígitos verificadores válidos
EMAIL_MARIA = "maria.ficticia@exemplo.gov.br"
EMAIL_TERMOS = "termos.pendentes@exemplo.gov.br"
SENHA = ClienteMock.SENHA_FICTICIA
CODIGO = ClienteMock.CODIGO_FICTICIO
ACEITE = {"termo_uso_versao": "1.1", "politica_privacidade_versao": "1.1"}  # = termos_vigentes.json
ACEITE_ANTIGO = {"termo_uso_versao": "1.0", "politica_privacidade_versao": "1.0"}
PONTEIRO_TERMOS = "/paths/~1v1~1termos~1vigentes/get/responses/200/content/application~1json/schema"
PONTEIRO_LOGIN = "/paths/~1v1~1auth~1login/post/responses/200/content/application~1json/schema"
PONTEIRO_CONSENTIMENTOS = (
    "/paths/~1v1~1meus-dados~1consentimentos/post/responses/201/content/application~1json/schema"
)


@pytest.fixture(scope="module")
def contrato() -> Registry:
    documento = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
    return Registry().with_resource(
        "urn:openapi", Resource.from_contents(documento, default_specification=DRAFT202012)
    )


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 12, 18, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, segundos: int) -> None:
        self.agora += timedelta(seconds=segundos)


@pytest.fixture
def relogio(monkeypatch) -> Relogio:
    r = Relogio()
    monkeypatch.setattr(cliente_api, "_agora", r)
    return r


@pytest.fixture
def mock(relogio) -> ClienteMock:
    return ClienteMock(estado={})


def status(chamada) -> int:
    with pytest.raises(ErroApi) as erro:
        chamada()
    return erro.value.status


def com_sessao(mock: ClienteMock, tokens) -> ClienteMock:
    return ClienteMock(tokens, estado=mock._estado)


# ------------------------------------------------------------------ login + 2FA
def test_login_2fa_valido_contra_o_contrato(contrato, mock):
    resposta = mock.auth_login(EMAIL_MARIA, SENHA)
    validar(contrato, resposta, PONTEIRO_LOGIN)
    assert resposta["etapa"] == "2fa"
    assert resposta["desafio"]["email_mascarado"] == "m***@exemplo.gov.br"
    tokens = mock.auth_verificar_2fa(resposta["desafio"]["desafio_id"], CODIGO)
    validar(contrato, tokens, schema("Tokens"))
    usuario = com_sessao(mock, tokens).auth_eu()
    validar(contrato, usuario, schema("UsuarioSessao"))
    assert usuario["nome_exibicao"] == "Maria"
    assert usuario["aceites_pendentes"] == []


def test_login_por_cpf_com_ou_sem_mascara(mock):
    assert mock.auth_login(CPF_MARIA, SENHA)["etapa"] == "2fa"
    assert mock.auth_login("99923012360", SENHA)["etapa"] == "2fa"


def test_senha_errada_401_e_bloqueio_429_depois_de_5(mock, relogio):
    for _ in range(ClienteMock.TENTATIVAS_LOGIN):
        assert status(lambda: mock.auth_login(EMAIL_MARIA, "errada")) == 401
    with pytest.raises(ErroApi) as erro:
        mock.auth_login(EMAIL_MARIA, SENHA)
    assert erro.value.status == 429
    assert erro.value.retry_after == ClienteMock.BLOQUEIO_LOGIN_S
    relogio.avancar(ClienteMock.BLOQUEIO_LOGIN_S)
    assert mock.auth_login(EMAIL_MARIA, SENHA)["etapa"] == "2fa"


def test_login_de_quem_nao_existe_e_401_generico(mock):
    with pytest.raises(ErroApi) as erro:
        mock.auth_login("ninguem@exemplo.gov.br", SENHA)
    assert erro.value.status == 401
    assert "ninguem" not in erro.value.detail


def test_codigo_errado_401_e_desafio_vencido_depois_de_5(mock):
    desafio = mock.auth_login(EMAIL_MARIA, SENHA)["desafio"]["desafio_id"]
    for _ in range(ClienteMock.TENTATIVAS_CODIGO):
        assert status(lambda: mock.auth_verificar_2fa(desafio, "000000")) == 401
    assert status(lambda: mock.auth_verificar_2fa(desafio, CODIGO)) == 401  # 5 erros: não vale mais


def test_codigo_com_formato_errado_e_422_no_campo(mock):
    desafio = mock.auth_login(EMAIL_MARIA, SENHA)["desafio"]["desafio_id"]
    with pytest.raises(ErroApi) as erro:
        mock.auth_verificar_2fa(desafio, "12")
    assert erro.value.status == 422
    assert erro.value.erros[0]["campo"] == "codigo"


def test_codigo_vale_uma_vez_e_vence_em_10_minutos(mock, relogio):
    desafio = mock.auth_login(EMAIL_MARIA, SENHA)["desafio"]["desafio_id"]
    mock.auth_verificar_2fa(desafio, CODIGO)
    assert status(lambda: mock.auth_verificar_2fa(desafio, CODIGO)) == 401
    outro = mock.auth_login(EMAIL_MARIA, SENHA)["desafio"]["desafio_id"]
    relogio.avancar(ClienteMock.VALIDADE_CODIGO_S + 1)
    assert status(lambda: mock.auth_verificar_2fa(outro, CODIGO)) == 401


def test_reenvio_429_antes_de_60s_e_202_depois(contrato, mock, relogio):
    desafio = mock.auth_login(EMAIL_MARIA, SENHA)["desafio"]
    with pytest.raises(ErroApi) as erro:
        mock.auth_reenviar_codigo(desafio["desafio_id"])
    assert erro.value.status == 429
    assert erro.value.retry_after == ClienteMock.ESPERA_REENVIO_S
    relogio.avancar(ClienteMock.ESPERA_REENVIO_S)
    novo = mock.auth_reenviar_codigo(desafio["desafio_id"])
    validar(contrato, novo, schema("DesafioCodigo"))
    assert novo["desafio_id"] == desafio["desafio_id"]
    assert "email_mascarado" not in novo  # só o desafio do login informa o e-mail


def test_reenvio_zera_as_tentativas(mock, relogio):
    desafio = mock.auth_login(EMAIL_MARIA, SENHA)["desafio"]["desafio_id"]
    for _ in range(ClienteMock.TENTATIVAS_CODIGO):
        status(lambda: mock.auth_verificar_2fa(desafio, "000000"))
    relogio.avancar(ClienteMock.ESPERA_REENVIO_S)
    mock.auth_reenviar_codigo(desafio)
    assert mock.auth_verificar_2fa(desafio, CODIGO)["token_type"] == "Bearer"


def test_reenvio_de_desafio_inexistente_tambem_e_202(mock):
    assert mock.auth_reenviar_codigo("00000000-0000-4000-8000-0000000000ff")["desafio_id"].endswith("ff")


# ------------------------------------------------------------------ cadastro e confirmação
def test_cadastro_confirmacao_e_login(contrato, mock):
    desafio = mock.auth_cadastrar("Joana Exemplo", CPF_NOVO, "joana@exemplo.gov.br", SENHA, ACEITE)
    validar(contrato, desafio, schema("DesafioCodigo"))
    # e-mail ainda não confirmado: login responde o mesmo 401 genérico
    assert status(lambda: mock.auth_login("joana@exemplo.gov.br", SENHA)) == 401
    mock.auth_confirmar_email(desafio["desafio_id"], CODIGO)
    resposta = mock.auth_login(CPF_NOVO, SENHA)
    tokens = mock.auth_verificar_2fa(resposta["desafio"]["desafio_id"], CODIGO)
    assert com_sessao(mock, tokens).auth_eu()["nome_exibicao"] == "Joana"


def test_cadastro_com_cpf_ja_usado_responde_202_sem_revelar(mock):
    desafio = mock.auth_cadastrar("Outra Pessoa", CPF_MARIA, "outra@exemplo.gov.br", SENHA, ACEITE)
    assert set(desafio) == {"desafio_id", "expira_em", "reenvio_disponivel_em"}
    assert status(lambda: mock.auth_confirmar_email(desafio["desafio_id"], CODIGO)) == 401


def test_cadastro_422_por_campo(mock):
    with pytest.raises(ErroApi) as erro:
        mock.auth_cadastrar("Jo", "111.111.111-11", "sem-arroba", "senha@1234567", ACEITE)  # sem maiúscula
    assert erro.value.status == 422
    assert [e["campo"] for e in erro.value.erros] == ["nome", "cpf", "email", "senha"]
    assert erro.value.erros[-1]["mensagem"] == "Inclua ao menos uma letra maiúscula."


def test_estado_do_mock_nao_guarda_dado_pessoal_em_texto(mock):
    mock.auth_cadastrar("Joana Exemplo", CPF_NOVO, "joana@exemplo.gov.br", SENHA, ACEITE)
    texto = json.dumps(mock._estado, default=str)
    for dado in ("99941282137", "999.412.821-37", "joana@exemplo.gov.br", SENHA):
        assert dado not in texto


# ------------------------------------------------------------------ recuperação de senha
def test_recuperacao_troca_a_senha_e_encerra_sessoes(mock):
    tokens = mock.auth_verificar_2fa(mock.auth_login(EMAIL_MARIA, SENHA)["desafio"]["desafio_id"], CODIGO)
    desafio = mock.auth_iniciar_recuperacao_senha(EMAIL_MARIA)
    nova = "Outra#Senha2027x"
    mock.auth_redefinir_senha(desafio["desafio_id"], CODIGO, nova)
    assert tokens["access_token"] not in mock._estado["sessoes"]
    assert status(lambda: mock.auth_login(EMAIL_MARIA, SENHA)) == 401
    assert mock.auth_login(EMAIL_MARIA, nova)["etapa"] == "2fa"


def test_recuperacao_sem_conta_responde_202_e_codigo_nunca_confere(mock):
    desafio = mock.auth_iniciar_recuperacao_senha("ninguem@exemplo.gov.br")
    assert status(lambda: mock.auth_redefinir_senha(desafio["desafio_id"], CODIGO, "Outra#Senha2027x")) == 401


def test_recuperacao_senha_sem_numero_422_no_campo_nova_senha(mock):
    desafio = mock.auth_iniciar_recuperacao_senha(EMAIL_MARIA)
    with pytest.raises(ErroApi) as erro:
        mock.auth_redefinir_senha(desafio["desafio_id"], CODIGO, "Abcdefgh!")
    assert erro.value.erros == [{"campo": "nova_senha", "mensagem": "Inclua ao menos um número."}]


def test_recuperacao_aceita_senha_curta_da_regra_nova(mock):
    # #259: 8 caracteres com maiúscula, número e especial bastam; senha "comum" não é mais recusada
    desafio = mock.auth_iniciar_recuperacao_senha(EMAIL_MARIA)
    mock.auth_redefinir_senha(desafio["desafio_id"], CODIGO, "Mudar@123456")
    assert mock.auth_login(EMAIL_MARIA, "Mudar@123456")["etapa"] == "2fa"


# ------------------------------------------------------------------ aceite pendente
def test_conta_com_aceite_pendente_e_aceite(contrato, mock):
    desafio = mock.auth_login(EMAIL_TERMOS, SENHA)["desafio"]["desafio_id"]
    sessao = com_sessao(mock, mock.auth_verificar_2fa(desafio, CODIGO))
    usuario = sessao.auth_eu()
    validar(contrato, usuario, schema("UsuarioSessao"))
    assert usuario["aceites_pendentes"] == [
        {"tipo": "termo_uso", "versao_vigente": "1.1"},
        {"tipo": "politica_privacidade", "versao_vigente": "1.1"},
    ]
    assert status(lambda: sessao.titular_aceitar_termos(ACEITE_ANTIGO)) == 409  # versão antiga
    consentimentos = sessao.titular_aceitar_termos(
        {"termo_uso_versao": "1.1", "politica_privacidade_versao": "1.1"}
    )
    validar(contrato, consentimentos, PONTEIRO_CONSENTIMENTOS)
    assert sessao.auth_eu()["aceites_pendentes"] == []


def test_termos_vigentes_do_mock_validos_e_iguais_as_versoes_do_aceite(contrato, mock):
    termos = mock.catalogo_termos_vigentes()
    validar(contrato, termos, PONTEIRO_TERMOS)
    assert {t["tipo"]: t["versao"] for t in termos} == ClienteMock.VERSOES_VIGENTES
    assert all("FICTÍCIO" in t["texto_markdown"] for t in termos)  # nada de texto institucional


def test_cadastro_com_versao_dos_termos_que_nao_e_a_vigente_e_422(mock):
    with pytest.raises(ErroApi) as erro:
        mock.auth_cadastrar("Joana Exemplo", CPF_NOVO, "joana@exemplo.gov.br", SENHA, ACEITE_ANTIGO)
    assert erro.value.status == 422
    assert [e["campo"] for e in erro.value.erros] == ["aceite_termos"]


def test_reenvio_de_desafio_usado_ou_vencido_responde_202_mas_nao_renova(mock, relogio):
    usado = mock.auth_login(EMAIL_MARIA, SENHA)["desafio"]["desafio_id"]
    mock.auth_verificar_2fa(usado, CODIGO)
    vencido = mock.auth_login(EMAIL_MARIA, SENHA)["desafio"]["desafio_id"]
    relogio.avancar(ClienteMock.VALIDADE_CODIGO_S + 1)
    for desafio in (usado, vencido):
        assert mock.auth_reenviar_codigo(desafio)["desafio_id"] == desafio  # mesma resposta
        assert status(lambda d=desafio: mock.auth_verificar_2fa(d, CODIGO)) == 401


def test_aceite_e_consentimentos_exigem_sessao(mock):
    assert status(lambda: mock.titular_listar_consentimentos()) == 401
    assert status(lambda: mock.titular_aceitar_termos(ACEITE)) == 401


def test_atalho_entrar_como_continua_sem_aceite_pendente(mock):
    sessao = com_sessao(mock, ClienteMock.entrar_como("solicitante"))
    assert sessao.auth_eu()["aceites_pendentes"] == []
    assert [c["versao"] for c in sessao.titular_listar_consentimentos()] == ["1.1", "1.1"]


# ------------------------------------------------------------------ HTTP
def http(rota) -> ClienteHttp:
    tokens = {
        "access_token": "token-de-acesso-ficticio",
        "token_type": "Bearer",
        "expires_in": 900,
        "refresh_token": "r" * 40,
        "refresh_expires_in": 604800,
    }
    return ClienteHttp("http://api.teste", lambda: tokens, transporte=httpx.MockTransport(rota))


DESAFIO = {
    "desafio_id": "00000000-0000-4000-8000-000000000010",
    "expira_em": "2026-12-12T18:10:00Z",
    "reenvio_disponivel_em": "2026-12-12T18:01:00Z",
}


@pytest.mark.parametrize(
    ("chamar", "caminho", "corpo", "resposta"),
    [
        (
            lambda c: c.auth_cadastrar("Joana", CPF_NOVO, "j@exemplo.gov.br", SENHA, ACEITE),
            "/v1/auth/cadastro",
            {
                "nome": "Joana",
                "cpf": CPF_NOVO,
                "email": "j@exemplo.gov.br",
                "senha": SENHA,
                "aceite_termos": ACEITE,
            },
            httpx.Response(202, json=DESAFIO),
        ),
        (
            lambda c: c.auth_confirmar_email(DESAFIO["desafio_id"], CODIGO),
            "/v1/auth/confirmar-email",
            {"desafio_id": DESAFIO["desafio_id"], "codigo": CODIGO},
            httpx.Response(204),
        ),
        (
            lambda c: c.auth_reenviar_codigo(DESAFIO["desafio_id"]),
            "/v1/auth/codigo/reenvio",
            {"desafio_id": DESAFIO["desafio_id"]},
            httpx.Response(202, json=DESAFIO),
        ),
        (
            lambda c: c.auth_login(EMAIL_MARIA, SENHA),
            "/v1/auth/login",
            {"login": EMAIL_MARIA, "senha": SENHA},
            httpx.Response(
                200, json={"etapa": "2fa", "desafio": {**DESAFIO, "email_mascarado": "m***@x.br"}}
            ),
        ),
        (
            lambda c: c.auth_iniciar_recuperacao_senha(EMAIL_MARIA),
            "/v1/auth/senha/recuperacao",
            {"login": EMAIL_MARIA},
            httpx.Response(202, json=DESAFIO),
        ),
        (
            lambda c: c.auth_redefinir_senha(DESAFIO["desafio_id"], CODIGO, SENHA),
            "/v1/auth/senha/redefinicao",
            {"desafio_id": DESAFIO["desafio_id"], "codigo": CODIGO, "nova_senha": SENHA},
            httpx.Response(204),
        ),
    ],
)
def test_http_rotas_publicas_sem_token(chamar, caminho, corpo, resposta):
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return resposta

    chamar(http(rota))
    assert pedidos[0].method == "POST"
    assert pedidos[0].url.path == caminho
    assert json.loads(pedidos[0].content) == corpo
    assert "Authorization" not in pedidos[0].headers


def test_http_termos_vigentes_e_publico_sem_token():
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(200, json=ClienteMock().catalogo_termos_vigentes())

    assert len(http(rota).catalogo_termos_vigentes()) == 2
    assert (pedidos[0].method, pedidos[0].url.path) == ("GET", "/v1/termos/vigentes")
    assert "Authorization" not in pedidos[0].headers


def test_http_codigo_errado_401_nao_tenta_renovar_token():
    caminhos: list[str] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        caminhos.append(pedido.url.path)
        return httpx.Response(401, json={"type": "about:blank", "title": "x", "status": 401})

    with pytest.raises(ErroApi):
        http(rota).auth_verificar_2fa(DESAFIO["desafio_id"], CODIGO)
    assert caminhos == ["/v1/auth/2fa"]


def test_http_consentimentos_com_token():
    pedidos: list[httpx.Request] = []

    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(201 if pedido.method == "POST" else 200, json=[])

    cliente = http(rota)
    cliente.titular_aceitar_termos(ACEITE)
    cliente.titular_listar_consentimentos()
    assert [(p.method, p.url.path) for p in pedidos] == [
        ("POST", "/v1/meus-dados/consentimentos"),
        ("GET", "/v1/meus-dados/consentimentos"),
    ]
    assert json.loads(pedidos[0].content) == ACEITE
    assert all(p.headers["Authorization"] == "Bearer token-de-acesso-ficticio" for p in pedidos)


@pytest.mark.parametrize(
    ("email", "perfil", "permissao"),
    [
        ("analista.ficticia@exemplo.gov.br", "revisor", "minuta:aprovar"),
        ("atendente.ficticia@exemplo.gov.br", "atendente", "fila:ver"),
        ("gestor.ficticia@exemplo.gov.br", "gestor", "dashboard:ver"),
        ("curador.ficticio@exemplo.gov.br", "curador_acervo", "acervo:gerenciar"),
        ("auditor.ficticio@exemplo.gov.br", "auditor", "auditoria:ver"),
        ("admin.ficticio@exemplo.gov.br", "admin", "admin:gerenciar"),
    ],
)
def test_contas_da_equipe_entram_pela_pagina_com_o_perfil_delas(mock, email, perfil, permissao):
    """#215: login + 2FA com a conta fictícia da equipe dá a sessão do perfil, sem atalho."""
    resposta = mock.auth_login(email, SENHA)
    tokens = mock.auth_verificar_2fa(resposta["desafio"]["desafio_id"], CODIGO)
    usuario = com_sessao(mock, tokens).auth_eu()
    assert perfil in usuario["papeis"]
    assert permissao in usuario["permissoes"]
    assert not usuario["aceites_pendentes"]


def test_cpfs_das_contas_ficticias_sao_unicos_e_validos():
    from componentes.cpf import cpf_valido

    cpfs = [c["cpf"] for c in ClienteMock.CONTAS_FICTICIAS]
    assert len(set(cpfs)) == len(cpfs)
    assert all(cpf_valido(c) for c in cpfs)
