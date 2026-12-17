"""Armazenamento do processamento automático em memória (#179): testes e demo local.

Mesmo comportamento de :mod:`seplag_ia.dominio.processamento_postgres`: o conteúdo do anexo só
sai se ele estiver vinculado à solicitação pedida, e cada execução do Workflow vira uma linha
(só metadados) em :attr:`ProcessamentoEmMemoria.execucoes`, a imagem de ``audit.execucao_agente``.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING
from uuid import UUID

from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.processamento import SituacaoExtracao
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria

if TYPE_CHECKING:
    from seplag_ia.ia.workflow.portas import ExecucaoAgente


@dataclass(frozen=True, slots=True)
class LinhaExecucao:
    """O que o Postgres guardaria em ``audit.execucao_agente``."""

    execucao: ExecucaoAgente
    correlation_id: str | None


class ProcessamentoEmMemoria:
    """Implementa :class:`~seplag_ia.dominio.processamento.ArmazenamentoProcessamento` em memória."""

    def __init__(self, persistencia: PersistenciaSolicitacoesEmMemoria) -> None:
        self._persistencia = persistencia
        self._trava = threading.Lock()
        self.execucoes: dict[UUID, LinhaExecucao] = {}

    def conteudo_anexo(self, solicitacao_id: UUID, anexo_id: UUID) -> bytes | None:
        anexo = self._persistencia.obter_anexo(anexo_id)
        if anexo is None or anexo.solicitacao_id != solicitacao_id:
            return None
        return self._persistencia.conteudo(anexo_id)

    def marcar_extracao(self, anexo_id: UUID, situacao: SituacaoExtracao) -> None:
        self._persistencia.marcar_extracao(anexo_id, situacao)

    def registrar_execucao(self, execucao: ExecucaoAgente, correlation_id: str | None) -> None:
        with self._trava:
            anterior = self.execucoes.get(execucao.id)
            if execucao.status == "em_andamento":  # as abertas do mesmo alvo morreram no meio
                for linha in list(self.execucoes.values()):
                    e = linha.execucao
                    mesmo_alvo = (e.alvo, e.alvo_id) == (execucao.alvo, execucao.alvo_id)
                    if e.status == "em_andamento" and mesmo_alvo and e.id != execucao.id:
                        morta = replace(e, status="interrompida", concluido_em=execucao.iniciado_em)
                        self.execucoes[e.id] = replace(linha, execucao=morta)
            if anterior is None:
                self.execucoes[execucao.id] = LinhaExecucao(execucao, correlation_id)
            elif anterior.execucao.status == "em_andamento":  # como o ON CONFLICT do Postgres
                self.execucoes[execucao.id] = LinhaExecucao(
                    replace(execucao, iniciado_em=anterior.execucao.iniciado_em), anterior.correlation_id
                )

    def ids_para_retomar(self) -> list[UUID]:
        """Ids das solicitações em ``recebida`` ou ``em_processamento`` (como no Postgres)."""
        armazenamento = self._persistencia.armazenamento
        with armazenamento.trava:
            return [
                s.id
                for s in armazenamento.solicitacoes.values()
                if s.situacao in (SituacaoSolicitacao.RECEBIDA, SituacaoSolicitacao.EM_PROCESSAMENTO)
            ]
