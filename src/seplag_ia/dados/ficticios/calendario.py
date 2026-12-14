"""Datas e horas úteis da simulação, no fuso de Cuiabá.

Horário de trabalho: segunda a sexta, das 8h às 18h. Feriados não são considerados.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

# Cuiabá não tem horário de verão desde 2019. O deslocamento fixo dispensa o pacote tzdata no Windows.
FUSO = timezone(timedelta(hours=-4))
ABERTURA = time(8)
FECHAMENTO = time(18)
ROTINA_DIARIA = time(6)


def inicio_do_dia(dia: date) -> datetime:
    """Meia-noite do dia em Cuiabá."""
    return datetime.combine(dia, time(), FUSO)


def somar_dias_uteis(dia: date, quantidade: int) -> date:
    """Conta ``quantidade`` dias úteis a partir do dia seguinte a ``dia``."""
    while quantidade > 0:
        dia += timedelta(days=1)
        if dia.weekday() < 5:
            quantidade -= 1
    return dia


def somar_tempo_util(inicio: datetime, duracao: timedelta) -> datetime:
    """Soma ``duracao`` contando só o horário de trabalho."""
    atual = inicio
    while True:
        abertura = datetime.combine(atual.date(), ABERTURA, FUSO)
        fechamento = datetime.combine(atual.date(), FECHAMENTO, FUSO)
        if atual.weekday() < 5 and atual < fechamento:
            atual = max(atual, abertura)
            if atual + duracao <= fechamento:
                return atual + duracao
            duracao -= fechamento - atual
        atual = inicio_do_dia(atual.date() + timedelta(days=1))


def proxima_rotina_diaria(momento: datetime) -> datetime:
    """Próxima execução da rotina diária simulada."""
    rotina = datetime.combine(momento.date(), ROTINA_DIARIA, FUSO)
    return rotina if rotina > momento else rotina + timedelta(days=1)
