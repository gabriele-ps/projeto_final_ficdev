"""Texto vindo da API em componentes que interpretam Markdown. Python puro.

Regra da web: dado da API vai para `st.text`. Quando o componente só aceita um rótulo que o
Streamlit interpreta como Markdown (botão, caixa de seleção, rótulo de campo, `st.caption`), o
texto passa por `escapar_markdown`, para não virar link, ícone (`:material/x:`), cor (`:red[…]`)
nem formatação.
"""

from __future__ import annotations

import re

_ESPECIAIS = re.compile(r"([\\`*_{}\[\]()#+\-.!|~<>$:=])")


def escapar_markdown(texto: str | None) -> str:
    """Põe barra invertida antes de cada caractere especial do Markdown do Streamlit."""
    return _ESPECIAIS.sub(r"\\\1", texto or "")
