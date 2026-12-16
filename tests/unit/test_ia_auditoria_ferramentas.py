"""Auditoria das ferramentas acionadas em ``audit.chamada_ferramenta`` (#280; RF12).

Sem LLM real (``ClienteFalso``) e sem banco: o registrador em memória recebe as linhas; o Postgres
está em ``tests/integration/test_ia_auditoria_ferramentas_banco.py``. Dados fictícios.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

import pytest
from test_ia_rag_busca import DOCS, FalsoBow  # mesmo diretório (rootdir no sys.path)
from test_ia_workflow_processar import AUDIO, IMAGEM, VisaoInstavel, checkpoint, montar, wf

from seplag_ia.api.conversas import AssistenteChat
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.conversas import ServicoConversas
from seplag_ia.dominio.conversas_memoria import RepositorioConversasEmMemoria
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_modelos import EntradaSolicitacao
from seplag_ia.ia.agente import EntradaChat, MotorRag, ServicoChat
from seplag_ia.ia.ferramentas import CodigoErroFerramenta, ConsultarAndamento, ErroFerramenta
from seplag_ia.ia.ferramentas.auditoria import (
    ChamadaFerramenta,
    RegistradorFerramentasLog,
    RegistradorFerramentasMemoria,
    auditando_ferramentas,
    chamar_auditada,
    codigo_do_erro,
    registrar_chamada,
)
from seplag_ia.ia.ferramentas.auditoria_postgres import (
    RegistradorFerramentasPostgres,
    registrador_ferramentas_padrao,
)
from seplag_ia.ia.llm import ClienteFalso
from seplag_ia.ia.llm.registro import na_execucao
from seplag_ia.ia.rag import BuscadorMemoria, Indexador, RepositorioChunksMemoria
from seplag_ia.ia.workflow import ExecucaoAgente

CPF = "529.982.247-25"
EXECUCAO = uuid4()


@contextmanager
def auditando() -> Iterator[RegistradorFerramentasMemoria]:
    destino = RegistradorFerramentasMemoria()
    with na_execucao(EXECUCAO), auditando_ferramentas(destino):
        yield destino


def _linhas(destino: RegistradorFerramentasMemoria) -> list[tuple[str, str, int]]:
    return [(c.ferramenta, c.status, c.tentativa) for c in destino.chamadas]


# ------------------------------------------------------------------ a linha


def test_linha_so_aceita_metadados() -> None:
    ok = ChamadaFerramenta(
        EXECUCAO, "buscar_acervo", "ok", entrada={"id": uuid4(), "tipo": "image/png", "n": 2, "x": None}
    )
    assert isinstance(ok.entrada, dict) and isinstance(ok.entrada["id"], str)
    for entrada in ({"consulta": "Meu CPF é " + CPF}, {"texto": "licença prêmio"}, {"b": b"bytes"}):
        with pytest.raises(ValueError):
            ChamadaFerramenta(EXECUCAO, "buscar_acervo", "ok", entrada=entrada)


@pytest.mark.parametrize(
    "trocas",
    [{"ferramenta": "Buscar Acervo"}, {"status": "tempo_esgotado"}, {"tentativa": 0}, {"latencia_ms": -1}],
)
def test_linha_recusa_o_que_o_banco_recusa(trocas: dict[str, Any]) -> None:
    base: dict[str, Any] = {"execucao_id": EXECUCAO, "ferramenta": "buscar_acervo", "status": "ok"}
    with pytest.raises(ValueError):
        ChamadaFerramenta(**{**base, **trocas})


def test_sem_execucao_ou_sem_destino_nao_registra() -> None:
    destino = RegistradorFerramentasMemoria()
    with auditando_ferramentas(destino):
        registrar_chamada("buscar_acervo", status="ok")  # fora de na_execucao
    with na_execucao(EXECUCAO):
        registrar_chamada("buscar_acervo", status="ok")  # sem destino
    assert destino.chamadas == []


def test_ok_erro_e_timeout_com_o_codigo_e_a_excecao_intacta() -> None:
    def falha(codigo: CodigoErroFerramenta) -> Any:
        raise ErroFerramenta(codigo)

    class TempoEsgotado(Exception):
        codigo = "TEMPO_ESGOTADO"

    def tempo() -> Any:
        raise TempoEsgotado

    with auditando() as destino:
        assert chamar_auditada("consultar_andamento", lambda: 7, resumir=lambda r: {"n": r}) == 7
        with pytest.raises(ErroFerramenta):
            chamar_auditada("consultar_andamento", lambda: falha(CodigoErroFerramenta.NAO_ENCONTRADO))
        with pytest.raises(TempoEsgotado):
            chamar_auditada("extrair_arquivo", tempo, tentativa=2)
    assert _linhas(destino) == [
        ("consultar_andamento", "ok", 1),
        ("consultar_andamento", "erro", 1),
        ("extrair_arquivo", "timeout", 2),
    ]
    assert [c.saida for c in destino.chamadas] == [
        {"n": 7},
        {"erro": "NAO_ENCONTRADO"},
        {"erro": "TEMPO_ESGOTADO"},
    ]
    assert all(c.execucao_id == EXECUCAO and c.latencia_ms is not None for c in destino.chamadas)


def test_codigo_do_erro_nunca_leva_a_mensagem() -> None:
    assert codigo_do_erro(ValueError(f"CPF {CPF}")) == "ValueError"
    assert codigo_do_erro(type("E", (Exception,), {"tipo": "RateLimitError"})()) == "RateLimitError"


def test_falha_da_auditoria_nunca_derruba_a_ferramenta() -> None:
    class Quebrado:
        def registrar(self, chamada: ChamadaFerramenta) -> None:
            raise ConnectionError("banco fora")

    with na_execucao(EXECUCAO), auditando_ferramentas(Quebrado()):
        assert chamar_auditada("buscar_acervo", lambda: 1, resumir=lambda r: {"t": "texto livre"}) == 1
        assert chamar_auditada("buscar_acervo", lambda: 2, resumir=lambda r: 1 / 0) == 2  # resumo quebrado


class BancoFora:
    @contextmanager
    def transacao(self) -> Iterator[Any]:
        raise ConnectionError("banco fora do ar")
        yield


def test_postgres_fora_do_ar_entrega_a_reserva() -> None:
    reserva = RegistradorFerramentasMemoria()
    chamada = ChamadaFerramenta(EXECUCAO, "buscar_acervo", "ok")
    RegistradorFerramentasPostgres(BancoFora(), reserva=reserva).registrar(chamada)  # type: ignore[arg-type]
    assert reserva.chamadas == [chamada]
    assert isinstance(registrador_ferramentas_padrao(None), RegistradorFerramentasLog)


def test_modo_sem_banco_vai_para_o_log(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO", logger="seplag_ia.ia.ferramentas")
    RegistradorFerramentasLog().registrar(ChamadaFerramenta(EXECUCAO, "buscar_acervo", "erro"))
    assert [r.getMessage() for r in caplog.records] == ["chamada_ferramenta"]


# ------------------------------------------------------------------ Workflow


def test_workflow_registra_cada_ferramenta_na_execucao() -> None:
    porta = montar()  # imagem + texto
    destino = RegistradorFerramentasMemoria()
    r = wf(porta, ferramentas=destino).executar(porta.dados.solicitacao_id)
    assert r.status == "concluida"
    assert _linhas(destino) == [
        ("extrair_arquivo", "ok", 1),
        ("extrair_arquivo", "ok", 1),
        ("buscar_acervo", "ok", 1),
        ("gerar_dicionario", "ok", 1),
        ("encaminhar_revisao", "ok", 1),
    ]
    assert {c.execucao_id for c in destino.chamadas} == {UUID(r.execucao_id)}
    imagem = destino.chamadas[0]
    assert imagem.entrada == {
        "etapa": "extrair", "rodada": 1, "anexo_id": str(IMAGEM), "tipo": "image/png", "bytes": 11
    }  # fmt: skip
    assert destino.chamadas[2].saida == {"fontes": 1, "documentos": ["doc-1"]}
    dicionario = destino.chamadas[3].saida
    assert dicionario is not None and dicionario["resultado_proposto"] == "orientacao_fornecida"
    assert "matricula" in dicionario["campos_extraidos"]
    texto = json.dumps([c.metadados_log() for c in destino.chamadas], ensure_ascii=False)
    assert "123456" not in texto and "Matrícula" not in texto and "licença" not in texto  # sem conteúdo


def test_workflow_registra_cada_tentativa_e_o_audio() -> None:
    porta = montar(anexos=(IMAGEM,))
    destino = RegistradorFerramentasMemoria()
    wf(porta, visao=VisaoInstavel(falhas=2), ferramentas=destino).executar(porta.dados.solicitacao_id)
    assert _linhas(destino)[:3] == [
        ("extrair_arquivo", "erro", 1),
        ("extrair_arquivo", "erro", 2),
        ("extrair_arquivo", "ok", 3),
    ]
    assert destino.chamadas[0].saida == {"erro": "FALHA_EXTERNA"}

    audio = montar(anexos=(AUDIO,))
    destino_audio = RegistradorFerramentasMemoria()
    wf(audio, ferramentas=destino_audio).executar(audio.dados.solicitacao_id)
    assert destino_audio.chamadas[0].ferramenta == "transcrever_audio"


def test_retomada_nao_registra_etapa_reaproveitada() -> None:
    ck = checkpoint()
    porta = montar(anexos=(IMAGEM,))
    tempos = iter([0.0] * 6 + [999.0] * 50)
    wf(porta, checkpoint=ck, relogio=lambda: next(tempos), prazo_total_s=100).executar(
        porta.dados.solicitacao_id, motivo="criacao"
    )
    destino = RegistradorFerramentasMemoria()
    r = wf(porta, checkpoint=ck, ferramentas=destino).executar(porta.dados.solicitacao_id)
    assert r.status == "concluida"
    assert [c.ferramenta for c in destino.chamadas] == [
        "buscar_acervo",
        "gerar_dicionario",
        "encaminhar_revisao",
    ]


def test_workflow_segue_com_a_auditoria_quebrada() -> None:
    class Quebrado:
        def registrar(self, chamada: ChamadaFerramenta) -> None:
            raise ConnectionError("banco fora")

    porta = montar()
    assert wf(porta, ferramentas=Quebrado()).executar(porta.dados.solicitacao_id).status == "concluida"


# ------------------------------------------------------------------ chat


@pytest.fixture
def buscador() -> BuscadorMemoria:
    repo = RepositorioChunksMemoria()
    bow = FalsoBow()
    Indexador(bow, repo).indexar(DOCS)
    return BuscadorMemoria(repo, bow)


def test_busca_do_chat_registra_t1_sem_a_pergunta(buscador: BuscadorMemoria) -> None:
    servico = ServicoChat(
        MotorRag(buscador, ClienteFalso(["A licença para capacitação é concedida [1]."])),
        ClienteFalso(padrao="Título"),
        carregar_catalogo(),
    )
    with auditando() as destino:
        servico.responder(
            EntradaChat(conversa_id=uuid4(), texto=f"Licença para capacitação? CPF {CPF}", tags=["SEP07"])
        )
    [busca] = destino.chamadas
    assert (busca.ferramenta, busca.status) == ("buscar_acervo", "ok")
    assert busca.entrada == {
        "tamanho_consulta": busca.entrada["tamanho_consulta"],
        "servicos": ["SEP07"],
        "k": 6,
    }
    assert busca.saida is not None and busca.saida["encontrado"] is True
    assert "SEP07-DOC-001" in busca.saida["documentos"]
    assert CPF not in json.dumps(busca.metadados_log())


def test_consultar_andamento_registra_sem_o_protocolo() -> None:
    p = PersistenciaSolicitacoesEmMemoria()
    svc = ServicoSolicitacoes(p, p.anexos(), carregar_catalogo(), CifradorDeTeste())
    ana = uuid4()
    protocolo = svc.criar(ana, EntradaSolicitacao(servico="SEP07", descricao="Pedido fictício"), "k").detalhe
    numero = protocolo.resumo.protocolo
    t3 = ConsultarAndamento(svc, ana, [f"como está o {numero}?"])
    with auditando() as destino:
        t3(numero)
        t3()
        with pytest.raises(ErroFerramenta):
            t3("SEPLAG-2026-999999")  # sem fundamento
    assert _linhas(destino) == [("consultar_andamento", "ok", 1)] * 2 + [("consultar_andamento", "erro", 1)]
    assert destino.chamadas[0].saida == {
        "tipo": "andamento", "situacao": "recebida", "eventos": 1, "pendencias": 0,
        "resposta_disponivel": False,
    }  # fmt: skip
    assert destino.chamadas[1].saida == {"tipo": "lista", "protocolos": 1, "total": 1}
    assert destino.chamadas[2].saida == {"erro": "ARGUMENTO_INVALIDO"}
    assert [c.entrada for c in destino.chamadas] == [
        {"com_protocolo": True, "chamada": 1},
        {"com_protocolo": False, "chamada": 2},
        {"com_protocolo": True, "chamada": 3},
    ]
    assert numero not in json.dumps([c.metadados_log() for c in destino.chamadas])


def test_assistente_liga_as_ferramentas_a_execucao_do_chat() -> None:
    p = PersistenciaSolicitacoesEmMemoria()
    svc = ServicoSolicitacoes(p, p.anexos(), carregar_catalogo(), CifradorDeTeste())
    uid = uuid4()
    svc.criar(uid, EntradaSolicitacao(servico="SEP07", descricao="Pedido fictício"), "k")
    execucoes: list[ExecucaoAgente] = []
    destino = RegistradorFerramentasMemoria()
    assistente = AssistenteChat(
        ServicoChat(MotorRag(None, ClienteFalso()), ClienteFalso(padrao="Título"), carregar_catalogo()),  # type: ignore[arg-type]
        registrar_execucao=lambda e, _cid: execucoes.append(e),
        andamento=svc,
        registrar_ferramentas=destino,
    )
    conversas = ServicoConversas(RepositorioConversasEmMemoria(), CifradorDeTeste())
    turno = conversas.preparar_turno(uid, conversas.criar(uid).id, "Como está meu pedido?")
    assistente.responder(turno)
    assert _linhas(destino) == [("consultar_andamento", "ok", 1)]
    assert destino.chamadas[0].execucao_id == execucoes[-1].id and execucoes[-1].passos == 1
