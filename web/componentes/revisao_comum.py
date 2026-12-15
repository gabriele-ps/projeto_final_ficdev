"""Peças comuns às duas telas de revisão humana: a mesa (E03/E04, #69) e o relatório gerencial
(E06/E07, #71). Unificadas na #203.

Só fica aqui o que é igual nas duas telas: o limite e as mensagens da justificativa (o mesmo
`DecisaoEntrada.justificativa` do contrato), as mensagens do 422 da API, a contagem de linhas do diff
(AC-19) e os botões dos diálogos de confirmação. Regras próprias de cada tela continuam em
`componentes/revisao.py` e `componentes/relatorio.py`.

As funções de regra são Python puro. `botoes_dialogo` é a única peça de tela e importa o Streamlit
dentro dela, para que `revisao.py` e `relatorio.py` continuem sem Streamlit.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from componentes.texto import escapar_markdown

JUSTIFICATIVA_MINIMA = 5
JUSTIFICATIVA_MAXIMA = 2000
MSG_JUSTIFICATIVA_CURTA = "Escreva pelo menos 5 caracteres."
MSG_JUSTIFICATIVA_LONGA = "Use até 2000 caracteres."


def erro_justificativa(texto: str | None) -> str | None:
    """Confere a justificativa de reprovar ou pedir correção antes de chamar a API.

    Entrada: o texto digitado (None vale como vazio). Saída: a mensagem de erro, ou None se o texto
    tem de 5 a 2000 caracteres sem contar os espaços nas pontas (`DecisaoEntrada.justificativa`).
    """
    tamanho = len((texto or "").strip())
    if tamanho < JUSTIFICATIVA_MINIMA:
        return MSG_JUSTIFICATIVA_CURTA
    if tamanho > JUSTIFICATIVA_MAXIMA:
        return MSG_JUSTIFICATIVA_LONGA
    return None


def mensagens_422(erros: Sequence[Mapping[str, Any]] | None, padrao: str) -> str:
    """Texto para mostrar num 422 da API.

    Junta as `mensagem` de `erros` (escapadas, sem repetir, na ordem em que vieram). Sem nenhuma,
    devolve `padrao` escapado. Tudo passa por `escapar_markdown` porque vem da API.
    """
    mensagens = [escapar_markdown(str(e.get("mensagem", ""))) for e in erros or [] if e.get("mensagem")]
    return " ".join(dict.fromkeys(mensagens)) or escapar_markdown(padrao)


def contar_linhas(diff: str | None) -> tuple[int, int]:
    """(adicionadas, removidas) de um diff unificado.

    Só as duas linhas de cabeçalho (`---`/`+++`) ficam de fora, e só quando abrem o diff: uma linha de
    texto que começa com "--" ou "++" conta normalmente. None ou vazio dá (0, 0).
    """
    linhas = (diff or "").splitlines()
    if len(linhas) >= 2 and linhas[0].startswith("--- ") and linhas[1].startswith("+++ "):
        linhas = linhas[2:]
    adicionadas = sum(1 for linha in linhas if linha.startswith("+"))
    removidas = sum(1 for linha in linhas if linha.startswith("-"))
    return adicionadas, removidas


def frase_contagem(adicionadas: int, removidas: int) -> str:
    """ "3 linhas adicionadas, 1 removida" (AC-19), mostrada antes do diff."""
    mais = "1 linha adicionada" if adicionadas == 1 else f"{adicionadas} linhas adicionadas"
    menos = "1 removida" if removidas == 1 else f"{removidas} removidas"
    return f"{mais}, {menos}"


def botoes_dialogo(confirmar: str, chave: str, *, prefixo: str, ao_cancelar: Callable[[], None]) -> bool:
    """Botões de um diálogo de confirmação: Cancelar ANTES de confirmar no DOM (D8).

    Entrada: o rótulo do botão de confirmar, a chave da ação, o prefixo das chaves de diálogo da tela
    (as chaves ficam `<prefixo>cancelar` e `<prefixo><chave>`) e o que fazer ao cancelar (cada tela
    limpa o próprio estado). Saída: True quando a pessoa clicou em confirmar. Esc fecha sem fazer nada.
    """
    import streamlit as st  # só aqui: o resto do módulo é Python puro

    with st.container(horizontal=True):
        if st.button("Cancelar", key=f"{prefixo}cancelar"):
            ao_cancelar()
        return st.button(confirmar, key=f"{prefixo}{chave}", type="primary")
