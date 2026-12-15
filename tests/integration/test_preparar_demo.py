"""Issue #229: contas da demonstração num banco descartável. Só dados fictícios."""

from __future__ import annotations

import importlib.util
import json
import os
import sys
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from seplag_ia.api.main import criar_app
from seplag_ia.core.banco import normalizar_url
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.dados.ficticios.carga import carregar
from seplag_ia.dados.ficticios.cpf import completar_cpf, eh_cpf_ficticio
from seplag_ia.dados.ficticios.gerador import gerar
from seplag_ia.dados.ficticios.parametros import Parametros

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("preparar_demo", RAIZ / "scripts" / "preparar_demo.py")
demo = importlib.util.module_from_spec(_spec)
sys.modules["preparar_demo"] = demo
_spec.loader.exec_module(demo)

SENHA = "Ipe-Amarelo#Cuiab4"
OUTRA_SENHA = "Pequi-Maduro#Serr4"
CIDADAO, EQUIPE, APROVACAO = (c.email for c in demo.CONTAS)


def _url(banco: str) -> str:
    """A ``DATABASE_URL`` dos testes, apontada para ``banco``."""
    return urlsplit(os.environ["DATABASE_URL"])._replace(path=f"/{banco}").geturl()


@pytest.fixture
def env(url_repositorios: str) -> Iterator[dict[str, str]]:
    url = _url(conninfo_to_dict(url_repositorios)["dbname"])
    yield {
        "AMBIENTE": "desenvolvimento",
        "DATABASE_URL": url,
        "JWT_SEGREDO": "segredo-ficticio-de-teste-" + "0" * 16,
        "SENHA_DEMO": SENHA,
    }
    with psycopg.connect(url_repositorios) as conn:
        conn.execute("TRUNCATE app.usuario, qualidade.execucao CASCADE")


def _consultar(env: dict[str, str], consulta: str, *valores: object) -> list[tuple]:
    with psycopg.connect(normalizar_url(env["DATABASE_URL"])) as conn:
        return conn.execute(consulta, valores).fetchall()


def _entrar(env: dict[str, str], email: str, senha: str = SENHA) -> tuple[TestClient, int, dict[str, str]]:
    cliente = TestClient(criar_app(carregar_configuracao(env)))
    resposta = cliente.post("/v1/auth/login", json={"login": email, "senha": senha})
    token = resposta.json().get("tokens", {}).get("access_token")
    return cliente, resposta.status_code, {"Authorization": f"Bearer {token}"}


def _eventos(capsys: pytest.CaptureFixture[str]) -> list[dict]:
    """Só as linhas do script: a API, montada no mesmo processo, também loga em JSON."""
    linhas = [json.loads(linha) for linha in capsys.readouterr().out.splitlines()]
    return [linha for linha in linhas if "evento" in linha]


def test_contas_entram_na_api_com_os_papeis(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert demo.main(env) == 0
    saida = capsys.readouterr()
    assert SENHA not in saida.out + saida.err
    assert saida.out.count('"evento": "criada"') == 3
    for conta in demo.CONTAS:
        cliente, status, cabecalho = _entrar(env, conta.email)
        assert status == 200
        eu = cliente.get("/v1/auth/eu", headers=cabecalho).json()
        assert set(eu["papeis"]) == {p.value for p in conta.papeis}
        # Aceites em dia: a lista de solicitações responde 403 aceite-pendente sem eles.
        assert cliente.get("/v1/solicitacoes", headers=cabecalho).status_code == 200
        fila = cliente.get("/v1/revisao/fila", headers=cabecalho).status_code
        assert fila == (403 if conta.email == CIDADAO else 200)


def test_repetir_nao_duplica_nem_encerra_sessao(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert demo.main(env) == 0
    cliente, _, cabecalho = _entrar(env, EQUIPE)
    antes = _consultar(env, "SELECT id, senha_hash FROM app.usuario ORDER BY id")
    capsys.readouterr()
    assert demo.main(env) == 0
    assert [e["evento"] for e in _eventos(capsys)] == ["ja_existia"] * 3 + ["painel_atualizado"]
    assert _consultar(env, "SELECT id, senha_hash FROM app.usuario ORDER BY id") == antes
    assert cliente.get("/v1/auth/eu", headers=cabecalho).status_code == 200


def test_senha_nova_troca_desbloqueia_e_encerra_sessoes(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert demo.main(env) == 0
    cliente, _, cabecalho = _entrar(env, EQUIPE)
    _consultar(
        env,
        "UPDATE app.usuario SET falhas_login = 5, bloqueado_ate = now() + interval '1 hour' RETURNING id",
    )
    capsys.readouterr()
    assert demo.main({**env, "SENHA_DEMO": OUTRA_SENHA}) == 0
    assert [e["evento"] for e in _eventos(capsys)] == ["senha_trocada"] * 3 + ["painel_atualizado"]
    assert cliente.get("/v1/auth/eu", headers=cabecalho).status_code == 401
    assert _entrar(env, EQUIPE, OUTRA_SENHA)[1] == 200
    assert _entrar(env, EQUIPE, SENHA)[1] == 401


def test_conta_pendente_e_ativada_e_papel_retirado_volta(env: dict[str, str]) -> None:
    """Cadastro feito pela web com o e-mail da demo: fica pendente, e o script completa."""
    conta = demo.CONTAS[1]
    demo.montar_servico(env).cadastrar(
        nome=conta.nome,
        cpf=conta.cpf,
        email=conta.email,
        senha=OUTRA_SENHA,
        termo_uso_versao="1.0",
        politica_privacidade_versao="1.0",
    )
    assert demo.main(env) == 0
    assert _entrar(env, EQUIPE)[1] == 200
    _consultar(env, "DELETE FROM app.usuario_papel WHERE papel = 'gestor' RETURNING usuario_id")
    assert demo.main(env) == 0
    assert _consultar(env, "SELECT count(*) FROM app.usuario_papel WHERE papel = 'gestor'") == [(2,)]


def test_conta_desativada_nao_e_reativada(env: dict[str, str]) -> None:
    assert demo.main(env) == 0
    _consultar(env, "UPDATE app.usuario SET status = 'desativado' RETURNING id")
    assert demo.main(env) == 2
    assert _consultar(env, "SELECT DISTINCT status FROM app.usuario") == [("desativado",)]


@pytest.mark.parametrize(
    ("mudanca", "motivo"),
    [
        ({"AMBIENTE": "teste"}, "AMBIENTE=desenvolvimento"),
        ({"AMBIENTE": "producao"}, "não aceita"),
        ({"JWT_SEGREDO": ""}, "JWT_SEGREDO"),
        ({"JWT_SEGREDO": "curto"}, "32 bytes"),
        ({"DATABASE_URL": ""}, "banco local"),
        ({"DATABASE_URL": "postgresql://u:senha@banco.example.com/x"}, "banco local"),
        ({"SENHA_DEMO": "fraca"}, "senha recusada"),
        ({"SENHA_DEMO": "Equipe-Forte#2026"}, "senha recusada"),
    ],
)
def test_recusa_sem_gravar(
    env: dict[str, str], capsys: pytest.CaptureFixture[str], mudanca: dict[str, str], motivo: str
) -> None:
    assert demo.main({**env, **mudanca}) == 2
    saida = capsys.readouterr().out
    assert motivo in saida
    assert "senha@" not in saida
    assert _consultar(env, "SELECT count(*) FROM app.usuario") == [(0,)]


def test_sem_terminal_e_sem_variavel_recusa(
    env: dict[str, str], capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False, raising=False)
    del env["SENHA_DEMO"]
    assert demo.main(env) == 2
    assert "SENHA_DEMO" in capsys.readouterr().out


def test_banco_sem_migracoes_da_a_dica(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    env["DATABASE_URL"] = _url("postgres")
    assert demo.main(env) == 1
    assert "migrate.py" in capsys.readouterr().out


def test_banco_fora_do_ar_sai_com_mensagem(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    partes = urlsplit(env["DATABASE_URL"])
    env["DATABASE_URL"] = partes._replace(netloc=f"{partes.username}:senha@127.0.0.1:1").geturl()
    assert demo.main(env) == 1
    saida = capsys.readouterr()
    assert "Docker" in saida.out
    assert "senha@" not in saida.out + saida.err


@pytest.mark.parametrize("email_ja_existe", [False, True])
def test_cpf_da_demo_em_outra_conta_recusa(
    env: dict[str, str], capsys: pytest.CaptureFixture[str], email_ja_existe: bool
) -> None:
    conta = demo.CONTAS[0]
    cadastros = [("outra.pessoa@exemplo.invalid", conta.cpf)]
    if email_ja_existe:
        cadastros.append((conta.email, completar_cpf("999000009")))
    for email, cpf in cadastros:
        demo.montar_servico(env).cadastrar(
            nome="Pessoa Fictícia",
            cpf=cpf,
            email=email,
            senha=SENHA,
            termo_uso_versao="1.0",
            politica_privacidade_versao="1.0",
        )
    assert demo.main(env) == 2
    assert "já está em outra conta" in capsys.readouterr().out


def test_painel_mostra_os_dados_ficticios(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    """Sem o script, a gold fica vazia e o dashboard, zerado."""
    lote = gerar(Parametros(data_referencia=date.today(), solicitacoes=30, conversas=10, solicitantes=8))
    with psycopg.connect(normalizar_url(env["DATABASE_URL"])) as conn:
        carregar(lote, conn)
    assert demo.main(env) == 0
    painel = [e for e in _eventos(capsys) if e["evento"] == "painel_atualizado"]
    assert len(painel) == 1 and painel[0]["solicitacoes"] == 30
    cliente, _, cabecalho = _entrar(env, EQUIPE)
    resumo = cliente.get("/v1/dashboard/resumo", headers=cabecalho)
    assert resumo.status_code == 200
    assert _consultar(env, "SELECT count(*) > 0 FROM qualidade.vw_t5 WHERE medido_em IS NOT NULL") == [
        (True,)
    ]


def test_contas_sao_ficticias() -> None:
    assert all(eh_cpf_ficticio(c.cpf) and c.email.endswith("@exemplo.invalid") for c in demo.CONTAS)
    assert len({c.cpf for c in demo.CONTAS}) == 3
