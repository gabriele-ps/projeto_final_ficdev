"""Marca e moldura (#121, #124): cabeçalho com a logo negativa, aviso único no rodapé, cores do protótipo."""

from pathlib import Path

import pytest
from cliente_api import ClienteMock
from componentes.marca import (
    ALTURA_LOGO_CABECALHO_PX,
    CAMINHO_LOGO,
    CAMINHO_LOGO_NEGATIVA,
    LARGURA_MINIMA_MANUAL_PX,
    TEXTO_ALT_LOGO,
    html_cabecalho,
    largura_logo_cabecalho_px,
)
from componentes.visual import TEXTO_AVISO_PROTOTIPO
from estilo.css import montar_css
from estilo.preferencias import PreferenciasAcessibilidade
from estilo.tokens import FONTE, NORMAL
from streamlit.testing.v1 import AppTest

INICIO = str(Path(__file__).resolve().parents[3] / "web" / "Inicio.py")
PNG = b"\x89PNG\r\n\x1a\n"


@pytest.fixture
def _mock(monkeypatch):
    monkeypatch.setenv("MOCK", "1")
    monkeypatch.setenv("AMBIENTE", "desenvolvimento")


def _htmls(bloco) -> list[str]:
    return [e.proto.body for e in bloco.get("html")]


def test_logos_existem_e_sao_png():
    assert CAMINHO_LOGO.read_bytes()[:8] == PNG
    assert CAMINHO_LOGO_NEGATIVA.read_bytes()[:8] == PNG


def test_cabecalho_tem_logo_negativa_com_texto_alternativo_sem_distorcer():
    html = html_cabecalho()
    assert html.startswith('<header class="sx-cabecalho">')
    assert 'alt="SEPLAG' in html and "Governo de Mato Grosso" in TEXTO_ALT_LOGO
    assert f'height="{ALTURA_LOGO_CABECALHO_PX}"' in html and "width:auto" in html
    assert "data:image/png;base64," in html  # sem pedido a servidor externo
    assert largura_logo_cabecalho_px() >= LARGURA_MINIMA_MANUAL_PX


def test_aviso_de_prototipo_tem_o_texto_da_adr_008():
    assert TEXTO_AVISO_PROTOTIPO == ("Atenção: Protótipo acadêmico — não é canal oficial da SEPLAG-MT.")


def test_logo_nunca_aparece_sem_o_selo_de_prototipo():
    """ADR-008: falha se a logo for desenhada sem a faixa de protótipo no mesmo cabeçalho."""
    html = html_cabecalho()
    assert html.count("<img") == 1
    selo = f'<span class="sx-selo-prototipo" role="note">{TEXTO_AVISO_PROTOTIPO}</span>'
    assert selo in html
    assert html.index("<img") < html.index(selo) < html.index("</header>")


def test_cores_e_fonte_do_prototipo():
    assert NORMAL["primaria"] == "#293273"
    assert NORMAL["menu_fundo"] == NORMAL["primaria"]
    assert FONTE.startswith("Segoe UI")


def test_css_tem_cabecalho_menu_e_rodape():
    css = montar_css(PreferenciasAcessibilidade(alto_contraste=True))
    for seletor in (
        ".sx-cabecalho",
        ".sx-selo-prototipo",
        ".st-key-sx_cabecalho_acoes",
        ".st-key-sx_rodape",
        ".st-key-sx_menu_atual",
    ):
        assert seletor in css
    assert "--sx-fonte:Segoe UI" in css


def test_sem_login_cabecalho_com_selo_e_aviso_no_rodape(_mock):
    at = AppTest.from_file(INICIO, default_timeout=10).run()
    assert not at.exception
    cabecalhos = [h for h in _htmls(at.main) if h.startswith('<header class="sx-cabecalho">')]
    assert len(cabecalhos) == 1 and TEXTO_AVISO_PROTOTIPO in cabecalhos[0]  # topo (ADR-008)
    assert len(at.sidebar) == 0  # sem menu lateral antes do login
    avisos = [c.value for c in at.caption if TEXTO_AVISO_PROTOTIPO in c.value]
    assert len(avisos) == 1


def test_aceite_pendente_mostra_cabecalho_e_menu_vazio(_mock):
    at = AppTest.from_file(INICIO, default_timeout=10)
    tokens = ClienteMock.entrar_como("solicitante")
    usuario = ClienteMock(tokens).auth_eu()
    usuario["aceites_pendentes"] = [{"tipo": "termo_uso", "versao_vigente": "1.1"}]
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = usuario
    at.run()
    assert not at.exception
    assert any(h.startswith('<header class="sx-cabecalho">') for h in _htmls(at.main))
    assert [p.value for p in at.sidebar.page_link] == []
    assert at.button(key="botao_sair").label == "Sair da conta"
