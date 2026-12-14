"""Testes de scripts/validar_contratos.py: OpenAPI (ADR-005, revisão da #8), schemas e exemplos (#82)."""

from __future__ import annotations

import importlib.util
import json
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


# ---- JSON Schemas e exemplos (issue #82) ----


def _escrever(caminho: Path, dados: object) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados), encoding="utf-8")


SCHEMA_SIMPLES = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "type": "object",
    "required": ["a"],
    "properties": {"a": {"type": "integer"}, "d": {"type": "string", "format": "date"}},
}


def test_schemas_e_exemplos_do_repositorio_validos(validador: ModuleType) -> None:
    assert validador._validar_schemas_e_exemplos(RAIZ / "contracts") == 0
    assert list((RAIZ / "contracts" / "exemplos").glob("*.exemplo*.json")), "nenhum exemplo encontrado"


def test_schema_que_viola_metaschema_e_erro(
    validador: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    _escrever(tmp_path / "schemas" / "x.v1.json", {"type": "objeto"})
    assert validador._validar_schemas_e_exemplos(tmp_path) == 1
    assert "schema inválido" in capsys.readouterr().out


def test_exemplo_invalido_e_erro(
    validador: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    _escrever(tmp_path / "schemas" / "x.v1.json", SCHEMA_SIMPLES)
    _escrever(tmp_path / "exemplos" / "x.v1.exemplo.json", {"a": 1})
    _escrever(tmp_path / "exemplos" / "x.v1.exemplo-ruim.json", {"a": "um", "d": "2026-13-45"})
    assert validador._validar_schemas_e_exemplos(tmp_path) == 2
    saida = capsys.readouterr().out
    assert "x.v1.exemplo-ruim.json a:" in saida
    assert "x.v1.exemplo-ruim.json d:" in saida
    assert "x.v1.exemplo.json" not in saida


def test_exemplo_sem_schema_e_erro(
    validador: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    _escrever(tmp_path / "exemplos" / "orfao.v1.exemplo.json", {})
    assert validador._validar_schemas_e_exemplos(tmp_path) == 1
    assert "ausente" in capsys.readouterr().out
