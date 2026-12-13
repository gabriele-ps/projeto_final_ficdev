"""Valida os contratos: JSON Schemas e JSONs de config são JSON válidos, cada
`contracts/schemas/*.json` segue o metaschema draft 2020-12, cada
`contracts/exemplos/<nome>.exemplo*.json` valida contra `contracts/schemas/<nome>.json`, o
`contracts/openapi.yaml` segue o OpenAPI 3.1 (ADR-005), o catálogo de serviços segue o
`servicos.v1.json` e, se houver lotes do acervo em
data/acervo/gemini, valida-os contra o schema."""

from __future__ import annotations

import json
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]


def _rel(caminho: Path) -> str:
    """Caminho relativo à raiz quando possível (mensagens curtas no CI)."""
    return str(caminho.relative_to(RAIZ)) if caminho.is_relative_to(RAIZ) else str(caminho)


def _validar_openapi(caminho: Path) -> int:
    """Valida o contrato OpenAPI com `openapi-spec-validator` (grupo dev; ADR-005)."""
    if not caminho.exists():
        print(f"ERRO {_rel(caminho)}: arquivo ausente")
        return 1
    import yaml
    from openapi_spec_validator import validate

    try:
        validate(yaml.safe_load(caminho.read_text(encoding="utf-8")))
    except Exception as e:  # o validador levanta tipos variados (YAML, referência, especificação)
        # Só a 1ª linha, até 500 caracteres: a mensagem completa traz o documento inteiro (~138 KB).
        resumo = (str(e).splitlines() or [type(e).__name__])[0][:500]
        print(f"ERRO {_rel(caminho)}: {type(e).__name__}: {resumo}")
        return 1
    return 0


def _validar_schemas_e_exemplos(contratos: Path) -> int:
    """Metaschema de cada `schemas/*.json` e cada `exemplos/<nome>.exemplo*.json` contra o seu schema."""
    import jsonschema

    falhas = 0
    for p in sorted(contratos.glob("schemas/*.json")):
        try:
            jsonschema.Draft202012Validator.check_schema(json.loads(p.read_text(encoding="utf-8")))
        except ValueError:
            continue  # JSON inválido: já reportado no laço de sintaxe do main()
        except jsonschema.SchemaError as e:
            print(f"ERRO {_rel(p)}: schema inválido: {e.message}")
            falhas += 1
    for p in sorted(contratos.glob("exemplos/*.exemplo*.json")):
        schema_p = contratos / "schemas" / f"{p.name.split('.exemplo')[0]}.json"
        if not schema_p.exists():
            print(f"ERRO {_rel(p)}: schema {_rel(schema_p)} ausente")
            falhas += 1
            continue
        try:
            schema = json.loads(schema_p.read_text(encoding="utf-8"))
            dados = json.loads(p.read_text(encoding="utf-8"))
            validador = jsonschema.Draft202012Validator(
                schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
            )
            erros = sorted(validador.iter_errors(dados), key=lambda e: list(e.path))
        except (ValueError, jsonschema.SchemaError) as e:
            print(f"ERRO {_rel(p)}: {type(e).__name__}")
            falhas += 1
            continue
        for e in erros[:20]:
            print(f"ERRO {p.name} {'/'.join(map(str, e.path))}: {e.message}")
        falhas += len(erros)
    return falhas


def _validar_servicos(caminho: Path, esquema: Path) -> int:
    """Valida o catálogo de serviços contra o schema; devolve o número de erros."""
    if not caminho.exists():
        print(f"ERRO {_rel(caminho)}: arquivo ausente")
        return 1
    import jsonschema

    try:
        conteudo = json.loads(esquema.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(conteudo)
    except (OSError, ValueError, jsonschema.SchemaError) as e:
        print(f"ERRO {_rel(esquema)}: {str(e).splitlines()[0]}")
        return 1
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8"))
    except ValueError as e:
        print(f"ERRO {_rel(caminho)}: {e}")
        return 1
    validador = jsonschema.Draft202012Validator(conteudo)
    erros = sorted(validador.iter_errors(dados), key=lambda e: e.json_path)
    for e in erros[:20]:
        print(f"ERRO {_rel(caminho)} {e.json_path}: {e.message[:300]}")
    return len(erros)


def main() -> int:
    falhas = 0
    catalogo = RAIZ / "config" / "dominio" / "servicos.json"
    outros = [p for p in RAIZ.glob("config/dominio/*.json") if p != catalogo]
    for p in [*RAIZ.glob("contracts/schemas/*.json"), *outros]:
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except ValueError as e:
            print(f"ERRO {p.relative_to(RAIZ)}: {e}")
            falhas += 1
    falhas += _validar_schemas_e_exemplos(RAIZ / "contracts")
    falhas += _validar_openapi(RAIZ / "contracts" / "openapi.yaml")
    falhas += _validar_servicos(catalogo, RAIZ / "contracts" / "schemas" / "servicos.v1.json")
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
