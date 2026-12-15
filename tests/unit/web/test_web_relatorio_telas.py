"""AppTest de E06/E07 Relatórios gerenciais (#71): gerar com filtros (inclusive vindos do dashboard),
snapshot e gráficos usados, editar e salvar versão, diff, cada decisão com justificativa, Aprovar
desabilitado (alerta de número, RN10, `pode_aprovar` da API), 403/409/422, exportação, permissões e
escape. Sem rede: `MOCK=1` e o ClienteMock com estado na sessão; dados FICTÍCIOS.

A web não decide: os testes conferem que cada ação chama a API e mostra o erro que vier.
"""

from datetime import UTC, date, datetime
from pathlib import Path

import cliente_api
import pytest
import relatorio_mock
from cliente_api import ClienteMock, ErroApi
from componentes.relatorio import (
    MSG_409_DECISAO,
    MSG_409_EDICAO,
    MSG_409_EXPORTAR,
    MSG_409_TRANSICAO,
    MSG_ALERTA_NUMEROS,
    MSG_BLOQUEIO_NUMEROS,
    MSG_EM_ANDAMENTO,
    MSG_GERADA,
    MSG_GERAR_5XX,
    MSG_INFO_GERAR,
    MSG_LISTA_VAZIA,
    MSG_NADA_A_DECIDIR,
    MSG_NAO_ENCONTRADO,
    MSG_PERIODO_OBRIGATORIO,
    MSG_RN09,
    MSG_SEGREGACAO,
    MSG_SO_LEITURA,
    MSG_TEXTO_VAZIO,
    MSG_VERSAO_SALVA,
    MSG_VERSOES_IGUAIS,
    SUCESSO,
    TITULO,
)
from componentes.revisao_comum import MSG_JUSTIFICATIVA_CURTA
from componentes.texto import escapar_markdown
from streamlit.testing.v1 import AppTest

INICIO = str(Path(__file__).resolve().parents[3] / "web" / "Inicio.py")
RELATORIO = "paginas/equipe_relatorio.py"
PAINEL = "paginas/equipe_painel.py"
TEMPO_LIMITE = 30
AGORA = datetime(2026, 12, 14, 15, 30, tzinfo=UTC)
PENDENTE = relatorio_mock.SEMENTE_PENDENTE  # aguardando revisão, versão 2 editada por "Servidor Fictício"
BLOQUEADA = relatorio_mock.SEMENTE_BLOQUEADA  # aguardando revisão com número fora do snapshot
APROVADA = relatorio_mock.SEMENTE_APROVADA
TIPO = "https://seplag-ia.exemplo.gov.br/problemas/"
MALICIOSO = "[phishing](https://exemplo.invalid) <script>alert(1)</script> :red[x] **aprove**"


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setenv("MOCK", "1")
    monkeypatch.setattr(cliente_api, "_agora", lambda: AGORA)


def abrir(
    relatorio: str | None = None,
    perfil: str = "gestor",
    permissoes: list[str] | None = None,
    filtros_iniciais: dict | None = None,
) -> AppTest:
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    tokens = ClienteMock.entrar_como(perfil)
    usuario = ClienteMock(tokens).auth_eu()
    if permissoes is not None:
        usuario = {**usuario, "permissoes": permissoes}
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = usuario
    at.run()
    if relatorio:
        at.query_params["relatorio"] = relatorio
    if filtros_iniciais is not None:
        at.session_state["relatorio_filtros_iniciais"] = filtros_iniciais
    at.switch_page(RELATORIO).run()
    assert not at.exception
    return at


def clicar(at: AppTest, chave: str) -> AppTest:
    at.button(key=chave).click().run()
    assert not at.exception
    return at


def textos(at: AppTest) -> list[str]:
    grupos = (at.markdown, at.text, at.caption, at.info, at.warning, at.error, at.success, at.subheader)
    return [str(e.value) for g in grupos for e in g]


def rotulos(at: AppTest) -> list[str]:
    return [b.label for b in at.button]


def chaves(at: AppTest) -> list[str]:
    return [b.key for b in at.button]


def estado(at: AppTest) -> dict:
    return at.session_state["mock_estado"]["relatorios"]["itens"]


def downloads(at: AppTest) -> list[str]:
    return [b.proto.label for b in at.get("download_button")]


# ------------------------------------------------------------------ E06: lista
def test_lista_mostra_os_relatorios_com_situacao_e_abre_o_detalhe():
    at = abrir()
    assert [t.value for t in at.title] == [TITULO]
    assert "Gerar minuta" in rotulos(at)
    assert sum(1 for r in rotulos(at) if r.startswith("Abrir relatório de")) == 3
    conteudo = " ".join(textos(at))
    assert "Aguardando revisão" in conteudo and "Aprovado" in conteudo
    clicar(at, f"rel_abrir_{APROVADA}")
    assert at.query_params["relatorio"] in (APROVADA, [APROVADA])
    assert at.title[0].value.startswith("Relatório de 01/11/2026 a 30/11/2026")
    clicar(at, "rel_voltar")
    assert [t.value for t in at.title] == [TITULO]


def test_filtro_de_situacao_e_lista_vazia(monkeypatch):
    at = abrir()
    at.selectbox(key="rel_filtro_situacao").set_value("aprovado").run()
    assert sum(1 for r in rotulos(at) if r.startswith("Abrir relatório de")) == 1
    monkeypatch.setattr(
        ClienteMock,
        "relatorios_listar",
        lambda self, *a, **k: {"itens": [], "total": 0, "pagina": 1, "por_pagina": 20},
    )
    at = abrir()
    assert MSG_LISTA_VAZIA in [i.value for i in at.info]


# ------------------------------------------------------------------ E06: gerar
def test_gerar_com_filtros_abre_o_relatorio_novo():
    at = abrir()
    clicar(at, "rel_gerar")
    assert MSG_INFO_GERAR in [i.value for i in at.info]
    at.date_input(key="rel_dlg_periodo").set_value((date(2026, 11, 1), date(2026, 11, 30)))
    at.multiselect(key="rel_dlg_servicos").set_value(["SEP01"])
    clicar(at, "rel_dlg_gerar")
    assert MSG_GERADA in [s.value for s in at.success]
    novo = at.query_params["relatorio"]
    novo = novo[0] if isinstance(novo, list) else novo
    assert estado(at)[novo]["filtros"] == {"inicio": "2026-11-01", "fim": "2026-11-30", "servicos": ["SEP01"]}
    assert not any(str(c).startswith("rel_dlg_") for c in at.session_state)


def test_filtros_do_dashboard_preenchem_o_dialogo():
    filtros = {
        "inicio": "2026-11-01",
        "fim": "2026-11-15",
        "servicos": ["SEP07"],
        "situacoes": ["respondida"],
    }
    at = abrir(filtros_iniciais=filtros)
    assert at.date_input(key="rel_dlg_periodo").value == (date(2026, 11, 1), date(2026, 11, 15))
    assert at.multiselect(key="rel_dlg_servicos").value == ["SEP07"]
    assert at.multiselect(key="rel_dlg_situacoes").value == ["respondida"]
    assert "relatorio_filtros_iniciais" not in at.session_state  # usado uma vez
    clicar(at, "rel_dlg_gerar")
    novo = next(i for i in estado(at).values() if i["filtros"].get("servicos") == ["SEP07"])
    assert novo["filtros"]["situacoes"] == ["respondida"]


def test_botao_do_dashboard_leva_os_filtros_para_o_relatorio():
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    tokens = ClienteMock.entrar_como("gestor")
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = ClienteMock(tokens).auth_eu()
    at.run()
    at.switch_page(PAINEL).run()
    clicar(at, "painel_gerar_relatorio")
    assert [t.value for t in at.title] == [TITULO]
    assert at.date_input(key="rel_dlg_periodo").value == (date(2026, 11, 15), date(2026, 12, 14))


def test_gerar_sem_periodo_completo_nao_chama_a_api(monkeypatch):
    chamadas = []
    monkeypatch.setattr(ClienteMock, "relatorios_gerar", lambda self, *a: chamadas.append(a))
    at = abrir()
    clicar(at, "rel_gerar")
    at.date_input(key="rel_dlg_periodo").set_value((date(2026, 11, 1),))
    clicar(at, "rel_dlg_gerar")
    assert MSG_PERIODO_OBRIGATORIO in [e.value for e in at.error]
    assert chamadas == []


def test_409_em_andamento_mantem_o_dialogo_e_repete_com_a_mesma_chave(monkeypatch):
    chaves_usadas = []

    def em_andamento(self, corpo, chave):
        chaves_usadas.append(chave)
        raise ErroApi(409, type=f"{TIPO}em-andamento", detail="Ainda registrando.", retry_after=2)

    monkeypatch.setattr(ClienteMock, "relatorios_gerar", em_andamento)
    at = abrir()
    clicar(at, "rel_gerar")
    clicar(at, "rel_dlg_gerar")
    assert MSG_EM_ANDAMENTO in [i.value for i in at.info]
    clicar(at, "rel_dlg_gerar")
    assert len(chaves_usadas) == 2 and chaves_usadas[0] == chaves_usadas[1]


@pytest.mark.parametrize(
    ("erro", "mensagem"),
    [
        (ErroApi(503, detail="fora"), MSG_GERAR_5XX),
        (ErroApi(422, type=f"{TIPO}validacao", erros=[{"campo": "fim", "mensagem": MALICIOSO}]), None),
    ],
)
def test_erros_ao_gerar_ficam_no_dialogo(monkeypatch, erro, mensagem):
    def falha(self, corpo, chave):
        raise erro

    monkeypatch.setattr(ClienteMock, "relatorios_gerar", falha)
    at = abrir()
    clicar(at, "rel_gerar")
    clicar(at, "rel_dlg_gerar")
    erros = [e.value for e in at.error]
    assert (mensagem or escapar_markdown(MALICIOSO)) in erros
    assert "rel_dlg_gerar" in chaves(at)  # o diálogo continua aberto


# ------------------------------------------------------------------ E07: texto e dados usados
def test_detalhe_mostra_texto_sem_markdown_rn09_e_dados_usados():
    at = abrir(PENDENTE)
    assert MSG_RN09 in [i.value for i in at.info]
    subtitulos = [s.value for s in at.subheader]
    for secao in relatorio_mock.SECOES:
        assert secao in subtitulos
    assert any("Foram recebidas" in t.value for t in at.text)
    assert {"Indicadores usados", "Gráficos e tabelas usados"} <= set(subtitulos)
    assert len(at.get("vega_lite_chart")) == 6  # G1–G6 com o desenho do dashboard
    titulos_vis = [m.value for m in at.markdown if m.value.startswith("#### ")]
    assert any(t.startswith("#### T5 · ") for t in titulos_vis)  # abaixo de "Gráficos e tabelas usados"
    assert not any(s.startswith("T5 · ") for s in subtitulos)
    assert at.json  # snapshot inteiro
    assert any("Versão dos dados" in c.value and "Modelo" in c.value for c in at.caption)


def test_texto_e_nomes_da_api_sao_escapados(monkeypatch):
    original = ClienteMock.relatorios_obter

    def malicioso(self, relatorio_id):
        relatorio = original(self, relatorio_id)
        relatorio["texto_markdown"] = f"## {MALICIOSO}\n\n{MALICIOSO}"
        relatorio["snapshot"]["indicadores"][0]["nome"] = MALICIOSO
        relatorio["snapshot"]["titulos"]["G2"] = MALICIOSO
        relatorio["modelo"] = MALICIOSO
        return relatorio

    monkeypatch.setattr(ClienteMock, "relatorios_obter", malicioso)
    at = abrir(PENDENTE)
    assert MALICIOSO in [t.value for t in at.text]  # corpo em st.text, cru
    markdown = [m.value for m in (*at.markdown, *at.subheader, *at.caption)]
    assert all("[phishing](" not in v and "<script>" not in v for v in markdown)
    assert escapar_markdown(MALICIOSO) in [s.value for s in at.subheader]
    assert f"#### G2 · {escapar_markdown(MALICIOSO)}" in [m.value for m in at.markdown]


def test_relatorio_desconhecido_avisa(monkeypatch):
    at = abrir("00000000-0000-4000-8000-000000000999")
    assert MSG_NAO_ENCONTRADO in [w.value for w in at.warning]


def test_id_invalido_na_api_real_avisa_que_nao_encontrou(monkeypatch):
    def id_invalido(self, relatorio_id):
        raise ValueError("badly formed hexadecimal UUID string")  # como `_uuid` do ClienteHttp

    monkeypatch.setattr(ClienteMock, "relatorios_obter", id_invalido)
    at = abrir("nao-e-uuid")
    assert MSG_NAO_ENCONTRADO in [w.value for w in at.warning]
    assert not at.error


def test_botoes_abrir_tem_nomes_unicos_com_versao_e_criacao():
    at = abrir()
    abrir_rotulos = [r for r in rotulos(at) if r.startswith("Abrir relatório de")]
    assert len(abrir_rotulos) == len(set(abrir_rotulos)) == 3
    assert all(", versão " in r and ", criado em " in r for r in abrir_rotulos)


def test_versoes_mostram_a_versao_substituida():
    at = abrir(PENDENTE)
    tabela = at.table[-1].value
    assert list(tabela["Situação"]) == ["Substituída", "Aguardando revisão"]


# ------------------------------------------------------------------ E07: editar
def test_editar_salva_versao_e_bloqueia_aprovar_para_quem_editou():
    at = abrir(PENDENTE)
    texto = at.text_area(key="rel_editor_texto").value + "\nObservação FICTÍCIA da gestão."
    at.text_area(key="rel_editor_texto").set_value(texto)
    clicar(at, "rel_salvar")
    assert MSG_VERSAO_SALVA in [s.value for s in at.success]
    assert len(estado(at)[PENDENTE]["versoes"]) == 3
    assert at.button(key="rel_aprovar").label == "Aprovar versão 3..."
    assert at.button(key="rel_aprovar").disabled  # RN10: Carla é a última editora
    assert any(MSG_SEGREGACAO in c.value for c in at.caption)
    assert MSG_SEGREGACAO == "Peça a outra pessoa com perfil de gestor para aprovar."


def test_editar_com_numero_novo_gera_alerta_e_bloqueia_aprovar():
    at = abrir(PENDENTE)
    at.text_area(key="rel_editor_texto").set_value("## Resumo\n\nForam 98765 pedidos.")
    clicar(at, "rel_salvar")
    assert MSG_ALERTA_NUMEROS in [w.value for w in at.warning]


def test_nao_salva_texto_vazio():
    at = abrir(PENDENTE)
    at.text_area(key="rel_editor_texto").set_value("   ")
    clicar(at, "rel_salvar")
    assert any(MSG_TEXTO_VAZIO in c.value for c in at.caption)
    assert len(estado(at)[PENDENTE]["versoes"]) == 2


def test_409_na_edicao_mantem_o_texto_e_oferece_diff_e_recarregar(monkeypatch):
    original = ClienteMock.relatorios_editar

    def concorrente(self, relatorio_id, versao_base, texto):
        item = self._estado["relatorios"]["itens"][relatorio_id]
        relatorio_mock.editar(item, versao_base, "Versão FICTÍCIA de outra pessoa.", "Outra", AGORA, "x")
        return original(self, relatorio_id, versao_base, texto)

    monkeypatch.setattr(ClienteMock, "relatorios_editar", concorrente)
    at = abrir(PENDENTE)
    at.text_area(key="rel_editor_texto").set_value("Meu texto FICTÍCIO.")
    clicar(at, "rel_salvar")
    assert MSG_409_EDICAO in [w.value for w in at.warning]
    assert at.text_area(key="rel_editor_texto").value == "Meu texto FICTÍCIO."
    clicar(at, "rel_conflito_diff")
    assert any("Versão 2 → versão 3" in m.value for m in at.markdown)
    assert at.code
    clicar(at, "rel_recarregar")
    assert at.text_area(key="rel_editor_texto").value == "Versão FICTÍCIA de outra pessoa."


def test_aprovado_nao_tem_editor():
    at = abrir(APROVADA)
    assert not at.text_area
    assert MSG_SO_LEITURA["aprovado"] in [i.value for i in at.info]


# ------------------------------------------------------------------ E07: versões e diferenças
def test_diff_entre_as_duas_ultimas_versoes():
    at = abrir(PENDENTE)
    clicar(at, "rel_comparar")
    assert any("Versão 1 → versão 2" in m.value for m in at.markdown)
    assert "1 linha adicionada, 1 removida" in [m.value for m in at.markdown]
    assert "+Revisar com a equipe" in at.code[0].value


def test_comparar_a_mesma_versao_pede_duas_diferentes():
    at = abrir(PENDENTE)
    at.selectbox(key="rel_diff_de").set_value(2)
    clicar(at, "rel_comparar")
    assert MSG_VERSOES_IGUAIS in [e.value for e in at.error]


# ------------------------------------------------------------------ E07: decisões
def test_aprovar_com_confirmacao_e_depois_exportar():
    at = abrir(PENDENTE)
    clicar(at, "rel_aprovar")
    assert "Aprovar relatório" in rotulos(at)
    clicar(at, "rel_dlg_aprovar")
    assert SUCESSO["aprovar"] in [s.value for s in at.success]
    assert estado(at)[PENDENTE]["situacao"] == "aprovado"
    assert "Exportar Markdown" in downloads(at)
    assert any("Aprovado por Carla" in c.value and "versão 2" in c.value for c in at.caption)


def test_cancelar_fecha_o_dialogo_sem_decidir():
    at = abrir(PENDENTE)
    clicar(at, "rel_aprovar")
    clicar(at, "rel_dlg_cancelar")
    assert "Aprovar relatório" not in rotulos(at)
    assert estado(at)[PENDENTE]["situacao"] == "aguardando_revisao"


@pytest.mark.parametrize(("chave", "situacao"), [("reprovar", "reprovado"), ("corrigir", "em_correcao")])
def test_reprovar_e_pedir_correcao_exigem_justificativa(chave, situacao):
    at = abrir(PENDENTE)
    clicar(at, f"rel_{chave}")
    clicar(at, f"rel_dlg_{chave}")  # vazio: não chama a API
    assert MSG_JUSTIFICATIVA_CURTA in [e.value for e in at.error]
    assert estado(at)[PENDENTE]["situacao"] == "aguardando_revisao"
    at.text_area(key="rel_dlg_justificativa").set_value("  Faltou explicar a queda FICTÍCIA.  ")
    clicar(at, f"rel_dlg_{chave}")
    assert SUCESSO[chave] in [s.value for s in at.success]
    assert estado(at)[PENDENTE]["situacao"] == situacao
    assert estado(at)[PENDENTE]["revisao"]["justificativa"] == "Faltou explicar a queda FICTÍCIA."
    assert "Faltou explicar a queda FICTÍCIA." in [t.value for t in at.text]


def test_reprovado_pode_regerar_a_minuta():
    at = abrir(PENDENTE)
    clicar(at, "rel_reprovar")
    at.text_area(key="rel_dlg_justificativa").set_value("Números confusos FICTÍCIOS.")
    clicar(at, "rel_dlg_reprovar")
    assert "rel_aprovar" not in chaves(at)
    clicar(at, "rel_regerar")
    clicar(at, "rel_dlg_regerar")
    assert SUCESSO["regerar"] in [s.value for s in at.success]
    assert estado(at)[PENDENTE]["situacao"] == "aguardando_revisao"
    assert at.button(key="rel_aprovar").label == "Aprovar versão 3..."


def test_aprovar_desabilitado_com_numero_fora_do_snapshot():
    at = abrir(BLOQUEADA)
    assert MSG_ALERTA_NUMEROS in [w.value for w in at.warning]
    assert at.button(key="rel_aprovar").disabled
    assert any(MSG_BLOQUEIO_NUMEROS in c.value for c in at.caption)
    assert not at.button(key="rel_reprovar").disabled


def test_pode_aprovar_falso_da_api_desabilita_com_o_motivo_escapado(monkeypatch):
    original = ClienteMock.relatorios_obter

    def com_bloqueio(self, relatorio_id):
        return {**original(self, relatorio_id), "pode_aprovar": False, "motivo_nao_pode_aprovar": MALICIOSO}

    monkeypatch.setattr(ClienteMock, "relatorios_obter", com_bloqueio)
    at = abrir(PENDENTE)
    assert at.button(key="rel_aprovar").disabled
    assert any(escapar_markdown(MALICIOSO) in c.value for c in at.caption)


def test_sem_relatorio_aprovar_nao_ha_botoes_de_decisao():
    at = abrir(PENDENTE, permissoes=["conta:propria", "relatorio:gerar"])
    assert not {"rel_aprovar", "rel_reprovar", "rel_corrigir"} & set(chaves(at))
    assert MSG_NADA_A_DECIDIR in [i.value for i in at.info]


def test_403_de_segregacao_da_api_aparece_e_o_relatorio_continua(monkeypatch):
    def segregacao(self, *args, **kwargs):
        raise ErroApi(403, type=f"{TIPO}segregacao-de-funcoes", detail=MALICIOSO)

    monkeypatch.setattr(ClienteMock, "relatorios_decidir", segregacao)
    at = abrir(PENDENTE)
    clicar(at, "rel_aprovar")
    clicar(at, "rel_dlg_aprovar")
    assert escapar_markdown(MALICIOSO) in [e.value for e in at.error]
    assert "Aprovar relatório" not in rotulos(at)
    assert estado(at)[PENDENTE]["situacao"] == "aguardando_revisao"


def test_409_versao_desatualizada_na_decisao_oferece_ver_diferencas(monkeypatch):
    original = ClienteMock.relatorios_decidir

    def concorrente(self, relatorio_id, decisao, versao, justificativa=None):
        item = self._estado["relatorios"]["itens"][relatorio_id]
        relatorio_mock.editar(
            item, versao, item["versoes"][-1]["texto_markdown"] + "\nMais.", "Outra", AGORA, "x"
        )
        return original(self, relatorio_id, decisao, versao, justificativa)

    monkeypatch.setattr(ClienteMock, "relatorios_decidir", concorrente)
    at = abrir(PENDENTE)
    clicar(at, "rel_aprovar")
    clicar(at, "rel_dlg_aprovar")
    assert MSG_409_DECISAO in [i.value for i in at.info]
    assert estado(at)[PENDENTE]["situacao"] == "aguardando_revisao"
    clicar(at, "rel_decisao_diff")
    assert any("Versão 2 → versão 3" in m.value for m in at.markdown)
    assert at.button(key="rel_aprovar").label == "Aprovar versão 3..."


def test_409_de_transicao_avisa_que_a_situacao_mudou(monkeypatch):
    def transicao(self, *args, **kwargs):
        raise ErroApi(409, type=f"{TIPO}transicao-invalida", detail="mudou")

    monkeypatch.setattr(ClienteMock, "relatorios_decidir", transicao)
    at = abrir(PENDENTE)
    clicar(at, "rel_aprovar")
    clicar(at, "rel_dlg_aprovar")
    assert MSG_409_TRANSICAO in [i.value for i in at.info]


def test_422_da_api_fica_no_dialogo(monkeypatch):
    def invalido(self, *args, **kwargs):
        raise ErroApi(422, type=f"{TIPO}validacao", erros=[{"campo": "justificativa", "mensagem": MALICIOSO}])

    monkeypatch.setattr(ClienteMock, "relatorios_decidir", invalido)
    at = abrir(PENDENTE)
    clicar(at, "rel_reprovar")
    at.text_area(key="rel_dlg_justificativa").set_value("Justificativa FICTÍCIA.")
    clicar(at, "rel_dlg_reprovar")
    assert escapar_markdown(MALICIOSO) in [e.value for e in at.error]
    assert "rel_dlg_justificativa" in [t.key for t in at.text_area]


# ------------------------------------------------------------------ E07: exportar
def test_exportar_so_oferece_markdown():
    at = abrir(APROVADA)
    assert downloads(at) == ["Exportar Markdown"]
    guardado = at.session_state["rel_exportacao"][(APROVADA, 1, "md")]
    assert guardado.decode("utf-8") == estado(at)[APROVADA]["versoes"][-1]["texto_markdown"]
    assert not any("PDF" in r for r in rotulos(at))  # PDF não é requisito e a API só exporta md


def test_exportar_409_avisa_que_so_o_aprovado_exporta(monkeypatch):
    def conflito(self, *args, **kwargs):
        raise ErroApi(409, type=f"{TIPO}conflito", detail="x")

    monkeypatch.setattr(ClienteMock, "relatorios_exportar", conflito)
    at = abrir(APROVADA)
    assert MSG_409_EXPORTAR in [i.value for i in at.info]
    assert "Exportar Markdown" not in downloads(at)
