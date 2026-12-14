"""Issue #26: a mesma bateria da autenticação contra o repositório em memória e o Postgres.

Dados fictícios, relógio injetado, sem rede. O Postgres roda como ``seplag_app`` num banco
descartável (pulado sem ``DATABASE_URL``).
"""

from __future__ import annotations

import secrets
import threading
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from seplag_ia.core.erros import MuitasRequisicoes, NaoAutenticado
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.core.seguranca.tokens import EmissorTokens, hash_refresh
from seplag_ia.dominio.autenticacao import (
    MSG_CODIGO_INVALIDO,
    MSG_LOGIN_INVALIDO,
    NotificadorMemoria,
    RepositorioMemoria,
    ServicoAutenticacao,
    Usuario,
    UsuarioDuplicado,
)
from seplag_ia.dominio.autenticacao_postgres import RepositorioAutenticacaoPostgres
from seplag_ia.dominio.permissoes import Papel, permissoes_dos_papeis

pytestmark = pytest.mark.integration

CHAVE_JWT = b"chave-ficticia-de-teste-" + b"0" * 16
CHAVE_CODIGOS = b"chave-codigos-ficticia-" + b"0" * 16
CHAVE_HMAC = b"chave-hmac-ficticia-de-teste-" + b"0" * 8
SENHA = "Ipe-Amarelo#Cuiab4"
NOME = "Maria Fictícia da Silva"


def _cpf() -> str:
    """CPF fictício aleatório com dígitos verificadores válidos."""
    base = f"{secrets.randbelow(10**9):09d}"

    def dv(parcial: str) -> str:
        peso = len(parcial) + 1
        resto = sum(int(d) * (peso - i) for i, d in enumerate(parcial)) % 11
        return "0" if resto < 2 else str(11 - resto)

    d1 = dv(base)
    return base + d1 + dv(base + d1)


def _email() -> str:
    return f"pessoa.{secrets.token_hex(4)}@exemplo.invalid"


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **delta: float) -> None:
        self.agora += timedelta(**delta)


@pytest.fixture
def relogio() -> Relogio:
    return Relogio()


@pytest.fixture
def repo(backend: str, request: pytest.FixtureRequest):
    if backend == "memoria":
        return RepositorioMemoria()
    return RepositorioAutenticacaoPostgres(
        request.getfixturevalue("banco_app"), CifradorDeTeste(), CHAVE_HMAC
    )


@pytest.fixture
def notif() -> NotificadorMemoria:
    return NotificadorMemoria()


@pytest.fixture
def svc(repo, notif, relogio) -> ServicoAutenticacao:
    return ServicoAutenticacao(repo, notif, EmissorTokens(CHAVE_JWT), CHAVE_CODIGOS, relogio=relogio)


def _cadastrar(svc: ServicoAutenticacao, cpf: str, email: str, nome: str = NOME) -> str:
    desafio = svc.cadastrar(
        nome=nome,
        cpf=cpf,
        email=email,
        senha=SENHA,
        termo_uso_versao="1.0",
        politica_privacidade_versao="1.0",
    )
    return desafio.desafio_id


def _conta_ativa(svc: ServicoAutenticacao, notif: NotificadorMemoria) -> tuple[str, str, str]:
    """Cadastra e confirma uma conta fictícia; devolve ``(cpf, email, usuario_id)``."""
    cpf, email = _cpf(), _email()
    desafio_id = _cadastrar(svc, cpf, email)
    svc.confirmar_email(desafio_id, notif.ultimo_codigo(desafio_id))
    usuario = svc.repo.usuario_por_email(email)
    assert usuario is not None
    return cpf, email, usuario.id


# --------------------------------------------------------------------------- fluxo completo
def test_cadastro_confirmacao_login_eu_refresh_e_logout(svc, notif):
    cpf, email, usuario_id = _conta_ativa(svc, notif)

    tokens = svc.login(cpf, SENHA)
    claims = svc.autenticar(tokens.access_token)
    assert claims.usuario_id == usuario_id
    perfil = svc.eu(usuario_id)
    assert perfil.nome_exibicao == "Maria"
    assert perfil.papeis == ["solicitante"]
    assert set(perfil.permissoes) == {str(p) for p in permissoes_dos_papeis([Papel.SOLICITANTE])}
    assert perfil.aceites_pendentes == []
    assert svc.login(email.upper(), SENHA).access_token  # e-mail sem diferença de caixa

    novos = svc.renovar(tokens.refresh_token)
    with pytest.raises(NaoAutenticado):  # reuso do refresh antigo revoga a sessão
        svc.renovar(tokens.refresh_token)
    with pytest.raises(NaoAutenticado):
        svc.autenticar(novos.access_token)

    outra = svc.login(cpf, SENHA)
    svc.logout(svc.autenticar(outra.access_token).sid)
    with pytest.raises(NaoAutenticado):
        svc.renovar(outra.refresh_token)


def test_cadastro_repetido_nao_revela_a_conta(svc, notif):
    cpf, email, _ = _conta_ativa(svc, notif)
    desafio = svc.cadastrar(
        nome="Outra Pessoa Fictícia",
        cpf=cpf,
        email=_email(),
        senha=SENHA,
        termo_uso_versao="1.0",
        politica_privacidade_versao="1.0",
    )
    assert desafio.desafio_id
    assert notif.avisos == [email]
    with pytest.raises(NaoAutenticado, match=MSG_CODIGO_INVALIDO):
        svc.confirmar_email(desafio.desafio_id, "000000")


def test_conta_pendente_nao_entra_e_usuario_duplicado_e_recusado(svc, repo, relogio):
    cpf, email = _cpf(), _email()
    _cadastrar(svc, cpf, email)
    with pytest.raises(NaoAutenticado):
        svc.login(cpf, SENHA)
    copia = Usuario(
        id="00000000-0000-4000-8000-000000000001",
        nome=NOME,
        cpf=cpf,
        email=_email(),
        senha_hash=None,
        criado_em=relogio(),
    )
    with pytest.raises(UsuarioDuplicado):
        repo.inserir_usuario(copia)


def test_bloqueio_progressivo_e_acerto_durante_o_bloqueio(svc, notif, relogio):
    cpf, _, usuario_id = _conta_ativa(svc, notif)
    for _ in range(5):
        with pytest.raises(NaoAutenticado, match=MSG_LOGIN_INVALIDO):
            svc.login(cpf, "senha-errada-ficticia")
    usuario = svc.repo.usuario_por_id(usuario_id)
    assert usuario.falhas_login == 5
    assert usuario.bloqueado_ate == relogio() + timedelta(minutes=1)
    with pytest.raises(NaoAutenticado):
        svc.login(cpf, SENHA)  # senha certa durante o bloqueio
    relogio.avancar(minutes=2)
    assert svc.login(cpf, SENHA).access_token
    assert svc.repo.usuario_por_id(usuario_id).falhas_login == 0


def test_codigo_tem_cinco_tentativas_e_reenvio_respeita_a_janela(svc, notif, relogio):
    desafio_id = _cadastrar(svc, _cpf(), _email())
    with pytest.raises(MuitasRequisicoes):
        svc.reenviar_codigo(desafio_id)
    for _ in range(5):
        with pytest.raises(NaoAutenticado):
            svc.confirmar_email(desafio_id, "000000")
    with pytest.raises(NaoAutenticado):  # esgotado, mesmo com o código certo
        svc.confirmar_email(desafio_id, notif.ultimo_codigo(desafio_id))
    relogio.avancar(seconds=61)
    svc.reenviar_codigo(desafio_id)  # zera as tentativas com um código novo
    svc.confirmar_email(desafio_id, notif.ultimo_codigo(desafio_id))
    with pytest.raises(NaoAutenticado):  # uso único
        svc.confirmar_email(desafio_id, notif.ultimo_codigo(desafio_id))


def test_ids_invalidos_viram_nao_encontrado_e_nao_erro_de_banco(svc, repo, relogio):
    with pytest.raises(NaoAutenticado):
        svc.confirmar_email("nao-e-uuid", "123456")
    assert repo.usuario_por_id("nao-e-uuid") is None
    assert repo.obter_sessao("nao-e-uuid") is None
    assert repo.obter_desafio("nao-e-uuid") is None
    assert repo.consumir_desafio("nao-e-uuid", relogio()) is False
    assert repo.revogar_sessoes_do_usuario("nao-e-uuid", relogio()) == 0


def test_dois_usuarios_ficam_isolados(svc, notif):
    cpf_a, _, id_a = _conta_ativa(svc, notif)
    cpf_b, _, id_b = _conta_ativa(svc, notif)
    assert id_a != id_b
    tokens_a = svc.login(cpf_a, SENHA)
    tokens_b = svc.login(cpf_b, SENHA)
    assert svc.autenticar(tokens_a.access_token).usuario_id == id_a
    assert svc.revogar_todas_as_sessoes(id_a) == 1
    with pytest.raises(NaoAutenticado):
        svc.autenticar(tokens_a.access_token)
    assert svc.autenticar(tokens_b.access_token).usuario_id == id_b  # B segue com a sessão


def test_janela_e_contador_por_chave(repo, relogio):
    chave = "teste:" + secrets.token_hex(4)
    agora = relogio()
    assert repo.reservar_janela(chave, agora, timedelta(seconds=60)) is None
    assert repo.reservar_janela(
        chave, agora + timedelta(seconds=10), timedelta(seconds=60)
    ) == agora + timedelta(seconds=60)
    assert repo.reservar_janela(chave, agora + timedelta(seconds=60), timedelta(seconds=60)) is None
    contador = "contador:" + secrets.token_hex(4)
    assert [repo.incrementar_contador(contador, agora, timedelta(minutes=15)) for _ in range(3)] == [1, 2, 3]
    assert repo.incrementar_contador(contador, agora + timedelta(minutes=15), timedelta(minutes=15)) == 1


def test_refresh_concorrente_so_e_consumido_uma_vez(svc, notif, repo, relogio):
    cpf, _, _ = _conta_ativa(svc, notif)
    tokens = svc.login(cpf, SENHA)
    resultados: list[bool] = []
    barreira = threading.Barrier(5)

    def consumir() -> None:
        barreira.wait()
        resultados.append(repo.consumir_refresh(hash_refresh(tokens.refresh_token), relogio()))

    threads = [threading.Thread(target=consumir) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(resultados) == [False, False, False, False, True]


# --------------------------------------------------------------------------- só Postgres
@pytest.mark.parametrize("backend", ["postgres"], indirect=True)
def test_dado_pessoal_so_cifrado_e_busca_por_hmac(svc, notif, dono: psycopg.Connection):
    cpf, email, usuario_id = _conta_ativa(svc, notif)
    linha = dono.execute(
        "SELECT nome_cifrado, cpf_cifrado, cpf_hmac, email_cifrado, email_hmac, nome_exibicao, status "
        "FROM app.usuario WHERE id = %s",
        (usuario_id,),
    ).fetchone()
    gravado = b"".join(bytes(v) for v in linha[:5] if isinstance(v, bytes | memoryview))
    assert cpf.encode() not in gravado and email.encode() not in gravado and NOME.encode() not in gravado
    assert cpf not in linha[2] and email not in linha[4]
    assert len(linha[2]) == 64 and len(linha[4]) == 64
    assert linha[5:] == ("Maria", "ativo")
    papeis = dono.execute(
        "SELECT papel FROM app.usuario_papel WHERE usuario_id = %s", (usuario_id,)
    ).fetchall()
    assert papeis == [("solicitante",)]
    aceites = dono.execute(
        "SELECT tipo, versao FROM app.consentimento WHERE usuario_id = %s ORDER BY tipo", (usuario_id,)
    ).fetchall()
    assert aceites == [("politica_privacidade", "1.0"), ("termo_uso", "1.0")]
    codigos = dono.execute("SELECT codigo_hmac FROM app.otp WHERE usuario_id = %s", (usuario_id,)).fetchall()
    assert all(len(c[0]) == 64 for c in codigos)


@pytest.mark.parametrize("backend", ["postgres"], indirect=True)
def test_papel_retirado_vale_na_proxima_requisicao(svc, notif, dono: psycopg.Connection):
    _, _, usuario_id = _conta_ativa(svc, notif)
    dono.execute("INSERT INTO app.usuario_papel (usuario_id, papel) VALUES (%s, 'revisor')", (usuario_id,))
    assert "minuta:aprovar" in svc.permissoes_do_usuario(usuario_id)
    dono.execute("DELETE FROM app.usuario_papel WHERE usuario_id = %s AND papel = 'revisor'", (usuario_id,))
    assert "minuta:aprovar" not in svc.permissoes_do_usuario(usuario_id)
