"""Testes unitários de scripts/migrate.py (sem banco)."""

import importlib.util
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("migrate", RAIZ / "scripts" / "migrate.py")
migrate = importlib.util.module_from_spec(_spec)
sys.modules["migrate"] = migrate
_spec.loader.exec_module(migrate)


def _grava(pasta: Path, nome: str, sql: str = "SELECT 1;") -> None:
    (pasta / nome).write_text(sql, encoding="utf-8")


def test_ordena_por_versao(tmp_path):
    _grava(tmp_path, "V202601010002__dados_b.sql")
    _grava(tmp_path, "V202601010001__nucleo_a.sql")
    _grava(tmp_path, "V202512312359__ia_c.sql")
    versoes = [m.versao for m in migrate.listar_migracoes(tmp_path)]
    assert versoes == ["202512312359", "202601010001", "202601010002"]


@pytest.mark.parametrize(
    "nome",
    [
        "V1__nucleo_a.sql",  # versão curta
        "202601010001__nucleo_a.sql",  # sem V
        "V202601010001_nucleo_a.sql",  # um underscore só
        "V202601010001__a.sql",  # sem descrição
        "V202601010001__Nucleo_a.sql",  # maiúscula
        "V202601010001__nucleo_açao.sql",  # acento
    ],
)
def test_rejeita_nome_invalido(tmp_path, nome):
    _grava(tmp_path, nome)
    with pytest.raises(migrate.ErroMigracao, match="nome inválido"):
        migrate.listar_migracoes(tmp_path)


def test_rejeita_versao_duplicada(tmp_path):
    _grava(tmp_path, "V202601010001__nucleo_a.sql")
    _grava(tmp_path, "V202601010001__dados_b.sql")
    with pytest.raises(migrate.ErroMigracao, match="duplicada"):
        migrate.listar_migracoes(tmp_path)


def test_rejeita_arquivo_vazio_e_pasta_inexistente(tmp_path):
    _grava(tmp_path, "V202601010001__nucleo_a.sql", "  \n")
    with pytest.raises(migrate.ErroMigracao, match="vazia"):
        migrate.listar_migracoes(tmp_path)
    with pytest.raises(migrate.ErroMigracao, match="não encontrada"):
        migrate.listar_migracoes(tmp_path / "nao_existe")


def test_ignora_arquivos_que_nao_sao_sql(tmp_path):
    (tmp_path / "README.md").write_text("x")
    assert migrate.listar_migracoes(tmp_path) == []


def test_checksum_estavel_e_ignora_quebra_de_linha():
    assert migrate.calcular_checksum("a\nb\n") == migrate.calcular_checksum("a\r\nb\r\n")
    assert migrate.calcular_checksum("a") != migrate.calcular_checksum("b")
    assert len(migrate.calcular_checksum("a")) == 64


def test_mascara_senha_da_url():
    url = "postgresql+psycopg://seplag:s3nh4-secreta@localhost:5432/seplag"
    mascarada = migrate.mascarar_url(url)
    assert "s3nh4-secreta" not in mascarada
    assert mascarada == "postgresql+psycopg://seplag:***@localhost:5432/seplag"


def test_normaliza_prefixo_sqlalchemy():
    assert migrate.normalizar_url("postgresql+psycopg://u:p@h/d") == "postgresql://u:p@h/d"
    assert migrate.normalizar_url("postgresql://u:p@h/d") == "postgresql://u:p@h/d"


def test_planejar_pendentes_divergentes_e_ordem(tmp_path):
    _grava(tmp_path, "V202601010001__nucleo_a.sql", "A")
    _grava(tmp_path, "V202601010002__nucleo_b.sql", "B")
    _grava(tmp_path, "V202601010003__nucleo_c.sql", "C")
    ms = migrate.listar_migracoes(tmp_path)
    registradas = {
        "202601010001": ms[0].checksum,
        "202601010003": "checksum-antigo",
        "202512010000": "sem-arquivo",
    }
    plano = migrate.planejar(ms, registradas)
    assert [m.versao for m in plano.pendentes] == ["202601010002"]
    assert plano.divergentes == ["202601010003"]
    assert plano.sem_arquivo == ["202512010000"]
    assert plano.fora_de_ordem == ["202601010002"]


def test_migracao_do_repositorio_e_valida():
    nomes = [m.arquivo for m in migrate.listar_migracoes(RAIZ / "db" / "migrations")]
    assert "V202612121200__nucleo_extensoes.sql" in nomes
