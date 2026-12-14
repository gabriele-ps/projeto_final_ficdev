"""Renderização Streamlit dos componentes base, sem navegador (AppTest)."""

import pytest
from componentes.situacao import rotulo_situacao
from estilo.preferencias import PreferenciasAcessibilidade
from streamlit.testing.v1 import AppTest


def _app_completo():
    from datetime import date

    from componentes.visual import (
        aplicar_estilo,
        aviso_prototipo,
        mostrar_resumo_erros,
        mostrar_situacao,
        mostrar_sla,
    )
    from estilo.preferencias import PreferenciasAcessibilidade

    aplicar_estilo(PreferenciasAcessibilidade(tamanho_texto="grande", alto_contraste=True))
    mostrar_resumo_erros(["CPF", "Senha"])
    mostrar_situacao("aguardando_revisao", "solicitante")
    mostrar_situacao("aguardando_complementacao", "solicitante", date(2026, 12, 31))
    mostrar_sla("vencida", date(2026, 12, 20))
    aviso_prototipo()


@pytest.fixture(scope="module")
def app() -> AppTest:
    return AppTest.from_function(_app_completo).run()


def test_renderiza_sem_excecao(app):
    assert not app.exception


def test_resumo_de_erros_vem_primeiro_e_tem_icone_e_texto(app):
    assert app.error[0].value == "Confira 2 campos: CPF, Senha."


def test_aviso_de_prototipo_e_o_ultimo_bloco_com_texto_exato(app):
    assert (
        app.caption[-1].value
        == "Atenção: Protótipo acadêmico — não é canal oficial da SEPLAG-MT."  # texto da ADR-008
    )


def test_apoios_e_prazos_aparecem_em_texto(app):
    textos = [c.value for c in app.caption]
    assert "Estamos analisando seu pedido." in textos
    assert "Falta uma informação. Envie até 31/12/2026." in textos
    assert "Prazo: 20/12/2026" in textos


def test_selo_do_solicitante_em_aguardando_revisao_diz_em_analise(app):
    selos = [m.value for m in app.markdown if "-badge[" in m.value]
    assert any("Em análise" in selo for selo in selos)
    assert not any("Aguardando revisão" in m.value for m in app.markdown)


def test_rotulo_situacao_none_levanta():
    with pytest.raises(ValueError):
        rotulo_situacao(None)  # type: ignore[arg-type]


def test_de_query_params_vazio_devolve_o_padrao():
    assert PreferenciasAcessibilidade.de_query_params({}) == PreferenciasAcessibilidade()


def test_resumo_de_erros_vazio_nao_renderiza():
    def app_sem_erro():
        from componentes.visual import mostrar_resumo_erros

        mostrar_resumo_erros([])

    at = AppTest.from_function(app_sem_erro).run()
    assert not at.exception
    assert len(at.error) == 0
