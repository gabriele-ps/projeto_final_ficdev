"""Partes do gerador do dicionário que não precisam de banco (#48)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "gerar_dicionario_unit", RAIZ / "scripts" / "gerar_dicionario.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_celula_nao_quebra_a_tabela(script: ModuleType) -> None:
    assert script._celula("a | b\n  c") == "a \\| b c"
    assert script._celula(None) == script.SEM_DESCRICAO


@pytest.mark.parametrize(
    ("restricao", "valores"),
    [
        ("CHECK ((status = ANY (ARRAY['ok'::text, 'erro'::text])))", ["ok", "erro"]),
        ("CHECK ((versao >= 1))", []),
        (None, []),
    ],
)
def test_valores_da_lista(script: ModuleType, restricao: str | None, valores: list[str]) -> None:
    assert script._valores(restricao) == valores


@pytest.mark.parametrize(
    "url",
    [
        None,
        "postgresql://usuario:senha@banco.exemplo.com/seplag",
        "postgresql://u:a@b@localhost/x",
        "postgresql://u@localhost/x?hostaddr=203.0.113.9",
        "postgresql://u@localhost/x?host=banco.exemplo.com",
    ],
)
def test_recusa_servidor_que_nao_e_local(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, url: str | None
) -> None:
    monkeypatch.setattr(script, "banco_migrado", lambda url: pytest.fail("não deveria conectar"))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    if url:
        monkeypatch.setenv("DATABASE_URL", url)
    assert script.main([]) == 2
    erro = capsys.readouterr().err
    assert erro.startswith("ERRO")
    assert "senha@" not in erro


def test_recusa_endereco_remoto_vindo_do_ambiente(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    url = "postgresql://u@localhost/x"
    monkeypatch.delenv("PGHOSTADDR", raising=False)
    assert script._servidor_local(url)
    monkeypatch.setenv("PGHOSTADDR", "203.0.113.9")
    assert not script._servidor_local(url)


def test_erro_de_conexao_nao_mostra_a_senha(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    def falhar(url: str) -> None:
        raise script.psycopg.OperationalError(f"falha ao conectar em {url}")

    monkeypatch.setattr(script, "banco_migrado", falhar)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:SenhaFicticia9@localhost/x")
    assert script.main([]) == 2
    assert "SenhaFicticia9" not in capsys.readouterr().err
