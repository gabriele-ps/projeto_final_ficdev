"""Router ``/v1/dashboard`` (tag ``dashboard`` do contrato): RF07, docs/01 §8 (#195).

Operações: ``dashboard_resumo`` e ``dashboard_visualizacao``. Ambas exigem ``dashboard:ver``.

Aqui só há tradução HTTP ↔ domínio (:mod:`seplag_ia.dominio.dashboard`): o período padrão, a
ordem das colunas e os cartões da G3 ficam no domínio, e os números vêm prontos do banco. Sem
``DATABASE_URL`` não há camada gold, e as duas rotas respondem 503.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query, Request

from seplag_ia.api.auth import UsuarioAutenticado
from seplag_ia.api.permissoes import exige
from seplag_ia.api.solicitacoes import CodigoServico
from seplag_ia.core.erros import DadosInvalidos, NaoEncontrado, ServicoIndisponivel
from seplag_ia.dominio.dashboard import (
    VISUALIZACOES,
    FonteDashboard,
    montar_resumo,
    montar_visualizacao,
    periodo_efetivo,
)
from seplag_ia.dominio.dashboard_postgres import FonteDashboardPostgres
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.permissoes import Permissao
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres

FUSO = ZoneInfo("America/Cuiaba")
MSG_INDISPONIVEL = "Dashboard indisponível: os indicadores precisam do banco de dados."
MSG_PERIODO = "A data final precisa ser igual ou depois da data inicial."
MSG_NAO_ENCONTRADA = "Visualização não encontrada."

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def preparar_dashboard(
    solicitacoes: ServicoSolicitacoes | None, fonte: FonteDashboard | None = None
) -> FonteDashboard | None:
    """Fonte do dashboard: a informada (testes) ou o Postgres das solicitações. Em memória, nenhuma."""
    if fonte is not None:
        return fonte
    repositorio = getattr(solicitacoes, "repositorio", None)
    if isinstance(repositorio, PersistenciaSolicitacoesPostgres):
        return FonteDashboardPostgres(repositorio.banco)
    return None


def fonte_dashboard(request: Request) -> FonteDashboard:
    """Dependência: a fonte configurada em ``app.state`` ou 503."""
    fonte = getattr(request.app.state, "dashboard", None)
    if fonte is None:
        raise ServicoIndisponivel(MSG_INDISPONIVEL)
    return fonte


Fonte = Annotated[FonteDashboard, Depends(fonte_dashboard)]
PodeVer = Annotated[UsuarioAutenticado, exige(Permissao.DASHBOARD_VER)]


def hoje_em_cuiaba() -> date:
    """ "Hoje" do período padrão (contrato: os 30 dias terminam hoje, em Cuiabá)."""
    return datetime.now(FUSO).date()


def filtros_da_consulta(
    inicio: Annotated[date | None, Query()] = None,
    fim: Annotated[date | None, Query()] = None,
    servico: Annotated[list[CodigoServico] | None, Query()] = None,
    situacao: Annotated[list[SituacaoSolicitacao] | None, Query()] = None,
) -> FiltrosRelatorio:
    """``FiltroInicio``, ``FiltroFim``, ``FiltroServico`` e ``FiltroSituacao`` → período efetivo."""
    efetivo_inicio, efetivo_fim = periodo_efetivo(hoje_em_cuiaba(), inicio, fim)
    if efetivo_fim < efetivo_inicio:
        raise DadosInvalidos(MSG_PERIODO, erros=[{"campo": "fim", "mensagem": MSG_PERIODO}])
    return FiltrosRelatorio(
        efetivo_inicio,
        efetivo_fim,
        tuple(servico or ()),
        tuple(s.value for s in situacao or ()),
    )


Filtros = Annotated[FiltrosRelatorio, Depends(filtros_da_consulta)]


@router.get("/resumo", operation_id="dashboard_resumo")
def dashboard_resumo(_usuario: PodeVer, fonte: Fonte, filtros: Filtros) -> dict[str, Any]:
    """KPIs do topo e indicadores do §8.3, mais os cartões da G3 (``ResumoDashboard``)."""
    return montar_resumo(fonte.resumo(filtros), filtros)


@router.get("/visualizacoes/{codigo}", operation_id="dashboard_visualizacao")
def dashboard_visualizacao(codigo: str, _usuario: PodeVer, fonte: Fonte, filtros: Filtros) -> dict[str, Any]:
    """Um gráfico (G1–G6) ou uma tabela (T1–T6) no formato tabular ``Visualizacao``."""
    if codigo not in VISUALIZACOES:
        raise NaoEncontrado(MSG_NAO_ENCONTRADA)
    return montar_visualizacao(codigo, fonte.visualizacao(codigo, filtros), filtros)
