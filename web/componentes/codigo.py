"""Código de 6 dígitos (S03, S05, S06) e horários de reenvio. Python puro.

O campo aceita até 12 caracteres para quem cola "482 913" ou "482-913": espaços e hífens são
removidos antes de enviar (wireframes S03, AC-15). Os horários aparecem no fuso de Cuiabá, em
formato absoluto ("às 14:32"), nunca como contador (evita anúncio repetido no leitor de tela).
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta, timezone

TAMANHO_CAMPO = 12
TENTATIVAS_MAXIMAS = 5  # RF14: 5 tentativas por código
# Cuiabá não tem horário de verão desde o Decreto 9.772/2019: UTC-4 fixo. Não usa
# `ZoneInfo("America/Cuiaba")` porque o `tzdata` não é dependência declarada: chega só no Windows,
# via pandas, e o deploy (Linux) não garante a base de fusos do sistema.
FUSO_CUIABA = timezone(timedelta(hours=-4), "America/Cuiaba")


def agora() -> datetime:
    """Hora atual em UTC (função própria para os testes poderem trocar o relógio)."""
    return datetime.now(UTC)


def normalizar_codigo(texto: str | None) -> str:
    """Tira espaços (inclusive os do meio) e hífens. Ex.: " 482-913 " -> "482913"."""
    return re.sub(r"[\s\-]", "", texto or "")


def codigo_valido(texto: str | None) -> bool:
    """True se, depois de normalizado, o código tem exatamente 6 números (schema `CodigoSeisDigitos`)."""
    return re.fullmatch(r"[0-9]{6}", normalizar_codigo(texto)) is not None  # só ASCII


def ler_instante(valor: str) -> datetime:
    """Lê um `date-time` do contrato (RFC 3339, com `Z` ou deslocamento)."""
    instante = datetime.fromisoformat(valor.replace("Z", "+00:00"))
    return instante if instante.tzinfo else instante.replace(tzinfo=UTC)


def hora_local(valor: str) -> str:
    """Hora HH:MM no fuso de Cuiabá. Ex.: "2026-12-12T18:32:00Z" -> "14:32"."""
    return ler_instante(valor).astimezone(FUSO_CUIABA).strftime("%H:%M")


def pode_reenviar(reenvio_disponivel_em: str, instante: datetime | None = None) -> bool:
    """True quando já passou o horário liberado para pedir outro código."""
    return (instante or agora()) >= ler_instante(reenvio_disponivel_em)
