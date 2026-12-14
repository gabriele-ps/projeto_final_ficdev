"""Ingere os lotes do acervo no banco: download, extração, conferência e carga (docs/01 §9, docs/02 §13).

Uso:
    python scripts/ingerir_acervo.py                                  # todos de data/acervo/gemini
    python scripts/ingerir_acervo.py data/acervo/gemini/SEP07.json    # só os arquivos informados

Ambiente: DATABASE_URL, com as migrações aplicadas (scripts/migrate.py). Só é lida do ambiente, nunca do
`.env`, e nunca é impressa. Use a URL direta do Neon (sem -pooler): a trava contra execuções simultâneas
é de sessão.

Saída: 0 = concluída (ou pasta sem lotes); 1 = concluída com pendências na quarentena, ou erro;
2 = uso ou ambiente incorreto.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import jsonschema
import migrate
import psycopg
import validar_acervo

from seplag_ia.core.logs import configurar_logs
from seplag_ia.dados.pipelines.acervo import carga


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingere os lotes JSON do acervo no banco.")
    parser.add_argument("arquivos", nargs="*", type=Path, help="lotes (padrão: data/acervo/gemini/*.json)")
    arquivos: list[Path] = parser.parse_args(argv).arquivos
    log = configurar_logs().getChild("dados.acervo")

    if not arquivos:
        pasta = validar_acervo.PASTA_LOTES
        arquivos = sorted(p for p in pasta.glob("*") if p.suffix.lower() == ".json")
        if not arquivos:
            log.info("nenhum_lote", extra={"dados": {"pasta": str(pasta)}})
            return 0
    if inexistentes := [str(a) for a in arquivos if not a.is_file()]:
        log.error("arquivo_nao_encontrado", extra={"dados": {"arquivos": inexistentes}})
        return 2
    url = os.environ.get("DATABASE_URL")
    if not url:
        log.error("DATABASE_URL não definida no ambiente")
        return 2
    try:
        schema = json.loads(validar_acervo.SCHEMA.read_text(encoding="utf-8"))
        conn = migrate.conectar(url)
    except (OSError, ValueError) as erro:  # ConnectionError é OSError
        log.error("ambiente_incorreto", extra={"dados": {"motivo": migrate.mascarar_texto(str(erro), url)}})
        return 2
    validador = jsonschema.Draft202012Validator(schema)

    def validar(caminho: Path) -> list[str]:
        erros = validar_acervo.validar_lote(caminho, validador).erros
        return [f"{e.campo}: {e.mensagem}" if e.campo else e.mensagem for e in erros]

    with conn:
        try:
            resumo = carga.executar(conn, arquivos, validar=validar)
        except carga.ExecucaoEmAndamento as erro:
            log.error(str(erro))
            return 1
        except psycopg.errors.UndefinedTable:
            log.error("tabelas do acervo ausentes; rode python scripts/migrate.py")
            return 2
        except Exception as erro:
            motivo = (
                migrate.mascarar_texto(str(erro), url) if isinstance(erro, psycopg.OperationalError) else ""
            )
            log.error("ingestao_falhou", extra={"dados": {"tipo": type(erro).__name__, "motivo": motivo}})
            return 1
    return 0 if resumo.status == "concluida" else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
