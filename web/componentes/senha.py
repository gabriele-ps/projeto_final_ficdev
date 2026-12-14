"""Medidor de força da senha (RNF-SEG-01, schema `Senha`, wireframes S02 e AC-13). Python puro.

Critérios do contrato: 12 caracteres ou mais, maiúscula, minúscula, número, símbolo e não conter
nome, CPF ou e-mail. A lista de senhas comuns fica só na API (o cliente não tem a lista): a API
continua sendo a autoridade e responde 422 por campo.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Literal

TAMANHO_MINIMO = 12
TAMANHO_MAXIMO = 128
Forca = Literal["Fraca", "Média", "Forte"]


@dataclass(frozen=True)
class Criterio:
    """Um critério da senha, com o texto do wireframe e se foi atendido."""

    texto: str
    atendido: bool

    @property
    def como_texto(self) -> str:
        """Status com a palavra do estado (AC-13): "Atendido: …" ou "Falta: …"."""
        return f"{'Atendido' if self.atendido else 'Falta'}: {self.texto}"


@dataclass(frozen=True)
class AvaliacaoSenha:
    """Resultado do medidor: critérios na ordem do wireframe, força e percentual da barra."""

    criterios: tuple[Criterio, ...]
    forca: Forca

    @property
    def valida(self) -> bool:
        """Todos os critérios atendidos (a API ainda pode recusar uma senha comum)."""
        return all(c.atendido for c in self.criterios)

    @property
    def percentual(self) -> int:
        """0 a 100, proporcional aos critérios atendidos (para o `st.progress`)."""
        return round(100 * sum(c.atendido for c in self.criterios) / len(self.criterios))

    @property
    def faltando(self) -> list[str]:
        """Textos dos critérios que faltam, na ordem."""
        return [c.texto for c in self.criterios if not c.atendido]


def _sem_acento(texto: str) -> str:
    normal = unicodedata.normalize("NFKD", texto.casefold())
    return "".join(c for c in normal if not unicodedata.combining(c))


def _pedacos_pessoais(nome: str, cpf: str, email: str) -> list[str]:
    """Partes que não podem estar na senha: palavras do nome e o usuário do e-mail (3+ letras), CPF."""
    pedacos = [p for p in re.split(r"[\s.\-_]+", _sem_acento(nome)) if len(p) >= 3]
    usuario = _sem_acento(email).split("@", 1)[0]
    if len(usuario) >= 3:
        pedacos.append(usuario)
    digitos = re.sub(r"[^0-9]", "", cpf)
    if len(digitos) == 11:
        pedacos.append(digitos)
    return pedacos


def avaliar_senha(senha: str, nome: str = "", cpf: str = "", email: str = "") -> AvaliacaoSenha:
    """Avalia a senha pelos critérios do contrato. Senha vazia não atende nenhum critério.

    Força: "Forte" com todos os critérios; "Média" com 4 ou 5; "Fraca" com menos.
    """
    texto = senha or ""
    normalizada = _sem_acento(texto)
    pessoal = bool(texto) and not any(p in normalizada for p in _pedacos_pessoais(nome, cpf, email))
    criterios = (
        Criterio(f"{TAMANHO_MINIMO} caracteres ou mais", len(texto) >= TAMANHO_MINIMO),
        Criterio("uma letra maiúscula", any(c.isupper() for c in texto)),
        Criterio("uma letra minúscula", any(c.islower() for c in texto)),
        Criterio("um número", any(c.isdigit() for c in texto)),
        Criterio("um símbolo (ex.: ! @ #)", any(not c.isalnum() and not c.isspace() for c in texto)),
        Criterio("não usa seu nome, CPF ou e-mail", pessoal),
    )
    atendidos = sum(c.atendido for c in criterios)
    forca: Forca = "Forte" if atendidos == len(criterios) else "Média" if atendidos >= 4 else "Fraca"
    return AvaliacaoSenha(criterios, forca)
