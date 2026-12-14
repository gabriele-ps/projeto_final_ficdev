"""E06/E07 Relatórios gerenciais (RF08, RF09; RN09, RN10). Permissões `relatorio:gerar` e `relatorio:aprovar`.

- E06 (lista): título, subtítulo, "Gerar minuta" (diálogo com período, serviços e situações) e um
  cartão por relatório com situação (ícone + texto), período, filtros, versão e data. O dashboard
  manda os filtros aplicados em `st.session_state["relatorio_filtros_iniciais"]`: o diálogo abre
  sozinho já preenchido. A `Idempotency-Key` é a mesma enquanto o corpo não muda (5xx e 409
  `em-andamento` repetem sem duplicar).
- E07 (detalhe, `?relatorio=<id>`): título com o período, linha de situação, aviso fixo da RN09,
  alerta do validador de números, abas Texto | Editar | Dados usados | Versões e diferenças e a
  barra de decisão. Dados usados = indicadores do snapshot, os gráficos e tabelas usados (o mesmo
  desenho do dashboard) e o snapshot inteiro em `st.json`.
- Quem decide é a pessoa e quem valida é a API: a web só esconde ou desabilita o que a API
  recusaria (sem permissão, versão com alerta de número, RN10) e mostra 403/409/422 que vierem.
- A minuta é texto gerado: vai em `st.text` (nunca Markdown nem HTML). O que vai em rótulo,
  legenda ou `st.table` passa por `escapar_markdown`.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd
import streamlit as st
from cliente_api import (
    SITUACOES_RELATORIO,
    SITUACOES_SOLICITACAO,
    ErroApi,
    Relatorio,
    VersaoRelatorio,
    corpo_relatorio,
)
from componentes import sessao
from componentes.codigo import FUSO_CUIABA
from componentes.entrada import aviso, mostrar_aviso
from componentes.graficos_painel import montar_grafico
from componentes.layout import mostrar_erro
from componentes.painel import (
    SEM_DADOS,
    espec_valida,
    formatar_data,
    formatar_data_hora,
    linhas_formatadas,
    resumo_grafico,
    rotulos_colunas,
)
from componentes.pedido import aviso_do_erro, catalogo_ou_vazio, texto_do_erro
from componentes.portal import destaque, painel
from componentes.relatorio import (
    APROVAR,
    CORRIGIR,
    ETAPAS_GERACAO,
    EXPORTAR,
    FRASE_OBRIGATORIOS,
    JUSTIFICATIVA_MAXIMA,
    MSG_409_DECISAO,
    MSG_409_EDICAO,
    MSG_409_EXPORTAR,
    MSG_409_TRANSICAO,
    MSG_ALERTA_NUMEROS,
    MSG_APROVAR,
    MSG_EM_ANDAMENTO,
    MSG_ERRO_DETALHE,
    MSG_ERRO_EXPORTAR,
    MSG_ERRO_LISTA,
    MSG_FILTRO_VAZIO,
    MSG_GERADA,
    MSG_GERANDO,
    MSG_GERAR_5XX,
    MSG_INFO_GERAR,
    MSG_LISTA_VAZIA,
    MSG_NADA_A_DECIDIR,
    MSG_NAO_ENCONTRADO,
    MSG_REGERAR,
    MSG_RN09,
    MSG_SALVAR_CONFERE,
    MSG_SEM_DIFERENCA,
    MSG_SEM_GRAFICOS,
    MSG_SEM_SNAPSHOT,
    MSG_SO_LEITURA,
    MSG_TEXTO_VAZIO,
    MSG_UMA_VERSAO,
    MSG_VERSAO_SALVA,
    MSG_VERSOES_IGUAIS,
    REGERAR,
    REPROVAR,
    SUBTITULO,
    SUCESSO,
    TEXTO_MAXIMO,
    TITULO,
    acoes_disponiveis,
    alerta_numeros,
    contar_linhas,
    erro_justificativa,
    erro_periodo,
    frase_campos,
    frase_contagem,
    linha_cartao,
    linhas_indicadores,
    linhas_versoes,
    mensagens_422,
    metadados,
    motivo_bloqueio_aprovar,
    nome_arquivo,
    periodo_curto,
    pode_editar,
    rotulo_situacao_relatorio,
    secoes_texto,
    texto_servicos,
    texto_situacoes,
    titulo_relatorio,
    visualizacoes_do_snapshot,
)
from componentes.situacao import rotulo_situacao
from componentes.texto import escapar_markdown

PARAMETRO = "relatorio"
CHAVE_FILTROS_INICIAIS = "relatorio_filtros_iniciais"  # gravada pelo dashboard (#70)
PREFIXO_DIALOGO = "rel_dlg_"
PADRAO_GERAR = f"{PREFIXO_DIALOGO}padrao"
CAMPO_PERIODO = f"{PREFIXO_DIALOGO}periodo"
CAMPO_SERVICOS = f"{PREFIXO_DIALOGO}servicos"
CAMPO_SITUACOES = f"{PREFIXO_DIALOGO}situacoes"
CAMPO_JUSTIFICATIVA = f"{PREFIXO_DIALOGO}justificativa"
PREFIXO_IDEMPOTENCIA = "rel_gerar"
AVISO = "rel_aviso"
FILTRO_SITUACAO = "rel_filtro_situacao"
PAGINA_LISTA = "rel_pagina"
BASE = "rel_editor_base"  # (id, versão) que está no editor
TEXTO_SALVO = "rel_editor_salvo"  # texto da versão aberta (para saber se há alteração não salva)
TEXTO = "rel_editor_texto"
CONFLITO = "rel_editor_conflito"  # versão atual do 409 de edição
ERRO_EDITOR = "rel_editor_erro"
DIFF = "rel_diff"
DIFF_DE = "rel_diff_de"
DIFF_PARA = "rel_diff_para"
CONFLITO_DECISAO = "rel_conflito_decisao"  # (id, versão decidida, versão atual)
EXPORTACAO = "rel_exportacao"  # {(id, versão, formato): bytes}
POR_PAGINA = 20
TODAS = "todas"
DIAS_PADRAO = 30
MSG_NAO_SALVO = "Você tem alterações não salvas no editor. Elas não entram nesta aprovação."
ROTULO_BARRA = {REPROVAR: "Reprovar...", CORRIGIR: "Pedir correção...", REGERAR: "Regerar minuta..."}


# ------------------------------------------------------------------ apoio
def _abrir(relatorio_id: str) -> None:
    st.query_params[PARAMETRO] = relatorio_id


def _voltar_lista() -> None:
    if PARAMETRO in st.query_params:
        del st.query_params[PARAMETRO]
    for chave in (BASE, TEXTO, TEXTO_SALVO, CONFLITO, ERRO_EDITOR, DIFF, CONFLITO_DECISAO):
        st.session_state.pop(chave, None)


def _limpar_dialogos() -> None:
    for chave in [str(c) for c in st.session_state if str(c).startswith(PREFIXO_DIALOGO)]:
        del st.session_state[chave]


def _abrir_dialogo(titulo: str, corpo: Callable[..., None], *args: Any) -> None:
    st.dialog(titulo, on_dismiss=_limpar_dialogos)(corpo)(*args)


def _cancelar() -> None:
    _limpar_dialogos()
    st.rerun()


def _botoes_dialogo(confirmar: str, chave: str) -> bool:
    """Cancelar ANTES de confirmar no DOM; Esc fecha sem fazer nada."""
    with st.container(horizontal=True):
        if st.button("Cancelar", key=f"{PREFIXO_DIALOGO}cancelar"):
            _cancelar()
        return st.button(confirmar, key=f"{PREFIXO_DIALOGO}{chave}", type="primary")


def _nomes_servicos() -> dict[str, str]:
    return {codigo: servico["nome"] for codigo, servico in catalogo_ou_vazio().items()}


def _rotulos_situacao_solicitacao() -> dict[str, str]:
    return {s: rotulo_situacao(s, "equipe").texto for s in SITUACOES_SOLICITACAO}


def _mostrar_situacao(situacao: str) -> None:
    rotulo = rotulo_situacao_relatorio(situacao)
    st.markdown(f"{rotulo.icone} **{rotulo.texto}**")


# ------------------------------------------------------------------ E06: gerar
def _periodo_inicial(filtros: Mapping[str, Any] | None) -> tuple[date, date]:
    """Período dos filtros do dashboard ou, sem eles, os últimos 30 dias (como o dashboard)."""
    try:
        return date.fromisoformat(str((filtros or {})["inicio"])), date.fromisoformat(
            str((filtros or {})["fim"])
        )
    except (KeyError, ValueError):
        hoje = datetime.now(FUSO_CUIABA).date()
        return hoje - timedelta(days=DIAS_PADRAO - 1), hoje


def _preparar_gerar(filtros: Mapping[str, Any] | None) -> None:
    _limpar_dialogos()
    catalogo = _nomes_servicos()
    st.session_state[PADRAO_GERAR] = {
        "periodo": _periodo_inicial(filtros),
        "servicos": [s for s in (filtros or {}).get("servicos") or [] if s in catalogo],
        "situacoes": [s for s in (filtros or {}).get("situacoes") or [] if s in SITUACOES_SOLICITACAO],
    }


def _erro_ao_gerar(erro: ErroApi) -> None:
    """Erros dentro do diálogo (ele fica aberto e a mesma chave vale para repetir)."""
    if erro.status == 422:
        st.error(mensagens_422(erro.erros, erro.mensagem_amigavel), icon=":material/error:")
    elif erro.status == 409 and erro.tipo_curto == "em-andamento":
        st.info(MSG_EM_ANDAMENTO, icon=":material/hourglass_top:")
    elif erro.tecnico:
        st.error(MSG_GERAR_5XX, icon=":material/error:")
        if erro.codigo_suporte:
            st.caption(
                f"Código para suporte: {escapar_markdown(erro.codigo_suporte)}. Informe este código em Ajuda."
            )
    else:
        st.error(texto_do_erro(erro), icon=":material/error:")


def _datas(periodo: Any) -> tuple[date | None, date | None]:
    datas = tuple(periodo) if isinstance(periodo, tuple | list) else ()
    if len(datas) == 2:
        return datas[0], datas[1]
    return None, None


def _dialogo_gerar() -> None:
    padrao = st.session_state.get(PADRAO_GERAR) or {}
    nomes = _nomes_servicos()
    st.info(MSG_INFO_GERAR, icon=":material/info:")
    st.caption(FRASE_OBRIGATORIOS)
    periodo = st.date_input(
        "Período", value=padrao.get("periodo") or (), format="DD/MM/YYYY", key=CAMPO_PERIODO
    )
    servicos = st.multiselect(
        "Serviços (opcional)",
        list(nomes),
        default=padrao.get("servicos") or [],
        key=CAMPO_SERVICOS,
        format_func=lambda codigo: nomes.get(codigo, codigo),
        placeholder="Todos os serviços",
    )
    situacoes = st.multiselect(
        "Situações das solicitações (opcional)",
        list(SITUACOES_SOLICITACAO),
        default=padrao.get("situacoes") or [],
        key=CAMPO_SITUACOES,
        format_func=lambda situacao: rotulo_situacao(situacao, "equipe").texto,
        placeholder="Todas as situações",
    )
    if not _botoes_dialogo("Gerar minuta", "gerar"):
        return
    inicio, fim = _datas(periodo)
    erro = erro_periodo(inicio, fim)
    if erro or inicio is None or fim is None:
        st.error(erro, icon=":material/error:")
        return
    corpo = corpo_relatorio(inicio, fim, servicos, situacoes)
    chave = sessao.chave_idempotencia(PREFIXO_IDEMPOTENCIA, corpo)
    try:
        with st.status("Gerando a minuta...", expanded=True) as status:
            for etapa in ETAPAS_GERACAO[:-1]:
                st.write(etapa)
            relatorio = sessao.cliente().relatorios_gerar(corpo, chave)
            st.write(ETAPAS_GERACAO[-1])
            status.update(label="Minuta pronta.", state="complete")
    except ErroApi as erro_api:
        _erro_ao_gerar(erro_api)
        return
    _limpar_dialogos()
    for sufixo in ("_chave", "_corpo_tentado"):  # o próximo pedido é outra intenção: chave nova
        st.session_state.pop(f"{PREFIXO_IDEMPOTENCIA}{sufixo}", None)
    sessao.definir_mensagem("sucesso", MSG_GERADA)
    _abrir(relatorio["id"])
    st.rerun()


def _abrir_gerar(filtros: Mapping[str, Any] | None = None) -> None:
    _preparar_gerar(filtros)
    _abrir_dialogo("Gerar minuta do relatório", _dialogo_gerar)


# ------------------------------------------------------------------ E06: lista
def _voltar_pagina_1() -> None:
    st.session_state[PAGINA_LISTA] = 1


def _cartao(resumo: Mapping[str, Any], nomes: Mapping[str, str], rotulos: Mapping[str, str]) -> None:
    with painel(f"rel_{resumo['id']}"):
        _mostrar_situacao(str(resumo.get("situacao", "")))
        st.caption(linha_cartao(resumo, nomes, rotulos))
        st.button(
            f"Abrir relatório de {escapar_markdown(periodo_curto(resumo.get('filtros') or {}))}",
            key=f"rel_abrir_{resumo['id']}",
            icon=":material/open_in_new:",
            on_click=_abrir,
            args=(resumo["id"],),
        )


def _lista(permissoes: Sequence[str]) -> None:
    with destaque():
        st.title(TITULO)
        st.write(SUBTITULO)
    mostrar_aviso(st.session_state.pop(AVISO, None))
    filtros_iniciais = st.session_state.pop(CHAVE_FILTROS_INICIAIS, None)
    gera = "relatorio:gerar" in permissoes
    with painel("rel_acoes"), st.container(horizontal=True, vertical_alignment="bottom"):
        if gera and st.button("Gerar minuta", key="rel_gerar", type="primary", icon=":material/summarize:"):
            _abrir_gerar()
        situacao = st.selectbox(
            "Situação",
            [TODAS, *SITUACOES_RELATORIO],
            key=FILTRO_SITUACAO,
            format_func=lambda s: "Todas" if s == TODAS else rotulo_situacao_relatorio(s).texto,
            on_change=_voltar_pagina_1,
        )
    if filtros_iniciais and gera:
        _abrir_gerar(filtros_iniciais)
    pagina = int(st.session_state.get(PAGINA_LISTA) or 1)
    try:
        with st.spinner("Carregando os relatórios..."):
            resposta = sessao.cliente().relatorios_listar(
                None if situacao == TODAS else situacao, pagina=pagina, por_pagina=POR_PAGINA
            )
    except ErroApi as erro:
        if erro.status in (401, 403):
            st.error(texto_do_erro(erro), icon=":material/error:")
        elif mostrar_erro(MSG_ERRO_LISTA, erro, chave="rel_tentar_lista"):
            st.rerun()
        return
    itens = resposta.get("itens") or []
    if not itens:
        st.info(MSG_LISTA_VAZIA if situacao == TODAS else MSG_FILTRO_VAZIO, icon=":material/info:")
        return
    nomes, rotulos = _nomes_servicos(), _rotulos_situacao_solicitacao()
    for resumo in itens:
        _cartao(resumo, nomes, rotulos)
    total = max(1, -(-int(resposta.get("total") or 0) // POR_PAGINA))
    if total > 1:
        st.selectbox(
            "Página da lista",
            range(1, total + 1),
            key=PAGINA_LISTA,
            format_func=lambda p: f"Página {p} de {total}",
        )


# ------------------------------------------------------------------ E07: decisões
def _concluir(texto: str) -> None:
    _limpar_dialogos()
    st.session_state.pop(CONFLITO_DECISAO, None)
    st.session_state.pop(DIFF, None)
    sessao.definir_mensagem("sucesso", texto)
    st.rerun()


def _executar(acao: str, chamada: Callable[[], Any], relatorio_id: str, versao: int | None = None) -> None:
    """Chama a API. 422 → erro no diálogo (ele fica aberto); outros erros → aviso no topo e recarrega.

    No 409 `versao-desatualizada` guarda a versão decidida e a atual para "Ver diferenças".
    """
    try:
        with st.spinner(MSG_GERANDO if acao == REGERAR else "Registrando..."):
            chamada()
    except ErroApi as erro:
        if erro.status == 422:
            st.error(mensagens_422(erro.erros, erro.mensagem_amigavel), icon=":material/error:")
            return
        versao_atual = erro.extras.get("versao_atual")
        if erro.tipo_curto == "versao-desatualizada":
            st.session_state[AVISO] = aviso("info", MSG_409_DECISAO)
            if versao and isinstance(versao_atual, int):
                st.session_state[CONFLITO_DECISAO] = (relatorio_id, versao, versao_atual)
        elif erro.status == 429:
            st.session_state[AVISO] = aviso("atencao", texto_do_erro(erro))
        else:
            st.session_state[AVISO] = aviso_do_erro(erro, MSG_409_TRANSICAO)
        _limpar_dialogos()
        st.rerun()
    _concluir(SUCESSO[acao])


def _dialogo_aprovar(relatorio_id: str, versao: int) -> None:
    if _editor_com_alteracoes(relatorio_id, versao):
        st.warning(MSG_NAO_SALVO, icon=":material/warning:")
    st.write(MSG_APROVAR)
    st.caption(MSG_RN09)
    if _botoes_dialogo("Aprovar relatório", "aprovar"):
        _executar(
            APROVAR,
            lambda: sessao.cliente().relatorios_decidir(relatorio_id, "aprovar", versao),
            relatorio_id,
            versao,
        )


def _dialogo_justificativa(relatorio_id: str, versao: int, acao: str) -> None:
    pergunta = "Por que você está reprovando?" if acao == REPROVAR else "O que precisa ser corrigido?"
    st.caption(FRASE_OBRIGATORIOS)
    texto = st.text_area(pergunta, key=CAMPO_JUSTIFICATIVA, max_chars=JUSTIFICATIVA_MAXIMA)
    confirmar = "Reprovar" if acao == REPROVAR else "Pedir correção"
    if _botoes_dialogo(confirmar, acao):
        erro = erro_justificativa(texto)
        if erro:
            st.error(erro, icon=":material/error:")
            return
        decisao = "reprovar" if acao == REPROVAR else "corrigir"
        _executar(
            acao,
            lambda: sessao.cliente().relatorios_decidir(relatorio_id, decisao, versao, texto.strip()),
            relatorio_id,
            versao,
        )


def _dialogo_regerar(relatorio_id: str) -> None:
    st.write(MSG_REGERAR)
    if _botoes_dialogo("Regerar minuta", "regerar"):
        _executar(REGERAR, lambda: sessao.cliente().relatorios_regerar(relatorio_id), relatorio_id)


# ------------------------------------------------------------------ E07: exportar
def _arquivo(relatorio: Relatorio, formato: str) -> bytes | None:
    """Bytes do arquivo da API (guardados por id, versão e formato) ou None com o aviso mostrado."""
    guardados = st.session_state.setdefault(EXPORTACAO, {})
    chave = (relatorio["id"], relatorio["versao_atual"], formato)
    if chave in guardados:
        return guardados[chave]
    try:
        with st.spinner("Preparando o arquivo..."):
            conteudo = sessao.cliente().relatorios_exportar(relatorio["id"], formato)
    except ErroApi as erro:
        if erro.status == 409:
            st.info(MSG_409_EXPORTAR, icon=":material/info:")
        elif erro.status == 422:
            st.warning(
                mensagens_422(erro.erros, erro.detail or erro.mensagem_amigavel), icon=":material/warning:"
            )
        elif mostrar_erro(MSG_ERRO_EXPORTAR, erro, chave=f"rel_tentar_{formato}"):
            st.rerun()
        return None
    guardados[chave] = conteudo
    return conteudo


def _exportar(relatorio: Relatorio) -> None:
    conteudo = _arquivo(relatorio, "md")
    with st.container(horizontal=True):
        if conteudo is not None:
            st.download_button(
                "Exportar Markdown",
                data=conteudo,
                file_name=nome_arquivo(relatorio, "md"),
                mime="text/markdown",
                type="primary",
                icon=":material/download:",
                key="rel_exportar_md",
                on_click="ignore",
            )
        pdf = st.button("Exportar PDF", key="rel_exportar_pdf", icon=":material/picture_as_pdf:")
    if not pdf:
        return
    conteudo_pdf = _arquivo(relatorio, "pdf")
    if conteudo_pdf is not None:
        st.download_button(
            "Baixar PDF",
            data=conteudo_pdf,
            file_name=nome_arquivo(relatorio, "pdf"),
            mime="application/pdf",
            icon=":material/download:",
            key="rel_baixar_pdf",
            on_click="ignore",
        )


# ------------------------------------------------------------------ E07: editor
def _editor_com_alteracoes(relatorio_id: str, versao: int) -> bool:
    if st.session_state.get(BASE) != (relatorio_id, versao) or TEXTO not in st.session_state:
        return False
    return st.session_state[TEXTO] != st.session_state.get(TEXTO_SALVO)


def _preparar_editor(relatorio: Relatorio) -> None:
    """Texto do editor = versão aberta; no 409 de edição o texto da pessoa fica (wireframe E07)."""
    atual = (relatorio["id"], relatorio["versao_atual"])
    base = st.session_state.get(BASE) if TEXTO in st.session_state else None
    if base == atual:
        return
    if base and base[0] == relatorio["id"] and st.session_state.get(CONFLITO):
        return
    st.session_state[TEXTO] = relatorio["texto_markdown"]
    st.session_state[TEXTO_SALVO] = relatorio["texto_markdown"]
    st.session_state[BASE] = atual
    for chave in (CONFLITO, ERRO_EDITOR):
        st.session_state.pop(chave, None)


def _recarregar() -> None:
    for chave in (BASE, CONFLITO, ERRO_EDITOR, DIFF, TEXTO, TEXTO_SALVO):
        st.session_state.pop(chave, None)


def _salvar(relatorio_id: str) -> None:
    texto = st.session_state.get(TEXTO) or ""
    if not texto.strip():
        st.session_state[ERRO_EDITOR] = MSG_TEXTO_VAZIO
        return
    _, versao_base = st.session_state[BASE]
    try:
        sessao.cliente().relatorios_editar(relatorio_id, versao_base, texto)
    except ErroApi as erro:
        if erro.status == 422:
            st.session_state[ERRO_EDITOR] = mensagens_422(erro.erros, erro.mensagem_amigavel)
        elif erro.tipo_curto == "versao-desatualizada":
            st.session_state[CONFLITO] = erro.extras.get("versao_atual") or True
        else:
            st.session_state[AVISO] = aviso_do_erro(erro, MSG_409_TRANSICAO)
        return
    sessao.definir_mensagem("sucesso", MSG_VERSAO_SALVA)
    for chave in (BASE, CONFLITO, ERRO_EDITOR):
        st.session_state.pop(chave, None)


def _aba_editar(relatorio: Relatorio, editar: bool) -> None:
    if not editar:
        texto = MSG_SO_LEITURA.get(relatorio["situacao"], "Você não pode editar este relatório.")
        st.info(texto, icon=":material/lock:")
        return
    relatorio_id = relatorio["id"]
    _preparar_editor(relatorio)
    conflito = st.session_state.get(CONFLITO)
    if conflito:
        st.warning(MSG_409_EDICAO, icon=":material/sync_problem:")
        with st.container(horizontal=True):
            ver = st.button("Ver diferenças", key="rel_conflito_diff", icon=":material/difference:")
            st.button("Recarregar", key="rel_recarregar", icon=":material/refresh:", on_click=_recarregar)
        if ver and isinstance(conflito, int):
            _comparar(relatorio_id, st.session_state[BASE][1], conflito)
        _mostrar_diff(relatorio_id)
    erro = st.session_state.get(ERRO_EDITOR)
    rotulo = "Texto do relatório" + (f" — erro: {erro}" if erro else "")
    st.text_area(rotulo, key=TEXTO, height=420, max_chars=TEXTO_MAXIMO)
    if erro:
        st.caption(f":material/error: Erro: {erro}")
    st.caption(MSG_SALVAR_CONFERE)
    if st.button("Salvar nova versão", key="rel_salvar", icon=":material/save:"):
        with st.spinner("Salvando nova versão..."):
            _salvar(relatorio_id)
        st.rerun()


# ------------------------------------------------------------------ E07: versões e diferenças
def _comparar(relatorio_id: str, de: int, para: int) -> None:
    try:
        with st.spinner("Comparando as versões..."):
            diff = sessao.cliente().relatorios_diff(relatorio_id, de, para)
    except ErroApi as erro:
        st.session_state[DIFF] = {"id": relatorio_id, "erro": texto_do_erro(erro)}
        return
    st.session_state[DIFF] = {
        "id": relatorio_id,
        "de": de,
        "para": para,
        "texto": str(diff.get("diff_unificado") or ""),
        "alteracoes": list(diff.get("alteracoes") or []),
    }


def _mostrar_diff(relatorio_id: str) -> None:
    diff = st.session_state.get(DIFF)
    if not diff or diff.get("id") != relatorio_id:
        return
    if diff.get("erro"):
        st.error(diff["erro"], icon=":material/error:")
        return
    st.markdown(f"**Versão {diff['de']} → versão {diff['para']}**")
    st.write(frase_contagem(*contar_linhas(diff["texto"])))  # antes do diff (AC-19)
    if diff["texto"]:
        st.code(diff["texto"], language="diff")
    else:
        st.caption(MSG_SEM_DIFERENCA)
    outros = frase_campos(diff["alteracoes"])
    if outros:
        st.caption(outros)


def _aba_versoes(relatorio_id: str, versoes: Sequence[VersaoRelatorio]) -> None:
    st.table(pd.DataFrame(linhas_versoes(versoes)), hide_index=True)
    numeros = [int(v["versao"]) for v in versoes]
    if len(numeros) < 2:
        st.caption(MSG_UMA_VERSAO)
        return
    if st.session_state.get(DIFF_DE) not in numeros:
        st.session_state[DIFF_DE] = numeros[-2]
    if st.session_state.get(DIFF_PARA) not in numeros:
        st.session_state[DIFF_PARA] = numeros[-1]
    with st.container(horizontal=True, vertical_alignment="bottom"):
        de = st.selectbox("Comparar a versão", numeros, key=DIFF_DE)
        para = st.selectbox("Comparar com a versão", numeros, key=DIFF_PARA)
        comparar = st.button("Comparar", key="rel_comparar", icon=":material/difference:")
    if comparar:
        if de == para:
            st.error(MSG_VERSOES_IGUAIS, icon=":material/error:")
        else:
            _comparar(relatorio_id, de, para)
    _mostrar_diff(relatorio_id)


# ------------------------------------------------------------------ E07: texto e dados usados
def _aba_texto(relatorio: Relatorio) -> None:
    for titulo, corpo in secoes_texto(relatorio["texto_markdown"]):
        if titulo is not None:
            st.subheader(escapar_markdown(titulo))
        if corpo.strip():
            st.text(corpo)  # minuta gerada: nunca interpretada como Markdown ou HTML


def _tabela(visualizacao: Mapping[str, Any]) -> None:
    linhas = [[escapar_markdown(c) for c in linha] for linha in linhas_formatadas(visualizacao)]
    cabecalho = [escapar_markdown(r) for r in rotulos_colunas(visualizacao)]
    st.table(pd.DataFrame(linhas, columns=cabecalho), hide_index=True)


def _visualizacao(visualizacao: Mapping[str, Any]) -> None:
    codigo = escapar_markdown(visualizacao["codigo"])
    with painel(f"rel_vis_{visualizacao['codigo']}"):
        st.subheader(f"{codigo} · {escapar_markdown(visualizacao['titulo'])}")
        if not visualizacao["linhas"]:
            st.info(SEM_DADOS, icon=":material/info:")
            return
        espec = espec_valida(visualizacao) if visualizacao["tipo"] != "tabela" else None
        if espec is None:
            _tabela(visualizacao)
            return
        resumo = resumo_grafico(visualizacao, espec)
        st.markdown(escapar_markdown(resumo))
        st.altair_chart(montar_grafico(visualizacao, espec), width="stretch", theme=None, alt=resumo)
        with st.expander(f"Dados do gráfico {codigo} (tabela)"):
            _tabela(visualizacao)


def _aba_dados(relatorio: Relatorio) -> None:
    st.caption(metadados(relatorio))
    st.subheader("Indicadores usados")
    linhas = linhas_indicadores(relatorio)
    if linhas:
        st.table(pd.DataFrame(linhas), hide_index=True)
    else:
        st.caption(MSG_SEM_SNAPSHOT)
    st.subheader("Gráficos e tabelas usados")
    visualizacoes = visualizacoes_do_snapshot(relatorio)
    if not visualizacoes:
        st.caption(MSG_SEM_GRAFICOS)
    for visualizacao in visualizacoes:
        _visualizacao(visualizacao)
    with st.expander("Dados de origem (snapshot)"):
        st.json(relatorio.get("snapshot") or {}, expanded=False)  # dados, nunca Markdown nem HTML


# ------------------------------------------------------------------ E07: barra de decisão
def _ultima_decisao(relatorio: Relatorio) -> None:
    revisao = relatorio.get("revisao") or {}
    if not revisao:
        return
    if relatorio["situacao"] == "aprovado":
        st.caption(
            escapar_markdown(
                f"Aprovado por {revisao.get('revisor', '')} em {formatar_data(revisao.get('decidido_em'))}. "
                "Versão congelada."
            )
        )
    elif revisao.get("justificativa"):
        quem = escapar_markdown(
            f"{revisao.get('revisor', '')} em {formatar_data_hora(revisao.get('decidido_em'))}"
        )
        st.caption(f"Última decisão: {quem}. Justificativa:")
        st.text(str(revisao["justificativa"]))


def _barra(relatorio: Relatorio, versoes: Sequence[VersaoRelatorio], permissoes: Sequence[str]) -> None:
    relatorio_id, versao = relatorio["id"], int(relatorio["versao_atual"])
    acoes = acoes_disponiveis(relatorio["situacao"], permissoes)
    with painel("rel_decisao"):
        st.header("Decisão")
        _ultima_decisao(relatorio)
        if not acoes:
            st.info(MSG_NADA_A_DECIDIR, icon=":material/info:")
            return
        if EXPORTAR in acoes:
            _exportar(relatorio)
            return
        motivo = None
        if APROVAR in acoes:
            usuario = sessao.usuario() or {}
            motivo = motivo_bloqueio_aprovar(relatorio, versoes, usuario.get("nome_exibicao"))
            if motivo:
                st.caption(f":material/block: {motivo}")
        with st.container(horizontal=True, key="sx_rel_barra"):
            if APROVAR in acoes and st.button(
                f"Aprovar versão {versao}...",
                key="rel_aprovar",
                type="primary",
                icon=":material/verified:",
                disabled=motivo is not None,
            ):
                _abrir_dialogo(f"Aprovar a versão {versao}?", _dialogo_aprovar, relatorio_id, versao)
            for acao in (REPROVAR, CORRIGIR):
                if acao in acoes and st.button(ROTULO_BARRA[acao], key=f"rel_{acao}"):
                    titulo = (
                        f"Reprovar a versão {versao}?"
                        if acao == REPROVAR
                        else f"Pedir correção da versão {versao}?"
                    )
                    _abrir_dialogo(titulo, _dialogo_justificativa, relatorio_id, versao, acao)
            if REGERAR in acoes and st.button(
                ROTULO_BARRA[REGERAR], key="rel_regerar", type="primary", icon=":material/autorenew:"
            ):
                _abrir_dialogo("Regerar a minuta?", _dialogo_regerar, relatorio_id)


def _conflito_da_decisao(relatorio_id: str) -> None:
    """Depois do 409 `versao-desatualizada` de uma decisão: "Ver diferenças"."""
    conflito = st.session_state.get(CONFLITO_DECISAO)
    if not conflito or conflito[0] != relatorio_id:
        st.session_state.pop(CONFLITO_DECISAO, None)
        return
    _, decidida, atual = conflito
    if st.button("Ver diferenças", key="rel_decisao_diff", icon=":material/difference:"):
        _comparar(relatorio_id, decidida, atual)
    diff = st.session_state.get(DIFF) or {}
    if diff.get("de") == decidida and diff.get("para") == atual:
        _mostrar_diff(relatorio_id)


# ------------------------------------------------------------------ E07: página
def _carregar(relatorio_id: str) -> tuple[Relatorio, list[VersaoRelatorio]] | None:
    cliente = sessao.cliente()
    try:
        with st.spinner("Carregando o relatório..."):
            return cliente.relatorios_obter(relatorio_id), list(cliente.relatorios_versoes(relatorio_id))
    except ErroApi as erro:
        if erro.status in (404, 422):
            st.warning(MSG_NAO_ENCONTRADO, icon=":material/search_off:")
        elif erro.status in (401, 403):
            st.error(texto_do_erro(erro), icon=":material/error:")
        elif mostrar_erro(MSG_ERRO_DETALHE, erro, chave="rel_tentar_detalhe"):
            st.rerun()
        return None


def _linha_situacao(relatorio: Relatorio) -> str:
    filtros = relatorio.get("filtros") or {}
    partes = [f"versão {relatorio['versao_atual']}", texto_servicos(filtros, _nomes_servicos())]
    situacoes = texto_situacoes(filtros, _rotulos_situacao_solicitacao())
    if situacoes:
        partes.append(f"situações: {situacoes}")
    return escapar_markdown(" · ".join(partes))


def _detalhe(relatorio_id: str, permissoes: Sequence[str]) -> None:
    st.button("Voltar para a lista", key="rel_voltar", icon=":material/arrow_back:", on_click=_voltar_lista)
    mostrar_aviso(st.session_state.pop(AVISO, None))
    carregado = _carregar(relatorio_id)
    if carregado is None:
        return
    relatorio, versoes = carregado
    with destaque():
        st.title(escapar_markdown(titulo_relatorio(relatorio.get("filtros") or {})))
        _mostrar_situacao(relatorio["situacao"])
        st.caption(_linha_situacao(relatorio))
    st.info(MSG_RN09, icon=":material/info:")
    if alerta_numeros(relatorio):
        st.warning(MSG_ALERTA_NUMEROS, icon=":material/warning:")
    _conflito_da_decisao(relatorio_id)
    editar = pode_editar(relatorio["situacao"], permissoes)
    with painel("rel_conteudo"):
        texto, edicao, dados, historico = st.tabs(["Texto", "Editar", "Dados usados", "Versões e diferenças"])
        with texto:
            _aba_texto(relatorio)
        with edicao:
            _aba_editar(relatorio, editar)
        with dados:
            _aba_dados(relatorio)
        with historico:
            _aba_versoes(relatorio_id, versoes)
    _barra(relatorio, versoes, permissoes)


def _pagina() -> None:
    permissoes = sessao.permissoes() or []
    relatorio_id = st.query_params.get(PARAMETRO)
    if relatorio_id:
        _detalhe(str(relatorio_id), permissoes)
    else:
        _lista(permissoes)


_pagina()
