"""Parâmetros e distribuições da simulação.

Os números são hipóteses para exercitar o dashboard e os testes. Não vêm de estatística da SEPLAG.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, ConfigDict, Field


class Parametros(BaseModel):
    """Entrada do gerador. Os mesmos valores produzem sempre o mesmo lote."""

    model_config = ConfigDict(frozen=True)

    seed: int = 43
    data_referencia: date = Field(description="Dia da 'foto'. O último dia com dados é a véspera.")
    dias: int = Field(default=90, ge=1, le=730)
    solicitantes: int = Field(default=150, ge=1, le=10_000)
    solicitacoes: int = Field(default=450, ge=0, le=20_000)
    conversas: int = Field(default=900, ge=0, le=50_000, description="Total, com as que geram solicitação")


EQUIPE = {"atendente": 3, "revisor": 4, "gestor": 2, "curador_acervo": 1, "auditor": 1, "admin": 1}

# Transições de docs/01 §10. No banco, a fonte é app.transicao_permitida.
TRANSICOES_PERMITIDAS = frozenset(
    {
        ("recebida", "em_processamento"),
        ("recebida", "cancelada"),
        ("em_processamento", "aguardando_revisao"),
        ("em_processamento", "aguardando_complementacao"),
        ("em_processamento", "erro_processamento"),
        ("erro_processamento", "em_processamento"),
        ("aguardando_complementacao", "em_processamento"),
        ("aguardando_complementacao", "cancelada_por_decurso"),
        ("aguardando_complementacao", "cancelada"),
        ("aguardando_revisao", "aprovada"),
        ("aguardando_revisao", "reprovada"),
        ("aguardando_revisao", "em_correcao"),
        ("aguardando_revisao", "aguardando_complementacao"),
        ("reprovada", "em_correcao"),
        ("em_correcao", "em_processamento"),
        ("em_correcao", "aguardando_revisao"),
        ("aprovada", "respondida"),
        ("aprovada", "aguardando_revisao"),
    }
)
SITUACOES_FINAIS = frozenset({"respondida", "cancelada", "cancelada_por_decurso"})

# Demanda relativa por dia da semana (segunda a domingo) e por hora (0h a 23h).
PESO_DIA_SEMANA = (1.25, 1.15, 1.05, 1.0, 0.85, 0.2, 0.12)
PESO_HORA = (1, 1, 1, 1, 1, 2, 6, 20, 60, 90, 95, 75, 45, 65, 90, 95, 80, 55, 35, 30, 28, 20, 10, 4)
CRESCIMENTO_NO_PERIODO = 0.25

# SEP10 é consulta aos próprios protocolos (docs/01 §2): aparece no chat, mas não vira solicitação.
PESO_SOLICITACAO = {
    "SEP07": 24,
    "SEP09": 21,
    "SEP06": 17,
    "SEP01": 12,
    "SEP02": 7,
    "SEP03": 6,
    "SEP04": 4,
    "SEP05": 3,
    "SEP08": 3,
    "GERAL": 3,
}
PESO_CONVERSA = {
    "SEP04": 17,
    "SEP01": 15,
    "SEP07": 13,
    "SEP10": 12,
    "SEP03": 10,
    "SEP06": 9,
    "SEP09": 8,
    "SEP05": 6,
    "SEP02": 4,
    "SEP08": 3,
    "GERAL": 3,
}

# Chat.
PROB_SOLICITACAO_VEM_DO_CHAT = 0.55
PROB_SEM_EVIDENCIA = {"SEP08": 0.35, "SEP03": 0.25, "SEP06": 0.22}
PROB_SEM_EVIDENCIA_PADRAO = 0.12
PROB_GUARDRAIL = 0.015
PROB_FEEDBACK = 0.3

# Andamento da solicitação.
PROB_CANCELA_NO_INICIO = 0.02
PROB_ESPERA_ROTINA_DIARIA = 0.08
PROB_ERRO_PROCESSAMENTO = 0.05
MAX_ERROS = 2
PROB_COMPLEMENTACAO = {"SEP07": 0.3, "SEP09": 0.28, "SEP02": 0.2}
PROB_COMPLEMENTACAO_PADRAO = 0.1
PROB_COMPLEMENTACAO_REPETIDA = 0.04
MAX_COMPLEMENTACOES = 2
DESFECHO_COMPLEMENTACAO = {"complementa": 0.76, "cancela": 0.06, "ignora": 0.18}
DECISAO_REVISAO = {"aprovar": 0.76, "reprovar": 0.09, "corrigir": 0.1, "complementar": 0.05}
MAX_DEVOLUCOES = 2
PROB_EDICAO_MANUAL = 0.65
PROB_SEM_RESPONSAVEL = 0.15
FATOR_TEMPO_REVISAO = {"SEP06": 1.5, "SEP07": 1.35, "SEP04": 0.7, "SEP05": 0.7, "GERAL": 0.6}

PRAZO_COMPLEMENTACAO_DIAS = 10  # RN02, prazo interno da simulação
PRAZO_SLA_DIAS_UTEIS = 5  # RN04
