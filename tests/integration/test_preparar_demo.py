"""Issue #229: contas da demonstração num banco descartável. Só dados fictícios."""

from __future__ import annotations

import hashlib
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
from seplag_ia.core.banco import Banco, normalizar_url
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.dados.ficticios.carga import carregar
from seplag_ia.dados.ficticios.cpf import completar_cpf, eh_cpf_ficticio
from seplag_ia.dados.ficticios.gerador import gerar
from seplag_ia.dados.ficticios.parametros import Parametros
from seplag_ia.dados.pipelines.acervo.carga import CHAVE_LOCK
from seplag_ia.dominio.dashboard_postgres import FonteSnapshotPostgres
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio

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
        # CASCADE leva também silver.documento, que aponta para quem autorizou.
        conn.execute(
            "TRUNCATE app.usuario, qualidade.execucao, silver.execucao_pipeline, bronze.arquivo CASCADE"
        )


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


# ------------------------------------------------------------------ --autorizar-acervo (#245)
AUTORIZAR = ["--autorizar-acervo"]
ENTRAM = ["SEP07-DOC-001", "SEP07-DOC-002", "SEP07-DOC-003", "SEP07-DOC-004"]
AUTORIZADOS = "SELECT id FROM silver.documento WHERE autorizado ORDER BY id"
ESTADO = (
    "SELECT id, autorizado, autorizado_por, autorizado_em, versao_autorizada_id, atualizado_em"
    " FROM silver.documento ORDER BY id"
)


def _documento(
    conn: psycopg.Connection,
    numero: int,
    *,
    situacao: str = "vigente",
    versoes: int = 1,
    ativa: bool = True,
    trechos: tuple[int | None, ...] = (1,),
) -> None:
    """Documento fictício. ``trechos`` diz em que versão cada um foi conferido (``None``: não conferido)."""
    id_ = f"SEP07-DOC-{numero:03}"
    execucao = conn.execute(
        "INSERT INTO silver.execucao_pipeline (pipeline) VALUES ('acervo') RETURNING id"
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO silver.documento (id, titulo, orgao, tipo, formato, url, data_acesso, situacao,"
        " servicos, finalidade, confiabilidade, id_execucao)"
        " VALUES (%s, 'Documento fictício', 'Órgão Fictício', 'manual', 'PDF',"
        " 'https://ficticio.example/', '2026-12-01', %s, '{SEP07}', 'Teste', 'oficial_primaria', %s)",
        (id_, situacao, execucao),
    )
    ids = {}
    for versao in range(1, versoes + 1):
        conteudo = f"{id_} v{versao}".encode()
        arquivo = conn.execute(
            "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado)"
            " VALUES (%s, 'application/pdf', %s, %s, 'acervo') RETURNING id",
            (hashlib.sha256(conteudo).hexdigest(), len(conteudo), conteudo),
        ).fetchone()[0]
        ids[versao] = conn.execute(
            "INSERT INTO silver.documento_versao (documento_id, versao, arquivo_id, url_final, ativa,"
            " status_extracao, id_execucao)"
            " VALUES (%s, %s, %s, 'https://ficticio.example/', %s, 'extraido', %s) RETURNING id",
            (id_, versao, arquivo, ativa and versao == versoes, execucao),
        ).fetchone()[0]
    for i, versao in enumerate(trechos, 1):
        conn.execute(
            "INSERT INTO silver.fato (id, documento_id, servico_codigo, tipo_fato, afirmacao, trecho_literal,"
            " confianca, verificado, similaridade, versao_id, verificado_em, id_execucao)"
            " VALUES (%s, %s, 'SEP07', 'prazo', 'Afirmação fictícia', 'Trecho fictício', 'alta', %s, %s, %s,"
            " now(), %s)",
            (
                f"SEP07-FATO-{numero:02}{i}",
                id_,
                versao is not None,
                1 if versao else 0,
                ids.get(versao),
                execucao,
            ),
        )


@pytest.fixture
def acervo(env: dict[str, str]) -> None:
    """Quatro documentos que podem ser autorizados e um de cada motivo para ficar de fora."""
    with psycopg.connect(normalizar_url(env["DATABASE_URL"])) as conn:
        _documento(conn, 1)
        _documento(conn, 2, situacao="alterado", trechos=(1, 1))
        _documento(conn, 3, versoes=2, trechos=(2,))
        _documento(conn, 4, situacao="desconhecida")
        _documento(conn, 11, situacao="revogado")
        _documento(conn, 12, ativa=False)
        _documento(conn, 13, trechos=(None,))
        _documento(conn, 14, trechos=(1, None))
        _documento(conn, 15, trechos=())
        _documento(conn, 16, versoes=2, trechos=(1,))


def _cobertura(env: dict[str, str]) -> tuple[float | None, int]:
    """Valor e numerador no snapshot que alimenta a minuta do relatório gerencial."""
    hoje = date.today()
    fonte = FonteSnapshotPostgres(Banco(normalizar_url(env["DATABASE_URL"])))
    snapshot = fonte.obter(FiltrosRelatorio(hoje, hoje, ("SEP07",)))
    indicador = next(i for i in snapshot.conteudo["indicadores"] if i["codigo"] == "cobertura_acervo")
    return indicador["valor"], indicador["numerador"]


@pytest.mark.usefixtures("acervo")
def test_sem_a_opcao_nenhum_documento_muda(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    antes = _consultar(env, ESTADO)
    assert demo.main(env) == 0
    assert _consultar(env, ESTADO) == antes
    assert _consultar(env, AUTORIZADOS) == []
    assert "acervo_autorizado" not in [e["evento"] for e in _eventos(capsys)]
    assert _consultar(env, "SELECT 1 FROM app.usuario_papel WHERE papel = 'curador_acervo'") == []
    assert _cobertura(env) == (0, 0)


@pytest.mark.usefixtures("acervo")
def test_autoriza_so_o_que_passou_na_conferencia(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    eventos = "SELECT count(*) FROM audit.evento WHERE tipo = 'acervo.fonte_autorizada'"
    antes = _consultar(env, eventos)[0][0]
    assert demo.main(env, AUTORIZAR) == 0
    assert [linha[0] for linha in _consultar(env, AUTORIZADOS)] == ENTRAM
    saida = next(e for e in _eventos(capsys) if e["evento"] == "acervo_autorizado")
    assert saida == {
        "evento": "acervo_autorizado",
        "conta": EQUIPE,
        "autorizados_agora": 4,
        "ja_autorizados": 0,
        "revogados": 1,
        "sem_versao_ativa": 1,
        "trecho_nao_conferido": 4,
    }
    # A versão autorizada é a ativa, e quem autorizou é a conta da equipe, com o papel de curador.
    equipe = _consultar(
        env,
        "SELECT p.usuario_id FROM app.usuario_papel p"
        " JOIN silver.documento d ON d.autorizado_por = p.usuario_id"
        " JOIN silver.documento_versao v ON v.id = d.versao_autorizada_id AND v.ativa"
        " WHERE p.papel = 'curador_acervo'",
    )
    assert len(equipe) == 4
    # Um evento por documento, com a cadeia íntegra.
    assert _consultar(env, eventos)[0][0] == antes + 4
    assert _consultar(
        env,
        "SELECT entidade_id, ator_id, ator_papel, dados ->> 'em_lote' FROM audit.evento"
        " WHERE tipo = 'acervo.fonte_autorizada' ORDER BY sequencia DESC LIMIT 4",
    ) == [(doc, equipe[0][0], "curador_acervo", "true") for doc in reversed(ENTRAM)]
    assert _consultar(env, "SELECT audit.verificar_cadeia()") == [(None,)]
    # Três documentos em vigor bastam para o serviço contar. O de situação desconhecida não conta.
    assert _cobertura(env) == (100, 1)


@pytest.mark.usefixtures("acervo")
def test_repetir_a_autorizacao_nao_muda_nada(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert demo.main(env, AUTORIZAR) == 0
    antes = (_consultar(env, ESTADO), _consultar(env, "SELECT count(*) FROM audit.evento"))
    capsys.readouterr()
    assert demo.main(env, AUTORIZAR) == 0
    assert (_consultar(env, ESTADO), _consultar(env, "SELECT count(*) FROM audit.evento")) == antes
    saida = next(e for e in _eventos(capsys) if e["evento"] == "acervo_autorizado")
    assert (saida["autorizados_agora"], saida["ja_autorizados"]) == (0, 4)
    # Rodar depois sem a opção também não desfaz.
    assert demo.main(env) == 0
    assert _consultar(env, ESTADO) == antes[0]


def test_sem_acervo_no_banco_diz_o_que_rodar(env: dict[str, str], capsys: pytest.CaptureFixture[str]) -> None:
    assert demo.main(env, AUTORIZAR) == 2
    assert "ingerir_acervo.py" in capsys.readouterr().out
    assert _consultar(env, "SELECT 1 FROM app.usuario_papel WHERE papel = 'curador_acervo'") == []


@pytest.mark.usefixtures("acervo")
def test_nao_autoriza_durante_a_carga_do_acervo(
    env: dict[str, str], capsys: pytest.CaptureFixture[str]
) -> None:
    with psycopg.connect(normalizar_url(env["DATABASE_URL"])) as carga:
        carga.execute("SELECT pg_advisory_lock(%s)", (CHAVE_LOCK,))
        assert demo.main(env, AUTORIZAR) == 2
    assert "está rodando" in capsys.readouterr().out
    assert _consultar(env, AUTORIZADOS) == []
