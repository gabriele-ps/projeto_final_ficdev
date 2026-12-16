"""Bibliotecas importadas direto pelos testes precisam estar declaradas no grupo dev (#90)."""

import re
import tomllib
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]


def _nomes(itens: list[str]) -> set[str]:
    return {re.split(r"[\[<>=!~ ]", item, maxsplit=1)[0].lower() for item in itens}


def _projeto() -> dict:
    return tomllib.loads((RAIZ / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def _nomes_producao() -> set[str]:
    return _nomes(_projeto()["dependencies"])


def _nomes_dev() -> set[str]:
    """Grupo dev mais as de produção (o dev instala ``seplag-ia[web]``, que traz as de produção)."""
    return _nomes(_projeto()["optional-dependencies"]["dev"]) | _nomes_producao()


def test_referencing_declarado_no_grupo_dev() -> None:
    # Transitiva do jsonschema, mas importada direto nos testes do contrato e da web (ADR-005).
    assert "referencing" in _nomes_dev()


def test_validadores_do_contrato_declarados_no_grupo_dev() -> None:
    assert {"jsonschema", "openapi-spec-validator", "pyyaml"} <= _nomes_dev()


def test_pyyaml_e_dependencia_de_producao() -> None:
    # ADR-010 (#101): o carregador de prompts usa yaml.safe_load em produção.
    assert "pyyaml" in _nomes_producao()
