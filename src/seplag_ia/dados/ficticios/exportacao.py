"""Exporta o lote para JSON Lines (um arquivo por entidade) e grava um manifesto com SHA-256."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Any
from uuid import UUID

from seplag_ia.dados.ficticios.gerador import resumir
from seplag_ia.dados.ficticios.modelo import Conjunto

ENTIDADES = (
    "usuarios",
    "conversas",
    "mensagens",
    "citacoes",
    "feedbacks",
    "solicitacoes",
    "pedidos_complementacao",
    "historico",
    "respostas",
    "revisoes",
    "execucoes",
)
AVISO = "Dados inventados por script. Nenhum registro se baseia em pessoa, pedido ou documento real."


def _converter(valor: Any) -> str:
    if isinstance(valor, UUID):
        return str(valor)
    if isinstance(valor, date):  # inclui datetime
        return valor.isoformat()
    raise TypeError(f"tipo sem conversão para JSON: {type(valor).__name__}")


def _json_linhas(registros: Iterable[Any]) -> bytes:
    linhas = (json.dumps(asdict(r), ensure_ascii=False, default=_converter) + "\n" for r in registros)
    return "".join(linhas).encode()


def exportar(conjunto: Conjunto, pasta: Path) -> dict[str, Any]:
    """Grava os arquivos em ``pasta``, substituindo os anteriores, e devolve o manifesto.

    O conteúdo não leva data de geração: os mesmos parâmetros produzem arquivos idênticos.
    """
    pasta.mkdir(parents=True, exist_ok=True)
    arquivos = {}
    for entidade in ENTIDADES:
        registros = getattr(conjunto, entidade)
        conteudo = _json_linhas(registros)
        nome = f"{entidade}.jsonl"
        (pasta / nome).write_bytes(conteudo)
        arquivos[nome] = {"registros": len(registros), "sha256": hashlib.sha256(conteudo).hexdigest()}
    manifesto = {
        "aviso": AVISO,
        "origem_dado": "ficticio",
        "lote_id": str(conjunto.lote_id),
        "parametros": conjunto.parametros,
        "resumo": resumir(conjunto),
        "arquivos": arquivos,
    }
    texto = json.dumps(manifesto, ensure_ascii=False, indent=2) + "\n"
    (pasta / "manifesto.json").write_bytes(texto.encode())
    return manifesto
