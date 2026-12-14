"""Tema do Streamlit, CSS e preferências: tudo coerente com os tokens e sem JS."""

import re
import tomllib
from pathlib import Path

import pytest
from estilo.css import montar_css, variaveis_css
from estilo.preferencias import PreferenciasAcessibilidade
from estilo.tokens import ALTO_CONTRASTE, NORMAL

RAIZ = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def tema() -> dict:
    return tomllib.loads((RAIZ / ".streamlit" / "config.toml").read_text(encoding="utf-8"))["theme"]


def test_tema_usa_os_tokens(tema):
    assert tema["base"] == "light"
    esperado = {
        "primaryColor": "primaria",
        "backgroundColor": "fundo",
        "secondaryBackgroundColor": "fundo_secundario",
        "textColor": "texto",
        "linkColor": "link",
        "borderColor": "borda",
        "redColor": "erro",
        "redTextColor": "erro",
        "redBackgroundColor": "fundo_erro",
        "orangeColor": "atencao",
        "orangeTextColor": "atencao",
        "orangeBackgroundColor": "fundo_atencao",
        "yellowColor": "atencao",
        "yellowTextColor": "atencao",
        "yellowBackgroundColor": "fundo_atencao",
        "greenColor": "sucesso",
        "greenTextColor": "sucesso",
        "greenBackgroundColor": "fundo_sucesso",
        "blueColor": "info",
        "blueTextColor": "info",
        "blueBackgroundColor": "fundo_info",
        "grayColor": "neutro",
        "grayTextColor": "neutro",
        "grayBackgroundColor": "fundo_neutro",
    }
    for chave, token in esperado.items():
        assert tema[chave].upper() == NORMAL[token].upper(), chave


def test_css_so_usa_variaveis_definidas():
    css = montar_css(PreferenciasAcessibilidade(alto_contraste=True))
    usadas = set(re.findall(r"var\((--sx-[a-z0-9-]+)\)", css))
    definidas = set(re.findall(r"(--sx-[a-z0-9-]+):", css))
    assert usadas
    assert usadas <= definidas, usadas - definidas


def test_css_basico_tem_foco_scroll_padding_caption_e_forced_colors():
    css = montar_css()
    assert ":focus-visible" in css
    assert "var(--sx-foco-espessura)" in css
    assert "--sx-foco-espessura:3px" in css
    assert "scroll-padding-bottom" in css
    assert "stCaptionContainer" in css
    assert "prefers-reduced-motion" in css
    assert "forced-colors: active" in css


def test_css_nao_tem_javascript_nem_importacao_externa():
    css = montar_css(PreferenciasAcessibilidade(tamanho_texto="grande", alto_contraste=True)).lower()
    for proibido in ("<script", "javascript:", "@import", "url(http", "expression("):
        assert proibido not in css


def test_tamanho_do_texto():
    assert "html{font-size" not in montar_css(PreferenciasAcessibilidade())
    assert "html{font-size:125%;}" in montar_css(PreferenciasAcessibilidade(tamanho_texto="grande"))
    assert "html{font-size:150%;}" in montar_css(PreferenciasAcessibilidade(tamanho_texto="muito_grande"))


def test_alto_contraste_ligado_desligado_e_automatico():
    marca = variaveis_css(ALTO_CONTRASTE)
    assert marca in montar_css(PreferenciasAcessibilidade(alto_contraste=True))
    assert "prefers-contrast: more" not in montar_css(PreferenciasAcessibilidade(alto_contraste=True))
    desligado = montar_css(PreferenciasAcessibilidade(alto_contraste=False))
    assert marca not in desligado
    assert "prefers-contrast" not in desligado
    automatico = montar_css(PreferenciasAcessibilidade())
    assert "@media (prefers-contrast: more)" in automatico
    assert marca in automatico


def test_preferencias_validam_tamanho():
    with pytest.raises(ValueError):
        PreferenciasAcessibilidade(tamanho_texto="gigante")


def test_query_params_ida_e_volta():
    prefs = PreferenciasAcessibilidade("grande", True, True, True)
    assert prefs.para_query_params() == {"fonte": "grande", "contraste": "1", "voz": "1", "completa": "1"}
    assert PreferenciasAcessibilidade.de_query_params(prefs.para_query_params()) == prefs
    assert PreferenciasAcessibilidade().para_query_params() == {}
    assert PreferenciasAcessibilidade(alto_contraste=False).para_query_params() == {"contraste": "0"}


def test_query_params_invalidos_viram_padrao():
    prefs = PreferenciasAcessibilidade.de_query_params(
        {"fonte": "<script>", "contraste": "talvez", "voz": "sim", "completa": "2"}
    )
    assert prefs == PreferenciasAcessibilidade()


def test_alto_contraste_preserva_rotulo_claro_do_botao_primario():
    """O <p> do rótulo do botão seria pintado de preto pela regra geral de texto (1,58:1)."""
    css = montar_css(PreferenciasAcessibilidade(alto_contraste=True))
    assert re.search(
        r'\.stApp button\[kind="primary"\] \*[^{]*\{\s*color: var\(--sx-texto-sobre-primaria\) !important;',
        css,
    )


def test_caption_nao_repinta_links():
    css = montar_css(PreferenciasAcessibilidade())
    assert '[data-testid="stCaptionContainer"] *:not(a)' in css
