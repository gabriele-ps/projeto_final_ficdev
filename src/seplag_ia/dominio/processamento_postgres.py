"""Armazenamento do processamento automático no Postgres (#179), papel ``seplag_app``.

* ``conteudo_anexo``: o filtro de dono está **no SQL** (``a.solicitacao_id = %s``), então um
  ``anexo_id`` de outra solicitação nunca chega a ler o ``bronze.arquivo``;
* ``marcar_extracao``: ``UPDATE app.anexo SET situacao_extracao`` (coluna liberada ao papel na
  ``V202612121806``);
* ``registrar_execucao``: ``INSERT`` coluna a coluna em ``audit.execucao_agente``, só metadados
  (nunca conteúdo, RF12), com ``ON CONFLICT``: a linha aberta como ``em_andamento`` recebe o
  resultado no fim, e a já encerrada não muda. Ao abrir uma, as que ficaram abertas para o
  mesmo alvo (processo morto no meio) viram ``interrompida``;
* ``ids_para_retomar``: as solicitações em ``recebida`` ou ``em_processamento``, para a API
  retomá-las ao ligar (#244: o processamento em segundo plano se perde quando a API é reiniciada;
  #312: a queda pode vir antes da transição para ``em_processamento``).

Cada operação é uma transação curta (:class:`~seplag_ia.core.banco.Banco`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

from seplag_ia.core.banco import Banco
from seplag_ia.dominio.processamento import SituacaoExtracao

if TYPE_CHECKING:
    from seplag_ia.ia.workflow.portas import ExecucaoAgente

_CONTEUDO_DA_SOLICITACAO = (
    "SELECT f.conteudo FROM app.anexo a JOIN bronze.arquivo f ON f.id = a.arquivo_id"
    " WHERE a.id = %s AND a.solicitacao_id = %s"
)
_PARA_RETOMAR = (
    "SELECT id FROM app.solicitacao WHERE situacao IN ('recebida', 'em_processamento') ORDER BY criado_em"
)
_MARCAR_EXTRACAO = "UPDATE app.anexo SET situacao_extracao = %s WHERE id = %s"
_INSERIR_EXECUCAO = (
    "INSERT INTO audit.execucao_agente"
    " (id, alvo, alvo_id, status, passos, custo_usd, erro, correlation_id, iniciado_em, concluido_em)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
    " ON CONFLICT (id) DO UPDATE SET status = excluded.status, passos = excluded.passos,"
    " custo_usd = excluded.custo_usd, erro = excluded.erro, concluido_em = excluded.concluido_em"
    " WHERE execucao_agente.status = 'em_andamento'"
)
# Uma execução por alvo de cada vez (a trava do Workflow garante): se outra ainda está aberta, morreu.
_ENCERRAR_ORFAS = (
    "UPDATE audit.execucao_agente SET status = 'interrompida', concluido_em = %s"
    " WHERE alvo = %s AND alvo_id = %s AND status = 'em_andamento' AND id <> %s"
)


class ProcessamentoPostgres:
    """Implementa :class:`~seplag_ia.dominio.processamento.ArmazenamentoProcessamento` no Postgres."""

    def __init__(self, banco: Banco) -> None:
        self._banco = banco

    def conteudo_anexo(self, solicitacao_id: UUID, anexo_id: UUID) -> bytes | None:
        with self._banco.transacao() as conn:
            linha = conn.execute(_CONTEUDO_DA_SOLICITACAO, (anexo_id, solicitacao_id)).fetchone()
        return bytes(linha["conteudo"]) if linha else None

    def marcar_extracao(self, anexo_id: UUID, situacao: SituacaoExtracao) -> None:
        with self._banco.transacao() as conn:
            conn.execute(_MARCAR_EXTRACAO, (situacao, anexo_id))

    def registrar_execucao(self, execucao: ExecucaoAgente, correlation_id: str | None) -> None:
        with self._banco.transacao() as conn:
            if execucao.status == "em_andamento":
                orfas = (execucao.iniciado_em, execucao.alvo, execucao.alvo_id, execucao.id)
                conn.execute(_ENCERRAR_ORFAS, orfas)
            conn.execute(
                _INSERIR_EXECUCAO,
                (
                    execucao.id,
                    execucao.alvo,
                    execucao.alvo_id,
                    execucao.status,
                    execucao.passos,
                    execucao.custo_usd,
                    execucao.erro,
                    correlation_id,
                    execucao.iniciado_em,
                    execucao.concluido_em,
                ),
            )

    def ids_para_retomar(self) -> list[UUID]:
        """Ids das solicitações em ``recebida`` ou ``em_processamento``, das mais antigas às mais novas."""
        with self._banco.transacao() as conn:
            return [linha["id"] for linha in conn.execute(_PARA_RETOMAR).fetchall()]
