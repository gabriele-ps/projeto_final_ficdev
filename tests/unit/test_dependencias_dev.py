"""Bibliotecas importadas direto pelos testes precisam estar declaradas no grupo dev (#90)."""

import re
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def _nomes_dev() -> set[str]:
    dados = tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))
    dev = dados["project"]["optional-dependencies"]["dev"]
    return {re.split(r"[\[<>=!~ ]", item, maxsplit=1)[0].lower() for item in dev}


def test_referencing_declarado_no_grupo_dev() -> None:
    # Transitiva do jsonschema, mas importada direto nos testes do contrato e da web (ADR-005).
    assert "referencing" in _nomes_dev()


def test_validadores_do_contrato_declarados_no_grupo_dev() -> None:
    assert {"jsonschema", "openapi-spec-validator", "pyyaml"} <= _nomes_dev()
