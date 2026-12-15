"""`web/componentes/solicitacoes.py` (regras de S13–S17, Python puro) e rótulos da situação pública (#67)."""

from datetime import date

import pytest
from cliente_api import SITUACOES_PUBLICAS
from componentes.situacao import rotulo_situacao
from componentes.solicitacoes import (
    FILTROS,
    MSG_DESCRICAO_CURTA,
    MSG_DESCRICAO_LONGA,
    ROTULO_PENDENCIA,
    campos_pendentes,
    data_br,
    data_hora_br,
    documentos_faltando,
    erro_descricao,
    erros_por_campo,
    faixa_paginacao,
    frase_documentos_faltando,
    montar_complementacao,
    montar_solicitacao,
    nomes_unicos,
    rotulo_pendencia,
    situacoes_do_filtro,
    tamanho_legivel,
    tipo_do_arquivo,
    total_paginas,
    url_publicavel,
)


def test_toda_situacao_publica_tem_rotulo_com_icone_e_apoio():
    for situacao in SITUACOES_PUBLICAS:
        rotulo = rotulo_situacao(situacao, "solicitante")
        assert rotulo.texto and rotulo.icone.startswith(":material/") and rotulo.apoio


def test_filtros_so_enviam_situacao_publica_e_cobrem_todas():
    enviados = {s for situacoes in FILTROS.values() for s in situacoes}
    assert enviados == set(SITUACOES_PUBLICAS) - {"aguardando_complementacao"}
    assert situacoes_do_filtro("Todas") == [] and situacoes_do_filtro(None) == []
    assert situacoes_do_filtro("Em análise") == ["recebida", "em_processamento"]
    assert situacoes_do_filtro("desconhecido") == []


@pytest.mark.parametrize(
    ("texto", "erro"),
    [
        ("", MSG_DESCRICAO_CURTA),
        ("  dezenove letras  ", MSG_DESCRICAO_CURTA),
        ("x" * 20, None),
        ("x" * 5001, MSG_DESCRICAO_LONGA),
    ],
)
def test_erro_descricao(texto, erro):
    assert erro_descricao(texto) == erro


def test_montar_solicitacao_limpa_campos_e_repetidos():
    corpo = montar_solicitacao(
        "SEP07", "  descrição  ", {"a": " ", "b": None, "c": date(2026, 12, 20), "d": 3}, ["x", "x", "y"]
    )
    assert corpo == {
        "servico": "SEP07",
        "descricao": "descrição",
        "campos": {"c": "2026-12-20", "d": 3},
        "anexo_ids": ["x", "y"],
    }
    assert (
        montar_solicitacao("SEP01", "d", {}, [], "SEPLAG-2026-000085")["protocolo_origem"]
        == "SEPLAG-2026-000085"
    )


def test_montar_complementacao_so_com_o_preenchido():
    assert montar_complementacao("  ", {"a": ""}, []) == {}
    assert montar_complementacao(" oi ", {}, []) == {"texto": "oi"}
    assert montar_complementacao(None, {"a": "1"}, ["id"]) == {"campos": {"a": "1"}, "anexo_ids": ["id"]}


def test_datas_no_fuso_de_cuiaba():
    assert data_br("2026-12-20") == "20/12/2026"
    assert data_br("2026-12-03T02:00:00Z") == "02/12/2026"  # 22h do dia 2 em Cuiabá
    assert data_br(None) == ""
    assert data_hora_br("2026-12-02T13:14:00Z") == "02/12/2026 09:14"


def test_tamanho_e_paginacao():
    assert tamanho_legivel(1_258_291) == "1,2 MB"
    assert tamanho_legivel(358_400) == "350 KB"
    assert tamanho_legivel(57) == "57 bytes"
    assert faixa_paginacao(1, 23) == "Mostrando 1–20 de 23"
    assert faixa_paginacao(2, 23) == "Mostrando 21–23 de 23"
    assert faixa_paginacao(1, 0) == ""
    assert (total_paginas(0), total_paginas(20), total_paginas(21)) == (1, 1, 2)


def test_rotulo_pendencia_tolera_codigo_novo_e_nao_tem_a_interna():
    assert rotulo_pendencia("DOC_AUSENTE") == "Documento obrigatório não enviado"
    assert rotulo_pendencia("CODIGO_NOVO") == "Outro motivo"
    assert "FUNDAMENTACAO_INSUFICIENTE" not in ROTULO_PENDENCIA


def test_tipo_do_arquivo_pela_extensao():
    assert tipo_do_arquivo("Foto.JPG") == "image/jpeg"
    assert tipo_do_arquivo("a.tar.gz") is None
    assert tipo_do_arquivo("sem_extensao") is None


def test_documentos_faltando():
    assert documentos_faltando(["a", "b"], 1) == 1
    assert documentos_faltando(["a"], 3) == 0
    assert frase_documentos_faltando(1) == (
        "Falta 1 documento obrigatório. Você pode enviar agora ou depois, quando pedirmos."
    )
    assert frase_documentos_faltando(2).startswith("Falta 2 documentos obrigatórios.")
    assert frase_documentos_faltando(0) == ""


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://seplag-ia.exemplo.gov.br/doc", True),
        ("http://exemplo.gov.br/doc", False),
        ("javascript:alert(1)", False),
        ("https://exemplo.gov.br/a) [x](https://mal", False),
        ("https://gov.br@mal.example/doc", False),  # usuário na URL disfarça o destino
        ("https://usuario:senha@exemplo.gov.br/doc", False),
        (None, False),
    ],
)
def test_url_publicavel(url, ok):
    assert url_publicavel(url) is ok


def test_campos_pendentes():
    campos = [{"nome": "a", "rotulo": "A", "tipo": "texto"}, {"nome": "b", "rotulo": "B", "tipo": "texto"}]
    assert [c["nome"] for c in campos_pendentes(campos, {"a": "1", "b": ""})] == ["b"]


# ------------------------------------------------------------------ revisão da #67
def test_datas_invalidas_voltam_escapadas():
    assert data_br("20/12/2026") == "20/12/2026"
    assert data_br("**x**") == "\\*\\*x\\*\\*"
    assert data_hora_br("[x](https://exemplo.invalid)") == "\\[x\\]\\(https\\:/" + "/exemplo\\.invalid\\)"


def test_erros_por_campo_nao_corta_o_caminho_do_campo_dinamico():
    erros = [
        {"campo": "body.campos.descricao", "mensagem": "do campo dinâmico"},
        {"campo": "descricao", "mensagem": "curta [x]"},
        {"campo": "campos.desconhecido", "mensagem": "ignorado"},
        {"campo": "body.servico", "mensagem": "serviço"},
    ]
    assert erros_por_campo(erros, ["descricao"]) == {
        "campos.descricao": "do campo dinâmico",
        "descricao": "curta \\[x\\]",
        "servico": "serviço",
    }


def test_nomes_unicos_com_tamanho_e_numero():
    anexos = [
        {"id": "1", "nome_arquivo": "a.pdf", "tamanho_bytes": 2048},
        {"id": "2", "nome_arquivo": "a.pdf", "tamanho_bytes": 4096},
        {"id": "3", "nome_arquivo": "a.pdf", "tamanho_bytes": 4096},
        {"id": "4", "nome_arquivo": "b.pdf", "tamanho_bytes": 10},
    ]
    assert nomes_unicos(anexos) == {
        "1": "a.pdf (2 KB)",
        "2": "a.pdf (4 KB)",
        "3": "a.pdf (4 KB) 2",
        "4": "b.pdf",
    }


class _Estado:
    def __init__(self) -> None:
        self.session_state: dict = {}


def test_chave_idempotencia_muda_so_quando_o_corpo_muda(monkeypatch):
    from componentes import sessao

    monkeypatch.setattr(sessao, "st", _Estado())
    primeira = sessao.chave_idempotencia("nova", {"descricao": "a"})
    assert sessao.chave_idempotencia("nova", {"descricao": "a"}) == primeira
    segunda = sessao.chave_idempotencia("nova", {"descricao": "b"})
    assert segunda != primeira
    assert sessao.chave_idempotencia("nova", {"descricao": "b"}) == segunda
    assert sessao.chave_idempotencia("complementar", {"descricao": "b"}) != segunda  # outra tela
