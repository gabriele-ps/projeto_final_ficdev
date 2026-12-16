"""Router ``/v1/acervo`` (tag ``acervo`` do contrato): RF24, #105.

Só há uma operação, ``acervo_listar_perguntas_sem_evidencia``, que exige ``acervo:gerenciar``. O
agrupamento e o mascaramento ficam em :mod:`seplag_ia.dominio.perguntas_sem_evidencia`. Sem banco não
há o que ler, e a rota responde 503.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request

from seplag_ia.api.auth import UsuarioAutenticado
from seplag_ia.api.dashboard import filtros_da_consulta
from seplag_ia.api.permissoes import exige
from seplag_ia.api.solicitacoes import CodigoServico
from seplag_ia.core.erros import ServicoIndisponivel
from seplag_ia.dominio.conversas import ServicoConversas
from seplag_ia.dominio.conversas_postgres import RepositorioConversasPostgres
from seplag_ia.dominio.perguntas_sem_evidencia import FontePerguntas, FontePerguntasPostgres, montar_pagina
from seplag_ia.dominio.permissoes import Permissao
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio

MSG_INDISPONIVEL = "Perguntas sem evidência indisponíveis: elas precisam do banco de dados."

router = APIRouter(prefix="/acervo", tags=["acervo"])


def preparar_perguntas(
    conversas: ServicoConversas | None, fonte: FontePerguntas | None = None
) -> FontePerguntas | None:
    """Fonte das perguntas: a informada (testes) ou o Postgres das conversas. Em memória, nenhuma."""
    if fonte is not None:
        return fonte
    if conversas is not None and isinstance(conversas.repositorio, RepositorioConversasPostgres):
        return FontePerguntasPostgres(conversas.repositorio.banco, conversas.cifrador)
    return None


def fonte_perguntas(request: Request) -> FontePerguntas:
    """Dependência: a fonte configurada em ``app.state`` ou 503."""
    fonte = getattr(request.app.state, "perguntas_sem_evidencia", None)
    if fonte is None:
        raise ServicoIndisponivel(MSG_INDISPONIVEL)
    return fonte


def filtros_das_perguntas(
    inicio: Annotated[date | None, Query()] = None,
    fim: Annotated[date | None, Query()] = None,
    servico: Annotated[list[CodigoServico] | None, Query()] = None,
) -> FiltrosRelatorio:
    """Período e serviço, com o mesmo padrão do dashboard. Situação não se aplica ao chat."""
    return filtros_da_consulta(inicio, fim, servico, None)


@router.get("/perguntas-sem-evidencia", operation_id="acervo_listar_perguntas_sem_evidencia")
def acervo_listar_perguntas_sem_evidencia(
    _usuario: Annotated[UsuarioAutenticado, exige(Permissao.ACERVO_GERENCIAR)],
    fonte: Annotated[FontePerguntas, Depends(fonte_perguntas)],
    filtros: Annotated[FiltrosRelatorio, Depends(filtros_das_perguntas)],
    pagina: Annotated[int, Query(ge=1)] = 1,
    por_pagina: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    """Perguntas que o acervo não respondeu, feitas por 2 pessoas ou mais, sem usuário nem conversa."""
    return montar_pagina(fonte, filtros, pagina, por_pagina)
