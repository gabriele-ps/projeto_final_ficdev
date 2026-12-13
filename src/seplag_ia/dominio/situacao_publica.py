"""Situação pública da solicitação: o que o solicitante pode ver (ADR-006, docs/01 §10.2).

O solicitante nunca recebe o estado interno (RF06, RF19, RN11). Este módulo é o **único** lugar
que converte o estado interno no público. Ele é usado pelas rotas ``solicitacoes_*`` e, depois,
pela ferramenta de andamento do chat (#60).

* :data:`MAPA_SITUACAO_PUBLICA`: a tabela do §10.2, completa para os 11 estados.
* :func:`linha_do_tempo_publica`: converte o histórico e junta os eventos seguidos com a mesma
  situação pública (vale o primeiro horário), para que a quantidade de eventos não revele uma
  reprovação. ``descricao_publica`` vem de :data:`DESCRICOES_PUBLICAS`, lista fixa: nunca da
  justificativa, da minuta ou do nome de servidor.
* :func:`conflito_para_solicitante`: troca o 409 da máquina de estados por um 409 com
  ``situacao_atual`` público e um ``detail`` que não cita estado interno.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from seplag_ia.core.erros import TransicaoInvalida
from seplag_ia.dominio.estados import SituacaoSolicitacao


class SituacaoPublica(StrEnum):
    """Enum ``SituacaoPublica`` do contrato (1.3.0): subconjunto de ``SituacaoSolicitacao``."""

    RECEBIDA = "recebida"
    EM_PROCESSAMENTO = "em_processamento"
    AGUARDANDO_COMPLEMENTACAO = "aguardando_complementacao"
    RESPONDIDA = "respondida"
    CANCELADA = "cancelada"
    CANCELADA_POR_DECURSO = "cancelada_por_decurso"


_S = SituacaoSolicitacao
_P = SituacaoPublica

MAPA_SITUACAO_PUBLICA: Final = MappingProxyType(
    {
        _S.RECEBIDA: _P.RECEBIDA,
        _S.EM_PROCESSAMENTO: _P.EM_PROCESSAMENTO,
        _S.AGUARDANDO_REVISAO: _P.EM_PROCESSAMENTO,
        _S.APROVADA: _P.EM_PROCESSAMENTO,
        _S.REPROVADA: _P.EM_PROCESSAMENTO,
        _S.EM_CORRECAO: _P.EM_PROCESSAMENTO,
        _S.ERRO_PROCESSAMENTO: _P.EM_PROCESSAMENTO,
        _S.AGUARDANDO_COMPLEMENTACAO: _P.AGUARDANDO_COMPLEMENTACAO,
        _S.RESPONDIDA: _P.RESPONDIDA,
        _S.CANCELADA: _P.CANCELADA,
        _S.CANCELADA_POR_DECURSO: _P.CANCELADA_POR_DECURSO,
    }
)
"""Tabela do docs/01 §10.2 (estado interno → situação pública)."""

DESCRICOES_PUBLICAS: Final = MappingProxyType(
    {
        _P.RECEBIDA: "Recebemos sua solicitação.",
        _P.EM_PROCESSAMENTO: "Sua solicitação está em análise.",
        _P.AGUARDANDO_COMPLEMENTACAO: "Precisamos de mais informações para continuar.",
        _P.RESPONDIDA: "A resposta está disponível.",
        _P.CANCELADA: "A solicitação foi cancelada.",
        _P.CANCELADA_POR_DECURSO: "A solicitação foi encerrada porque o prazo para complementar acabou.",
    }
)
"""Textos fixos da linha do tempo, um por situação pública."""

DESCRICAO_COMPLEMENTACAO_RECEBIDA: Final = "Recebemos sua complementação."
"""Texto do evento ``em_processamento`` que vem logo depois de ``aguardando_complementacao``."""

MSG_CONFLITO_SOLICITANTE: Final = "Esta ação não está disponível na situação atual da solicitação."


def situacao_publica(interna: SituacaoSolicitacao) -> SituacaoPublica:
    """Situação pública de um estado interno (tabela do §10.2)."""
    return MAPA_SITUACAO_PUBLICA[interna]


def situacoes_publicas_do_filtro(valores: Iterable[str]) -> frozenset[SituacaoPublica]:
    """Converte o filtro ``situacao`` de ``solicitacoes_listar_minhas`` para a situação pública.

    O contrato aceita valores internos por compatibilidade e manda convertê-los antes de filtrar
    (ex.: ``reprovada`` filtra como ``em_processamento``), para que o filtro não revele nada.

    Raises:
        ValueError: valor fora de ``SituacaoSolicitacao``.
    """
    return frozenset(situacao_publica(SituacaoSolicitacao(v)) for v in valores)


def estados_internos_de(publicas: Iterable[SituacaoPublica]) -> frozenset[SituacaoSolicitacao]:
    """Mapa invertido: todos os estados internos que aparecem como alguma de ``publicas``.

    Usado para filtrar no repositório (``WHERE situacao = ANY(...)``) sem expor o estado interno.
    """
    alvo = set(publicas)
    return frozenset(interna for interna, publica in MAPA_SITUACAO_PUBLICA.items() if publica in alvo)


@dataclass(frozen=True, slots=True)
class EventoPublico:
    """Item de ``EventoLinhaTempoPublico`` (fechado: só situação, horário e texto fixo)."""

    situacao: SituacaoPublica
    quando: datetime
    descricao_publica: str


def linha_do_tempo_publica(
    eventos: Iterable[tuple[SituacaoSolicitacao, datetime]],
) -> list[EventoPublico]:
    """Linha do tempo do solicitante a partir de ``(estado interno de destino, quando)``.

    Entrada: os eventos em ordem cronológica (o recebimento primeiro, depois cada registro de
    ``app.historico_situacao``). Saída: um evento por mudança de situação **pública**; os
    seguidos com a mesma situação pública viram um só, com o horário do primeiro.
    """
    linha: list[EventoPublico] = []
    for interna, quando in eventos:
        publica = situacao_publica(interna)
        if linha and linha[-1].situacao is publica:
            continue
        descricao = DESCRICOES_PUBLICAS[publica]
        if (
            publica is SituacaoPublica.EM_PROCESSAMENTO
            and linha
            and linha[-1].situacao is SituacaoPublica.AGUARDANDO_COMPLEMENTACAO
        ):
            descricao = DESCRICAO_COMPLEMENTACAO_RECEBIDA
        linha.append(EventoPublico(publica, quando, descricao))
    return linha


def conflito_para_solicitante(erro: TransicaoInvalida) -> TransicaoInvalida:
    """409 da máquina de estados convertido para o solicitante (ADR-006, decisão 4).

    ``situacao_atual`` vira a situação pública e o ``detail`` vira um texto fixo que não cita
    estado interno. Outras extensões são descartadas (``versao_atual`` é da mesa de revisão).
    Um ``situacao_atual`` ausente ou desconhecido não é repassado.
    """
    bruto = erro.extensoes.get("situacao_atual")
    extensoes: dict[str, str] = {}
    with contextlib.suppress(ValueError):
        extensoes["situacao_atual"] = situacao_publica(SituacaoSolicitacao(bruto)).value
    return TransicaoInvalida(MSG_CONFLITO_SOLICITANTE, **extensoes)
