"""Issue #179: PortaSolicitacao do Workflow sobre o domínio (memória) e o disparo pela API.

Sem rede, sem banco e sem LLM real (``ClienteFalso``). O Postgres está em
``tests/integration/test_processamento_workflow.py``. Só dados fictícios.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from apoio_auth import entrar_como, servico_teste
from fastapi.testclient import TestClient

from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.api.processamento import (
    ESPERA_TRAVA_S,
    DisparoProcessamento,
    montar_workflow_padrao,
    preparar_processamento,
)
from seplag_ia.api.revisao import criar_servico_revisao
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.correlacao import correlation_id_atual
from seplag_ia.core.erros import TransicaoInvalida
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.contratos import DicionarioResposta
from seplag_ia.dominio.contratos import SituacaoSolicitacao as SituacaoContrato
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import Ator
from seplag_ia.dominio.processamento import PortaSolicitacaoDominio
from seplag_ia.dominio.processamento_memoria import ProcessamentoEmMemoria
from seplag_ia.dominio.revisao import ServicoRevisao
from seplag_ia.dominio.solicitacoes import EntradaSolicitacao, ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_modelos import ChaveIdempotencia, ComplementacaoNova
from seplag_ia.ia.extracao import Extrator
from seplag_ia.ia.llm import ClienteFalso
from seplag_ia.ia.solicitacao.classificacao import SaidaClassificacao
from seplag_ia.ia.workflow import CheckpointMemoria, ExecucaoAgente, ProcessarSolicitacao, ResultadoWorkflow

S = SituacaoSolicitacao
C = SituacaoContrato
CPF_FICTICIO = "999.982.247-99"
DESCRICAO = f"Quero a licença para capacitação; meu CPF é {CPF_FICTICIO}, conforme o anexo."
CAMPOS = {"matricula": "123456", "concurso": "Concurso Fictício 2025"}
ANEXO_JSON = json.dumps({"matricula": "123456", "observacao": "texto secreto do anexo"}).encode()
SOL = PREFIXO_V1 + "/solicitacoes"


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.agora += timedelta(seconds=1)
        return self.agora


class Cenario:
    """Solicitações, revisão e porta sobre a mesma persistência em memória."""

    def __init__(self) -> None:
        self.relogio = Relogio()
        self.persistencia = PersistenciaSolicitacoesEmMemoria()
        cifrador = CifradorDeTeste()
        self.solicitacoes = ServicoSolicitacoes(
            self.persistencia, self.persistencia.anexos(), carregar_catalogo(), cifrador, self.relogio
        )
        revisao = criar_servico_revisao(self.solicitacoes)
        assert isinstance(revisao, ServicoRevisao)
        self.revisao = revisao
        self.armazenamento = ProcessamentoEmMemoria(self.persistencia)
        self.porta = PortaSolicitacaoDominio(self.revisao, self.armazenamento)
        self.usuario = uuid4()

    def nova(self, *, com_anexo: bool = True, usuario: UUID | None = None) -> tuple[UUID, UUID | None]:
        dono = usuario or self.usuario
        anexo_ids: tuple[UUID, ...] = ()
        if com_anexo:
            anexo_ids = (self.solicitacoes.enviar_anexo(dono, "dados.json", ANEXO_JSON).id,)
        entrada = EntradaSolicitacao(servico="SEP07", descricao=DESCRICAO, campos=CAMPOS, anexo_ids=anexo_ids)
        criada = self.solicitacoes.criar(dono, entrada, uuid4().hex)
        registro = self.persistencia.obter_por_protocolo(criada.detalhe.resumo.protocolo)
        assert registro is not None
        return registro.id, (anexo_ids[0] if anexo_ids else None)

    def situacao(self, solicitacao_id: UUID) -> S:
        registro = self.persistencia.obter(solicitacao_id)
        assert registro is not None
        return registro.situacao

    def versoes(self, solicitacao_id: UUID) -> list[Any]:
        return self.revisao.listar_versoes(_revisor(), self.persistencia.obter(solicitacao_id).protocolo)

    def workflow(self, cliente: Any = None) -> ProcessarSolicitacao:
        return ProcessarSolicitacao(
            self.porta, Extrator(), checkpoint=CheckpointMemoria(CifradorDeTeste()), cliente=cliente
        )


def _revisor() -> Ator:
    from seplag_ia.dominio.permissoes import PERMISSOES_POR_PAPEL, Papel

    return Ator.equipe(uuid4(), Papel.REVISOR, PERMISSOES_POR_PAPEL[Papel.REVISOR])


def _llm_falso() -> ClienteFalso:
    return ClienteFalso(padrao=SaidaClassificacao(codigo="SEP07", confianca=0.9, justificativa="capacitação"))


@pytest.fixture
def cen() -> Cenario:
    return Cenario()


# ------------------------------------------------------------------ carregar e anexos
def test_carregar_decifra_e_usa_o_enum_do_contrato(cen: Cenario) -> None:
    sid, anexo = cen.nova()
    dados = cen.porta.carregar(sid)
    assert dados.descricao == DESCRICAO and dict(dados.campos) == CAMPOS
    assert dados.situacao is C.RECEBIDA and dados.servico.value == "SEP07"
    assert dados.protocolo.startswith("SEPLAG-2026-")
    assert [(a.anexo_id, a.tipo, a.nome_arquivo) for a in dados.anexos] == [
        (anexo, "application/json", "dados.json")
    ]


def test_carregar_sem_campos_e_inexistente(cen: Cenario) -> None:
    criada = cen.solicitacoes.criar(cen.usuario, EntradaSolicitacao("SEP07", DESCRICAO), uuid4().hex)
    sid = cen.persistencia.obter_por_protocolo(criada.detalhe.resumo.protocolo).id
    assert dict(cen.porta.carregar(sid).campos) == {} and cen.porta.carregar(sid).anexos == ()
    with pytest.raises(LookupError):
        cen.porta.carregar(uuid4())


def _complementacao(sid: UUID, usuario: UUID, texto: str | None, quando: datetime) -> ComplementacaoNova:
    cifrado = CifradorDeTeste().cifrar(texto) if texto is not None else None
    chave = ChaveIdempotencia(usuario, "solicitacoes_complementar", uuid4().hex, "hash")
    return ComplementacaoNova(sid, usuario, chave, cifrado, None, False, (), quando)


def test_carregar_traz_os_textos_das_complementacoes_decifrados_em_ordem(cen: Cenario) -> None:
    """#188: o texto de cada complementação chega ao Workflow; a que só trouxe campos fica fora."""
    sid, _ = cen.nova()
    assert cen.porta.carregar(sid).complementacoes == ()
    agora = cen.relogio()
    cen.persistencia.complementacoes[sid] = [
        _complementacao(sid, cen.usuario, "Segue o certificado fictício.", agora),
        _complementacao(sid, cen.usuario, None, agora + timedelta(hours=1)),
        _complementacao(sid, cen.usuario, "Corrigi a carga horária.", agora + timedelta(hours=2)),
    ]
    assert cen.porta.carregar(sid).complementacoes == (
        "Segue o certificado fictício.",
        "Corrigi a carga horária.",
    )
    outra, _ = cen.nova(com_anexo=False)
    assert cen.porta.carregar(outra).complementacoes == ()  # nada vaza de uma solicitação para outra


def test_conteudo_so_do_anexo_da_propria_solicitacao(cen: Cenario) -> None:
    sid_a, anexo_a = cen.nova()
    sid_b, anexo_b = cen.nova(usuario=uuid4())
    solto = cen.solicitacoes.enviar_anexo(cen.usuario, "solto.json", b'{"a": 1}')
    assert anexo_a and anexo_b
    assert cen.porta.conteudo_anexo(sid_a, anexo_a) == ANEXO_JSON
    assert cen.porta.conteudo_anexo(sid_a, anexo_b) is None  # de outra solicitação (e outro dono)
    assert cen.porta.conteudo_anexo(sid_b, anexo_a) is None
    assert cen.porta.conteudo_anexo(sid_a, solto.id) is None  # ainda não vinculado
    assert cen.porta.conteudo_anexo(sid_a, uuid4()) is None


def test_marcar_extracao_traduz_para_o_valor_do_banco(cen: Cenario) -> None:
    _, anexo = cen.nova()
    assert anexo
    cen.porta.marcar_extracao(anexo, "concluida")
    assert cen.persistencia.obter_anexo(anexo).situacao_extracao == "extraido"
    cen.porta.marcar_extracao(anexo, "erro")
    assert cen.persistencia.obter_anexo(anexo).situacao_extracao == "erro"
    cen.porta.marcar_extracao(uuid4(), "erro")  # inexistente: nada muda, sem erro
    with pytest.raises(ValueError):
        cen.porta.marcar_extracao(anexo, "pendente")  # type: ignore[arg-type]


# ------------------------------------------------------------------ transições e dicionário
def _dicionario(protocolo: str, minuta: str = "Procure o RH do seu órgão.") -> DicionarioResposta:
    return DicionarioResposta.model_validate(
        {
            "schema_version": "1.0",
            "protocolo": protocolo,
            "categoria": "SEP07",
            "verificacoes": [],
            "fontes": [],
            "pendencias": [],
            "resultado_proposto": "encaminhar_humano",
            "minuta_resposta": minuta,
            "campos_publicos": ["protocolo", "categoria", "minuta_resposta", "fontes"],
            "versao": 1,
            "situacao": "aguardando_revisao",
        }
    )


def test_transicoes_do_sistema_pela_maquina(cen: Cenario) -> None:
    sid, _ = cen.nova(com_anexo=False)
    cen.porta.transicionar(sid, C.RECEBIDA, C.EM_PROCESSAMENTO, "início do processamento automático")
    assert cen.situacao(sid) is S.EM_PROCESSAMENTO
    historico = cen.persistencia.historico(sid)
    assert historico[-1].ator_papel == "sistema" and historico[-1].ator_id is None
    with pytest.raises(TransicaoInvalida):  # sem minuta não se vai para a revisão
        cen.porta.transicionar(sid, C.EM_PROCESSAMENTO, C.AGUARDANDO_REVISAO, "minuta")
    with pytest.raises(TransicaoInvalida):  # o domínio recusa: situação atual não é recebida
        cen.porta.transicionar(sid, C.RECEBIDA, C.EM_PROCESSAMENTO, "de novo")
    cen.porta.transicionar(sid, C.EM_PROCESSAMENTO, C.ERRO_PROCESSAMENTO, "falha: extrair.runtime_error")
    assert cen.situacao(sid) is S.ERRO_PROCESSAMENTO
    with pytest.raises(LookupError):
        cen.porta.transicionar(uuid4(), C.EM_PROCESSAMENTO, C.AGUARDANDO_REVISAO, "minuta")


def test_salvar_dicionario_e_encaminhar_sao_idempotentes(cen: Cenario) -> None:
    sid, _ = cen.nova(com_anexo=False)
    protocolo = cen.persistencia.obter(sid).protocolo
    cen.porta.transicionar(sid, C.RECEBIDA, C.EM_PROCESSAMENTO, "início")
    cen.porta.salvar_dicionario(sid, _dicionario(protocolo))
    assert cen.situacao(sid) is S.AGUARDANDO_REVISAO
    historico = len(cen.persistencia.historico(sid))

    cen.porta.salvar_dicionario(sid, _dicionario(protocolo))  # repetição: nada novo
    for _ in range(2):  # encaminhar repetido: sem erro
        cen.porta.transicionar(sid, C.EM_PROCESSAMENTO, C.AGUARDANDO_REVISAO, "minuta pronta")
    assert [v.versao for v in cen.versoes(sid)] == [1]
    assert len(cen.persistencia.historico(sid)) == historico

    with pytest.raises(TransicaoInvalida):  # outra minuta depois de encaminhar: recusada
        cen.porta.salvar_dicionario(sid, _dicionario(protocolo, "Outra minuta."))
    assert [v.versao for v in cen.versoes(sid)] == [1]


def test_regerar_com_o_mesmo_conteudo_grava_nova_versao(cen: Cenario) -> None:
    """O atalho da idempotência só vale em ``aguardando_revisao``: na regeração, grava a versão 2."""
    sid, _ = cen.nova(com_anexo=False)
    protocolo = cen.persistencia.obter(sid).protocolo
    cen.porta.transicionar(sid, C.RECEBIDA, C.EM_PROCESSAMENTO, "início")
    cen.porta.salvar_dicionario(sid, _dicionario(protocolo))
    revisor, maquina = _revisor(), cen.revisao.maquina
    maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.EM_CORRECAO, revisor, "corrigir a minuta", None)
    maquina.transicionar(sid, S.EM_CORRECAO, S.EM_PROCESSAMENTO, revisor, "regerar com IA", None)

    cen.porta.salvar_dicionario(sid, _dicionario(protocolo))  # mesmo conteúdo, fora da revisão
    assert [v.versao for v in cen.versoes(sid)] == [1, 2]
    assert cen.situacao(sid) is S.AGUARDANDO_REVISAO


def test_porta_recusa_transicao_que_nao_e_do_workflow(cen: Cenario) -> None:
    sid, _ = cen.nova(com_anexo=False)
    with pytest.raises(TransicaoInvalida):  # é do job diário, não do Workflow
        cen.porta.transicionar(sid, C.ERRO_PROCESSAMENTO, C.EM_PROCESSAMENTO, "retentativa")
    with pytest.raises(TransicaoInvalida):  # aprovar nunca passa pela porta (regra 5)
        cen.porta.transicionar(sid, C.AGUARDANDO_REVISAO, C.APROVADA, "aprovar")
    assert cen.situacao(sid) is S.RECEBIDA


def test_registrar_execucao_com_correlation_id_e_idempotente(cen: Cenario) -> None:
    sid, _ = cen.nova(com_anexo=False)
    agora = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)
    execucao = ExecucaoAgente(uuid4(), "processar_solicitacao", sid, "concluida", 3, 0.0, None, agora, agora)
    cid = str(uuid4())
    token = correlation_id_atual.set(cid)
    try:
        cen.porta.registrar_execucao(execucao)
        cen.porta.registrar_execucao(execucao)
    finally:
        correlation_id_atual.reset(token)
    assert len(cen.armazenamento.execucoes) == 1
    assert cen.armazenamento.execucoes[execucao.id].correlation_id == cid


# ------------------------------------------------------------------ Workflow de ponta a ponta
def test_workflow_leva_a_aguardando_revisao_sem_pii_no_log_nem_na_auditoria(
    cen: Cenario, caplog: pytest.LogCaptureFixture
) -> None:
    sid, anexo = cen.nova()
    llm = _llm_falso()
    with caplog.at_level(logging.DEBUG):
        resultado = cen.workflow(llm).executar(sid, motivo="criacao")
    assert resultado.status == "concluida", resultado
    assert resultado.situacao_final is C.AGUARDANDO_REVISAO
    assert cen.situacao(sid) is S.AGUARDANDO_REVISAO
    assert [v.versao for v in cen.versoes(sid)] == [1]
    assert cen.persistencia.obter_anexo(anexo).situacao_extracao == "extraido"
    assert llm.chamadas and CPF_FICTICIO not in str(llm.chamadas[0].mensagens)  # mascarado antes do LLM

    (linha,) = cen.armazenamento.execucoes.values()
    assert (linha.execucao.status, linha.execucao.alvo_id, linha.execucao.erro) == ("concluida", sid, None)
    texto_auditoria = repr(linha)
    texto_log = caplog.text + "".join(repr(getattr(r, "dados", "")) for r in caplog.records)
    for segredo in (CPF_FICTICIO, "texto secreto do anexo", DESCRICAO, "123456"):
        assert segredo not in texto_auditoria and segredo not in texto_log

    de_novo = cen.workflow(llm).executar(sid, motivo="criacao")  # repetir o disparo: ignorada
    assert de_novo.status == "ignorada" and [v.versao for v in cen.versoes(sid)] == [1]


def test_workflow_com_erro_vai_para_erro_processamento(cen: Cenario) -> None:
    sid, _ = cen.nova(com_anexo=False)

    class RevisaoQueFalha(ServicoRevisao):
        def registrar_minuta_ia(self, *args: Any, **kwargs: Any) -> Any:
            raise RuntimeError("banco fora")

    revisao = RevisaoQueFalha(
        cen.revisao._uow, cen.persistencia, cen.persistencia.anexos(), cen.revisao.cifrador
    )
    porta = PortaSolicitacaoDominio(revisao, cen.armazenamento)
    wf = ProcessarSolicitacao(porta, Extrator(), checkpoint=CheckpointMemoria(CifradorDeTeste()))
    resultado = wf.executar(sid, motivo="criacao")
    assert resultado.status == "erro" and cen.situacao(sid) is S.ERRO_PROCESSAMENTO
    (linha,) = cen.armazenamento.execucoes.values()
    assert linha.execucao.erro == "gerar_dicionario.runtime_error"


# ------------------------------------------------------------------ disparo
class WorkflowFalso:
    def __init__(self, erro: Exception | None = None) -> None:
        self.erro = erro
        self.chamadas: list[tuple[UUID, str, str | None]] = []

    def executar(self, solicitacao_id: UUID, *, motivo: str = "retomada") -> ResultadoWorkflow:
        self.chamadas.append((solicitacao_id, motivo, correlation_id_atual.get()))
        if self.erro:
            raise self.erro
        return ResultadoWorkflow("exec", "concluida", C.AGUARDANDO_REVISAO, ())


def test_disparo_monta_uma_vez_resolve_protocolo_e_leva_o_correlation_id() -> None:
    sid, wf, montagens = uuid4(), WorkflowFalso(), []

    def fabrica() -> WorkflowFalso:
        montagens.append(1)
        return wf

    disparo = DisparoProcessamento(fabrica, {"SEPLAG-2026-000001": sid}.get)
    cid = str(uuid4())
    assert disparo.processar_protocolo("SEPLAG-2026-000001", "criacao", cid).status == "concluida"
    assert disparo.processar_protocolo("SEPLAG-2026-000001", "retentativa").status == "concluida"
    assert disparo.processar_protocolo("SEPLAG-2026-999999", "criacao") is None
    assert wf.chamadas == [(sid, "criacao", cid), (sid, "retentativa", None)]
    assert montagens == [1] and correlation_id_atual.get() is None


def test_disparo_engole_a_falha_e_loga_so_o_tipo(caplog: pytest.LogCaptureFixture) -> None:
    disparo = DisparoProcessamento(
        lambda: WorkflowFalso(RuntimeError(f"CPF {CPF_FICTICIO}")), lambda p: uuid4()
    )
    with caplog.at_level(logging.ERROR, logger="seplag_ia.api.processamento"):
        assert disparo.processar_protocolo("SEPLAG-2026-000001", "criacao") is None
    (registro,) = [r for r in caplog.records if r.getMessage() == "processamento_falhou"]
    assert registro.dados["erro_tipo"] == "RuntimeError" and CPF_FICTICIO not in caplog.text


def test_preparar_processamento(cen: Cenario) -> None:
    config = carregar_configuracao({"AMBIENTE": "teste"})
    injetado = DisparoProcessamento(WorkflowFalso, lambda p: None)
    assert preparar_processamento(config, None, None, injetado) is injetado
    assert preparar_processamento(config, None, cen.revisao) is None
    assert preparar_processamento(config, cen.solicitacoes, None) is None
    outro = ServicoSolicitacoes(object(), cen.persistencia.anexos(), carregar_catalogo(), CifradorDeTeste())  # type: ignore[arg-type]
    assert preparar_processamento(config, outro, cen.revisao) is None
    assert isinstance(preparar_processamento(config, cen.solicitacoes, cen.revisao), DisparoProcessamento)


# ------------------------------------------------------------------ retomada ao ligar (#244)
class WorkflowOcupado(WorkflowFalso):
    """Devolve ``em_andamento_por_outro`` nas primeiras ``ocupadas`` chamadas."""

    def __init__(self, ocupadas: int) -> None:
        super().__init__()
        self.ocupadas = ocupadas

    def executar(self, solicitacao_id: UUID, *, motivo: str = "retomada") -> ResultadoWorkflow:
        self.chamadas.append((solicitacao_id, motivo, None))
        if self.ocupadas > 0:
            self.ocupadas -= 1
            return ResultadoWorkflow("exec", "em_andamento_por_outro", C.EM_PROCESSAMENTO, ())
        return ResultadoWorkflow("exec", "concluida", C.AGUARDANDO_REVISAO, ())


def test_ids_para_retomar_lista_recebida_e_em_processamento(cen: Cenario) -> None:
    parada, _ = cen.nova(com_anexo=False)
    recebida, _ = cen.nova(com_anexo=False)  # #312: a API caiu antes da transição
    com_erro, _ = cen.nova(com_anexo=False)  # erro_processamento volta pela mesa, não pela retomada
    cen.porta.transicionar(parada, C.RECEBIDA, C.EM_PROCESSAMENTO, "início do processamento automático")
    cen.porta.transicionar(com_erro, C.RECEBIDA, C.EM_PROCESSAMENTO, "início do processamento automático")
    cen.porta.transicionar(com_erro, C.EM_PROCESSAMENTO, C.ERRO_PROCESSAMENTO, "falha na redação")
    assert sorted(cen.armazenamento.ids_para_retomar()) == sorted([parada, recebida])


def test_retomar_parados_usa_o_motivo_retomada_e_espera_a_trava_vencer() -> None:
    a, b = uuid4(), uuid4()
    wf, esperas = WorkflowOcupado(ocupadas=1), []
    disparo = DisparoProcessamento(lambda: wf, lambda p: None, lambda: [a, b], dormir=esperas.append)
    assert disparo.retomar_parados() == 2
    assert [(sid, motivo) for sid, motivo, _ in wf.chamadas] == [
        (a, "retomada"),
        (b, "retomada"),
        (a, "retomada"),
    ]
    assert esperas == [ESPERA_TRAVA_S]


def test_retomar_parados_nao_conta_a_ignorada() -> None:
    class WorkflowIgnora(WorkflowFalso):
        def executar(self, solicitacao_id: UUID, *, motivo: str = "retomada") -> ResultadoWorkflow:
            return ResultadoWorkflow("exec", "ignorada", C.AGUARDANDO_REVISAO, ())

    disparo = DisparoProcessamento(WorkflowIgnora, lambda p: None, lambda: [uuid4()])
    assert disparo.retomar_parados() == 0


def test_retomar_parados_sem_parados_nao_espera_nem_monta() -> None:
    montagens: list[int] = []
    disparo = DisparoProcessamento(lambda: montagens.append(1), lambda p: None, list, dormir=pytest.fail)  # type: ignore[arg-type,return-value]
    assert disparo.retomar_parados() == 0 and montagens == []
    assert DisparoProcessamento(WorkflowFalso, lambda p: None).retomar_parados() == 0  # sem listagem


def test_retomar_parados_com_banco_fora_so_loga(caplog: pytest.LogCaptureFixture) -> None:
    def listar() -> list[UUID]:
        raise ConnectionError("banco fora")

    disparo = DisparoProcessamento(WorkflowFalso, lambda p: None, listar)
    with caplog.at_level(logging.ERROR, logger="seplag_ia.api.processamento"):
        assert disparo.retomar_parados() == 0
    (registro,) = [r for r in caplog.records if r.getMessage() == "retomada_falhou"]
    assert registro.dados["erro_tipo"] == "ConnectionError"


def test_api_ao_ligar_retoma_a_solicitacao_parada(cen: Cenario) -> None:
    sid, _ = cen.nova(com_anexo=False)
    cen.porta.transicionar(sid, C.RECEBIDA, C.EM_PROCESSAMENTO, "início do processamento automático")
    disparo = DisparoProcessamento(
        lambda: cen.workflow(_llm_falso()), lambda p: None, cen.armazenamento.ids_para_retomar
    )
    app = criar_app(
        carregar_configuracao({"AMBIENTE": "teste"}),
        autenticacao=servico_teste(),
        servico_solicitacoes=cen.solicitacoes,
        servico_revisao=cen.revisao,
        disparo_processamento=disparo,
    )
    with TestClient(app):  # o lifespan roda ao entrar
        for _ in range(200):
            if cen.situacao(sid) is not S.EM_PROCESSAMENTO:
                break
            time.sleep(0.05)
    assert cen.situacao(sid) is S.AGUARDANDO_REVISAO


def test_retomar_parados_processa_a_solicitacao_parada_em_recebida(cen: Cenario) -> None:
    """#312: a API caiu entre criar a solicitação e passá-la a em_processamento."""
    sid, _ = cen.nova(com_anexo=False)
    disparo = DisparoProcessamento(
        lambda: cen.workflow(_llm_falso()), lambda p: None, cen.armazenamento.ids_para_retomar
    )
    assert disparo.retomar_parados() == 1
    assert cen.situacao(sid) is S.AGUARDANDO_REVISAO


def test_workflow_padrao_sem_chave_usa_so_regras(cen: Cenario) -> None:
    wf = montar_workflow_padrao(cen.porta, CheckpointMemoria(CifradorDeTeste()), ambiente={})
    sid, _ = cen.nova()
    assert wf.executar(sid, motivo="criacao").status == "concluida"
    assert cen.situacao(sid) is S.AGUARDANDO_REVISAO


# ------------------------------------------------------------------ API
def test_post_da_solicitacao_dispara_o_workflow_em_segundo_plano(cen: Cenario) -> None:
    auth = servico_teste()
    llm = _llm_falso()
    disparo = DisparoProcessamento(
        lambda: cen.workflow(llm),
        lambda p: r.id if (r := cen.persistencia.obter_por_protocolo(p)) else None,
    )
    app = criar_app(
        carregar_configuracao({"AMBIENTE": "teste"}),
        autenticacao=auth,
        servico_solicitacoes=cen.solicitacoes,
        servico_revisao=cen.revisao,
        disparo_processamento=disparo,
    )
    usuario_id, token = entrar_como(auth, ["solicitante"])
    h = {"Authorization": f"Bearer {token}", "Idempotency-Key": uuid4().hex}
    corpo = {"servico": "SEP07", "descricao": DESCRICAO, "campos": CAMPOS, "anexo_ids": []}
    cli = TestClient(app)
    resp = cli.post(SOL, headers=h, json=corpo)
    assert resp.status_code == 201, resp.text
    assert resp.json()["situacao"] == "recebida"  # a resposta sai antes do processamento
    sid = cen.persistencia.obter_por_protocolo(resp.json()["protocolo"]).id
    assert cen.situacao(sid) is S.AGUARDANDO_REVISAO
    assert [v.versao for v in cen.versoes(sid)] == [1]
    (linha,) = cen.armazenamento.execucoes.values()
    assert linha.correlation_id == resp.headers["x-correlation-id"]

    repetida = cli.post(SOL, headers=h, json=corpo)  # mesma chave: dispara de novo, sem duplicar
    assert repetida.status_code == 200
    assert [v.versao for v in cen.versoes(sid)] == [1] and len(cen.armazenamento.execucoes) == 1
    assert UUID(usuario_id) == cen.persistencia.obter(sid).usuario_id
