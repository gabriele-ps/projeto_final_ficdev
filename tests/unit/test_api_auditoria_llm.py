"""Issue #218: as chamadas ao LLM do chat e do Workflow ficam ligadas à execução (sem banco e sem rede)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import pytest

from seplag_ia.api import processamento as api_processamento
from seplag_ia.api.conversas import AssistenteChat, banco_das_conversas, preparar_assistente
from seplag_ia.core.banco import Banco
from seplag_ia.core.correlacao import correlation_id_atual
from seplag_ia.core.erros import ServicoIndisponivel
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.conversas import ServicoConversas, TurnoChat
from seplag_ia.dominio.conversas_memoria import RepositorioConversasEmMemoria
from seplag_ia.dominio.conversas_postgres import RepositorioConversasPostgres
from seplag_ia.ia.agente import ResultadoChat
from seplag_ia.ia.llm import (
    ErroLLM,
    RegistradorMemoria,
    RegistradorPostgres,
    RegistroExecucao,
    execucao_atual,
    na_execucao,
)
from seplag_ia.ia.workflow import ExecucaoAgente


class BancoQueGuarda(RegistradorPostgres):
    """``RegistradorPostgres`` sem banco: guarda o ``execucao_id`` que iria para a linha."""

    def __init__(self) -> None:
        super().__init__(None, reserva=RegistradorMemoria())  # type: ignore[arg-type]
        self.linhas: list[tuple[str, UUID | None]] = []

    def _inserir(self, registro: RegistroExecucao, execucao_id: UUID | None) -> None:
        self.linhas.append((registro.operacao, execucao_id))


def _chamada(operacao: str, custo: float | None, sucesso: bool = True) -> RegistroExecucao:
    return RegistroExecucao(operacao=operacao, modelo="m", custo_usd=custo, sucesso=sucesso)  # type: ignore[arg-type]


class ChatQueGasta:
    """Faz uma busca (fora de ``registros``, como no serviço real) e uma resposta."""

    def __init__(self, registrador: RegistradorPostgres, erro: Exception | None = None) -> None:
        self.registrador, self.erro = registrador, erro

    def responder(self, entrada: Any) -> ResultadoChat:
        self.registrador.registrar(_chamada("embeddings", 0.001))
        if self.erro is not None:
            self.registrador.registrar(_chamada("completar", None, sucesso=False))  # como o ClienteOpenAI
            raise self.erro
        resposta = _chamada("completar", 0.002)
        self.registrador.registrar(resposta)
        em_curso = execucao_atual.get()
        return ResultadoChat(
            texto="Olá", citacoes=[], teve_evidencia=False, oferta_solicitacao=False, servico_sugerido=None,
            execucao_id=em_curso.id if em_curso else uuid4(), registros=[resposta],
        )  # fmt: skip


@pytest.fixture
def turno() -> TurnoChat:
    conversas = ServicoConversas(RepositorioConversasEmMemoria(), CifradorDeTeste())
    usuario = uuid4()
    return conversas.preparar_turno(usuario, conversas.criar(usuario).id, "Oi")


def test_chat_abre_e_fecha_a_execucao_com_todas_as_chamadas(turno: TurnoChat) -> None:
    registrador, gravadas = BancoQueGuarda(), []
    token = correlation_id_atual.set("11111111-1111-4111-8111-111111111111")
    try:
        AssistenteChat(
            ChatQueGasta(registrador), registrar_execucao=lambda e, cid: gravadas.append((e, cid))
        ).responder(turno)
    finally:
        correlation_id_atual.reset(token)
    (aberta, cid), (fechada, _) = gravadas
    assert cid == "11111111-1111-4111-8111-111111111111"
    assert (aberta.status, aberta.concluido_em) == ("em_andamento", None)
    assert aberta.id == fechada.id and fechada.status == "concluida" and fechada.concluido_em
    assert (fechada.alvo, fechada.alvo_id) == ("chat", turno.mensagem_id)
    assert (aberta.passos, fechada.passos) == (0, 1)  # uma busca
    assert registrador.linhas == [("embeddings", fechada.id), ("completar", fechada.id)]
    assert fechada.custo_usd == pytest.approx(0.003)  # soma a busca e não conta a resposta duas vezes
    assert execucao_atual.get() is None


@pytest.mark.parametrize(
    ("erro", "codigo", "esperada"),
    [
        (ErroLLM("RateLimitError"), "chat.rate_limit_error", ServicoIndisponivel),
        (RuntimeError("detalhe"), "chat.runtime_error", RuntimeError),
    ],
)
def test_chat_com_falha_fecha_a_execucao_com_erro(
    turno: TurnoChat, erro: Exception, codigo: str, esperada: type[Exception]
) -> None:
    gravadas: list[ExecucaoAgente] = []
    assistente = AssistenteChat(
        ChatQueGasta(BancoQueGuarda(), erro), registrar_execucao=lambda e, cid: gravadas.append(e)
    )
    with pytest.raises(esperada):
        assistente.responder(turno)
    assert (gravadas[-1].status, gravadas[-1].erro) == ("erro", codigo)
    assert gravadas[-1].custo_usd is None  # custo da chamada que falhou é desconhecido, nunca 0


def test_auditoria_fora_do_ar_nao_derruba_a_resposta(
    turno: TurnoChat, caplog: pytest.LogCaptureFixture
) -> None:
    def quebrar(execucao: ExecucaoAgente, cid: str | None) -> None:
        raise ConnectionError("senha=segredo-ficticio")

    with caplog.at_level(logging.WARNING):
        resposta = AssistenteChat(ChatQueGasta(BancoQueGuarda()), registrar_execucao=quebrar).responder(turno)
    assert resposta.texto == "Olá"
    assert "falha_auditoria_chat" in caplog.text
    assert "segredo-ficticio" not in "".join(repr(vars(r)) for r in caplog.records)


def test_sem_banco_o_chat_responde_sem_auditoria_em_tabela(turno: TurnoChat) -> None:
    registrador = BancoQueGuarda()
    assert AssistenteChat(ChatQueGasta(registrador)).responder(turno).texto == "Olá"
    assert [e for _, e in registrador.linhas] == [None, None]


def test_custo_desconhecido_nao_vira_zero() -> None:
    registrador = BancoQueGuarda()
    with na_execucao(uuid4()) as em_curso:
        registrador.registrar(_chamada("completar", 0.002))
        registrador.registrar(_chamada("ocr", None))
    assert em_curso.custo_usd() is None


def test_indexacao_do_acervo_fica_fora_do_custo_do_pedido() -> None:
    from test_ia_rag_busca import DOCS, FalsoBow

    from seplag_ia.ia.rag import AcervoCompartilhado

    registrador = BancoQueGuarda()

    class ClienteQueRegistra(FalsoBow):
        def embeddings(self, *args: Any, **kwargs: Any) -> Any:
            registrador.registrar(_chamada("embeddings", 0.001))
            return super().embeddings(*args, **kwargs)

    with na_execucao(uuid4()) as em_curso:
        buscador = AcervoCompartilhado(lambda: DOCS).buscador(ClienteQueRegistra())
        assert registrador.linhas and {e for _, e in registrador.linhas} == {None}
        assert em_curso.registros == []
        buscador.buscar("licença para capacitação")
    assert registrador.linhas[-1] == ("embeddings", em_curso.id)  # a busca é do pedido
    assert em_curso.custo_usd() == pytest.approx(0.001)


def test_execucao_do_registrador_vale_mais_que_a_do_bloco() -> None:
    registrador, propria = BancoQueGuarda(), uuid4()
    registrador._execucao_id = propria
    with na_execucao(uuid4()):
        registrador.registrar(_chamada("completar", 0.0))
    assert registrador.linhas == [("completar", propria)]


def test_preparar_assistente_usa_o_banco_das_conversas() -> None:
    banco = Banco("postgresql://ficticio@localhost/ficticio")  # não conecta ao criar
    conversas = ServicoConversas(RepositorioConversasPostgres(banco), CifradorDeTeste())
    assert banco_das_conversas(conversas) is banco
    em_memoria = ServicoConversas(RepositorioConversasEmMemoria(), CifradorDeTeste())
    assert banco_das_conversas(em_memoria) is None and banco_das_conversas(None) is None
    chat = ChatQueGasta(BancoQueGuarda())
    com, sem = preparar_assistente(chat, banco=banco), preparar_assistente(chat)
    assert com is not None and com._registrar_execucao is not None
    assert sem is not None and sem._registrar_execucao is None


@pytest.mark.parametrize("fim", [None, datetime(2026, 12, 10, 14, 0, tzinfo=UTC)])
def test_so_a_execucao_em_andamento_fica_sem_fim(fim: datetime | None) -> None:
    status = "concluida" if fim is None else "em_andamento"
    with pytest.raises(ValueError):
        ExecucaoAgente(uuid4(), "chat", uuid4(), status, 0, None, None, datetime.now(UTC), fim)


def test_workflow_padrao_recebe_o_registrador_do_banco(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_dominio_processamento import Cenario

    from seplag_ia.core.config import carregar_configuracao
    from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres

    recebidos: list[Any] = []
    monkeypatch.setattr(
        api_processamento,
        "montar_workflow_padrao",
        lambda porta, ck, *, registrador, acervo, ferramentas: (
            recebidos.append((registrador, ferramentas)) or object()
        ),
    )
    cen, config = Cenario(), carregar_configuracao({"AMBIENTE": "teste"})
    api_processamento.preparar_processamento(config, cen.solicitacoes, cen.revisao)._obter_workflow()  # type: ignore[union-attr]
    banco = Banco("postgresql://ficticio@localhost/ficticio")
    cen.solicitacoes.repositorio = PersistenciaSolicitacoesPostgres(banco, CifradorDeTeste())
    api_processamento.preparar_processamento(config, cen.solicitacoes, cen.revisao)._obter_workflow()  # type: ignore[union-attr]
    assert not isinstance(recebidos[0][0], RegistradorPostgres)  # memória: log
    assert isinstance(recebidos[1][0], RegistradorPostgres)
    # #280: as ferramentas acionadas seguem o mesmo banco
    from seplag_ia.ia.ferramentas.auditoria_postgres import RegistradorFerramentasPostgres

    assert not isinstance(recebidos[0][1], RegistradorFerramentasPostgres)
    assert isinstance(recebidos[1][1], RegistradorFerramentasPostgres)


def test_agno_quebrado_fecha_a_execucao(monkeypatch: pytest.MonkeyPatch) -> None:
    from test_dominio_processamento import Cenario

    from seplag_ia.ia.workflow import processar_solicitacao

    def quebrar(self: Any, *a: Any, **kw: Any) -> None:
        raise RuntimeError("falha fora das etapas")

    monkeypatch.setattr(processar_solicitacao.Workflow, "run", quebrar)
    cen = Cenario()
    sid, _ = cen.nova()
    with pytest.raises(RuntimeError):
        cen.workflow().executar(sid, motivo="criacao")
    (linha,) = cen.armazenamento.execucoes.values()
    assert (linha.execucao.status, linha.execucao.erro) == ("erro", "workflow.runtime_error")


def test_execucao_morta_vira_interrompida_na_proxima() -> None:
    from test_dominio_processamento import Cenario

    cen = Cenario()
    sid, _ = cen.nova()
    inicio = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)
    morta = ExecucaoAgente(uuid4(), "processar_solicitacao", sid, "em_andamento", 0, None, None, inicio, None)
    cen.porta.registrar_execucao(morta)
    assert cen.workflow().executar(sid, motivo="retomada").status == "concluida"
    assert cen.armazenamento.execucoes[morta.id].execucao.status == "interrompida"
    assert sorted(x.execucao.status for x in cen.armazenamento.execucoes.values()) == [
        "concluida",
        "interrompida",
    ]


def test_ocr_transcricao_e_llm_usam_o_registrador_do_banco() -> None:
    from seplag_ia.ia.workflow import CheckpointMemoria

    registrador = BancoQueGuarda()
    workflow = api_processamento.montar_workflow_padrao(
        object(),  # type: ignore[arg-type]
        CheckpointMemoria(CifradorDeTeste()),
        ambiente={"OPENAI_API_KEY": "chave-ficticia"},  # nenhuma chamada é feita
        registrador=registrador,
    )
    extrator: Any = workflow._extrator
    cliente: Any = workflow._cliente
    for peca in (extrator._visao, extrator._transcritor, cliente):
        assert peca._registrador is registrador
