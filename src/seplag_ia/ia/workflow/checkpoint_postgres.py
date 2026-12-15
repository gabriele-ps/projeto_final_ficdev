"""Checkpoint e trava do Workflow no Postgres (``app.processamento_etapa``, #148).

Segue ``docs/dados/modelo-operacional.md`` ("Uma execução por solicitação" e "Retomada"):
trava por ``UPDATE`` condicional em ``processando_ate``, gravação sempre por
``INSERT ... ON CONFLICT DO UPDATE`` e saída cifrada pelo :class:`Cifrador`. Cada operação é uma
transação curta do papel ``seplag_app`` (:class:`Banco`).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from seplag_ia.core.banco import Banco
from seplag_ia.core.seguranca.cifragem import Cifrador
from seplag_ia.ia.workflow.checkpoint import EtapaGravada, StatusEtapa, validar_linha

_PEGAR = (
    "UPDATE app.solicitacao SET processando_ate = now() + make_interval(secs => %s),"
    " processando_execucao_id = %s"
    " WHERE id = %s AND (processando_ate IS NULL OR processando_ate < now())"
)
_LIBERAR = "UPDATE app.solicitacao SET processando_ate = NULL WHERE id = %s AND processando_execucao_id = %s"
_SELECIONAR = (
    "SELECT rodada, etapa, item, chave_entrada, status, saida_cifrado, erro_codigo"
    " FROM app.processamento_etapa"
)
_LER = _SELECIONAR + " WHERE solicitacao_id = %s AND rodada = %s AND etapa = %s AND item = %s"
_PROCURAR = (
    _SELECIONAR + " WHERE solicitacao_id = %s AND etapa = %s AND item = %s AND chave_entrada = %s"
    " AND status = 'concluida' AND saida_cifrado IS NOT NULL ORDER BY rodada DESC LIMIT 1"
)
_GRAVAR = (
    "INSERT INTO app.processamento_etapa"
    " (solicitacao_id, rodada, etapa, item, chave_entrada, status, saida_cifrado, erro_codigo, execucao_id)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
    " ON CONFLICT (solicitacao_id, rodada, etapa, item) DO UPDATE SET"
    " chave_entrada = EXCLUDED.chave_entrada, status = EXCLUDED.status,"
    " saida_cifrado = EXCLUDED.saida_cifrado, erro_codigo = EXCLUDED.erro_codigo,"
    " execucao_id = EXCLUDED.execucao_id, concluida_em = now()"
)


class CheckpointPostgres:
    """:class:`~seplag_ia.ia.workflow.checkpoint.PortaCheckpoint` sobre o Postgres."""

    def __init__(self, banco: Banco, cifrador: Cifrador) -> None:
        self._banco = banco
        self._cifrador = cifrador

    def pegar_trava(self, solicitacao_id: UUID, execucao_id: UUID, duracao_s: float) -> bool:
        with self._banco.transacao() as conn:
            return conn.execute(_PEGAR, (duracao_s, execucao_id, solicitacao_id)).rowcount == 1

    def liberar_trava(self, solicitacao_id: UUID, execucao_id: UUID) -> None:
        with self._banco.transacao() as conn:
            conn.execute(_LIBERAR, (solicitacao_id, execucao_id))

    def ultima_rodada(self, solicitacao_id: UUID) -> int:
        with self._banco.transacao() as conn:
            linha = conn.execute(
                "SELECT coalesce(max(rodada), 0) AS r FROM app.processamento_etapa WHERE solicitacao_id = %s",
                (solicitacao_id,),
            ).fetchone()
        return int(linha["r"]) if linha else 0

    def _etapa(self, linha: Mapping[str, Any]) -> EtapaGravada:
        cifrado = linha["saida_cifrado"]
        return EtapaGravada(
            rodada=linha["rodada"],
            etapa=linha["etapa"],
            item=linha["item"],
            chave_entrada=linha["chave_entrada"],
            status=linha["status"],
            saida=json.loads(self._cifrador.decifrar(bytes(cifrado))) if cifrado is not None else None,
            erro_codigo=linha["erro_codigo"],
        )

    def ler(self, solicitacao_id: UUID, rodada: int, etapa: str, item: str) -> EtapaGravada | None:
        with self._banco.transacao() as conn:
            linha = conn.execute(
                _LER,
                (solicitacao_id, rodada, etapa, item),
            ).fetchone()
        return self._etapa(linha) if linha else None

    def procurar_concluida(
        self, solicitacao_id: UUID, etapa: str, item: str, chave: str
    ) -> EtapaGravada | None:
        with self._banco.transacao() as conn:
            linha = conn.execute(
                _PROCURAR,
                (solicitacao_id, etapa, item, chave),
            ).fetchone()
        return self._etapa(linha) if linha else None

    def gravar(
        self,
        solicitacao_id: UUID,
        rodada: int,
        etapa: str,
        item: str,
        chave: str,
        status: StatusEtapa,
        saida: Mapping[str, Any] | None,
        erro_codigo: str | None,
        execucao_id: UUID,
    ) -> None:
        validar_linha(etapa, item, status, saida, erro_codigo)
        cifrado = None if saida is None else self._cifrador.cifrar(json.dumps(saida, ensure_ascii=False))
        with self._banco.transacao() as conn:
            conn.execute(
                _GRAVAR,
                (solicitacao_id, rodada, etapa, item, chave, status, cifrado, erro_codigo, execucao_id),
            )

    def apagar_saidas(self, solicitacao_id: UUID, rodada: int, manter: Sequence[str] = ()) -> None:
        with self._banco.transacao() as conn:
            conn.execute(
                "UPDATE app.processamento_etapa SET saida_cifrado = NULL"
                " WHERE solicitacao_id = %s AND rodada = %s AND saida_cifrado IS NOT NULL"
                " AND NOT (etapa = ANY(%s))",
                (solicitacao_id, rodada, list(manter)),
            )
