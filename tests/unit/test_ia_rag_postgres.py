"""Partes do índice no Postgres (#282) que não precisam de banco: consulta, vetor, linha, fusão e chave.

O banco de verdade fica em ``tests/integration/test_rag_postgres.py``.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date

import pytest
from test_ia_rag_busca import DOCS, FalsoBow  # mesmo diretório (rootdir no sys.path)

from seplag_ia.ia.rag import Indexador, RepositorioChunksMemoria
from seplag_ia.ia.rag.busca import Buscador, BuscadorMemoria, cobertura, fundir_rrf, termos
from seplag_ia.ia.rag.chunking import Chunk
from seplag_ia.ia.rag.indexador import ChunkIndexado
from seplag_ia.ia.rag.postgres import (
    BuscadorPostgres,
    RepositorioChunksPostgres,
    chunk_da_linha,
    consulta_textual,
    vetor_sql,
)


def _linha(chunk_id: str = "SEP07-DOC-001-c0001", texto: str = "Licença para capacitação", **trocas):
    linha = {
        "chunk_id": chunk_id,
        "documento_id": chunk_id.rsplit("-c", 1)[0],
        "ordem": int(chunk_id.rsplit("-c", 1)[1]),
        "secao": "Art. 103",
        "texto": texto,
        "tokens_estimados": 6,
        "sha256": "b" * 64,
        "sha256_documento": "a" * 64,
        "versao_chunker": "estrutural@1.0.0:200:0.15",
        "modelo_embedding": "text-embedding-3-small",
        "titulo": "Lei fictícia",
        "url": "https://acervo.example.com/1",
        "data_acesso": date(2026, 12, 13),
        "servicos": ["SEP07"],
        "vigente": True,
        "revogado": False,
        "autorizado": True,
        "similaridade": 0.5,
    }
    linha.update(trocas)
    return linha


def _item(chunk_id: str, texto: str = "texto") -> ChunkIndexado:
    return chunk_da_linha(_linha(chunk_id, texto))


# ------------------------------------------------------------------ consulta e vetor


def test_consulta_textual_aceita_parte_das_palavras_e_tira_operadores():
    consulta = consulta_textual('Como eu peço a "licença-prêmio"? -férias or OR x')
    assert consulta == "peço or licença or prêmio or férias"
    assert consulta_textual("eu e o meu") == "" and consulta_textual("  ") == ""


def test_vetor_sql_e_volta():
    texto = vetor_sql([1, 0.5, -2e-3])
    assert texto == "[1.0,0.5,-0.002]"
    linha = chunk_da_linha(_linha(embedding=texto))
    assert linha.embedding == (1.0, 0.5, -0.002)


def test_linha_da_view_vira_chunk_indexado_sem_vetor():
    item = chunk_da_linha(_linha(url=None, data_acesso=None, servicos=None, autorizado=None))
    assert item.chunk == Chunk(
        chunk_id="SEP07-DOC-001-c0001",
        documento_id="SEP07-DOC-001",
        ordem=1,
        secao="Art. 103",
        texto="Licença para capacitação",
        tokens_estimados=6,
        sha256="b" * 64,
    )
    assert item.embedding == () and item.url == "" and item.data_acesso == "" and item.servicos == ()
    assert item.autorizado is False and item.titulo == "Lei fictícia"
    completo = chunk_da_linha(_linha())
    assert completo.data_acesso == "2026-12-13" and completo.servicos == ("SEP07",) and completo.autorizado


# ------------------------------------------------------------------ fusão e evidência


def test_rrf_soma_as_duas_listas_e_desempata_pelo_id():
    a, b, c = _item("D-c0001"), _item("D-c0002"), _item("D-c0003")
    r = fundir_rrf(
        [a, b],
        [b, c],
        {"D-c0001": 0.9, "D-c0002": 0.5, "D-c0003": 0.1},
        {"D-c0001": 0.0, "D-c0002": 0.0, "D-c0003": 0.0},
        k=5,
        limiar_similaridade=0.35,
        limiar_cobertura=0.6,
    )
    assert [e.item.chunk.chunk_id for e in r.encontrados] == ["D-c0002", "D-c0001", "D-c0003"]
    assert r.encontrados[0].score_rrf == pytest.approx(1 / 62 + 1 / 61)
    assert (r.encontrados[0].posicao_vetor, r.encontrados[0].posicao_texto) == (2, 1)
    assert r.encontrados[2].posicao_vetor is None


@pytest.mark.parametrize(
    ("similaridade", "cobertura_", "encontrado"), [(0.36, 0.0, True), (0.1, 0.6, True), (0.34, 0.59, False)]
)
def test_evidencia_por_similaridade_ou_cobertura(similaridade, cobertura_, encontrado):
    r = fundir_rrf(
        [_item("D-c0001")],
        [],
        {"D-c0001": similaridade},
        {"D-c0001": cobertura_},
        k=5,
        limiar_similaridade=0.35,
        limiar_cobertura=0.6,
    )
    assert r.encontrado is encontrado and len(r.encontrados) == int(encontrado)


def test_cobertura_usa_os_mesmos_termos_da_busca_em_memoria():
    pergunta = termos("licença para capacitação do servidor")
    assert cobertura(set(pergunta), "Licenças de CAPACITAÇÃO") == pytest.approx(2 / 3, abs=1e-6)
    assert cobertura(set(), "qualquer") == 0.0


# ------------------------------------------------------------------ chave com situação ao vivo


class _RepoAoVivo(RepositorioChunksMemoria):
    situacao_ao_vivo = True

    def atualizar_situacao(self, *args, **kwargs):  # pragma: no cover - não pode ser chamado
        raise AssertionError("no banco a situação é lida ao vivo")


def test_com_situacao_ao_vivo_mudar_a_curadoria_nao_reindexa():
    repo, cliente = _RepoAoVivo(), FalsoBow()
    Indexador(cliente, repo).indexar(DOCS)
    chamadas = len(cliente.chamadas)
    trocados = [d.model_copy(update={"autorizado": not d.autorizado}) for d in DOCS]
    resumo = Indexador(cliente, repo).indexar(trocados)
    assert resumo.documentos_sem_mudanca == len(DOCS) and resumo.documentos_situacao_atualizada == 0
    assert len(cliente.chamadas) == chamadas


def test_na_memoria_a_curadoria_continua_na_chave():
    repo = RepositorioChunksMemoria()
    Indexador(FalsoBow(), repo).indexar(DOCS)
    trocados = [d.model_copy(update={"autorizado": not d.autorizado}) for d in DOCS]
    assert Indexador(FalsoBow(), repo).indexar(trocados).documentos_situacao_atualizada == len(DOCS)


def test_atualizar_situacao_no_banco_nao_faz_nada():
    repo = RepositorioChunksPostgres(banco=None)  # type: ignore[arg-type]  # não toca no banco
    assert (
        repo.atualizar_situacao(
            "X", ("a", "b", "c", True, False, True), autorizado=True, revogado=False, vigente=True
        )
        == 0
    )
    assert repo.situacao_ao_vivo is True


# ------------------------------------------------------------------ buscador com banco falso


class _Resultado:
    def __init__(self, linhas):
        self._linhas = linhas

    def fetchall(self):
        return self._linhas


class _BancoFalso:
    """Devolve linhas prontas por consulta e guarda o SQL e os parâmetros recebidos."""

    def __init__(self, por_vetor, por_texto):
        self.por_vetor, self.por_texto, self.comandos = por_vetor, por_texto, []

    @contextmanager
    def transacao(self):
        yield self

    def execute(self, comando, parametros=None):
        self.comandos.append((comando, parametros))
        if "ts_rank" in comando:
            return _Resultado(self.por_texto)
        if "rag.chunk_ativo" in comando:
            return _Resultado(self.por_vetor)
        return _Resultado([])


def test_buscador_postgres_funde_as_listas_do_sql_e_aplica_evidencia():
    banco = _BancoFalso(
        [
            _linha("SEP07-DOC-001-c0001", similaridade=0.8),
            _linha("SEP07-DOC-002-c0001", "Perícia", similaridade=0.2),
        ],
        [_linha("SEP07-DOC-002-c0001", "Perícia", similaridade=0.2, pontos=0.1)],
    )
    buscador: Buscador = BuscadorPostgres(banco, FalsoBow())  # type: ignore[arg-type]
    r = buscador.buscar("licença para capacitação", servicos=["SEP07"], k=2)
    # O 002 está nas duas listas (RRF maior); a evidência vem do 001 (similaridade e cobertura).
    assert r.encontrado and [e.item.chunk.chunk_id for e in r.encontrados] == [
        "SEP07-DOC-002-c0001",
        "SEP07-DOC-001-c0001",
    ]
    assert r.encontrados[1].cobertura_termos == 1.0 and r.encontrados[1].similaridade == 0.8
    so_o_primeiro = buscador.buscar("licença para capacitação", k=1)
    assert not so_o_primeiro.encontrado  # o 002 sozinho não tem evidência
    assert buscador.limiar_similaridade == 0.35
    ajuste, (sql_vetor, p), (sql_texto, _) = banco.comandos[:3]
    assert "hnsw.iterative_scan" in ajuste[0]
    assert "autorizado AND" in sql_vetor and "autorizado AND" in sql_texto  # filtro no SQL, não no prompt
    assert (
        p["servicos"] == ["SEP07"] and p["revogados"] is False and p["consulta"] == "licença or capacitação"
    )
    assert p["vetor"].startswith("[")


def test_buscador_postgres_sem_evidencia_e_pergunta_vazia():
    banco = _BancoFalso([_linha(similaridade=0.1, texto="assunto distante")], [])
    cliente = FalsoBow()
    buscador = BuscadorPostgres(banco, cliente)
    r = buscador.buscar("previsão do tempo em Cuiabá")
    assert not r.encontrado and r.encontrados == []
    assert not buscador.buscar("   ").encontrado and len(cliente.chamadas) == 1


def test_buscador_postgres_sem_palavras_nao_faz_busca_textual():
    banco = _BancoFalso([], [])
    BuscadorPostgres(banco, FalsoBow()).buscar("eu e o meu")  # type: ignore[arg-type]
    assert not any("ts_rank" in c for c, _ in banco.comandos)


def test_os_dois_buscadores_seguem_o_protocolo():
    repo, cliente = RepositorioChunksMemoria(), FalsoBow()
    buscadores: list[Buscador] = [
        BuscadorMemoria(repo, cliente),
        BuscadorPostgres(_BancoFalso([], []), cliente),
    ]  # type: ignore[arg-type]
    assert all(b.limiar_similaridade == 0.35 for b in buscadores)
