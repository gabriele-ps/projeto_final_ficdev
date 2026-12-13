"""CPF fictício com dígitos verificadores válidos.

Todos começam com ``999``: é a marca do projeto para reconhecer um CPF gerado. Não existe faixa de CPF
reservada para testes, então o número pode ser de alguém. Por isso ele nunca vai ao banco nem ao LLM, nunca é
consultado em serviço externo e nunca é pareado com dado real.
"""

from __future__ import annotations

import re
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


def eh_cpf_ficticio(cpf: str) -> bool:
    """Diz se o CPF, com ou sem pontuação, é um dos que este gerador produz.

    ``False`` não quer dizer que o CPF seja de alguém, e ``True`` não garante que não seja.
    """
    if not re.fullmatch(r"[0-9]{3}\.?[0-9]{3}\.?[0-9]{3}-?[0-9]{2}", cpf):
        return False
    digitos = re.sub(r"\D", "", cpf)
    valido = len(set(digitos)) > 1 and completar_cpf(digitos[:9]) == digitos
    return valido and digitos.startswith(PREFIXO_FICTICIO)


def gerar_cpfs_ficticios(rng: Random, quantidade: int) -> list[str]:
    """Devolve CPFs fictícios distintos, só com dígitos. A base ``999999999`` fica de fora (CPF inválido)."""
    sufixos = rng.sample(range(999_999), quantidade)
    return [completar_cpf(f"{PREFIXO_FICTICIO}{sufixo:06d}") for sufixo in sufixos]
