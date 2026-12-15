"""Rotas ``/v1/dashboard`` (#195): período padrão, cartões da G3, formato ``Visualizacao``, RBAC e 503.

A fonte é falsa (sem banco): aqui se testa o que a API faz com os números, e não o SQL, que tem
testes próprios em ``tests/integration/test_kpis.py`` e ``test_dashboard_postgres.py``.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from apoio_auth import entrar_como, servico_teste
from fastapi.testclient import TestClient

from seplag_ia.api import dashboard as rotas
from seplag_ia.api.main import criar_app
from seplag_ia.core.config import Configuracao
from seplag_ia.dominio.dashboard import (
    CARTOES_G3,
    VISUALIZACOES,
    DadosResumo,
    DadosVisualizacao,
    cartoes_da_g3,
    periodo_efetivo,
)
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio

HOJE = date(2026, 12, 15)

G3 = [
    {"semana": date(2026, 12, 7), "situacao": "respondida", "situacao_nome": "Respondida", "quantidade": 4},
    {
        "semana": date(2026, 12, 7),
        "situacao": "aguardando_revisao",
        "situacao_nome": "Aguardando revisão",
        "quantidade": 3,
    },
    {
        "semana": date(2026, 12, 14),
        "situacao": "em_correcao",
        "situacao_nome": "Em correção",
        "quantidade": 2,
    },
    {
        "semana": date(2026, 12, 14),
        "situacao": "aguardando_complementacao",
        "situacao_nome": "Aguardando",
        "quantidade": 1,
    },
    {"semana": date(2026, 12, 14), "situacao": "recebida", "situacao_nome": "Recebida", "quantidade": 5},
]


def _linha_ficticia(codigo: str) -> dict[str, Any]:
    """Um registro com todas as colunas da espec, com valores do tipo de cada uma."""
    valores = {
        "texto": "x",
        "inteiro": 1,
        "decimal": Decimal("1.50"),
        "percentual": Decimal("12.34"),
        "data": date(2026, 12, 1),
        "data_hora": "2026-12-01T10:00:00+00:00",
    }
    return {c.nome: valores[c.tipo] for c in VISUALIZACOES[codigo].colunas}


class FonteFalsa:
    def __init__(self) -> None:
        self.chamadas: list[tuple[str, FiltrosRelatorio]] = []

    def resumo(self, filtros: FiltrosRelatorio) -> DadosResumo:
        self.chamadas.append(("resumo", filtros))
        return DadosResumo(
            indicadores=[
                {
                    "codigo": "solicitacoes_recebidas",
                    "nome": "Solicitações recebidas",
                    "valor": 15,
                    "unidade": "contagem",
                    "numerador": None,
                    "denominador": None,
                    "definicao": "Solicitações recebidas no período.",
                }
            ],
            g3=G3,
            versao_dados="abc123",
            gerado_em="2026-12-15T10:00:00+00:00",
        )

    def visualizacao(self, codigo: str, filtros: FiltrosRelatorio) -> DadosVisualizacao:
        self.chamadas.append((codigo, filtros))
        return DadosVisualizacao([_linha_ficticia(codigo)], "abc123", f"Definição de {codigo}.")


@pytest.fixture
def svc():
    return servico_teste()


@pytest.fixture
def fonte() -> FonteFalsa:
    return FonteFalsa()


@pytest.fixture
def cliente(svc, fonte, monkeypatch) -> TestClient:
    monkeypatch.setattr(rotas, "hoje_em_cuiaba", lambda: HOJE)
    return TestClient(criar_app(Configuracao(), autenticacao=svc, fonte_dashboard=fonte))


def _gestor(svc) -> dict[str, str]:
    return {"Authorization": f"Bearer {entrar_como(svc, ['gestor'])[1]}"}


# --------------------------------------------------------------------------- domínio
@pytest.mark.parametrize(
    ("inicio", "fim", "esperado"),
    [
        (None, None, (date(2026, 11, 16), HOJE)),
        (None, date(2026, 11, 30), (date(2026, 11, 1), date(2026, 11, 30))),
        (date(2026, 12, 1), None, (date(2026, 12, 1), HOJE)),
        (date(2026, 1, 1), date(2026, 1, 31), (date(2026, 1, 1), date(2026, 1, 31))),
    ],
)
def test_periodo_efetivo_segue_o_contrato(inicio, fim, esperado) -> None:
    assert periodo_efetivo(HOJE, inicio, fim) == esperado


def test_cartoes_somam_as_situacoes_da_g3() -> None:
    cartoes = {c["codigo"]: c for c in cartoes_da_g3(G3)}
    assert [c.codigo for c in CARTOES_G3] == list(cartoes)
    assert cartoes["respondidas"]["valor"] == 4
    assert cartoes["em_analise"]["valor"] == 5  # aguardando_revisao + em_correcao; recebida fica fora
    assert cartoes["aguardando_complementacao"]["valor"] == 1
    assert all(c["unidade"] == "contagem" and c["numerador"] is None for c in cartoes.values())


def test_cartoes_com_g3_vazia_valem_zero() -> None:
    assert [c["valor"] for c in cartoes_da_g3([])] == [0, 0, 0]


def test_catalogo_cobre_os_codigos_do_contrato() -> None:
    assert list(VISUALIZACOES) == [f"G{i}" for i in range(1, 7)] + [f"T{i}" for i in range(1, 7)]


# --------------------------------------------------------------------------- resumo
def test_resumo_usa_os_ultimos_30_dias_e_soma_os_cartoes(cliente, svc, fonte) -> None:
    resp = cliente.get("/v1/dashboard/resumo", headers=_gestor(svc))
    assert resp.status_code == 200, resp.text
    corpo = resp.json()
    assert corpo["filtros"] == {"inicio": "2026-11-16", "fim": "2026-12-15"}
    assert corpo["versao_dados"] == "abc123"
    codigos = [i["codigo"] for i in corpo["indicadores"]]
    assert codigos == ["solicitacoes_recebidas", "respondidas", "em_analise", "aguardando_complementacao"]
    assert fonte.chamadas[0][1] == FiltrosRelatorio(date(2026, 11, 16), HOJE)


def test_resumo_repassa_servicos_e_situacoes(cliente, svc, fonte) -> None:
    resp = cliente.get(
        "/v1/dashboard/resumo",
        params=[
            ("inicio", "2026-12-01"),
            ("fim", "2026-12-10"),
            ("servico", "SEP07"),
            ("servico", "SEP01"),
            ("situacao", "respondida"),
        ],
        headers=_gestor(svc),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["filtros"] == {
        "inicio": "2026-12-01",
        "fim": "2026-12-10",
        "servicos": ["SEP01", "SEP07"],
        "situacoes": ["respondida"],
    }


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"inicio": "2026-12-10", "fim": "2026-12-01"}, 422),
        ({"inicio": "2027-01-01"}, 422),  # início depois de hoje: o fim padrão (hoje) fica antes
        ({"servico": "SEP99"}, 400),  # formato do parâmetro: 400, como no resto da API
        ({"situacao": "inexistente"}, 400),
        ({"inicio": "15/12/2026"}, 400),
    ],
)
def test_filtro_invalido_e_recusado_sem_consultar(cliente, svc, fonte, params, status) -> None:
    resp = cliente.get("/v1/dashboard/resumo", params=params, headers=_gestor(svc))
    assert resp.status_code == status, resp.text
    assert fonte.chamadas == []


# --------------------------------------------------------------------------- visualizações
@pytest.mark.parametrize("codigo", list(VISUALIZACOES))
def test_visualizacao_tem_as_colunas_da_gold_na_ordem(cliente, svc, codigo) -> None:
    resp = cliente.get(f"/v1/dashboard/visualizacoes/{codigo}", headers=_gestor(svc))
    assert resp.status_code == 200, resp.text
    corpo = resp.json()
    espec = VISUALIZACOES[codigo]
    assert corpo["codigo"] == codigo
    assert corpo["tipo"] == espec.tipo
    assert [c["nome"] for c in corpo["colunas"]] == [c.nome for c in espec.colunas]
    assert len(corpo["linhas"]) == 1 and len(corpo["linhas"][0]) == len(espec.colunas)
    assert corpo["versao_dados"] == "abc123"
    assert corpo["definicao"] == f"Definição de {codigo}."


def test_t5_devolve_so_o_periodo_nos_filtros(cliente, svc) -> None:
    resp = cliente.get(
        "/v1/dashboard/visualizacoes/T5",
        params={"servico": "SEP07", "situacao": "recebida"},
        headers=_gestor(svc),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["filtros"] == {"inicio": "2026-11-16", "fim": "2026-12-15"}


def test_valores_saem_serializados_em_json(cliente, svc) -> None:
    corpo = cliente.get("/v1/dashboard/visualizacoes/G4", headers=_gestor(svc)).json()
    linha = dict(zip([c["nome"] for c in corpo["colunas"]], corpo["linhas"][0], strict=True))
    assert linha["mediana_horas"] == 1.5
    assert linha["respondidas"] == 1


def test_codigo_desconhecido_da_404(cliente, svc, fonte) -> None:
    resp = cliente.get("/v1/dashboard/visualizacoes/G9", headers=_gestor(svc))
    assert resp.status_code == 404
    assert fonte.chamadas == []


# --------------------------------------------------------------------------- acesso e disponibilidade
@pytest.mark.parametrize("papel", ["solicitante", "atendente", "revisor", "curador_acervo"])
def test_sem_dashboard_ver_da_403(cliente, svc, fonte, papel) -> None:
    token = entrar_como(svc, [papel])[1]
    for caminho in ("/v1/dashboard/resumo", "/v1/dashboard/visualizacoes/G1"):
        assert cliente.get(caminho, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert fonte.chamadas == []


@pytest.mark.parametrize("papel", ["gestor", "auditor", "admin"])
def test_papeis_com_dashboard_ver_entram(cliente, svc, papel) -> None:
    token = entrar_como(svc, [papel])[1]
    resp = cliente.get("/v1/dashboard/resumo", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200


def test_sem_token_da_401(cliente) -> None:
    assert cliente.get("/v1/dashboard/resumo").status_code == 401


def test_sem_banco_da_503(svc) -> None:
    cliente = TestClient(criar_app(Configuracao(), autenticacao=svc))
    resp = cliente.get("/v1/dashboard/resumo", headers=_gestor(svc))
    assert resp.status_code == 503
