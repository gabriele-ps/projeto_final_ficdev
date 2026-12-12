"""Testes de scripts/validar_contratos.py na parte do OpenAPI (ADR-005, revisão da #8)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def validador() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "validar_contratos", RAIZ / "scripts" / "validar_contratos.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_contrato_do_repositorio_valido(validador: ModuleType) -> None:
    assert validador._validar_openapi(RAIZ / "contracts" / "openapi.yaml") == 0


def test_openapi_ausente_e_erro(validador: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert validador._validar_openapi(tmp_path / "openapi.yaml") == 1
    assert "arquivo ausente" in capsys.readouterr().out


def test_erro_de_openapi_tem_mensagem_curta(
    validador: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    grande = "\n".join(f"  /v1/rota{i}:\n    get:\n      responses: {{}}" for i in range(2000))
    contrato = tmp_path / "openapi.yaml"
    contrato.write_text(f"openapi: 3.1.0\ninfo: {{title: x}}\npaths:\n{grande}\n", encoding="utf-8")
    assert validador._validar_openapi(contrato) == 1
    saida = capsys.readouterr().out
    assert saida.startswith("ERRO ")
    assert len(saida.splitlines()) == 1
    assert len(saida) < 700
