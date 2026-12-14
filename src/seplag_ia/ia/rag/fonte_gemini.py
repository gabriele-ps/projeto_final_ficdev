"""Acervo a partir dos lotes do Gemini (``data/acervo/gemini/*.json``), para o MVP do RAG (#52).

Enquanto o texto por página do silver (PR #92) não está na ``develop``, o texto indexável de cada
documento é montado com os ``trecho_literal`` dos ``fatos`` (texto literal da fonte, nunca a
``afirmacao``, que é paráfrase do Gemini), cada um com o rótulo da localização
(``[Art. 3º, § 2º] ...``) para o chunker estrutural. Fatos sem trecho literal são ignorados.

Vigência (RN07): ``revogado`` → ``vigente=False, revogado=True`` (contexto histórico);
``alterado``/``vigente``/``desconhecida`` → ``vigente=True``.
Autorização: os documentos chegam **não autorizados**; quem libera é a curadoria (humana). Para a
demonstração local, ``autorizar=True`` marca todos como autorizados.
"""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from seplag_ia.ia.rag.chunking import DocumentoAcervo

DIRETORIO_PADRAO = Path(__file__).resolve().parents[4] / "data" / "acervo" / "gemini"
MAX_TOKENS_ACERVO_GEMINI = 200
"""Limite de chunk para esta fonte. Os fatos são curtos (~45 tokens) e, com os 800 tokens pensados
para o texto integral, cada documento viraria 1 chunk misturando assuntos. Com 200: 195 chunks,
média de 93 tokens (medido em 13/12/2026)."""


def _rotulo(localizacao: dict[str, Any] | None) -> str | None:
    if not localizacao:
        return None
    partes = [localizacao.get(k) for k in ("secao", "artigo", "paragrafo", "inciso")]
    rotulo = ", ".join(str(p).strip() for p in partes if p)
    if localizacao.get("pagina"):
        rotulo = f"{rotulo}, p. {localizacao['pagina']}" if rotulo else f"p. {localizacao['pagina']}"
    return rotulo.replace("[", "(").replace("]", ")") or None


def documentos_do_lote(lote: dict[str, Any], *, autorizar: bool = False) -> list[DocumentoAcervo]:
    """Documentos indexáveis de um lote do Gemini (dict já lido do JSON).

    Saída: um :class:`DocumentoAcervo` por documento que tenha ao menos um fato com trecho literal,
    na ordem do lote. Trechos repetidos no mesmo documento entram uma vez só.
    """
    trechos: dict[str, list[str]] = defaultdict(list)
    for fato in lote.get("fatos", []):
        literal = " ".join((fato.get("trecho_literal") or "").split())
        doc_id = fato.get("documento_id")
        if not literal or not doc_id:
            continue
        rotulo = _rotulo(fato.get("localizacao"))
        linha = f"[{rotulo}] {literal}" if rotulo else literal
        if linha not in trechos[doc_id]:
            trechos[doc_id].append(linha)

    documentos = []
    for doc in lote.get("documentos", []):
        linhas = trechos.get(doc["id"])
        if not linhas:
            continue
        situacao = (doc.get("vigencia") or {}).get("situacao", "desconhecida")
        documentos.append(
            DocumentoAcervo(
                documento_id=doc["id"],
                titulo=doc["titulo"],
                url=doc["url"],
                data_acesso=doc["data_acesso"],
                texto="\n".join(linhas),
                servicos=tuple(doc.get("servicos_relacionados") or ()),
                vigente=situacao != "revogado",
                revogado=situacao == "revogado",
                autorizado=autorizar,
            )
        )
    return documentos


def carregar_acervo_gemini(
    diretorio: Path = DIRETORIO_PADRAO, *, autorizar: bool = False
) -> list[DocumentoAcervo]:
    """Lê todos os ``*.json`` de ``diretorio`` (ordem alfabética) e devolve os documentos indexáveis.

    Um mesmo ``documento_id`` em mais de um lote entra uma vez só (vale o primeiro, em ordem).
    """
    vistos: set[str] = set()
    documentos: list[DocumentoAcervo] = []
    for caminho in sorted(diretorio.glob("*.json")):
        lote = json.loads(caminho.read_text(encoding="utf-8"))
        for doc in documentos_do_lote(lote, autorizar=autorizar):
            if doc.documento_id not in vistos:
                vistos.add(doc.documento_id)
                documentos.append(doc)
    return documentos
