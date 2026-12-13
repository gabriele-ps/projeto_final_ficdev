"""Mascaramento de dados pessoais (RNF-LGPD-03, CLAUDE.md §3).

``mascarar()`` troca CPF, e-mail e telefone por marcadores fixos. É usado no log
(PII nunca aparece em log) e, depois, antes de qualquer chamada ao LLM.
As expressões são lineares (sem quantificadores aninhados) para evitar ReDoS.

Falso positivo aceito: qualquer sequência isolada de 10 ou 11 dígitos (ex.: um *epoch*
Unix) é mascarada como telefone ou CPF. Erra para o lado seguro.
"""

from __future__ import annotations

import re

MARCADOR_CPF = "[CPF]"
MARCADOR_EMAIL = "[EMAIL]"
MARCADOR_TELEFONE = "[TELEFONE]"

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8}")
# 000.000.000-00, 000000000-00 ou 11 dígitos seguidos.
_CPF = re.compile(r"(?<!\d)(?:\d{3}\.\d{3}\.\d{3}-\d{2}|\d{9}-\d{2}|\d{11})(?!\d)")
# (65) 99999-9999, 65 3333-4444, +55 65 99999-9999, 6599999999...
_TELEFONE = re.compile(r"(?<!\d)(?:\+?55[ -]?)?(?:\(\d{2}\)|\d{2})[ -]?9?\d{4}[ -]?\d{4}(?!\d)")


def mascarar(texto: str) -> str:
    """Devolve ``texto`` com CPF, e-mail e telefone substituídos por marcadores.

    Entrada: qualquer texto (pode ser vazio). Saída: o mesmo texto mascarado.
    A ordem importa: e-mail primeiro, depois CPF (11 dígitos), depois telefone.
    """
    if not texto:
        return texto
    texto = _EMAIL.sub(MARCADOR_EMAIL, texto)
    texto = _CPF.sub(MARCADOR_CPF, texto)
    return _TELEFONE.sub(MARCADOR_TELEFONE, texto)


def email_parcial(email: str) -> str:
    """E-mail parcialmente oculto para exibir ao próprio titular (``m***@exemplo.gov.br``).

    Só a primeira letra do usuário e o domínio ficam visíveis. Não use em log: no log,
    use :func:`mascarar` (que troca o e-mail inteiro por ``[EMAIL]``).
    """
    usuario, separador, dominio = email.strip().partition("@")
    if not separador or not usuario or not dominio:
        return "***"
    return f"{usuario[0]}***@{dominio}"
