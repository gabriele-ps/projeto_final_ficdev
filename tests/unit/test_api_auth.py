"""Issue #26: router /v1/auth contra o contrato (schemas lidos de contracts/openapi.yaml).

Sem rede nem banco: serviço com repositório e notificador em memória e relógio controlado.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

import pytest
import yaml
from apoio_auth import CHAVE_CODIGOS_TESTE, CHAVE_JWT_TESTE, SENHA_FORTE, formatar_cpf, gerar_cpf
from fastapi import Depends
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from seplag_ia.api.auth import (
    UsuarioAutenticado,
    criar_servico_padrao,
    usuario_com_aceites_em_dia,
)
from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.seguranca.tokens import ChaveJwtAusente, EmissorTokens
from seplag_ia.dominio.autenticacao import (
    VERSOES_VIGENTES,
    NotificadorConsole,
    NotificadorMemoria,
    RepositorioMemoria,
    ServicoAutenticacao,
)

CONTRATO = yaml.safe_load(
    (Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
)
AUTH = PREFIXO_V1 + "/auth"
CPF = gerar_cpf("529982247")
CPF_FMT = formatar_cpf(CPF)
EMAIL = "maria.ficticia@exemplo.gov.br"
SENHA = SENHA_FORTE
CADASTRO = {
    "nome": "Maria Fictícia da Silva",
    "cpf": CPF_FMT,
    "email": EMAIL,
    "senha": SENHA,
    "aceite_termos": {"termo_uso_versao": "1.0", "politica_privacidade_versao": "1.0"},
}


def validar(nome_schema: str, corpo) -> None:
    """Valida ``corpo`` contra ``components.schemas.<nome_schema>`` do contrato."""
    schema = {"$ref": f"#/components/schemas/{nome_schema}", "components": CONTRATO["components"]}
    validador = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    erros = [e.message for e in validador.iter_errors(corpo)]
    assert not erros, erros


def status_do_contrato(caminho: str, metodo: str) -> set[int]:
    return {int(s) for s in CONTRATO["paths"][caminho][metodo]["responses"]}


def problema(resp, status: int) -> dict:
    assert resp.status_code == status, resp.text
    assert resp.headers["content-type"].startswith("application/problem+json")
    corpo = resp.json()
    validar("Problema", corpo)
    return corpo


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.agora


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture
def notif():
    return NotificadorMemoria()


@pytest.fixture
def svc(notif, relogio):
    return ServicoAutenticacao(
        repositorio=RepositorioMemoria(),
        notificador=notif,
        emissor=EmissorTokens(CHAVE_JWT_TESTE),
        chave_codigos=CHAVE_CODIGOS_TESTE,
        relogio=relogio,
    )


@pytest.fixture
def app(svc):
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste"}), autenticacao=svc)

    @app.get(PREFIXO_V1 + "/_teste/protegida")
    def protegida(u: Annotated[UsuarioAutenticado, Depends(usuario_com_aceites_em_dia)]) -> dict:
        return {"ok": True}

    return app


@pytest.fixture
def cli(app):
    return TestClient(app)


def cadastrar_e_confirmar(cli, notif, corpo=None) -> None:
    resp = cli.post(AUTH + "/cadastro", json=corpo or CADASTRO)
    desafio_id = resp.json()["desafio_id"]
    resp = cli.post(
        AUTH + "/confirmar-email",
        json={"desafio_id": desafio_id, "codigo": notif.ultimo_codigo(desafio_id)},
    )
    assert resp.status_code == 204


def logar(cli, login=CPF_FMT, senha=SENHA) -> dict:
    resp = cli.post(AUTH + "/login", json={"login": login, "senha": senha})
    assert resp.status_code == 200, resp.text
    return resp.json()["tokens"]


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# ------------------------------------------------------------------ rotas e operationIds
def test_rotas_e_operation_ids_batem_com_o_contrato(app):
    gerado = app.openapi()["paths"]
    esperado = {
        ("/v1/auth/cadastro", "post"): "auth_cadastrar",
        ("/v1/auth/confirmar-email", "post"): "auth_confirmar_email",
        ("/v1/auth/codigo/reenvio", "post"): "auth_reenviar_codigo",
        ("/v1/auth/login", "post"): "auth_login",
        ("/v1/auth/refresh", "post"): "auth_refresh",
        ("/v1/auth/logout", "post"): "auth_logout",
        ("/v1/auth/eu", "get"): "auth_eu",
    }
    for (caminho, metodo), op in esperado.items():
        assert gerado[caminho][metodo]["operationId"] == op
        assert CONTRATO["paths"][caminho][metodo]["operationId"] == op


# ------------------------------------------------------------------ cadastro
def test_cadastro_202_bate_com_desafio_codigo(cli, notif):
    resp = cli.post(AUTH + "/cadastro", json=CADASTRO)
    assert resp.status_code == 202
    assert 202 in status_do_contrato("/v1/auth/cadastro", "post")
    validar("DesafioCodigo", resp.json())
    assert set(resp.json()) == {"desafio_id", "expira_em", "reenvio_disponivel_em"}
    assert "email" not in resp.text and EMAIL not in resp.text


def test_cadastro_duplicado_responde_igual(cli, notif):
    cadastrar_e_confirmar(cli, notif)
    for corpo in (
        CADASTRO,
        {**CADASTRO, "email": "outra@exemplo.gov.br"},
        {**CADASTRO, "cpf": gerar_cpf("111444777")},
    ):
        resp = cli.post(AUTH + "/cadastro", json=corpo)
        assert resp.status_code == 202
        validar("DesafioCodigo", resp.json())
        assert set(resp.json()) == {"desafio_id", "expira_em", "reenvio_disponivel_em"}
    assert notif.avisos == [EMAIL, EMAIL, EMAIL]  # sempre ao e-mail da conta existente


@pytest.mark.parametrize(
    "cpf", ["111.111.111-11", CPF[:10] + "0" if CPF[10] != "0" else CPF[:10] + "1", "123"]
)
def test_cadastro_cpf_invalido_422_sem_ecoar(cli, cpf):
    corpo = problema(cli.post(AUTH + "/cadastro", json={**CADASTRO, "cpf": cpf}), 422)
    assert corpo["erros"][0]["campo"] == "cpf"
    # O correlation_id é um UUID aleatório e pode conter "123" por acaso.
    sem_correlacao = {k: v for k, v in corpo.items() if k != "correlation_id"}
    assert cpf not in str(sem_correlacao)


def test_cadastro_senha_fraca_422_com_todas_as_regras(cli):
    corpo = problema(cli.post(AUTH + "/cadastro", json={**CADASTRO, "senha": "mariaficticia1"}), 422)
    assert {e["campo"] for e in corpo["erros"]} == {"senha"}
    mensagens = " ".join(e["mensagem"] for e in corpo["erros"])
    assert "maiúscula" in mensagens and "símbolo" in mensagens and "nome, CPF ou e-mail" in mensagens
    assert "mariaficticia1" not in str(corpo)


def test_cadastro_senha_curta_e_email_invalido(cli):
    corpo = problema(cli.post(AUTH + "/cadastro", json={**CADASTRO, "senha": "Ab1!", "email": "x"}), 422)
    assert {e["campo"] for e in corpo["erros"]} == {"senha", "email"}


def test_cadastro_aceite_com_campo_extra_e_recusado(cli):
    aceite = {**CADASTRO["aceite_termos"], "outro": "x"}
    problema(cli.post(AUTH + "/cadastro", json={**CADASTRO, "aceite_termos": aceite}), 422)


# ------------------------------------------------------------------ código
def test_confirmar_email_204_e_codigo_errado_401(cli, notif):
    desafio_id = cli.post(AUTH + "/cadastro", json=CADASTRO).json()["desafio_id"]
    certo = notif.ultimo_codigo(desafio_id)
    errado = f"{(int(certo) + 1) % 10**6:06d}"
    resp = cli.post(AUTH + "/confirmar-email", json={"desafio_id": desafio_id, "codigo": errado})
    problema(resp, 401)
    assert resp.headers["WWW-Authenticate"] == "Bearer"
    resp = cli.post(AUTH + "/confirmar-email", json={"desafio_id": desafio_id, "codigo": certo})
    assert resp.status_code == 204 and resp.content == b""
    assert 204 in status_do_contrato("/v1/auth/confirmar-email", "post")


@pytest.mark.parametrize("codigo", ["12345", "1234567", "abcdef", "１２３４５６"])
def test_codigo_com_formato_invalido_422(cli, codigo):
    resp = cli.post(
        AUTH + "/confirmar-email",
        json={"desafio_id": "00000000-0000-4000-8000-000000000000", "codigo": codigo},
    )
    problema(resp, 422)


def test_reenvio_sempre_202_e_429_com_retry_after(cli, relogio):
    falso = "00000000-0000-4000-8000-000000000000"
    resp = cli.post(AUTH + "/codigo/reenvio", json={"desafio_id": falso})
    assert resp.status_code == 202
    validar("DesafioCodigo", resp.json())
    assert resp.json()["desafio_id"] == falso
    resp = cli.post(AUTH + "/codigo/reenvio", json={"desafio_id": falso})
    corpo = problema(resp, 429)
    assert corpo["type"].endswith("/muitas-requisicoes")
    assert resp.headers["Retry-After"] == "60"
    assert 429 in status_do_contrato("/v1/auth/codigo/reenvio", "post")
    relogio.agora += timedelta(seconds=60)
    assert cli.post(AUTH + "/codigo/reenvio", json={"desafio_id": falso}).status_code == 202


def test_reenvio_com_uuid_invalido_422(cli):
    problema(cli.post(AUTH + "/codigo/reenvio", json={"desafio_id": "nao-e-uuid"}), 422)


# ------------------------------------------------------------------ login
def test_login_200_bate_com_login_resposta(cli, notif):
    cadastrar_e_confirmar(cli, notif)
    resp = cli.post(AUTH + "/login", json={"login": EMAIL, "senha": SENHA})
    assert resp.status_code == 200
    validar("LoginResposta", resp.json())
    validar("Tokens", resp.json()["tokens"])
    assert resp.json()["etapa"] == "concluido"
    tokens = resp.json()["tokens"]
    assert tokens["token_type"] == "Bearer" and tokens["expires_in"] == 900
    assert tokens["refresh_expires_in"] == 604800
    assert resp.headers["Cache-Control"] == "no-store"


def test_login_erro_generico_identico(cli, notif):
    cadastrar_e_confirmar(cli, notif)
    corpos = []
    for login, senha in [
        (CPF_FMT, "Senha-Errada#2026"),
        (gerar_cpf("111444777"), SENHA),
        ("ninguem@exemplo.gov.br", SENHA),
    ]:
        resp = cli.post(AUTH + "/login", json={"login": login, "senha": senha})
        corpo = problema(resp, 401)
        assert resp.headers["WWW-Authenticate"] == "Bearer"
        corpo.pop("correlation_id")
        corpos.append(corpo)
    assert corpos[0] == corpos[1] == corpos[2]
    assert corpos[0]["detail"] == "CPF/e-mail ou senha inválidos."


def test_login_entrada_invalida_422(cli):
    problema(cli.post(AUTH + "/login", json={"login": "abc", "senha": ""}), 422)


# ------------------------------------------------------------------ refresh e logout
def test_refresh_rotaciona_e_reuso_derruba_a_sessao(cli, notif):
    cadastrar_e_confirmar(cli, notif)
    t1 = logar(cli)
    resp = cli.post(AUTH + "/refresh", json={"refresh_token": t1["refresh_token"]})
    assert resp.status_code == 200
    validar("Tokens", resp.json())
    assert resp.headers["Cache-Control"] == "no-store"
    t2 = resp.json()
    assert t2["refresh_token"] != t1["refresh_token"]
    problema(cli.post(AUTH + "/refresh", json={"refresh_token": t1["refresh_token"]}), 401)
    problema(cli.post(AUTH + "/refresh", json={"refresh_token": t2["refresh_token"]}), 401)
    problema(cli.get(AUTH + "/eu", headers=bearer(t2["access_token"])), 401)


def test_refresh_curto_422(cli):
    problema(cli.post(AUTH + "/refresh", json={"refresh_token": "curto"}), 422)


def test_logout_204_revoga_a_sessao(cli, notif):
    cadastrar_e_confirmar(cli, notif)
    a, b = logar(cli), logar(cli)
    resp = cli.post(AUTH + "/logout", headers=bearer(a["access_token"]))
    assert resp.status_code == 204 and resp.content == b""
    problema(cli.get(AUTH + "/eu", headers=bearer(a["access_token"])), 401)
    problema(cli.post(AUTH + "/refresh", json={"refresh_token": a["refresh_token"]}), 401)
    assert cli.get(AUTH + "/eu", headers=bearer(b["access_token"])).status_code == 200


def test_logout_sem_token_401(cli):
    resp = cli.post(AUTH + "/logout")
    problema(resp, 401)
    assert resp.headers["WWW-Authenticate"] == "Bearer"


# ------------------------------------------------------------------ eu e usuario_atual
def test_eu_200_bate_com_usuario_sessao(cli, notif):
    cadastrar_e_confirmar(cli, notif)
    resp = cli.get(AUTH + "/eu", headers=bearer(logar(cli)["access_token"]))
    assert resp.status_code == 200
    validar("UsuarioSessao", resp.json())
    corpo = resp.json()
    assert corpo["nome_exibicao"] == "Maria"
    assert corpo["email_mascarado"] == "m***@exemplo.gov.br"
    assert corpo["papeis"] == ["solicitante"]
    assert corpo["aceites_pendentes"] == []
    assert CPF not in resp.text and EMAIL not in resp.text


@pytest.mark.parametrize(
    "cabecalhos",
    [
        {},
        {"Authorization": "Bearer"},
        {"Authorization": "Basic dXN1YXJpbzpzZW5oYQ=="},
        {"Authorization": "Bearer abc.def.ghi"},
        {"Authorization": "Token xyz"},
    ],
)
def test_eu_sem_token_valido_401(cli, cabecalhos):
    resp = cli.get(AUTH + "/eu", headers=cabecalhos)
    corpo = problema(resp, 401)
    assert resp.headers["WWW-Authenticate"] == "Bearer"
    assert corpo["type"].endswith("/nao-autenticado")


def test_access_expirado_401(cli, notif, relogio):
    cadastrar_e_confirmar(cli, notif)
    token = logar(cli)["access_token"]
    relogio.agora += timedelta(minutes=15)
    problema(cli.get(AUTH + "/eu", headers=bearer(token)), 401)


def test_cadastro_com_versao_dos_termos_diferente_da_vigente_422(cli):
    corpo = {**CADASTRO, "aceite_termos": {"termo_uso_versao": "0.9", "politica_privacidade_versao": "2.0"}}
    erros = problema(cli.post(AUTH + "/cadastro", json=corpo), 422)["erros"]
    assert {e["campo"] for e in erros} == {
        "aceite_termos.termo_uso_versao",
        "aceite_termos.politica_privacidade_versao",
    }


def test_aceite_pendente_403_fora_do_auth_mas_eu_funciona(cli, notif, monkeypatch):
    cadastrar_e_confirmar(cli, notif)
    token = logar(cli)["access_token"]
    # Nova versão do termo publicada depois do aceite.
    monkeypatch.setitem(VERSOES_VIGENTES, "termo_uso", "1.1")
    eu = cli.get(AUTH + "/eu", headers=bearer(token))
    assert eu.status_code == 200
    validar("UsuarioSessao", eu.json())
    assert eu.json()["aceites_pendentes"] == [{"tipo": "termo_uso", "versao_vigente": "1.1"}]
    corpo = problema(cli.get(PREFIXO_V1 + "/_teste/protegida", headers=bearer(token)), 403)
    assert corpo["type"].endswith("/aceite-pendente")


def test_rota_protegida_com_aceites_em_dia(cli, notif):
    cadastrar_e_confirmar(cli, notif)
    token = logar(cli)["access_token"]
    assert cli.get(PREFIXO_V1 + "/_teste/protegida", headers=bearer(token)).json() == {"ok": True}
    problema(cli.get(PREFIXO_V1 + "/_teste/protegida"), 401)


# ------------------------------------------------------------------ configuração
class _RepositorioPersistenteFalso:
    """Simula um repositório que não é o de memória (como será o Postgres), delegando à memória."""

    def __init__(self) -> None:
        self._interno = RepositorioMemoria()

    def __getattr__(self, nome):
        return getattr(self._interno, nome)


def _app_publicado(ambiente, autenticacao=None, com_segredo=True):
    env = {"AMBIENTE": ambiente}
    if com_segredo:
        env["JWT_SEGREDO"] = CHAVE_JWT_TESTE.decode()
    app = criar_app(carregar_configuracao(env), autenticacao=autenticacao)

    @app.get(PREFIXO_V1 + "/_teste/protegida")
    def protegida(u: Annotated[UsuarioAutenticado, Depends(usuario_com_aceites_em_dia)]) -> dict:
        return {"ok": True}

    return TestClient(app)


def _servico_indisponivel(resp) -> None:
    corpo = problema(resp, 503)
    assert corpo["type"].endswith("/servico-indisponivel")
    assert corpo["detail"] == "Autenticação indisponível: persistência não configurada."


@pytest.mark.parametrize("ambiente", ["producao", "preview"])
@pytest.mark.parametrize("com_segredo", [True, False])
def test_publicado_sem_persistencia_sobe_e_so_a_auth_responde_503(ambiente, com_segredo, registros_log):
    cli = _app_publicado(ambiente, com_segredo=com_segredo)
    assert cli.get("/health").status_code == 200
    _servico_indisponivel(cli.post(AUTH + "/login", json={"login": CPF_FMT, "senha": SENHA}))
    _servico_indisponivel(cli.post(AUTH + "/cadastro", json=CADASTRO))
    _servico_indisponivel(cli.get(AUTH + "/eu"))
    _servico_indisponivel(cli.get(AUTH + "/eu", headers=bearer("abc.def.ghi")))
    _servico_indisponivel(cli.post(AUTH + "/logout"))
    _servico_indisponivel(cli.get(PREFIXO_V1 + "/_teste/protegida"))
    erros = [r for r in registros_log.registros if r.getMessage() == "autenticacao_indisponivel"]
    assert erros and erros[0].levelname == "ERROR"


def test_publicado_nao_usa_memoria_injetada_em_silencio(svc):
    """Mesmo injetado, repositório em memória em produção deixa a auth em 503."""
    cli = _app_publicado("producao", autenticacao=svc)
    assert cli.get("/health").status_code == 200
    _servico_indisponivel(cli.post(AUTH + "/login", json={"login": CPF_FMT, "senha": SENHA}))


def test_publicado_com_notificador_de_console_tambem_fica_indisponivel(relogio):
    svc = ServicoAutenticacao(
        _RepositorioPersistenteFalso(),
        NotificadorConsole(),
        EmissorTokens(CHAVE_JWT_TESTE),
        CHAVE_CODIGOS_TESTE,
    )
    _servico_indisponivel(
        _app_publicado("producao", autenticacao=svc).post(AUTH + "/cadastro", json=CADASTRO)
    )


def test_publicado_com_persistencia_configurada_funciona(notif, relogio):
    svc = ServicoAutenticacao(
        _RepositorioPersistenteFalso(),
        notif,
        EmissorTokens(CHAVE_JWT_TESTE),
        CHAVE_CODIGOS_TESTE,
        relogio=relogio,
    )
    cli = _app_publicado("producao", autenticacao=svc)
    cadastrar_e_confirmar(cli, notif)
    assert cli.get(AUTH + "/eu", headers=bearer(logar(cli)["access_token"])).status_code == 200


def test_503_esta_no_contrato_das_operacoes_de_auth():
    for caminho, metodo in [
        ("/v1/auth/cadastro", "post"),
        ("/v1/auth/confirmar-email", "post"),
        ("/v1/auth/codigo/reenvio", "post"),
        ("/v1/auth/login", "post"),
        ("/v1/auth/refresh", "post"),
        ("/v1/auth/logout", "post"),
        ("/v1/auth/eu", "get"),
    ]:
        assert 503 in status_do_contrato(caminho, metodo), caminho


def test_jwt_segredo_curto_nao_sobe():
    with pytest.raises(ChaveJwtAusente):
        criar_app(carregar_configuracao({"AMBIENTE": "desenvolvimento", "JWT_SEGREDO": "curto"}))


def test_jwt_segredo_nao_aparece_no_repr_da_config():
    segredo = CHAVE_JWT_TESTE.decode()
    config = carregar_configuracao({"AMBIENTE": "producao", "JWT_SEGREDO": segredo})
    assert segredo not in repr(config) and segredo not in str(config.model_dump())


def test_servico_padrao_avisa_que_e_em_memoria(registros_log):
    criar_servico_padrao(carregar_configuracao({"AMBIENTE": "desenvolvimento"}))
    assert "autenticacao_em_memoria" in registros_log.mensagens()
    assert "jwt_chave_efemera" in registros_log.mensagens()


def test_app_padrao_fluxo_completo(notif):
    """Com o serviço padrão (console), cadastro e login respondem conforme o contrato."""
    cli = TestClient(criar_app(carregar_configuracao({"AMBIENTE": "teste"})))
    resp = cli.post(AUTH + "/cadastro", json=CADASTRO)
    assert resp.status_code == 202
    problema(cli.post(AUTH + "/login", json={"login": CPF_FMT, "senha": SENHA}), 401)  # conta pendente


# ------------------------------------------------------------------ logs sem PII
def test_fluxo_http_nao_registra_pii_nem_segredos(cli, notif, registros_log):
    resp = cli.post(AUTH + "/cadastro", json=CADASTRO)
    desafio_id = resp.json()["desafio_id"]
    codigo = notif.ultimo_codigo(desafio_id)
    cli.post(AUTH + "/confirmar-email", json={"desafio_id": desafio_id, "codigo": codigo})
    cli.post(AUTH + "/login", json={"login": EMAIL, "senha": "Senha-Errada#2026"})
    cli.post(AUTH + "/cadastro", json={**CADASTRO, "cpf": "111.111.111-11"})
    tokens = logar(cli)
    tokens2 = cli.post(AUTH + "/refresh", json={"refresh_token": tokens["refresh_token"]}).json()
    cli.post(AUTH + "/refresh", json={"refresh_token": tokens["refresh_token"]})
    cli.get(AUTH + "/eu", headers=bearer(tokens2["access_token"]))
    cli.post(AUTH + "/logout", headers=bearer(tokens2["access_token"]))
    assert registros_log.registros
    for texto in (registros_log.texto_bruto(), registros_log.texto_json()):
        for proibido in (
            CPF,
            CPF_FMT,
            EMAIL,
            SENHA,
            "Senha-Errada#2026",
            codigo,
            tokens["access_token"],
            tokens["refresh_token"],
            tokens2["refresh_token"],
            "Fictícia",
        ):
            assert proibido not in texto, proibido


# ------------------------------------------------------------------ lacunas apontadas pela QA
def _jwt_forjado(claims_extra=None, chave=CHAVE_JWT_TESTE, alg="HS256", remover=()):
    import jwt as pyjwt

    from seplag_ia.core.seguranca.tokens import EMISSOR

    iat = int(datetime(2026, 12, 12, 12, 0, tzinfo=UTC).timestamp())
    claims = {
        "sub": "6f1c1b7e-0000-4000-8000-000000000001",
        "papeis": ["admin"],
        "sid": "6f1c1b7e-0000-4000-8000-0000000000aa",
        "jti": "j",
        "iat": iat,
        "exp": iat + 900,
        "iss": EMISSOR,
        "tipo": "acesso",
        **(claims_extra or {}),
    }
    for c in remover:
        claims.pop(c)
    return pyjwt.encode(claims, None if alg == "none" else chave, algorithm=alg)


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(_jwt_forjado(alg="none"), id="alg-none"),
        pytest.param(_jwt_forjado(chave=b"x" * 40), id="chave-errada"),
        pytest.param(_jwt_forjado(alg="HS512", chave=CHAVE_JWT_TESTE + b"y" * 32), id="outro-alg"),
        pytest.param(_jwt_forjado(remover=("exp",)), id="sem-exp"),
        pytest.param(_jwt_forjado({"tipo": "refresh"}), id="tipo-errado"),
        pytest.param(_jwt_forjado(), id="assinatura-valida-mas-sessao-inexistente"),
    ],
)
def test_bearer_forjado_ou_invalido_401_com_www_authenticate(cli, token):
    resp = cli.get(AUTH + "/eu", headers=bearer(token))
    problema(resp, 401)
    assert resp.headers["WWW-Authenticate"] == "Bearer"


def test_refresh_opaco_nao_serve_como_bearer(cli, notif):
    cadastrar_e_confirmar(cli, notif)
    tokens = logar(cli)
    problema(cli.get(AUTH + "/eu", headers=bearer(tokens["refresh_token"])), 401)
    # O access JWT passa de 128 caracteres (maxLength do contrato): recusado já na validação.
    problema(cli.post(AUTH + "/refresh", json={"refresh_token": tokens["access_token"]}), 422)
    problema(cli.post(AUTH + "/refresh", json={"refresh_token": tokens["access_token"][:128]}), 401)


def test_refresh_depois_do_logout_401_e_erro_identico_ao_desconhecido(cli, notif):
    cadastrar_e_confirmar(cli, notif)
    tokens = logar(cli)
    cli.post(AUTH + "/logout", headers=bearer(tokens["access_token"]))
    revogado = problema(cli.post(AUTH + "/refresh", json={"refresh_token": tokens["refresh_token"]}), 401)
    desconhecido = problema(cli.post(AUTH + "/refresh", json={"refresh_token": "x" * 43}), 401)
    for c in (revogado, desconhecido):
        c.pop("correlation_id")
    assert revogado == desconhecido


def test_codigo_de_outro_desafio_nao_confirma(cli, notif):
    a = cli.post(AUTH + "/cadastro", json=CADASTRO).json()["desafio_id"]
    outro = {**CADASTRO, "cpf": formatar_cpf(gerar_cpf("111444777")), "email": "joao.ficticio@exemplo.gov.br"}
    b = cli.post(AUTH + "/cadastro", json=outro).json()["desafio_id"]
    codigo_b = notif.ultimo_codigo(b)
    if codigo_b == notif.ultimo_codigo(a):  # colisão improvável de 6 dígitos
        pytest.skip("códigos iguais por acaso")
    problema(cli.post(AUTH + "/confirmar-email", json={"desafio_id": a, "codigo": codigo_b}), 401)
    problema(cli.post(AUTH + "/login", json={"login": CPF_FMT, "senha": SENHA}), 401)  # conta segue pendente


def test_cadastro_duplicado_indistinguivel_do_novo_em_status_cabecalhos_e_forma(cli, notif):
    novo = cli.post(AUTH + "/cadastro", json=CADASTRO)
    cli.post(
        AUTH + "/confirmar-email",
        json={
            "desafio_id": novo.json()["desafio_id"],
            "codigo": notif.ultimo_codigo(novo.json()["desafio_id"]),
        },
    )
    dup = cli.post(AUTH + "/cadastro", json=CADASTRO)

    def forma(r):
        return {k: v for k, v in r.headers.items() if k.lower() not in {"x-correlation-id", "x-request-id"}}

    assert dup.status_code == novo.status_code == 202
    assert forma(dup).keys() == forma(novo).keys()
    assert {k: v for k, v in forma(dup).items() if k != "content-length"} == {
        k: v for k, v in forma(novo).items() if k != "content-length"
    }
    assert dup.headers["content-length"] == novo.headers["content-length"]
    assert dup.json().keys() == novo.json().keys()
    assert len(dup.json()["desafio_id"]) == len(novo.json()["desafio_id"])
    # desafio fantasma do duplicado não confirma nada
    problema(
        cli.post(
            AUTH + "/confirmar-email",
            json={"desafio_id": dup.json()["desafio_id"], "codigo": "000000"},
        ),
        401,
    )


@pytest.mark.parametrize("cpf", ["５２９９８２２４７２５", "٥٢٩٩٨٢٢٤٧٢٥", "529.982.247-２５"])
def test_cpf_com_digitos_unicode_e_recusado_no_cadastro_e_generico_no_login(cli, notif, cpf):
    problema(cli.post(AUTH + "/cadastro", json={**CADASTRO, "cpf": cpf}), 422)
    cadastrar_e_confirmar(cli, notif)
    corpo = problema(cli.post(AUTH + "/login", json={"login": cpf, "senha": SENHA}), 401)
    assert corpo["detail"] == "CPF/e-mail ou senha inválidos."


def test_respostas_de_erro_e_logs_completos_sem_pii(cli, notif, registros_log):
    """Varre respostas de erro e TODOS os atributos de cada LogRecord (inclui ``extra``)."""
    cadastrar_e_confirmar(cli, notif)
    tokens = logar(cli)
    respostas = [
        cli.post(AUTH + "/login", json={"login": CPF_FMT, "senha": "Senha-Errada#2026"}),
        cli.post(AUTH + "/login", json={"login": EMAIL, "senha": "Senha-Errada#2026"}),
        cli.post(AUTH + "/cadastro", json={**CADASTRO, "cpf": "111.111.111-11"}),
        cli.post(AUTH + "/cadastro", json={**CADASTRO, "senha": "fraca"}),
        cli.post(AUTH + "/refresh", json={"refresh_token": "z" * 43}),
        cli.get(AUTH + "/eu", headers=bearer("lixo.lixo.lixo")),
    ]
    proibidos = [
        CPF,
        CPF_FMT,
        EMAIL,
        SENHA,
        "Senha-Errada#2026",
        "fraca",
        tokens["refresh_token"],
        "Fictícia",
    ]
    for r in respostas:
        assert r.status_code >= 400
        for p in proibidos:
            assert p not in r.text, (p, r.text)
    padrao = set(vars(__import__("logging").LogRecord("n", 0, "p", 0, "m", (), None)))
    for reg in registros_log.registros:
        blob = " ".join(str(v) for k, v in vars(reg).items() if k not in padrao or k in {"msg", "args"})
        blob += reg.getMessage()
        for p in [*proibidos, tokens["access_token"]]:
            assert p not in blob, (p, reg.getMessage())


def test_contrato_limita_refresh_token_a_128():
    corpo = CONTRATO["paths"]["/v1/auth/refresh"]["post"]["requestBody"]["content"]["application/json"]
    assert corpo["schema"]["properties"]["refresh_token"] == {
        "type": "string",
        "minLength": 32,
        "maxLength": 128,
    }
    assert "requestBody" not in CONTRATO["paths"]["/v1/auth/logout"]["post"]  # logout não tem corpo


def test_refresh_acima_de_128_caracteres_422(cli):
    erros = problema(cli.post(AUTH + "/refresh", json={"refresh_token": "x" * 129}), 422)["erros"]
    assert erros[0]["campo"] == "refresh_token"
