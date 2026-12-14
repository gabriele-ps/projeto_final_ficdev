"""Validação e normalização de CPF (RF13).

Entrada aceita: ``000.000.000-00`` ou 11 dígitos. A normalização devolve só os dígitos.
Nenhuma função aqui registra log nem inclui o CPF em mensagens de erro.
"""

from __future__ import annotations

import re

_FORMATO = re.compile(r"^(?:\d{3}\.\d{3}\.\d{3}-\d{2}|\d{11})$", re.ASCII)


def normalizar_cpf(cpf: str) -> str:
    """Devolve só os dígitos de ``cpf`` (sem validar)."""
    return "".join(c for c in cpf if c.isascii() and c.isdigit())


def _digito(parcial: str) -> int:
    peso = len(parcial) + 1
    soma = sum(int(d) * (peso - i) for i, d in enumerate(parcial))
    resto = soma % 11
    return 0 if resto < 2 else 11 - resto


def cpf_valido(cpf: str) -> bool:
    """``True`` se ``cpf`` tem formato aceito e dígitos verificadores corretos.

    Rejeita sequências repetidas (``111.111.111-11`` etc.), que passam no cálculo
    dos dígitos mas não são CPFs emitidos.
    """
    if not isinstance(cpf, str) or not _FORMATO.match(cpf.strip()):
        return False
    digitos = normalizar_cpf(cpf)
    if len(set(digitos)) == 1:
        return False
    return _digito(digitos[:9]) == int(digitos[9]) and _digito(digitos[:10]) == int(digitos[10])
