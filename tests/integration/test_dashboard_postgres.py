"""Fonte do dashboard no Postgres (#195): colunas da gold = espec da API, papel da aplicação e hash.

Banco descartável com as migrações (``url_repositorios``). A gold fica vazia: os números já são
testados em ``test_kpis.py``. Aqui se confere a ligação entre a API e o banco.
"""

from __future__ import annotations

from datetime import date

import psycopg
import pytest
from psycopg import sql

from seplag_ia.core.banco import Banco
from seplag_ia.dominio.dashboard import VISUALIZACOES, montar_resumo, montar_visualizacao
from seplag_ia.dominio.dashboard_postgres import FUNCOES, FonteDashboardPostgres
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio

pytestmark = pytest.mark.integration

# OIDs dos tipos do Postgres aceitos para cada tipo de coluna do contrato (mapa da #195).
OIDS = {
    "texto": {25, 1043},
    "inteiro": {20, 21, 23},
    "decimal": {1700},
    "percentual": {1700},
    "data": {1082},
    "data_hora": {1184},
}

FILTROS = FiltrosRelatorio(date(2026, 11, 16), date(2026, 12, 15), ("SEP07",), ("respondida",))


@pytest.mark.parametrize("codigo", list(VISUALIZACOES))
def test_colunas_da_origem_sao_as_da_espec(dono: psycopg.Connection, codigo: str) -> None:
    """Se o Squad Dados renomear uma coluna, este teste quebra antes da tela."""
    if codigo == "T5":
        consulta = sql.SQL("SELECT * FROM qualidade.vw_t5 LIMIT 0")
    else:
        consulta = sql.SQL("SELECT * FROM gold.{}(NULL, NULL, NULL, NULL) LIMIT 0").format(
            sql.Identifier(FUNCOES[codigo])
        )
    cursor = dono.execute(consulta)
    assert cursor.description is not None
    espec = VISUALIZACOES[codigo].colunas
    assert [c.name for c in cursor.description] == [c.nome for c in espec]
    tipos_errados = [
        (c.nome, d.type_code)
        for c, d in zip(espec, cursor.description, strict=True)
        if d.type_code not in OIDS[c.tipo]
    ]
    assert tipos_errados == []


def test_resumo_como_papel_da_aplicacao(banco_app: Banco) -> None:
    dados = FonteDashboardPostgres(banco_app).resumo(FILTROS)
    corpo = montar_resumo(dados, FILTROS)
    codigos = [i["codigo"] for i in corpo["indicadores"]]
    assert codigos[0] == "solicitacoes_recebidas"
    assert codigos[-3:] == ["respondidas", "em_analise", "aguardando_complementacao"]
    assert len(corpo["versao_dados"]) == 64


@pytest.mark.parametrize("codigo", list(VISUALIZACOES))
def test_visualizacao_usa_o_hash_do_snapshot_dos_mesmos_filtros(banco_app: Banco, codigo: str) -> None:
    fonte = FonteDashboardPostgres(banco_app)
    dados = fonte.visualizacao(codigo, FILTROS)
    base = FILTROS if codigo != "T5" else FiltrosRelatorio(FILTROS.inicio, FILTROS.fim)
    assert dados.versao_dados == fonte.resumo(base).versao_dados
    assert dados.definicao, "a função ou view precisa de COMMENT (definição no dashboard)"
    corpo = montar_visualizacao(codigo, dados, FILTROS)
    assert corpo["codigo"] == codigo


def test_hash_da_t5_ignora_servico_e_situacao(banco_app: Banco) -> None:
    fonte = FonteDashboardPostgres(banco_app)
    so_periodo = FiltrosRelatorio(FILTROS.inicio, FILTROS.fim)
    assert fonte.visualizacao("T5", FILTROS).versao_dados == fonte.resumo(so_periodo).versao_dados


def test_t5_lista_as_regras_mesmo_sem_execucao(banco_app: Banco) -> None:
    dados = FonteDashboardPostgres(banco_app).visualizacao("T5", FILTROS)
    assert dados.registros, "qualidade.vw_t5 lista as regras, com situacao nao_executada"
    assert {r["situacao"] for r in dados.registros} == {"nao_executada"}
