"""Valida os contratos: JSON Schemas e JSONs de config são JSON válidos, cada
`contracts/schemas/*.json` segue o metaschema draft 2020-12, cada
`contracts/exemplos/<nome>.exemplo*.json` valida contra `contracts/schemas/<nome>.json`, o
`contracts/openapi.yaml` segue o OpenAPI 3.1 (ADR-005), `servicos.json`, `regras.json` e
`retencao.json` (config/dominio) seguem os seus schemas e as perguntas de exemplo do catálogo têm
resposta no acervo. A fonte de cada exigência do catálogo repete um trecho literal do acervo.

Os lotes de `data/acervo/gemini` ficam com `scripts/validar_acervo.py` (schema e integridade)."""

from __future__ import annotations

import contextlib
import json
import sys
from pathlib import Path

from seplag_ia.core.privacidade import mascarar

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


def _validar_config_dominio(caminho: Path, esquema: Path) -> int:
    """Valida um arquivo de config/dominio contra o schema; devolve o número de erros."""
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


def _perguntas_com_resposta(lote: Path) -> set[tuple[str, str]]:
    """Pares (serviço, pergunta) do lote com ``respondivel = true`` e fatos que existem no próprio lote."""
    dados = json.loads(lote.read_text(encoding="utf-8"))
    fatos = {f["id"] for f in dados["fatos"]}
    return {
        (dados["lote"], q["pergunta"])
        for q in dados["perguntas_exemplo"]
        if q["respondivel"] is True and q["fatos_ids"] and fatos.issuperset(q["fatos_ids"])
    }


def _validar_perguntas(catalogo: Path, lotes: list[Path]) -> int:
    """Confere cada pergunta de exemplo do catálogo (RF29) e devolve o número de erros.

    A pergunta precisa vir do lote do mesmo serviço, ter resposta no acervo e não ter dado pessoal. O catálogo
    já deve ter passado pelo schema. Um lote ilegível conta um erro e não impede a conferência dos outros.
    """
    erros = 0
    respondiveis: set[tuple[str, str]] = set()
    ilegiveis: set[str] = set()
    for lote in lotes:
        try:
            respondiveis |= _perguntas_com_resposta(lote)
        except (OSError, ValueError, KeyError, TypeError) as e:  # malformado ou fora do schema do acervo
            print(
                f"ERRO {_rel(lote)}: lote ilegível ({type(e).__name__}); "
                "perguntas deste serviço não conferidas"
            )
            erros += 1
            ilegiveis.add(lote.stem)
    for servico in json.loads(catalogo.read_text(encoding="utf-8"))["servicos"]:
        codigo = servico["codigo"]
        for pergunta in servico.get("perguntas_exemplo", []):
            # O texto vem do acervo, que não é confiável: json.dumps escapa o que viraria comando no CI.
            no_log = json.dumps(mascarar(pergunta)[:200], ensure_ascii=False)
            if mascarar(pergunta) != pergunta:
                print(f"ERRO {_rel(catalogo)} {codigo}: pergunta com CPF, e-mail ou telefone: {no_log}")
                erros += 1
            if codigo not in ilegiveis and (codigo, pergunta) not in respondiveis:
                print(
                    f"ERRO {_rel(catalogo)} {codigo}: pergunta não encontrada no lote do serviço com "
                    f"respondivel = true e fatos existentes (copie o texto sem mudar): {no_log}"
                )
                erros += 1
    return erros


def _trechos_do_lote(lote: Path) -> set[tuple[str, str]]:
    """Pares (documento, trecho literal) que os fatos do lote sustentam."""
    dados = json.loads(lote.read_text(encoding="utf-8"))
    return {(f["documento_id"], f["trecho_literal"]) for f in dados["fatos"] if f.get("trecho_literal")}


def _validar_fontes(catalogo: Path, lotes: list[Path]) -> int:
    """Confere as exigências do catálogo (#44) e devolve o número de erros.

    Toda ``fonte`` precisa repetir, sem mudar, o trecho literal de um fato do acervo. E
    ``anexos_obrigatorios`` precisa ter exatamente os documentos sem ``quando``. O catálogo já deve ter
    passado pelo schema. Lote ilegível já é acusado em :func:`_validar_perguntas`;
    aqui, ele não sustenta nada.
    """
    trechos: set[tuple[str, str]] = set()
    for lote in lotes:
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            trechos |= _trechos_do_lote(lote)
    erros = 0
    for servico in json.loads(catalogo.read_text(encoding="utf-8"))["servicos"]:
        codigo, documentos = servico["codigo"], servico.get("documentos", [])
        for item in [*servico["campos_obrigatorios"], *documentos]:
            fonte = item.get("fonte")
            if fonte and (fonte["documento_id"], fonte["trecho"]) not in trechos:
                nome = json.dumps(item["nome"][:80], ensure_ascii=False)
                print(f"ERRO {_rel(catalogo)} {codigo}: fonte de {nome} não confere com o acervo")
                erros += 1
        if sorted(servico["anexos_obrigatorios"]) != sorted(
            d["nome"] for d in documentos if "quando" not in d
        ):
            print(f"ERRO {_rel(catalogo)} {codigo}: anexos_obrigatorios difere dos documentos sem `quando`")
            erros += 1
    return erros


def main() -> int:
    falhas = 0
    com_schema = {
        RAIZ / "config" / "dominio" / f"{nome}.json": RAIZ / "contracts" / "schemas" / f"{nome}.v1.json"
        for nome in ("servicos", "regras", "retencao")
    }
    outros = [p for p in RAIZ.glob("config/dominio/*.json") if p not in com_schema]
    for p in [*RAIZ.glob("contracts/schemas/*.json"), *outros]:
        try:
            json.loads(p.read_text(encoding="utf-8"))
        except ValueError as e:
            print(f"ERRO {p.relative_to(RAIZ)}: {e}")
            falhas += 1
    falhas += _validar_schemas_e_exemplos(RAIZ / "contracts")
    falhas += _validar_openapi(RAIZ / "contracts" / "openapi.yaml")
    lotes = sorted(RAIZ.glob("data/acervo/gemini/*.json"))
    for arquivo, esquema in com_schema.items():
        erros = _validar_config_dominio(arquivo, esquema)
        if not erros and arquivo.name == "servicos.json":
            erros = _validar_perguntas(arquivo, lotes) + _validar_fontes(arquivo, lotes)
        falhas += erros
    print("contratos ok" if not falhas else f"{falhas} erro(s)")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
