"""Apoio dos testes da #34: fonte de snapshot e redator falsos (não é módulo de teste).

Só números fictícios. O redator falso imita o contrato do Squad IA (#162): escreve só com os
números do snapshot e, quando ``inventar=True``, cita um número que não está nele; o validador
falso devolve ``numero_fora_do_snapshot`` nesse caso, como o validador real depois da nova tentativa.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterator, Mapping
from typing import Any

from seplag_ia.dominio.relatorios_portas import (
    ALERTA_NUMERO_FORA,
    FiltrosRelatorio,
    MinutaGerada,
    Snapshot,
)

NUMERO_INVENTADO = "97"
_NUMERO = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?(?![\w])")


def snapshot_ficticio(filtros: FiltrosRelatorio) -> dict[str, Any]:
    """Formato de ``gold.snapshot_indicadores`` (#112), com números fictícios."""
    return {
        "filtros": filtros.como_json(),
        "indicadores": [
            {
                "codigo": "solicitacoes_recebidas",
                "nome": "Solicitações recebidas",
                "valor": 48,
                "unidade": "contagem",
            },
            {
                "codigo": "cumprimento_sla",
                "nome": "Cumprimento de SLA",
                "valor": 81.25,
                "unidade": "percentual",
            },
        ],
        "visualizacoes": {
            "G2": [{"servico": "SEP07", "quantidade": 30}, {"servico": "SEP04", "quantidade": 18}],
            "T6": [{"documento_id": "doc-ficticio", "citacoes": 12}],
        },
    }


def _numeros(valor: Any) -> Iterator[float]:
    if isinstance(valor, bool):
        return
    if isinstance(valor, int | float):
        yield float(valor)
    elif isinstance(valor, Mapping):
        for v in valor.values():
            yield from _numeros(v)
    elif isinstance(valor, list | tuple):
        for v in valor:
            yield from _numeros(v)


def numeros_do_texto(texto: str) -> list[str]:
    """Números soltos do texto (ignora os colados em letras, como SEP07)."""
    return _NUMERO.findall(texto)


class FonteFalsa:
    """``FonteSnapshot`` que conta as chamadas."""

    def __init__(self) -> None:
        self.chamadas = 0

    def obter(self, filtros: FiltrosRelatorio) -> Snapshot:
        self.chamadas += 1
        conteudo = snapshot_ficticio(filtros)
        canonico = json.dumps(conteudo, sort_keys=True, separators=(",", ":"))
        return Snapshot(conteudo, hashlib.sha256(canonico.encode("utf-8")).hexdigest())


class RedatorFalso:
    """``RedatorMinuta`` sem LLM. ``inventar`` faz a próxima minuta citar um número fora do snapshot."""

    def __init__(self, inventar: bool = False, falhar: bool = False) -> None:
        self.inventar = inventar
        self.falhar = falhar
        self.chamadas: list[str | None] = []

    def gerar(
        self, snapshot: Snapshot, filtros: FiltrosRelatorio, orientacao: str | None = None
    ) -> MinutaGerada:
        self.chamadas.append(orientacao)
        if self.falhar:
            raise RuntimeError("falha simulada do LLM")
        total = NUMERO_INVENTADO if self.inventar else "48"
        texto = (
            "## Resumo\n\n"
            f"Foram recebidas {total} solicitações no período e o cumprimento de SLA foi de 81,25%.\n\n"
            "## Indicadores\n\nSEP07 teve 30 solicitações.\n"
        )
        return MinutaGerada(
            texto_markdown=texto,
            alertas=self.validar(texto, snapshot, filtros),
            indicadores_usados=("cumprimento_sla", "solicitacoes_recebidas"),
            modelo="modelo-falso",
            prompt_versao="minuta_gerencial@0.1.0",
        )

    def validar(self, texto: str, snapshot: Snapshot, filtros: FiltrosRelatorio) -> tuple[str, ...]:
        del filtros
        permitidos = set(_numeros(snapshot.conteudo))
        fora = [n for n in numeros_do_texto(texto) if float(n.replace(",", ".")) not in permitidos]
        return (ALERTA_NUMERO_FORA,) if fora else ()
