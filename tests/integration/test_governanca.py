"""Dicionário de dados, glossário e linhagem iguais ao banco (#48)."""

from __future__ import annotations

import importlib.util
import os
import re
import sys
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
DADOS = RAIZ / "docs" / "dados"

_spec = importlib.util.spec_from_file_location("gerar_dicionario", RAIZ / "scripts" / "gerar_dicionario.py")
dicionario = importlib.util.module_from_spec(_spec)
sys.modules["gerar_dicionario"] = dicionario
_spec.loader.exec_module(dicionario)


@pytest.fixture(scope="module")
def conn() -> Iterator[psycopg.Connection]:
    """Banco temporário com as migrações. No CI, banco inacessível é falha; local, é skip."""
    url = os.environ.get("DATABASE_URL", "")
    try:
        psycopg.connect(dicionario.migrate.normalizar_url(url), connect_timeout=5).close()
    except psycopg.Error as erro:
        motivo = f"Postgres inacessível: {type(erro).__name__}"
        if os.environ.get("CI"):
            pytest.fail(motivo)
        pytest.skip(motivo)
    with dicionario.banco_migrado(url) as c:
        yield c


@pytest.fixture(scope="module")
def gerado(conn: psycopg.Connection) -> str:
    return dicionario.gerar(conn)


def _ler(nome: str) -> str:
    return (DADOS / nome).read_text(encoding="utf-8")


def test_dicionario_do_repositorio_esta_atualizado(gerado: str) -> None:
    assert _ler("dicionario.md") == gerado, "Rode: python scripts/gerar_dicionario.py"


def test_tudo_tem_descricao(gerado: str) -> None:
    """Tabelas, views, colunas, funções, tipos e schemas."""
    assert [linha for linha in gerado.splitlines() if dicionario.SEM_DESCRICAO in linha] == []


def test_dicionario_traz_todas_as_tabelas_e_colunas(conn: psycopg.Connection, gerado: str) -> None:
    secoes = dict(re.findall(r"^### `(\w+\.\w+)`[^\n]*\n(.*?)(?=^##|\Z)", gerado, re.M | re.S))
    esperado: dict[str, list[str]] = {}
    for tabela, coluna in conn.execute(
        "SELECT table_schema || '.' || table_name, column_name FROM information_schema.columns"
        " WHERE table_schema NOT IN ('public', 'pg_catalog', 'information_schema') ORDER BY ordinal_position"
    ):
        esperado.setdefault(tabela, []).append(coluna)
    assert {t: re.findall(r"^\| `(\w+)` \|", texto, re.M) for t, texto in secoes.items()} == esperado


def test_dicionario_mostra_chaves_nulos_e_valores(gerado: str) -> None:
    assert "| `protocolo` | `text` |  | UK | Protocolo SEPLAG-AAAA-NNNNNN" in gerado
    assert "| `responsavel_id` | `uuid` | sim | FK → app.usuario |" in gerado
    assert "Decisão. Valores: `aprovar`, `reprovar`, `corrigir` |" in gerado


def _objetos(conn: psycopg.Connection) -> set[str]:
    return {
        r[0]
        for r in conn.execute(
            "SELECT n.nspname || '.' || o.nome FROM (SELECT relnamespace, relname::text FROM pg_class"
            " UNION ALL SELECT pronamespace, proname::text FROM pg_proc) o(ns, nome)"
            " JOIN pg_namespace n ON n.oid = o.ns WHERE n.nspname <> 'pg_catalog'"
        )
    }


@pytest.mark.parametrize("documento", ["glossario.md", "linhagem.md"])
def test_documentos_so_citam_o_que_existe(conn: psycopg.Connection, documento: str) -> None:
    schemas = "|".join(s for s in dicionario.SCHEMAS if s != "rag")
    citados = set(re.findall(rf"`((?:{schemas})\.(?!md`)\w+)(?:\(\))?`", _ler(documento)))
    assert citados
    assert citados - _objetos(conn) == set()


def test_linhagem_cita_todas_as_tabelas_de_dados(conn: psycopg.Connection) -> None:
    texto = set(re.findall(r"\w+\.\w+", _ler("linhagem.md")))
    tabelas = [
        r[0]
        for r in conn.execute(
            "SELECT schemaname || '.' || tablename FROM pg_tables"
            " WHERE schemaname IN ('bronze', 'silver', 'quarentena', 'gold', 'qualidade')"
        )
    ]
    assert [t for t in tabelas if t not in texto] == []


def test_linhagem_do_painel_igual_ao_sql(conn: psycopg.Connection) -> None:
    """Fatos e dimensões de cada gráfico e tabela, seguindo as funções que cada função chama."""
    corpos = {
        f"gold.{nome}": set(re.findall(r"gold\.\w+", re.sub(r"--[^\n]*", "", corpo)))
        for nome, corpo in conn.execute(
            "SELECT proname, prosrc FROM pg_proc WHERE pronamespace = 'gold'::regnamespace"
        )
    }

    def origens(funcao: str, vistas: set[str]) -> set[str]:
        vistas.add(funcao)
        for citado in corpos.get(funcao, set()) - vistas:
            origens(citado, vistas)
        return {v for v in vistas if v.startswith(("gold.fato_", "gold.dim_"))}

    linhas = re.findall(r"^\| [^|]+ \| `(gold\.\w+)` \| ([^|]+) \| ([^|]+) \|$", _ler("linhagem.md"), re.M)
    documentado = {f: set(re.findall(r"gold\.\w+", fatos + dimensoes)) for f, fatos, dimensoes in linhas}
    assert documentado == {f: origens(f, set()) for f in documentado}
    assert set(documentado) == {f for f in corpos if f.startswith(("gold.kpi_", "gold.tab_"))} | {
        "gold.indicadores"
    }


def test_links_dos_documentos_existem() -> None:
    for nome in ("dicionario.md", "glossario.md", "linhagem.md"):
        for alvo in re.findall(r"\]\(([^)#]+)\)", _ler(nome)):
            assert (DADOS / alvo).exists(), f"{nome}: {alvo}"


def test_comando_confere_e_acusa_arquivo_antigo(
    conn: psycopg.Connection,  # o comando migra um banco temporário: sem Postgres, local é skip
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    antigo = tmp_path / "dicionario.md"
    antigo.write_text("antigo", encoding="utf-8")
    assert dicionario.main(["--conferir"]) == 0
    monkeypatch.setattr(dicionario, "DESTINO", antigo)
    assert dicionario.main(["--conferir"]) == 1
    assert "desatualizado" in capsys.readouterr().err
    assert antigo.read_text(encoding="utf-8") == "antigo"


def test_banco_temporario_e_apagado(conn: psycopg.Connection) -> None:
    with dicionario.banco_migrado(os.environ["DATABASE_URL"]) as temporario:
        nome = temporario.info.dbname
    assert conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (nome,)).fetchone() is None
