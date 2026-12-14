"""Códigos de 6 dígitos por e-mail (RF13, RF14, RNF-SEG-03).

O código é gerado com ``secrets`` e guardado só como HMAC-SHA256 ligado ao ``desafio_id``
(o mesmo código em outro desafio tem outro HMAC). A comparação é em tempo constante.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets

DIGITOS = 6


def gerar_codigo() -> str:
    """Código aleatório de 6 dígitos (com zeros à esquerda)."""
    return f"{secrets.randbelow(10**DIGITOS):0{DIGITOS}d}"


def hmac_codigo(chave: bytes, desafio_id: str, codigo: str) -> str:
    """HMAC-SHA256 hexadecimal de ``desafio_id:codigo``."""
    return hmac.new(chave, f"{desafio_id}:{codigo}".encode(), hashlib.sha256).hexdigest()


def codigo_confere(chave: bytes, desafio_id: str, codigo: str, esperado: str) -> bool:
    """Compara o código informado com o HMAC guardado, em tempo constante."""
    return hmac.compare_digest(hmac_codigo(chave, desafio_id, codigo), esperado)
