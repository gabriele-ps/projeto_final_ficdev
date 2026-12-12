"""Catálogo de permissões do RBAC (docs/01 §5), idêntico ao enum ``Permissao`` do contrato.

As permissões de cada papel ficam no banco (``app.papel_permissao``), não no código; aqui só
existe o **catálogo** de nomes, para o domínio dizer qual permissão uma operação exige.
"""

from __future__ import annotations

from enum import StrEnum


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
