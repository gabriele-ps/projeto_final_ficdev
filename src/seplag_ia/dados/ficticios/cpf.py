"""CPF fictício com dígitos verificadores válidos.

Todos começam com ``999``: é a marca do projeto para reconhecer um CPF gerado. Não há garantia de que o número
não exista, então ele nunca deve ser usado em consulta externa.
"""

from __future__ import annotations

from random import Random

PREFIXO_FICTICIO = "999"


def _digito(numeros: str) -> str:
    soma = sum(int(n) * peso for n, peso in zip(numeros, range(len(numeros) + 1, 1, -1), strict=True))
    return str(soma * 10 % 11 % 10)


def completar_cpf(base: str) -> str:
    """Recebe os 9 primeiros dígitos e devolve os 11, com os verificadores."""
    if len(base) != 9 or not (base.isascii() and base.isdigit()):
        raise ValueError("a base do CPF precisa ter 9 dígitos")
    com_primeiro = base + _digito(base)
    return com_primeiro + _digito(com_primeiro)


def gerar_cpfs_ficticios(rng: Random, quantidade: int) -> list[str]:
    """Devolve CPFs fictícios distintos, só com dígitos. A base ``999999999`` fica de fora (CPF inválido)."""
    sufixos = rng.sample(range(999_999), quantidade)
    return [completar_cpf(f"{PREFIXO_FICTICIO}{sufixo:06d}") for sufixo in sufixos]
