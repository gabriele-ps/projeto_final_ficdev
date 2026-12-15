"""Renderização Streamlit dos componentes base. A lógica fica nos módulos puros ao lado.

Regras: só componentes nativos, `st.markdown` nunca com HTML não confiável, CSS só por `st.html`
com `<style>` (sem JS; script de idioma/salto/foco depende do ADR #85).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import streamlit as st
from estilo.css import montar_css
from estilo.preferencias import PreferenciasAcessibilidade

from componentes.formulario import resumo_erros
from componentes.situacao import Publico, RotuloVisual, rotulo_situacao, rotulo_sla

# Texto exato da ADR-008: no selo do cabeçalho (ao lado da logo) e no rodapé de toda página.
TEXTO_AVISO_PROTOTIPO = "Atenção: Protótipo acadêmico — não é canal oficial da SEPLAG-MT."

# Token de cor -> nome de cor do st.badge (as cores vêm do tema em .streamlit/config.toml).
_COR_BADGE = {"sucesso": "green", "atencao": "orange", "erro": "red", "info": "blue", "neutro": "gray"}


def aplicar_estilo(preferencias: PreferenciasAcessibilidade | None = None) -> None:
    """Aplica o CSS do design system na página (chame uma vez por execução, no início)."""
    st.html(f"<style>{montar_css(preferencias)}</style>")


def _selo(rotulo: RotuloVisual) -> None:
    st.badge(rotulo.texto, icon=rotulo.icone, color=_COR_BADGE[rotulo.cor])


def mostrar_selo(rotulo: RotuloVisual) -> None:
    """Selo (ícone + texto) de um rótulo já resolvido (ex.: `componentes/fila.py`, que tolera
    situação ou faixa nova do contrato)."""
    _selo(rotulo)


def mostrar_selo_situacao(situacao: str, publico: Publico = "solicitante") -> None:
    """Só o selo (ícone + texto), sem a frase de apoio: para linhas de lista e tabela."""
    _selo(rotulo_situacao(situacao, publico))


def mostrar_situacao(
    situacao: str, publico: Publico = "solicitante", prazo_complementacao: date | None = None
) -> None:
    """Mostra a situação como selo com ícone + texto e a frase de apoio, se houver."""
    rotulo = rotulo_situacao(situacao, publico, prazo_complementacao)
    _selo(rotulo)
    if rotulo.apoio:
        st.caption(rotulo.apoio)


def mostrar_sla(faixa: str, prazo: date | None = None) -> None:
    """Mostra a faixa de SLA como selo com ícone + texto, mais a data do prazo quando houver."""
    _selo(rotulo_sla(faixa))
    if prazo:
        st.caption(f"Prazo: {prazo.strftime('%d/%m/%Y')}")


def mostrar_resumo_erros(erros: Sequence[str]) -> None:
    """Resumo de erros ANTES do formulário. Não mostra nada se não houver erro."""
    frase = resumo_erros(erros)
    if frase:
        st.error(frase, icon=":material/error:")


def aviso_prototipo(nota: str | None = None) -> None:
    """Rodapé com o aviso de protótipo: ÚLTIMO bloco da área principal (não fixo; AC-08).

    Junto com o selo do cabeçalho, cumpre a ADR-008 (faixa no topo e no fim). `nota` (ex.: MOCK) vem antes.
    """
    with st.container(key="sx_rodape"):
        if nota:
            st.caption(nota)
        st.caption(TEXTO_AVISO_PROTOTIPO)
