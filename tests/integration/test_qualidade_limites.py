"""Testes de limite das regras de qualidade de dados (DQ05, DQ07, DQ10, DQ11, DQ12).

Cada teste prova uma fronteira: o último valor que ainda passa e o primeiro que falha.
As datas são relativas a "hoje em America/Cuiaba" calculado no próprio banco, para não
quebrar perto da meia-noite UTC. DQ13 e DQ14 ficam em ``test_qualidade_revisao.py``.
"""

# ruff: noqa: F811
# (F811: o nome da fixture importada reaparece como parâmetro dos testes, como manda o pytest)
from __future__ import annotations

from datetime import date, timedelta

import psycopg
import pytest
from test_qualidade import (  # noqa: F401  (fixtures e helpers reutilizados)
    _documento,
    _documento_autorizado,
    _evento,
    _medir,
    _solicitacao,
    conn,
    url_banco,
)

pytestmark = pytest.mark.integration


def _hoje(c: psycopg.Connection) -> date:
    return c.execute("SELECT (now() AT TIME ZONE 'America/Cuiaba')::date").fetchone()[0]


def _dias(n: int) -> timedelta:
    return timedelta(days=n)


# ------------------------------------------------------------------ DQ05


def test_dq05_vigencia_termina_hoje_passa(conn: psycopg.Connection) -> None:
    _documento_autorizado(conn, 1, vigencia_fim=_hoje(conn))
    assert _medir(conn, "DQ05") == (1, 0)


def test_dq05_vigencia_terminou_ontem_falha(conn: psycopg.Connection) -> None:
    _documento_autorizado(conn, 1, vigencia_fim=_hoje(conn) - _dias(1))
    assert _medir(conn, "DQ05") == (1, 1)


def test_dq05_revogado_e_nao_autorizado_sao_ignorados(conn: psycopg.Connection) -> None:
    hoje = _hoje(conn)
    _documento_autorizado(conn, 1, vigencia_fim=hoje)
    _documento_autorizado(conn, 2, vigencia_fim=hoje - _dias(5), situacao="revogado")
    _documento(conn, 3, vigencia_fim=hoje - _dias(5))  # sem versão autorizada
    assert _medir(conn, "DQ05") == (1, 0)


# ------------------------------------------------------------------ DQ07


@pytest.mark.parametrize(
    "condicao",
    ["acesso_no_futuro", "fim_antes_do_inicio", "publicacao_depois_do_acesso"],
)
def test_dq07_cada_condicao_isolada_falha(conn: psycopg.Connection, condicao: str) -> None:
    hoje = _hoje(conn)
    campos = {
        "acesso_no_futuro": {"data_acesso": hoje + _dias(1)},
        "fim_antes_do_inicio": {"vigencia_inicio": hoje, "vigencia_fim": hoje - _dias(1)},
        "publicacao_depois_do_acesso": {"data_publicacao": hoje, "data_acesso": hoje - _dias(1)},
    }[condicao]
    _documento_autorizado(conn, 1, **campos)
    assert _medir(conn, "DQ07") == (1, 1)


def test_dq07_acesso_hoje_e_publicacao_nula_passam(conn: psycopg.Connection) -> None:
    _documento_autorizado(conn, 1, data_acesso=_hoje(conn))
    assert _medir(conn, "DQ07") == (1, 0)


# ------------------------------------------------------------------ DQ10


def test_dq10_evento_removido_no_meio_da_cadeia_acusa_o_seguinte(conn: psycopg.Connection) -> None:
    for _ in range(3):
        _evento(conn)
    conn.execute("SET LOCAL session_replication_role = replica")
    conn.execute("DELETE FROM audit.evento WHERE sequencia = 2")
    conn.execute("SET LOCAL session_replication_role = origin")
    assert conn.execute("SELECT * FROM qualidade.medir('DQ10')").fetchone() == (2, 1, ["3"])


def test_dq10_hash_anterior_trocado_acusa(conn: psycopg.Connection) -> None:
    for _ in range(3):
        _evento(conn)
    conn.execute("SET LOCAL session_replication_role = replica")
    conn.execute("UPDATE audit.evento SET hash_anterior = repeat('a', 64) WHERE sequencia = 3")
    conn.execute("SET LOCAL session_replication_role = origin")
    avaliados, falhas, amostra = conn.execute("SELECT * FROM qualidade.medir('DQ10')").fetchone()
    assert (avaliados, falhas, amostra) == (3, 1, ["3"])


# ------------------------------------------------------------------ DQ11


def test_dq11_prazo_hoje_passa(conn: psycopg.Connection) -> None:
    _solicitacao(conn, "em_processamento", "aguardando_revisao", prazo_sla=_hoje(conn))
    assert _medir(conn, "DQ11") == (1, 0)


def test_dq11_prazo_de_ontem_falha(conn: psycopg.Connection) -> None:
    _solicitacao(conn, "em_processamento", "aguardando_revisao", prazo_sla=_hoje(conn) - _dias(1))
    assert _medir(conn, "DQ11") == (1, 1)


def test_dq11_prazo_nulo_falha(conn: psycopg.Connection) -> None:
    _solicitacao(conn, "em_processamento", "aguardando_revisao")
    assert _medir(conn, "DQ11") == (1, 1)


def test_dq11_outras_situacoes_sao_ignoradas(conn: psycopg.Connection) -> None:
    _solicitacao(conn, "em_processamento", prazo_sla=_hoje(conn) - _dias(9))
    assert _medir(conn, "DQ11") == (0, 0)


# ------------------------------------------------------------------ DQ12


def test_dq12_acesso_ha_180_dias_passa_e_ha_181_falha(conn: psycopg.Connection) -> None:
    hoje = _hoje(conn)
    _documento_autorizado(conn, 1, data_acesso=hoje - _dias(180))
    assert _medir(conn, "DQ12") == (1, 0)
    _documento_autorizado(conn, 2, data_acesso=hoje - _dias(181))
    assert _medir(conn, "DQ12") == (2, 1)
