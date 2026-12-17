"""Integração de scripts/migrate.py contra o Postgres (docker compose local ou serviço do CI).

Cada teste cria um banco descartável a partir do servidor de DATABASE_URL, sem tocar no banco de teste.
"""

import importlib.util
import json
import os
import sys
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
EXTENSOES = {"vector", "pgcrypto", "unaccent", "pg_trgm"}

_spec = importlib.util.spec_from_file_location("migrate", RAIZ / "scripts" / "migrate.py")
migrate = importlib.util.module_from_spec(_spec)
sys.modules["migrate"] = migrate
_spec.loader.exec_module(migrate)


def _sem_banco(motivo: str):
    """No CI, banco inacessível é falha (não pode passar em silêncio); local, é skip."""
    if os.environ.get("CI"):
        pytest.fail(motivo)
    pytest.skip(motivo)


def _url_base() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        _sem_banco(
            "DATABASE_URL não definida "
            "(suba o banco: docker compose -f infra/docker-compose.yml up -d --wait db)"
        )
    return migrate.normalizar_url(url)


@pytest.fixture
def url_banco():
    """Cria um banco descartável e devolve sua URL; remove ao final."""
    base = _url_base()
    try:
        admin = psycopg.connect(base, autocommit=True, connect_timeout=5)
    except psycopg.Error as erro:
        _sem_banco(f"Postgres inacessível: {type(erro).__name__}")
    nome = f"seplag_mig_{uuid.uuid4().hex[:10]}"
    try:
        try:
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
        except psycopg.errors.InsufficientPrivilege:
            _sem_banco("o usuário do DATABASE_URL não tem permissão CREATEDB")
        try:
            yield psycopg.conninfo.make_conninfo(base, dbname=nome)
        finally:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nome)))
    finally:
        admin.close()


def _rodar(url: str, pasta: Path, **kw) -> int:
    with psycopg.connect(url, autocommit=True) as conn:
        return migrate.executar(conn, pasta, **kw)


def _consulta(url: str, sql: str):
    with psycopg.connect(url) as conn:
        return conn.execute(sql).fetchall()


def test_aplica_migracoes_do_repositorio_duas_vezes(url_banco, capsys):
    pasta = RAIZ / "db" / "migrations"
    assert _rodar(url_banco, pasta) == 0
    exts = {linha[0] for linha in _consulta(url_banco, "SELECT extname FROM pg_extension")}
    assert exts >= EXTENSOES
    registradas = _consulta(url_banco, "SELECT versao, checksum FROM public.schema_migracoes")
    capsys.readouterr()
    assert _rodar(url_banco, pasta) == 0
    assert '"aplicadas_agora": 0' in capsys.readouterr().out
    assert _consulta(url_banco, "SELECT versao, checksum FROM public.schema_migracoes") == registradas


def test_checksum_alterado_e_erro(url_banco, tmp_path):
    (tmp_path / "V202601010001__nucleo_t.sql").write_text("CREATE TABLE t1 (id int);", encoding="utf-8")
    assert _rodar(url_banco, tmp_path) == 0
    (tmp_path / "V202601010001__nucleo_t.sql").write_text(
        "CREATE TABLE t1 (id int, x int);", encoding="utf-8"
    )
    with pytest.raises(migrate.ErroMigracao, match="checksum alterado"):
        _rodar(url_banco, tmp_path)


def test_falha_para_e_faz_rollback(url_banco, tmp_path):
    (tmp_path / "V202601010001__nucleo_a.sql").write_text("CREATE TABLE ok_a (id int);", encoding="utf-8")
    (tmp_path / "V202601010002__nucleo_b.sql").write_text(
        "CREATE TABLE ok_b (id int); SELECT erro_proposital();", encoding="utf-8"
    )
    (tmp_path / "V202601010003__nucleo_c.sql").write_text("CREATE TABLE ok_c (id int);", encoding="utf-8")
    with pytest.raises(migrate.ErroMigracao, match="nucleo_b"):
        _rodar(url_banco, tmp_path)
    tabelas = {
        r[0] for r in _consulta(url_banco, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    }
    assert "ok_a" in tabelas
    assert not tabelas & {"ok_b", "ok_c"}
    assert [r[0] for r in _consulta(url_banco, "SELECT versao FROM public.schema_migracoes")] == [
        "202601010001"
    ]


def test_dry_run_e_status_nao_aplicam(url_banco, tmp_path):
    (tmp_path / "V202601010001__nucleo_a.sql").write_text("CREATE TABLE dry_a (id int);", encoding="utf-8")
    assert _rodar(url_banco, tmp_path, dry_run=True) == 0
    assert _rodar(url_banco, tmp_path, somente_status=True) == 0
    tabelas = {
        r[0] for r in _consulta(url_banco, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    }
    assert "dry_a" not in tabelas
    assert "schema_migracoes" not in tabelas  # dry-run/status não criam a tabela de controle


def _tabelas_publicas(url: str) -> set[str]:
    return {r[0] for r in _consulta(url, "SELECT tablename FROM pg_tables WHERE schemaname = 'public'")}


def test_falha_no_meio_nao_executa_seguinte_e_main_sai_com_1(url_banco, tmp_path, monkeypatch, capsys):
    (tmp_path / "V202601010001__nucleo_a.sql").write_text("CREATE TABLE ok_a (id int);", encoding="utf-8")
    (tmp_path / "V202601010002__nucleo_b.sql").write_text(
        "CREATE TABLE ok_b (id int); SELECT boom();", encoding="utf-8"
    )
    (tmp_path / "V202601010003__nucleo_c.sql").write_text("CREATE TABLE ok_c (id int);", encoding="utf-8")
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.setenv("DATABASE_URL", url_banco)
    assert migrate.main(["--pasta", str(tmp_path)]) == 1
    saida = capsys.readouterr().out
    assert "falha em V202601010002__nucleo_b.sql" in saida
    assert "concluido" not in saida
    assert _tabelas_publicas(url_banco) == {"ok_a", "schema_migracoes"}


@pytest.mark.parametrize(
    ("arquivos", "trecho"),
    [
        ({"V1__nucleo_x.sql": "SELECT 1;"}, "nome inválido"),
        (
            {"V202601010001__nucleo_a.sql": "SELECT 1;", "V202601010001__dados_b.sql": "SELECT 2;"},
            "duplicada",
        ),
        (
            {
                "V202601010001__nucleo_a.sql": "CREATE TABLE antes (id int);",
                "V202601010002__nucleo_b.sql": "",
            },
            "vazia",
        ),
    ],
)
def test_pasta_invalida_nao_aplica_nada(url_banco, tmp_path, monkeypatch, capsys, arquivos, trecho):
    for nome, conteudo in arquivos.items():
        (tmp_path / nome).write_text(conteudo, encoding="utf-8")
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.setenv("DATABASE_URL", url_banco)
    assert migrate.main(["--pasta", str(tmp_path)]) == 1
    assert trecho in capsys.readouterr().out
    assert _tabelas_publicas(url_banco) == set()


def test_crlf_depois_de_aplicar_lf_nao_e_divergencia(url_banco, tmp_path):
    arquivo = tmp_path / "V202601010001__nucleo_a.sql"
    arquivo.write_bytes(b"CREATE TABLE eol (id int);\nSELECT 1;\n")
    assert _rodar(url_banco, tmp_path) == 0
    arquivo.write_bytes(b"CREATE TABLE eol (id int);\r\nSELECT 1;\r\n")
    assert _rodar(url_banco, tmp_path) == 0


def test_duas_execucoes_simultaneas_aplicam_uma_vez(url_banco, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    (tmp_path / "V202601010001__nucleo_lenta.sql").write_text(
        "CREATE TABLE lenta (id int); SELECT pg_sleep(1.5);", encoding="utf-8"
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        resultados = list(pool.map(lambda _: _rodar(url_banco, tmp_path), range(2)))
    assert resultados == [0, 0]
    assert _consulta(url_banco, "SELECT count(*) FROM public.schema_migracoes") == [(1,)]


def test_dry_run_via_main_nao_altera_tabela_de_controle(url_banco, tmp_path, monkeypatch, capsys):
    (tmp_path / "V202601010001__nucleo_a.sql").write_text("CREATE TABLE dry_b (id int);", encoding="utf-8")
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.setenv("DATABASE_URL", url_banco)
    assert migrate.main(["--pasta", str(tmp_path), "--dry-run"]) == 0
    assert "V202601010001__nucleo_a.sql" in capsys.readouterr().out
    assert _tabelas_publicas(url_banco) == set()  # nem a tabela de controle foi criada
    assert migrate.main(["--pasta", str(tmp_path)]) == 0
    assert _consulta(url_banco, "SELECT count(*) FROM public.schema_migracoes") == [(1,)]


def test_aplicada_sem_arquivo_local_e_fora_de_ordem_so_avisam(url_banco, tmp_path, capsys):
    (tmp_path / "V202601010005__nucleo_e.sql").write_text("CREATE TABLE e5 (id int);", encoding="utf-8")
    assert _rodar(url_banco, tmp_path) == 0
    (tmp_path / "V202601010005__nucleo_e.sql").unlink()
    (tmp_path / "V202601010002__nucleo_b.sql").write_text("CREATE TABLE b2 (id int);", encoding="utf-8")
    capsys.readouterr()
    assert _rodar(url_banco, tmp_path) == 0
    saida = capsys.readouterr().out
    assert "aplicada sem arquivo local" in saida
    assert "menor que a última aplicada" in saida
    assert "b2" in _tabelas_publicas(url_banco)


def test_status_em_banco_vazio_nao_cria_tabela_e_lista_pendentes(url_banco, tmp_path, monkeypatch, capsys):
    (tmp_path / "V202601010001__nucleo_a.sql").write_text("SELECT 1;", encoding="utf-8")
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.setenv("DATABASE_URL", url_banco)
    assert migrate.main(["--pasta", str(tmp_path), "--status"]) == 0
    assert '"aplicadas": []' in capsys.readouterr().out
    assert _tabelas_publicas(url_banco) == set()


def test_tabela_de_controle_incompativel_sai_com_1_com_log_json(url_banco, tmp_path, monkeypatch, capsys):
    _consulta_ddl = "CREATE TABLE public.schema_migracoes (outra_coluna int)"
    with psycopg.connect(url_banco, autocommit=True) as conn:
        conn.execute(_consulta_ddl)
    (tmp_path / "V202601010001__nucleo_a.sql").write_text("SELECT 1;", encoding="utf-8")
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.setenv("DATABASE_URL", url_banco)
    assert migrate.main(["--pasta", str(tmp_path)]) == 1
    saida = capsys.readouterr().out
    registro = json.loads(saida.strip().splitlines()[-1])
    assert registro["evento"] == "erro"
    assert "versao" in registro["motivo"]
    assert "Traceback" not in saida


def test_lock_ocupado_por_outra_sessao_estoura_timeout(url_banco, tmp_path):
    (tmp_path / "V202601010001__nucleo_a.sql").write_text("SELECT 1;", encoding="utf-8")
    with psycopg.connect(url_banco, autocommit=True) as outra:
        outra.execute("SELECT pg_advisory_lock(%s)", (migrate.CHAVE_LOCK,))
        with (
            pytest.raises(migrate.ErroMigracao, match="lock de migração ocupado"),
            psycopg.connect(url_banco, autocommit=True) as conn,
        ):
            migrate.executar(conn, tmp_path, lock_timeout=0.3, lock_intervalo=0.05)
    assert _rodar(url_banco, tmp_path) == 0


def test_migracao_com_commit_e_rejeitada_antes_de_tocar_no_banco(url_banco, tmp_path, monkeypatch, capsys):
    (tmp_path / "V202601010001__nucleo_a.sql").write_text(
        "CREATE TABLE x (id int); COMMIT;", encoding="utf-8"
    )
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.setenv("DATABASE_URL", url_banco)
    assert migrate.main(["--pasta", str(tmp_path)]) == 1
    assert "controla a transação" in capsys.readouterr().out
    assert _tabelas_publicas(url_banco) == set()
