"""Blocos do protótipo aprovado (#124) e S01 montada com eles."""

from pathlib import Path

import pytest
from cliente_api import ClienteMock
from componentes.portal import ICONE_PADRAO, ICONE_SERVICO, icone_servico
from estilo.css import montar_css
from streamlit.testing.v1 import AppTest

INICIO = str(Path(__file__).resolve().parents[3] / "web" / "Inicio.py")


@pytest.fixture
def _mock(monkeypatch):
    monkeypatch.setenv("MOCK", "1")
    monkeypatch.setenv("AMBIENTE", "desenvolvimento")


def test_todo_servico_do_catalogo_tem_icone():
    codigos = {s["codigo"] for s in ClienteMock().listar_servicos()} - {"GERAL"}
    assert codigos <= set(ICONE_SERVICO)
    assert icone_servico("SEP04") == ":material/receipt_long:"
    assert icone_servico("NOVO") == f":material/{ICONE_PADRAO}:"


def test_css_tem_grade_cartao_painel_e_destaque():
    css = montar_css()
    for seletor in (
        '[class*="st-key-sx_grade_"]',
        '[class*="st-key-sx_tile_"]',
        '[class*="st-key-sx_painel_"]',
    ):
        assert seletor in css
    assert ".st-key-sx_destaque" in css and "repeat(auto-fill, minmax(10rem, 1fr))" in css


def test_foco_do_teclado_aparece_no_cartao_de_servico():
    """WCAG 2.4.7: o cartão não corta o anel de foco, que fica por dentro da borda."""
    css = montar_css()
    inicio = css.index('[class*="st-key-sx_tile_"] {')
    bloco = css[inicio : css.index("}", inicio)]
    assert "overflow: hidden" not in bloco
    assert '[class*="st-key-sx_tile_"] [data-testid="stBaseButton-secondary"]:focus-visible' in css


def test_s01_tem_um_cartao_por_servico_e_painel_de_ajuda(_mock):
    at = AppTest.from_file(INICIO, default_timeout=10).run()
    assert not at.exception
    servicos = [s for s in ClienteMock().listar_servicos() if s["codigo"] != "GERAL"]
    acoes = [b for b in at.main.button if b.key and b.key.startswith("bv_perguntar_")]
    assert len(acoes) == len(servicos)
    assert at.button(key="bv_assistente").label == "Acessar assistente virtual"
    at.button(key="bv_assistente").click().run()
    assert [t.value for t in at.title] == ["Entrar"]


def test_entrar_e_criar_conta_usam_a_tela_dividida_sem_abas(_mock):
    at = AppTest.from_file(INICIO, default_timeout=10).run()
    for pagina, titulo in (
        ("paginas/publico_entrar.py", "Entrar"),
        ("paginas/publico_cadastro.py", "Criar conta"),
    ):
        at.switch_page(pagina).run()
        assert not at.exception
        assert [t.value for t in at.title] == [titulo]
        rotulos = [p.label for p in at.main.page_link]
        assert "Voltar ao portal" in rotulos
        assert "Início" not in rotulos  # sem abas nas telas de entrada (protótipo)
        assert any("Plataforma de Atendimento Inteligente" in h.proto.body for h in at.main.get("html"))


def test_aceite_pendente_nao_mostra_voltar_ao_portal(_mock):
    at = AppTest.from_file(INICIO, default_timeout=10)
    tokens = ClienteMock.entrar_como("solicitante")
    usuario = ClienteMock(tokens).auth_eu()
    usuario["aceites_pendentes"] = [{"tipo": "termo_uso", "versao_vigente": "1.1"}]
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = usuario
    at.run()
    assert [t.value for t in at.title] == ["Termos atualizados"]
    assert "Voltar ao portal" not in [p.label for p in at.main.page_link]
