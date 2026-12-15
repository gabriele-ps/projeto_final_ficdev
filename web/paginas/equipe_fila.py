"""E02 Fila de atendimento e E03 em modo leitura (RF20, RN04; #68). Permissão `fila:ver`.

- Sem `?protocolo=`: E02. Fila de `GET /v1/revisao/fila`, na ordem da API (`prazo_sla` asc, vencidas
  primeiro), na tabela do protótipo (a mesma de "Minhas solicitações", #67) com as colunas do
  wireframe: prazo (faixa de SLA com ícone + texto + data), protocolo e alertas, serviço, situação
  (rótulo da equipe), solicitante mascarado e responsável. Filtros por situação, serviço, prazo e
  "Só as minhas"; paginação de 20 em 20. "Atribuir ‹protocolo› a mim" só com `minuta:editar`
  (`PUT .../atribuicao` sem corpo) e só se o cliente tiver a atribuição (`atribuicao_disponivel`: a
  API real ainda não tem, fora do MVP; o MOCK tem). Sem ela, "Só as minhas" também some.
  Sem `minuta:editar` e sem `minuta:aprovar`: aviso "Modo leitura".
- Com `?protocolo=` (D2): E03/E04, a mesa de revisão (`GET /v1/revisao/{protocolo}`; #69): cabeçalho
  e alertas aqui; colunas, abas (minuta editável, fontes, dicionário, versões e diff, histórico) e
  barra de decisão em `componentes/mesa.py`. Auditor e admin: modo leitura, sem nenhum controle.

Tudo o que vem da API é não confiável: texto livre vai em `st.text`; o que passa por componente que
interpreta Markdown (rótulo, legenda, tabela) passa por `escapar_markdown`. O protocolo da URL só é
usado depois de `protocolo_valido`. Dados do solicitante só chegam mascarados (contrato).
"""

from collections.abc import Collection, Mapping

import streamlit as st
from cliente_api import ErroApi, ItemFila, ItemRevisao, Servico, protocolo_valido
from componentes import sessao
from componentes.entrada import aviso, mostrar_aviso
from componentes.fila import (
    MSG_404,
    MSG_ERRO_FILA,
    MSG_ERRO_MESA,
    MSG_FILTRO_VAZIO,
    MSG_MODO_LEITURA_FILA,
    MSG_MODO_LEITURA_MESA,
    MSG_VAZIO,
    OPCOES_SLA,
    TODOS,
    alerta_curto,
    alerta_da_mesa,
    faixa_do_filtro,
    frase_total,
    modo_leitura,
    pode_atribuir,
    rotulo_faixa,
    rotulo_situacao_equipe,
    texto_responsavel,
)
from componentes.layout import mostrar_erro
from componentes.mesa import AVISO
from componentes.mesa import mostrar as mostrar_mesa
from componentes.pedido import aviso_do_erro, catalogo_ou_vazio, nome_servico
from componentes.portal import destaque, painel
from componentes.situacao import SITUACOES
from componentes.solicitacoes import (
    POR_PAGINA,
    data_br,
    faixa_paginacao,
    total_paginas,
)
from componentes.texto import escapar_markdown
from componentes.visual import mostrar_selo

NOME_SITE = "Assistente SEPLAG-MT"
F_SITUACOES = "fila_situacoes"
F_SERVICOS = "fila_servicos"
F_SLA = "fila_sla"
F_MINHAS = "fila_minhas"
PAGINA = "fila_pagina"
# Códigos do contrato (`CodigoServico`), usados no filtro se o catálogo não carregar.
SERVICOS_CONTRATO = ("GERAL", *(f"SEP{n:02d}" for n in range(1, 11)))
COLUNAS = ("Prazo", "Protocolo", "Serviço", "Situação", "Solicitante", "Responsável")


# ------------------------------------------------------------------ estado e navegação
def _permissoes() -> list[str]:
    return sessao.permissoes() or []


def _meu_nome() -> str | None:
    usuario = sessao.usuario()
    return usuario["nome_exibicao"] if usuario else None


def _abrir(protocolo: str) -> None:
    st.query_params["protocolo"] = protocolo  # os outros parâmetros (preferências da S20) ficam


def _voltar_fila() -> None:
    if "protocolo" in st.query_params:
        del st.query_params["protocolo"]


def _filtros_ativos() -> bool:
    return bool(
        st.session_state.get(F_SITUACOES)
        or st.session_state.get(F_SERVICOS)
        or st.session_state.get(F_SLA, TODOS) not in (None, TODOS)
        or st.session_state.get(F_MINHAS)
    )


def _limpar_filtros() -> None:
    st.session_state[F_SITUACOES] = []
    st.session_state[F_SERVICOS] = []
    st.session_state[F_SLA] = TODOS
    st.session_state[F_MINHAS] = False
    st.session_state[PAGINA] = 1


def _voltar_pagina_1() -> None:
    st.session_state[PAGINA] = 1


def _mudar_pagina(delta: int) -> None:
    st.session_state[PAGINA] = max(1, st.session_state.get(PAGINA, 1) + delta)


def _atribuicao_ativa(permissoes: Collection[str]) -> bool:
    """Com `minuta:editar` e só se a API tiver a atribuição (a real ainda não tem: fora do MVP)."""
    return pode_atribuir(permissoes) and sessao.cliente().atribuicao_disponivel


def _atribuir(protocolo: str) -> None:
    """`PUT .../atribuicao` sem corpo. O resultado aparece no topo (fixo + toast) na mesma execução."""
    if not protocolo_valido(protocolo):  # não vai para o caminho da URL
        st.session_state[AVISO] = aviso("erro", MSG_404)
        return
    try:
        sessao.cliente().revisao_atribuir(protocolo)
    except ErroApi as erro:
        st.session_state[AVISO] = aviso_do_erro(erro)
    else:
        sessao.definir_mensagem("sucesso", f"{escapar_markdown(protocolo)} atribuída a você.")


def _chave(protocolo: str, posicao: int) -> str:
    """Sufixo de chave seguro (o protocolo vira classe CSS `st-key-...`)."""
    return protocolo if protocolo_valido(protocolo) else f"item_{posicao}"


# ------------------------------------------------------------------ E02 fila
def _filtros(catalogo: Mapping[str, Servico], atribuir: bool) -> None:
    for chave, padrao in ((F_SITUACOES, []), (F_SERVICOS, []), (F_SLA, TODOS), (F_MINHAS, False)):
        if chave not in st.session_state:
            st.session_state[chave] = padrao
    servicos = list(catalogo) or list(SERVICOS_CONTRATO)
    with st.expander("Filtros", expanded=True, icon=":material/filter_alt:"):
        st.multiselect(
            "Situação",
            list(SITUACOES),
            key=F_SITUACOES,
            format_func=lambda s: rotulo_situacao_equipe(s).texto,
            placeholder="Todas",
            on_change=_voltar_pagina_1,
        )
        st.multiselect(
            "Serviço",
            servicos,
            key=F_SERVICOS,
            format_func=lambda c: catalogo[c]["tag"] if c in catalogo else c,
            placeholder="Todos",
            on_change=_voltar_pagina_1,
        )
        st.segmented_control("Prazo", list(OPCOES_SLA), key=F_SLA, required=True, on_change=_voltar_pagina_1)
        if atribuir:
            st.toggle("Só as minhas", key=F_MINHAS, on_change=_voltar_pagina_1)


def _celula_prazo(item: ItemFila) -> None:
    with st.container():
        mostrar_selo(rotulo_faixa(item["faixa_sla"]))
        st.caption(data_br(item["prazo_sla"]))


def _celula_protocolo(item: ItemFila) -> None:
    with st.container():
        st.markdown(escapar_markdown(item["protocolo"]))
        for alerta in item.get("alertas") or []:
            st.caption(alerta_curto(alerta))


def _celula_situacao(item: ItemFila) -> None:
    with st.container():
        mostrar_selo(rotulo_situacao_equipe(item["situacao"]))
        st.caption(f"Recebida em {data_br(item['recebida_em'])}")


def _linha(item: ItemFila, posicao: int, catalogo: Mapping[str, Servico], atribuir: bool) -> None:
    protocolo = item["protocolo"]
    chave = _chave(protocolo, posicao)
    responsavel = item.get("responsavel")
    with st.container(horizontal=True, vertical_alignment="center", key=f"sx_linha_{chave}"):
        _celula_prazo(item)
        _celula_protocolo(item)
        st.markdown(nome_servico(catalogo, item["servico"]))
        _celula_situacao(item)
        st.markdown(escapar_markdown(item["solicitante_mascarado"]))
        st.markdown(texto_responsavel(responsavel))
        with st.container():
            st.button(
                f"Consultar {escapar_markdown(protocolo)}",
                key=f"fila_consultar_{chave}",
                on_click=_abrir,
                args=(protocolo,),
            )
            if atribuir and responsavel != _meu_nome():
                st.button(
                    f"Atribuir {escapar_markdown(protocolo)} a mim",
                    key=f"fila_atribuir_{chave}",
                    icon=":material/person_add:",
                    on_click=_atribuir,
                    args=(protocolo,),
                )


def _tabela(itens: list[ItemFila], catalogo: Mapping[str, Servico], atribuir: bool) -> None:
    with painel("tabela"):
        with st.container(horizontal=True, key="sx_tabela_cabecalho"):
            for coluna in COLUNAS:
                st.markdown(f"**{coluna}**")
        for posicao, item in enumerate(itens):
            _linha(item, posicao, catalogo, atribuir)


def _paginacao(pagina: int, total: int) -> None:
    st.caption(faixa_paginacao(pagina, total))
    paginas = total_paginas(total)
    if paginas > 1:
        with st.container(horizontal=True):
            st.button(
                "Anteriores",
                key="fila_anteriores",
                icon=":material/chevron_left:",
                disabled=pagina <= 1,
                on_click=_mudar_pagina,
                args=(-1,),
            )
            st.button(
                "Próximas",
                key="fila_proximas",
                icon=":material/chevron_right:",
                disabled=pagina >= paginas,
                on_click=_mudar_pagina,
                args=(1,),
            )


def _fila() -> None:
    with destaque():
        st.title("Fila de atendimento")
        st.write("Ordenada pelo prazo de revisão: vencidas primeiro.")
    permissoes = _permissoes()
    atribuir = _atribuicao_ativa(permissoes)
    if modo_leitura(permissoes):
        st.info(MSG_MODO_LEITURA_FILA, icon=":material/visibility:")
    mostrar_aviso(st.session_state.pop(AVISO, None))
    catalogo = catalogo_ou_vazio()
    pagina = st.session_state.get(PAGINA, 1)
    try:
        with st.spinner("Carregando a fila..."):
            resultado = sessao.cliente().revisao_fila(
                situacoes=list(st.session_state.get(F_SITUACOES) or []),
                servicos=list(st.session_state.get(F_SERVICOS) or []),
                sla=faixa_do_filtro(st.session_state.get(F_SLA)),
                atribuidas_a_mim=atribuir and bool(st.session_state.get(F_MINHAS)),
                pagina=pagina,
                por_pagina=POR_PAGINA,
            )
    except ErroApi as erro:
        if erro.status == 403:  # perdeu a permissão: tentar de novo não resolve
            st.warning(escapar_markdown(erro.mensagem_amigavel), icon=":material/warning:")
            return
        if mostrar_erro(MSG_ERRO_FILA, erro, chave="fila_tentar"):
            st.rerun()
        return
    if pagina > 1 and not resultado["itens"]:  # a fila encolheu: volta ao começo
        st.session_state[PAGINA] = 1
        st.rerun()
    filtrando = _filtros_ativos()
    if resultado["total"] == 0 and not filtrando:
        st.info(MSG_VAZIO, icon=":material/task_alt:")
        return
    _filtros(catalogo, atribuir)
    if resultado["total"] == 0:
        st.info(MSG_FILTRO_VAZIO, icon=":material/filter_alt_off:")
        st.button("Limpar filtros", key="fila_limpar", on_click=_limpar_filtros)
        return
    if filtrando:
        st.button("Limpar filtros", key="fila_limpar", on_click=_limpar_filtros)
    st.markdown(f"**{frase_total(resultado['total'])}**")
    _tabela(resultado["itens"], catalogo, atribuir)
    _paginacao(pagina, resultado["total"])


# ------------------------------------------------------------------ E03 modo leitura
def _botao_voltar() -> None:
    st.button("Voltar para a fila", key="mesa_voltar", icon=":material/arrow_back:", on_click=_voltar_fila)


def _nao_encontrado() -> None:
    _botao_voltar()
    with destaque():
        st.title("Fila de atendimento")
    st.error(MSG_404, icon=":material/search_off:")


def _cabecalho(mesa: ItemRevisao, catalogo: Mapping[str, Servico], atribuir: bool) -> None:
    solicitacao = mesa["solicitacao"]
    protocolo = solicitacao["protocolo"]
    responsavel = solicitacao.get("responsavel")
    with destaque():
        st.title(f"{escapar_markdown(protocolo)} · {nome_servico(catalogo, solicitacao['servico'])}")
    with st.container(horizontal=True, vertical_alignment="center", key="sx_mesa_cabecalho"):
        mostrar_selo(rotulo_situacao_equipe(solicitacao["situacao"]))
        mostrar_selo(rotulo_faixa(solicitacao["faixa_sla"]))
        st.markdown(f"Prazo: {data_br(solicitacao['prazo_sla'])}")
        st.markdown(f"Responsável: {texto_responsavel(responsavel)}")
        if atribuir and responsavel != _meu_nome():
            st.button(
                "Atribuir a mim",
                key="mesa_atribuir",
                icon=":material/person_add:",
                on_click=_atribuir,
                args=(protocolo,),
            )


def _mesa(mesa: ItemRevisao, catalogo: Mapping[str, Servico]) -> None:
    protocolo = mesa["solicitacao"]["protocolo"]
    permissoes = _permissoes()
    st.set_page_config(page_title=f"{protocolo} — Mesa de revisão — {NOME_SITE}")
    _botao_voltar()
    _cabecalho(mesa, catalogo, _atribuicao_ativa(permissoes))
    mostrar_aviso(st.session_state.pop(AVISO, None))
    leitura = modo_leitura(permissoes)
    if leitura:
        st.info(MSG_MODO_LEITURA_MESA, icon=":material/visibility:")
    alertas = [*(mesa["solicitacao"].get("alertas") or []), *(mesa["dicionario"].get("alertas") or [])]
    for alerta in dict.fromkeys(alertas):  # antes da minuta (fluxos §5.3), sem repetir
        texto, icone = alerta_da_mesa(alerta)
        st.warning(texto, icon=icone)
    mostrar_mesa(mesa, permissoes, leitura)


def _pagina_do_protocolo(protocolo: str) -> None:
    if not protocolo_valido(protocolo):
        _nao_encontrado()
        return
    try:
        with st.spinner("Abrindo a solicitação..."):
            mesa = sessao.cliente().revisao_detalhe(protocolo)
    except ErroApi as erro:
        if erro.status == 404:
            _nao_encontrado()
            return
        _botao_voltar()
        with destaque():
            st.title("Fila de atendimento")
        if erro.status == 403:  # perdeu a permissão: tentar de novo não resolve
            st.warning(escapar_markdown(erro.mensagem_amigavel), icon=":material/warning:")
            return
        if mostrar_erro(MSG_ERRO_MESA, erro, chave="mesa_tentar"):
            st.rerun()
        return
    _mesa(mesa, catalogo_ou_vazio())


protocolo_url = st.query_params.get("protocolo")
if protocolo_url:
    _pagina_do_protocolo(protocolo_url)
else:
    _fila()
