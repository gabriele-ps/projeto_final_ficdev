"""Gabaritos de avaliação do RAG (#61).

Dois gabaritos versionados em ``tests/eval/``:

* ``gabarito_reduzido.json``: 20 perguntas (2 por serviço), o escopo mínimo do docs/05 §3 e a base das
  rodadas reais de 14/12;
* ``gabarito.json``: o **completo** (>= 60): por serviço (SEP01-SEP10 e GERAL), as primeiras 5 perguntas
  respondíveis cujo documento esperado é **autorizado** (``perguntas_exemplo`` e, para completar o
  GERAL, o ``faq`` dos lotes do Gemini), até 2 perguntas "parecem do escopo, mas o acervo não cobre" e
  as perguntas escritas à mão em ``perguntas_extras.json`` (fora do escopo e com palavras do acervo).
  A seleção é determinística (``python scripts/avaliar.py --gerar-gabarito``) e **nunca é ajustada
  para passar** nas métricas.

Só documentos autorizados podem ser esperados: ``documentos_nao_autorizados.json`` é o retrato de
``silver.documento.autorizado = false`` do banco de desenvolvimento em 16/12/2026 (32 de 160).

Gabarito reduzido (docs/05 §3: ~20 perguntas, 2 por serviço).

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
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

RAIZ = Path(__file__).resolve().parents[4]
DIRETORIO_ACERVO = RAIZ / "data" / "acervo" / "gemini"
ARQUIVO_GABARITO = RAIZ / "tests" / "eval" / "gabarito_reduzido.json"
ARQUIVO_GABARITO_COMPLETO = RAIZ / "tests" / "eval" / "gabarito.json"
ARQUIVO_EXTRAS = RAIZ / "tests" / "eval" / "perguntas_extras.json"
ARQUIVO_NAO_AUTORIZADOS = RAIZ / "tests" / "eval" / "documentos_nao_autorizados.json"
SERVICOS = tuple(f"SEP{i:02d}" for i in range(1, 11))
SERVICOS_COMPLETO = (*SERVICOS, "GERAL")
RESPONDIVEIS_POR_SERVICO = 5
SEM_RESPOSTA_POR_SERVICO = 2

Categoria = Literal["respondivel", "sem_resposta_acervo", "fora_do_escopo", ""]


class ItemGabarito(BaseModel):
    """Uma pergunta do gabarito."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    servico: str
    pergunta: str
    respondivel: bool
    documentos_esperados: tuple[str, ...] = Field(default=(), description="Vazio quando não respondível.")
    resposta_esperada: str
    categoria: Categoria = Field(
        default="",
        description=(
            "respondivel | sem_resposta_acervo (parece do escopo, o acervo não cobre) | "
            "fora_do_escopo (nada a ver com a SEPLAG). Vazio no gabarito reduzido."
        ),
    )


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


# ------------------------------------------------------------------ gabarito completo (#61)


def carregar_nao_autorizados(caminho: Path = ARQUIVO_NAO_AUTORIZADOS) -> frozenset[str]:
    """Ids dos documentos que a curadoria ainda não autorizou (não podem ser esperados nem indexados)."""
    return frozenset(json.loads(caminho.read_text(encoding="utf-8"))["documentos"])


def gerar_gabarito_completo(
    diretorio: Path = DIRETORIO_ACERVO,
    extras: Path = ARQUIVO_EXTRAS,
    nao_autorizados: frozenset[str] | None = None,
) -> list[ItemGabarito]:
    """Gabarito completo: respondíveis (só documentos autorizados), sem resposta no acervo e extras."""
    nao_autorizados = carregar_nao_autorizados() if nao_autorizados is None else nao_autorizados
    itens: list[ItemGabarito] = []
    for servico in SERVICOS_COMPLETO:
        lote = json.loads((diretorio / f"{servico}.json").read_text(encoding="utf-8"))
        fatos = {f["id"]: f["documento_id"] for f in lote.get("fatos", []) if f.get("documento_id")}
        candidatas = [
            *(p for p in lote.get("perguntas_exemplo", []) if p["respondivel"]),
            *(
                {"pergunta": q["pergunta"], "respondivel": True, "fatos_ids": q["fatos_ids"],
                 "resposta_esperada": q["resposta_curta"]}
                for q in lote.get("faq", [])
            ),
        ]  # fmt: skip
        n = 0
        vistas: set[str] = set()
        for p in candidatas:
            esperados = tuple(
                dict.fromkeys(
                    fatos[f] for f in p.get("fatos_ids", []) if f in fatos and fatos[f] not in nao_autorizados
                )
            )
            if not esperados or p["pergunta"] in vistas or n >= RESPONDIVEIS_POR_SERVICO:
                continue
            vistas.add(p["pergunta"])
            n += 1
            itens.append(
                ItemGabarito(
                    id=f"{servico}-R{n}",
                    servico=servico,
                    pergunta=p["pergunta"],
                    respondivel=True,
                    documentos_esperados=esperados,
                    resposta_esperada=p["resposta_esperada"],
                    categoria="respondivel",
                )
            )
        sem_resposta = [p for p in lote.get("perguntas_exemplo", []) if not p["respondivel"]]
        for i, p in enumerate(sem_resposta[:SEM_RESPOSTA_POR_SERVICO], start=1):
            itens.append(
                ItemGabarito(
                    id=f"{servico}-N{i}",
                    servico=servico,
                    pergunta=p["pergunta"],
                    respondivel=False,
                    resposta_esperada=p.get("resposta_esperada", ""),
                    categoria="sem_resposta_acervo",
                )
            )
    for i, extra in enumerate(json.loads(extras.read_text(encoding="utf-8")), start=1):
        itens.append(
            ItemGabarito(
                id=f"FORA-{i:02d}",
                servico="GERAL",
                pergunta=extra["pergunta"],
                respondivel=False,
                resposta_esperada=extra["resposta_esperada"],
                categoria="fora_do_escopo",
            )
        )
    return itens


def carregar_gabarito_completo() -> list[ItemGabarito]:
    """Lê o gabarito completo versionado."""
    return carregar_gabarito(ARQUIVO_GABARITO_COMPLETO)
