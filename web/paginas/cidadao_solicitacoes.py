"""S15–S17 Minhas solicitações (RF19, RF10, RF01, RN03). Permissão `solicitacao:propria`.

- Sem `?protocolo=`: S15, a lista. Bloco "Precisa da sua ação" (só com item; chamada própria
  filtrada por `aguardando_complementacao`) acima da tabela do protótipo (Protocolo, Serviço,
  Situação e "Consultar ‹protocolo›"), com o filtro `st.segmented_control` e a paginação.
- Com `?protocolo=` (D2): S16, o detalhe. A seção "Resposta" usa SÓ `SolicitacaoDetalhe.resposta`
  (campos públicos da versão aprovada); a "Linha do tempo" usa `linha_do_tempo`, que a API já
  entrega na situação pública (ADR-006). Cancelamento por `@st.dialog` e reabertura (RN03).
- Com `?protocolo=…&etapa=complementar`: S17, a complementação (só em `aguardando_complementacao`;
  se a situação mudou, abre a S16).

Esta tela nunca chama `/v1/revisao/*` e nunca mostra estado interno. Texto da API vai escapado ou
em `st.text`. Os parâmetros de acessibilidade da URL (S20) ficam: só `protocolo` e `etapa` mudam.
"""

import uuid
from typing import Any

import streamlit as st
from cliente_api import Anexo, ErroApi, Servico, SolicitacaoDetalhe, SolicitacaoResumo, protocolo_valido
from componentes import sessao
from componentes.documentos import anexos_enviados, campo_documentos, limpar_documentos
from componentes.entrada import aviso, erros_da_api, mostrar_aviso
from componentes.formulario import rotulo_campo
from componentes.layout import mostrar_erro
from componentes.pedido import (
    NOVA_ORIGEM,
    aviso_do_erro,
    campo_servico,
    catalogo_ou_vazio,
    nome_servico,
    reiniciar_nova_solicitacao,
    situacao_com_apoio,
    texto_do_erro,
    valor_legivel,
)
from componentes.portal import destaque, painel
from componentes.situacao import rotulo_situacao
from componentes.solicitacoes import (
    FILTROS,
    MSG_COMPLEMENTACAO_VAZIA,
    POR_PAGINA,
    SITUACOES_CANCELAVEIS,
    SITUACOES_EM_ANDAMENTO,
    TEXTO_MAXIMO,
    TODAS,
    campos_pendentes,
    data_br,
    data_hora_br,
    faixa_paginacao,
    montar_complementacao,
    nomes_unicos,
    rotulo_pendencia,
    situacoes_do_filtro,
    tamanho_legivel,
    total_paginas,
    url_publicavel,
)
from componentes.texto import escapar_markdown
from componentes.visual import mostrar_selo_situacao

PAGINA_NOVA = "paginas/cidadao_nova_solicitacao.py"
PAGINA_ASSISTENTE = "paginas/cidadao_assistente.py"
FILTRO = "lista_filtro"
PAGINA = "lista_pagina"
AVISO = "detalhe_aviso"
ARQUIVOS = "detalhe_arquivos"  # {anexo_id: bytes} buscados por "Baixar ‹nome›" no protocolo aberto
PREFIXO_C = "complementar"
C_PROTOCOLO = "complementar_protocolo"
C_ERROS = "complementar_erros"
C_TEXTO = "complementar_texto"
C_CAMPO = "complementar_campo_"
NOME_SITE = "Assistente SEPLAG-MT"

MSG_VAZIO = (
    "Você ainda não abriu nenhuma solicitação. Para pedidos formais, use 'Nova solicitação' ou "
    "pergunte ao assistente."
)
MSG_FILTRO_VAZIO = "Nenhuma solicitação nesta situação."
MSG_404 = "Não encontramos este protocolo na sua conta."
MSG_SEM_RESPOSTA = "A resposta aparece aqui quando a análise terminar."
MSG_409_COMPLEMENTAR = "Não é mais possível complementar este pedido."
MSG_409 = "Este pedido mudou de situação enquanto você trabalhava. Os dados foram atualizados."
FRASE_COMPLEMENTAR = "Preencha pelo menos um dos itens abaixo: mensagem, campo ou documento."
ROTULO_MENSAGEM = "Mensagem (opcional se você enviar um campo ou documento)"
ROTULO_DOCUMENTOS_C = "Documentos (opcional se você escrever a mensagem): até 10, até 4 MB cada"


# ------------------------------------------------------------------ navegação pela URL (D2)
def _abrir(protocolo: str, etapa: str | None = None) -> None:
    """Abre o detalhe (ou a etapa) sem tocar nos outros parâmetros da URL (preferências da S20)."""
    st.query_params["protocolo"] = protocolo
    if etapa:
        st.query_params["etapa"] = etapa
    elif "etapa" in st.query_params:
        del st.query_params["etapa"]


def _voltar_lista() -> None:
    for parametro in ("protocolo", "etapa"):
        if parametro in st.query_params:
            del st.query_params[parametro]


def _limpar_filtro() -> None:
    st.session_state[FILTRO] = TODAS
    st.session_state[PAGINA] = 1


def _voltar_pagina_1() -> None:
    st.session_state[PAGINA] = 1


def _mudar_pagina(delta: int) -> None:
    st.session_state[PAGINA] = max(1, st.session_state.get(PAGINA, 1) + delta)


# ------------------------------------------------------------------ S15 lista
def _bloco_acao(itens: list[SolicitacaoResumo], total: int, catalogo: dict[str, Servico]) -> None:
    """ "Precisa da sua ação" (antes da lista, por ser o mais urgente). O botão abre a S17 direto."""
    with painel("acao"):
        st.header(f"Precisa da sua ação ({total})")
        for item in itens:
            protocolo = item["protocolo"]
            with st.container(border=True):
                st.markdown(f"**{escapar_markdown(protocolo)} · {nome_servico(catalogo, item['servico'])}**")
                situacao_com_apoio(item["situacao"], item.get("prazo"))
                st.button(
                    f"Complementar {escapar_markdown(protocolo)}",
                    key=f"lista_complementar_{protocolo}",
                    type="primary",
                    on_click=_abrir,
                    args=(protocolo, "complementar"),
                )


def _tabela(itens: list[SolicitacaoResumo], catalogo: dict[str, Servico]) -> None:
    """Tabela do protótipo: uma linha por solicitação. O botão tem o protocolo no nome (nome único)."""
    with painel("tabela"):
        with st.container(horizontal=True, key="sx_tabela_cabecalho"):
            for coluna in ("Protocolo", "Serviço", "Situação"):
                st.markdown(f"**{coluna}**")
        for item in itens:
            protocolo = item["protocolo"]
            with st.container(horizontal=True, vertical_alignment="center", key=f"sx_linha_{protocolo}"):
                st.markdown(escapar_markdown(protocolo))
                st.markdown(nome_servico(catalogo, item["servico"]))
                mostrar_selo_situacao(item["situacao"])
                st.button(
                    f"Consultar {escapar_markdown(protocolo)}",
                    key=f"lista_consultar_{protocolo}",
                    on_click=_abrir,
                    args=(protocolo,),
                )


def _paginacao(pagina: int, total: int) -> None:
    st.caption(faixa_paginacao(pagina, total))  # vem antes dos botões (wireframes S15)
    paginas = total_paginas(total)
    if paginas > 1:
        with st.container(horizontal=True):
            st.button(
                "Anteriores",
                key="lista_anteriores",
                icon=":material/chevron_left:",
                disabled=pagina <= 1,
                on_click=_mudar_pagina,
                args=(-1,),
            )
            st.button(
                "Próximas",
                key="lista_proximas",
                icon=":material/chevron_right:",
                disabled=pagina >= paginas,
                on_click=_mudar_pagina,
                args=(1,),
            )


def _vazio() -> None:
    st.info(MSG_VAZIO, icon=":material/info:")
    with st.container(horizontal=True):
        if st.button("Nova solicitação", key="lista_nova", type="primary", icon=":material/add_circle:"):
            st.switch_page(PAGINA_NOVA)
        st.page_link(PAGINA_ASSISTENTE, label="Ir ao assistente", icon=":material/chat:")


def _lista() -> None:
    with destaque():
        st.title("Minhas solicitações")
        st.write("Acompanhe seus pedidos e veja as respostas.")
    catalogo = catalogo_ou_vazio()
    filtro = st.session_state.get(FILTRO) or TODAS
    pagina = st.session_state.get(PAGINA, 1)
    cliente = sessao.cliente()
    try:
        with st.spinner("Carregando suas solicitações..."):
            acao = cliente.solicitacoes_listar_minhas(["aguardando_complementacao"], 1, 100)
            lista = cliente.solicitacoes_listar_minhas(situacoes_do_filtro(filtro), pagina, POR_PAGINA)
    except ErroApi as erro:
        if mostrar_erro("Não conseguimos carregar suas solicitações.", erro, chave="lista_tentar"):
            st.rerun()
        return
    if pagina > 1 and not lista["itens"]:  # a lista encolheu (ex.: cancelou): volta ao começo
        st.session_state[PAGINA] = 1
        st.rerun()
    if filtro == TODAS and lista["total"] == 0:
        _vazio()
        return
    if acao["total"]:
        _bloco_acao(acao["itens"], acao["total"], catalogo)
    st.header("Todas")
    if FILTRO not in st.session_state:
        st.session_state[FILTRO] = TODAS
    st.segmented_control("Situação", list(FILTROS), key=FILTRO, required=True, on_change=_voltar_pagina_1)
    if lista["total"] == 0:
        st.info(MSG_FILTRO_VAZIO, icon=":material/filter_alt_off:")
        st.button("Limpar filtro", key="lista_limpar", on_click=_limpar_filtro)
        return
    _tabela(lista["itens"], catalogo)
    _paginacao(pagina, lista["total"])


# ------------------------------------------------------------------ S16 detalhe
def _nao_encontrado() -> None:
    st.button(
        "Voltar para a lista", key="detalhe_voltar", icon=":material/arrow_back:", on_click=_voltar_lista
    )
    with destaque():
        st.title("Minhas solicitações")
    st.error(MSG_404, icon=":material/search_off:")


@st.dialog("Cancelar esta solicitação?")
def _dialogo_cancelar(protocolo: str) -> None:
    """D8: "Manter pedido" vem antes de "Cancelar solicitação" no DOM; Esc fecha sem fazer nada."""
    st.write(
        f"O pedido {escapar_markdown(protocolo)} será encerrado. Se precisar depois, você terá que "
        "abrir uma nova solicitação."
    )
    with st.container(horizontal=True):
        if st.button("Manter pedido", key="cancelar_manter"):
            st.rerun()
        if st.button("Cancelar solicitação", key="cancelar_confirmar", type="primary"):
            try:
                with st.spinner("Cancelando..."):
                    sessao.cliente().solicitacoes_cancelar(protocolo)
            except ErroApi as erro:
                st.session_state[AVISO] = aviso_do_erro(erro, MSG_409)
            else:
                sessao.definir_mensagem("sucesso", "Solicitação cancelada.")
            st.rerun()


def _resposta(detalhe: SolicitacaoDetalhe) -> None:
    """RF10/RF19: só `resposta` (versão aprovada) e só em `respondida`. Nada da revisão."""
    resposta = detalhe.get("resposta") if detalhe["situacao"] == "respondida" else None
    if not resposta and detalhe["situacao"] not in SITUACOES_EM_ANDAMENTO:
        return  # encerrada sem resposta: a seção não aparece
    with painel("resposta"):
        st.header("Resposta")
        if not resposta:
            st.write(MSG_SEM_RESPOSTA)
            return
        st.text(resposta["minuta_resposta"])
        if resposta["fontes"]:
            st.markdown("**Fontes**")
        for fonte in resposta["fontes"]:
            titulo = escapar_markdown(fonte["titulo"])
            link = (
                f"[{titulo} (abre em outra aba)]({fonte['url']})" if url_publicavel(fonte["url"]) else titulo
            )
            st.markdown(f"\\[{fonte['indice']}\\] {link} · acesso em {data_br(fonte['data_acesso'])}")
            if fonte.get("revogado"):
                st.caption(":material/history: Norma revogada — contexto histórico.")
            with st.expander(f"Ver trecho \\[{fonte['indice']}\\]"):
                st.text(fonte["trecho"])
        pendencias = resposta.get("pendencias") or []
        if pendencias:
            st.markdown("**O que ainda falta**")
            st.markdown("\n".join(_linha_pendencia_resposta(p) for p in pendencias))
        st.caption(
            f"Resposta aprovada por uma pessoa da equipe em {data_br(resposta['publicada_em'])} "
            f"(versão {resposta['versao']})."
        )


def _linha_pendencia_resposta(pendencia: dict[str, Any]) -> str:
    prazo = data_br(pendencia.get("prazo"))
    return f"- {escapar_markdown(pendencia['descricao'])}" + (f" — até {prazo}" if prazo else "")


def _linha_do_tempo(detalhe: SolicitacaoDetalhe) -> None:
    """Título do protótipo; conteúdo do wireframe (andamento público, em ordem cronológica)."""
    eventos = sorted(detalhe["linha_do_tempo"], key=lambda e: e["quando"])
    with painel("linha_tempo"):
        st.header("Linha do tempo")
        linhas = []
        for evento in eventos:
            rotulo = rotulo_situacao(evento["situacao"], "solicitante")
            texto = f"- {rotulo.icone} **{rotulo.texto}** — {data_hora_br(evento['quando'])}"
            if evento.get("descricao_publica"):
                texto += f" — {escapar_markdown(evento['descricao_publica'])}"
            linhas.append(texto)
        if linhas:
            st.markdown("\n".join(linhas))


def _baixar(anexo: Anexo, nome_visivel: str) -> None:
    """O arquivo é buscado quando a pessoa pede (com spinner) e depois oferecido para salvar.

    `nome_visivel` é o nome único do anexo na tela (repetido ganha o tamanho), ainda sem escape.
    """
    nome = escapar_markdown(nome_visivel)
    arquivos: dict[str, bytes] = st.session_state.setdefault(ARQUIVOS, {})
    if anexo["id"] in arquivos:
        st.caption(f"Arquivo pronto: use Salvar {nome}")  # antes do botão, em texto visível
        st.download_button(
            f"Salvar {nome}",
            data=arquivos[anexo["id"]],
            file_name=anexo["nome_arquivo"],
            mime=anexo["tipo"],
            key=f"detalhe_salvar_{anexo['id']}",
            icon=":material/save:",
            on_click="ignore",
        )
    elif st.button(f"Baixar {nome}", key=f"detalhe_baixar_{anexo['id']}", icon=":material/download:"):
        try:
            with st.spinner("Buscando o arquivo..."):
                arquivos[anexo["id"]] = sessao.cliente().anexos_baixar(anexo["id"])
        except ErroApi as erro:
            st.session_state[AVISO] = aviso_do_erro(erro)
        st.rerun()


def _seu_pedido(detalhe: SolicitacaoDetalhe, servico: Servico | None) -> None:
    rotulos = {c["nome"]: c["rotulo"] for c in (servico or {}).get("campos_obrigatorios") or []}
    with painel("pedido"):
        st.header("Seu pedido")
        st.text(detalhe["descricao"])
        for nome, valor in (detalhe.get("campos") or {}).items():
            if valor not in (None, ""):
                st.markdown(f"**{escapar_markdown(rotulos.get(nome, nome))}:** {valor_legivel(valor)}")
        if detalhe["anexos"]:
            st.markdown("**Documentos**")
        unicos = nomes_unicos(detalhe["anexos"])
        for anexo in detalhe["anexos"]:
            nome = escapar_markdown(anexo["nome_arquivo"])
            with st.container(
                horizontal=True, vertical_alignment="center", key=f"sx_documento_{anexo['id']}"
            ):
                st.markdown(f":material/attach_file: {nome} · {tamanho_legivel(anexo['tamanho_bytes'])}")
                _baixar(anexo, unicos[anexo["id"]])


def _encerramento(detalhe: SolicitacaoDetalhe) -> None:
    """Cancelar (recebida, aguardando_complementacao) ou reabrir (cancelada_por_decurso, RN03)."""
    protocolo = detalhe["protocolo"]
    if detalhe["situacao"] in SITUACOES_CANCELAVEIS:
        if st.button("Cancelar solicitação...", key="detalhe_cancelar", icon=":material/cancel:"):
            _dialogo_cancelar(protocolo)
    elif detalhe["situacao"] == "cancelada_por_decurso":
        prazo = data_br(detalhe.get("prazo"))
        terminou = f"terminou em {prazo}" if prazo else "terminou"
        st.info(
            f"O prazo para enviar a informação {terminou}, por isso o pedido foi encerrado. Se ainda "
            "precisar, abra uma nova solicitação e cite este protocolo na descrição.",
            icon=":material/event_busy:",
        )
        if st.button("Abrir nova solicitação", key="detalhe_reabrir", icon=":material/add_circle:"):
            reiniciar_nova_solicitacao()  # S13 do zero: nada de um rascunho anterior vai junto
            st.session_state[NOVA_ORIGEM] = protocolo
            st.switch_page(PAGINA_NOVA)


def _detalhe(detalhe: SolicitacaoDetalhe, catalogo: dict[str, Servico]) -> None:
    protocolo = detalhe["protocolo"]
    st.set_page_config(page_title=f"{protocolo} — Minhas solicitações — {NOME_SITE}")
    st.button(
        "Voltar para a lista", key="detalhe_voltar", icon=":material/arrow_back:", on_click=_voltar_lista
    )
    with destaque():
        st.title(escapar_markdown(protocolo))
        st.write(f"{nome_servico(catalogo, detalhe['servico'])} · Aberta em {data_br(detalhe['criada_em'])}")
        if detalhe.get("protocolo_origem"):
            st.write(f"Reabre {escapar_markdown(detalhe['protocolo_origem'])}")
    mostrar_aviso(st.session_state.pop(AVISO, None))
    with painel("situacao"):
        if detalhe["situacao"] == "aguardando_complementacao":
            mostrar_selo_situacao(detalhe["situacao"])
            prazo = data_br(detalhe.get("prazo"))
            envie = f" Envie até {prazo}." if prazo else ""
            st.warning(
                f"Precisa da sua ação. Falta uma informação.{envie}", icon=":material/assignment_late:"
            )
            st.button(
                "Enviar complementação",
                key="detalhe_complementar",
                type="primary",
                on_click=_abrir,
                args=(protocolo, "complementar"),
            )
        else:
            situacao_com_apoio(detalhe["situacao"], detalhe.get("prazo"))
    _resposta(detalhe)
    _linha_do_tempo(detalhe)
    _seu_pedido(detalhe, catalogo.get(detalhe["servico"]))
    _encerramento(detalhe)


# ------------------------------------------------------------------ S17 complementação
def _preparar_complementacao(protocolo: str) -> None:
    """Rascunho, documentos e `Idempotency-Key` são do protocolo aberto; outro protocolo começa do zero."""
    if st.session_state.get(C_PROTOCOLO) == protocolo:
        return
    sessao.apagar_rascunhos(PREFIXO_C)
    limpar_documentos(PREFIXO_C)
    for chave in (C_ERROS, f"{PREFIXO_C}_corpo_tentado"):
        st.session_state.pop(chave, None)
    st.session_state[C_PROTOCOLO] = protocolo
    st.session_state[f"{PREFIXO_C}_chave"] = str(uuid.uuid4())  # criada ao abrir a etapa


def _fim_complementacao() -> None:
    sessao.apagar_rascunhos(PREFIXO_C)
    limpar_documentos(PREFIXO_C)
    for chave in (C_PROTOCOLO, C_ERROS, f"{PREFIXO_C}_chave", f"{PREFIXO_C}_corpo_tentado"):
        st.session_state.pop(chave, None)


def _linha_pendencia(pendencia: dict[str, Any]) -> str:
    """Rótulo do código, descrição (texto da equipe, escapado), prazo e origem do prazo (RN02)."""
    linha = f"- **{rotulo_pendencia(pendencia['codigo'])}:** {escapar_markdown(pendencia['descricao'])}"
    detalhes = []
    if pendencia.get("prazo"):
        detalhes.append(f"Envie até {data_br(pendencia['prazo'])}")
    fonte = pendencia.get("fonte_prazo")
    if pendencia.get("prazo_interno_simulacao"):
        detalhes.append("prazo interno da simulação")
    elif fonte:
        detalhes.append(f"Fonte: {escapar_markdown(fonte['documento_id'])}")
    return linha + (f"  \n  {' · '.join(detalhes)}" if detalhes else "")


def _enviar_complementacao(detalhe: SolicitacaoDetalhe, campos: list[dict[str, Any]]) -> None:
    protocolo = detalhe["protocolo"]
    corpo = montar_complementacao(
        sessao.rascunho(C_TEXTO),
        {c["nome"]: sessao.rascunho(C_CAMPO + c["nome"]) for c in campos},
        [a["id"] for a in anexos_enviados(PREFIXO_C)],
    )
    if not corpo:  # `minProperties: 1`: conferido antes de chamar a API
        st.session_state[C_ERROS] = {"geral": MSG_COMPLEMENTACAO_VAZIA}
        st.rerun()
    try:
        with st.spinner("Enviando sua complementação..."):
            chave = sessao.chave_idempotencia(PREFIXO_C, corpo)
            sessao.cliente().solicitacoes_complementar(protocolo, corpo, chave)  # type: ignore[arg-type]
    except ErroApi as erro:
        if erro.status == 409 and erro.tipo_curto != "em-andamento":
            _fim_complementacao()
            st.session_state[AVISO] = aviso("erro", MSG_409_COMPLEMENTAR)
            _abrir(protocolo)  # recarrega a S16 com a situação nova
        elif erro.status == 422:
            erros = erros_da_api(erro, {"texto": "texto"})
            st.session_state[C_ERROS] = erros or {"geral": texto_do_erro(erro)}
        else:
            st.session_state[AVISO] = aviso_do_erro(erro)
        st.rerun()
    _fim_complementacao()
    sessao.definir_mensagem("sucesso", "Complementação enviada. Seu pedido voltou para análise.")
    _abrir(protocolo)
    st.rerun()


def _complementar(detalhe: SolicitacaoDetalhe, catalogo: dict[str, Servico]) -> None:
    protocolo = detalhe["protocolo"]
    _preparar_complementacao(protocolo)
    st.set_page_config(page_title=f"Enviar complementação — {protocolo} — {NOME_SITE}")
    st.button(
        "Voltar para o pedido",
        key="complementar_voltar_topo",
        icon=":material/arrow_back:",
        on_click=_abrir,
        args=(protocolo,),
    )
    with destaque():
        st.title(f"Enviar complementação — {escapar_markdown(protocolo)}")
    prazo = data_br(detalhe.get("prazo"))
    if prazo:
        st.warning(
            f"Envie até {prazo}. Depois dessa data, o pedido é encerrado.", icon=":material/assignment_late:"
        )
    mostrar_aviso(st.session_state.pop(AVISO, None))

    with painel("pedido_equipe"):
        st.header("O que a equipe pediu")
        mensagem = detalhe.get("mensagem_complementacao")
        if mensagem:
            st.markdown("**Mensagem da equipe:**")
            st.text(mensagem)  # escrita por uma pessoa: nunca interpretada como Markdown
        if detalhe["pendencias"]:
            st.markdown("\n".join(_linha_pendencia(p) for p in detalhe["pendencias"]))

    servico = catalogo.get(detalhe["servico"]) or {}
    precisa_campo = any(p["codigo"] == "CAMPO_AUSENTE" for p in detalhe["pendencias"])
    campos = (
        list(campos_pendentes(servico.get("campos_obrigatorios") or [], detalhe.get("campos") or {}))
        if precisa_campo
        else []
    )
    erros: dict[str, str] = st.session_state.get(C_ERROS, {})
    with painel("complementar"):
        st.header("Sua resposta")
        if erros.get("geral"):
            st.error(erros["geral"], icon=":material/error:")
        elif erros:
            st.error("Confira 1 campo: Mensagem.", icon=":material/error:")
        st.write(FRASE_COMPLEMENTAR)
        sessao.restaurar_rascunho(C_TEXTO)
        texto = st.text_area(
            rotulo_campo(ROTULO_MENSAGEM, erro=erros.get("texto")), max_chars=TEXTO_MAXIMO, key=C_TEXTO
        )
        sessao.guardar_rascunho(C_TEXTO, texto)
        if erros.get("texto"):
            st.caption(f":material/error: Erro: {erros['texto']}")
        for campo in campos:
            campo_servico(campo, C_CAMPO + campo["nome"])  # type: ignore[arg-type]
        campo_documentos(PREFIXO_C, ROTULO_DOCUMENTOS_C)
        with st.container(horizontal=True):
            st.button("Voltar para o pedido", key="complementar_voltar", on_click=_abrir, args=(protocolo,))
            if st.button(
                "Enviar complementação", key="complementar_enviar", type="primary", icon=":material/send:"
            ):
                _enviar_complementacao(detalhe, campos)  # type: ignore[arg-type]


# ------------------------------------------------------------------ página
def _pagina_do_protocolo(protocolo: str, etapa: str | None) -> None:
    if st.session_state.get(f"{ARQUIVOS}_protocolo") != protocolo:  # arquivos baixados: só deste protocolo
        st.session_state[ARQUIVOS] = {}
        st.session_state[f"{ARQUIVOS}_protocolo"] = protocolo
    if not protocolo_valido(protocolo):
        _nao_encontrado()
        return
    try:
        with st.spinner("Carregando a solicitação..."):
            detalhe = sessao.cliente().solicitacoes_obter(protocolo)
    except ErroApi as erro:
        if erro.status == 404:
            _nao_encontrado()
            return
        st.button(
            "Voltar para a lista", key="detalhe_voltar", icon=":material/arrow_back:", on_click=_voltar_lista
        )
        with destaque():
            st.title("Minhas solicitações")
        if mostrar_erro("Não conseguimos carregar esta solicitação.", erro, chave="detalhe_tentar"):
            st.rerun()
        return
    catalogo = catalogo_ou_vazio()
    if etapa == "complementar" and detalhe["situacao"] == "aguardando_complementacao":
        _complementar(detalhe, catalogo)
    else:
        if "etapa" in st.query_params:  # a situação já mudou: abre a S16 (wireframes S17)
            del st.query_params["etapa"]
        _detalhe(detalhe, catalogo)


sessao.aplicar_limpeza()
protocolo_url = st.query_params.get("protocolo")
if protocolo_url:
    _pagina_do_protocolo(protocolo_url, st.query_params.get("etapa"))
else:
    _lista()
