"""S08–S12 Assistente (RF06, RF16, RF17, RF26; RN06, RN07). Permissão `chat:usar`. Issue #66.

Visual do protótipo aprovado (#124): painel com o título "Assistente SEPLAG" (" · ‹assunto›" quando
há assunto marcado) e o botão claro "Nova conversa"; conversa vazia com "Como posso ajudar?" e as
perguntas de exemplo do catálogo (só aqui, decisão da Maria Luiza); balões (pessoa à direita,
assistente no fundo `fundo_info`) e a caixa "Digite sua mensagem...". Estilos em `portal.css`
(`st-key-sx_painel_assistente`, `sx_chat*`, `sx_msg_*`, `sx_historico`).

- S08: pílulas de assunto (até 3), conversa nova, histórico na barra lateral (seção "Suas conversas",
  depois do menu) e a intenção da S01 (`{acao: perguntar, servico}`), que abre a conversa nova com o
  assunto marcado.
- S09: resposta em streaming (`st.write_stream` com os `delta` do SSE; com "Esperar a resposta
  completa" na S20, de uma vez), fontes clicáveis, "Ver trecho", "Copiar", 👍/👎 com motivo e
  "Abrir solicitação formal" (S13 pré-preenchida).
- S11: sem evidência, o texto da API, a etiqueta "Sem fonte encontrada" e a oferta de solicitação.
- S12: "Opções desta conversa" (renomear, fixar, arquivar, excluir com confirmação) e arquivadas.
- S10 (áudio e anexos no chat) é da #72: o campo da pergunta ainda não aceita arquivo nem áudio.

**Segurança:** o texto da resposta é não confiável (LLM). Vai sempre por `texto_seguro` (todo o
Markdown escapado: nada de link, imagem ou HTML vindo do texto); os únicos links são os das fontes,
montados pela web e só com `https` seguro. Pergunta, título e trecho também vão escapados ou em
`st.text`. Ações sobre a resposta (fontes com trecho, avaliação, solicitação) aparecem só na
última resposta, para cada botão ter um nome único na página.
"""

from __future__ import annotations

import itertools
import uuid
from typing import Any

import streamlit as st
from cliente_api import Conversa, ErroApi, Mensagem, MensagemEntrada, Servico
from componentes import sessao
from componentes.chat import (
    MAX_PERGUNTA,
    MOTIVOS,
    TEXTO_SEM_EVIDENCIA,
    ColetorResposta,
    limitar_tags,
    linha_citacao,
    oferece_solicitacao,
    ordenar_conversas,
    rotulos_unicos,
    servico_da_conversa,
    sugestoes,
    texto_seguro,
    titulo_painel,
    ultima_pergunta,
)
from componentes.layout import mostrar_erro
from componentes.pedido import preencher_nova_pelo_chat
from componentes.portal import painel
from componentes.texto import escapar_markdown
from estilo.preferencias import PreferenciasAcessibilidade

PAGINA_NOVA = "paginas/cidadao_nova_solicitacao.py"
NOME_SITE = "Assistente SEPLAG-MT"
PARAMETRO_CONVERSA = "conversa"

# Chaves do st.session_state (tabela em componentes/sessao.py; todas começam com `chat_`).
CONVERSA = "chat_conversa"
MENSAGENS = "chat_mensagens"
EXTRAS = "chat_extras"
LISTA = "chat_lista"
LISTA_LIMITE = "chat_lista_limite"
TAGS = "chat_tags"
TAGS_AVISO = "chat_tags_aviso"
ENTRADA = "chat_entrada"
PENDENTE = "chat_pendente"
FALHA = "chat_falha"
FEEDBACK_ABERTO = "chat_feedback_aberto"
EXCLUIR = "chat_excluir"

POR_PAGINA_LISTA = 10
POR_PAGINA_ARQUIVADAS = 20

ROTULO_TAGS = "Assunto (opcional, até 3)"
AJUDA_TAGS = "Sem assunto marcado, o assistente identifica sozinho."
MSG_LIMITE_TAGS = "Escolha até 3 assuntos."
TITULO_VAZIO = "Como posso ajudar?"
SUBTITULO_VAZIO = "Faça uma pergunta sobre os serviços da SEPLAG."
AVISO_FIXO = "O assistente pode errar. Confira as fontes citadas."
CAMPO = "Digite sua mensagem..."
PENSANDO = "Pensando…"
VOCE_DISSE = "**Você disse:**"
ASSISTENTE_RESPONDEU = "**Assistente respondeu:**"
SEM_FONTE = "Sem fonte encontrada"
REVOGADA = "Norma revogada — contexto histórico"
HISTORICO_VAZIO = "Suas conversas vão aparecer aqui."
ARQUIVADAS_VAZIO = "Nenhuma conversa arquivada."
MSG_FALHA_ACAO = "Não conseguimos concluir. Tente de novo."
MSG_INTERROMPIDA = "A resposta foi interrompida."
MSG_INDISPONIVEL = "O assistente está indisponível agora."
MSG_NAO_ENCONTRADA = "Conversa não encontrada."
MSG_OBRIGADO = "Obrigado pela avaliação."
ROTULO_ABRIR_SOLICITACAO = "Abrir solicitação formal"


# ------------------------------------------------------------------ estado
def _prefs() -> PreferenciasAcessibilidade:
    prefs = st.session_state.get(sessao.CHAVE_PREFERENCIAS)
    return prefs if isinstance(prefs, PreferenciasAcessibilidade) else PreferenciasAcessibilidade()


def _tags() -> list[str]:
    return limitar_tags(st.session_state.get(TAGS))[0]


def _esquecer_conversa() -> None:
    for chave in (CONVERSA, MENSAGENS, FALHA, FEEDBACK_ABERTO, EXCLUIR, PENDENTE):
        st.session_state.pop(chave, None)


def _nova_conversa() -> None:
    """ "Nova conversa": fecha a conversa aberta e limpa os assuntos (callback)."""
    _esquecer_conversa()
    st.session_state[TAGS] = []
    st.session_state.pop(TAGS_AVISO, None)
    st.query_params.pop(PARAMETRO_CONVERSA, None)


def _abrir_conversa(conversa: Conversa) -> None:
    """Abre uma conversa do histórico (callback): assuntos dela nas pílulas e o id na URL."""
    _esquecer_conversa()
    st.session_state[CONVERSA] = conversa
    st.session_state[TAGS] = limitar_tags(conversa.get("tags"))[0]
    st.query_params[PARAMETRO_CONVERSA] = conversa["id"]


def _invalidar_lista() -> None:
    st.session_state.pop(LISTA, None)


def _perguntar(texto: str) -> None:
    """Pergunta de exemplo ou "Tentar de novo" (callback): vai ser enviada nesta execução."""
    st.session_state[PENDENTE] = texto
    st.session_state.pop(FALHA, None)


def _ao_enviar() -> None:
    texto = (st.session_state.get(ENTRADA) or "").strip()
    if texto:
        _perguntar(texto)


def _ao_mudar_tags() -> None:
    """Limita a 3 assuntos e, com conversa aberta, grava os assuntos nela (`PATCH tags`)."""
    tags, passou = limitar_tags(st.session_state.get(TAGS))
    st.session_state[TAGS] = tags
    st.session_state[TAGS_AVISO] = passou
    conversa = st.session_state.get(CONVERSA)
    if conversa and not passou:
        try:
            st.session_state[CONVERSA] = sessao.cliente().conversas_atualizar(conversa["id"], {"tags": tags})
        except ErroApi:
            sessao.definir_mensagem("erro", MSG_FALHA_ACAO)


def _consumir_intencao(codigos: set[str]) -> None:
    """Intenção da S01 (`{acao: perguntar, servico}`): conversa nova com o assunto marcado."""
    intencao = st.session_state.get(sessao.CHAVE_INTENCAO)
    if not intencao or intencao.get("acao") != "perguntar":
        return
    st.session_state.pop(sessao.CHAVE_INTENCAO)
    _nova_conversa()
    if intencao.get("servico") in codigos:
        st.session_state[TAGS] = [intencao["servico"]]


# ------------------------------------------------------------------ dados
def _catalogo() -> list[Servico]:
    try:
        return sessao.catalogo_servicos()
    except ErroApi as erro:
        if mostrar_erro("Não conseguimos carregar os assuntos.", erro, chave="chat_catalogo_tentar"):
            st.rerun()
        return []


def _conversa_da_url() -> Conversa | str | None:
    """Conversa aberta: a de `?conversa=` (relida da API ao trocar). "404" quando não existe."""
    pedido = st.query_params.get(PARAMETRO_CONVERSA)
    atual: Conversa | None = st.session_state.get(CONVERSA)
    if not pedido:
        if atual:
            _esquecer_conversa()
        return None
    try:
        pedido = str(uuid.UUID(pedido))
    except ValueError:
        st.query_params.pop(PARAMETRO_CONVERSA, None)
        _esquecer_conversa()
        return None
    if atual and atual["id"] == pedido:
        return atual
    try:
        with st.spinner("Carregando a conversa..."):
            conversa = sessao.cliente().conversas_obter(pedido)
    except ErroApi as erro:
        _esquecer_conversa()
        if erro.status == 404:  # de outra pessoa, excluída ou inexistente: sai da URL
            st.query_params.pop(PARAMETRO_CONVERSA, None)
            return "404"
        raise
    _esquecer_conversa()
    st.session_state[CONVERSA] = conversa
    st.session_state[TAGS] = limitar_tags(conversa.get("tags"))[0]
    return conversa


def _mensagens(conversa: Conversa) -> list[Mensagem]:
    guardadas = st.session_state.get(MENSAGENS)
    if guardadas and guardadas["conversa_id"] == conversa["id"]:
        return guardadas["itens"]
    with st.spinner("Carregando a conversa..."):
        pagina = sessao.cliente().mensagens_listar(conversa["id"])
    st.session_state[MENSAGENS] = {"conversa_id": conversa["id"], "itens": pagina["itens"]}
    return pagina["itens"]


def _extras(mensagem_id: str) -> dict[str, Any] | None:
    return st.session_state.get(EXTRAS, {}).get(mensagem_id)


# ------------------------------------------------------------------ barra lateral (S08, S12)
def _lista(arquivadas: bool) -> dict[str, Any]:
    guardada = st.session_state.setdefault(LISTA, {})
    chave = "arquivadas" if arquivadas else "ativas"
    if chave not in guardada:
        limite = POR_PAGINA_ARQUIVADAS if arquivadas else st.session_state.get(LISTA_LIMITE, POR_PAGINA_LISTA)
        guardada[chave] = sessao.cliente().conversas_listar(arquivadas=arquivadas, por_pagina=limite)
    return guardada[chave]


def _ver_mais() -> None:
    st.session_state[LISTA_LIMITE] = st.session_state.get(LISTA_LIMITE, POR_PAGINA_LISTA) + POR_PAGINA_LISTA
    _invalidar_lista()


def _botoes_conversas(conversas: list[Conversa], rotulos: dict[str, str], aberta: str | None) -> None:
    for conversa in conversas:
        icone = ":material/push_pin:" if conversa["fixada"] else ":material/chat_bubble:"
        argumentos: dict[str, Any] = {
            "key": f"chat_abrir_{conversa['id']}",
            "icon": icone,
            "width": "stretch",
            "on_click": _abrir_conversa,
            "args": (conversa,),
        }
        if conversa["id"] == aberta:  # a aberta vai destacada (CSS) e não reabre
            with st.container(key="sx_conversa_atual"):
                st.button(rotulos[conversa["id"]], **argumentos)
        else:
            st.button(rotulos[conversa["id"]], **argumentos)


def _desarquivar(conversa: Conversa) -> None:
    try:
        sessao.cliente().conversas_atualizar(conversa["id"], {"arquivada": False})
    except ErroApi:
        sessao.definir_mensagem("erro", MSG_FALHA_ACAO)
        return
    _invalidar_lista()
    sessao.definir_mensagem("sucesso", "Conversa desarquivada.")


def _historico(aberta: str | None) -> None:
    """Seção "Suas conversas" do menu lateral, entre o menu e a conta (S08, S12)."""
    with st.sidebar, st.container(key="sx_historico"):
        st.markdown("**Suas conversas**")
        try:
            ativas = _lista(False)
            arquivadas = _lista(True)
        except ErroApi:
            st.markdown("Não conseguimos carregar suas conversas.")
            if st.button("Tentar de novo", key="chat_lista_tentar", icon=":material/refresh:"):
                _invalidar_lista()
                st.rerun()
            return
        todas = [*ativas["itens"], *arquivadas["itens"]]
        rotulos = dict(
            zip(
                [c["id"] for c in todas],
                rotulos_unicos([escapar_markdown(c["titulo"]) for c in todas]),
                strict=True,
            )
        )
        with st.expander("Conversas recentes", expanded=True):
            if not ativas["itens"]:
                st.markdown(HISTORICO_VAZIO)
            fixadas, recentes = ordenar_conversas(ativas["itens"])
            if fixadas:
                st.markdown("Fixadas")
                _botoes_conversas(fixadas, rotulos, aberta)
            if fixadas and recentes:
                st.markdown("Recentes")
            _botoes_conversas(recentes, rotulos, aberta)
            if ativas["total"] > len(ativas["itens"]):
                st.button("Ver mais conversas", key="chat_ver_mais", on_click=_ver_mais)
        with st.expander(f"Conversas arquivadas ({arquivadas['total']})"):
            if not arquivadas["itens"]:
                st.markdown(ARQUIVADAS_VAZIO)
            for conversa in arquivadas["itens"]:
                st.button(
                    f"Desarquivar {rotulos[conversa['id']]}",
                    key=f"chat_desarquivar_{conversa['id']}",
                    icon=":material/unarchive:",
                    width="stretch",
                    on_click=_desarquivar,
                    args=(conversa,),
                )


# ------------------------------------------------------------------ opções da conversa (S12)
def _atualizar(conversa: Conversa, mudancas: dict[str, Any], sucesso: str, fechar: bool = False) -> None:
    try:
        atualizada = sessao.cliente().conversas_atualizar(conversa["id"], mudancas)
    except ErroApi as erro:
        sessao.definir_mensagem("erro", MSG_NAO_ENCONTRADA if erro.status == 404 else MSG_FALHA_ACAO)
    else:
        sessao.definir_mensagem("sucesso", sucesso)
        if fechar:
            _nova_conversa()
        else:
            st.session_state[CONVERSA] = atualizada
    _invalidar_lista()
    st.rerun()


def _opcoes(conversa: Conversa) -> None:
    """Um único "Opções desta conversa" (AC-11), só para a conversa aberta."""
    with st.popover("Opções desta conversa", icon=":material/more_horiz:"):
        chave_nome = f"chat_nome_{conversa['id']}"
        st.session_state.setdefault(chave_nome, conversa["titulo"])
        nome = st.text_input("Nome da conversa", max_chars=120, key=chave_nome)
        if st.button("Salvar nome", key="chat_salvar_nome"):
            if nome.strip():
                _atualizar(conversa, {"titulo": nome.strip()}, "Conversa renomeada.")
            else:
                st.error("Escreva um nome para a conversa.", icon=":material/error:")
        st.divider()
        if conversa["fixada"]:
            if st.button("Desafixar", key="chat_fixar", icon=":material/push_pin:"):
                _atualizar(conversa, {"fixada": False}, "Conversa desafixada.")
        elif st.button("Fixar no topo", key="chat_fixar", icon=":material/push_pin:"):
            _atualizar(conversa, {"fixada": True}, "Conversa fixada no topo.")
        if conversa["arquivada"]:
            if st.button("Desarquivar", key="chat_arquivar", icon=":material/unarchive:"):
                _atualizar(conversa, {"arquivada": False}, "Conversa desarquivada.")
        elif st.button("Arquivar", key="chat_arquivar", icon=":material/archive:"):
            msg = "Conversa arquivada. Ela está em 'Conversas arquivadas'."
            _atualizar(conversa, {"arquivada": True}, msg, fechar=True)
        if st.button("Excluir...", key="chat_excluir_abrir", icon=":material/delete:"):
            st.session_state[EXCLUIR] = True


@st.dialog("Excluir esta conversa?")
def _dialogo_excluir(conversa: Conversa) -> None:
    """D8: "Cancelar" vem antes de "Excluir conversa" no DOM; Esc fecha sem fazer nada."""
    st.write(
        f"“{escapar_markdown(conversa['titulo'])}” e todas as mensagens serão apagadas. Não dá para desfazer."
    )
    with st.container(horizontal=True):
        if st.button("Cancelar", key="chat_excluir_cancelar"):
            st.rerun()
        if st.button("Excluir conversa", key="chat_excluir_confirmar", type="primary"):
            try:
                with st.spinner("Excluindo..."):
                    sessao.cliente().conversas_excluir(conversa["id"])
            except ErroApi as erro:
                if erro.status == 404:
                    _nova_conversa()
                sessao.definir_mensagem("erro", MSG_NAO_ENCONTRADA if erro.status == 404 else MSG_FALHA_ACAO)
            else:
                _nova_conversa()
                sessao.definir_mensagem("sucesso", "Conversa excluída.")
            _invalidar_lista()
            st.rerun()


# ------------------------------------------------------------------ mensagens (S09, S11)
def _bolha_usuario(texto: str, posicao: int) -> None:
    with st.container(key=f"sx_msg_usuario_{posicao}"), st.chat_message("user"):
        st.markdown(VOCE_DISSE)
        st.markdown(texto_seguro(texto))


def _fontes(mensagem: Mensagem, com_trecho: bool) -> None:
    citacoes = mensagem.get("citacoes") or []
    if not citacoes:
        return
    st.markdown("**Fontes**")
    for citacao in sorted(citacoes, key=lambda c: c.get("indice") or 0):
        st.markdown(linha_citacao(citacao))
        if citacao.get("revogado"):
            st.badge(REVOGADA, icon=":material/history:", color="orange")
        if com_trecho:
            with st.expander(f"Ver trecho da fonte {int(citacao.get('indice') or 0)}"):
                st.text(citacao.get("trecho") or "")


def _abrir_solicitacao(conversa: Conversa, mensagens: list[Mensagem], extras: dict[str, Any] | None) -> None:
    preencher_nova_pelo_chat(servico_da_conversa(extras, _tags()), ultima_pergunta(mensagens), conversa["id"])
    st.switch_page(PAGINA_NOVA)


def _botao_solicitacao(conversa: Conversa, mensagens: list[Mensagem], extras: dict[str, Any] | None) -> None:
    if st.button(
        ROTULO_ABRIR_SOLICITACAO, key="chat_abrir_solicitacao", type="primary", icon=":material/add_circle:"
    ):
        _abrir_solicitacao(conversa, mensagens, extras)


def _enviar_feedback(conversa: Conversa, mensagem: Mensagem, feedback: dict[str, Any]) -> None:
    try:
        sessao.cliente().mensagens_registrar_feedback(conversa["id"], mensagem["id"], feedback)  # type: ignore[arg-type]
    except ErroApi:
        sessao.definir_mensagem("erro", MSG_FALHA_ACAO)
    else:
        mensagem["feedback"] = feedback  # type: ignore[typeddict-item]
        for chave in (FEEDBACK_ABERTO, "chat_motivo", "chat_comentario"):  # comentário não fica na sessão
            st.session_state.pop(chave, None)
        sessao.definir_mensagem("sucesso", MSG_OBRIGADO)
    st.rerun()


def _avaliacao(conversa: Conversa, mensagem: Mensagem) -> None:
    """👍/👎 (RF26, AC-04): dois botões com nome; "Não ajudou" abre o motivo e o comentário."""
    feedback = mensagem.get("feedback") or {}
    if feedback:
        ajudou = feedback.get("avaliacao") == "positivo"
        st.caption("Sua avaliação: ajudou." if ajudou else "Sua avaliação: não ajudou.")
    st.markdown("Esta resposta ajudou?")
    with st.container(horizontal=True, key="sx_chat_avaliacao"):
        if st.button("Sim, ajudou", key="chat_ajudou", icon=":material/thumb_up:"):
            _enviar_feedback(conversa, mensagem, {"avaliacao": "positivo"})
        if st.button("Não ajudou", key="chat_nao_ajudou", icon=":material/thumb_down:"):
            st.session_state[FEEDBACK_ABERTO] = mensagem["id"]
    if st.session_state.get(FEEDBACK_ABERTO) != mensagem["id"]:
        return
    motivo = st.selectbox("O que faltou?", list(MOTIVOS), format_func=MOTIVOS.__getitem__, key="chat_motivo")
    comentario = st.text_area("Comentário (opcional)", max_chars=500, key="chat_comentario")
    if st.button("Enviar avaliação", key="chat_enviar_avaliacao"):
        corpo = {"avaliacao": "negativo", "motivo": motivo, "comentario": comentario.strip() or None}
        _enviar_feedback(conversa, mensagem, corpo)


def _bolha_assistente(
    mensagem: Mensagem, posicao: int, conversa: Conversa, mensagens: list[Mensagem], ultima: bool
) -> None:
    extras = _extras(mensagem["id"])
    bloqueada = bool((extras or {}).get("bloqueada_por_guardrail"))
    sem_evidencia = mensagem.get("teve_evidencia") is False and not bloqueada
    oferta = oferece_solicitacao(mensagem, extras)
    with st.container(key=f"sx_msg_assistente_{posicao}"), st.chat_message("assistant"):
        st.markdown(ASSISTENTE_RESPONDEU)
        texto = mensagem.get("conteudo") or (TEXTO_SEM_EVIDENCIA if sem_evidencia else "")
        st.markdown(texto_seguro(texto))
        if not bloqueada and not sem_evidencia:
            _fontes(mensagem, com_trecho=ultima)
        if sem_evidencia:
            st.badge(SEM_FONTE, icon=":material/info:", color="blue")
        if not ultima:
            return
        if sem_evidencia and oferta:  # S11: a oferta vem logo depois da etiqueta
            _botao_solicitacao(conversa, mensagens, extras)
        with st.popover("Copiar", icon=":material/content_copy:"):
            st.code(texto, language=None, wrap_lines=True)
        _avaliacao(conversa, mensagem)
        if oferta and not sem_evidencia:
            _botao_solicitacao(conversa, mensagens, extras)


def _conversa(conversa: Conversa, mensagens: list[Mensagem], tem_falha: bool) -> None:
    respostas = [i for i, m in enumerate(mensagens) if m["papel"] == "assistente"]
    ultima = respostas[-1] if respostas and not tem_falha else -1
    for posicao, mensagem in enumerate(mensagens):
        if mensagem["papel"] == "usuario":
            _bolha_usuario(mensagem["conteudo"], posicao)
        else:
            _bolha_assistente(mensagem, posicao, conversa, mensagens, posicao == ultima)


def _vazio(catalogo: list[Servico]) -> None:
    """Conversa vazia do protótipo: "Como posso ajudar?" e as perguntas de exemplo do catálogo."""
    with st.container(key="sx_chat_vazio"):
        st.header(TITULO_VAZIO, divider=False)
        st.write(SUBTITULO_VAZIO)
        for indice, pergunta in enumerate(sugestoes(catalogo, _tags())):
            st.button(
                escapar_markdown(pergunta),
                key=f"chat_exemplo_{indice}",
                on_click=_perguntar,
                args=(pergunta,),
            )


# ------------------------------------------------------------------ envio (S09)
def _guardar_falha(pergunta: str, coletor: ColetorResposta, erro: ErroApi | None) -> None:
    if erro is None:  # evento `erro` no meio do fluxo, ou fluxo que acabou sem `fim`
        erro = ErroApi.de_problema(int((coletor.problema or {}).get("status") or 0), coletor.problema)
    if coletor.texto:
        mensagem = MSG_INTERROMPIDA
    elif erro.status == 404:
        mensagem = MSG_NAO_ENCONTRADA
    elif erro.tecnico or erro.tipo_curto == "servico-indisponivel":
        mensagem = MSG_INDISPONIVEL
    else:
        mensagem = escapar_markdown(erro.mensagem_amigavel)
    st.session_state[FALHA] = {
        "pergunta": pergunta,
        "parcial": coletor.texto,
        "mensagem": mensagem,
        "codigo": erro.codigo_suporte if (erro.tecnico or coletor.texto) else "",
        "nao_encontrada": erro.status == 404 and not coletor.texto,
    }
    st.rerun()


def _criar_conversa() -> Conversa:
    conversa = sessao.cliente().conversas_criar(tags=_tags())
    st.session_state[CONVERSA] = conversa
    st.session_state[MENSAGENS] = {"conversa_id": conversa["id"], "itens": []}
    st.query_params[PARAMETRO_CONVERSA] = conversa["id"]
    _invalidar_lista()
    return conversa


def _responder(pergunta: str, conversa: Conversa | None, posicao: int) -> None:
    """Envia a pergunta e mostra a resposta chegando aos poucos ("Pensando…" até o 1º pedaço)."""
    _bolha_usuario(pergunta, posicao)
    coletor = ColetorResposta()
    entrada: MensagemEntrada = {"texto": pergunta, "tags": _tags()}
    with st.container(key=f"sx_msg_assistente_{posicao + 1}"), st.chat_message("assistant"):
        st.markdown(ASSISTENTE_RESPONDEU)
        try:
            if conversa is None:
                with st.spinner(PENSANDO):
                    conversa = _criar_conversa()
            fluxo = coletor.fluxo(sessao.cliente().mensagens_enviar(conversa["id"], entrada))
            if _prefs().resposta_completa:  # S20: a resposta aparece inteira, de uma vez (AC-12)
                with st.spinner(PENSANDO):
                    texto = "".join(fluxo)
                st.markdown(texto)
            else:
                with st.spinner(PENSANDO):
                    primeiro = next(fluxo, None)
                if primeiro is not None:
                    st.write_stream(itertools.chain([primeiro], fluxo))
        except ErroApi as erro:
            _guardar_falha(pergunta, coletor, erro)
    if not coletor.completa:
        _guardar_falha(pergunta, coletor, None)
    if coletor.mensagem_id:
        st.session_state.setdefault(EXTRAS, {})[coletor.mensagem_id] = coletor.extras()
    st.session_state.pop(MENSAGENS, None)  # relê o histórico (com os ids da API)
    st.session_state.pop(FEEDBACK_ABERTO, None)
    _invalidar_lista()
    if conversa is not None and conversa.get("titulo") in (None, "", "Nova conversa"):
        st.session_state.pop(CONVERSA, None)  # relê o título que a API gerou da 1ª pergunta
    st.rerun()


def _falha(conversa: Conversa | None, mensagens: list[Mensagem], posicao: int) -> None:
    """Pergunta que não teve resposta completa: texto parcial, causa e o que fazer (S09)."""
    falha = st.session_state[FALHA]
    _bolha_usuario(falha["pergunta"], posicao)
    if falha["parcial"]:
        with st.container(key=f"sx_msg_assistente_{posicao + 1}"), st.chat_message("assistant"):
            st.markdown(ASSISTENTE_RESPONDEU)
            st.markdown(texto_seguro(falha["parcial"]))
    st.error(falha["mensagem"], icon=":material/error:")
    if falha["codigo"]:
        st.caption(f"Código para suporte: {falha['codigo']}. Informe este código em Ajuda.")
    if falha["nao_encontrada"]:
        return  # "Nova conversa" fica no topo do painel
    with st.container(horizontal=True):
        st.button(
            "Tentar de novo",
            key="chat_falha_tentar",
            icon=":material/refresh:",
            on_click=_perguntar,
            args=(falha["pergunta"],),
        )
        if conversa is not None and st.button(
            ROTULO_ABRIR_SOLICITACAO,
            key="chat_abrir_solicitacao",
            type="primary",
            icon=":material/add_circle:",
        ):
            preencher_nova_pelo_chat(servico_da_conversa(None, _tags()), falha["pergunta"], conversa["id"])
            st.switch_page(PAGINA_NOVA)


# ------------------------------------------------------------------ página
catalogo = _catalogo()
codigos = {s["codigo"] for s in catalogo}
if catalogo:
    _consumir_intencao(codigos)

nao_encontrada = False
try:
    lida = _conversa_da_url()
except ErroApi as erro_conversa:
    lida = None
    if mostrar_erro("Não conseguimos carregar esta conversa.", erro_conversa, chave="chat_conversa_tentar"):
        st.rerun()
if lida == "404":
    nao_encontrada, lida = True, None
conversa_aberta: Conversa | None = lida if isinstance(lida, dict) else None
if conversa_aberta:
    # Genérico: o título da conversa pode ter dado pessoal e iria para o histórico do navegador.
    st.set_page_config(page_title=f"Conversa — Assistente virtual — {NOME_SITE}")

_historico(conversa_aberta["id"] if conversa_aberta else None)

nomes = {s["codigo"]: s["tag"] for s in catalogo}
with painel("assistente"):
    st.title(titulo_painel([escapar_markdown(nomes.get(t, t)) for t in _tags()]))
    if conversa_aberta:
        st.caption(f"Conversa: {escapar_markdown(conversa_aberta['titulo'])}")
    with st.container(horizontal=True, key="sx_chat_acoes"):
        st.button("Nova conversa", key="chat_nova", icon=":material/add:", on_click=_nova_conversa)
        if conversa_aberta:
            _opcoes(conversa_aberta)
    if nao_encontrada:
        st.error(MSG_NAO_ENCONTRADA, icon=":material/error:")
    if st.session_state.get(TAGS_AVISO):
        st.warning(MSG_LIMITE_TAGS, icon=":material/warning:")
    if catalogo:
        st.pills(
            ROTULO_TAGS,
            [s["codigo"] for s in catalogo],
            selection_mode="multi",
            format_func=lambda c: escapar_markdown(nomes.get(c, c)),
            key=TAGS,
            on_change=_ao_mudar_tags,
        )
        st.caption(AJUDA_TAGS)

    with st.container(key="sx_chat"):
        historico: list[Mensagem] = []
        carregou = True
        if conversa_aberta:
            try:
                historico = _mensagens(conversa_aberta)
            except ErroApi as erro_mensagens:
                carregou = False
                if mostrar_erro(
                    "Não conseguimos carregar esta conversa.", erro_mensagens, chave="chat_msgs_tentar"
                ):
                    st.session_state.pop(MENSAGENS, None)
                    st.rerun()
        pendente = st.session_state.pop(PENDENTE, None)
        if carregou:
            _conversa(conversa_aberta, historico, bool(st.session_state.get(FALHA)) or bool(pendente))  # type: ignore[arg-type]
        if pendente and carregou:
            _responder(pendente[:MAX_PERGUNTA], conversa_aberta, len(historico))
        elif st.session_state.get(FALHA):
            _falha(conversa_aberta, historico, len(historico))
        elif carregou and not historico:
            _vazio(catalogo)

    st.caption(AVISO_FIXO)
    # S10 (#72): áudio e anexos entram neste campo (`accept_file`, `accept_audio`); ainda não há botão.
    with st.container(key="sx_chat_compor"):
        st.chat_input(CAMPO, key=ENTRADA, max_chars=MAX_PERGUNTA, on_submit=_ao_enviar)

if st.session_state.pop(EXCLUIR, None) and conversa_aberta:
    _dialogo_excluir(conversa_aberta)
