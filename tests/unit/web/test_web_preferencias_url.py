"""S20: sessão × URL (troca de página e F5) e texto do sino, sem Streamlit rodando."""

from componentes.acessibilidade import gravar_query_params, sincronizar_preferencias
from componentes.layout import rotulo_sino
from componentes.sessao import CHAVE_PREFERENCIAS
from estilo.preferencias import PreferenciasAcessibilidade


def test_f5_le_da_url_e_guarda_na_sessao():
    params = {"fonte": "grande", "contraste": "0"}
    estado: dict = {}
    prefs = sincronizar_preferencias(params, estado)
    assert prefs == PreferenciasAcessibilidade(tamanho_texto="grande", alto_contraste=False)
    assert estado[CHAVE_PREFERENCIAS] is prefs
    assert params == {"fonte": "grande", "contraste": "0"}


def test_troca_de_pagina_regrava_a_url_a_partir_da_sessao():
    prefs = PreferenciasAcessibilidade(tamanho_texto="muito_grande", resposta_completa=True)
    estado = {CHAVE_PREFERENCIAS: prefs}
    params: dict = {"protocolo": "SEPLAG-2026-000123"}  # a troca de página limpou os da S20
    assert sincronizar_preferencias(params, estado) is prefs
    assert params == {"protocolo": "SEPLAG-2026-000123", "fonte": "muito_grande", "completa": "1"}


def test_gravar_remove_o_que_voltou_ao_padrao_e_preserva_outros_parametros():
    params = {"fonte": "grande", "voz": "1", "protocolo": "SEPLAG-2026-000097"}
    gravar_query_params(PreferenciasAcessibilidade(), params)
    assert params == {"protocolo": "SEPLAG-2026-000097"}


def test_de_query_params_vazio_devolve_o_padrao():
    assert PreferenciasAcessibilidade.de_query_params({}) == PreferenciasAcessibilidade()


def test_rotulo_sino():
    assert rotulo_sino(3) == "Notificações (3)"
    assert rotulo_sino(0) == "Notificações"
    assert rotulo_sino(None) == "Notificações"
