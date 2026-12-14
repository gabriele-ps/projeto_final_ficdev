"""Issue #26: access JWT (RNF-SEG-04) — validação estrita — e refresh opaco."""

import base64
import json
from datetime import UTC, datetime, timedelta

import jwt
import pytest

from seplag_ia.core.seguranca.tokens import (
    EMISSOR,
    TTL_ACESSO_SEGUNDOS,
    TTL_REFRESH_SEGUNDOS,
    ChaveJwtAusente,
    EmissorTokens,
    TokenInvalido,
    derivar_chave,
    gerar_refresh,
    hash_refresh,
    resolver_chave_jwt,
)

CHAVE = b"chave-ficticia-de-teste-" + b"0" * 16
AGORA = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
USUARIO = "6f1c1b7e-0000-4000-8000-000000000001"
SID = "6f1c1b7e-0000-4000-8000-0000000000aa"


@pytest.fixture
def emissor():
    return EmissorTokens(CHAVE)


def _claims_validos(**extra):
    iat = int(AGORA.timestamp())
    base = {
        "sub": USUARIO,
        "papeis": ["solicitante"],
        "sid": SID,
        "jti": "j1",
        "iat": iat,
        "exp": iat + 900,
        "iss": EMISSOR,
        "tipo": "acesso",
    }
    base.update(extra)
    return base


def test_ttls_da_rnf():
    assert TTL_ACESSO_SEGUNDOS == 900
    assert TTL_REFRESH_SEGUNDOS == 7 * 24 * 3600


def test_emite_e_valida_com_todos_os_claims(emissor):
    token = emissor.emitir_acesso(USUARIO, ["solicitante", "revisor"], SID, AGORA)
    claims = jwt.decode(token, CHAVE, algorithms=["HS256"], options={"verify_exp": False})
    assert set(claims) == {"sub", "papeis", "sid", "jti", "iat", "exp", "iss", "tipo"}
    assert claims["exp"] - claims["iat"] == 900
    assert claims["tipo"] == "acesso"
    validado = emissor.validar_acesso(token, AGORA + timedelta(minutes=14))
    assert validado.usuario_id == USUARIO and validado.sid == SID
    assert validado.papeis == ("solicitante", "revisor")


def test_jti_unico_por_token(emissor):
    a = emissor.validar_acesso(emissor.emitir_acesso(USUARIO, [], SID, AGORA), AGORA)
    b = emissor.validar_acesso(emissor.emitir_acesso(USUARIO, [], SID, AGORA), AGORA)
    assert a.jti != b.jti


def test_expirado_no_segundo_exato(emissor):
    token = emissor.emitir_acesso(USUARIO, [], SID, AGORA)
    emissor.validar_acesso(token, AGORA + timedelta(seconds=899))
    with pytest.raises(TokenInvalido):
        emissor.validar_acesso(token, AGORA + timedelta(seconds=900))


def test_adulterado_na_carga(emissor):
    token = emissor.emitir_acesso(USUARIO, ["solicitante"], SID, AGORA)
    cabecalho, carga, assinatura = token.split(".")
    dados = json.loads(base64.urlsafe_b64decode(carga + "=" * (-len(carga) % 4)))
    dados["papeis"] = ["admin"]
    nova = base64.urlsafe_b64encode(json.dumps(dados).encode()).rstrip(b"=").decode()
    with pytest.raises(TokenInvalido):
        emissor.validar_acesso(f"{cabecalho}.{nova}.{assinatura}", AGORA)


def test_assinado_com_outra_chave(emissor):
    token = jwt.encode(_claims_validos(), b"outra-chave-ficticia-" + b"1" * 16, algorithm="HS256")
    with pytest.raises(TokenInvalido):
        emissor.validar_acesso(token, AGORA)


def test_algoritmo_none_recusado(emissor):
    token = jwt.encode(_claims_validos(), None, algorithm="none")
    with pytest.raises(TokenInvalido):
        emissor.validar_acesso(token, AGORA)
    # Variante manual: cabeçalho alg=none e assinatura vazia.
    cab = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    carga = base64.urlsafe_b64encode(json.dumps(_claims_validos()).encode()).rstrip(b"=").decode()
    with pytest.raises(TokenInvalido):
        emissor.validar_acesso(f"{cab}.{carga}.", AGORA)


@pytest.mark.parametrize("alg", ["HS384", "HS512"])
def test_outro_algoritmo_mesmo_com_a_chave_certa_e_recusado(emissor, alg):
    token = jwt.encode(_claims_validos(), CHAVE + b"x" * 32, algorithm=alg)
    with pytest.raises(TokenInvalido):
        emissor.validar_acesso(token, AGORA)


@pytest.mark.parametrize("tipo", ["refresh", "ACESSO", "", None])
def test_tipo_errado_recusado(emissor, tipo):
    token = jwt.encode(_claims_validos(tipo=tipo), CHAVE, algorithm="HS256")
    with pytest.raises(TokenInvalido):
        emissor.validar_acesso(token, AGORA)


@pytest.mark.parametrize("ausente", ["sub", "sid", "jti", "iat", "exp", "iss", "tipo", "papeis"])
def test_claim_obrigatorio_ausente(emissor, ausente):
    claims = _claims_validos()
    del claims[ausente]
    token = jwt.encode(claims, CHAVE, algorithm="HS256")
    with pytest.raises(TokenInvalido):
        emissor.validar_acesso(token, AGORA)


@pytest.mark.parametrize(
    "extra",
    [
        {"iss": "outro"},
        {"exp": "amanha"},
        {"papeis": "admin"},
        {"papeis": [1]},
        {"sub": 123},
        {"exp": True},  # bool é subclasse de int
        {"iat": "x"},
        {"iat": False},
        {"iat": 1.5},
        {"iat": int(AGORA.timestamp()) + 60},  # emitido no futuro
    ],
)
def test_claims_com_valor_ou_tipo_invalido(emissor, extra):
    token = jwt.encode(_claims_validos(**extra), CHAVE, algorithm="HS256")
    with pytest.raises(TokenInvalido):
        emissor.validar_acesso(token, AGORA)


@pytest.mark.parametrize("lixo", ["", "abc", "a.b.c", "x" * 5000])
def test_token_lixo(emissor, lixo):
    with pytest.raises(TokenInvalido):
        emissor.validar_acesso(lixo, AGORA)


def test_refresh_e_opaco_e_guardado_so_como_hash():
    token, h = gerar_refresh()
    assert len(token) >= 32 and token.count(".") == 0  # não é JWT
    assert h == hash_refresh(token) and token not in h and len(h) == 64
    assert gerar_refresh()[0] != token


def test_chave_curta_recusada():
    with pytest.raises(ChaveJwtAusente):
        EmissorTokens(b"curta")
    with pytest.raises(ChaveJwtAusente):
        resolver_chave_jwt("desenvolvimento", "curta")


@pytest.mark.parametrize("ambiente", ["producao", "preview"])
def test_sem_segredo_em_ambiente_publicado_falha(ambiente):
    with pytest.raises(ChaveJwtAusente):
        resolver_chave_jwt(ambiente, None)


@pytest.mark.parametrize("ambiente", ["teste", "desenvolvimento"])
def test_sem_segredo_em_dev_gera_chave_efemera_com_aviso(ambiente, registros_log):
    a = resolver_chave_jwt(ambiente, None)
    b = resolver_chave_jwt(ambiente, "")
    assert len(a) == 32 and a != b
    assert "jwt_chave_efemera" in registros_log.mensagens()


def test_segredo_informado_e_usado():
    assert resolver_chave_jwt("producao", CHAVE.decode()) == CHAVE


def test_subchaves_independentes():
    assert derivar_chave(CHAVE, "jwt-acesso") != derivar_chave(CHAVE, "codigo-email")
    assert derivar_chave(CHAVE, "jwt-acesso") == derivar_chave(CHAVE, "jwt-acesso")
    assert len(derivar_chave(CHAVE, "x")) == 32


def test_iat_igual_a_agora_e_aceito(emissor):
    token = jwt.encode(_claims_validos(), CHAVE, algorithm="HS256")
    assert emissor.validar_acesso(token, AGORA).usuario_id == USUARIO
