"""Valida os contratos: JSON Schemas e JSONs de config são JSON válidos, o
`contracts/openapi.yaml` segue o OpenAPI 3.1 (ADR-005) e, se houver lotes do acervo em
data/acervo/gemini, valida-os contra o schema."""

from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def _validar_openapi(caminho: Path) -> int:
    """Valida o contrato OpenAPI com `openapi-spec-validator` (grupo dev; ADR-005)."""
    if not caminho.exists():
        return 0
    import yaml
    from openapi_spec_validator import validate

    try:
        validate(yaml.safe_load(caminho.read_text(encoding="utf-8")))
    except Exception as e:  # o validador levanta tipos variados (YAML, referência, especificação)
        print(f"ERRO {caminho.relative_to(RAIZ)}: {e}")
        return 1
    return 0


def main() -> int:
    falhas = 0
    for p in [*RAIZ.glob("contracts/schemas/*.json"), *RAIZ.glob("config/dominio/*.json")]:
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except ValueError as e:
            print(f"ERRO {p.relative_to(RAIZ)}: {e}")
            falhas += 1
    falhas += _validar_openapi(RAIZ / "contracts" / "openapi.yaml")
    lotes = sorted(RAIZ.glob("data/acervo/gemini/*.json"))
    if lotes:
        import jsonschema

        schema = json.loads((RAIZ / "contracts/schemas/acervo_gemini.v1.json").read_text(encoding="utf-8"))
        validador = jsonschema.Draft202012Validator(schema)
        for p in lotes:
            dados = json.loads(p.read_text(encoding="utf-8"))
            erros = sorted(validador.iter_errors(dados), key=lambda e: list(e.path))
            for e in erros[:20]:
                print(f"ERRO {p.name} {'/'.join(map(str, e.path))}: {e.message}")
            falhas += len(erros)
    print("contratos ok" if not falhas else f"{falhas} erro(s)")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
