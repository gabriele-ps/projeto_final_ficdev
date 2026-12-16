"""Gabarito completo e calibração da avaliação (#61), sem LLM e sem rede."""

from __future__ import annotations

import json
from collections import Counter

from seplag_ia.ia.avaliacao import ItemGabarito, ResultadoPergunta, avaliar, gerar_gabarito_reduzido
from seplag_ia.ia.avaliacao.calibracao import melhores, varrer
from seplag_ia.ia.avaliacao.executor import ClienteLexical, idf_do_acervo, montar_rag
from seplag_ia.ia.avaliacao.gabarito import (
    ARQUIVO_GABARITO_COMPLETO,
    DIRETORIO_ACERVO,
    SERVICOS_COMPLETO,
    carregar_gabarito_completo,
    carregar_nao_autorizados,
    gerar_gabarito_completo,
)
from seplag_ia.ia.avaliacao.metricas import intervalo_wilson
from seplag_ia.ia.rag.busca import Sinal


def test_gabarito_completo_versionado_igual_ao_gerado():
    assert carregar_gabarito_completo() == gerar_gabarito_completo()
    assert ARQUIVO_GABARITO_COMPLETO.exists() and gerar_gabarito_reduzido()  # o reduzido continua valendo


def test_gabarito_completo_cobre_as_metas_da_issue():
    g = carregar_gabarito_completo()
    assert len(g) >= 60
    assert len({i.id for i in g}) == len(g)
    respondiveis = Counter(i.servico for i in g if i.respondivel)
    assert set(respondiveis) == set(SERVICOS_COMPLETO)  # 10 serviços + GERAL
    assert all(n >= 5 for n in respondiveis.values())
    sem_resposta = [i for i in g if not i.respondivel]
    assert len(sem_resposta) >= 15
    assert {"sem_resposta_acervo", "fora_do_escopo"} <= {i.categoria for i in sem_resposta}
    perguntas = {i.pergunta for i in sem_resposta}
    assert "previsão do tempo em Cuiabá" in perguntas
    # variações que compartilham palavras com o acervo (tempo, prazo, Cuiabá, servidor)
    juntas = " ".join(perguntas).casefold()
    assert all(p in juntas for p in ("tempo", "prazo", "cuiabá", "servidor"))


def test_documentos_esperados_existem_e_sao_autorizados():
    nao_autorizados = carregar_nao_autorizados()
    assert len(nao_autorizados) == 32
    ids = set()
    for caminho in DIRETORIO_ACERVO.glob("*.json"):
        ids |= {d["id"] for d in json.loads(caminho.read_text(encoding="utf-8"))["documentos"]}
    for i in carregar_gabarito_completo():
        assert (i.respondivel) == bool(i.documentos_esperados), i.id
        for d in i.documentos_esperados:
            assert d in ids and d not in nao_autorizados, (i.id, d)


def test_intervalo_de_wilson():
    assert intervalo_wilson(0, 0) is None
    baixo, alto = intervalo_wilson(9, 10)
    assert 0.55 < baixo < 0.60 and 0.97 < alto < 0.99
    assert intervalo_wilson(10, 10)[1] == 1.0


# ------------------------------------------------------------------ calibração com sinais gravados


SINAL_A = Sinal(similaridade=0.5, cobertura=1.0, termos_cobertos=3)
SINAL_B = Sinal(similaridade=0.2, cobertura=0.67, termos_cobertos=2)


def _item(id_: str, pergunta: str, respondivel: bool) -> ItemGabarito:
    return ItemGabarito(
        id=id_, servico="GERAL", pergunta=pergunta, respondivel=respondivel,
        documentos_esperados=("D",) if respondivel else (), resposta_esperada="",
    )  # fmt: skip


def test_varredura_e_melhores():
    gabarito = [_item("A", "licença capacitação servidor", True), _item("B", "previsão tempo Cuiabá", False)]
    resultados = {
        "A": ResultadoPergunta(
            id="A", documentos_recuperados=("D",), recusou=False, sinais=(SINAL_A,)
        ),
        "B": ResultadoPergunta(
            id="B", documentos_recuperados=(), recusou=True, sinais=(SINAL_B,)
        ),
    }  # fmt: skip
    combinacoes = varrer(
        gabarito, resultados, similaridades=(0.35,), minimas=(0.0, 0.3), coberturas=(0.6,), min_termos=(2,)
    )
    por_minimo = {c.limiar_similaridade_minima: c for c in combinacoes}
    assert por_minimo[0.0].recusa_correta == 0.0  # sem piso, a cobertura deixa o clima passar
    assert por_minimo[0.3].recusa_correta == 1.0 and por_minimo[0.3].recusa_indevida == 0.0
    assert [c.limiar_similaridade_minima for c in melhores(combinacoes)] == [0.3]


def test_modo_sem_custo_e_deterministico_e_ignora_nao_autorizados():
    idf = idf_do_acervo()
    assert idf["servid"] < max(idf.values())  # termo frequente no acervo pesa menos que o mais raro
    assert min(idf.values()) > 0
    rag = montar_rag(ClienteLexical((), idf=idf))
    assert not set(rag.textos_por_documento) & carregar_nao_autorizados()
    assert len(rag.textos_por_documento) == 128

    def responder(item):
        busca = rag.buscador.buscar(item.pergunta)
        return ResultadoPergunta(
            id=item.id, documentos_recuperados=(), recusou=not busca.encontrado, sinais=tuple(busca.sinais)
        )

    gabarito = [_item("CLIMA", "previsão do tempo em Cuiabá", False)]
    relatorio = avaliar(gabarito, responder, rag.textos_por_documento, modo="falso")
    assert relatorio.metricas["recusa_correta"].valor == 1.0
