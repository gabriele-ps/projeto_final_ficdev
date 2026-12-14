"""E02 Fila de atendimento e E03 em modo leitura (RF20, RN04; #68). Permissão `fila:ver`.

- Sem `?protocolo=`: E02. Fila de `GET /v1/revisao/fila`, na ordem da API (`prazo_sla` asc, vencidas
  primeiro), na tabela do protótipo (a mesma de "Minhas solicitações", #67) com as colunas do
  wireframe: prazo (faixa de SLA com ícone + texto + data), protocolo e alertas, serviço, situação
  (rótulo da equipe), solicitante mascarado e responsável. Filtros por situação, serviço, prazo e
  "Só as minhas"; paginação de 20 em 20. "Atribuir ‹protocolo› a mim" só com `minuta:editar`
  (`PUT .../atribuicao` sem corpo) e só se o cliente tiver a atribuição (`atribuicao_disponivel`: a
  API real ainda não tem, fora do MVP; o MOCK tem). Sem ela, "Só as minhas" também some.
  Sem `minuta:editar` e sem `minuta:aprovar`: aviso "Modo leitura".
- Com `?protocolo=` (D2): E03 SÓ LEITURA nesta fase (`GET /v1/revisao/{protocolo}`): cabeçalho,
  alertas, pedido, solicitante, dados extraídos, verificações, pendências, anexos (só metadados),
  minuta atual como texto, fontes e histórico. Edição, diff e decisões ficam para a #69.

Tudo o que vem da API é não confiável: texto livre vai em `st.text`; o que passa por componente que
interpreta Markdown (rótulo, legenda, tabela) passa por `escapar_markdown`. O protocolo da URL só é
usado depois de `protocolo_valido`. Dados do solicitante só chegam mascarados (contrato).
"""

from collections.abc import Collection, Mapping
from typing import Any

import streamlit as st
from cliente_api import ErroApi, ItemFila, ItemRevisao, Servico, protocolo_valido
from componentes import sessao
from componentes.entrada import aviso, mostrar_aviso
from componentes.fila import (
    EXTRACAO,
    MSG_404,
    MSG_DESCRICAO_OCULTA,
    MSG_ERRO_FILA,
    MSG_ERRO_MESA,
    MSG_FILTRO_VAZIO,
    MSG_MASCARADOS,
    MSG_MESA_EM_CONSTRUCAO,
    MSG_MODO_LEITURA_FILA,
    MSG_MODO_LEITURA_MESA,
    MSG_SEM_ANEXOS,
    MSG_SEM_DADOS,
    MSG_SEM_FONTES,
    MSG_SEM_MINUTA,
    MSG_VAZIO,
    OPCOES_SLA,
    ORIGEM_VERSAO,
    RESULTADO_PROPOSTO,
    TODOS,
    alerta_curto,
    alerta_da_mesa,
    faixa_do_filtro,
    frase_total,
    linha_verificacao,
    linhas_dados_extraidos,
    modo_leitura,
    pode_atribuir,
    rotulo_faixa,
    rotulo_pendencia_equipe,
    rotulo_situacao_equipe,
    rotulos_trechos,
    texto_responsavel,
    texto_solicitante,
    tipo_curto,
    ve_conteudo,
)
from componentes.layout import mostrar_erro
from componentes.pedido import aviso_do_erro, catalogo_ou_vazio, nome_servico
from componentes.portal import destaque, painel
from componentes.situacao import SITUACOES
from componentes.solicitacoes import (
    POR_PAGINA,
    data_br,
    data_hora_br,
    faixa_paginacao,
    tamanho_legivel,
    total_paginas,
    url_publicavel,
)
from componentes.texto import escapar_markdown
from componentes.visual import mostrar_selo

NOME_SITE = "Assistente SEPLAG-MT"
F_SITUACOES = "fila_situacoes"
F_SERVICOS = "fila_servicos"
F_SLA = "fila_sla"
F_MINHAS = "fila_minhas"
PAGINA = "fila_pagina"
AVISO = "fila_aviso"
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
        st.markdown(texto_solicitante(item["solicitante_mascarado"]))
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
        st.markdown(texto_responsavel(responsavel))
        if atribuir and responsavel != _meu_nome():
            st.button(
                "Atribuir a mim",
                key="mesa_atribuir",
                icon=":material/person_add:",
                on_click=_atribuir,
                args=(protocolo,),
            )


def _coluna_pedido(mesa: ItemRevisao, permissoes: list[str]) -> None:
    solicitacao = mesa["solicitacao"]
    dicionario = mesa["dicionario"]
    anexos = solicitacao.get("anexos") or []
    nomes = {a["id"]: a["nome_arquivo"] for a in anexos}
    with painel("mesa_pedido"):
        st.header("Pedido")
        descricao = solicitacao.get("descricao")
        if descricao is None:  # sem `solicitacao:ver_conteudo` a API omite a descrição
            st.caption(MSG_DESCRICAO_OCULTA)
        else:
            st.text(descricao)
        st.header("Solicitante")
        st.text(solicitacao["solicitante_mascarado"])
        st.header("Dados extraídos")
        if not ve_conteudo(permissoes):
            st.caption(MSG_MASCARADOS)
        linhas = linhas_dados_extraidos(dicionario.get("dados_extraidos"), nomes)
        if linhas:
            st.table(linhas, hide_index=True)
        else:
            st.caption(MSG_SEM_DADOS)
        verificacoes = dicionario.get("verificacoes") or []
        if verificacoes:
            st.header("Verificações")
            st.markdown("\n".join(linha_verificacao(v) for v in verificacoes))
        pendencias = dicionario.get("pendencias") or []
        if pendencias:
            st.header("Pendências")
            st.markdown("\n".join(_linha_pendencia(p) for p in pendencias))
        st.header("Anexos")
        if not anexos:
            st.caption(MSG_SEM_ANEXOS)
        for anexo in anexos:
            partes = [
                escapar_markdown(anexo["nome_arquivo"]),
                tipo_curto(anexo["tipo"]),
                tamanho_legivel(anexo["tamanho_bytes"]),
            ]
            extracao = EXTRACAO.get(anexo.get("situacao_extracao") or "")
            if extracao:
                partes.append(extracao)
            st.markdown(f":material/attach_file: {' · '.join(partes)}")


def _linha_pendencia(pendencia: Mapping[str, Any]) -> str:
    linha = f"- **{rotulo_pendencia_equipe(str(pendencia.get('codigo')))}:** "
    linha += escapar_markdown(str(pendencia.get("descricao", "")))
    prazo = data_br(pendencia.get("prazo"))
    return linha + (f" — até {prazo}" if prazo else "")


def _versao_atual(mesa: ItemRevisao) -> str | None:
    versao = mesa["dicionario"].get("versao")
    escolhida = next((v for v in mesa["versoes"] if v["versao"] == versao), None)
    if escolhida is None and mesa["versoes"]:
        escolhida = mesa["versoes"][-1]
    if escolhida is None:
        return None
    origem = ORIGEM_VERSAO.get(escolhida["origem"], escapar_markdown(str(escolhida["origem"])))
    return f"Versão {escolhida['versao']} · {origem} · {data_hora_br(escolhida['criada_em'])}"


def _coluna_minuta(mesa: ItemRevisao) -> None:
    dicionario = mesa["dicionario"]
    minuta = dicionario.get("minuta_resposta") or ""
    with painel("mesa_minuta"):
        st.header("Minuta")
        resultado = dicionario.get("resultado_proposto")
        if resultado:
            texto = RESULTADO_PROPOSTO.get(resultado, escapar_markdown(str(resultado)))
            st.markdown(f"**Resultado proposto:** {texto}")
        versao = _versao_atual(mesa)
        if versao:
            st.caption(versao)
        if not minuta.strip():
            st.info(MSG_SEM_MINUTA, icon=":material/hourglass_top:")
        else:
            st.markdown("**Texto da resposta ao solicitante**")
            st.text(minuta)  # texto gerado: nunca interpretado como Markdown
        st.header("Fontes")
        fontes = dicionario.get("fontes") or []
        if not fontes and minuta.strip():
            st.warning(MSG_SEM_FONTES, icon=":material/warning:")
        trechos = rotulos_trechos([f.get("indice") for f in fontes])
        for fonte, trecho in zip(fontes, trechos, strict=True):
            titulo = escapar_markdown(str(fonte.get("titulo", "")))
            url = fonte.get("url")
            link = f"[{titulo} (abre em outra aba)]({url})" if url_publicavel(url) else titulo
            indice = escapar_markdown(str(fonte.get("indice", "")))
            detalhes = []
            if fonte.get("pagina"):
                detalhes.append(f"página {escapar_markdown(str(fonte['pagina']))}")
            detalhes.append(f"acesso em {data_br(fonte.get('data_acesso'))}")
            st.markdown(f"\\[{indice}\\] {link} · {' · '.join(detalhes)}")
            if fonte.get("revogado"):
                st.caption(":material/history: Norma revogada — contexto histórico.")
            with st.expander(f"Ver trecho \\[{trecho}\\]"):
                st.text(str(fonte.get("trecho", "")))


def _historico(mesa: ItemRevisao) -> None:
    eventos = sorted(mesa["solicitacao"].get("linha_do_tempo") or [], key=lambda e: e["quando"])
    with painel("mesa_historico"):
        st.header("Histórico")
        linhas = []
        for evento in eventos:
            rotulo = rotulo_situacao_equipe(evento["situacao"])
            linha = f"- {rotulo.icone} **{rotulo.texto}** — {data_hora_br(evento['quando'])}"
            if evento.get("descricao_publica"):
                linha += f" — {escapar_markdown(evento['descricao_publica'])}"
            linhas.append(linha)
        st.markdown("\n".join(linhas) if linhas else "Sem eventos.")


def _mesa(mesa: ItemRevisao, catalogo: Mapping[str, Servico]) -> None:
    protocolo = mesa["solicitacao"]["protocolo"]
    permissoes = _permissoes()
    st.set_page_config(page_title=f"{protocolo} — Mesa de revisão — {NOME_SITE}")
    _botao_voltar()
    _cabecalho(mesa, catalogo, _atribuicao_ativa(permissoes))
    mostrar_aviso(st.session_state.pop(AVISO, None))
    if modo_leitura(permissoes):
        st.info(MSG_MODO_LEITURA_MESA, icon=":material/visibility:")
    else:
        st.info(MSG_MESA_EM_CONSTRUCAO, icon=":material/construction:")
    alertas = [*(mesa["solicitacao"].get("alertas") or []), *(mesa["dicionario"].get("alertas") or [])]
    for alerta in dict.fromkeys(alertas):  # antes da minuta (fluxos §5.3), sem repetir
        texto, icone = alerta_da_mesa(alerta)
        st.warning(texto, icon=icone)
    pedido, minuta = st.columns([5, 7])
    with pedido:
        _coluna_pedido(mesa, permissoes)
    with minuta:
        _coluna_minuta(mesa)
    _historico(mesa)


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
