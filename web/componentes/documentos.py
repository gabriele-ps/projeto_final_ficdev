"""Documentos de S13 e S17 (RF02): envio por `POST /v1/anexos`, lista dos enviados e "Remover ‹nome›".

Cada arquivo escolhido vai para a API na hora (com `st.status` "Enviando arquivos..."); a lista dos
enviados fica em `st.session_state[f"{prefixo}_anexos"]` (`{id: Anexo}`) e o campo de arquivos é
trocado por um novo, vazio (`{prefixo}_upload_n`), porque o Streamlit não deixa a página tirar um
arquivo do campo. Assim a pessoa vê uma lista só, a dos documentos que a API já recebeu.

Antes de chamar a API, a web confere o que já sabe (tipo pela extensão, até 4 MB, até 10
documentos); o resto é a API que decide (422 `tipo-arquivo-nao-permitido`, 413, 429).
"""

from __future__ import annotations

import streamlit as st
from cliente_api import TAMANHO_MAXIMO_ANEXO, Anexo, ErroApi

from componentes import sessao
from componentes.solicitacoes import (
    EXTENSOES,
    MAXIMO_ANEXOS,
    MSG_MUITOS_ANEXOS,
    nomes_unicos,
    tamanho_legivel,
    tipo_do_arquivo,
)
from componentes.texto import escapar_markdown

MSG_TIPO = "Este tipo de arquivo não é aceito. Use PDF, imagem (PNG/JPG), Word, Excel, CSV, JSON ou áudio."
MSG_GRANDE = "Este arquivo passa de 4 MB. Envie um arquivo menor ou divida em partes."
MSG_MINIMIZACAO = "Envie só o necessário para o pedido."  # RNF-LGPD-02


def anexos_enviados(prefixo: str) -> list[Anexo]:
    """Documentos já recebidos pela API nesta tela, na ordem do envio."""
    return list(st.session_state.get(f"{prefixo}_anexos", {}).values())


def limpar_documentos(prefixo: str) -> None:
    """Esquece a lista (depois do envio do pedido: os anexos já estão na solicitação)."""
    for sufixo in ("_anexos", "_erros_anexo"):
        st.session_state.pop(f"{prefixo}{sufixo}", None)


def _enviar(prefixo: str, arquivos: list, enviados: dict[str, Anexo]) -> list[str]:
    erros: list[str] = []
    with st.status("Enviando arquivos...", expanded=True) as status:
        for arquivo in arquivos:
            nome = escapar_markdown(arquivo.name)
            tipo = tipo_do_arquivo(arquivo.name)
            if len(enviados) >= MAXIMO_ANEXOS:
                erros.append(MSG_MUITOS_ANEXOS)
                break
            if tipo is None:
                erros.append(f"{nome}: {MSG_TIPO}")
                continue
            if arquivo.size > TAMANHO_MAXIMO_ANEXO:
                erros.append(f"{nome}: {MSG_GRANDE}")
                continue
            try:
                anexo = sessao.cliente().anexos_enviar(arquivo.name, arquivo.getvalue(), tipo)
            except ErroApi as erro:
                erros.append(f"{nome}: {escapar_markdown(erro.mensagem_amigavel)}")  # pode ser o detail
                continue
            enviados[anexo["id"]] = anexo
            st.write(f":material/check: {nome}: enviado")
        status.update(label="Arquivos conferidos.", state="error" if erros else "complete", expanded=False)
    return erros


def campo_documentos(prefixo: str, rotulo: str) -> list[Anexo]:
    """Campo de arquivos + lista dos enviados, cada um com "Remover ‹nome›". Devolve os enviados."""
    enviados: dict[str, Anexo] = st.session_state.setdefault(f"{prefixo}_anexos", {})
    numero = st.session_state.setdefault(f"{prefixo}_upload_n", 0)
    arquivos = st.file_uploader(
        rotulo, accept_multiple_files=True, type=list(EXTENSOES), key=f"{prefixo}_upload_{numero}"
    )
    if arquivos:
        st.session_state[f"{prefixo}_erros_anexo"] = _enviar(prefixo, arquivos, enviados)
        st.session_state[f"{prefixo}_upload_n"] = numero + 1  # campo novo, vazio
        st.rerun()
    for erro in st.session_state.pop(f"{prefixo}_erros_anexo", []):
        st.error(erro, icon=":material/error:")
    unicos = nomes_unicos(list(enviados.values()))  # nome repetido ganha o tamanho no botão
    for anexo in list(enviados.values()):
        nome = escapar_markdown(unicos[anexo["id"]])
        with st.container(
            horizontal=True, vertical_alignment="center", key=f"sx_anexo_{prefixo}_{anexo['id']}"
        ):
            st.markdown(
                f":material/attach_file: {nome} · {tamanho_legivel(anexo['tamanho_bytes'])} · Enviado"
            )
            if st.button(f"Remover {nome}", key=f"{prefixo}_remover_{anexo['id']}", icon=":material/delete:"):
                _remover(prefixo, anexo, enviados)
    st.caption(MSG_MINIMIZACAO)
    return list(enviados.values())


def _remover(prefixo: str, anexo: Anexo, enviados: dict[str, Anexo]) -> None:
    try:
        sessao.cliente().anexos_excluir(anexo["id"])
    except ErroApi as erro:
        if erro.status != 404:  # 404: já não existe; some da lista do mesmo jeito
            nome = escapar_markdown(anexo["nome_arquivo"])
            mensagem = escapar_markdown(erro.mensagem_amigavel)  # pode repetir o detail da API
            st.session_state[f"{prefixo}_erros_anexo"] = [f"{nome}: {mensagem}"]
            st.rerun()
    enviados.pop(anexo["id"], None)
    st.rerun()
