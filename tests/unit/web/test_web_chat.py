"""Regras puras do Assistente (`web/componentes/chat.py`, #66). Sem Streamlit."""

import re

import pytest
from componentes.chat import (
    TEXTO_SEM_EVIDENCIA,
    ColetorResposta,
    limitar_tags,
    linha_citacao,
    oferece_solicitacao,
    ordenar_conversas,
    rotulos_unicos,
    servico_da_conversa,
    sugestoes,
    texto_seguro,
    titulo_painel,
    ultima_pergunta,
)

CITACAO = {
    "indice": 1,
    "documento_id": "DOC-1",
    "titulo": "Documento fictício",
    "url": "https://example.org/doc",
    "trecho": "trecho",
    "pagina": 2,
    "data_acesso": "2026-12-12",
}


@pytest.mark.parametrize(
    "malicioso",
    [
        "[clique aqui](javascript:alert(1))",
        "![imagem](https://example.org/rastreio.png)",
        '<img src=x onerror="alert(1)">',
        "<script>alert(1)</script>",
        ":red[texto vermelho] :material/warning:",
        "$x^2$",
        "Título\n===",  # título setext (h1)
        "Título\n---",  # título setext (h2)
    ],
)
def test_texto_seguro_escapa_link_imagem_html_icone_cor_e_formula(malicioso):
    seguro = texto_seguro(malicioso)
    # Nenhum caractere especial sobra sem a barra invertida antes (o Markdown o mostra como texto).
    assert not re.search(r"(?<!\\)[\[\]()<>:$!=\-]", seguro), seguro


def test_texto_seguro_mantem_quebras_de_linha_e_funciona_em_pedacos():
    assert texto_seguro("linha 1\nlinha 2") == "linha 1  \nlinha 2"
    texto = "Veja [x](javascript:alert(1)) agora."
    pedacos = [texto[i : i + 4] for i in range(0, len(texto), 4)]
    assert "".join(texto_seguro(p) for p in pedacos) == texto_seguro(texto)
    assert texto_seguro(None) == ""


def test_limitar_tags_a_tres():
    assert limitar_tags(["A", "B"]) == (["A", "B"], False)
    assert limitar_tags(["A", "B", "C", "D"]) == (["A", "B", "C"], True)
    assert limitar_tags(None) == ([], False)


def test_titulo_do_painel_do_prototipo():
    assert titulo_painel([]) == "Assistente SEPLAG"
    assert titulo_painel(["Posse"]) == "Assistente SEPLAG · Posse"
    assert titulo_painel(["Posse", "Licenças"]) == "Assistente SEPLAG · Posse, Licenças"


CATALOGO = [
    {"codigo": "SEP01", "perguntas_exemplo": ["Pergunta A1 de exemplo?", "Pergunta A2 de exemplo?"]},
    {"codigo": "SEP02", "perguntas_exemplo": []},
    {"codigo": "SEP03"},
    {"codigo": "SEP04", "perguntas_exemplo": ["Pergunta D1 de exemplo?", "  "]},
    {"codigo": "SEP05", "perguntas_exemplo": ["Pergunta E1 de exemplo?"]},
    {"codigo": "SEP06", "perguntas_exemplo": ["Pergunta F1 de exemplo?"]},
]


def test_sugestoes_sem_assunto_uma_por_servico_ate_tres():
    assert sugestoes(CATALOGO, []) == [
        "Pergunta A1 de exemplo?",
        "Pergunta D1 de exemplo?",
        "Pergunta E1 de exemplo?",
    ]


def test_sugestoes_com_assunto_so_do_servico_marcado_e_nunca_inventadas():
    assert sugestoes(CATALOGO, ["SEP01"]) == ["Pergunta A1 de exemplo?", "Pergunta A2 de exemplo?"]
    assert sugestoes(CATALOGO, ["SEP02"]) == []  # lista vazia: nada
    assert sugestoes(CATALOGO, ["SEP03"]) == []  # ausente: nada
    assert sugestoes(CATALOGO, ["SEP04"]) == ["Pergunta D1 de exemplo?"]  # em branco sai
    assert sugestoes([], []) == []


def test_rotulos_unicos_para_titulos_repetidos():
    assert rotulos_unicos(["A", "B", "A", "A"]) == ["A", "B", "A (2)", "A (3)"]


def test_ordenar_conversas_fixadas_primeiro():
    conversas = [{"id": "1", "fixada": False}, {"id": "2", "fixada": True}, {"id": "3", "fixada": False}]
    fixadas, recentes = ordenar_conversas(conversas)
    assert [c["id"] for c in fixadas] == ["2"] and [c["id"] for c in recentes] == ["1", "3"]


def test_linha_da_citacao_com_link_seguro_pagina_e_data():
    assert linha_citacao(CITACAO) == (
        "\\[1\\] [Documento fictício (abre em outra aba)](https://example.org/doc)"
        " · página 2 · acesso em 12/12/2026"
    )


@pytest.mark.parametrize("url", ["javascript:alert(1)", "http://example.org/doc", "https://x.org/a)b", ""])
def test_linha_da_citacao_sem_link_quando_a_url_nao_e_https_segura(url):
    linha = linha_citacao({**CITACAO, "url": url, "pagina": None})
    assert "](" not in linha and linha.startswith("\\[1\\] Documento fictício · acesso em")


def test_linha_da_citacao_escapa_o_titulo():
    linha = linha_citacao({**CITACAO, "titulo": "[x](javascript:alert(1)) <img src=x>"})
    assert "\\[x\\]\\(javascript\\:alert\\(1\\)\\) \\<img src\\=x\\>" in linha


def eventos(*tipos_e_dados):
    return [{"tipo": tipo, **dados} for tipo, dados in tipos_e_dados]


def test_coletor_completo_guarda_texto_citacoes_e_extras():
    coletor = ColetorResposta()
    fluxo = eventos(
        ("inicio", {"mensagem_id": "m1"}),
        ("delta", {"texto": "Olá "}),
        ("delta", {"texto": "[x](javascript:1)"}),
        ("citacoes", {"citacoes": [CITACAO]}),
        (
            "fim",
            {
                "mensagem_id": "m1",
                "teve_evidencia": True,
                "oferta_solicitacao": True,
                "servico_sugerido": "SEP07",
            },
        ),
    )
    pedacos = list(coletor.fluxo(fluxo))
    assert pedacos == ["Olá ", "\\[x\\]\\(javascript\\:1\\)"]
    assert coletor.texto == "Olá [x](javascript:1)"
    assert coletor.completa and coletor.mensagem_id == "m1" and coletor.citacoes == [CITACAO]
    assert coletor.extras() == {
        "oferta_solicitacao": True,
        "servico_sugerido": "SEP07",
        "bloqueada_por_guardrail": False,
    }


def test_coletor_interrompido_por_erro_ou_sem_fim():
    coletor = ColetorResposta()
    list(coletor.fluxo(eventos(("delta", {"texto": "parcial"}), ("erro", {"problema": {"status": 503}}))))
    assert not coletor.completa and coletor.texto == "parcial" and coletor.problema == {"status": 503}
    sem_fim = ColetorResposta()
    list(sem_fim.fluxo(eventos(("delta", {"texto": "x"}))))
    assert not sem_fim.completa


def test_oferta_de_solicitacao_pelo_fim_ou_pela_falta_de_evidencia():
    assert oferece_solicitacao({"teve_evidencia": True}, {"oferta_solicitacao": True})
    assert not oferece_solicitacao({"teve_evidencia": False}, {"oferta_solicitacao": False})
    assert oferece_solicitacao({"teve_evidencia": False}, None)  # histórico, sem o `fim`
    assert not oferece_solicitacao({"teve_evidencia": True}, None)
    assert TEXTO_SEM_EVIDENCIA.startswith("Não encontrei")


def test_ultima_pergunta_e_servico_da_conversa():
    mensagens = [
        {"papel": "usuario", "conteudo": "primeira"},
        {"papel": "assistente", "conteudo": "r"},
        {"papel": "usuario", "conteudo": "segunda"},
        {"papel": "assistente", "conteudo": "r"},
    ]
    assert ultima_pergunta(mensagens) == "segunda" and ultima_pergunta([]) == ""
    assert servico_da_conversa({"servico_sugerido": "SEP07"}, ["SEP01"]) == "SEP07"
    assert servico_da_conversa({"servico_sugerido": None}, ["SEP01"]) == "SEP01"
    assert servico_da_conversa(None, []) is None
