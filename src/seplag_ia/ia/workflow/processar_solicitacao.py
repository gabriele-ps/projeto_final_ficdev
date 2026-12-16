"""Workflow ``ProcessarSolicitacao`` no Agno (RF11, RF12; ADR-003; docs/ia/ferramentas.md §8).

Etapas determinísticas (o LLM só classifica, extrai e redige, dentro das ferramentas):

1. ``extrair``: T4/T5 em cada anexo (#56). Falha de um anexo não derruba: vira ``DOC_ILEGIVEL``.
2. ``gerar_dicionario``: T1 (fontes) + classificação, campos, pendências e minuta (#58).
3. ``encaminhar``: pede ao domínio ``em_processamento → aguardando_revisao``.

**Uma execução por solicitação:** antes de tudo, a execução pega a trava (``processando_ate``,
#148). Se outra execução está com ela, devolve ``em_andamento_por_outro`` sem fazer nada. A
trava é liberada no fim, aconteça o que acontecer, e vence sozinha se a execução morrer.

**Checkpoint, rodadas e retomada:** o resultado de cada etapa vai cifrado para
``app.processamento_etapa`` pela :class:`PortaCheckpoint` (nunca para o ``session_state`` do
Agno, que aqui é só da execução). Cada volta a ``em_processamento`` abre uma **rodada** nova:

* ``complementacao``, ``reprocessamento`` e ``retentativa`` abrem rodada nova, e tudo é refeito
  com os dados atuais, menos a extração de anexos já lidos (mesmo sha256: sem novo OCR);
* ``criacao`` e ``retomada`` continuam a última rodada: etapa ``concluida`` com a mesma chave de
  entrada é reaproveitada; etapa com ``erro`` **sempre** é refeita;
* se a última rodada já encaminhou e a solicitação voltou a ``em_processamento``, abre-se rodada
  nova mesmo com ``retomada``: o Workflow nunca fica parado num checkpoint antigo.

Além disso, a chave de entrada (sha256 da entrada da etapa) muda quando os dados mudam, e a etapa
é refeita mesmo dentro da rodada.

**Falhas:** o Agno engole a exceção de uma etapa e segue. Por isso as etapas daqui não levantam:
registram ``erro`` no estado da execução, e as seguintes param. Erro transitório
(``FALHA_EXTERNA``, ``TEMPO_ESGOTADO``, ``ErroLLM``) tem novas tentativas com backoff. No fim,
com erro, o Workflow pede ``em_processamento → erro_processamento``. A transição é do domínio.

**Limites:** prazo total da execução (padrão 240 s; a função da Vercel morre aos 300 s) e
número máximo de chamadas de ferramenta. Estourou → para sem erro (``interrompida``) e retoma.

**Auditoria:** uma linha de ``audit.execucao_agente`` por execução (:class:`ExecucaoAgente`,
coluna a coluna), aberta no início como ``em_andamento`` e fechada no fim: assim cada chamada ao
LLM em ``audit.chamada_llm`` aponta para ela (#218). Cada ferramenta acionada (``extrair_arquivo``
ou ``transcrever_audio`` por anexo e por tentativa, ``buscar_acervo``, ``gerar_dicionario`` e
``encaminhar_revisao``) vira uma linha de ``audit.chamada_ferramenta`` com status, tentativa e
latência, só com metadados (#280). Etapa reaproveitada do checkpoint não chama ferramenta e não
gera linha. Os detalhes por etapa também vão para o log estruturado, sem conteúdo (RF12).
"""

from __future__ import annotations

import hashlib
import logging
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from agno.db.in_memory import InMemoryDb
from agno.workflow import Step, StepInput, StepOutput, Workflow

from seplag_ia.dominio.contratos import DicionarioResposta, SituacaoSolicitacao
from seplag_ia.ia.extracao import CodigoErroExtracao, ErroExtracao, Extrator, ParteExtraida, TextoExtraido
from seplag_ia.ia.extracao.modelos import TipoArquivo
from seplag_ia.ia.ferramentas.auditoria import (
    RegistradorFerramentas,
    RegistradorFerramentasLog,
    auditando_ferramentas,
    chamar_auditada,
)
from seplag_ia.ia.llm.registro import RegistroExecucao, na_execucao
from seplag_ia.ia.llm.tipos import ClienteLLM, ErroLLM
from seplag_ia.ia.solicitacao import EntradaDicionario, gerar_dicionario
from seplag_ia.ia.workflow.checkpoint import SEM_ITEM, EtapaGravada, PortaCheckpoint, chave_entrada
from seplag_ia.ia.workflow.fontes import montar_consulta
from seplag_ia.ia.workflow.portas import (
    AnexoParaProcessar,
    BuscarFontes,
    DadosSolicitacao,
    ExecucaoAgente,
    PortaSolicitacao,
    codigo_erro_execucao,
    sem_fontes,
)

LOGGER = logging.getLogger("seplag_ia.ia.workflow")

NOME = "processar_solicitacao"
ETAPAS = ("extrair", "gerar_dicionario", "encaminhar")
TRANSITORIOS = frozenset({CodigoErroExtracao.FALHA_EXTERNA, CodigoErroExtracao.TEMPO_ESGOTADO})
Motivo = Literal["criacao", "complementacao", "reprocessamento", "retentativa", "retomada"]
MOTIVOS_NOVA_RODADA = frozenset({"complementacao", "reprocessamento", "retentativa"})
MARGEM_TRAVA_S = 60.0
ETAPAS_MANTIDAS_ENTRE_RODADAS = ("extrair",)


class _Limite(Exception):
    """Prazo total ou número de chamadas esgotado (interno)."""


class _FalhaTransitoria(Exception):
    """Falha que merece nova tentativa (interno). ``tipo``: o código, para a auditoria."""

    @property
    def tipo(self) -> str:
        return str(self.args[0]) if self.args else "FALHA_EXTERNA"


@dataclass(frozen=True)
class ResultadoWorkflow:
    """Resumo de uma execução.

    ``status``: ``concluida``, ``erro``, ``interrompida``, ``ignorada`` (situação fora do
    processamento) ou ``em_andamento_por_outro`` (outra execução está com a trava).
    """

    execucao_id: str
    status: str
    situacao_final: SituacaoSolicitacao
    etapas: tuple[dict[str, Any], ...]
    erro: str | None = None
    dicionario: DicionarioResposta | None = None
    rodada: int = 0


class ProcessarSolicitacao:
    """Orquestra as etapas com trava e checkpoint.

    Args:
        porta: acesso ao Núcleo (dados, anexos, dicionário, transições, auditoria).
        extrator: T4/T5 (#56).
        checkpoint: trava e checkpoint cifrado (``CheckpointPostgres`` em produção;
            ``CheckpointMemoria`` nos testes e na demo local).
        cliente: LLM da classificação e da minuta (``None`` = só regras determinísticas).
        buscar_fontes: T1 do RAG (#53); padrão: sem fontes.
        tentativas_extras: novas tentativas em falha transitória (padrão 2, RF12).
        backoff_base_s: espera da 1ª nova tentativa; dobra a cada uma (0,5 s, 1 s...).
        prazo_total_s: teto de tempo da execução (padrão 240 s). A trava dura isso + 60 s.
        max_chamadas: teto de chamadas de ferramenta por execução (padrão 20).
        ferramentas: destino das ferramentas acionadas (``audit.chamada_ferramenta``, #280);
            padrão: só o log.
        dormir / relogio / agora: injetáveis nos testes.
    """

    def __init__(
        self,
        porta: PortaSolicitacao,
        extrator: Extrator,
        *,
        checkpoint: PortaCheckpoint,
        cliente: ClienteLLM | None = None,
        buscar_fontes: BuscarFontes = sem_fontes,
        tentativas_extras: int = 2,
        backoff_base_s: float = 0.5,
        prazo_total_s: float = 240.0,
        max_chamadas: int = 20,
        ferramentas: RegistradorFerramentas | None = None,
        dormir: Callable[[float], None] = time.sleep,
        relogio: Callable[[], float] = time.monotonic,
        agora: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._porta = porta
        self._extrator = extrator
        self._checkpoint = checkpoint
        self._cliente = cliente
        self._buscar_fontes = buscar_fontes
        self._tentativas_extras = tentativas_extras
        self._backoff = backoff_base_s
        self._prazo_total_s = prazo_total_s
        self._max_chamadas = max_chamadas
        self._ferramentas = ferramentas or RegistradorFerramentasLog()
        self._dormir = dormir
        self._relogio = relogio
        self._agora = agora

    # ------------------------------------------------------------------ entrada

    def executar(self, solicitacao_id: UUID, *, motivo: Motivo = "retomada") -> ResultadoWorkflow:
        """Processa (ou retoma) a solicitação. Nunca levanta por falha de etapa.

        Args:
            solicitacao_id: a solicitação.
            motivo: por que o Workflow foi disparado (docs/ia/ferramentas.md §8.2). ``complementacao``,
                ``reprocessamento`` e ``retentativa`` abrem rodada nova.
        """
        execucao_id = uuid.uuid4()
        if not self._checkpoint.pegar_trava(
            solicitacao_id, execucao_id, self._prazo_total_s + MARGEM_TRAVA_S
        ):
            situacao = self._porta.carregar(solicitacao_id).situacao
            return ResultadoWorkflow(str(execucao_id), "em_andamento_por_outro", situacao, ())
        try:
            return self._executar(solicitacao_id, execucao_id, motivo)
        finally:
            try:
                self._checkpoint.liberar_trava(solicitacao_id, execucao_id)
            except Exception as falha:  # a trava vence sozinha; não esconder o resultado
                LOGGER.warning("falha_liberar_trava", extra={"dados": {"erro_tipo": type(falha).__name__}})

    def _executar(self, solicitacao_id: UUID, execucao_id: UUID, motivo: Motivo) -> ResultadoWorkflow:
        inicio = self._relogio()
        iniciado_em = self._agora()
        dados = self._porta.carregar(solicitacao_id)
        if dados.situacao not in (SituacaoSolicitacao.RECEBIDA, SituacaoSolicitacao.EM_PROCESSAMENTO):
            return ResultadoWorkflow(str(execucao_id), "ignorada", dados.situacao, ())
        if dados.situacao is SituacaoSolicitacao.RECEBIDA:
            self._porta.transicionar(
                solicitacao_id,
                SituacaoSolicitacao.RECEBIDA,
                SituacaoSolicitacao.EM_PROCESSAMENTO,
                "início do processamento automático",
            )
        rodada = self._rodada(solicitacao_id, motivo)

        ctx = _Contexto(self, dados, execucao_id, inicio, rodada)
        workflow = Workflow(
            name=NOME,
            db=InMemoryDb(),  # só desta execução: o que persiste vai pela PortaCheckpoint, cifrado
            session_id=f"processar-{solicitacao_id}-{execucao_id}",
            steps=[
                Step(name="extrair", executor=ctx.etapa_extrair, max_retries=0),
                Step(name="gerar_dicionario", executor=ctx.etapa_gerar, max_retries=0),
                Step(name="encaminhar", executor=ctx.etapa_encaminhar, max_retries=0),
            ],
            telemetry=False,
        )
        # A linha nasce antes das chamadas ao LLM: ``audit.chamada_llm`` aponta para ela (#218).
        self._registrar_execucao(
            ExecucaoAgente(
                id=execucao_id,
                alvo=NOME,
                alvo_id=solicitacao_id,
                status="em_andamento",
                passos=0,
                custo_usd=None,
                erro=None,
                iniciado_em=iniciado_em,
                concluido_em=None,
            )
        )
        with na_execucao(execucao_id) as em_curso, auditando_ferramentas(self._ferramentas):
            try:
                workflow.run(input=str(solicitacao_id))
            except Exception as falha:  # o Agno quebrou fora das etapas: a linha não fica aberta
                codigo, custo_usd = f"workflow.{type(falha).__name__}", em_curso.custo_usd(ctx.registros)
                self._auditar(execucao_id, dados, "erro", codigo, ctx, inicio, iniciado_em, motivo, custo_usd)
                raise
        erro = (workflow.get_session_state() or {}).get("erro")
        status, situacao = "concluida", SituacaoSolicitacao.AGUARDANDO_REVISAO
        if erro == "limite":
            status, situacao = "interrompida", SituacaoSolicitacao.EM_PROCESSAMENTO
        elif erro:
            status, situacao = "erro", SituacaoSolicitacao.ERRO_PROCESSAMENTO
            try:
                self._porta.transicionar(
                    solicitacao_id,
                    SituacaoSolicitacao.EM_PROCESSAMENTO,
                    SituacaoSolicitacao.ERRO_PROCESSAMENTO,
                    f"falha no processamento automático: {erro}",
                )
            except Exception as falha:  # o domínio recusou: a situação mudou por outro caminho
                situacao = SituacaoSolicitacao.EM_PROCESSAMENTO
                LOGGER.warning(
                    "transicao_erro_recusada", extra={"dados": {"erro_tipo": type(falha).__name__}}
                )
        else:
            self._apagar_saidas_da_rodada(solicitacao_id, rodada)
        custo_usd = em_curso.custo_usd(ctx.registros)
        self._auditar(execucao_id, dados, status, erro, ctx, inicio, iniciado_em, motivo, custo_usd)
        return ResultadoWorkflow(
            str(execucao_id), status, situacao, tuple(ctx.etapas), erro, ctx.dicionario, rodada
        )

    # ------------------------------------------------------------------ apoio

    def _rodada(self, solicitacao_id: UUID, motivo: Motivo) -> int:
        """Rodada desta execução (veja o docstring do módulo)."""
        ultima = self._checkpoint.ultima_rodada(solicitacao_id)
        if ultima == 0 or motivo in MOTIVOS_NOVA_RODADA:
            return ultima + 1
        encaminhada = self._checkpoint.ler(solicitacao_id, ultima, "encaminhar", SEM_ITEM)
        if encaminhada is not None and encaminhada.status == "concluida":
            return ultima + 1  # voltou a em_processamento depois de encaminhar: é outra volta
        return ultima

    def _apagar_saidas_da_rodada(self, solicitacao_id: UUID, rodada: int) -> None:
        """Rodada encerrada: só a extração fica guardada, para a próxima rodada (RNF-LGPD-06)."""
        try:
            self._checkpoint.apagar_saidas(solicitacao_id, rodada, manter=ETAPAS_MANTIDAS_ENTRE_RODADAS)
        except Exception as falha:  # o banco apaga tudo na situação final de qualquer forma
            LOGGER.warning("falha_apagar_saidas", extra={"dados": {"erro_tipo": type(falha).__name__}})

    def _auditar(
        self,
        execucao_id: UUID,
        dados: DadosSolicitacao,
        status: str,
        erro: str | None,
        ctx: _Contexto,
        inicio: float,
        iniciado_em: datetime,
        motivo: Motivo,
        custo_usd: float | None,
    ) -> None:
        latencia_ms = int((self._relogio() - inicio) * 1000)
        LOGGER.info(
            "execucao_workflow",
            extra={
                "dados": {
                    "execucao_id": str(execucao_id),
                    "motivo": motivo,
                    "rodada": ctx.rodada,
                    "status": status,
                    "etapas": ctx.etapas,
                    "chamadas_ferramenta": ctx.chamadas,
                    "chamadas_llm": len(ctx.registros),
                    "latencia_ms": latencia_ms,
                }
            },
        )
        self._registrar_execucao(
            ExecucaoAgente(
                id=execucao_id,
                alvo=NOME,
                alvo_id=dados.solicitacao_id,
                status=status,
                passos=sum(1 for e in ctx.etapas if e["status"] not in ("reaproveitada", "pulada")),
                custo_usd=custo_usd,
                erro=codigo_erro_execucao(erro) if erro else None,
                iniciado_em=iniciado_em,
                concluido_em=self._agora(),
            )
        )

    def _registrar_execucao(self, execucao: ExecucaoAgente) -> None:
        try:
            self._porta.registrar_execucao(execucao)
        except Exception as falha:  # auditoria falhar não derruba o processamento
            LOGGER.warning("falha_auditoria_workflow", extra={"dados": {"erro_tipo": type(falha).__name__}})


def _resumo_extracao(texto: TextoExtraido) -> dict[str, Any]:
    """Metadados de T4/T5 para a auditoria: contagens, nunca o texto extraído."""
    return {"partes": len(texto.partes), "caracteres": texto.total_caracteres}


def _resumo_fontes(fontes: Any) -> dict[str, Any]:
    """Metadados de T1 para a auditoria: quantas fontes e de quais documentos (nunca o trecho)."""
    return {"fontes": len(fontes), "documentos": [*dict.fromkeys(f.documento_id for f in fontes)]}


def _resumo_dicionario(dicionario: DicionarioResposta, chamadas_llm: int) -> dict[str, Any]:
    """Metadados do dicionário para a auditoria: códigos e contagens, nunca a minuta nem os valores."""
    return {
        "resultado_proposto": dicionario.resultado_proposto.value,
        "campos_extraidos": sorted(dicionario.dados_extraidos),
        "pendencias": [p.codigo.value for p in dicionario.pendencias],
        "alertas": list(dicionario.alertas),
        "fontes": len(dicionario.fontes),
        "chamadas_llm": chamadas_llm,
    }


def _reaproveitavel(gravada: EtapaGravada | None, chave: str) -> bool:
    return (
        gravada is not None
        and gravada.status == "concluida"
        and gravada.chave_entrada == chave
        and gravada.saida is not None
    )


class _Contexto:
    """Estado de uma execução: etapas do Agno, contadores, tentativas e checkpoint."""

    def __init__(
        self, wf: ProcessarSolicitacao, dados: DadosSolicitacao, execucao_id: UUID, inicio: float, rodada: int
    ) -> None:
        self.wf = wf
        self.dados = dados
        self.execucao_id = execucao_id
        self.inicio = inicio
        self.rodada = rodada
        self.chamadas = 0
        self.etapas: list[dict[str, Any]] = []
        self.registros: list[RegistroExecucao] = []
        self.extraidos: dict[str, Any] = {}
        self.anexos_com_erro: list[str] = []
        self.dicionario: DicionarioResposta | None = None

    @property
    def _ck(self) -> PortaCheckpoint:
        return self.wf._checkpoint

    # ---------------------------------------------------------------- utilidades

    def _verificar_limites(self) -> None:
        if self.wf._relogio() - self.inicio > self.wf._prazo_total_s:
            raise _Limite("prazo")
        if self.chamadas >= self.wf._max_chamadas:
            raise _Limite("chamadas")

    def _entrada(self, etapa: str, **metadados: Any) -> dict[str, Any]:
        """``entrada`` de ``audit.chamada_ferramenta``: etapa, rodada e metadados (nunca conteúdo)."""
        return {"etapa": etapa, "rodada": self.rodada, **metadados}

    def _com_tentativas[R](
        self,
        chamada: Callable[[], R],
        ferramenta: str,
        entrada: Mapping[str, Any],
        resumir: Callable[[R], Mapping[str, Any]] | None = None,
    ) -> tuple[R, int]:
        """Executa com nova tentativa e backoff exponencial em falha transitória.

        Cada tentativa é uma chamada de ferramenta: conta no limite e vira uma linha da auditoria.
        """
        tentativa = 0
        while True:
            self._verificar_limites()
            self.chamadas += 1
            tentativa += 1
            try:
                resultado = chamar_auditada(
                    ferramenta,
                    chamada,
                    entrada=entrada,
                    resumir=resumir,
                    tentativa=tentativa,
                )
                return resultado, tentativa
            except _FalhaTransitoria:
                if tentativa > self.wf._tentativas_extras:
                    raise
                self.wf._dormir(self.wf._backoff * 2 ** (tentativa - 1))

    def _gravar(
        self,
        etapa: str,
        item: str,
        chave: str,
        saida: Mapping[str, Any] | None,
        erro_codigo: str | None = None,
    ) -> None:
        self._ck.gravar(
            self.dados.solicitacao_id,
            self.rodada,
            etapa,
            item,
            chave,
            "erro" if erro_codigo else "concluida",
            saida,
            erro_codigo,
            self.execucao_id,
        )

    def _gravar_erro(self, etapa: str, item: str, chave: str, codigo: str) -> None:
        try:
            self._gravar(etapa, item, chave, None, codigo)
        except Exception as falha:  # o erro já vai para a execução; o registro é complemento
            LOGGER.warning("falha_gravar_checkpoint", extra={"dados": {"erro_tipo": type(falha).__name__}})

    def _etapa(self, nome: str, run_context: Any, corpo: Callable[[], str]) -> StepOutput:
        """Roda ``corpo`` (que devolve ``concluida`` ou ``reaproveitada``) sem nunca levantar."""
        estado: dict[str, Any] = run_context.session_state
        if estado.get("erro"):
            self.etapas.append({"etapa": nome, "status": "pulada"})
            return StepOutput(content="pulada")
        inicio = self.wf._relogio()
        try:
            status = corpo()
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

    def _unica(self, etapa: str, chave: str, calcular: Callable[[], Mapping[str, Any]]) -> tuple[Any, str]:
        """Etapa sem item: reaproveita a saída da rodada com a mesma chave ou calcula e grava."""
        gravada = self._ck.ler(self.dados.solicitacao_id, self.rodada, etapa, SEM_ITEM)
        if _reaproveitavel(gravada, chave):
            assert gravada is not None and gravada.saida is not None
            return gravada.saida, "reaproveitada"
        try:
            saida = calcular()
        except _Limite:
            raise
        except _FalhaTransitoria:
            self._gravar_erro(etapa, SEM_ITEM, chave, "FALHA_EXTERNA")
            raise
        except Exception as erro:
            self._gravar_erro(etapa, SEM_ITEM, chave, type(erro).__name__)
            raise
        self._gravar(etapa, SEM_ITEM, chave, saida)
        return saida, "concluida"

    # ---------------------------------------------------------------- etapas

    def etapa_extrair(self, step_input: StepInput, run_context: Any) -> StepOutput:
        return self._etapa("extrair", run_context, self._extrair)

    def etapa_gerar(self, step_input: StepInput, run_context: Any) -> StepOutput:
        return self._etapa("gerar_dicionario", run_context, self._gerar)

    def etapa_encaminhar(self, step_input: StepInput, run_context: Any) -> StepOutput:
        return self._etapa("encaminhar", run_context, self._encaminhar)

    def _extrair(self) -> str:
        """Por anexo: reaproveita da rodada, depois de rodadas anteriores (mesmo sha256), senão extrai."""
        sid = self.dados.solicitacao_id
        executados = 0  # anexos tentados nesta execução (com sucesso ou não)
        for anexo in self.dados.anexos:
            item = str(anexo.anexo_id)
            conteudo = self.wf._porta.conteudo_anexo(sid, anexo.anexo_id)
            if conteudo is None:  # não pertence à solicitação (filtro no SQL) ou sumiu
                executados += 1
                self._falha_anexo(anexo, chave_entrada(item, "ausente"), "ARQUIVO_INVALIDO")
                continue
            chave = chave_entrada(anexo.tipo, hashlib.sha256(conteudo).hexdigest())
            gravada = self._ck.ler(sid, self.rodada, "extrair", item)
            if not _reaproveitavel(gravada, chave):
                gravada = self._ck.procurar_concluida(sid, "extrair", item, chave)
                if gravada is not None and gravada.saida is not None:
                    self._gravar("extrair", item, chave, gravada.saida)  # copia para esta rodada
            if gravada is not None and gravada.saida is not None and _reaproveitavel(gravada, chave):
                self.extraidos[item] = dict(gravada.saida)
                continue
            executados += 1
            tipo = anexo.tipo.split(";")[0].strip()
            try:
                texto, _ = self._com_tentativas(
                    lambda a=anexo, c=conteudo: self._extrair_um(a.anexo_id, c, a),
                    "transcrever_audio" if tipo.startswith("audio/") else "extrair_arquivo",
                    self._entrada("extrair", anexo_id=anexo.anexo_id, tipo=tipo, bytes=len(conteudo)),
                    _resumo_extracao,
                )
            except ErroExtracao as erro:
                self._falha_anexo(anexo, chave, erro.codigo.value)
                continue
            except _FalhaTransitoria:
                self._falha_anexo(anexo, chave, "FALHA_EXTERNA")
                continue
            saida = texto.model_dump(mode="json")
            self._gravar("extrair", item, chave, saida)
            self.extraidos[item] = saida
            self.wf._porta.marcar_extracao(anexo.anexo_id, "concluida")
        return "concluida" if executados or not self.dados.anexos else "reaproveitada"

    def _falha_anexo(self, anexo: AnexoParaProcessar, chave: str, codigo: str) -> None:
        self.anexos_com_erro.append(str(anexo.anexo_id))
        self.wf._porta.marcar_extracao(anexo.anexo_id, "erro")
        self._gravar_erro("extrair", str(anexo.anexo_id), chave, codigo)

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

    def _gerar(self) -> str:
        dados = self.dados
        chave = chave_entrada(
            dados.protocolo,
            dados.servico.value,
            dados.descricao,
            dados.campos,
            dados.campos_obrigatorios,
            list(dados.complementacoes),
            self.extraidos,
            sorted(self.anexos_com_erro),
        )

        def calcular() -> Mapping[str, Any]:
            consulta = montar_consulta(  # descrição + campos + anexos, mascarada (#268)
                dados.descricao,
                [TextoExtraido.model_validate(v) for v in self.extraidos.values()],
                dados.campos,
                dados.complementacoes,
            )

            def buscar() -> Any:
                try:
                    return list(self.wf._buscar_fontes(dados.servico, consulta))
                except ErroLLM as erro:
                    raise _FalhaTransitoria(erro.tipo) from None

            fontes, _ = self._com_tentativas(
                buscar,
                "buscar_acervo",
                self._entrada(
                    "gerar_dicionario", servico=dados.servico.value, tamanho_consulta=len(consulta)
                ),
                _resumo_fontes,
            )
            self._verificar_limites()
            self.chamadas += 1
            entrada = EntradaDicionario(
                protocolo=dados.protocolo,
                servico=dados.servico,
                descricao=dados.descricao,
                execucao_id=str(self.execucao_id),
                campos_formulario=dados.campos,
                extraidos=[TextoExtraido.model_validate(v) for v in self.extraidos.values()],
                anexos_com_erro=self.anexos_com_erro,
                fontes=fontes,
                campos_obrigatorios=dados.campos_obrigatorios,
                complementacoes=tuple(dados.complementacoes),
            )
            resultado = chamar_auditada(
                "gerar_dicionario",
                lambda: gerar_dicionario(entrada, self.wf._cliente),
                entrada=self._entrada(
                    "gerar_dicionario",
                    servico=dados.servico.value,
                    anexos=len(self.extraidos),
                    anexos_com_erro=len(self.anexos_com_erro),
                    fontes=len(fontes),
                    com_llm=self.wf._cliente is not None,
                ),
                resumir=lambda r: _resumo_dicionario(r.dicionario, len(r.registros)),
            )
            self.registros.extend(resultado.registros)
            self.wf._porta.salvar_dicionario(dados.solicitacao_id, resultado.dicionario)
            return resultado.dicionario.model_dump(mode="json")

        saida, status = self._unica("gerar_dicionario", chave, calcular)
        self.dicionario = DicionarioResposta.model_validate(saida)
        return status

    def _encaminhar(self) -> str:
        if self.dicionario is None:  # não acontece: gerar_dicionario com erro para o Workflow
            raise RuntimeError("sem dicionário")
        chave = chave_entrada(self.dicionario.model_dump(mode="json"))

        def calcular() -> Mapping[str, Any]:
            chamar_auditada(
                "encaminhar_revisao",
                lambda: self.wf._porta.transicionar(
                    self.dados.solicitacao_id,
                    SituacaoSolicitacao.EM_PROCESSAMENTO,
                    SituacaoSolicitacao.AGUARDANDO_REVISAO,
                    "dicionário e minuta gerados; aguardando revisão humana",
                ),
                entrada=self._entrada("encaminhar", destino=SituacaoSolicitacao.AGUARDANDO_REVISAO.value),
                resumir=lambda _: {"situacao": SituacaoSolicitacao.AGUARDANDO_REVISAO.value},
            )
            return {"destino": SituacaoSolicitacao.AGUARDANDO_REVISAO.value}

        _, status = self._unica("encaminhar", chave, calcular)
        return status
