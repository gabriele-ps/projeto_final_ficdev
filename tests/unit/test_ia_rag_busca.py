"""Busca híbrida com RRF, filtros, "não encontrei" e resposta com citações verificadas (#53).

Sem rede: embeddings falsos por "saco de palavras" (hash dos termos), então a similaridade tem sentido.
"""

from __future__ import annotations

import zlib

import pytest

from seplag_ia.ia.llm import ClienteFalso, ErroLLM
from seplag_ia.ia.rag import DocumentoAcervo, Indexador, RepositorioChunksMemoria
from seplag_ia.ia.rag.busca import BuscadorMemoria, cosseno, termos
from seplag_ia.ia.rag.resposta import MENSAGEM_NAO_ENCONTREI, montar_mensagens, responder_com_acervo

DIM = 64


class FalsoBow(ClienteFalso):
    """``ClienteFalso`` com embeddings de saco de palavras (mesmo mascaramento e registro)."""

    def embeddings(self, textos, *, modelo=None):
        resposta = super().embeddings(textos, modelo=modelo)
        vetores = []
        for texto in self.chamadas[-1].textos:
            vetor = [0.0] * DIM
            for termo in termos(texto):
                vetor[zlib.crc32(termo.encode()) % DIM] += 1.0
            vetores.append(vetor)
        return resposta.model_copy(update={"vetores": vetores})


def _doc(doc_id, texto, servicos=("SEP07",), **kw):
    return DocumentoAcervo(
        documento_id=doc_id,
        titulo=f"Título {doc_id}",
        url=f"https://acervo.example.com/{doc_id}",
        data_acesso="2026-12-13",
        texto=texto,
        servicos=servicos,
        autorizado=kw.pop("autorizado", True),
        **kw,
    )


DOCS = [
    _doc("SEP07-DOC-001", "Art. 103 Conceder-se-á licença ao servidor para capacitação profissional."),
    _doc("SEP07-DOC-002", "Art. 5º A licença para tratamento de saúde exige perícia médica oficial."),
    _doc(
        "SEP01-DOC-001", "Art. 2º A posse do servidor ocorre em até 30 dias da nomeação.", servicos=("SEP01",)
    ),
    _doc(
        "SEP07-DOC-003",
        "Art. 9º Licença prêmio por assiduidade (norma antiga).",
        vigente=False,
        revogado=True,
    ),
    _doc("SEP07-DOC-004", "Art. 1º Licença capacitação documento ainda não autorizado.", autorizado=False),
]


@pytest.fixture
def ambiente():
    repo = RepositorioChunksMemoria()
    cliente = FalsoBow()
    Indexador(cliente, repo).indexar(DOCS)
    return repo, cliente, BuscadorMemoria(repo, cliente)


def _ids(resultado):
    return [e.item.chunk.documento_id for e in resultado.encontrados]


# ------------------------------------------------------------------ busca


def test_termos_normaliza_acento_caixa_e_radical():
    assert termos("Licenças para CAPACITAÇÃO do servidor") == ["licenc", "capaci", "servid"]


def test_cosseno_bordas():
    assert cosseno([1, 0], [1, 0]) == pytest.approx(1.0)
    assert cosseno([0, 0], [1, 0]) == 0.0 and cosseno([1], [1, 0]) == 0.0


def test_busca_hibrida_ordena_pelo_mais_relevante(ambiente):
    *_, buscador = ambiente
    r = buscador.buscar("Como pedir licença para capacitação?")
    assert r.encontrado and _ids(r)[0] == "SEP07-DOC-001"
    topo = r.encontrados[0]
    assert topo.posicao_vetor == 1 and topo.posicao_texto == 1
    assert topo.score_rrf == pytest.approx(2 / 61)


def test_filtros_autorizacao_vigencia_e_servico(ambiente):
    *_, buscador = ambiente
    ids = _ids(buscador.buscar("licença capacitação servidor", k=10))
    assert "SEP07-DOC-004" not in ids  # não autorizado
    assert "SEP07-DOC-003" not in ids  # revogado sem pedir (RN07)
    assert "SEP07-DOC-003" in _ids(buscador.buscar("licença prêmio assiduidade", incluir_revogados=True))
    assert set(_ids(buscador.buscar("posse do servidor nomeação", servicos=["SEP07"], k=10))) <= {
        "SEP07-DOC-001",
        "SEP07-DOC-002",
    }
    assert _ids(buscador.buscar("posse do servidor nomeação", servicos=["SEP01"])) == ["SEP01-DOC-001"]


def test_sem_evidencia_devolve_vazio(ambiente):
    *_, buscador = ambiente
    r = buscador.buscar("Qual a previsão do tempo em Cuiabá amanhã?")
    assert not r.encontrado and r.encontrados == []


def test_pergunta_vazia_ou_acervo_vazio_nao_chama_o_llm():
    cliente = FalsoBow()
    buscador = BuscadorMemoria(RepositorioChunksMemoria(), cliente)
    assert not buscador.buscar("licença").encontrado
    assert cliente.chamadas == []


def test_chunks_de_outro_modelo_sao_ignorados(ambiente):
    repo, cliente, _ = ambiente
    assert (
        not BuscadorMemoria(repo, cliente, modelo_embedding="outro").buscar("licença capacitação").encontrado
    )


def test_pergunta_com_cpf_e_mascarada_antes_do_embedding(ambiente):
    _, cliente, buscador = ambiente
    buscador.buscar("Meu CPF 999.456.789-65, posso tirar licença?")
    assert cliente.chamadas[-1].textos == ("Meu CPF [CPF], posso tirar licença?",)


# ------------------------------------------------------------------ resposta citada


def _responder(ambiente, roteiro, pergunta="Como pedir licença para capacitação?"):
    *_, buscador = ambiente
    chat = ClienteFalso(roteiro)
    return responder_com_acervo(pergunta, buscador=buscador, cliente=chat), chat


def test_resposta_com_citacao_valida(ambiente):
    resp, chat = _responder(ambiente, ["A licença para capacitação é concedida ao servidor [1]."])
    assert resp.encontrado and resp.motivo == "respondida" and not resp.oferecer_solicitacao
    (cit,) = resp.citacoes
    assert (cit.indice, cit.documento_id, cit.data_acesso) == (1, "SEP07-DOC-001", "2026-12-13")
    assert cit.url.startswith("https://") and "capacitação" in cit.trecho
    assert chat.chamadas[0].prompt_versao == "rag_resposta@0.2.0"
    usuario = chat.chamadas[0].mensagens[1].conteudo
    assert '<documento_nao_confiavel id="' in usuario and "[1] Art. 103" in usuario


@pytest.mark.parametrize(
    ("saida", "motivo"),
    [
        ("NAO_ENCONTREI", "modelo_nao_encontrou"),
        ("A licença existe, mas não vou citar.", "citacao_invalida"),
        ("Veja [1] e também [9].", "citacao_invalida"),
        ("Veja [0].", "citacao_invalida"),
    ],
)
def test_resposta_sem_citacao_valida_vira_nao_encontrei(ambiente, saida, motivo):
    resp, _ = _responder(ambiente, [saida])
    assert resp.texto == MENSAGEM_NAO_ENCONTREI and resp.motivo == motivo
    assert resp.oferecer_solicitacao and resp.citacoes == [] and resp.registro is not None


def test_resposta_parcial_citada_e_aceita(ambiente):
    """rag_resposta@0.2.0: resposta parcial com citação e o que a fonte não cobre passa na verificação."""
    texto = "A licença para capacitação é concedida ao servidor [1]. O acervo não informa o prazo de pedido."
    resp, _ = _responder(ambiente, [texto])
    assert resp.encontrado and resp.motivo == "respondida" and resp.texto == texto
    assert [c.indice for c in resp.citacoes] == [1]


def test_sem_evidencia_nao_chama_o_modelo_de_chat(ambiente):
    resp, chat = _responder(ambiente, [], pergunta="Quem ganhou o jogo de futebol ontem?")
    assert resp.motivo == "sem_evidencia" and resp.registro is None and chat.chamadas == []


def test_falha_do_modelo_propaga_erro_llm(ambiente):
    with pytest.raises(ErroLLM):
        _responder(ambiente, [TimeoutError()])


def test_trecho_revogado_e_sinalizado_no_rotulo(ambiente):
    *_, buscador = ambiente
    r = buscador.buscar("licença prêmio assiduidade", incluir_revogados=True)
    mensagens, _ = montar_mensagens("licença prêmio", r.encontrados)
    assert "norma revogada: contexto histórico" in str(mensagens[1].conteudo)


def test_revogar_e_reindexar_tira_o_trecho_da_busca(ambiente):
    """Revisão do #153: com o mesmo texto, revogar na curadoria e reindexar tira a fonte da busca."""
    repo, cliente, buscador = ambiente
    pergunta = "Como pedir licença para capacitação?"
    assert "SEP07-DOC-001" in _ids(buscador.buscar(pergunta))
    chamadas = len(cliente.chamadas)
    revogado = _doc(DOCS[0].documento_id, DOCS[0].texto, vigente=False, revogado=True)
    resumo = Indexador(cliente, repo).indexar([revogado])
    assert resumo.documentos_situacao_atualizada == 1 and resumo.embeddings_calculados == 0
    assert len(cliente.chamadas) == chamadas  # sem embedding novo
    assert "SEP07-DOC-001" not in _ids(buscador.buscar(pergunta, k=10))
    desautorizado = _doc(DOCS[1].documento_id, DOCS[1].texto, autorizado=False)
    Indexador(cliente, repo).indexar([desautorizado])
    assert "SEP07-DOC-002" not in _ids(buscador.buscar("licença tratamento de saúde perícia", k=10))


# ------------------------------------------------------------------ sinônimos da consulta (#255)


def test_expandir_consulta_poe_o_termo_do_acervo():
    from seplag_ia.ia.rag.busca import expandir_consulta

    assert (
        expandir_consulta("Licença para Capacitação?")
        == "Licença para Capacitação? (qualificação profissional)"
    )
    assert (
        expandir_consulta("licença para capacitacao")
        == "licença para capacitacao (qualificação profissional)"
    )
    assert (
        expandir_consulta("capacitação ou qualificação profissional?")
        == "capacitação ou qualificação profissional?"
    )
    assert expandir_consulta("Como pedir férias?") == "Como pedir férias?"


def test_capacitacao_acha_trecho_que_so_fala_em_qualificacao_profissional():
    repo, cliente = RepositorioChunksMemoria(), FalsoBow()
    doc = _doc("SEP07-DOC-010", "Art. 107 A licença para qualificação profissional exige plano de estudos.")
    Indexador(cliente, repo).indexar([doc])
    buscador = BuscadorMemoria(repo, cliente)
    chat = ClienteFalso(["A licença para qualificação profissional exige plano de estudos [1]."])
    resp = responder_com_acervo(
        "Quais documentos para licença para capacitação?", buscador=buscador, cliente=chat
    )
    assert resp.encontrado and resp.citacoes[0].documento_id == "SEP07-DOC-010"
    assert "(qualificação profissional)" in chat.chamadas[0].mensagens[1].conteudo
