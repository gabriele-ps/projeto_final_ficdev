"""S20 Acessibilidade: painel da barra lateral (item 5 do D5) e persistência das escolhas (RF27).

Até a L12 (issue #84) as escolhas ficam em `st.session_state` e em `st.query_params`
(`?fonte=grande&contraste=1&voz=1&completa=1`). Na troca de página quem guarda é o `session_state`,
que regrava os parâmetros em cada execução; no recarregamento (F5) quem guarda são os parâmetros.
Não são dado pessoal.
"""

from __future__ import annotations

from collections.abc import MutableMapping
from dataclasses import replace
from typing import Any

import streamlit as st
from estilo.preferencias import ROTULOS_TAMANHO, TAMANHOS_TEXTO, PreferenciasAcessibilidade

from componentes.sessao import CHAVE_PREFERENCIAS

PARAMETROS: tuple[str, ...] = ("fonte", "contraste", "voz", "completa")

CHAVE_TAMANHO = "s20_tamanho"
CHAVE_CONTRASTE = "s20_contraste"
CHAVE_VOZ = "s20_voz"
CHAVE_COMPLETA = "s20_completa"
CHAVE_AVISO = "s20_aviso"

TEXTO_TECLADO = "Tab avança · Shift+Tab volta · Enter envia a pergunta · Esc fecha janelas."
TEXTO_ONDE_GUARDA = "Esta página guarda suas escolhas só neste navegador até a conta salvar preferências."

_TAMANHO_POR_ROTULO = {rotulo: chave for chave, rotulo in ROTULOS_TAMANHO.items()}


def gravar_query_params(prefs: PreferenciasAcessibilidade, params: MutableMapping[str, Any]) -> None:
    """Escreve na URL só o que difere do padrão e apaga os parâmetros de acessibilidade que sobraram.

    Não mexe em outros parâmetros (ex.: `?protocolo=`).
    """
    desejados = prefs.para_query_params()
    for chave in PARAMETROS:
        if chave not in desejados and chave in params:
            del params[chave]
    for chave, valor in desejados.items():
        if params.get(chave) != valor:
            params[chave] = valor


def sincronizar_preferencias(
    params: MutableMapping[str, Any], estado: MutableMapping[str, Any]
) -> PreferenciasAcessibilidade:
    """Preferências da execução: as da sessão, ou as da URL na primeira execução (F5).

    Depois regrava a URL a partir delas, porque a troca de página limpa os parâmetros.
    """
    prefs = estado.get(CHAVE_PREFERENCIAS)
    if not isinstance(prefs, PreferenciasAcessibilidade):
        prefs = PreferenciasAcessibilidade.de_query_params(params)
        estado[CHAVE_PREFERENCIAS] = prefs
    gravar_query_params(prefs, params)
    return prefs


def _aviso_mudanca(antes: PreferenciasAcessibilidade, depois: PreferenciasAcessibilidade) -> str:
    if antes.tamanho_texto != depois.tamanho_texto:
        return f"Tamanho do texto: {ROTULOS_TAMANHO[depois.tamanho_texto]}."
    if antes.alto_contraste != depois.alto_contraste:
        return "Alto contraste ligado." if depois.alto_contraste else "Alto contraste desligado."
    if antes.leitura_automatica != depois.leitura_automatica:
        if depois.leitura_automatica:
            return "As respostas serão lidas em voz alta automaticamente."
        return "As respostas não serão mais lidas automaticamente."
    if depois.resposta_completa:
        return "As respostas vão aparecer completas, de uma vez."
    return "As respostas vão aparecer aos poucos, enquanto são escritas."


def _ao_mudar() -> None:
    """Callback dos controles: monta as novas preferências, guarda na sessão e na URL."""
    estado = st.session_state
    antes: PreferenciasAcessibilidade = estado.get(CHAVE_PREFERENCIAS) or PreferenciasAcessibilidade()
    rotulo = estado.get(CHAVE_TAMANHO)
    if rotulo not in _TAMANHO_POR_ROTULO:  # segmented_control desmarcado: volta ao Normal
        rotulo = ROTULOS_TAMANHO["normal"]
        estado[CHAVE_TAMANHO] = rotulo
    contraste = bool(estado.get(CHAVE_CONTRASTE))
    depois = replace(
        antes,
        tamanho_texto=_TAMANHO_POR_ROTULO[rotulo],
        # O contraste só vira escolha explícita quando a pessoa mexe nele (None = seguir o sistema).
        alto_contraste=contraste if contraste != bool(antes.alto_contraste) else antes.alto_contraste,
        leitura_automatica=bool(estado.get(CHAVE_VOZ)),
        resposta_completa=bool(estado.get(CHAVE_COMPLETA)),
    )
    if depois == antes:
        return
    estado[CHAVE_PREFERENCIAS] = depois
    gravar_query_params(depois, st.query_params)
    estado[CHAVE_AVISO] = _aviso_mudanca(antes, depois)


def painel_acessibilidade(prefs: PreferenciasAcessibilidade) -> None:
    """Desenha o painel S20 (fechado por padrão), sempre no mesmo lugar: o botão do cabeçalho."""
    estado = st.session_state
    estado.setdefault(CHAVE_TAMANHO, ROTULOS_TAMANHO[prefs.tamanho_texto])
    estado.setdefault(CHAVE_CONTRASTE, bool(prefs.alto_contraste))
    estado.setdefault(CHAVE_VOZ, prefs.leitura_automatica)
    estado.setdefault(CHAVE_COMPLETA, prefs.resposta_completa)
    aviso = estado.pop(CHAVE_AVISO, None)
    with st.popover("Acessibilidade", icon=":material/accessibility_new:"):
        if aviso:
            st.success(aviso)
            st.toast(aviso)
        st.segmented_control(
            "Tamanho do texto",
            options=[ROTULOS_TAMANHO[t] for t in TAMANHOS_TEXTO],
            key=CHAVE_TAMANHO,
            on_change=_ao_mudar,
        )
        st.toggle("Alto contraste", key=CHAVE_CONTRASTE, on_change=_ao_mudar)
        st.toggle("Ouvir cada resposta automaticamente", key=CHAVE_VOZ, on_change=_ao_mudar)
        st.toggle("Esperar a resposta completa para exibir", key=CHAVE_COMPLETA, on_change=_ao_mudar)
        st.markdown("**Teclado**")
        st.caption(TEXTO_TECLADO)
        st.caption(TEXTO_ONDE_GUARDA)
