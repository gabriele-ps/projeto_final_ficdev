"""Adaptador :class:`~seplag_ia.dominio.relatorios_portas.RedatorMinuta` sobre a minuta da IA (#234).

O domínio do relatório (Núcleo) fala com a IA só por esta porta:

* ``gerar`` chama :func:`~seplag_ia.ia.relatorio.minuta.gerar_minuta_gerencial` com o snapshot e os
  filtros (RF08). Os registros de LLM já foram enviados ao registrador do cliente (RF12);
* ``validar`` roda o validador de números na edição humana, **sem** chamar o LLM. A seção
  ``## Metadados`` fica de fora: ela é escrita pelo código e traz hash, datas e o nome do modelo.

O cliente é montado na primeira geração (``fabrica_cliente``): a API sobe sem abrir conexão com a OpenAI.
"""

from __future__ import annotations

import threading
from collections.abc import Callable

from seplag_ia.dominio.relatorios_portas import (
    ALERTA_NUMERO_FORA,
    FiltrosRelatorio,
    MinutaGerada,
    Snapshot,
)
from seplag_ia.ia.llm.tipos import ClienteLLM
from seplag_ia.ia.relatorio.minuta import gerar_minuta_gerencial
from seplag_ia.ia.relatorio.validador import numeros_fora_do_snapshot

TITULO_METADADOS = "## Metadados"
LINHAS_METADADOS = (
    "- Versão dos dados",
    "- Filtros:",
    "- Modelo:",
    "- Prompt:",
    "- Gerado em:",
    "- Minuta gerada por IA",
)
"""Começo das linhas que ``minuta._metadados`` escreve."""


def sem_metadados(texto: str) -> str:
    """Texto sem a seção ``## Metadados`` escrita pelo código.

    Só a **última** seção sai, e só se ela tiver apenas as linhas do código. Se alguém escrever
    ``## Metadados`` no meio do texto ou acrescentar algo à seção, o texto inteiro é validado: um
    título não pode esconder número fora do snapshot (RF08).
    """
    linhas = texto.splitlines()
    titulos = [i for i, linha in enumerate(linhas) if linha.strip() == TITULO_METADADOS]
    if not titulos:
        return texto
    inicio = titulos[-1]
    corpo = [linha.strip() for linha in linhas[inicio + 1 :] if linha.strip()]
    if not corpo or not all(linha.startswith(LINHAS_METADADOS) for linha in corpo):
        return texto
    return "\n".join(linhas[:inicio])


class RedatorMinutaIA:
    """``RedatorMinuta`` real. ``fabrica_cliente`` devolve o ``ClienteLLM`` (``ClienteFalso`` nos testes)."""

    def __init__(self, fabrica_cliente: Callable[[], ClienteLLM]) -> None:
        self._fabrica = fabrica_cliente
        self._cliente: ClienteLLM | None = None
        self._trava = threading.Lock()

    def _obter_cliente(self) -> ClienteLLM:
        with self._trava:
            if self._cliente is None:
                self._cliente = self._fabrica()
            return self._cliente

    def gerar(self, snapshot: Snapshot, filtros: FiltrosRelatorio) -> MinutaGerada:
        """Minuta só com os números do snapshot; o validador da IA já regerou uma vez se precisou."""
        minuta = gerar_minuta_gerencial(snapshot.conteudo, self._obter_cliente(), filtros=filtros.como_json())
        return MinutaGerada(
            texto_markdown=minuta.texto_markdown,
            alertas=minuta.alertas,
            indicadores_usados=minuta.indicadores_usados,
            modelo=minuta.modelo,
            prompt_versao=minuta.prompt_versao,
        )

    def validar(self, texto: str, snapshot: Snapshot, filtros: FiltrosRelatorio) -> tuple[str, ...]:
        """``("numero_fora_do_snapshot",)`` se o texto humano citar número fora do snapshot e dos filtros."""
        fora = numeros_fora_do_snapshot(sem_metadados(texto), snapshot.conteudo, filtros.como_json())
        return (ALERTA_NUMERO_FORA,) if fora else ()
