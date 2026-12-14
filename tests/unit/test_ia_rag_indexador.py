"""Chunking estrutural, acervo do Gemini e indexador com cache (#52). Sem rede: ClienteFalso."""

from __future__ import annotations

import pytest

from seplag_ia.ia.llm import ClienteFalso, ErroLLM
from seplag_ia.ia.rag import (
    CacheEmbeddingsMemoria,
    DocumentoAcervo,
    Indexador,
    RepositorioChunksMemoria,
    carregar_acervo_gemini,
    chunk_estrutural,
    documentos_do_lote,
)

LEI = """LEI FICTÍCIA Nº 1, DE 2026
Dispõe sobre licenças (texto fictício).
CAPÍTULO I
Art. 1º Conceder-se-á licença ao servidor:
I - por motivo de doença;
II - para capacitação.
§ 1º A licença depende de requerimento.
Parágrafo único. Contato oficial: (65) 3613-3500.
Art. 2º Esta lei entra em vigor na data da publicação."""


def _doc(texto=LEI, doc_id="SEP07-DOC-901", **kw) -> DocumentoAcervo:
    return DocumentoAcervo(
        documento_id=doc_id,
        titulo="Lei fictícia",
        url="https://acervo.example.com/lei",
        data_acesso="2026-12-13",
        texto=texto,
        servicos=("SEP07",),
        **kw,
    )


# ------------------------------------------------------------------ chunking


def test_chunk_pequeno_agrupa_unidades_e_guarda_secao():
    chunks = chunk_estrutural("D", LEI, max_tokens=40)
    assert [c.chunk_id for c in chunks][:2] == ["D-c0001", "D-c0002"]
    assert all(c.tokens_estimados <= 40 for c in chunks)
    # chunk que começa num artigo leva o rótulo dele
    for c in chunks:
        if c.texto.startswith("Art. "):
            assert c.secao == " ".join(c.texto.split()[:2])
    assert "Art. 2º" in [c.secao for c in chunks]
    # nenhuma unidade foi cortada: todo texto original aparece inteiro em algum chunk
    for linha in LEI.splitlines():
        assert any(linha.strip() in c.texto for c in chunks)


def test_chunk_grande_cabe_num_so():
    chunks = chunk_estrutural("D", LEI)
    assert len(chunks) == 1 and chunks[0].secao is None  # começa pelo preâmbulo


def test_unidade_maior_que_o_limite_e_fatiada_com_sobreposicao():
    palavras = " ".join(f"palavra{i}" for i in range(400))
    chunks = chunk_estrutural("D", f"Art. 5º {palavras}", max_tokens=100, sobreposicao=0.15)
    assert len(chunks) > 1 and all(c.secao == "Art. 5º" for c in chunks)
    assert all(len(c.texto) <= 400 for c in chunks)
    # sobreposição: o fim de um chunk reaparece no começo do próximo
    assert chunks[0].texto.split()[-1] in chunks[1].texto


def test_rotulo_explicito_entre_colchetes():
    texto = "[Art. 3º, § 2º] " + "a " * 25 + "\n[Art. 4º] " + "b " * 25
    chunks = chunk_estrutural("D", texto, max_tokens=20)
    assert [c.secao for c in chunks] == ["Art. 3º, § 2º", "Art. 4º"]


def test_chunking_deterministico_e_texto_vazio():
    assert chunk_estrutural("D", LEI, max_tokens=40) == chunk_estrutural("D", LEI, max_tokens=40)
    assert chunk_estrutural("D", "   ") == []


@pytest.mark.parametrize(("max_tokens", "sobreposicao"), [(8, 0.1), (100, 0.6), (100, -0.1)])
def test_parametros_invalidos(max_tokens, sobreposicao):
    with pytest.raises(ValueError):
        chunk_estrutural("D", LEI, max_tokens=max_tokens, sobreposicao=sobreposicao)


# ------------------------------------------------------------------ acervo do Gemini


def test_lote_usa_so_trecho_literal_com_rotulo_e_vigencia():
    lote = {
        "documentos": [
            {
                "id": "SEP01-DOC-001",
                "titulo": "T",
                "url": "https://x.example.com",
                "data_acesso": "2026-12-13",
                "servicos_relacionados": ["SEP01"],
                "vigencia": {"situacao": "revogado"},
            },
            {
                "id": "SEP01-DOC-002",
                "titulo": "Sem fatos",
                "url": "https://y.example.com",
                "data_acesso": "2026-12-13",
                "vigencia": {"situacao": "vigente"},
            },
        ],
        "fatos": [
            {
                "documento_id": "SEP01-DOC-001",
                "trecho_literal": "Art. 1  texto  literal",
                "afirmacao": "PARÁFRASE",
                "localizacao": {"artigo": "Art. 1", "paragrafo": "§ 2º", "pagina": 3},
            },
            {"documento_id": "SEP01-DOC-001", "trecho_literal": "Art. 1  texto  literal"},
            {"documento_id": "SEP01-DOC-001", "trecho_literal": None},
        ],
    }
    (doc,) = documentos_do_lote(lote)
    assert doc.texto.startswith("[Art. 1, § 2º, p. 3] Art. 1 texto literal")
    assert "PARÁFRASE" not in doc.texto and doc.texto.count("texto literal") == 2  # com e sem rótulo
    assert (doc.vigente, doc.revogado, doc.autorizado) == (False, True, False)


def test_acervo_real_da_develop_carrega_sem_duplicar():
    docs = carregar_acervo_gemini(autorizar=True)
    ids = [d.documento_id for d in docs]
    assert len(docs) > 50 and len(ids) == len(set(ids))
    assert all(d.autorizado and d.texto for d in docs)
    assert any(d.revogado for d in docs)


# ------------------------------------------------------------------ indexador


def _indexador(cache=None, **kw):
    falso = ClienteFalso()
    repo = RepositorioChunksMemoria()
    return Indexador(falso, repo, cache=cache, max_tokens=40, **kw), falso, repo


def test_indexa_com_metadados_e_trecho_do_acervo_sem_mascarar():
    indexador, falso, repo = _indexador()
    resumo = indexador.indexar([_doc()])
    ativos = repo.ativos()
    assert resumo.documentos_indexados == 1 and resumo.chunks_novos == len(ativos) > 1
    assert resumo.embeddings_calculados == len(ativos)
    primeiro = ativos[0]
    assert primeiro.titulo == "Lei fictícia" and primeiro.servicos == ("SEP07",)
    assert primeiro.data_acesso == "2026-12-13" and len(primeiro.embedding) == 8
    # acervo público: o telefone oficial chega intacto ao embedding (TrechoAcervo)
    enviados = " ".join(t for ch in falso.chamadas for t in ch.textos)
    assert "(65) 3613-3500" in enviados


def test_reindexar_sem_mudanca_nao_chama_o_llm_nem_duplica():
    indexador, falso, repo = _indexador()
    indexador.indexar([_doc()])
    chamadas = len(falso.chamadas)
    resumo = indexador.indexar([_doc()])
    assert resumo.documentos_sem_mudanca == 1 and resumo.chunks_novos == 0
    assert len(falso.chamadas) == chamadas
    assert len(repo.todos) == len(repo.ativos())


def test_texto_alterado_inativa_versao_anterior_e_reaproveita_cache():
    indexador, _, repo = _indexador()
    indexador.indexar([_doc()])
    antes = len(repo.ativos())
    resumo = indexador.indexar([_doc(LEI + "\nArt. 3º Artigo novo fictício.")])
    assert resumo.chunks_inativados == antes
    assert resumo.embeddings_do_cache >= 1 and resumo.embeddings_calculados >= 1
    assert all(c.ativo for c in repo.ativos())
    assert len(repo.todos) == antes + len(repo.ativos())  # histórico inativo preservado
    ordens = [(c.chunk.documento_id, c.chunk.ordem) for c in repo.ativos()]
    assert len(ordens) == len(set(ordens))  # reindexação não duplica


def test_mudar_modelo_ou_chunker_reindexa():
    cache = CacheEmbeddingsMemoria()
    repo = RepositorioChunksMemoria()
    falso = ClienteFalso()
    Indexador(falso, repo, cache=cache, max_tokens=40).indexar([_doc()])
    r1 = Indexador(falso, repo, cache=cache, max_tokens=40, modelo_embedding="outro").indexar([_doc()])
    r2 = Indexador(falso, repo, cache=cache, max_tokens=60, modelo_embedding="outro").indexar([_doc()])
    assert r1.documentos_indexados == 1 and r1.embeddings_do_cache == 0  # cache é por modelo
    assert r2.documentos_indexados == 1


def test_chunks_iguais_no_mesmo_documento_geram_um_embedding():
    indexador, falso, _ = _indexador()
    texto = "Art. 1º Igual.\nArt. 2º " + "x " * 60 + "\nArt. 3º Igual."
    indexador.indexar([_doc(texto)])
    assert len(falso.chamadas[0].textos) == len(set(falso.chamadas[0].textos))


def test_falha_de_embedding_nao_grava_o_documento():
    repo = RepositorioChunksMemoria()
    indexador = Indexador(ClienteFalso([TimeoutError()]), repo, max_tokens=40)
    with pytest.raises(ErroLLM):
        indexador.indexar([_doc()])
    assert repo.todos == [] and repo.chave_ativa("SEP07-DOC-901") is None


def test_acervo_real_indexa_de_ponta_a_ponta_com_cliente_falso():
    repo = RepositorioChunksMemoria()
    docs = carregar_acervo_gemini(autorizar=True)
    resumo = Indexador(ClienteFalso(), repo).indexar(docs)
    assert resumo.documentos_indexados == len(docs)
    assert {c.chunk.documento_id for c in repo.ativos()} == {d.documento_id for d in docs}
    assert Indexador(ClienteFalso(), repo).indexar(docs).documentos_sem_mudanca == len(docs)


# ------------------------------------------------------------------ curadoria na reindexação (#153)


def test_revogar_com_mesmo_texto_atualiza_chunks_sem_novo_embedding():
    indexador, falso, repo = _indexador()
    indexador.indexar([_doc(autorizado=True)])
    chamadas = len(falso.chamadas)
    total = len(repo.todos)

    resumo = indexador.indexar([_doc(autorizado=True, revogado=True, vigente=False)])

    assert resumo.documentos_situacao_atualizada == 1 and resumo.documentos_indexados == 0
    assert resumo.chunks_novos == 0 and resumo.embeddings_calculados == 0
    assert len(falso.chamadas) == chamadas  # sem chunking nem embedding
    assert len(repo.todos) == total  # atualiza no lugar, sem duplicar
    assert all(c.revogado and not c.vigente and c.autorizado for c in repo.ativos())
    repetido = indexador.indexar([_doc(autorizado=True, revogado=True, vigente=False)])
    assert repetido.documentos_sem_mudanca == 1


def test_desautorizar_e_reautorizar_so_muda_a_situacao():
    indexador, falso, repo = _indexador()
    indexador.indexar([_doc(autorizado=True)])
    chamadas = len(falso.chamadas)
    assert indexador.indexar([_doc(autorizado=False)]).documentos_situacao_atualizada == 1
    assert all(not c.autorizado for c in repo.ativos())
    assert indexador.indexar([_doc(autorizado=True)]).documentos_situacao_atualizada == 1
    assert all(c.autorizado for c in repo.ativos()) and len(falso.chamadas) == chamadas
