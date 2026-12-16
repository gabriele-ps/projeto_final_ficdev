"""Issue #217: o Workflow montado pela API busca fontes no acervo e a minuta sai com citações.

Sem rede: embeddings de saco de palavras e LLM falso. Só dados fictícios.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any
from uuid import uuid4

import pytest
from test_dominio_processamento import CPF_FICTICIO, Cenario, S
from test_ia_rag_busca import DOCS, FalsoBow

from seplag_ia.api import conversas as api_conversas
from seplag_ia.api import processamento as api_processamento
from seplag_ia.api.main import criar_app
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.contratos import CodigoPendencia, CodigoServico, DicionarioResposta, ResultadoProposto
from seplag_ia.dominio.solicitacoes import EntradaSolicitacao
from seplag_ia.ia.extracao import Extrator
from seplag_ia.ia.llm import ErroLLM
from seplag_ia.ia.rag import AcervoCompartilhado
from seplag_ia.ia.solicitacao.classificacao import SaidaClassificacao
from seplag_ia.ia.workflow import CheckpointMemoria, fontes_do_acervo

MINUTA = "Olá, a licença para capacitação está prevista na norma [1].\nAtenciosamente,\nAssistente"
DESCRICAO = f"Licença do servidor para capacitação profissional. CPF {CPF_FICTICIO}."
CAMPOS = {"matricula": "123456", "tipo_licenca": "capacitação"}  # sem pendências
CLASSE = SaidaClassificacao(codigo="SEP07", confianca=0.9, justificativa="capacitação")


def _rodar(docs: Any, roteiro: list[Any]) -> tuple[DicionarioResposta, FalsoBow, Cenario]:
    cen, cliente = Cenario(), FalsoBow(roteiro)
    workflow = api_processamento.montar_workflow(
        cen.porta,
        CheckpointMemoria(CifradorDeTeste()),
        Extrator(),
        cliente,
        AcervoCompartilhado(lambda: docs),
    )
    entrada = EntradaSolicitacao(servico="SEP07", descricao=DESCRICAO, campos=CAMPOS, anexo_ids=())
    criada = cen.solicitacoes.criar(cen.usuario, entrada, uuid4().hex)
    registro = cen.persistencia.obter_por_protocolo(criada.detalhe.resumo.protocolo)
    assert registro is not None
    sid = registro.id
    resultado = workflow.executar(sid, motivo="criacao")
    assert resultado.status == "concluida" and cen.situacao(sid) is S.AGUARDANDO_REVISAO
    assert resultado.dicionario is not None
    return resultado.dicionario, cliente, cen


def test_minuta_sai_com_citacao_do_acervo() -> None:
    dicionario, cliente, _ = _rodar(DOCS, [CLASSE, MINUTA])
    assert dicionario.resultado_proposto is ResultadoProposto.ORIENTACAO_FORNECIDA
    assert "[1]" in dicionario.minuta_resposta
    assert [f.indice for f in dicionario.fontes] == list(range(1, len(dicionario.fontes) + 1))
    assert dicionario.fontes[0].documento_id == "SEP07-DOC-001"
    assert dicionario.fontes[0].url.startswith("https://") and dicionario.fontes[0].trecho
    assert CPF_FICTICIO not in repr(cliente.chamadas)  # nem nos embeddings nem na minuta


def test_fontes_so_do_servico_vigentes_e_autorizadas() -> None:
    dicionario, _, _ = _rodar(DOCS, [CLASSE, MINUTA])
    ids = {f.documento_id for f in dicionario.fontes}
    assert ids <= {"SEP07-DOC-001", "SEP07-DOC-002"}  # sem SEP01, revogado nem não autorizado


def test_sem_evidencia_encaminha_humano_sem_fontes() -> None:
    so_de_outro_servico = [d for d in DOCS if d.documento_id == "SEP01-DOC-001"]
    dicionario, _, _ = _rodar(so_de_outro_servico, [CLASSE])
    assert dicionario.fontes == [] and "[1]" not in dicionario.minuta_resposta
    assert dicionario.resultado_proposto is ResultadoProposto.ENCAMINHAR_HUMANO
    assert [p.codigo for p in dicionario.pendencias] == [CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE]


def test_servico_geral_busca_em_todo_o_acervo() -> None:
    acervo, cliente = AcervoCompartilhado(lambda: DOCS), FalsoBow()
    buscar = fontes_do_acervo(lambda: acervo.buscador(cliente))
    consulta = "posse do servidor em 30 dias da nomeação"
    assert buscar(CodigoServico.GERAL, consulta)[0].documento_id == "SEP01-DOC-001"
    assert all(f.documento_id != "SEP01-DOC-001" for f in buscar(CodigoServico.SEP07, consulta))


def test_minuta_sem_citacao_vale_como_sem_evidencia() -> None:
    """O LLM não citou porque os trechos não respondem: nada de orientação sem fonte (RN06)."""
    inventada = "Olá, sua licença é de 90 dias.\nAtenciosamente,\nAssistente"
    dicionario, cliente, _ = _rodar(DOCS, [CLASSE, inventada])
    assert cliente.chamadas[-1].operacao == "completar"  # a minuta foi pedida, e não aproveitada
    assert "90 dias" not in dicionario.minuta_resposta and dicionario.fontes == []
    assert dicionario.resultado_proposto is ResultadoProposto.ENCAMINHAR_HUMANO
    assert [p.codigo for p in dicionario.pendencias] == [CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE]


class Instavel(FalsoBow):
    """Os embeddings falham na chamada ``falha_em`` (a partir dela, se ``sempre``)."""

    def __init__(self, falha_em: int, sempre: bool = False, **kw: Any) -> None:
        super().__init__(**kw)
        self.falha_em, self.sempre, self.pedidos = falha_em, sempre, 0

    def embeddings(self, textos: Any, *, modelo: Any = None) -> Any:
        self.pedidos += 1
        if self.pedidos == self.falha_em or (self.sempre and self.pedidos > self.falha_em):
            raise ErroLLM("APIConnectionError")
        return super().embeddings(textos, modelo=modelo)


def _acervo_ilegivel() -> Any:
    raise KeyError("titulo")  # JSON válido, mas sem um campo obrigatório


@pytest.mark.parametrize("caso", ["openai_fora", "acervo_ilegivel"])
def test_falha_da_busca_nao_trava_o_pedido(caso: str, caplog: pytest.LogCaptureFixture) -> None:
    cen, cliente = Cenario(), Instavel(1, sempre=True, roteiro=[CLASSE])
    acervo = AcervoCompartilhado((lambda: DOCS) if caso == "openai_fora" else _acervo_ilegivel)
    workflow = api_processamento.montar_workflow(
        cen.porta, CheckpointMemoria(CifradorDeTeste()), Extrator(), cliente, acervo
    )
    sid, _ = cen.nova()
    with caplog.at_level(logging.WARNING):
        assert workflow.executar(sid, motivo="criacao").status == "concluida"
    assert cen.situacao(sid) is S.AGUARDANDO_REVISAO
    (registro,) = [r for r in caplog.records if r.message == "falha_busca_fontes"]
    esperado = "APIConnectionError" if caso == "openai_fora" else "KeyError"
    assert registro.dados == {"erro_tipo": esperado}  # type: ignore[attr-defined]


def test_acervo_indexado_uma_vez_mesmo_com_consultas_simultaneas() -> None:
    cargas: list[int] = []

    def carregar() -> Any:
        cargas.append(1)
        time.sleep(0.02)  # tempo para as outras threads chegarem durante a montagem
        return DOCS

    acervo, largada = AcervoCompartilhado(carregar), threading.Barrier(8)

    def consultar() -> None:
        largada.wait()
        acervo.buscador(FalsoBow())

    threads = [threading.Thread(target=consultar) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert cargas == [1]


def test_falha_na_indexacao_nao_fica_guardada_nem_repete_o_que_ja_foi_pago() -> None:
    direto = FalsoBow()
    AcervoCompartilhado(lambda: DOCS).buscador(direto)
    cliente, acervo = Instavel(2), AcervoCompartilhado(lambda: DOCS)
    with pytest.raises(ErroLLM):
        acervo.buscador(cliente)
    buscador = acervo.buscador(cliente)
    assert cliente.pedidos == len(direto.chamadas) + 1  # só a chamada que falhou foi refeita
    assert buscador.buscar("licença para capacitação").encontrado


def test_criar_app_usa_o_mesmo_acervo_no_chat_e_no_workflow(monkeypatch: pytest.MonkeyPatch) -> None:
    recebidos: dict[str, Any] = {}
    monkeypatch.setenv("OPENAI_API_KEY", "chave-ficticia")
    monkeypatch.setattr(
        api_conversas,
        "montar_servico_chat_padrao",
        lambda banco, acervo: recebidos.update(chat=acervo) or object(),
    )
    monkeypatch.setattr(
        api_processamento,
        "montar_workflow_padrao",
        lambda porta, ck, *, registrador, acervo, ferramentas: recebidos.update(workflow=acervo) or object(),
    )
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste"}))
    assert recebidos == {}  # nada é indexado ao subir a API
    app.state.assistente._obter()
    app.state.processamento._obter_workflow()
    assert isinstance(recebidos["chat"], AcervoCompartilhado) and recebidos["chat"] is recebidos["workflow"]
