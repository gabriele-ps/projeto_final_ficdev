"""Adaptador :class:`~seplag_ia.dominio.relatorios_portas.RedatorMinuta` sobre a minuta da IA (#234).

O domínio do relatório (Núcleo) fala com a IA só por esta porta:

* ``gerar`` chama :func:`~seplag_ia.ia.relatorio.minuta.gerar_minuta_gerencial` com o snapshot e os
  filtros (RF08). Os registros de LLM já foram enviados ao registrador do cliente (RF12);
* ``validar`` roda o validador de números na edição humana, **sem** chamar o LLM. As linhas
  de hash e horário de ``## Metadados`` ficam de fora: são escritas pelo código (#279).

O cliente é montado na primeira geração (``fabrica_cliente``): a API sobe sem abrir conexão com a OpenAI.
"""

from __future__ import annotations

import re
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
LINHAS_METADADOS_IGNORADAS = (
    re.compile(r"- Versão dos dados \(hash do snapshot\): `[0-9a-f]{16,}`"),
    re.compile(r"- Gerado em: `\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?`"),
)
"""Linhas de ``minuta._metadados`` com hash e horário, que o validador leria como números soltos.

Cada padrão casa a linha **inteira**, no formato exato escrito pelo código. As outras linhas dos
metadados (filtros, modelo, prompt, aviso) não têm número solto e continuam sendo validadas.
"""


def sem_metadados(texto: str) -> str:
    """Texto sem as linhas de metadados escritas pelo código, para validar só o texto humano (#279).

    Sai o título ``## Metadados`` e as linhas de :data:`LINHAS_METADADOS_IGNORADAS`, **onde quer que
    estejam**: o gestor pode escrever uma nota depois da seção. Todo o resto é validado, inclusive
    o que vier depois dos metadados, e uma linha que imite o prefixo com outro conteúdo (ex.:
    ``- Gerado em: 97 pedidos``) também: nenhum título ou prefixo esconde número fora do snapshot (RF08).
    """
    linhas = [
        linha
        for linha in texto.splitlines()
        if linha.strip() != TITULO_METADADOS
        and not any(padrao.fullmatch(linha.strip()) for padrao in LINHAS_METADADOS_IGNORADAS)
    ]
    return "\n".join(linhas)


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
