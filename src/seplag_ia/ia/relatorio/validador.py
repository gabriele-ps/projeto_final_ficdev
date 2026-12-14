"""Validador de números da minuta gerencial (docs/01 §8.4, item 3), adaptado de
``seplag-inteligente/inteligencia_artificial/ferramentas/relatorio.py``.

Todo número escrito no texto precisa existir no snapshot, com **tolerância de arredondamento**:
``12,5`` vale se o snapshot tiver ``12.46``; ``12,5%`` vale também para a fração ``0.1246``.
Números dentro de textos do snapshot (datas, códigos como ``SEP04``) também valem, **exceto** nas
chaves de :data:`CHAVES_IGNORADAS`: ``definicao`` (texto da fórmula, ex.: "24 horas"),
``versao_dados`` (hash) e ``gerado_em`` (horário da consulta), que não são dados (#112).
Formato brasileiro aceito: ``1.234``, ``1.234,56``, ``12,5%``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

# Número isolado: não pega dígitos colados em letras ou hífen (hash, SEP04, ISO 8601 inteiro).
# Alternativas, nesta ordem: milhar brasileiro (1.234,5), decimal com ponto (3.5; nunca 3 casas,
# que seria milhar) e número simples ou com vírgula (12,5).
_NUMERO = re.compile(
    r"(?<![\w.,-])(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+\.(?:\d{1,2}|\d{4,})|\d+(?:,\d+)?)(%?)(?![\w-]|[.,]\d)"
)
_DIGITOS = re.compile(r"\d+")
CHAVES_IGNORADAS = frozenset({"definicao", "versao_dados", "gerado_em"})
"""Chaves do snapshot cujos números não valem para a minuta (validador do §8.4, #112)."""


def versao_dos_dados(snapshot: Any) -> str:
    """Versão dos dados do relatório.

    Usa o ``versao_dados`` que ``gold.snapshot_indicadores`` já devolve (#112), para o relatório e o
    painel mostrarem o mesmo hash. Sem ele, calcula o SHA-256 do JSON canônico (chaves ordenadas),
    sem ``versao_dados`` e ``gerado_em``: mesmos dados → mesmo hash.
    """
    if isinstance(snapshot, dict):
        pronto = snapshot.get("versao_dados")
        if isinstance(pronto, str) and pronto.strip():
            return pronto.strip()
        snapshot = {k: v for k, v in snapshot.items() if k not in ("versao_dados", "gerado_em")}
    canonico = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def _decimal(texto: str) -> Decimal | None:
    if "," not in texto and re.fullmatch(r"\d+\.(?:\d{1,2}|\d{4,})", texto):
        return Decimal(texto)  # decimal com ponto
    try:
        return Decimal(texto.replace(".", "").replace(",", "."))
    except InvalidOperation:
        return None


def _valores(obj: Any) -> Iterable[Decimal]:
    if isinstance(obj, bool) or obj is None:
        return
    if isinstance(obj, (int, float)):
        if isinstance(obj, float) and obj != obj:  # NaN
            return
        yield Decimal(str(obj))
    elif isinstance(obj, str):
        for d in _DIGITOS.findall(obj):
            yield Decimal(d)
    elif isinstance(obj, dict):
        for chave, v in obj.items():
            if chave not in CHAVES_IGNORADAS:
                yield from _valores(v)
    elif isinstance(obj, (list, tuple)):
        yield Decimal(len(obj))
        for v in obj:
            yield from _valores(v)


def numeros_do_texto(texto: str) -> list[tuple[str, Decimal, bool]]:
    """``(como escrito, valor, é percentual)`` de cada número do texto."""
    achados = []
    for m in _NUMERO.finditer(texto):
        valor = _decimal(m.group(1))
        if valor is not None:
            achados.append((m.group(0), valor, m.group(2) == "%"))
    return achados


def _casas(escrito: str) -> int:
    numero = escrito.rstrip("%")
    if "," in numero:
        return len(numero.split(",", 1)[1])
    if re.fullmatch(r"\d+\.(?:\d{1,2}|\d{4,})", numero):
        return len(numero.split(".", 1)[1])
    return 0


def _arredondar(valor: Decimal, casas: int) -> Decimal:
    return valor.quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)


def numeros_fora_do_snapshot(texto: str, *fontes: Any) -> list[str]:
    """Números do ``texto`` que não existem em nenhuma das ``fontes`` (snapshot, filtros...).

    Um número escrito com ``k`` casas decimais vale se algum valor das fontes, arredondado a ``k``
    casas, for igual a ele. Percentual também confere ``valor × 100`` (fração no snapshot).
    """
    valores = {v for fonte in fontes for v in _valores(fonte)}
    fora: list[str] = []
    for escrito, numero, percentual in numeros_do_texto(texto):
        casas = _casas(escrito)
        candidatos = valores | ({v * 100 for v in valores} if percentual else set())
        if not any(_arredondar(v, casas) == numero for v in candidatos):
            fora.append(escrito)
    return sorted(set(fora))
