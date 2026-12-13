"""Catálogo do RBAC (docs/01 §5): permissões, papéis e a matriz papel → permissões.

* :class:`Permissao` e :class:`Papel` são idênticos aos enums do contrato.
* :data:`PERMISSOES_POR_PAPEL` é a **única** cópia da matriz do §5 no código. Em produção a
  fonte é ``app.papel_permissao`` (seed dos 7 perfis, PR #86); o repositório em memória e os
  testes usam este mapa, e um teste garante que os dois não divergem.
* :func:`faltante` decide se um conjunto de permissões atende ao que uma operação exige. A API
  usa por meio de ``exige(...)`` (:mod:`seplag_ia.api.permissoes`).

Permissões de **posse** (:data:`PERMISSOES_DE_POSSE`): ter ``solicitacao:propria`` só diz que o
papel pode usar a operação; se o recurso é do usuário é verificado no domínio, com 404 para quem
não é dono (sem revelar que o recurso existe).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Literal


class Permissao(StrEnum):
    """Permissões do contrato (``components.schemas.Permissao`` em ``contracts/openapi.yaml``)."""

    PUBLICO = "publico"
    CONTA_PROPRIA = "conta:propria"
    CHAT_USAR = "chat:usar"
    SOLICITACAO_PROPRIA = "solicitacao:propria"
    FILA_VER = "fila:ver"
    SOLICITACAO_VER_CONTEUDO = "solicitacao:ver_conteudo"
    MINUTA_EDITAR = "minuta:editar"
    MINUTA_APROVAR = "minuta:aprovar"
    CPF_VER_COMPLETO = "cpf:ver_completo"
    DASHBOARD_VER = "dashboard:ver"
    RELATORIO_GERAR = "relatorio:gerar"
    RELATORIO_APROVAR = "relatorio:aprovar"
    ACERVO_GERENCIAR = "acervo:gerenciar"
    AUDITORIA_VER = "auditoria:ver"
    ADMIN_GERENCIAR = "admin:gerenciar"
    CRON = "cron"


class Papel(StrEnum):
    """Perfis do §5, idênticos ao enum ``Papel`` do contrato."""

    SOLICITANTE = "solicitante"
    ATENDENTE = "atendente"
    REVISOR = "revisor"
    GESTOR = "gestor"
    CURADOR_ACERVO = "curador_acervo"
    AUDITOR = "auditor"
    ADMIN = "admin"


PAPEL_SISTEMA = "sistema"
"""Rótulo do ator sistema em ``ator_papel`` (não é um papel de usuário)."""

PAPEIS_DE_ATOR: frozenset[str] = frozenset({PAPEL_SISTEMA, *Papel})
"""Valores aceitos em ``ator_papel`` (CHECK de ``app.historico_situacao``, PR #86)."""


PERMISSOES_FORA_DE_PAPEL: frozenset[Permissao] = frozenset({Permissao.PUBLICO, Permissao.CRON})
"""Permissões do contrato que nenhum papel recebe: ``publico`` dispensa autenticação e ``cron``
é verificada pelo ``CRON_SECRET`` (RNF-SEG-10), não por usuário."""

PERMISSOES_DE_POSSE: frozenset[Permissao] = frozenset(
    {Permissao.CONTA_PROPRIA, Permissao.CHAT_USAR, Permissao.SOLICITACAO_PROPRIA}
)
"""Permissões que valem só para os recursos do próprio usuário. ``exige`` confere o papel; a
posse (``usuario_id`` do token = dono do recurso) é conferida no domínio, com 404 para terceiros."""

PERMISSOES_COMUNS: frozenset[Permissao] = PERMISSOES_DE_POSSE
"""1ª linha do §5 ("usar chat / abrir e acompanhar as próprias solicitações"): todos os perfis."""

PERMISSOES_POR_PAPEL: Mapping[Papel, frozenset[Permissao]] = MappingProxyType(
    {
        Papel.SOLICITANTE: PERMISSOES_COMUNS,
        Papel.ATENDENTE: PERMISSOES_COMUNS
        | {
            Permissao.FILA_VER,
            Permissao.SOLICITACAO_VER_CONTEUDO,
            Permissao.MINUTA_EDITAR,
            Permissao.DASHBOARD_VER,
        },
        Papel.REVISOR: PERMISSOES_COMUNS
        | {
            Permissao.FILA_VER,
            Permissao.SOLICITACAO_VER_CONTEUDO,
            Permissao.MINUTA_EDITAR,
            Permissao.MINUTA_APROVAR,
            Permissao.CPF_VER_COMPLETO,
            Permissao.DASHBOARD_VER,
        },
        Papel.GESTOR: PERMISSOES_COMUNS
        | {
            Permissao.FILA_VER,
            Permissao.SOLICITACAO_VER_CONTEUDO,
            Permissao.MINUTA_APROVAR,
            Permissao.DASHBOARD_VER,
            Permissao.RELATORIO_GERAR,
            Permissao.RELATORIO_APROVAR,
        },
        Papel.CURADOR_ACERVO: PERMISSOES_COMUNS | {Permissao.ACERVO_GERENCIAR},
        Papel.AUDITOR: PERMISSOES_COMUNS
        | {Permissao.FILA_VER, Permissao.DASHBOARD_VER, Permissao.AUDITORIA_VER},
        Papel.ADMIN: PERMISSOES_COMUNS
        | {
            Permissao.FILA_VER,
            Permissao.DASHBOARD_VER,
            Permissao.ACERVO_GERENCIAR,
            Permissao.AUDITORIA_VER,
            Permissao.ADMIN_GERENCIAR,
        },
    }
)
"""Matriz do §5, imutável. Vários papéis somam permissões (:func:`permissoes_dos_papeis`)."""

_CODIGOS_PAPEL = frozenset(Papel)


def permissoes_dos_papeis(papeis: Iterable[str]) -> tuple[Permissao, ...]:
    """União das permissões dos ``papeis``, na ordem do enum e sem repetição.

    Papéis desconhecidos (ex.: ``sistema`` ou um código antigo no token) não concedem nada.
    """
    concedidas: set[Permissao] = set()
    for papel in papeis:
        if papel in _CODIGOS_PAPEL:
            concedidas |= PERMISSOES_POR_PAPEL[Papel(papel)]
    return tuple(p for p in Permissao if p in concedidas)


ModoExigencia = Literal["todas", "alguma"]


def faltante(
    possuidas: Iterable[str], exigidas: Iterable[Permissao], modo: ModoExigencia = "todas"
) -> Permissao | None:
    """Permissão que falta para a operação, ou ``None`` se ``possuidas`` atende.

    Args:
        possuidas: permissões efetivas do usuário.
        exigidas: permissões da operação (pelo menos uma).
        modo: ``"todas"`` exige cada uma; ``"alguma"`` basta uma delas.

    Returns:
        Em ``"todas"``, a primeira exigida que falta; em ``"alguma"``, a primeira da lista
        (nenhuma foi atendida). É o valor da extensão ``permissao`` do 403.

    Raises:
        ValueError: ``exigidas`` vazia ou ``modo`` desconhecido.
    """
    lista = tuple(exigidas)
    if not lista:
        raise ValueError("Informe ao menos uma permissão exigida.")
    tem = set(possuidas)
    if modo == "todas":
        return next((p for p in lista if p not in tem), None)
    if modo == "alguma":
        return None if any(p in tem for p in lista) else lista[0]
    raise ValueError(f"Modo de exigência desconhecido: {modo!r}.")
