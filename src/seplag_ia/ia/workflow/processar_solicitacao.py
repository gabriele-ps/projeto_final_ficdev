"""Workflow ``ProcessarSolicitacao`` no Agno (RF11, RF12; ADR-003).

Etapas determinísticas (o LLM só classifica, extrai e redige, dentro das ferramentas):

1. ``extrair``: T4/T5 em cada anexo (#56). Falha de um anexo não derruba: vira ``DOC_ILEGIVEL``.
2. ``gerar_dicionario``: T1 (fontes) + classificação, campos, pendências e minuta (#58).
3. ``encaminhar``: pede ao domínio ``em_processamento → aguardando_revisao``.

**Checkpoint e retomada:** cada etapa grava o resultado no ``session_state`` do Agno Workflow,
persistido no ``db`` (``PostgresDb`` em produção, ``InMemoryDb`` nos testes), com
``session_id = processar-<solicitacao_id>``. Uma nova execução (job diário ou reprocessamento)
pula o que já foi feito: etapas e anexos não são refeitos (idempotência, RN05).

**Falhas:** o Agno engole a exceção de uma etapa e segue. Por isso as etapas daqui não levantam:
registram ``erro`` no estado, e as seguintes param. Erro transitório (``FALHA_EXTERNA``,
``TEMPO_ESGOTADO``, ``ErroLLM``) tem novas tentativas com backoff exponencial. No fim, com erro,
o Workflow pede ``em_processamento → erro_processamento``. A transição é sempre do domínio.

**Limites:** prazo total da execução (padrão 240 s; a função da Vercel morre aos 300 s) e
número máximo de chamadas de ferramenta. Estourou → para com o erro ``limite`` e retoma depois.

**Auditoria:** uma linha de ``audit.execucao_agente`` por execução, com etapas, tentativas,
latência e custo, sem conteúdo (RF12).
"""

from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from agno.db.base import BaseDb
from agno.db.in_memory import InMemoryDb
from agno.workflow import Step, StepInput, StepOutput, Workflow

from seplag_ia.dominio.contratos import DicionarioResposta, SituacaoSolicitacao
from seplag_ia.ia.extracao import CodigoErroExtracao, ErroExtracao, Extrator, ParteExtraida, TextoExtraido
from seplag_ia.ia.extracao.modelos import TipoArquivo
from seplag_ia.ia.llm.registro import RegistroExecucao
from seplag_ia.ia.llm.tipos import ClienteLLM, ErroLLM
from seplag_ia.ia.solicitacao import EntradaDicionario, gerar_dicionario
from seplag_ia.ia.workflow.portas import BuscarFontes, DadosSolicitacao, PortaSolicitacao, sem_fontes

LOGGER = logging.getLogger("seplag_ia.ia.workflow")

NOME = "processar_solicitacao"
ETAPAS = ("extrair", "gerar_dicionario", "encaminhar")
TRANSITORIOS = frozenset({CodigoErroExtracao.FALHA_EXTERNA, CodigoErroExtracao.TEMPO_ESGOTADO})


class _Limite(Exception):
    """Prazo total ou número de chamadas esgotado (interno)."""


class _FalhaTransitoria(Exception):
    """Falha que merece nova tentativa (interno)."""


@dataclass(frozen=True)
class ResultadoWorkflow:
    """Resumo de uma execução. ``status``: ``concluida``, ``erro``, ``interrompida`` ou ``ignorada``."""

    execucao_id: str
    status: str
    situacao_final: SituacaoSolicitacao
    etapas: tuple[dict[str, Any], ...]
    erro: str | None = None
    dicionario: DicionarioResposta | None = None


class ProcessarSolicitacao:
    """Orquestra as etapas com checkpoint no Agno.

    Args:
        porta: acesso ao Núcleo (dados, anexos, dicionário, transições, auditoria).
        extrator: T4/T5 (#56).
        cliente: LLM da classificação e da minuta (``None`` = só regras determinísticas).
        buscar_fontes: T1 do RAG (#53); padrão: sem fontes.
        db: banco do Agno para o ``session_state`` (padrão ``InMemoryDb``; produção: ``PostgresDb``).
        tentativas_extras: novas tentativas em falha transitória (padrão 2, RF12).
        backoff_base_s: espera da 1ª nova tentativa; dobra a cada uma (0,5 s, 1 s...).
        prazo_total_s: teto de tempo da execução (padrão 240 s).
        max_chamadas: teto de chamadas de ferramenta por execução (padrão 20).
        dormir / relogio: injetáveis nos testes.
    """

    def __init__(
        self,
        porta: PortaSolicitacao,
        extrator: Extrator,
        *,
        cliente: ClienteLLM | None = None,
        buscar_fontes: BuscarFontes = sem_fontes,
        db: BaseDb | None = None,
        tentativas_extras: int = 2,
        backoff_base_s: float = 0.5,
        prazo_total_s: float = 240.0,
        max_chamadas: int = 20,
        dormir: Callable[[float], None] = time.sleep,
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        self._porta = porta
        self._extrator = extrator
        self._cliente = cliente
        self._buscar_fontes = buscar_fontes
        self._db = db if db is not None else InMemoryDb()
        self._tentativas_extras = tentativas_extras
        self._backoff = backoff_base_s
        self._prazo_total_s = prazo_total_s
        self._max_chamadas = max_chamadas
        self._dormir = dormir
        self._relogio = relogio

    # ------------------------------------------------------------------ entrada

    def executar(self, solicitacao_id: UUID) -> ResultadoWorkflow:
        """Processa (ou retoma) a solicitação. Nunca levanta por falha de etapa."""
        execucao_id = str(uuid.uuid4())
        inicio = self._relogio()
        dados = self._porta.carregar(solicitacao_id)
        if dados.situacao not in (SituacaoSolicitacao.RECEBIDA, SituacaoSolicitacao.EM_PROCESSAMENTO):
            return ResultadoWorkflow(execucao_id, "ignorada", dados.situacao, ())
        if dados.situacao is SituacaoSolicitacao.RECEBIDA:
            self._porta.transicionar(
                solicitacao_id,
                SituacaoSolicitacao.RECEBIDA,
                SituacaoSolicitacao.EM_PROCESSAMENTO,
                "início do processamento automático",
            )

        ctx = _Contexto(self, dados, execucao_id, inicio)
        workflow = Workflow(
            name=NOME,
            db=self._db,
            session_id=f"processar-{solicitacao_id}",
            steps=[
                Step(name="extrair", executor=ctx.etapa_extrair, max_retries=0),
                Step(name="gerar_dicionario", executor=ctx.etapa_gerar, max_retries=0),
                Step(name="encaminhar", executor=ctx.etapa_encaminhar, max_retries=0),
            ],
            telemetry=False,
        )
        workflow.run(input=str(solicitacao_id))
        estado = workflow.get_session_state() or {}
        erro = estado.get("erro")
        status, situacao = "concluida", SituacaoSolicitacao.AGUARDANDO_REVISAO
        if erro == "limite":
            status, situacao = "interrompida", SituacaoSolicitacao.EM_PROCESSAMENTO
            self._limpar_erro(workflow)
        elif erro:
            status, situacao = "erro", SituacaoSolicitacao.ERRO_PROCESSAMENTO
            self._porta.transicionar(
                solicitacao_id,
                SituacaoSolicitacao.EM_PROCESSAMENTO,
                SituacaoSolicitacao.ERRO_PROCESSAMENTO,
                f"falha no processamento automático: {erro}",
            )
        dicionario = (
            DicionarioResposta.model_validate(estado["dicionario"]) if estado.get("dicionario") else None
        )
        self._auditar(execucao_id, dados, status, erro, ctx, inicio)
        return ResultadoWorkflow(execucao_id, status, situacao, tuple(ctx.etapas), erro, dicionario)

    # ------------------------------------------------------------------ apoio

    @staticmethod
    def _limpar_erro(workflow: Workflow) -> None:
        """``limite`` não é falha definitiva: a próxima execução retoma do checkpoint."""
        # update_session_state mescla as chaves: zerar o valor (pop não removeria).
        workflow.update_session_state({"erro": None})

    def _auditar(
        self,
        execucao_id: str,
        dados: DadosSolicitacao,
        status: str,
        erro: str | None,
        ctx: _Contexto,
        inicio: float,
    ) -> None:
        custos = [r.custo_usd for r in ctx.registros]
        execucao = {
            "id": execucao_id,
            "alvo": "solicitacao",
            "alvo_id": str(dados.solicitacao_id),
            "status": status,
            "passos": ctx.etapas,
            "chamadas_ferramenta": ctx.chamadas,
            "chamadas_llm": len(ctx.registros),
            "custo_usd": None if any(c is None for c in custos) else round(sum(c or 0 for c in custos), 8),
            "erro": erro,
            "latencia_ms": int((self._relogio() - inicio) * 1000),
        }
        try:
            self._porta.registrar_execucao(execucao)
        except Exception as falha:  # auditoria falhar não derruba o processamento
            LOGGER.warning("falha_auditoria_workflow", extra={"dados": {"erro_tipo": type(falha).__name__}})


class _Contexto:
    """Estado de uma execução: etapas do Agno, contadores e tentativas."""

    def __init__(
        self, wf: ProcessarSolicitacao, dados: DadosSolicitacao, execucao_id: str, inicio: float
    ) -> None:
        self.wf = wf
        self.dados = dados
        self.execucao_id = execucao_id
        self.inicio = inicio
        self.chamadas = 0
        self.etapas: list[dict[str, Any]] = []
        self.registros: list[RegistroExecucao] = []

    # ---------------------------------------------------------------- utilidades

    def _verificar_limites(self) -> None:
        if self.wf._relogio() - self.inicio > self.wf._prazo_total_s:
            raise _Limite("prazo")
        if self.chamadas >= self.wf._max_chamadas:
            raise _Limite("chamadas")

    def _com_tentativas[R](self, chamada: Callable[[], R]) -> tuple[R, int]:
        """Executa com nova tentativa e backoff exponencial em falha transitória."""
        tentativa = 0
        while True:
            self._verificar_limites()
            self.chamadas += 1
            tentativa += 1
            try:
                return chamada(), tentativa
            except _FalhaTransitoria:
                if tentativa > self.wf._tentativas_extras:
                    raise
                self.wf._dormir(self.wf._backoff * 2 ** (tentativa - 1))

    def _etapa(self, nome: str, run_context: Any, corpo: Callable[[dict[str, Any]], None]) -> StepOutput:
        estado: dict[str, Any] = run_context.session_state
        feitas: dict[str, Any] = estado.setdefault("etapas_concluidas", {})
        if estado.get("erro"):
            self.etapas.append({"etapa": nome, "status": "pulada"})
            return StepOutput(content="pulada")
        if nome in feitas:
            self.etapas.append({"etapa": nome, "status": "checkpoint"})
            return StepOutput(content="checkpoint")
        inicio = self.wf._relogio()
        status = "concluida"
        try:
            corpo(estado)
            feitas[nome] = self.execucao_id
        except _Limite:
            estado["erro"] = "limite"
            status = "interrompida"
        except _FalhaTransitoria:
            estado["erro"] = f"{nome}.falha_externa"
            status = "erro"
        except Exception as erro:  # a etapa nunca derruba o Workflow (o Agno engoliria)
            estado["erro"] = f"{nome}.{type(erro).__name__}"
            status = "erro"
        self.etapas.append(
            {"etapa": nome, "status": status, "latencia_ms": int((self.wf._relogio() - inicio) * 1000)}
        )
        return StepOutput(content=status)

    # ---------------------------------------------------------------- etapas

    def etapa_extrair(self, step_input: StepInput, run_context: Any) -> StepOutput:
        return self._etapa("extrair", run_context, self._extrair)

    def etapa_gerar(self, step_input: StepInput, run_context: Any) -> StepOutput:
        return self._etapa("gerar_dicionario", run_context, self._gerar)

    def etapa_encaminhar(self, step_input: StepInput, run_context: Any) -> StepOutput:
        return self._etapa("encaminhar", run_context, self._encaminhar)

    def _extrair(self, estado: dict[str, Any]) -> None:
        extraidos: dict[str, Any] = estado.setdefault("extraidos", {})
        com_erro: list[str] = estado.setdefault("anexos_com_erro", [])
        for anexo in self.dados.anexos:
            chave = str(anexo.anexo_id)
            if chave in extraidos or chave in com_erro:
                continue  # checkpoint por anexo
            conteudo = self.wf._porta.conteudo_anexo(self.dados.solicitacao_id, anexo.anexo_id)
            try:
                if conteudo is None:
                    raise ErroExtracao(CodigoErroExtracao.ARQUIVO_INVALIDO, "anexo não encontrado")
                texto, _ = self._com_tentativas(
                    lambda a=anexo, c=conteudo: self._extrair_um(a.anexo_id, c, a)
                )
            except ErroExtracao:
                com_erro.append(chave)
                self.wf._porta.marcar_extracao(anexo.anexo_id, "erro")
                continue
            except _FalhaTransitoria:
                com_erro.append(chave)
                self.wf._porta.marcar_extracao(anexo.anexo_id, "erro")
                continue
            extraidos[chave] = texto.model_dump(mode="json")
            self.wf._porta.marcar_extracao(anexo.anexo_id, "concluida")

    def _extrair_um(self, anexo_id: UUID, conteudo: bytes, anexo: Any) -> TextoExtraido:
        try:
            if anexo.tipo.startswith("audio/"):
                t = self.wf._extrator.transcrever_audio(anexo_id, conteudo, anexo.tipo, anexo.nome_arquivo)
                partes = (ParteExtraida(texto=t.texto),) if t.texto else ()
                return TextoExtraido(
                    anexo_id=anexo_id,
                    sha256=t.sha256,
                    tipo=TipoArquivo(anexo.tipo.split(";")[0].strip()),
                    extrator="stt@1",
                    partes=partes,
                    total_caracteres=len(t.texto),
                )
            return self.wf._extrator.extrair_arquivo(anexo_id, conteudo, anexo.tipo)
        except ErroExtracao as erro:
            if erro.codigo in TRANSITORIOS:
                raise _FalhaTransitoria(erro.codigo.value) from None
            raise

    def _gerar(self, estado: dict[str, Any]) -> None:
        dados = self.dados
        extraidos = [TextoExtraido.model_validate(v) for v in estado.get("extraidos", {}).values()]

        def buscar() -> Any:
            try:
                return list(self.wf._buscar_fontes(dados.servico, dados.descricao))
            except ErroLLM as erro:
                raise _FalhaTransitoria(erro.tipo) from None

        fontes, _ = self._com_tentativas(buscar)
        self._verificar_limites()
        self.chamadas += 1
        resultado = gerar_dicionario(
            EntradaDicionario(
                protocolo=dados.protocolo,
                servico=dados.servico,
                descricao=dados.descricao,
                execucao_id=self.execucao_id,
                campos_formulario=dados.campos,
                extraidos=extraidos,
                anexos_com_erro=estado.get("anexos_com_erro", []),
                fontes=fontes,
                campos_obrigatorios=dados.campos_obrigatorios,
            ),
            self.wf._cliente,
        )
        self.registros.extend(resultado.registros)
        self.wf._porta.salvar_dicionario(dados.solicitacao_id, resultado.dicionario)
        estado["dicionario"] = resultado.dicionario.model_dump(mode="json")

    def _encaminhar(self, estado: dict[str, Any]) -> None:
        self.wf._porta.transicionar(
            self.dados.solicitacao_id,
            SituacaoSolicitacao.EM_PROCESSAMENTO,
            SituacaoSolicitacao.AGUARDANDO_REVISAO,
            "dicionário e minuta gerados; aguardando revisão humana",
        )
