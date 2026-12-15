"""E05 Dashboard (painel de indicadores, RF07, §8). Permissão `dashboard:ver` (só gestão).

Ordem (wireframes E05): título → subtítulo → filtros (Aplicar, Limpar) → período usado → "Gerar
relatório com estes filtros" (só com `relatorio:gerar`) → abas Resumo | Gráficos | Tabelas.

- Filtros globais (período, serviço, situação) num `st.form`: o painel só recarrega ao aplicar.
  Os mesmos filtros vão para `GET /v1/dashboard/resumo` e para cada
  `GET /v1/dashboard/visualizacoes/{codigo}`. Sem período, a API usa os últimos 30 dias e devolve o
  período efetivo, que aparece em "Período usado".
- A web NÃO calcula indicador: valor, numerador, denominador e definição vêm da API.
- Cada visualização é um `@st.fragment` com spinner e erro próprios ("Tentar de novo" recarrega só
  aquele bloco). Gráfico: resumo em texto sempre visível, gráfico Altair, "Dados do gráfico
  G1 (tabela)" com `st.table` e CSV, e o rodapé "Como é calculado". Tabela: `st.table` (paginada acima
  de 50 linhas), "Baixar CSV" e o rodapé.
- Todo texto da API passa por `escapar_markdown` (inclusive células do `st.table`, que interpreta
  Markdown). O dashboard é agregado: nenhum dado pessoal direto (RNF-LGPD-08).
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st
from cliente_api import (
    CODIGOS_GRAFICOS,
    CODIGOS_TABELAS,
    SITUACOES_SOLICITACAO,
    ErroApi,
    ResumoDashboard,
    Visualizacao,
)
from componentes import sessao
from componentes.graficos_painel import montar_grafico
from componentes.layout import mostrar_erro
from componentes.painel import (
    LIMITE_LINHAS_TABELA,
    SEM_DADOS,
    base_indicador,
    espec_valida,
    formatar_data_hora,
    formatar_indicador,
    gerar_csv,
    linhas_formatadas,
    nome_arquivo_csv,
    paginas,
    periodo_texto,
    resumo_grafico,
    rotulos_colunas,
)
from componentes.pedido import catalogo_ou_vazio
from componentes.portal import destaque, grade, painel
from componentes.situacao import rotulo_situacao
from componentes.texto import escapar_markdown

TITULO = "Dashboard"
SUBTITULO = "Números calculados a partir dos dados do protótipo. Cada indicador mostra como é calculado."
PAGINA_RELATORIO = "paginas/equipe_relatorio.py"
CHAVE_APLICADOS = "painel_filtros"  # filtros aplicados: {inicio, fim, servicos, situacoes}
CHAVE_RELATORIO = "relatorio_filtros_iniciais"  # `FiltrosIndicadores` para a tela de relatório (#71)
CAMPO_PERIODO = "painel_periodo"
CAMPO_SERVICOS = "painel_servicos"
CAMPO_SITUACOES = "painel_situacoes"
AJUDA_PERIODO = "Sem período, valem os últimos 30 dias. Só a data inicial: daquela data até hoje."
DESTAQUES = (
    "solicitacoes_recebidas",
    "respondidas",
    "em_analise",
    "aguardando_complementacao",
    "tempo_mediano_resposta",
    "taxa_aprovacao",
    "cumprimento_sla",
    "satisfacao",
)
"""Indicadores dos cartões do topo: volume, situação da fila, tempo, qualidade da revisão e satisfação."""

MSG_ERRO_RESUMO = "Não conseguimos carregar os indicadores."
MSG_ERRO_GRAFICO = "Não conseguimos carregar este gráfico."
MSG_ERRO_TABELA = "Não conseguimos carregar esta tabela."
MSG_SEM_GRAFICO = "Não foi possível desenhar este gráfico. Os dados estão na tabela abaixo."
MSG_SEM_INDICADORES = "Nenhum indicador disponível para estes filtros."
MSG_SEM_DEFINICAO = "Definição não informada pela API."


# ------------------------------------------------------------------ filtros
def _vazios() -> dict[str, Any]:
    return {"inicio": None, "fim": None, "servicos": (), "situacoes": ()}


def _aplicados() -> dict[str, Any]:
    return st.session_state.get(CHAVE_APLICADOS) or _vazios()


def _aplicar() -> None:
    periodo = tuple(st.session_state.get(CAMPO_PERIODO) or ())
    st.session_state[CHAVE_APLICADOS] = {
        "inicio": periodo[0] if len(periodo) > 0 else None,
        "fim": periodo[1] if len(periodo) > 1 else None,
        "servicos": tuple(st.session_state.get(CAMPO_SERVICOS) or ()),
        "situacoes": tuple(st.session_state.get(CAMPO_SITUACOES) or ()),
    }


def _limpar() -> None:
    st.session_state[CHAVE_APLICADOS] = _vazios()
    st.session_state[CAMPO_PERIODO] = ()
    st.session_state[CAMPO_SERVICOS] = []
    st.session_state[CAMPO_SITUACOES] = []


def _formulario_filtros() -> None:
    catalogo = catalogo_ou_vazio()
    with painel("filtros"), st.form("filtros", border=False):
        st.subheader("Filtros")
        st.date_input("Período", value=(), format="DD/MM/YYYY", key=CAMPO_PERIODO, help=AJUDA_PERIODO)
        st.multiselect(
            "Serviço",
            list(catalogo),
            key=CAMPO_SERVICOS,
            format_func=lambda codigo: catalogo[codigo]["nome"] if codigo in catalogo else codigo,
            placeholder="Todos",
        )
        st.multiselect(
            "Situação",
            list(SITUACOES_SOLICITACAO),
            key=CAMPO_SITUACOES,
            format_func=lambda situacao: rotulo_situacao(situacao, "equipe").texto,
            placeholder="Todas",
        )
        with st.container(horizontal=True, key="sx_filtros_acoes"):
            st.form_submit_button("Aplicar filtros", type="primary", on_click=_aplicar)
            st.form_submit_button("Limpar filtros", on_click=_limpar)


def _argumentos(filtros: dict[str, Any]) -> dict[str, Any]:
    return {
        "inicio": filtros["inicio"],
        "fim": filtros["fim"],
        "servicos": list(filtros["servicos"]),
        "situacoes": list(filtros["situacoes"]),
    }


# ------------------------------------------------------------------ cabeçalho e resumo
def _periodo_usado(resumo: ResumoDashboard) -> None:
    st.caption(
        f"Período usado: {escapar_markdown(periodo_texto(resumo['filtros']))} · dados de "
        f"{escapar_markdown(formatar_data_hora(resumo['gerado_em']))} · versão dos dados "
        f"{escapar_markdown(resumo['versao_dados'])}"
    )


def _botao_relatorio(resumo: ResumoDashboard) -> None:
    if "relatorio:gerar" not in (sessao.permissoes() or []):
        return
    if st.button(
        "Gerar relatório com estes filtros", icon=":material/summarize:", key="painel_gerar_relatorio"
    ):
        st.session_state[CHAVE_RELATORIO] = dict(resumo["filtros"])
        st.switch_page(PAGINA_RELATORIO)


def _cartoes(indicadores: list[Any], prefixo: str) -> None:
    with grade(prefixo):
        for posicao, indicador in enumerate(indicadores):
            with painel(f"{prefixo}_{posicao}"):
                st.metric(escapar_markdown(indicador["nome"]), formatar_indicador(indicador), delta=None)
                base = base_indicador(indicador)
                if base:
                    st.caption(escapar_markdown(base))


def _indicadores(resumo: ResumoDashboard) -> None:
    """Os indicadores de :data:`DESTAQUES` primeiro, na ordem da gestão; os demais num bloco recolhível."""
    indicadores = resumo["indicadores"]
    if not indicadores:
        st.info(MSG_SEM_INDICADORES, icon=":material/info:")
        return
    por_codigo = {i["codigo"]: i for i in indicadores}
    principais = [por_codigo[c] for c in DESTAQUES if c in por_codigo]
    outros = [i for i in indicadores if i["codigo"] not in DESTAQUES]
    _cartoes(principais or outros, "indicadores")
    if principais and outros:
        with st.expander(f"Outros indicadores ({len(outros)})"):
            _cartoes(outros, "indicadores_outros")
    with st.expander("Como cada indicador é calculado"):
        for indicador in indicadores:
            definicao = indicador.get("definicao") or MSG_SEM_DEFINICAO
            st.markdown(f"**{escapar_markdown(indicador['nome'])}**: {escapar_markdown(definicao)}")


# ------------------------------------------------------------------ visualizações
def _tabela(visualizacao: Visualizacao, chave: str) -> None:
    """`st.table` com células formatadas e escapadas; acima de 50 linhas, paginada."""
    linhas = [[escapar_markdown(c) for c in linha] for linha in linhas_formatadas(visualizacao)]
    cabecalho = [escapar_markdown(r) for r in rotulos_colunas(visualizacao)]
    total = paginas(len(linhas))
    inicio = 0
    if total > 1:
        pagina = st.selectbox(
            f"Página da tabela {chave}",
            range(1, total + 1),
            key=f"painel_pagina_{chave}",
            format_func=lambda p: f"Página {p} de {total}",
        )
        inicio = (pagina - 1) * LIMITE_LINHAS_TABELA
        fim = min(inicio + LIMITE_LINHAS_TABELA, len(linhas))
        st.caption(f"Linhas {inicio + 1} a {fim} de {len(linhas)}. O CSV traz todas.")
    pedaco = linhas[inicio : inicio + LIMITE_LINHAS_TABELA]
    st.table(pd.DataFrame(pedaco, columns=cabecalho), hide_index=True)


def _baixar_csv(visualizacao: Visualizacao, chave: str) -> None:
    st.download_button(
        f"Baixar CSV de {escapar_markdown(visualizacao['codigo'])}",
        data=gerar_csv(visualizacao),
        file_name=nome_arquivo_csv(visualizacao),
        mime="text/csv",
        icon=":material/download:",
        key=f"painel_csv_{chave}",
        on_click="ignore",
    )


def _rodape(visualizacao: Visualizacao) -> None:
    definicao = visualizacao.get("definicao") or MSG_SEM_DEFINICAO
    st.caption(f"Como é calculado: {escapar_markdown(definicao)}")
    st.caption(
        f"Período: {escapar_markdown(periodo_texto(visualizacao['filtros']))} · versão dos dados "
        f"{escapar_markdown(visualizacao['versao_dados'])}"
    )


def _carregar(codigo: str, filtros: dict[str, Any], mensagem: str) -> Visualizacao | None:
    try:
        with st.spinner("Carregando..."):
            return sessao.cliente().dashboard_visualizacao(codigo, **_argumentos(filtros))
    except ErroApi as erro:
        mostrar_erro(mensagem, erro, chave=f"painel_tentar_{codigo}")  # o clique reexecuta só o bloco
        return None


def _titulo(codigo: str, visualizacao: Visualizacao) -> None:
    st.subheader(f"{escapar_markdown(codigo)} · {escapar_markdown(visualizacao['titulo'])}")


@st.fragment
def _bloco_grafico(codigo: str, filtros: dict[str, Any]) -> None:
    with painel(f"vis_{codigo}"):
        visualizacao = _carregar(codigo, filtros, MSG_ERRO_GRAFICO)
        if visualizacao is None:
            return
        _titulo(codigo, visualizacao)
        if not visualizacao["linhas"]:
            st.info(SEM_DADOS, icon=":material/info:")
        elif (espec := espec_valida(visualizacao)) is None:
            st.warning(MSG_SEM_GRAFICO, icon=":material/warning:")
            _tabela(visualizacao, codigo)
            _baixar_csv(visualizacao, codigo)
        else:
            resumo = resumo_grafico(visualizacao, espec)
            st.markdown(escapar_markdown(resumo))
            st.altair_chart(montar_grafico(visualizacao, espec), width="stretch", theme=None, alt=resumo)
            with st.expander(f"Dados do gráfico {escapar_markdown(codigo)} (tabela)"):
                _tabela(visualizacao, codigo)
                _baixar_csv(visualizacao, codigo)
        _rodape(visualizacao)


@st.fragment
def _bloco_tabela(codigo: str, filtros: dict[str, Any]) -> None:
    with painel(f"vis_{codigo}"):
        visualizacao = _carregar(codigo, filtros, MSG_ERRO_TABELA)
        if visualizacao is None:
            return
        _titulo(codigo, visualizacao)
        if not visualizacao["linhas"]:
            st.info(SEM_DADOS, icon=":material/info:")
        else:
            _tabela(visualizacao, codigo)
            _baixar_csv(visualizacao, codigo)
        _rodape(visualizacao)


# ------------------------------------------------------------------ página
def _carregar_resumo(filtros: dict[str, Any]) -> tuple[ResumoDashboard | None, bool]:
    """(resumo, continuar). O painel para (sem os 12 blocos) quando nada adiantaria repetir:

    - 422: filtro recusado, mensagem junto do filtro;
    - 401/403: sessão encerrada ou sem permissão, a mensagem amigável uma vez, sem "Tentar de novo".
    """
    try:
        with st.spinner("Carregando os indicadores..."):
            return sessao.cliente().dashboard_resumo(**_argumentos(filtros)), True
    except ErroApi as erro:
        if erro.status == 422:
            for mensagem in [e.get("mensagem", "") for e in erro.erros] or [erro.mensagem_amigavel]:
                st.error(escapar_markdown(mensagem), icon=":material/error:")
            return None, False
        if erro.status in (401, 403):
            st.error(erro.mensagem_amigavel, icon=":material/error:")
            return None, False
        if mostrar_erro(MSG_ERRO_RESUMO, erro, chave="painel_tentar_resumo"):
            st.rerun()
        return None, True


def _pagina() -> None:
    with destaque():
        st.title(TITULO)
        st.write(SUBTITULO)
    _formulario_filtros()
    filtros = _aplicados()
    resumo, continuar = _carregar_resumo(filtros)
    if not continuar:
        return
    if resumo is not None:
        _periodo_usado(resumo)
        _botao_relatorio(resumo)
    aba_geral, aba_tabelas = st.tabs(["Visão geral", "Tabelas"])
    with aba_geral:
        if resumo is not None:
            _indicadores(resumo)
        else:
            st.info(MSG_SEM_INDICADORES, icon=":material/info:")
        for codigo in CODIGOS_GRAFICOS:
            _bloco_grafico(codigo, filtros)
    with aba_tabelas:
        for codigo in CODIGOS_TABELAS:
            _bloco_tabela(codigo, filtros)


_pagina()
