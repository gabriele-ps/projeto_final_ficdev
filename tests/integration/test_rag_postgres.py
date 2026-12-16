"""Índice do RAG no Postgres (#282): indexar sem duplicar, buscar só o autorizado, curadoria ao vivo.

Banco descartável com as migrações (``conftest.py``), papel ``seplag_app`` como a API, documentos e
textos fictícios e embeddings falsos de "saco de palavras" com 1536 posições (sem rede).
"""

from __future__ import annotations

import hashlib
import logging
import zlib
from collections.abc import Iterator

import psycopg
import pytest

from seplag_ia.core.banco import Banco
from seplag_ia.ia.llm import ClienteFalso
from seplag_ia.ia.rag import AcervoCompartilhado, BuscadorPostgres, DocumentoAcervo
from seplag_ia.ia.rag.busca import termos

pytestmark = pytest.mark.integration

AUTORIZADO, PENDENTE, REVOGADO, SEM_VERSAO, FORA = (
    "SEP07-DOC-801",
    "SEP07-DOC-802",
    "SEP07-DOC-803",
    "SEP07-DOC-804",
    "SEP07-DOC-899",
)
OUTRO_SERVICO = "SEP01-DOC-801"


class Bow1536(ClienteFalso):
    """Embeddings de saco de palavras com a dimensão de ``rag.chunk`` (1536)."""

    def embeddings(self, textos, *, modelo=None):
        resposta = super().embeddings(textos, modelo=modelo)
        vetores = []
        for texto in self.chamadas[-1].textos:
            vetor = [0.0] * 1536
            for termo in termos(texto):
                vetor[zlib.crc32(termo.encode()) % 1536] += 1.0
            vetores.append(vetor or [1.0])
        return resposta.model_copy(update={"vetores": vetores})

    def textos_enviados(self) -> int:
        return sum(len(c.textos) for c in self.chamadas if c.operacao == "embeddings")


def _doc(doc_id: str, texto: str, servicos: tuple[str, ...] = ("SEP07",)) -> DocumentoAcervo:
    return DocumentoAcervo(
        documento_id=doc_id,
        titulo=f"Norma fictícia {doc_id}",
        url=f"https://acervo.example.com/{doc_id}",
        data_acesso="2026-12-16",
        texto=texto,
        servicos=servicos,
    )


DOCS = [
    _doc(AUTORIZADO, "[Art. 1º] A licença para capacitação do servidor fictício dura até três meses."),
    _doc(PENDENTE, "[Art. 1º] Licença para capacitação: regra que o curador ainda não liberou."),
    _doc(REVOGADO, "[Art. 1º] Licença prêmio por assiduidade do servidor fictício, regra antiga."),
    _doc(SEM_VERSAO, "[Art. 1º] Documento sem arquivo baixado sobre licença para capacitação."),
    _doc(FORA, "[Art. 1º] Documento que não está no banco, sobre licença para capacitação."),
    _doc(OUTRO_SERVICO, "[Art. 2º] A posse do servidor fictício ocorre em até trinta dias.", ("SEP01",)),
]


def _versao(c: psycopg.Connection, doc: str, numero: int) -> None:
    conteudo = f"{doc} {numero}".encode()
    arquivo = c.execute(
        "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado)"
        " VALUES (%s, 'application/pdf', %s, %s, 'acervo') RETURNING id",
        (hashlib.sha256(conteudo).hexdigest(), len(conteudo), conteudo),
    ).fetchone()[0]
    c.execute("UPDATE silver.documento_versao SET ativa = false WHERE documento_id = %s", (doc,))
    c.execute(
        "INSERT INTO silver.documento_versao (documento_id, versao, arquivo_id, url_final, status_extracao,"
        " id_execucao) SELECT id, %s, %s, url, 'extraido', id_execucao FROM silver.documento WHERE id = %s",
        (numero, arquivo, doc),
    )


def _autorizar(c: psycopg.Connection, doc: str, sim: bool = True) -> None:
    if not sim:
        c.execute(
            "UPDATE silver.documento SET autorizado = false, autorizado_por = NULL, autorizado_em = NULL,"
            " versao_autorizada_id = NULL WHERE id = %s",
            (doc,),
        )
        return
    c.execute(
        "WITH u AS (INSERT INTO app.usuario (nome_exibicao) VALUES ('Curador Fictício') RETURNING id)"
        " UPDATE silver.documento SET autorizado = true, autorizado_por = u.id, autorizado_em = now(),"
        " versao_autorizada_id = (SELECT id FROM silver.documento_versao WHERE documento_id = %s AND ativa)"
        " FROM u WHERE silver.documento.id = %s",
        (doc, doc),
    )


@pytest.fixture
def banco(url_repositorios: str, dono: psycopg.Connection) -> Iterator[Banco]:
    """Documentos fictícios no silver; cada teste começa com o índice vazio."""
    dono.execute("DELETE FROM rag.chunk")
    dono.execute("DELETE FROM rag.embedding_cache")
    if dono.execute("SELECT count(*) FROM silver.documento WHERE id = %s", (AUTORIZADO,)).fetchone()[0] == 0:
        execucao = dono.execute(
            "INSERT INTO silver.execucao_pipeline (pipeline) VALUES ('teste') RETURNING id"
        ).fetchone()[0]
        for doc in (AUTORIZADO, PENDENTE, REVOGADO, SEM_VERSAO, OUTRO_SERVICO):
            situacao = "revogado" if doc == REVOGADO else "vigente"
            dono.execute(
                "INSERT INTO silver.documento (id, titulo, orgao, tipo, formato, url, data_acesso, situacao,"
                " servicos, finalidade, confiabilidade, id_execucao) VALUES (%s, %s, 'Órgão fictício', 'lei',"
                " 'pdf', 'https://ficticio.example', '2026-12-16', %s, %s, 'teste', 'oficial_primaria', %s)",
                (doc, f"Norma fictícia {doc}", situacao, [doc[:5]], execucao),
            )
            if doc != SEM_VERSAO:
                _versao(dono, doc, 1)
    for doc in (AUTORIZADO, REVOGADO, OUTRO_SERVICO):
        _autorizar(dono, doc)
    _autorizar(dono, PENDENTE, sim=False)
    yield Banco(url_repositorios)


def _contagem(dono: psycopg.Connection) -> tuple[int, int]:
    return dono.execute("SELECT count(*), count(*) FILTER (WHERE ativo) FROM rag.chunk").fetchone()


def _docs(resultado) -> list[str]:
    return [e.item.chunk.documento_id for e in resultado.encontrados]


def test_indexa_so_o_que_esta_no_banco_e_busca_so_o_autorizado(banco, dono, caplog):
    cliente = Bow1536()
    with caplog.at_level(logging.WARNING, logger="seplag_ia.ia.rag.postgres"):
        buscador = AcervoCompartilhado(lambda: DOCS, banco=banco).buscador(cliente)
    assert isinstance(buscador, BuscadorPostgres)
    ignorados = {r.dados["documento_id"]: r.dados["motivo"] for r in caplog.records}
    assert ignorados == {SEM_VERSAO: "sem_versao_ativa", FORA: "fora_do_banco"}
    gravados = dono.execute("SELECT DISTINCT documento_id FROM rag.chunk ORDER BY 1").fetchall()
    assert [g[0] for g in gravados] == sorted([AUTORIZADO, PENDENTE, REVOGADO, OUTRO_SERVICO])

    r = buscador.buscar("licença para capacitação", k=10)
    assert r.encontrado and _docs(r)[0] == AUTORIZADO
    assert PENDENTE not in _docs(r) and REVOGADO not in _docs(r)
    item = r.encontrados[0].item
    assert item.titulo == f"Norma fictícia {AUTORIZADO}" and item.url == "https://ficticio.example"
    assert item.servicos == ("SEP07",) and item.autorizado and item.embedding == ()

    historico = buscador.buscar("licença prêmio por assiduidade", incluir_revogados=True, k=10)
    assert REVOGADO in _docs(historico)
    assert next(e for e in historico.encontrados if e.item.chunk.documento_id == REVOGADO).item.revogado


def test_reindexar_com_a_mesma_chave_nao_grava_nem_paga_embedding(banco, dono):
    AcervoCompartilhado(lambda: DOCS, banco=banco).buscador(Bow1536())
    antes = _contagem(dono)
    cliente = Bow1536()
    AcervoCompartilhado(lambda: DOCS, banco=banco).buscador(cliente)  # outro processo, mesmo banco
    assert _contagem(dono) == antes and cliente.textos_enviados() == 0


def test_texto_novo_desativa_o_antigo_e_so_paga_o_que_mudou(banco, dono):
    AcervoCompartilhado(lambda: DOCS, banco=banco).buscador(Bow1536())
    total, ativos = _contagem(dono)
    novo = DOCS[0].model_copy(update={"texto": DOCS[0].texto + "\n[Art. 2º] O pedido é feito no portal."})
    cliente = Bow1536()
    AcervoCompartilhado(lambda: [novo, *DOCS[1:]], banco=banco).buscador(cliente)
    assert _contagem(dono) == (total + 1, ativos)  # o trecho antigo fica inativo (histórico), sem duplicar
    assert cliente.textos_enviados() == 1  # só o trecho novo; os outros documentos não mudaram
    ativo = dono.execute(
        "SELECT texto FROM rag.chunk WHERE documento_id = %s AND ativo", (AUTORIZADO,)
    ).fetchall()
    assert len(ativo) == 1 and "portal" in ativo[0][0]


def test_versao_nova_do_arquivo_reindexa_com_o_cache(banco, dono):
    AcervoCompartilhado(lambda: DOCS, banco=banco).buscador(Bow1536())
    _versao(dono, AUTORIZADO, 2)
    _autorizar(dono, AUTORIZADO)
    cliente = Bow1536()
    buscador = AcervoCompartilhado(lambda: DOCS, banco=banco).buscador(cliente)
    assert cliente.textos_enviados() == 0  # mesmo texto: os vetores vêm do rag.embedding_cache
    linha = dono.execute(
        "SELECT count(*) FILTER (WHERE autorizado), count(*) FROM rag.chunk_ativo WHERE documento_id = %s",
        (AUTORIZADO,),
    ).fetchone()
    assert linha == (1, 1)  # o trecho agora é da versão nova, a que o curador autorizou
    assert _docs(buscador.buscar("licença para capacitação"))[0] == AUTORIZADO


def test_curadoria_vale_na_hora_sem_reindexar(banco, dono):
    buscador = AcervoCompartilhado(lambda: DOCS, banco=banco).buscador(Bow1536())
    assert PENDENTE not in _docs(buscador.buscar("capacitação curador liberou", k=10))
    _autorizar(dono, PENDENTE)
    assert PENDENTE in _docs(buscador.buscar("capacitação curador liberou", k=10))
    _autorizar(dono, AUTORIZADO, sim=False)
    assert AUTORIZADO not in _docs(buscador.buscar("licença para capacitação", k=10))


def test_filtro_por_servico_e_fora_do_escopo(banco):
    buscador = AcervoCompartilhado(lambda: DOCS, banco=banco).buscador(Bow1536())
    assert set(_docs(buscador.buscar("posse do servidor", servicos=["SEP01"], k=10))) == {OUTRO_SERVICO}
    assert OUTRO_SERVICO not in _docs(buscador.buscar("posse do servidor", servicos=["SEP07"], k=10))
    fora = buscador.buscar("previsão do tempo em Cuiabá")
    assert not fora.encontrado and fora.encontrados == []
