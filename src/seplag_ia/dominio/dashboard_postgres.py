"""Fonte real do dashboard: ``gold.snapshot_indicadores``, ``gold.kpi_*``, ``gold.tab_*`` e a T5.

Cada chamada abre **uma** transação ``REPEATABLE READ READ ONLY``: as linhas e o ``versao_dados``
saem da mesma foto do banco. Sem isso, uma carga da gold entre as duas consultas deixaria os dados
com o hash de outra versão (``docs/dados/metricas.md``, "versao_dados nas rotas do dashboard").

Filtro que o banco recusa (``22023``, ``invalid_parameter_value``) vira 422. A API já valida
serviço, situação e período antes, então isso só acontece se o catálogo da gold divergir do contrato.
"""

from __future__ import annotations

from typing import Any

from psycopg import errors, sql
from psycopg.types.json import Jsonb

from seplag_ia.core.banco import Banco, Conexao
from seplag_ia.core.erros import DadosInvalidos
from seplag_ia.dominio.dashboard import VISUALIZACOES, DadosResumo, DadosVisualizacao
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio, Snapshot

FUNCOES: dict[str, str] = {
    "G1": "kpi_g1",
    "G2": "kpi_g2",
    "G3": "kpi_g3",
    "G4": "kpi_g4",
    "G5": "kpi_g5",
    "G6": "kpi_g6",
    "T1": "tab_t1",
    "T2": "tab_t2",
    "T3": "tab_t3",
    "T4": "tab_t4",
    "T6": "tab_t6",
}
"""Código → função ``gold`` (assinatura ``(date, date, text[], text[])``). A T5 lê a view."""

MSG_FILTRO = "Filtro não reconhecido pelos indicadores."


def _snapshot(conn: Conexao, filtros: FiltrosRelatorio) -> dict[str, Any]:
    try:
        linha = conn.execute(
            "SELECT gold.snapshot_indicadores(%s) AS s", (Jsonb(filtros.como_json()),)
        ).fetchone()
    except errors.InvalidParameterValue:
        raise DadosInvalidos(MSG_FILTRO, erros=[{"campo": "filtros", "mensagem": MSG_FILTRO}]) from None
    assert linha is not None
    return linha["s"]


def _argumentos(filtros: FiltrosRelatorio) -> tuple[Any, ...]:
    return (filtros.inicio, filtros.fim, list(filtros.servicos) or None, list(filtros.situacoes) or None)


def _foto_unica(conn: Conexao) -> None:
    """Muda a transação para ``REPEATABLE READ READ ONLY``.

    Vale porque o ``Banco`` só roda ``SET`` antes (``SET`` não tira foto); a primeira consulta vem depois.
    """
    conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")


class FonteDashboardPostgres:
    """:class:`~seplag_ia.dominio.dashboard.FonteDashboard` sobre o Postgres (papel ``seplag_app``)."""

    def __init__(self, banco: Banco) -> None:
        self.banco = banco

    def resumo(self, filtros: FiltrosRelatorio) -> DadosResumo:
        """Indicadores, G3 e ``versao_dados`` de uma só chamada a ``gold.snapshot_indicadores``."""
        with self.banco.transacao() as conn:
            _foto_unica(conn)
            snap = _snapshot(conn, filtros)
        return DadosResumo(
            indicadores=snap["indicadores"],
            g3=snap["visualizacoes"]["G3"],
            versao_dados=snap["versao_dados"],
            gerado_em=snap["gerado_em"],
        )

    def visualizacao(self, codigo: str, filtros: FiltrosRelatorio) -> DadosVisualizacao:
        """Linhas completas da função (ou da view, na T5) e o ``versao_dados`` da mesma transação.

        A definição vem do ``COMMENT`` da função ou da view, escrito pelo Squad Dados.
        """
        if codigo not in VISUALIZACOES:
            raise KeyError(codigo)
        with self.banco.transacao() as conn:
            _foto_unica(conn)
            # A T5 não aceita filtros: o hash usa só o período, como os filtros que a resposta mostra.
            base = filtros if codigo != "T5" else FiltrosRelatorio(filtros.inicio, filtros.fim)
            versao = _snapshot(conn, base)["versao_dados"]
            if codigo == "T5":
                registros = conn.execute("SELECT * FROM qualidade.vw_t5 ORDER BY codigo").fetchall()
                definicao = conn.execute(
                    "SELECT obj_description('qualidade.vw_t5'::regclass, 'pg_class') AS d"
                ).fetchone()
            else:
                funcao = FUNCOES[codigo]
                registros = conn.execute(
                    sql.SQL("SELECT * FROM gold.{}(%s, %s, %s, %s)").format(sql.Identifier(funcao)),
                    _argumentos(filtros),
                ).fetchall()
                definicao = conn.execute(
                    "SELECT obj_description(%s::regprocedure, 'pg_proc') AS d",
                    (f"gold.{funcao}(date, date, text[], text[])",),
                ).fetchone()
        return DadosVisualizacao(
            registros=registros,
            versao_dados=versao,
            definicao=definicao["d"] if definicao else None,
        )


class FonteSnapshotPostgres:
    """:class:`~seplag_ia.dominio.relatorios_portas.FonteSnapshot` do relatório gerencial (#234).

    Mesma consulta e mesma foto do painel: o relatório e o dashboard mostram o mesmo ``versao_dados``.
    """

    def __init__(self, banco: Banco) -> None:
        self.banco = banco

    def obter(self, filtros: FiltrosRelatorio) -> Snapshot:
        """Snapshot de ``gold.snapshot_indicadores``. Filtro recusado pelo banco → ``DadosInvalidos``."""
        with self.banco.transacao() as conn:
            _foto_unica(conn)
            snap = _snapshot(conn, filtros)
        return Snapshot(conteudo=snap, versao_dados=snap["versao_dados"])
