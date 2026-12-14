"""CPF no cliente: formato, dígitos verificadores e máscara (RF13, schema `Cpf`). Python puro.

A web confere o CPF antes de enviar só para avisar cedo; quem decide é a API (422 por campo).
O CPF completo nunca é mostrado depois de enviado e nunca vai para log: use `mascarar_cpf`.
"""

from __future__ import annotations

import re

# Mesmo formato do schema `Cpf` do contrato: 11 dígitos, ou 000.000.000-00. `[0-9]` (e não `\d`)
# para não aceitar dígitos de outras escritas, como "٣" ou "３", que o `\d` do Python aceita.
_FORMATO = re.compile(r"([0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|[0-9]{11})")


def normalizar_cpf(texto: str | None) -> str | None:
    """Os 11 dígitos do CPF, ou None se o texto não estiver num formato aceito.

    Aceita "35623012353" e "356.230.123-53" (espaços nas pontas são ignorados). Não confere os
    dígitos verificadores: para isso, `cpf_valido`.
    """
    limpo = (texto or "").strip()
    if not _FORMATO.fullmatch(limpo):
        return None
    return re.sub(r"[^0-9]", "", limpo)


def digitos_verificadores(base: str) -> str:
    """Os dois dígitos verificadores dos 9 primeiros dígitos. `ValueError` se `base` não tiver 9 dígitos."""
    if not re.fullmatch(r"[0-9]{9}", base):
        raise ValueError("A base do CPF precisa ter 9 dígitos.")
    numeros = [int(d) for d in base]
    for _ in range(2):
        peso = len(numeros) + 1
        soma = sum(n * (peso - i) for i, n in enumerate(numeros))
        numeros.append(soma * 10 % 11 % 10)
    return f"{numeros[9]}{numeros[10]}"


def cpf_valido(texto: str | None) -> bool:
    """True se o CPF tem formato aceito, não tem todos os dígitos iguais e os verificadores batem."""
    digitos = normalizar_cpf(texto)
    if digitos is None or len(set(digitos)) == 1:
        return False
    return digitos_verificadores(digitos[:9]) == digitos[9:]


def mascarar_cpf(texto: str | None) -> str:
    """CPF mascarado no padrão do projeto: `***.230.123-**` (wireframes §1.6).

    Mostra só os dígitos 4 a 9. Texto que não é CPF vira `***.***.***-**`, sem repetir o que veio.
    """
    digitos = normalizar_cpf(texto)
    if digitos is None:
        return "***.***.***-**"
    return f"***.{digitos[3:6]}.{digitos[6:9]}-**"
