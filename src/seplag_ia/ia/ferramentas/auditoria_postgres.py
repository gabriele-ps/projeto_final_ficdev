"""Persistência das chamadas de ferramenta em ``audit.chamada_ferramenta`` (#280; RF12).

Mesmo padrão do ``RegistradorPostgres`` de ``audit.chamada_llm``: transação curta com o papel
``seplag_app`` (tem ``INSERT`` na tabela, ``V202612121806``) e **o banco nunca derruba o
atendimento**. Falha ao gravar (banco fora, execução sem linha em ``audit.execucao_agente``,
recusa de CHECK) loga só o tipo do erro e entrega a chamada à reserva (log JSON, por padrão).
"""

from __future__ import annotations

import logging

from psycopg.types.json import Jsonb

from seplag_ia.core.banco import Banco
from seplag_ia.ia.ferramentas.auditoria import (
    ChamadaFerramenta,
    RegistradorFerramentas,
    RegistradorFerramentasLog,
)

LOGGER = logging.getLogger("seplag_ia.ia.ferramentas")

_INSERIR = (
    "INSERT INTO audit.chamada_ferramenta"
    " (id, execucao_id, ferramenta, entrada, saida, status, tentativa, latencia_ms)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
)


class RegistradorFerramentasPostgres:
    """:class:`RegistradorFerramentas` que grava em ``audit.chamada_ferramenta``.

    Args:
        banco: transações curtas com o papel ``seplag_app``.
        reserva: recebe a chamada quando o banco falha (padrão: :class:`RegistradorFerramentasLog`).
    """

    def __init__(self, banco: Banco, *, reserva: RegistradorFerramentas | None = None) -> None:
        self._banco = banco
        self._reserva = reserva or RegistradorFerramentasLog()

    def registrar(self, chamada: ChamadaFerramenta) -> None:
        """Grava a linha; nunca levanta (falha vai para o log e para a reserva)."""
        try:
            with self._banco.transacao() as conn:
                conn.execute(
                    _INSERIR,
                    (
                        chamada.id,
                        chamada.execucao_id,
                        chamada.ferramenta,
                        None if chamada.entrada is None else Jsonb(chamada.entrada),
                        None if chamada.saida is None else Jsonb(chamada.saida),
                        chamada.status,
                        chamada.tentativa,
                        chamada.latencia_ms,
                    ),
                )
        except Exception as falha:
            LOGGER.warning(
                "falha_registrar_chamada_ferramenta_no_banco",
                extra={"dados": {"erro_tipo": type(falha).__name__, "ferramenta": chamada.ferramenta}},
            )
            try:
                self._reserva.registrar(chamada)
            except Exception as falha_reserva:  # nem a reserva derruba o atendimento
                LOGGER.warning(
                    "falha_registrador_reserva", extra={"dados": {"erro_tipo": type(falha_reserva).__name__}}
                )


def registrador_ferramentas_padrao(banco: Banco | None) -> RegistradorFerramentas:
    """``RegistradorFerramentasPostgres`` com banco configurado; senão só o log (dev sem banco)."""
    return RegistradorFerramentasPostgres(banco) if banco is not None else RegistradorFerramentasLog()
