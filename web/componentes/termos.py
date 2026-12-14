"""Termo de uso e política de privacidade: versões vigentes e leitura (S01, S02, S07).

As versões e o texto (ou o endereço) vêm de `GET /v1/termos/vigentes` (`catalogo_termos_vigentes`,
contrato 1.3.0, RNF-LGPD-04). A lista é lida uma vez por sessão e guardada em `termos_vigentes`
(ver `componentes/sessao.py`); a S07 a relê depois de um 409 (versão mudou enquanto a pessoa lia).

`texto_markdown` é o texto do documento, escrito para ser mostrado formatado: vai para
`st.markdown` (sem HTML), dentro de um expansor. A `versao`, quando entra em rótulo, vai escapada.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

import streamlit as st
from cliente_api import AceiteTermos, ErroApi, TermoVigente

from componentes import sessao
from componentes.texto import escapar_markdown

TipoDocumento = Literal["termo_uso", "politica_privacidade"]
TIPOS: tuple[TipoDocumento, ...] = ("termo_uso", "politica_privacidade")

NOMES: dict[str, str] = {"termo_uso": "Termo de uso", "politica_privacidade": "Política de privacidade"}
_LEITURA: dict[str, str] = {
    "termo_uso": "Ler o termo de uso",
    "politica_privacidade": "Ler a política de privacidade",
}
TEXTO_INDISPONIVEL = (
    "Não conseguimos carregar o texto do Termo de uso e da Política de privacidade agora. "
    "Tente de novo em instantes."
)


class TermosIncompletos(ValueError):
    """A resposta de `GET /v1/termos/vigentes` não trouxe os dois documentos (fora do contrato)."""


def vigentes(recarregar: bool = False) -> dict[str, TermoVigente]:
    """Documentos vigentes por tipo (lidos uma vez por sessão). Levanta `ErroApi` se a API falhar."""
    guardados = st.session_state.get(sessao.CHAVE_TERMOS)
    if guardados is None or recarregar:
        lista = sessao.cliente().catalogo_termos_vigentes()
        guardados = {item["tipo"]: item for item in lista if item.get("tipo") in TIPOS}
        st.session_state[sessao.CHAVE_TERMOS] = guardados
    return guardados


def vigentes_ou_nada() -> dict[str, TermoVigente] | None:
    """Como `vigentes`, mas devolve None se a API falhar (a tela segue e explica no lugar dos links)."""
    try:
        return vigentes()
    except ErroApi:
        return None


def versoes_vigentes(recarregar: bool = False) -> dict[str, str]:
    """`{tipo: versao}` dos documentos vigentes. Levanta `ErroApi` se a API falhar."""
    return {tipo: item["versao"] for tipo, item in vigentes(recarregar).items() if item.get("versao")}


def versoes_aceite(versoes: Mapping[str, str]) -> AceiteTermos:
    """As duas versões para `AceiteTermos`. `TermosIncompletos` se faltar um dos documentos."""
    faltando = [t for t in TIPOS if not versoes.get(t)]
    if faltando:
        raise TermosIncompletos(", ".join(faltando))
    return {
        "termo_uso_versao": versoes["termo_uso"],
        "politica_privacidade_versao": versoes["politica_privacidade"],
    }


def _url_segura(url: str | None) -> str | None:
    """Só `https://…` ou caminho da própria web (`/…`, `uri-reference`) vira link.

    Outro formato (`javascript:`, `//outro-host`, `http://`) fica de fora: não abre nada estranho.
    """
    if not url:
        return None
    if url.startswith("https://") or (url.startswith("/") and not url.startswith("//")):
        return url
    return None


def links_documentos(documentos: dict[str, TermoVigente] | None, tipos: tuple[str, ...] = TIPOS) -> None:
    """Para cada documento: botão de link com "(abre em outra aba)" (AC-22) ou o texto num expansor.

    Sem documentos (a API falhou): uma frase só, sem inventar link.
    """
    indisponivel = documentos is None
    for tipo in tipos:
        item = (documentos or {}).get(tipo)
        if not item:
            indisponivel = True
            continue
        url = _url_segura(item.get("url"))
        if url:
            st.link_button(f"{_LEITURA[tipo]} (abre em outra aba)", url, icon=":material/open_in_new:")
        elif item.get("texto_markdown"):
            with st.expander(_LEITURA[tipo], icon=":material/description:"):
                st.markdown(item["texto_markdown"])
        else:
            indisponivel = True
    if indisponivel:
        st.caption(f":material/info: {TEXTO_INDISPONIVEL}")


def rotulo_versao(tipo: str, versao: str) -> str:
    """ "Termo de uso (versão 1.1)" com a versão escapada (rótulo interpreta Markdown)."""
    return f"{NOMES[tipo]} (versão {escapar_markdown(versao)})"


def rotulo_aceite(tipo: str, versao: str) -> str:
    """Rótulo da caixa de aceite da S07. A versão vem da API: entra escapada."""
    artigo = "o" if tipo == "termo_uso" else "a"
    return f"Li e aceito {artigo} {NOMES[tipo].lower()}, versão {escapar_markdown(versao)}."
