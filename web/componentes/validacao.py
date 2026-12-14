"""Validação no cliente dos formulários de entrada (S02, S04, S05, S06). Python puro.

Só avisa cedo, com os microtextos dos wireframes; quem decide é a API (422 por campo). Cada função
devolve `{campo: mensagem}` na ordem do formulário (vazio = tudo certo).
"""

from __future__ import annotations

import re

from componentes.codigo import codigo_valido
from componentes.cpf import cpf_valido
from componentes.senha import TAMANHO_MAXIMO, avaliar_senha

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

MSG_CPF_INVALIDO = "Este CPF não é válido. Confira os números."
MSG_SENHAS_DIFERENTES = "As duas senhas não são iguais. Digite de novo."
MSG_ACEITE = "Para criar a conta, marque que leu e aceita os termos."
MSG_CODIGO = "Digite os 6 números do código."


def email_valido(texto: str | None) -> bool:
    """Formato mínimo de e-mail (algo@dominio.ext); a API confere o resto."""
    return bool(_EMAIL.match((texto or "").strip()))


def validar_nova_senha(
    senha: str,
    repetida: str,
    *,
    nome: str = "",
    cpf: str = "",
    email: str = "",
    campo: str = "senha",
    campo_repetida: str = "senha2",
) -> dict[str, str]:
    """Senha pelos critérios do medidor e a repetição igual."""
    erros: dict[str, str] = {}
    avaliacao = avaliar_senha(senha, nome, cpf, email)
    if not senha:
        erros[campo] = "Crie uma senha."
    elif len(senha) > TAMANHO_MAXIMO:
        erros[campo] = f"A senha pode ter no máximo {TAMANHO_MAXIMO} caracteres."
    elif not avaliacao.valida:
        erros[campo] = f"Falta: {', '.join(avaliacao.faltando)}."
    if senha and senha != repetida:
        erros[campo_repetida] = MSG_SENHAS_DIFERENTES
    return erros


def validar_cadastro(
    nome: str, cpf: str, email: str, senha: str, senha_repetida: str, aceite: bool
) -> dict[str, str]:
    """S02: nome, CPF (dígitos verificadores), e-mail, senha forte, repetição e aceite."""
    erros: dict[str, str] = {}
    if len(nome.strip()) < 3:
        erros["nome"] = "Escreva seu nome completo."
    if not cpf.strip():
        erros["cpf"] = "Digite seu CPF."
    elif not cpf_valido(cpf):
        erros["cpf"] = MSG_CPF_INVALIDO
    if not email_valido(email):
        erros["email"] = "Digite um e-mail válido, como nome@exemplo.gov.br."
    erros.update(validar_nova_senha(senha, senha_repetida, nome=nome, cpf=cpf, email=email))
    if not aceite:
        erros["aceite"] = MSG_ACEITE
    return erros


def validar_login(login: str, senha: str) -> dict[str, str]:
    """S04: os dois campos preenchidos (o formato do CPF ou do e-mail é a API que confere)."""
    erros: dict[str, str] = {}
    if len(login.strip()) < 5:
        erros["login"] = "Digite seu CPF ou e-mail."
    if not senha:
        erros["senha"] = "Digite sua senha."
    return erros


def validar_codigo(codigo: str) -> dict[str, str]:
    """S03, S05, S06: 6 números depois de tirar espaços e hífens."""
    return {} if codigo_valido(codigo) else {"codigo": MSG_CODIGO}
