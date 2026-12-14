"""Gera usuários, conversas e solicitações fictícios para o dashboard e os testes (#43).

Uso:
    python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-12
    python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-12 --seed 7 --saida data/ficticios/seed7
    python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-12 --carregar

Os mesmos parâmetros geram sempre os mesmos arquivos. O período termina na véspera da data de referência.

--carregar grava também no banco de DATABASE_URL (lido só do ambiente, não do `.env`). Exige as migrações base
da #11, banco local e AMBIENTE desenvolvimento ou teste. Repetir o mesmo lote não altera nada; parâmetros
diferentes somam outro lote ao banco.

Saída: um JSON por linha. Códigos de saída: 0 ok, 1 erro na carga, 2 erro de uso ou destino recusado.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import psycopg
from pydantic import ValidationError

from seplag_ia.dados.ficticios.carga import CargaRecusada, carregar, validar_destino
from seplag_ia.dados.ficticios.exportacao import exportar
from seplag_ia.dados.ficticios.gerador import gerar
from seplag_ia.dados.ficticios.parametros import Parametros

RAIZ = Path(__file__).resolve().parents[1]
SAIDA_PADRAO = RAIZ / "data" / "ficticios"


def _relatar(evento: str, **dados: object) -> None:
    print(json.dumps({"evento": evento, **dados}, ensure_ascii=False))


def _explicar(item: Mapping[str, Any]) -> str:
    limites = item.get("ctx", {})
    if "ge" in limites:
        return f"o mínimo é {limites['ge']}"
    if "le" in limites:
        return f"o máximo é {limites['le']}"
    return item["msg"]


def _ler_argumentos(argv: list[str] | None) -> argparse.Namespace:
    padrao = {nome: campo.default for nome, campo in Parametros.model_fields.items()}
    parser = argparse.ArgumentParser(description="Gera dados fictícios reprodutíveis.")
    parser.add_argument("--data-referencia", type=date.fromisoformat, required=True, help="AAAA-MM-DD")
    for nome in ("seed", "dias", "solicitantes", "solicitacoes", "conversas"):
        parser.add_argument(f"--{nome}", type=int, default=padrao[nome], help=f"padrão: {padrao[nome]}")
    parser.add_argument("--saida", type=Path, default=SAIDA_PADRAO, help="pasta dos arquivos")
    parser.add_argument("--carregar", action="store_true", help="grava também no banco local")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Executa o gerador e devolve o código de saída."""
    args = _ler_argumentos(argv)
    try:
        parametros = Parametros(**{nome: getattr(args, nome) for nome in Parametros.model_fields})
    except ValidationError as erro:
        for item in erro.errors():
            _relatar("erro", motivo=f"{item['loc'][0]}: {_explicar(item)}")
        return 2
    url = None
    if args.carregar:
        try:
            url = validar_destino(os.environ.get("DATABASE_URL", ""))
        except CargaRecusada as erro:
            _relatar("erro", motivo=str(erro))
            return 2
    conjunto = gerar(parametros)
    manifesto = exportar(conjunto, args.saida)
    _relatar("exportado", pasta=str(args.saida), lote_id=manifesto["lote_id"], resumo=manifesto["resumo"])
    if url:
        try:
            with psycopg.connect(url, connect_timeout=10) as conexao:
                gravou = carregar(conjunto, conexao)
        except psycopg.Error as erro:
            # Só o tipo e o código: a mensagem do driver pode trazer dados da conexão.
            _relatar("erro", motivo=f"carga desfeita: {type(erro).__name__}", sqlstate=erro.sqlstate)
            return 1
        _relatar("carregado" if gravou else "lote_ja_carregado", lote_id=manifesto["lote_id"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
