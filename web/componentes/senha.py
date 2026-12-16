"""Medidor de força da senha (RNF-SEG-01, schema `Senha`, wireframes S02 e AC-13). Python puro.

Regra da #259 (a mesma de `seplag_ia.core.seguranca.senhas`): 8 caracteres ou mais (no máximo
128), com ao menos uma letra maiúscula, um número e um caractere especial. A maiúscula já conta
como a letra. Tudo que a API aceita a tela aceita, e tudo que a API recusa a tela recusa; a API
continua sendo a autoridade e responde 422 por campo.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

TAMANHO_MINIMO = 8
TAMANHO_MAXIMO = 128
Forca = Literal["Fraca", "Média", "Forte"]

# Mensagens iguais às da API (`core/seguranca/senhas.py`), em linguagem simples.
MSG_TAMANHO = f"Use pelo menos {TAMANHO_MINIMO} caracteres."
MSG_TAMANHO_MAXIMO = f"Use no máximo {TAMANHO_MAXIMO} caracteres."
MSG_MAIUSCULA = "Inclua ao menos uma letra maiúscula."
MSG_DIGITO = "Inclua ao menos um número."
MSG_SIMBOLO = "Inclua ao menos um caractere especial (por exemplo: ! @ # $ %)."


def _especial(c: str) -> bool:
    return not c.isalnum() and not c.isspace()


# (texto do critério no medidor, mensagem quando falta, teste) na ordem do wireframe S02.
_REGRAS: tuple[tuple[str, str, Callable[[str], bool]], ...] = (
    (f"{TAMANHO_MINIMO} caracteres ou mais", MSG_TAMANHO, lambda s: len(s) >= TAMANHO_MINIMO),
    ("uma letra maiúscula", MSG_MAIUSCULA, lambda s: any(c.isupper() for c in s)),
    ("um número", MSG_DIGITO, lambda s: any(c.isdigit() for c in s)),
    ("um caractere especial (! @ #)", MSG_SIMBOLO, lambda s: any(map(_especial, s))),
)


@dataclass(frozen=True)
class Criterio:
    """Um critério da senha, com o texto do wireframe, a mensagem da API e se foi atendido."""

    texto: str
    atendido: bool
    mensagem: str = ""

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
        """Todos os critérios atendidos (a mesma regra da API, sem contar o máximo de 128)."""
        return all(c.atendido for c in self.criterios)

    @property
    def percentual(self) -> int:
        """0 a 100, proporcional aos critérios atendidos (para o `st.progress`)."""
        return round(100 * sum(c.atendido for c in self.criterios) / len(self.criterios))

    @property
    def faltando(self) -> list[str]:
        """Textos dos critérios que faltam, na ordem."""
        return [c.texto for c in self.criterios if not c.atendido]

    @property
    def mensagens(self) -> list[str]:
        """Mensagens da API para o que falta, na ordem (vazia = senha aceita)."""
        return [c.mensagem for c in self.criterios if not c.atendido]


def avaliar_senha(senha: str | None) -> AvaliacaoSenha:
    """Avalia a senha pelos critérios do contrato. Senha vazia não atende nenhum critério.

    Força: "Forte" com todos os critérios; "Média" com 3; "Fraca" com menos.
    """
    texto = senha or ""
    criterios = tuple(Criterio(rotulo, teste(texto), msg) for rotulo, msg, teste in _REGRAS)
    atendidos = sum(c.atendido for c in criterios)
    forca: Forca = "Forte" if atendidos == len(criterios) else "Média" if atendidos == 3 else "Fraca"
    return AvaliacaoSenha(criterios, forca)


def problemas_senha(senha: str) -> list[str]:
    """Mensagens da API para a senha (vazia = aceita), como `core.seguranca.senhas.problemas_senha`.

    Usada pelo `ClienteMock` para recusar com 422 o mesmo que a API recusa.
    """
    problemas = avaliar_senha(senha).mensagens
    if len(senha) > TAMANHO_MAXIMO:
        problemas.insert(0, MSG_TAMANHO_MAXIMO)
    return problemas
