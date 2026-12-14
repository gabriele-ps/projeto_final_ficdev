"""Gabarito reduzido de avaliação do RAG (#61; docs/05 §3: ~20 perguntas, 2 por serviço).

Fonte: ``perguntas_exemplo`` dos lotes do Gemini (``data/acervo/gemini/SEP01..SEP10.json``). Para
cada serviço, a seleção é determinística:
    * a 1ª pergunta **respondível** cujos ``fatos_ids`` apontam para documentos do acervo
      (``documentos_esperados`` = os ``documento_id`` desses fatos);
    * a 1ª pergunta **sem resposta no acervo** (``respondivel = false``), que deve ser recusada.
O arquivo gerado fica em ``tests/eval/gabarito_reduzido.json`` (versionado) e pode ser recriado
por ``python scripts/avaliar.py --gerar-gabarito``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

RAIZ = Path(__file__).resolve().parents[4]
DIRETORIO_ACERVO = RAIZ / "data" / "acervo" / "gemini"
ARQUIVO_GABARITO = RAIZ / "tests" / "eval" / "gabarito_reduzido.json"
SERVICOS = tuple(f"SEP{i:02d}" for i in range(1, 11))


class ItemGabarito(BaseModel):
    """Uma pergunta do gabarito."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    servico: str
    pergunta: str
    respondivel: bool
    documentos_esperados: tuple[str, ...] = Field(default=(), description="Vazio quando não respondível.")
    resposta_esperada: str


def _item(servico: str, n: int, pergunta: dict[str, Any], fatos: dict[str, str]) -> ItemGabarito:
    documentos = tuple(dict.fromkeys(fatos[f] for f in pergunta.get("fatos_ids", []) if f in fatos))
    return ItemGabarito(
        id=f"{servico}-Q{n}",
        servico=servico,
        pergunta=pergunta["pergunta"],
        respondivel=bool(pergunta["respondivel"]),
        documentos_esperados=documentos if pergunta["respondivel"] else (),
        resposta_esperada=pergunta.get("resposta_esperada", ""),
    )


def gerar_gabarito_reduzido(diretorio: Path = DIRETORIO_ACERVO) -> list[ItemGabarito]:
    """Duas perguntas por serviço SEP01–SEP10 (uma respondível e uma sem resposta)."""
    itens: list[ItemGabarito] = []
    for servico in SERVICOS:
        lote = json.loads((diretorio / f"{servico}.json").read_text(encoding="utf-8"))
        fatos = {f["id"]: f["documento_id"] for f in lote.get("fatos", []) if f.get("documento_id")}
        perguntas = lote.get("perguntas_exemplo", [])
        respondivel = next(
            (p for p in perguntas if p["respondivel"] and any(f in fatos for f in p.get("fatos_ids", []))),
            None,
        )
        sem_resposta = next((p for p in perguntas if not p["respondivel"]), None)
        if respondivel is None or sem_resposta is None:
            raise ValueError(f"{servico}: lote sem pergunta respondível ou sem pergunta sem resposta")
        itens.append(_item(servico, 1, respondivel, fatos))
        itens.append(_item(servico, 2, sem_resposta, fatos))
    return itens


def salvar_gabarito(itens: list[ItemGabarito], caminho: Path = ARQUIVO_GABARITO) -> None:
    """Grava o gabarito em JSON legível (UTF-8)."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    dados = [i.model_dump(mode="json") for i in itens]
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def carregar_gabarito(caminho: Path = ARQUIVO_GABARITO) -> list[ItemGabarito]:
    """Lê o gabarito versionado."""
    return [ItemGabarito.model_validate(i) for i in json.loads(caminho.read_text(encoding="utf-8"))]
