"""Regras puras do dashboard (#70): formatação, CSV seguro, espec e gráficos Altair."""

import ast
import csv
import io
import json
from datetime import UTC, datetime
from pathlib import Path

import cliente_api
import painel_mock
import pytest
from cliente_api import CODIGOS_GRAFICOS, SITUACOES_SOLICITACAO, ClienteMock
from componentes.graficos_painel import CORES_SITUACAO, ORDEM_PILHA, PALETA, montar_grafico
from componentes.painel import (
    ESPEC_GRAFICOS,
    ESPEC_GRAFICOS_MOCK,
    SEM_BASE,
    SEM_DADOS,
    SEM_VALOR,
    base_indicador,
    celula_segura,
    espec_valida,
    formatar_celula,
    formatar_indicador,
    gerar_csv,
    linhas_formatadas,
    nome_arquivo_csv,
    paginas,
    periodo_texto,
    resumo_grafico,
)
from componentes.situacao import rotulo_situacao

AGORA = datetime(2026, 12, 14, 15, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def _relogio(monkeypatch):
    monkeypatch.setattr(cliente_api, "_agora", lambda: AGORA)


def vis_mock(codigo: str, **filtros) -> dict:
    return ClienteMock(ClienteMock.entrar_como("gestor")).dashboard_visualizacao(codigo, **filtros)


def vis_falsa(linhas: list, colunas: list | None = None, **extras) -> dict:
    colunas = colunas or [
        {"nome": "nome", "rotulo": "Nome", "tipo": "texto"},
        {"nome": "qtd", "rotulo": "Quantidade", "tipo": "inteiro"},
        {"nome": "taxa", "rotulo": "Taxa", "tipo": "percentual"},
    ]
    base = {
        "codigo": "T2",
        "titulo": "Teste",
        "tipo": "tabela",
        "colunas": colunas,
        "linhas": linhas,
        "definicao": "def",
        "filtros": {"inicio": "2026-11-15", "fim": "2026-12-14"},
        "versao_dados": "abc",
    }
    return {**base, **extras}


# ------------------------------------------------------------------ formatação
@pytest.mark.parametrize(
    ("valor", "tipo", "esperado"),
    [
        (1234, "inteiro", "1.234"),
        (87.5, "percentual", "87,5 %"),
        (36.25, "decimal", "36,25"),
        ("2026-11-05", "data", "05/11/2026"),
        ("2026-12-14T15:00:00Z", "data_hora", "14/12/2026 11:00"),  # Cuiabá = UTC-4
        (None, "inteiro", SEM_VALOR),
        ("Concursos", "texto", "Concursos"),
        ("não é número", "inteiro", "não é número"),
    ],
)
def test_formatar_celula(valor, tipo, esperado):
    assert formatar_celula(valor, tipo) == esperado


@pytest.mark.parametrize(
    ("unidade", "valor", "esperado"),
    [
        ("percentual", 87.5, "87,5 %"),
        ("horas", 36, "36 h"),
        ("dolares", 0.004, "US$ 0,004"),
        ("dolares", 12.5, "US$ 12,5"),
        ("contagem", 1280, "1.280"),
        ("razao", 0.87, "0,87"),
        ("percentual", None, SEM_VALOR),
    ],
)
def test_formatar_indicador_por_unidade(unidade, valor, esperado):
    assert formatar_indicador({"valor": valor, "unidade": unidade}) == esperado


def test_base_do_indicador():
    assert (
        base_indicador({"valor": 87.5, "unidade": "percentual", "numerador": 14, "denominador": 16})
        == "14 de 16"
    )
    assert (
        base_indicador({"valor": None, "unidade": "percentual", "numerador": 0, "denominador": 0}) == SEM_BASE
    )
    assert base_indicador({"valor": 12, "unidade": "contagem", "numerador": 12, "denominador": None}) is None
    custo = {"valor": 0.0076, "unidade": "dolares", "numerador": 0.9279, "denominador": 122}
    assert base_indicador(custo) == "US$ 0,9279 em 122"


def test_linhas_formatadas_e_periodo():
    vis = vis_falsa([["A", 1500, 12.5], ["B", None, None]])
    assert linhas_formatadas(vis) == [["A", "1.500", "12,5 %"], ["B", SEM_VALOR, SEM_VALOR]]
    assert periodo_texto(vis["filtros"]) == "15/11/2026 a 14/12/2026"


@pytest.mark.parametrize(("total", "esperado"), [(0, 1), (50, 1), (51, 2), (120, 3)])
def test_paginas_de_50_linhas(total, esperado):
    assert paginas(total) == esperado


# ------------------------------------------------------------------ CSV
def ler_csv(conteudo: bytes) -> list[list[str]]:
    assert conteudo.startswith("﻿".encode())  # BOM: o Excel abre em UTF-8
    return list(csv.reader(io.StringIO(conteudo.decode("utf-8-sig")), delimiter=";"))


def test_csv_tem_cabecalho_com_rotulos_e_numeros_no_padrao_brasileiro():
    linhas = ler_csv(gerar_csv(vis_falsa([["Concursos públicos", 1500, 43.2], ["Licenças", 3, None]])))
    assert linhas[0] == ["Nome", "Quantidade", "Taxa (%)"]
    assert linhas[1] == ["Concursos públicos", "1500", "43,2"]
    assert linhas[2] == ["Licenças", "3", ""]


def test_csv_datas_em_dd_mm_aaaa():
    colunas = [
        {"nome": "d", "rotulo": "Dia", "tipo": "data"},
        {"nome": "h", "rotulo": "Quando", "tipo": "data_hora"},
    ]
    linhas = ler_csv(gerar_csv(vis_falsa([["2026-12-01", "2026-12-01T13:00:00Z"]], colunas)))
    assert linhas[1] == ["01/12/2026", "01/12/2026 09:00"]


@pytest.mark.parametrize("tipo", ["texto", "data", "data_hora"])
@pytest.mark.parametrize("perigosa", ['=HYPERLINK("http://x")', "+1+1", "-2+3", "@SUM(A1)", "\tcmd", "\rcmd"])
def test_csv_neutraliza_injecao_de_formula(perigosa, tipo):
    # Data inválida volta como texto cru: também precisa do apóstrofo.
    colunas = [{"nome": "x", "rotulo": "X", "tipo": tipo}]
    linhas = ler_csv(gerar_csv(vis_falsa([[perigosa]], colunas)))
    assert linhas[1][0] == "'" + perigosa
    assert celula_segura("texto normal") == "texto normal"


@pytest.mark.parametrize("valor", [float("nan"), float("inf"), float("-inf"), "NaN", "Infinity"])
def test_nan_e_infinito_viram_sem_valor(valor):
    vis = vis_falsa([["A", valor, valor]])
    assert linhas_formatadas(vis) == [["A", SEM_VALOR, SEM_VALOR]]
    assert ler_csv(gerar_csv(vis))[1] == ["A", "", ""]
    assert formatar_indicador({"valor": valor, "unidade": "percentual"}) == SEM_VALOR


def test_csv_neutraliza_formula_no_cabecalho():
    colunas = [{"nome": "x", "rotulo": "=cmd()", "tipo": "texto"}]
    assert ler_csv(gerar_csv(vis_falsa([["a"]], colunas)))[0] == ["'=cmd()"]


def test_csv_do_mock_tem_todas_as_linhas():
    vis = vis_mock("T1")
    linhas = ler_csv(gerar_csv(vis))
    assert len(linhas) == len(vis["linhas"]) + 1


def test_nome_do_arquivo_so_com_codigo_e_datas():
    assert nome_arquivo_csv(vis_falsa([])) == "painel_T2_2026-11-15_a_2026-12-14.csv"
    assert nome_arquivo_csv(vis_falsa([], codigo="../T1")) == "painel_T1_2026-11-15_a_2026-12-14.csv"


# ------------------------------------------------------------------ espec e resumo
def test_toda_visualizacao_de_grafico_tem_espec_e_o_mock_tem_as_colunas():
    assert set(ESPEC_GRAFICOS) == set(CODIGOS_GRAFICOS)
    for codigo in CODIGOS_GRAFICOS:
        assert espec_valida(vis_mock(codigo)) is not None, codigo


def test_espec_invalida_quando_falta_coluna():
    vis = vis_mock("G1")
    vis["colunas"][1]["nome"] = "outra"
    assert espec_valida(vis) is None


def test_resumo_em_texto_de_cada_grafico():
    g1 = vis_mock("G1")
    assert resumo_grafico(g1, ESPEC_GRAFICOS_MOCK["G1"]).startswith("Solicitações recebidas: 30 pontos")
    g5 = resumo_grafico(vis_mock("G5"), ESPEC_GRAFICOS_MOCK["G5"])
    assert "Taxa de aprovação:" in g5 and "Taxa de reprovação:" in g5 and "%" in g5
    assert resumo_grafico(vis_mock("G3"), ESPEC_GRAFICOS_MOCK["G3"]).startswith("Total de cada barra:")
    vazio = vis_mock("G1", inicio=datetime(2020, 1, 1).date(), fim=datetime(2020, 1, 2).date())
    assert resumo_grafico(vazio, ESPEC_GRAFICOS_MOCK["G1"]) == SEM_DADOS


# ------------------------------------------------------------------ gráficos
def especificacao(codigo: str, **filtros) -> dict:
    vis = vis_mock(codigo, **filtros)
    return montar_grafico(vis, ESPEC_GRAFICOS_MOCK[codigo]).to_dict()


def canais(espec: dict) -> list[dict]:
    """Todos os `encoding` do gráfico (simples ou em camadas)."""
    camadas = espec.get("layer", [espec])
    return [c.get("encoding", {}) for c in camadas]


@pytest.mark.parametrize("codigo", CODIGOS_GRAFICOS)
def test_todo_grafico_monta_com_a_fonte_do_design_system(codigo):
    espec = especificacao(codigo)
    assert espec["config"]["font"].startswith("Segoe UI")
    assert any("tooltip" in enc for enc in canais(espec)), codigo


def test_linhas_do_g5_diferem_por_cor_traco_e_forma():
    enc = canais(especificacao("G5"))[0]
    assert {"color", "strokeDash", "shape"} <= set(enc)
    assert enc["color"]["scale"]["domain"] == ["Taxa de aprovação", "Taxa de reprovação"]
    assert enc["strokeDash"]["scale"]["range"][0] != enc["strokeDash"]["scale"]["range"][1]
    assert enc["y"]["scale"]["domain"] == [0, 100]


def test_g3_cor_e_borda_fixas_por_situacao_mesmo_com_filtro():
    completo = canais(especificacao("G3"))[0]
    filtrado = canais(especificacao("G3", situacoes=["em_correcao"]))[0]
    assert completo["color"]["scale"] == filtrado["color"]["scale"]  # filtrar não repinta
    assert "strokeDash" in completo and "order" in completo
    rotulo = rotulo_situacao("respondida", "equipe").texto
    assert CORES_SITUACAO[rotulo] == PALETA[0]


def test_g4_tem_barra_e_marcador_de_forma_diferente_num_eixo_so():
    espec = especificacao("G4")
    marcas = [camada["mark"]["type"] for camada in espec["layer"]]
    assert marcas == ["bar", "point"]
    assert espec["layer"][0]["encoding"]["shape"]["scale"]["range"] == ["square", "diamond"]
    assert "resolve" not in espec or espec["resolve"].get("scale", {}).get("x") != "independent"


def test_g2_e_g6_tem_rotulo_de_valor_em_cada_barra():
    for codigo in ("G2", "G6"):
        espec = especificacao(codigo)
        assert [c["mark"]["type"] for c in espec["layer"]] == ["bar", "text"], codigo


def test_rotulo_vindo_da_api_nunca_entra_em_expressao_vega():
    vis = vis_mock("G4")
    vis["colunas"][1]["rotulo"] = "x' + alert(1) + '"
    texto = json.dumps(montar_grafico(vis, ESPEC_GRAFICOS_MOCK["G4"]).to_dict(), ensure_ascii=False)
    assert "calculate" not in texto


def test_coluna_com_nome_estranho_nao_quebra_o_grafico():
    vis = vis_mock("G4")
    vis["colunas"].append({"nome": "obs:extra.campo", "rotulo": "Observação", "tipo": "texto"})
    for linha in vis["linhas"]:
        linha.append("x")
    espec = montar_grafico(vis, ESPEC_GRAFICOS_MOCK["G4"]).to_dict()
    campos = [d["field"] for c in espec["layer"] for d in c["encoding"]["tooltip"]]
    assert "obs:extra.campo__txt" not in campos and not any("." in f or ":" in f for f in campos)
    assert "concluidas__txt" in campos  # colunas normais continuam na dica


def test_pilha_do_g3_cobre_a_lista_de_situacoes_do_cliente_na_ordem_visual():
    assert set(ORDEM_PILHA) == set(SITUACOES_SOLICITACAO)
    assert ORDEM_PILHA[:3] == ("respondida", "aprovada", "aguardando_revisao")
    assert len(CORES_SITUACAO) == len(SITUACOES_SOLICITACAO)
    assert painel_mock.ORDEM_SITUACOES is SITUACOES_SOLICITACAO


def test_cliente_so_carrega_o_gerador_ficticio_dentro_do_mock():
    arvore = ast.parse((Path(cliente_api.__file__)).read_text(encoding="utf-8"))
    no_topo = [
        alias.name for no in arvore.body if isinstance(no, ast.Import | ast.ImportFrom) for alias in no.names
    ]
    modulos = [getattr(no, "module", None) for no in arvore.body if isinstance(no, ast.ImportFrom)]
    assert "painel_mock" not in no_topo and "painel_mock" not in modulos


@pytest.mark.parametrize("codigo", sorted(ESPEC_GRAFICOS))
def test_colunas_da_api_real_desenham_o_grafico(codigo):
    """Com os nomes das funções gold (#195), cada gráfico usa a espec da API, não a do MOCK."""
    from seplag_ia.dominio.dashboard import VISUALIZACOES

    vis = {"codigo": codigo, "colunas": [{"nome": c.nome} for c in VISUALIZACOES[codigo].colunas]}
    assert espec_valida(vis) == ESPEC_GRAFICOS[codigo]
