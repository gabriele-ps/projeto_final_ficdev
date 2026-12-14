"""Blocos reutilizáveis do protótipo aprovado (#124): destaque, grade, cartão de serviço e painel.

Cada função devolve um `st.container` com chave; o visual vem só do CSS (`web/estilo/portal.css`),
pela classe `.st-key-<chave>` que o Streamlit cria. As páginas montam peças, sem CSS próprio.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

# Ícone (Material Symbols) de cada serviço do catálogo, no espírito dos ícones de linha do protótipo.
ICONE_SERVICO: dict[str, str] = {
    "SEP01": "assignment",  # Concursos
    "SEP02": "work",  # Posse
    "SEP03": "payments",  # Remuneração
    "SEP04": "receipt_long",  # Holerite
    "SEP05": "bar_chart",  # Rendimentos
    "SEP06": "trending_up",  # Progressão
    "SEP07": "calendar_month",  # Licenças
    "SEP08": "credit_card",  # Consignação
    "SEP09": "person",  # Cadastro
    "SEP10": "schedule",  # Andamento
}
ICONE_PADRAO = "description"


def icone_servico(codigo: str) -> str:
    """Ícone do serviço no formato do Streamlit (`:material/nome:`); serviço novo usa o padrão."""
    return f":material/{ICONE_SERVICO.get(codigo, ICONE_PADRAO)}:"


def destaque() -> DeltaGenerator:
    """Abertura da página: título azul e frase de apoio (protótipo: `.hero`)."""
    return st.container(key="sx_destaque")


def grade(nome: str) -> DeltaGenerator:
    """Grade responsiva de cartões (protótipo: `.services`, colunas automáticas)."""
    return st.container(key=f"sx_grade_{nome}")


def cartao(nome: str) -> DeltaGenerator:
    """Cartão de serviço (protótipo: `.tile`). `nome` deve ser único na página."""
    return st.container(key=f"sx_tile_{nome}")


def painel(nome: str) -> DeltaGenerator:
    """Painel branco com borda clara (protótipo: `.panel`). `nome` deve ser único na página."""
    return st.container(key=f"sx_painel_{nome}")


TITULO_ENTRADA = "Plataforma de Atendimento Inteligente"
SUBTITULO_ENTRADA = "Informação, orientação e serviços públicos em um só lugar."


@contextmanager
def tela_dividida(voltar: bool = True) -> Iterator[None]:
    """Tela de entrada do protótipo (`.login`): painel azul à esquerda, formulário à direita.

    No celular as colunas empilham (o painel azul fica curto, em cima). O painel não tem título de
    página (`h1`): o título é o `st.title` da etapa, dentro do formulário (WCAG 2.4.6).
    `voltar=False` tira o link "Voltar ao portal" (ex.: S07, em que o aceite é o único destino).
    """
    with st.container(key="sx_entrada"):
        marca, formulario = st.columns([5, 6], gap=None)
        with marca, st.container(key="sx_entrada_marca"):
            st.html(
                f'<div class="sx-entrada-marca"><p class="sx-entrada-titulo">{TITULO_ENTRADA}</p>'
                f"<p>{SUBTITULO_ENTRADA}</p></div>"
            )
        with formulario, st.container(key="sx_entrada_form"):
            if voltar:
                st.page_link(
                    "paginas/publico_boas_vindas.py", label="Voltar ao portal", icon=":material/arrow_back:"
                )
            yield
