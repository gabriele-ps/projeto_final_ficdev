"""Peças comuns da mesa (#69) e do relatório gerencial (#71), em `web/componentes/revisao_comum.py` (#203).

Junta os casos que antes estavam repetidos em `test_web_revisao.py` e `test_web_relatorio_regras.py`.
Dados FICTÍCIOS.
"""

import pytest
from componentes import mesa, relatorio, revisao, revisao_comum
from componentes.revisao_comum import (
    JUSTIFICATIVA_MAXIMA,
    JUSTIFICATIVA_MINIMA,
    MSG_JUSTIFICATIVA_CURTA,
    MSG_JUSTIFICATIVA_LONGA,
    contar_linhas,
    erro_justificativa,
    frase_contagem,
    mensagens_422,
)
from componentes.texto import escapar_markdown

MALICIOSO = "[phishing](https://exemplo.invalid) <script>x</script> :red[x] **aprove**"


def test_limites_da_justificativa_sao_os_do_contrato():
    assert (JUSTIFICATIVA_MINIMA, JUSTIFICATIVA_MAXIMA) == (5, 2000)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        (None, MSG_JUSTIFICATIVA_CURTA),
        ("", MSG_JUSTIFICATIVA_CURTA),
        ("  abcd  ", MSG_JUSTIFICATIVA_CURTA),
        ("abcde", None),
        ("  Faltou a fonte.  ", None),
        ("x" * 2000, None),
        ("x" * 2001, MSG_JUSTIFICATIVA_LONGA),
    ],
)
def test_justificativa_de_5_a_2000_sem_os_espacos_das_pontas(texto, esperado):
    assert erro_justificativa(texto) == esperado


def test_mensagens_422_escapadas_sem_repetir():
    erros = [{"campo": "a", "mensagem": MALICIOSO}, {"campo": "b", "mensagem": MALICIOSO}, {"campo": "c"}]
    assert mensagens_422(erros, "padrão") == escapar_markdown(MALICIOSO)


def test_mensagens_422_juntam_na_ordem_da_api():
    erros = [{"mensagem": "Primeira."}, {"mensagem": "Segunda."}, {"mensagem": "Primeira."}]
    assert mensagens_422(erros, "padrão") == f"{escapar_markdown('Primeira.')} {escapar_markdown('Segunda.')}"


@pytest.mark.parametrize("erros", [None, [], [{"campo": "a"}, {"mensagem": ""}]])
def test_mensagens_422_sem_mensagem_usam_o_padrao_escapado(erros):
    assert mensagens_422(erros, "Confira: os campos.") == escapar_markdown("Confira: os campos.")


def test_contar_linhas_pula_so_o_cabecalho_do_inicio():
    diff = "--- versão 1\n+++ versão 2\n@@ -1 +1 @@\n-velha\n+nova\n+++outra"
    assert contar_linhas(diff) == (2, 1)
    assert contar_linhas("@@ -1 +1 @@\n-x\n+y") == (1, 1)  # sem cabeçalho, nada é pulado
    assert contar_linhas("@@ -1 +1 @@\n--- lista antiga\n+++ lista nova") == (1, 1)


def test_contar_linhas_vazio():
    assert contar_linhas("") == (0, 0)
    assert contar_linhas(None) == (0, 0)


@pytest.mark.parametrize(
    ("adicionadas", "removidas", "esperado"),
    [
        (1, 1, "1 linha adicionada, 1 removida"),
        (2, 1, "2 linhas adicionadas, 1 removida"),
        (1, 0, "1 linha adicionada, 0 removidas"),
        (3, 0, "3 linhas adicionadas, 0 removidas"),
        (0, 2, "0 linhas adicionadas, 2 removidas"),
    ],
)
def test_frase_contagem(adicionadas, removidas, esperado):
    assert frase_contagem(adicionadas, removidas) == esperado


def test_nenhuma_tela_tem_copia_propria():
    """As regras comuns só existem em `revisao_comum` (#203): nada de cópia que divirja depois."""
    nomes = (
        "erro_justificativa",
        "mensagens_422",
        "contar_linhas",
        "frase_contagem",
        "MSG_JUSTIFICATIVA_CURTA",
    )
    for modulo in (revisao, relatorio):
        assert not any(hasattr(modulo, nome) for nome in nomes), modulo.__name__
    assert mesa.erro_justificativa is revisao_comum.erro_justificativa
