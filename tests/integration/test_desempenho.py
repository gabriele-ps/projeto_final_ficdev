"""Desempenho do banco (#50): o medidor roda e os ajustes continuam valendo.

Os tempos não são testados, porque dependem da máquina. Para medir: ``python scripts/medir_desempenho.py``.
"""

from __future__ import annotations

import importlib.util
import os
import sys
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]

_spec = importlib.util.spec_from_file_location("medir", RAIZ / "scripts" / "medir_desempenho.py")
medidor = importlib.util.module_from_spec(_spec)
sys.modules["medir"] = medidor
_spec.loader.exec_module(medidor)


@pytest.fixture(scope="module")
def banco() -> Iterator[psycopg.Connection]:
    """Banco temporário com 2 mil solicitações. No CI, banco inacessível é falha; local, é skip."""
    url = os.environ.get("DATABASE_URL", "")
    try:
        psycopg.connect(medidor.dicionario.migrate.normalizar_url(url), connect_timeout=5).close()
    except psycopg.Error as erro:
        motivo = f"Postgres inacessível: {type(erro).__name__}"
        if os.environ.get("CI"):
            pytest.fail(motivo)
        pytest.skip(motivo)
    with medidor.dicionario.banco_migrado(url) as conn:
        medidor.encher(conn, 2000)
        yield conn


@pytest.mark.parametrize("nome, consulta", [(n, c) for n, _, c in medidor.CONSULTAS])
def test_toda_consulta_critica_roda_com_o_papel_da_api(
    banco: psycopg.Connection, nome: str, consulta: str
) -> None:
    tempo, blocos, _ = medidor.medir(banco, consulta, 1)
    assert tempo > 0 and blocos > 0, nome


def test_volume_e_coerente_com_as_regras_do_banco(banco: psycopg.Connection) -> None:
    """Os dados entram sem triggers nem chaves estrangeiras, então a medição só vale se eles baterem."""
    contagens = banco.execute(
        "SELECT (SELECT count(*) FROM app.mensagem m WHERE NOT EXISTS"
        " (SELECT 1 FROM app.conversa c WHERE c.id = m.conversa_id)),"
        " (SELECT count(*) FROM app.solicitacao s WHERE NOT EXISTS"
        " (SELECT 1 FROM app.usuario u WHERE u.id = s.usuario_id) OR NOT EXISTS"
        " (SELECT 1 FROM app.usuario u WHERE u.id = s.responsavel_id)),"
        " (SELECT count(*) FROM gold.fato_solicitacao), (SELECT count(*) FROM gold.fato_interacao_chat),"
        " (SELECT count(*) FROM gold.fato_citacao WHERE documento_id = 'FORA_DO_ACERVO')"
    ).fetchone()
    assert contagens == (0, 0, 2000, 2000, 0)


def test_telas_nao_leem_tabela_grande_inteira(banco: psycopg.Connection) -> None:
    """Com a leitura sequencial desligada, sobra nela só a tabela sem índice que sirva."""
    grandes = {"solicitacao", "conversa", "mensagem", "citacao", "historico_situacao", "notificacao"}
    grandes |= {"execucao_agente", "chamada_ferramenta", "chamada_llm"}
    banco.execute("SET enable_seqscan = off")
    try:
        for nome, limite, consulta in medidor.CONSULTAS:
            if limite > 200:
                continue
            plano = medidor.medir(banco, consulta, 1)[2]["Plan"]
            assert medidor.tabelas_inteiras(plano) & grandes == set(), nome
    finally:
        banco.execute("RESET enable_seqscan")


def test_busca_por_alvo_usa_o_indice(banco: psycopg.Connection) -> None:
    consulta = next(c for n, _, c in medidor.CONSULTAS if n == "Execuções do agente por alvo")
    banco.execute("SET enable_seqscan = off")
    try:
        plano = str(medidor.medir(banco, consulta, 1)[2])
    finally:
        banco.execute("RESET enable_seqscan")
    assert "ix_execucao_alvo" in plano
    colunas = banco.execute("SELECT pg_get_indexdef('audit.ix_execucao_alvo'::regclass)").fetchone()[0]
    assert colunas.endswith("(alvo_id, alvo)")


def test_jit_desligado_so_onde_a_compilacao_pesa(banco: psycopg.Connection) -> None:
    funcoes = banco.execute(
        "SELECT pronamespace::regnamespace || '.' || proname FROM pg_proc WHERE 'jit=off' = ANY (proconfig)"
    ).fetchall()
    assert {f for (f,) in funcoes} == {"gold.indicadores", "gold.tab_t2", "gold.snapshot_indicadores"}


def test_painel_continua_respondendo_durante_a_carga(banco: psycopg.Connection) -> None:
    """Papel do REFRESH CONCURRENTLY: quem lê vê os números anteriores e não espera a carga terminar."""
    acesso = {"conninfo": banco.info.dsn, "password": banco.info.password}
    consulta = "SELECT count(*) FROM gold.fato_interacao_chat"
    with psycopg.connect(**acesso) as carga, psycopg.connect(**acesso) as leitura:
        carga.execute("DELETE FROM app.conversa WHERE id = md5('c102')::uuid")
        carga.execute("SELECT gold.carregar()")
        leitura.execute("SET lock_timeout = '1s'")
        assert carga.execute(consulta).fetchone() == (1998,)
        assert leitura.execute(consulta).fetchone() == (2000,)
        assert leitura.execute("SELECT count(*) FROM gold.indicadores()").fetchone() == (12,)
        carga.rollback()


def test_exclusao_e_retencao_medidas_rodam(banco: psycopg.Connection) -> None:
    assert medidor.medir_rotina(banco, lambda: medidor._retencao(banco)) > 0
    assert banco.execute("SELECT count(*) FROM app.conversa").fetchone() == (1000,)  # nada foi gravado


def test_medidor_recusa_servidor_remoto(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://usuario@banco.exemplo.invalid/app")
    assert medidor.main([]) == 1
    assert "banco local" in capsys.readouterr().err
