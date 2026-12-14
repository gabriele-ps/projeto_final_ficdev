"""Gera os JSON Schemas de `contracts/schemas/` a partir dos modelos Pydantic (fonte única).

Uso:
    python scripts/gerar_schemas.py              # (re)escreve os arquivos
    python scripts/gerar_schemas.py --verificar  # só confere; sai com 1 se algum estiver desatualizado

Hoje gera `dicionario_resposta.v1.json` de `seplag_ia.dominio.contratos.DicionarioResposta` (RF10).
Saída estável: indent 2, UTF-8 sem escape, newline final.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

RAIZ = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RAIZ / "src"))

from seplag_ia.dominio.contratos import (  # noqa: E402 (depende do sys.path acima)
    CAMPOS_PUBLICOS_OBRIGATORIOS,
    CAMPOS_PUBLICOS_PERMITIDOS,
    DicionarioResposta,
)

BASE_ID = "https://github.com/gabriele-ps/projeto_final_ficdev/contracts/schemas/"


def schema_dicionario_resposta() -> dict[str, Any]:
    """JSON Schema do DicionarioResposta v1 com as anotações da lista de permissão."""
    corpo = DicionarioResposta.model_json_schema()
    corpo.pop("title", None)
    corpo.pop("description", None)
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": BASE_ID + "dicionario_resposta.v1.json",
        "title": "DicionarioResposta v1 — dicionário de resposta da solicitação (RF10)",
        "description": (
            "Gerado de seplag_ia.dominio.contratos.DicionarioResposta por scripts/gerar_schemas.py; "
            "não edite à mão. Donos: Squad IA + Núcleo. Só os campos de campos_publicos (lista de "
            "permissão em x-campos-publicos-permitidos) vão ao solicitante, e só na versão aprovada."
        ),
        "x-campos-publicos-permitidos": list(CAMPOS_PUBLICOS_PERMITIDOS),
        "x-campos-publicos-obrigatorios": list(CAMPOS_PUBLICOS_OBRIGATORIOS),
        **corpo,
    }


SCHEMAS: dict[str, Callable[[], dict[str, Any]]] = {
    "dicionario_resposta.v1.json": schema_dicionario_resposta,
}


def serializar(schema: dict[str, Any]) -> str:
    """Texto estável do schema (o mesmo que vai para o arquivo)."""
    return json.dumps(schema, indent=2, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--verificar", action="store_true", help="só confere, não escreve")
    args = parser.parse_args(argv)
    destino = RAIZ / "contracts" / "schemas"
    desatualizados = 0
    for nome, gerar in SCHEMAS.items():
        caminho = destino / nome
        texto = serializar(gerar())
        atual = caminho.read_text(encoding="utf-8") if caminho.exists() else None
        if atual == texto:
            continue
        if args.verificar:
            print(f"DESATUALIZADO contracts/schemas/{nome}: rode python scripts/gerar_schemas.py")
            desatualizados += 1
        else:
            caminho.write_text(texto, encoding="utf-8", newline="\n")
            print(f"gerado contracts/schemas/{nome}")
    if not desatualizados:
        print("schemas ok")
    return 1 if desatualizados else 0


if __name__ == "__main__":
    sys.exit(main())
