"""Workflow ``ProcessarSolicitacao`` (Agno, RF11/RF12). Veja ``docs/ia/workflow.md``."""

from seplag_ia.ia.workflow.portas import (
    AnexoParaProcessar,
    BuscarFontes,
    DadosSolicitacao,
    PortaSolicitacao,
    sem_fontes,
)
from seplag_ia.ia.workflow.processar_solicitacao import ProcessarSolicitacao, ResultadoWorkflow

__all__ = [
    "AnexoParaProcessar",
    "BuscarFontes",
    "DadosSolicitacao",
    "PortaSolicitacao",
    "ProcessarSolicitacao",
    "ResultadoWorkflow",
    "sem_fontes",
]
