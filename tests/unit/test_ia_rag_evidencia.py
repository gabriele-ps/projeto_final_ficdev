"""Política de evidência v2 do RAG (#61): cobertura de termos só conta junto com similaridade mínima.

Sem LLM e sem rede. O caso de origem é "previsão do tempo em Cuiabá": 2 dos 3 termos ("tempo" e
"cuiabá") aparecem no acervo, e a política antiga (similaridade OU cobertura) respondia como se
houvesse fonte.
"""

from __future__ import annotations

import pytest
from test_ia_rag_busca import _doc  # mesmo diretório (rootdir no sys.path)
from test_ia_rag_postgres import _BancoFalso, _linha

from seplag_ia.ia.avaliacao.executor import ClienteLexical
from seplag_ia.ia.rag import Indexador, RepositorioChunksMemoria
from seplag_ia.ia.rag.busca import (
    LIMIAR_SIMILARIDADE_MINIMA_PADRAO,
    MIN_TERMOS_COBERTOS_PADRAO,
    BuscadorMemoria,
    fundir_rrf,
    tem_evidencia,
    termos,
)
from seplag_ia.ia.rag.postgres import BuscadorPostgres, chunk_da_linha

FalsoBow = ClienteLexical  # saco de palavras com 512 dimensões: sem colisões que inflem a similaridade
POLITICA_V1 = {"limiar_similaridade_minima": 0.0, "min_termos_cobertos": 0}
PREVISAO = "previsão do tempo em Cuiabá"
TEXTO_COM_TERMOS = (
    "A progressão vertical do servidor efetivo considera o tempo de serviço no cargo, a avaliação anual "
    "de desempenho, o interstício mínimo, a titulação, os cursos de capacitação concluídos e a lotação em "
    "Cuiabá ou no interior, conforme a tabela da carreira e os requisitos do plano de cargos, além da "
    "publicação do resultado no diário oficial, do prazo para recurso administrativo, da homologação pela "
    "comissão gestora, do enquadramento na classe seguinte e do efeito financeiro na folha de pagamento."
)


def avaliar(sim: float, cob: float, n_termos: int = 3, **kw) -> bool:
    kw = {
        "limiar_similaridade": 0.35,
        "limiar_cobertura": 0.6,
        "limiar_similaridade_minima": LIMIAR_SIMILARIDADE_MINIMA_PADRAO,
        "min_termos_cobertos": MIN_TERMOS_COBERTOS_PADRAO,
        **kw,
    }
    return tem_evidencia(sim, cob, n_termos, **kw)


@pytest.mark.parametrize(
    ("sim", "cob", "n_termos", "esperado"),
    [
        (0.36, 0.0, 3, True),  # similaridade forte vale sozinha
        (0.10, 1.0, 3, False),  # cobertura total sem proximidade semântica: não é evidência
        (0.20, 0.67, 3, False),  # abaixo do piso de similaridade
        (0.31, 0.67, 3, True),  # piso + cobertura 2/3 + 2 termos
        (0.31, 0.5, 4, False),  # cobertura abaixo do limiar
        (0.31, 1.0, 1, False),  # um termo só (1/1) não basta: precisa de 2 termos distintos
        (0.34, 0.59, 3, False),
    ],
)
def test_politica_v2(sim, cob, n_termos, esperado):
    assert avaliar(sim, cob, n_termos) is esperado


def test_politica_v1_equivale_a_similaridade_ou_cobertura():
    assert tem_evidencia(0.1, 0.6, 3, limiar_similaridade=0.35, limiar_cobertura=0.6) is True
    assert tem_evidencia(0.1, 0.59, 3, limiar_similaridade=0.35, limiar_cobertura=0.6) is False


def test_fundir_rrf_mantem_os_sinais_mesmo_sem_evidencia():
    item = chunk_da_linha(_linha("D-c0001", TEXTO_COM_TERMOS))
    r = fundir_rrf(
        [item],
        [item],
        {"D-c0001": 0.2},
        {"D-c0001": 0.67},
        k=5,
        limiar_similaridade=0.35,
        limiar_cobertura=0.6,
        n_termos=3,
        limiar_similaridade_minima=0.30,
        min_termos_cobertos=2,
    )
    assert not r.encontrado and r.encontrados == []
    assert [(s.similaridade, s.cobertura, s.termos_cobertos) for s in r.sinais] == [(0.2, 0.67, 2)]


# ------------------------------------------------------------------ BuscadorMemoria


def _repo_memoria() -> RepositorioChunksMemoria:
    repo = RepositorioChunksMemoria()
    docs = [
        _doc("SEP06-DOC-001", TEXTO_COM_TERMOS, ("SEP06",)),
        _doc("SEP07-DOC-001", "Licença para qualificação profissional: o servidor efetivo pode se afastar."),
        _doc("SEP03-DOC-001", "O holerite fica no Portal do Servidor, com a matrícula e a senha inicial."),
    ]
    Indexador(FalsoBow(), repo).indexar(docs)
    return repo


def test_previsao_do_tempo_em_cuiaba_sem_evidencia_na_memoria_e_com_na_politica_antiga():
    repo = _repo_memoria()
    assert termos(PREVISAO) == ["previs", "tempo", "cuiaba"]
    v2 = BuscadorMemoria(repo, FalsoBow()).buscar(PREVISAO)
    assert not v2.encontrado and v2.encontrados == []
    assert max(s.cobertura for s in v2.sinais) == pytest.approx(2 / 3, abs=1e-3)  # a cobertura passaria na v1
    v1 = BuscadorMemoria(repo, FalsoBow(), **POLITICA_V1).buscar(PREVISAO)
    assert v1.encontrado, "a política antiga deixava a pergunta fora do escopo passar pela cobertura"


def test_pergunta_do_acervo_tem_evidencia_na_memoria():
    r = BuscadorMemoria(_repo_memoria(), FalsoBow()).buscar(
        "onde vejo o holerite e a senha inicial do portal"
    )
    assert r.encontrado and r.encontrados[0].item.chunk.documento_id == "SEP03-DOC-001"


# ------------------------------------------------------------------ BuscadorPostgres (banco falso)


def test_mesma_regra_no_postgres():
    # O índice devolve o trecho com as palavras "tempo" e "Cuiabá" e similaridade baixa (0,2).
    linha = _linha("SEP06-DOC-001-c0001", TEXTO_COM_TERMOS, similaridade=0.2)
    v2 = BuscadorPostgres(_BancoFalso([linha], [{**linha, "pontos": 0.1}]), FalsoBow())  # type: ignore[arg-type]
    r = v2.buscar(PREVISAO)
    assert not r.encontrado and r.encontrados == []
    assert r.sinais[0].termos_cobertos == 2 and r.sinais[0].similaridade == 0.2
    v1 = BuscadorPostgres(_BancoFalso([linha], [{**linha, "pontos": 0.1}]), FalsoBow(), **POLITICA_V1)  # type: ignore[arg-type]
    assert v1.buscar(PREVISAO).encontrado


def test_postgres_pergunta_do_acervo_com_similaridade_alta():
    linha = _linha("SEP03-DOC-001-c0001", "O holerite fica no Portal do Servidor", similaridade=0.62)
    r = BuscadorPostgres(_BancoFalso([linha], []), FalsoBow()).buscar("onde vejo o holerite?")  # type: ignore[arg-type]
    assert r.encontrado and r.encontrados[0].similaridade == 0.62
