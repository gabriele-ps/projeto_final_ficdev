"""Dashboard (#70) no `cliente_api`: MOCK válido contra o contrato, filtros, coerência e HTTP.

Dados FICTÍCIOS gerados por `web/painel_mock.py` (determinísticos para o mesmo "hoje").
"""

import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import cliente_api
import httpx
import painel_mock
import pytest
import yaml
from cliente_api import (
    CODIGOS_GRAFICOS,
    CODIGOS_TABELAS,
    SITUACOES_SOLICITACAO,
    ClienteHttp,
    ClienteMock,
    ErroApi,
    parametros_dashboard,
)
from componentes.situacao import rotulo_situacao
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

RAIZ = Path(__file__).resolve().parents[3]
CODIGOS = CODIGOS_GRAFICOS + CODIGOS_TABELAS
GESTAO = ("gestor", "auditor", "admin")
SEM_DASHBOARD = ("solicitante", "atendente", "revisor", "curador_acervo")
AGORA = datetime(2026, 12, 14, 15, 30, tzinfo=UTC)  # 11:30 em Cuiabá
HOJE = date(2026, 12, 14)


@pytest.fixture(scope="module")
def contrato() -> Registry:
    documento = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
    return Registry().with_resource(
        "urn:openapi", Resource.from_contents(documento, default_specification=DRAFT202012)
    )


def validar(contrato: Registry, instancia, nome: str) -> None:
    Draft202012Validator(
        {"$ref": f"urn:openapi#/components/schemas/{nome}"},
        registry=contrato,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    ).validate(instancia)


@pytest.fixture(autouse=True)
def _relogio(monkeypatch):
    monkeypatch.setattr(cliente_api, "_agora", lambda: AGORA)


def cliente(perfil: str = "gestor") -> ClienteMock:
    return ClienteMock(ClienteMock.entrar_como(perfil))


def coluna(vis: dict, nome: str) -> list:
    indice = [c["nome"] for c in vis["colunas"]].index(nome)
    return [linha[indice] for linha in vis["linhas"]]


def indicador(resumo: dict, codigo: str) -> dict:
    return next(i for i in resumo["indicadores"] if i["codigo"] == codigo)


# ------------------------------------------------------------------ contrato
@pytest.mark.parametrize("perfil", GESTAO)
def test_resumo_mock_valido_contra_o_contrato(contrato, perfil):
    resumo = cliente(perfil).dashboard_resumo()
    validar(contrato, resumo, "ResumoDashboard")
    assert {i["codigo"] for i in resumo["indicadores"]} >= {
        "cumprimento_sla",
        "taxa_complementacao",
        "taxa_resolucao_sem_escalonamento",
        "satisfacao",
        "cobertura_acervo",
        "custo_medio_atendimento",
    }  # §8.3
    assert all(i.get("definicao") for i in resumo["indicadores"])


@pytest.mark.parametrize("codigo", CODIGOS)
def test_cada_visualizacao_mock_valida_contra_o_contrato(contrato, codigo):
    vis = cliente().dashboard_visualizacao(codigo)
    validar(contrato, vis, "Visualizacao")
    assert vis["codigo"] == codigo
    assert vis["definicao"]
    assert vis["linhas"], f"{codigo} sem linhas no período padrão"
    assert all(len(linha) == len(vis["colunas"]) for linha in vis["linhas"])
    assert (vis["tipo"] == "tabela") == codigo.startswith("T")


@pytest.mark.parametrize("perfil", SEM_DASHBOARD)
def test_sem_dashboard_ver_recebe_403(perfil):
    with pytest.raises(ErroApi) as erro:
        cliente(perfil).dashboard_resumo()
    assert erro.value.status == 403
    with pytest.raises(ErroApi) as erro:
        cliente(perfil).dashboard_visualizacao("G1")
    assert erro.value.status == 403


def test_permissao_dashboard_bate_com_o_contrato():
    documento = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
    for caminho in ("/v1/dashboard/resumo", "/v1/dashboard/visualizacoes/{codigo}"):
        assert documento["paths"][caminho]["get"]["x-permissao"] == "dashboard:ver"
    usuarios = cliente_api._mock("usuarios.json")
    com = {p for p in cliente_api.PERFIS if "dashboard:ver" in usuarios[p]["permissoes"]}
    assert com == set(GESTAO)


def test_enums_do_cliente_batem_com_o_contrato():
    esquemas = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))[
        "components"
    ]["schemas"]
    assert tuple(esquemas["SituacaoSolicitacao"]["enum"]) == SITUACOES_SOLICITACAO
    assert set(esquemas["CodigoServico"]["enum"]) == set(cliente_api.CODIGOS_SERVICO)
    assert tuple(esquemas["CodigoVisualizacao"]["enum"]) == CODIGOS


# ------------------------------------------------------------------ filtros
def test_sem_filtros_vale_30_dias_ate_hoje_em_cuiaba():
    resumo = cliente().dashboard_resumo()
    assert resumo["filtros"] == {"inicio": (HOJE - timedelta(days=29)).isoformat(), "fim": HOJE.isoformat()}
    assert resumo["versao_dados"] == cliente().dashboard_visualizacao("T2")["versao_dados"]


def test_so_inicio_vai_ate_hoje_e_so_fim_pega_30_dias():
    assert cliente().dashboard_resumo(inicio=date(2026, 12, 1))["filtros"]["fim"] == HOJE.isoformat()
    filtros = cliente().dashboard_resumo(fim=date(2026, 11, 30))["filtros"]
    assert filtros == {"inicio": "2026-11-01", "fim": "2026-11-30"}


def test_fim_antes_do_inicio_da_422_no_campo_fim():
    with pytest.raises(ErroApi) as erro:
        cliente().dashboard_resumo(inicio=date(2026, 12, 10), fim=date(2026, 12, 1))
    assert erro.value.status == 422
    assert [e["campo"] for e in erro.value.erros] == ["fim"]


@pytest.mark.parametrize(
    ("argumentos", "campo"), [({"servicos": ["SEP99"]}, "servico"), ({"situacoes": ["x"]}, "situacao")]
)
def test_filtro_fora_do_enum_da_422(argumentos, campo):
    with pytest.raises(ErroApi) as erro:
        cliente().dashboard_visualizacao("G1", **argumentos)
    assert erro.value.status == 422
    assert erro.value.erros[0]["campo"] == campo


def test_codigo_desconhecido_da_404():
    with pytest.raises(ErroApi) as erro:
        cliente().dashboard_visualizacao("G9")
    assert erro.value.status == 404


@pytest.mark.parametrize("codigo", CODIGOS)
def test_filtros_efetivos_voltam_em_todas_as_visualizacoes(codigo):
    argumentos = {
        "inicio": date(2026, 10, 1),
        "fim": date(2026, 11, 30),
        "servicos": ["SEP01"],
        "situacoes": ["respondida"],
    }
    vis = cliente().dashboard_visualizacao(codigo, **argumentos)
    assert vis["filtros"] == {
        "inicio": "2026-10-01",
        "fim": "2026-11-30",
        "servicos": ["SEP01"],
        "situacoes": ["respondida"],
    }


def test_filtro_de_servico_vale_para_solicitacoes_e_chat():
    c = cliente()
    assert coluna(c.dashboard_visualizacao("G2", servicos=["SEP07"]), "servico") == ["Licenças"]
    assert set(coluna(c.dashboard_visualizacao("T1", servicos=["SEP07"]), "servico")) == {"Licenças"}
    assert coluna(c.dashboard_visualizacao("G6", servicos=["SEP04"]), "tema") == ["Holerite"]
    assert set(coluna(c.dashboard_visualizacao("T4", servicos=["SEP04"]), "tag")) == {"Holerite"}


def test_filtro_de_situacao_vale_para_g3_e_t1():
    c = cliente()
    rotulo = rotulo_situacao("aguardando_revisao", "equipe").texto
    assert set(coluna(c.dashboard_visualizacao("G3", situacoes=["aguardando_revisao"]), "situacao")) == {
        rotulo
    }
    assert set(coluna(c.dashboard_visualizacao("T1", situacoes=["aguardando_revisao"]), "situacao")) == {
        rotulo
    }
    assert c.dashboard_visualizacao("G4", situacoes=["aguardando_revisao"])["linhas"] == []  # só respondidas


def test_filtro_de_periodo_limita_as_datas():
    vis = cliente().dashboard_visualizacao("G1", inicio=date(2026, 12, 1), fim=date(2026, 12, 7))
    assert coluna(vis, "data") == [f"2026-12-0{d}" for d in range(1, 8)]


def test_periodo_sem_dados_devolve_linhas_vazias_e_indicadores_sem_base():
    antes = {"inicio": date(2020, 1, 1), "fim": date(2020, 1, 31)}
    c = cliente()
    for codigo in CODIGOS:
        assert c.dashboard_visualizacao(codigo, **antes)["linhas"] == [], codigo
    resumo = c.dashboard_resumo(**antes)
    assert indicador(resumo, "cumprimento_sla")["valor"] is None
    assert indicador(resumo, "satisfacao")["valor"] is None
    assert indicador(resumo, "solicitacoes_recebidas")["valor"] == 0


# ------------------------------------------------------------------ coerência
@pytest.mark.parametrize(
    "argumentos",
    [
        {},
        {"servicos": ["SEP01", "SEP09"]},
        {"situacoes": ["respondida", "em_correcao"]},
        {"inicio": date(2026, 9, 1)},
    ],
)
def test_totais_batem_entre_resumo_g1_g2_g3_e_t2(argumentos):
    c = cliente()
    total = indicador(c.dashboard_resumo(**argumentos), "solicitacoes_recebidas")["valor"]
    assert sum(coluna(c.dashboard_visualizacao("G1", **argumentos), "recebidas")) == total
    assert sum(coluna(c.dashboard_visualizacao("G2", **argumentos), "quantidade")) == total
    assert sum(coluna(c.dashboard_visualizacao("G3", **argumentos), "quantidade")) == total
    assert sum(coluna(c.dashboard_visualizacao("T2", **argumentos), "quantidade")) == total


def test_numerador_e_denominador_explicam_o_valor():
    for item in cliente().dashboard_resumo()["indicadores"]:
        if item["unidade"] == "percentual" and item["denominador"]:
            assert item["valor"] == round(100 * item["numerador"] / item["denominador"], 1), item["codigo"]


def test_mock_e_deterministico_para_o_mesmo_dia():
    assert cliente().dashboard_visualizacao("T1") == cliente().dashboard_visualizacao("T1")


def test_mock_sem_dado_pessoal_direto():
    c = cliente()
    texto = str([c.dashboard_visualizacao(codigo)["linhas"] for codigo in CODIGOS])
    assert not re.search(r"\d{3}\.?\d{3}\.?\d{3}-?\d{2}", texto)  # CPF
    assert "@" not in texto  # e-mail
    assert set(coluna(c.dashboard_visualizacao("T3"), "revisor")) <= set(painel_mock._dados()["revisores"])


# ------------------------------------------------------------------ HTTP
def test_parametros_vazios_nao_vao_e_listas_repetem():
    assert parametros_dashboard() == {}
    assert parametros_dashboard(date(2026, 1, 1), None, ["SEP01", "SEP02"], ["respondida"]) == {
        "inicio": "2026-01-01",
        "servico": ["SEP01", "SEP02"],
        "situacao": ["respondida"],
    }


def _http(pedidos: list[httpx.Request], corpo: dict) -> ClienteHttp:
    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(200, json=corpo)

    tokens = {"access_token": "a", "refresh_token": "r", "token_type": "bearer", "expires_in": 900}
    return ClienteHttp("http://api.teste", lambda: tokens, transporte=httpx.MockTransport(rota))


def test_http_resumo_envia_os_filtros_do_contrato():
    pedidos: list[httpx.Request] = []
    _http(pedidos, {}).dashboard_resumo(
        date(2026, 11, 1), date(2026, 11, 30), ["SEP01", "SEP07"], ["respondida"]
    )
    url = pedidos[0].url
    assert url.path == "/v1/dashboard/resumo"
    assert url.params.get_list("servico") == ["SEP01", "SEP07"]
    assert url.params.get_list("situacao") == ["respondida"]
    assert (url.params["inicio"], url.params["fim"]) == ("2026-11-01", "2026-11-30")


def test_http_visualizacao_usa_o_codigo_no_caminho_e_recusa_codigo_estranho():
    pedidos: list[httpx.Request] = []
    _http(pedidos, {}).dashboard_visualizacao("T4")
    assert pedidos[0].url.path == "/v1/dashboard/visualizacoes/T4"
    assert not pedidos[0].url.params
    with pytest.raises(ValueError):
        _http(pedidos, {}).dashboard_visualizacao("../admin")
    assert len(pedidos) == 1
