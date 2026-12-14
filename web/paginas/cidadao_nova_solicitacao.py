"""S13–S14 Nova solicitação (RF01, RF02, RN02, RN05). Permissão `solicitacao:propria`.

Etapas da mesma página (`nova_etapa`): formulário → "Confira seu pedido" → S14 (protocolo).
Sem `st.form`, porque os campos mudam com o serviço. A `Idempotency-Key` é criada quando o formulário
abre e repetida em cada tentativa com o mesmo corpo; corpo diferente (a pessoa voltou e editou) ganha
chave nova, para a API não responder 409. Os textos digitados ficam como rascunho (AC-17).

Aberta pelo atalho "Abrir solicitação formal" do chat (#66): serviço da conversa e última pergunta
já preenchidos (`preencher_nova_pelo_chat`), aviso para conferir e `conversa_id` no corpo.

Visual do protótipo aprovado (#124): título e a frase "A resposta individual depende de revisão
humana.", formulário num painel e o botão principal na largura toda. Seções e microtextos dos
wireframes S13–S14. Serviços só com `aceita_solicitacao_formal`. Dado da API vai escapado.
"""

import uuid
from typing import Any

import streamlit as st
from cliente_api import ErroApi, Servico, SolicitacaoDetalhe
from componentes import sessao
from componentes.documentos import anexos_enviados, campo_documentos
from componentes.entrada import FRASE_OBRIGATORIOS, Aviso, aviso, mostrar_aviso, resumo
from componentes.formulario import rotulo_campo
from componentes.layout import mostrar_erro
from componentes.pedido import (
    NOVA_AVISO,
    NOVA_CHAVE,
    NOVA_CONVERSA,
    NOVA_CRIADA,
    NOVA_DESCRICAO,
    NOVA_ERROS,
    NOVA_ETAPA,
    NOVA_ORIGEM,
    NOVA_PREFIXO_CAMPO,
    NOVA_SERVICO,
    NOVA_SERVICO_CHAT,
    PREFIXO_NOVA,
    aviso_do_erro,
    campo_servico,
    esquecer_atalho_se_entrou_sem_ele,
    reiniciar_nova_solicitacao,
    texto_do_erro,
    valor_legivel,
)
from componentes.portal import destaque, painel
from componentes.solicitacoes import (
    DESCRICAO_MAXIMA,
    documentos_faltando,
    erro_descricao,
    erros_por_campo,
    frase_documentos_faltando,
    montar_solicitacao,
    tamanho_legivel,
    url_publicavel,
)
from componentes.texto import escapar_markdown

PAGINA_LISTA = "paginas/cidadao_solicitacoes.py"
PAGINA_NOVA = "paginas/cidadao_nova_solicitacao.py"
PAGINA_ASSISTENTE = "paginas/cidadao_assistente.py"
PREFIXO = PREFIXO_NOVA
ETAPA = NOVA_ETAPA
ERROS = NOVA_ERROS
AVISO = NOVA_AVISO
CHAVE = NOVA_CHAVE
ORIGEM = NOVA_ORIGEM
CRIADA = NOVA_CRIADA
CAMPO_SERVICO = NOVA_SERVICO
CAMPO_DESCRICAO = NOVA_DESCRICAO
PREFIXO_CAMPO = NOVA_PREFIXO_CAMPO
CONVERSA = NOVA_CONVERSA
SERVICO_CHAT = NOVA_SERVICO_CHAT

SUBTITULO = "Para pedidos que precisam de análise da equipe. Você recebe um número de protocolo."
FRASE_PROTOTIPO = "A resposta individual depende de revisão humana."
ROTULOS = {"servico": "Qual serviço?", "descricao": "Descrição"}
AJUDA_DESCRICAO = "pelo menos 20 caracteres; não escreva senhas"
ROTULO_DOCUMENTOS = (
    "Documentos (opcional): escolha os arquivos no botão abaixo. Até 10 arquivos de até 4 MB cada."
)
MSG_SEM_SERVICO = "No momento, nenhum serviço aceita pedido formal por aqui."
MSG_VINDO_DO_CHAT = "Trouxemos o assunto e sua última pergunta da conversa. Confira antes de enviar."
MSG_ASSUNTO_SEM_PEDIDO = "Este assunto não tem pedido formal por aqui."
MSG_ESCOLHA_SERVICO = "Escolha um serviço."
MSG_ENVIO = "Registrando sua solicitação..."
PROXIMOS_PASSOS = (
    "1. A equipe analisa seu pedido.\n"
    '2. Se faltar alguma informação, avisamos por e-mail e em "Notificações".\n'
    '3. A resposta aparece em "Minhas solicitações" depois de aprovada por uma pessoa da equipe.'
)


# ------------------------------------------------------------------ estado
def _ir_para(etapa: str) -> None:
    st.session_state[ETAPA] = etapa
    st.session_state.pop(AVISO, None)


def _limpar_formulario() -> None:
    """Depois do 201: formulário vazio (os documentos já estão no pedido); nova chave só no próximo."""
    reiniciar_nova_solicitacao(excluir_documentos=False)


def _campos_digitados(servico: Servico) -> dict[str, Any]:
    return {
        c["nome"]: sessao.rascunho(PREFIXO_CAMPO + c["nome"])
        for c in servico.get("campos_obrigatorios") or []
    }


def _corpo(servico: Servico) -> dict[str, Any]:
    return montar_solicitacao(
        servico["codigo"],
        sessao.rascunho(CAMPO_DESCRICAO) or "",
        _campos_digitados(servico),
        [a["id"] for a in anexos_enviados(PREFIXO)],
        st.session_state.get(ORIGEM),
        st.session_state.get(CONVERSA),  # só quando veio do atalho do chat (#66)
    )


# ------------------------------------------------------------------ S13 formulário
def _rotulos_e_ordem(servico: Servico) -> tuple[dict[str, str], tuple[str, ...]]:
    """Rótulos e ordem do resumo de erros: serviço, descrição e os campos do serviço (`campos.<nome>`)."""
    campos = {
        f"campos.{c['nome']}": escapar_markdown(c["rotulo"]) for c in servico.get("campos_obrigatorios") or []
    }
    return {**ROTULOS, **campos}, ("servico", "descricao", *campos)


def _validar() -> None:
    erros = {}
    if st.session_state.get(CAMPO_SERVICO) is None:  # assunto do chat sem pedido formal: a pessoa escolhe
        erros["servico"] = MSG_ESCOLHA_SERVICO
    erro = erro_descricao(st.session_state.get(CAMPO_DESCRICAO))
    if erro:
        erros["descricao"] = erro
    st.session_state[ERROS] = erros
    if not erros:
        _ir_para("revisao")


def _formulario(formais: list[Servico]) -> None:
    st.session_state.setdefault(CHAVE, str(uuid.uuid4()))  # criada quando o formulário abre
    erros: dict[str, str] = st.session_state.get(ERROS, {})
    por_codigo = {s["codigo"]: s for s in formais}
    with painel("nova"):
        resumo(erros, *_rotulos_e_ordem(por_codigo.get(sessao.rascunho(CAMPO_SERVICO), formais[0])))
        mostrar_aviso(st.session_state.get(AVISO))
        st.write(FRASE_OBRIGATORIOS)

        st.header("1. Serviço")
        sessao.restaurar_rascunho(CAMPO_SERVICO)
        sem_escolha = st.session_state.get(SERVICO_CHAT) not in (None, *por_codigo)
        opcoes_extra: dict[str, Any] = {}
        if st.session_state.get(CAMPO_SERVICO) not in por_codigo:
            if sem_escolha:  # o assunto da conversa não tem pedido formal: nenhum serviço pré-escolhido
                st.session_state.pop(CAMPO_SERVICO, None)
                opcoes_extra = {"index": None, "placeholder": "Escolha o serviço"}
            else:
                st.session_state[CAMPO_SERVICO] = formais[0]["codigo"]
        codigo = st.selectbox(
            rotulo_campo(ROTULOS["servico"], erro=erros.get("servico")),
            list(por_codigo),
            format_func=lambda c: por_codigo[c]["nome"],
            key=CAMPO_SERVICO,
            **opcoes_extra,
        )
        sessao.guardar_rascunho(CAMPO_SERVICO, codigo)
        if erros.get("servico"):
            st.caption(f":material/error: Erro: {erros['servico']}")
        servico: Servico = por_codigo[codigo] if codigo else {}  # type: ignore[typeddict-item]
        if servico:
            st.caption(escapar_markdown(servico["tipo_atendimento"]))

        st.header("2. Descreva seu pedido")
        sessao.restaurar_rascunho(CAMPO_DESCRICAO)
        descricao = st.text_area(
            rotulo_campo(ROTULOS["descricao"], erro=erros.get("descricao"), ajuda=AJUDA_DESCRICAO),
            max_chars=DESCRICAO_MAXIMA,
            key=CAMPO_DESCRICAO,
        )
        sessao.guardar_rascunho(CAMPO_DESCRICAO, descricao)
        if erros.get("descricao"):
            st.caption(f":material/error: Erro: {erros['descricao']}")

        campos = servico.get("campos_obrigatorios") or []
        if campos:
            st.header("3. Informações do serviço")
            for campo in campos:
                campo_servico(campo, PREFIXO_CAMPO + campo["nome"], erros.get(f"campos.{campo['nome']}"))

        st.header(f"{4 if campos else 3}. Documentos")
        obrigatorios = servico.get("anexos_obrigatorios") or []
        if obrigatorios:
            st.markdown("Obrigatórios para este serviço:")
            st.markdown("\n".join(f"- :material/description: {escapar_markdown(n)}" for n in obrigatorios))
        campo_documentos(PREFIXO, ROTULO_DOCUMENTOS)

        st.button("Revisar pedido", key="nova_revisar", type="primary", width="stretch", on_click=_validar)


# ------------------------------------------------------------------ S13 revisão e envio
def _enviar(servico: Servico) -> None:
    corpo = _corpo(servico)
    try:
        with st.spinner(MSG_ENVIO):
            criada = sessao.cliente().solicitacoes_criar(corpo, sessao.chave_idempotencia(PREFIXO, corpo))  # type: ignore[arg-type]
    except ErroApi as erro:
        _tratar_falha(erro, servico)
        return
    _limpar_formulario()
    st.session_state[CRIADA] = criada
    st.rerun()


def _tratar_falha(erro: ErroApi, servico: Servico) -> None:
    """422 volta ao formulário com o erro no campo; os outros erros ficam no topo da revisão."""
    novo: Aviso
    if erro.status == 422:
        nomes = [c["nome"] for c in servico.get("campos_obrigatorios") or []]
        erros = erros_por_campo(erro.erros, nomes)
        if erros:
            _ir_para("formulario")
            st.session_state[ERROS] = erros
            st.rerun()
        novo = aviso("erro", texto_do_erro(erro))
    elif erro.tipo_curto == "em-andamento":
        novo = aviso("info", texto_do_erro(erro))
    else:
        novo = aviso_do_erro(erro)
    st.session_state[AVISO] = novo
    st.rerun()


def _revisao(servico: Servico) -> None:
    anexos = anexos_enviados(PREFIXO)
    with painel("revisao"):
        st.header("Confira seu pedido")
        mostrar_aviso(st.session_state.get(AVISO))
        st.markdown(f"**Serviço:** {escapar_markdown(servico['nome'])}")
        st.markdown("**Descrição:**")
        st.text(sessao.rascunho(CAMPO_DESCRICAO) or "")
        for campo in servico.get("campos_obrigatorios") or []:
            valor = sessao.rascunho(PREFIXO_CAMPO + campo["nome"])
            if valor not in (None, ""):
                st.markdown(f"**{escapar_markdown(campo['rotulo'])}:** {valor_legivel(valor)}")
        if anexos:
            nomes = ", ".join(
                f"{escapar_markdown(a['nome_arquivo'])} ({tamanho_legivel(a['tamanho_bytes'])})"
                for a in anexos
            )
            st.markdown(f"**Documentos:** {nomes}")
        else:
            st.markdown("**Documentos:** nenhum")
        falta = frase_documentos_faltando(
            documentos_faltando(servico.get("anexos_obrigatorios") or [], len(anexos))
        )
        if falta:
            st.warning(falta, icon=":material/warning:")
        with st.container(horizontal=True):
            if st.button("Voltar e editar", key="nova_voltar", icon=":material/edit:"):
                _ir_para("formulario")
                st.rerun()
            if st.button("Enviar solicitação", key="nova_enviar", type="primary", icon=":material/send:"):
                _enviar(servico)


# ------------------------------------------------------------------ S14 protocolo criado
def _protocolo_criado(criada: SolicitacaoDetalhe) -> None:
    protocolo = criada["protocolo"]
    st.set_page_config(page_title=f"Solicitação registrada — {protocolo} — Assistente SEPLAG-MT")
    with destaque():
        st.title("Solicitação registrada")
    with painel("protocolo"):
        st.success("Recebemos seu pedido.", icon=":material/check_circle:")
        st.markdown("**Número do protocolo**")
        st.code(protocolo, language=None)
        st.markdown(
            f"Anote o número: {escapar_markdown(protocolo)}. Ele também está em 'Minhas solicitações'."
        )
        email = (sessao.usuario() or {}).get("email_mascarado")
        if email:
            st.markdown(f"Enviamos uma confirmação para {escapar_markdown(email)}.")
        st.header("O que acontece agora")
        st.markdown(PROXIMOS_PASSOS)
        with st.container(horizontal=True):
            if st.button("Ver minha solicitação", key="nova_ver", type="primary"):
                st.session_state.pop(CRIADA, None)
                st.switch_page(PAGINA_LISTA, query_params={"protocolo": protocolo})
            st.page_link(PAGINA_ASSISTENTE, label="Voltar ao assistente", icon=":material/chat:")
            if st.button(
                "Abrir outra solicitação", key="nova_outra", type="tertiary", icon=":material/add_circle:"
            ):
                st.session_state.pop(CRIADA, None)
                st.rerun()


def _canais(servicos: list[Servico]) -> list[str]:
    """Canais oficiais com link `https` seguro, em itens de lista Markdown (nome escapado)."""
    return [
        f"- [{escapar_markdown(c.get('nome', ''))} (abre em outra aba)]({c['url']})"
        for s in servicos
        for c in s.get("canais_oficiais") or []
        if url_publicavel(c.get("url"))
    ]


def _sem_servico_formal(catalogo: list[Servico]) -> None:
    with painel("nova"):
        st.info(MSG_SEM_SERVICO, icon=":material/info:")
        canais = _canais(catalogo)
        if canais:
            st.markdown("\n".join(canais))


def _vindo_do_chat(catalogo: list[Servico], formais: list[Servico]) -> None:
    """Aviso da S13 aberta pelo chat (wireframe S13) e, se o assunto não tem pedido formal, os canais."""
    st.info(MSG_VINDO_DO_CHAT, icon=":material/chat:")
    codigo = st.session_state.get(SERVICO_CHAT)
    if not codigo or any(s["codigo"] == codigo for s in formais):
        return
    canais = _canais([s for s in catalogo if s["codigo"] == codigo])
    texto = MSG_ASSUNTO_SEM_PEDIDO + (" Use um dos canais oficiais:" if canais else "")
    st.warning(texto, icon=":material/info:")
    if canais:
        st.markdown("\n".join(canais))


# ------------------------------------------------------------------ página
sessao.aplicar_limpeza()
esquecer_atalho_se_entrou_sem_ele(PAGINA_NOVA)
criada = st.session_state.get(CRIADA)
if criada:
    _protocolo_criado(criada)
else:
    with destaque():
        st.title("Nova solicitação")
        st.write(SUBTITULO)
        st.write(FRASE_PROTOTIPO)
    try:
        with st.spinner("Carregando serviços..."):
            catalogo = sessao.catalogo_servicos()
    except ErroApi as erro:
        if mostrar_erro("Não conseguimos carregar a lista de serviços.", erro, chave="nova_tentar"):
            st.rerun()
    else:
        formais = [s for s in catalogo if s["aceita_solicitacao_formal"]]
        origem = st.session_state.get(ORIGEM)
        if origem:
            st.info(
                f"Este pedido reabre o protocolo {escapar_markdown(origem)}, "
                "encerrado por falta de complementação.",
                icon=":material/history:",
            )
        if st.session_state.get(CONVERSA) and formais:
            _vindo_do_chat(catalogo, formais)
        if not formais:
            _sem_servico_formal(catalogo)
        elif st.session_state.get(ETAPA) == "revisao":
            servico_escolhido = next(
                (s for s in formais if s["codigo"] == sessao.rascunho(CAMPO_SERVICO)), formais[0]
            )
            _revisao(servico_escolhido)
        else:
            _formulario(formais)
