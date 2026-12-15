"""AppTest do E05 Dashboard (#70): permissão, filtros globais, tabelas equivalentes, rodapé, CSV,
estados vazio/erro e escape. Sem rede: `MOCK=1` com dados FICTÍCIOS de `web/painel_mock.py`.
"""

from datetime import UTC, date, datetime
from pathlib import Path

import cliente_api
import pytest
from cliente_api import CODIGOS_GRAFICOS, CODIGOS_TABELAS, ClienteMock, ErroApi
from componentes.layout import TEXTO_SEM_PERMISSAO
from componentes.painel import SEM_BASE, SEM_DADOS, SEM_VALOR
from componentes.texto import escapar_markdown
from streamlit.testing.v1 import AppTest

INICIO = str(Path(__file__).resolve().parents[3] / "web" / "Inicio.py")
PAINEL = "paginas/equipe_painel.py"
TEMPO_LIMITE = 30
AGORA = datetime(2026, 12, 14, 15, 30, tzinfo=UTC)
CODIGOS = CODIGOS_GRAFICOS + CODIGOS_TABELAS
APLICADOS = "painel_filtros"


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setenv("MOCK", "1")
    monkeypatch.setattr(cliente_api, "_agora", lambda: AGORA)


def abrir(perfil: str = "gestor", filtros: dict | None = None) -> AppTest:
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    tokens = ClienteMock.entrar_como(perfil)
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = ClienteMock(tokens).auth_eu()
    if filtros is not None:
        at.session_state[APLICADOS] = filtros
    at.run()
    at.switch_page(PAINEL).run()
    assert not at.exception
    return at


def filtros(**valores) -> dict:
    return {"inicio": None, "fim": None, "servicos": (), "situacoes": (), **valores}


def legendas(at: AppTest) -> list[str]:
    return [c.value for c in at.main.caption]


def subtitulos(at: AppTest) -> list[str]:
    return [s.value for s in at.subheader]


def botao(at: AppTest, rotulo: str):
    return next(b for b in at.button if b.label == rotulo)


def graficos(at: AppTest) -> list:
    return at.get("vega_lite_chart")


@pytest.fixture
def chamadas(monkeypatch) -> list[tuple[str, dict]]:
    """Espiona as chamadas do dashboard (resumo e visualizações) sem mudar o resultado."""
    registro: list[tuple[str, dict]] = []
    resumo, visualizacao = ClienteMock.dashboard_resumo, ClienteMock.dashboard_visualizacao

    def espiar_resumo(self, **argumentos):
        registro.append(("resumo", argumentos))
        return resumo(self, **argumentos)

    def espiar_vis(self, codigo, **argumentos):
        registro.append((codigo, argumentos))
        return visualizacao(self, codigo, **argumentos)

    monkeypatch.setattr(ClienteMock, "dashboard_resumo", espiar_resumo)
    monkeypatch.setattr(ClienteMock, "dashboard_visualizacao", espiar_vis)
    return registro


# ------------------------------------------------------------------ permissão
@pytest.mark.parametrize("perfil", ["gestor", "auditor", "admin"])
def test_gestao_ve_o_dashboard_completo(perfil):
    at = abrir(perfil)
    assert [t.value for t in at.title] == ["Dashboard"]
    assert [s for s in subtitulos(at) if s[:1] in "GT"] == [s for s in subtitulos(at) if s != "Filtros"]
    assert len([s for s in subtitulos(at) if s != "Filtros"]) == 12
    assert len(at.metric) == 10
    assert len(graficos(at)) == 6
    assert [t.label for t in at.tabs] == ["Visão geral", "Tabelas"]


@pytest.mark.parametrize("perfil", ["atendente", "revisor", "solicitante", "curador_acervo"])
def test_sem_dashboard_ver_nao_ve_nada(perfil, chamadas):
    at = abrir(perfil)
    assert [w.value for w in at.warning] == [TEXTO_SEM_PERMISSAO]
    assert not at.metric and not graficos(at)
    assert chamadas == []  # nem chega a chamar a API


def test_so_quem_gera_relatorio_ve_o_botao():
    assert any(b.label == "Gerar relatório com estes filtros" for b in abrir("gestor").button)
    assert not any(b.label == "Gerar relatório com estes filtros" for b in abrir("auditor").button)


def test_gerar_relatorio_leva_os_filtros_efetivos():
    at = abrir("gestor", filtros(servicos=("SEP01",)))
    botao(at, "Gerar relatório com estes filtros").click().run()
    # A tela de relatório (#71) consome os filtros uma vez e abre o diálogo de geração preenchido.
    assert "relatorio_filtros_iniciais" not in at.session_state
    assert [t.value for t in at.title] == ["Relatórios gerenciais"]
    assert at.date_input(key="rel_dlg_periodo").value == (date(2026, 11, 15), date(2026, 12, 14))
    assert at.multiselect(key="rel_dlg_servicos").value == ["SEP01"]


# ------------------------------------------------------------------ cabeçalho e indicadores
def test_periodo_usado_e_versao_dos_dados():
    at = abrir()
    assert any(
        c.startswith("Período usado: 15/11/2026 a 14/12/2026 · dados de 14/12/2026") for c in legendas(at)
    )


def test_indicador_mostra_valor_base_e_definicao():
    at = abrir()
    sla = next(m for m in at.metric if m.label == "Cumprimento de SLA")
    assert sla.value.endswith(" %")
    assert any(c.endswith(" de " + c.split(" de ")[-1]) for c in legendas(at))
    como = next(e for e in at.expander if e.label == "Como cada indicador é calculado")
    definicoes = [m.value for m in como.markdown]
    assert any(d.startswith("**Cumprimento de SLA**: Minutas aprovadas dentro do prazo") for d in definicoes)


def test_destaques_vem_primeiro_e_os_demais_ficam_recolhidos():
    at = abrir()
    rotulos = [m.label for m in at.metric]
    assert rotulos[0].startswith("Solicitações")
    assert rotulos[1:3] == ["Respondidas", "Em análise"]
    outros = next(e for e in at.expander if e.label.startswith("Outros indicadores"))
    assert outros.metric and all(m.label not in rotulos[:4] for m in outros.metric)


def test_indicador_sem_base_mostra_traco_e_aviso():
    at = abrir(filtros=filtros(inicio=date(2020, 1, 1), fim=date(2020, 1, 31)))
    satisfacao = next(m for m in at.metric if m.label == "Satisfação")
    assert satisfacao.value == SEM_VALOR
    assert SEM_BASE in legendas(at)


# ------------------------------------------------------------------ visualizações
def test_cada_visualizacao_tem_rodape_com_definicao_e_periodo():
    at = abrir()
    assert sum(c.startswith("Como é calculado: ") for c in legendas(at)) == 12
    assert (
        sum(c.startswith("Período: 15/11/2026 a 14/12/2026 · versão dos dados ") for c in legendas(at)) == 12
    )


def test_cada_grafico_tem_resumo_em_texto_e_tabela_equivalente_com_csv():
    at = abrir()
    expanders = [e for e in at.expander if e.label.startswith("Dados do gráfico ")]
    assert [e.label for e in expanders] == [f"Dados do gráfico {c} (tabela)" for c in CODIGOS_GRAFICOS]
    for expander in expanders:
        assert len(expander.table) == 1
        assert len(expander.get("download_button")) == 1
    resumos = [m.value for m in at.main.markdown if " pontos, de " in m.value or "Um ponto" in m.value]
    assert len(resumos) >= 6
    rotulos_csv = [b.proto.label for b in at.get("download_button")]
    assert rotulos_csv == [f"Baixar CSV de {codigo}" for codigo in CODIGOS]


def test_tabelas_t1_a_t6_com_cabecalho_do_contrato():
    at = abrir()
    assert len(at.table) == 12  # 6 equivalentes dos gráficos + T1–T6
    t1 = at.table[6].value
    assert list(t1.columns) == ["Protocolo", "Serviço", "Situação", "Dias em aberto", "Prazo", "Responsável"]
    assert t1.iloc[0, 0].startswith("SEPLAG\\-2026\\-")  # célula escapada: st.table lê Markdown


def test_filtros_globais_vao_para_todas_as_chamadas(chamadas):
    at = abrir()
    at.multiselect(key="painel_servicos").set_value(["SEP07"])
    at.multiselect(key="painel_situacoes").set_value(["respondida"])
    chamadas.clear()
    botao(at, "Aplicar filtros").click().run()
    assert not at.exception
    esperado = {"inicio": None, "fim": None, "servicos": ["SEP07"], "situacoes": ["respondida"]}
    assert sorted(nome for nome, _ in chamadas) == sorted(["resumo", *CODIGOS])
    assert all(argumentos == esperado for _, argumentos in chamadas)
    g2 = next(e for e in at.expander if e.label == "Dados do gráfico G2 (tabela)")
    assert list(g2.table[0].value["Serviço"]) == ["Licenças"]


def test_periodo_do_filtro_vai_para_a_api(chamadas):
    at = abrir()
    at.date_input(key="painel_periodo").set_value((date(2026, 12, 1), date(2026, 12, 7)))
    chamadas.clear()
    botao(at, "Aplicar filtros").click().run()
    assert {(a["inicio"], a["fim"]) for _, a in chamadas} == {(date(2026, 12, 1), date(2026, 12, 7))}
    assert any(c.startswith("Período usado: 01/12/2026 a 07/12/2026") for c in legendas(at))


def test_limpar_filtros_volta_ao_padrao(chamadas):
    at = abrir(filtros=filtros(servicos=("SEP01",)))
    chamadas.clear()
    botao(at, "Limpar filtros").click().run()
    assert all(a["servicos"] == [] and a["inicio"] is None for _, a in chamadas)
    assert at.multiselect(key="painel_servicos").value == []


def test_periodo_sem_dados_mostra_estado_vazio_em_todas():
    at = abrir(filtros=filtros(inicio=date(2020, 1, 1), fim=date(2020, 1, 31)))
    assert [i.value for i in at.info].count(SEM_DADOS) == 12
    assert not graficos(at)
    assert sum(c.startswith("Como é calculado: ") for c in legendas(at)) == 12


def test_filtro_recusado_mostra_a_mensagem_e_para(monkeypatch):
    def recusar(self, **argumentos):
        raise ErroApi(
            422,
            erros=[{"campo": "fim", "mensagem": "A data final precisa ser igual ou depois da data inicial."}],
        )

    monkeypatch.setattr(ClienteMock, "dashboard_resumo", recusar)
    at = abrir()
    assert [e.value for e in at.error] == ["A data final precisa ser igual ou depois da data inicial\\."]
    assert not at.tabs


def test_erro_num_bloco_nao_derruba_os_outros(monkeypatch):
    original = ClienteMock.dashboard_visualizacao

    def falhar_g2(self, codigo, **argumentos):
        if codigo == "G2":
            raise ErroApi(503, correlation_id="abcdef12-0000-4000-8000-000000000000")
        return original(self, codigo, **argumentos)

    monkeypatch.setattr(ClienteMock, "dashboard_visualizacao", falhar_g2)
    at = abrir()
    assert [e.value for e in at.error] == ["Não conseguimos carregar este gráfico."]
    assert any(b.label == "Tentar de novo" for b in at.button)
    assert len(graficos(at)) == 5
    assert "Código para suporte: abcdef12. Informe este código à equipe do projeto." in legendas(at)


def test_erro_no_resumo_mantem_graficos_e_tabelas(monkeypatch):
    def falhar(self, **argumentos):
        raise ErroApi(0)

    monkeypatch.setattr(ClienteMock, "dashboard_resumo", falhar)
    at = abrir()
    assert "Não conseguimos carregar os indicadores." in [e.value for e in at.error]
    assert len(graficos(at)) == 6 and len(at.table) == 12


def test_texto_da_api_e_escapado(monkeypatch):
    original = ClienteMock.dashboard_visualizacao

    def malicioso(self, codigo, **argumentos):
        vis = original(self, codigo, **argumentos)
        if codigo == "T6":
            vis["titulo"] = "**Fontes** [clique](http://exemplo.invalido)"
            vis["definicao"] = ":red[alerta] <b>x</b>"
            vis["linhas"][0][0] = '=HYPERLINK("http://exemplo.invalido") *negrito*'
        return vis

    monkeypatch.setattr(ClienteMock, "dashboard_visualizacao", malicioso)
    at = abrir()
    assert f"T6 · {escapar_markdown('**Fontes** [clique](http://exemplo.invalido)')}" in subtitulos(at)
    assert f"Como é calculado: {escapar_markdown(':red[alerta] <b>x</b>')}" in legendas(at)
    assert "[clique]" not in str(subtitulos(at))
    celula = at.table[-1].value.iloc[0, 0]
    assert celula == escapar_markdown('=HYPERLINK("http://exemplo.invalido") *negrito*')
    assert "\\*negrito\\*" in celula


def test_tabela_grande_e_paginada_em_50(monkeypatch):
    original = ClienteMock.dashboard_visualizacao

    def grande(self, codigo, **argumentos):
        vis = original(self, codigo, **argumentos)
        if codigo == "T1":
            vis["linhas"] = [
                [f"SEPLAG-2026-{i:06d}", "Licenças", "Recebida", 1, "2026-12-20", None] for i in range(120)
            ]
        return vis

    monkeypatch.setattr(ClienteMock, "dashboard_visualizacao", grande)
    at = abrir()
    pagina = at.selectbox(key="painel_pagina_T1")
    assert pagina.options == ["Página 1 de 3", "Página 2 de 3", "Página 3 de 3"]
    assert pagina.label == "Página da tabela T1"
    assert len(at.table[6].value) == 50
    pagina.set_value(3).run()
    assert len(at.table[6].value) == 20
    assert "Linhas 101 a 120 de 120. O CSV traz todas." in legendas(at)


@pytest.mark.parametrize("status", [401, 403])
def test_sessao_ou_permissao_perdida_mostra_uma_mensagem_e_para(monkeypatch, chamadas, status):
    def recusar(self, **argumentos):
        raise ErroApi(status)

    monkeypatch.setattr(ClienteMock, "dashboard_resumo", recusar)
    at = abrir()
    assert [e.value for e in at.error] == [ErroApi(status).mensagem_amigavel]
    assert not any(b.label == "Tentar de novo" for b in at.button)
    assert not at.tabs and not graficos(at) and not at.table
    assert [nome for nome, _ in chamadas if nome != "resumo"] == []  # nenhuma visualização pedida
