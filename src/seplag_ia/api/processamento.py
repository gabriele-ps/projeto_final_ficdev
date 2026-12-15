"""Disparo do Workflow ``ProcessarSolicitacao`` pela API (#179; RF11, RF12; docs/ia/workflow.md).

O Workflow roda **fora da requisição** (``BackgroundTasks`` do FastAPI): a resposta sai antes e o
processamento continua na mesma instância (na Vercel, dentro do limite de 300 s da função; o
Workflow para sozinho aos 240 s e a próxima execução retoma).

Montagem (:func:`preparar_processamento`), sobre a **mesma** persistência das solicitações:

* Postgres: :class:`~seplag_ia.dominio.processamento_postgres.ProcessamentoPostgres` e
  :class:`~seplag_ia.ia.workflow.CheckpointPostgres` com o cifrador das solicitações (o real em
  ``preview``/``producao``: lá o cifrador de teste já deixa as rotas em 503);
* memória (desenvolvimento e testes): ``ProcessamentoEmMemoria`` e ``CheckpointMemoria``.

O Workflow em si (extrator, LLM) é montado na primeira execução (:func:`montar_workflow_padrao`):
com ``OPENAI_API_KEY``, OCR, transcrição e LLM da OpenAI; sem ela, só as regras determinísticas
(classificação por palavras, sem OCR nem transcrição). Com a chave, as fontes da minuta vêm da
mesma busca do chat, sobre um só índice do acervo (``AcervoCompartilhado``, #217). Com banco, cada
chamada ao LLM vai para ``audit.chamada_llm``, ligada à execução (#218); sem banco, para o log.

``motivo`` (tabela de ``docs/ia/workflow.md``): ``criacao`` no ``POST /v1/solicitacoes`` e
``complementacao`` no ``POST /v1/solicitacoes/{protocolo}/complementacao`` (#114). Os outros
(``reprocessamento``, ``retentativa``) usam o mesmo :meth:`DisparoProcessamento.agendar` quando as
rotas dessas transições existirem (mesa de revisão completa); o job diário usará ``retomada``.

Log: só ids, motivo, status e o **tipo** do erro. Nunca descrição, campos ou conteúdo de anexo.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from functools import partial
from typing import Protocol
from uuid import UUID

from fastapi import BackgroundTasks

from seplag_ia.core.banco import Banco
from seplag_ia.core.config import Configuracao
from seplag_ia.core.correlacao import correlation_id_atual
from seplag_ia.dominio.processamento import ArmazenamentoProcessamento, PortaSolicitacaoDominio
from seplag_ia.dominio.processamento_memoria import ProcessamentoEmMemoria
from seplag_ia.dominio.processamento_postgres import ProcessamentoPostgres
from seplag_ia.dominio.revisao import ServicoRevisao
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres
from seplag_ia.ia.extracao import Extrator
from seplag_ia.ia.llm import (
    ClienteLLM,
    ConfiguracaoLLM,
    RegistradorExecucao,
    carregar_configuracao_llm,
    registrador_padrao,
)
from seplag_ia.ia.rag import AcervoCompartilhado
from seplag_ia.ia.workflow import (
    CheckpointMemoria,
    CheckpointPostgres,
    Motivo,
    PortaCheckpoint,
    PortaSolicitacao,
    ProcessarSolicitacao,
    ResultadoWorkflow,
    fontes_do_acervo,
)

log = logging.getLogger("seplag_ia.api.processamento")


class ExecutorWorkflow(Protocol):
    """O que o disparo usa do Workflow (``ProcessarSolicitacao`` ou um dublê nos testes)."""

    def executar(self, solicitacao_id: UUID, *, motivo: Motivo = "retomada") -> ResultadoWorkflow:
        """Processa (ou retoma) a solicitação."""
        ...


class DisparoProcessamento:
    """Agenda e executa o Workflow; nunca deixa uma falha dele escapar para a requisição.

    Args:
        fabrica: monta o Workflow na primeira execução (o mesmo objeto é reaproveitado).
        resolver: ``protocolo -> solicitacao_id`` (ou ``None`` se não existir).
    """

    def __init__(
        self, fabrica: Callable[[], ExecutorWorkflow], resolver: Callable[[str], UUID | None]
    ) -> None:
        self._fabrica = fabrica
        self._resolver = resolver
        self._workflow: ExecutorWorkflow | None = None
        self._trava = threading.Lock()

    def agendar(self, tarefas: BackgroundTasks, protocolo: str, motivo: Motivo) -> None:
        """Agenda o processamento para depois da resposta, levando o ``correlation_id`` atual."""
        tarefas.add_task(self.processar_protocolo, protocolo, motivo, correlation_id_atual.get())

    def processar_protocolo(
        self, protocolo: str, motivo: Motivo, correlation_id: str | None = None
    ) -> ResultadoWorkflow | None:
        """Resolve o protocolo e processa. Protocolo inexistente → ``None`` (só log)."""
        token = correlation_id_atual.set(correlation_id) if correlation_id else None
        try:
            solicitacao_id = self._resolver(protocolo)
            if solicitacao_id is None:
                log.warning("processamento_sem_solicitacao", extra={"dados": {"motivo": motivo}})
                return None
            return self.processar(solicitacao_id, motivo)
        finally:
            if token is not None:
                correlation_id_atual.reset(token)

    def processar(self, solicitacao_id: UUID, motivo: Motivo) -> ResultadoWorkflow | None:
        """Executa o Workflow. Falha inesperada → ``None`` e log com o tipo do erro (sem conteúdo)."""
        try:
            resultado = self._obter_workflow().executar(solicitacao_id, motivo=motivo)
        except Exception as erro:  # roda depois da resposta: não há a quem propagar
            log.error(
                "processamento_falhou",
                extra={
                    "dados": {
                        "solicitacao_id": str(solicitacao_id),
                        "motivo": motivo,
                        "erro_tipo": type(erro).__name__,
                    }
                },
            )
            return None
        log.info(
            "processamento_executado",
            extra={
                "dados": {
                    "solicitacao_id": str(solicitacao_id),
                    "motivo": motivo,
                    "execucao_id": resultado.execucao_id,
                    "status": resultado.status,
                    "situacao_final": resultado.situacao_final.value,
                    "erro": resultado.erro,
                }
            },
        )
        return resultado

    def _obter_workflow(self) -> ExecutorWorkflow:
        with self._trava:
            if self._workflow is None:
                self._workflow = self._fabrica()
            return self._workflow


def montar_workflow(
    porta: PortaSolicitacao,
    checkpoint: PortaCheckpoint,
    extrator: Extrator,
    cliente: ClienteLLM,
    acervo: AcervoCompartilhado,
) -> ProcessarSolicitacao:
    """Workflow com LLM e com as fontes do acervo (T1): a minuta sai com citações (#217)."""
    return ProcessarSolicitacao(
        porta,
        extrator,
        checkpoint=checkpoint,
        cliente=cliente,
        buscar_fontes=fontes_do_acervo(lambda: acervo.buscador(cliente)),
    )


def montar_workflow_padrao(
    porta: PortaSolicitacao,
    checkpoint: PortaCheckpoint,
    ambiente: Mapping[str, str] | None = None,
    registrador: RegistradorExecucao | None = None,
    acervo: AcervoCompartilhado | None = None,
) -> ProcessarSolicitacao:
    """Workflow com o extrator e o LLM disponíveis no ambiente (``OPENAI_API_KEY``).

    ``registrador``: destino das chamadas ao LLM, ao OCR e à transcrição (padrão: só o log).
    ``acervo``: índice compartilhado com o chat (padrão: um só deste Workflow). Sem a chave não há
    embeddings, então o Workflow roda sem fontes e sem pendência sai ``encaminhar_humano`` (RN06).
    """
    configuracao = carregar_configuracao_llm(ambiente)
    if configuracao.api_key is None:
        log.warning("workflow_sem_llm", extra={"dados": {"motivo": "OPENAI_API_KEY ausente"}})
        return ProcessarSolicitacao(porta, Extrator(), checkpoint=checkpoint)
    return _workflow_openai(  # pragma: no cover - OpenAI de verdade
        porta,
        checkpoint,
        configuracao,
        registrador or registrador_padrao(None),
        acervo or AcervoCompartilhado(),
    )


def _workflow_openai(  # pragma: no cover - chama a OpenAI de verdade
    porta: PortaSolicitacao,
    checkpoint: PortaCheckpoint,
    configuracao: ConfiguracaoLLM,
    registrador: RegistradorExecucao,
    acervo: AcervoCompartilhado,
) -> ProcessarSolicitacao:
    import openai

    from seplag_ia.ia.extracao import TranscritorOpenAI, VisaoOpenAI
    from seplag_ia.ia.llm import ClienteOpenAI

    assert configuracao.api_key is not None
    sdk = openai.OpenAI(
        api_key=configuracao.api_key.get_secret_value(), timeout=configuracao.timeout_s, max_retries=0
    )
    return montar_workflow(
        porta,
        checkpoint,
        Extrator(
            visao=VisaoOpenAI(sdk, registrador=registrador),
            transcritor=TranscritorOpenAI(sdk, registrador=registrador),
        ),
        ClienteOpenAI(configuracao, registrador=registrador, cliente_sdk=sdk),
        acervo,
    )


FabricaWorkflow = Callable[[PortaSolicitacao, PortaCheckpoint], ExecutorWorkflow]


def preparar_processamento(
    config: Configuracao,
    solicitacoes: ServicoSolicitacoes | None,
    revisao: ServicoRevisao | None,
    processamento: DisparoProcessamento | None = None,
    fabrica: FabricaWorkflow | None = None,
    acervo: AcervoCompartilhado | None = None,
) -> DisparoProcessamento | None:
    """Disparo que a API vai usar: o injetado; senão, montado sobre a persistência das solicitações.

    Sem solicitações ou sem revisão (ambiente publicado inseguro, 503) → ``None``: nada é disparado.
    ``fabrica``: monta o Workflow (padrão: :func:`montar_workflow_padrao`, com as chamadas ao LLM
    auditadas no mesmo banco das solicitações e com as fontes do ``acervo``).
    """
    del config  # a decisão de segurança já foi tomada em ``preparar_solicitacoes``
    if processamento is not None:
        return processamento
    if solicitacoes is None or revisao is None:
        return None
    repositorio = solicitacoes.repositorio
    armazenamento: ArmazenamentoProcessamento
    checkpoint: PortaCheckpoint
    banco: Banco | None = None
    if isinstance(repositorio, PersistenciaSolicitacoesPostgres):
        banco = repositorio.banco
        armazenamento = ProcessamentoPostgres(banco)
        checkpoint = CheckpointPostgres(banco, repositorio.cifrador)
    elif isinstance(repositorio, PersistenciaSolicitacoesEmMemoria):
        armazenamento = ProcessamentoEmMemoria(repositorio)
        checkpoint = CheckpointMemoria(solicitacoes.cifrador)
    else:
        return None
    porta = PortaSolicitacaoDominio(revisao, armazenamento)
    montar = fabrica or partial(montar_workflow_padrao, registrador=registrador_padrao(banco), acervo=acervo)

    def resolver(protocolo: str) -> UUID | None:
        registro = repositorio.obter_por_protocolo(protocolo)
        return registro.id if registro is not None else None

    return DisparoProcessamento(lambda: montar(porta, checkpoint), resolver)
