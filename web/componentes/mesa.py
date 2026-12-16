"""Mesa de revisão (E03) e decisões (E04) da página Fila (#69). Renderização Streamlit.

As regras ficam em `componentes/revisao.py` (puro). Aqui:

- coluna do pedido (como na #68) com "Ver CPF completo..." (`cpf:ver_completo`, se a API tiver);
- abas da minuta: Minuta (texto; editor e "Salvar nova versão" com `minuta:editar` nas situações
  editáveis), Fontes, Dicionário, Versões e diferenças (diff entre duas versões), Histórico;
- barra de decisão com um diálogo (`st.dialog`) por ação: Aprovar, Reprovar, Pedir correção,
  Pedir complementação, Regerar com IA, Tentar processar de novo. "Aprovar" segue `pode_aprovar` da
  API e o motivo aparece em texto ANTES da barra (wireframes §1.5, item 13). Regerar e Tentar de
  novo não mandam orientação (a API ainda dá 422, #256) e, depois do 202, a mesa fica aberta em
  "Em processamento" com o botão "Atualizar" (a nova minuta chega em alguns segundos).

A web nunca decide: cada ação chama a API, que confere permissão, versão, segregação de funções e
transição; os 403/409/422 voltam como aviso. Texto da API vai em `st.text`, `st.code`, `st.json` ou
escapado. O CPF completo só aparece dentro do diálogo e não vai para `st.session_state`.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

import streamlit as st
from cliente_api import ErroApi, ItemRevisao

from componentes import sessao
from componentes.entrada import aviso
from componentes.fila import (
    EXTRACAO,
    MSG_DESCRICAO_OCULTA,
    MSG_MASCARADOS,
    MSG_SEM_ANEXOS,
    MSG_SEM_DADOS,
    MSG_SEM_FONTES,
    MSG_SEM_MINUTA,
    ORIGEM_VERSAO,
    RESULTADO_PROPOSTO,
    linha_verificacao,
    linhas_dados_extraidos,
    rotulo_pendencia_equipe,
    rotulo_situacao_equipe,
    rotulos_trechos,
    tipo_curto,
    ve_conteudo,
)
from componentes.pedido import aviso_do_erro, texto_do_erro
from componentes.portal import painel
from componentes.revisao import (
    APROVAR,
    CODIGOS_COMPLEMENTACAO,
    COMENTARIO_MAXIMO,
    COMPLEMENTAR,
    CORRIGIR,
    FRASE_OBRIGATORIOS,
    MENSAGEM_MAXIMA,
    MINUTA_MAXIMA,
    MOTIVO_CPF_MAXIMO,
    MSG_409_DECISAO,
    MSG_409_EDICAO,
    MSG_409_REPROCESSAMENTO,
    MSG_409_TRANSICAO,
    MSG_EDITE_NA_MINUTA,
    MSG_EM_PROCESSAMENTO,
    MSG_MINUTA_VAZIA,
    MSG_NADA_A_DECIDIR,
    MSG_REGERAR_SEM_ORIENTACAO,
    MSG_SEM_DIFERENCA,
    MSG_SEM_VERSOES,
    MSG_UMA_VERSAO,
    MSG_VERSOES_IGUAIS,
    REGERAR,
    REPROCESSAR,
    REPROVAR,
    SUCESSO,
    acoes_disponiveis,
    campos_alterados,
    diff_texto,
    erro_motivo_cpf,
    frase_campos,
    linhas_versoes,
    montar_edicao,
    montar_pendencias,
    pode_editar,
    texto_execucao,
)
from componentes.revisao_comum import (
    JUSTIFICATIVA_MAXIMA,
    botoes_dialogo,
    contar_linhas,
    erro_justificativa,
    frase_contagem,
    mensagens_422,
)
from componentes.solicitacoes import ROTULO_PENDENCIA, data_br, data_hora_br, tamanho_legivel, url_publicavel
from componentes.texto import escapar_markdown

AVISO = "fila_aviso"  # aviso do topo da E02/E03 (o mesmo da página)
TEXTO = "mesa_texto"
BASE = "mesa_base"  # (protocolo, versão) de onde o texto do editor saiu
CONFLITO = "mesa_conflito"  # versão atual no 409 `versao-desatualizada` da edição
PUBLICAR_PENDENCIAS = "mesa_publicar_pendencias"
COMENTARIO = "mesa_comentario"
ERRO_EDITOR = "mesa_erro_editor"
DIFF = "mesa_diff"  # último diff pedido: {protocolo, de, para, texto, alteracoes}
DIFF_DE = "mesa_diff_de"
DIFF_PARA = "mesa_diff_para"
PENDENCIAS_N = "mesa_pendencias_n"
CONFLITO_DECISAO = "mesa_conflito_decisao"  # (protocolo, versão decidida, versão atual) do 409
PREFIXO_DIALOGO = "mesa_dlg_"
FECHAR_CPF = f"{PREFIXO_DIALOGO}fechar_cpf"  # marca do "Fechar" (apagada com os diálogos)
MSG_NAO_SALVO = "Você tem alterações não salvas no editor. Elas não entram nesta aprovação."
ROTULO_BARRA = {
    REPROVAR: "Reprovar...",
    CORRIGIR: "Pedir correção...",
    COMPLEMENTAR: "Pedir complementação...",
    REGERAR: "Regerar com IA...",
    REPROCESSAR: "Tentar processar de novo...",
}


# ------------------------------------------------------------------ apoio
def _voltar_para_a_fila() -> None:
    if "protocolo" in st.query_params:
        del st.query_params["protocolo"]


def _limpar_dialogos() -> None:
    for chave in [str(c) for c in st.session_state if str(c).startswith(PREFIXO_DIALOGO)]:
        del st.session_state[chave]
    st.session_state.pop(PENDENCIAS_N, None)


def _aviso_do_erro(
    erro: ErroApi, texto_409_versao: str, texto_409_transicao: str = MSG_409_TRANSICAO
) -> tuple[str, str, str]:
    """Aviso do topo para 403/409/429/5xx (o 422 fica no próprio formulário)."""
    if erro.status == 429:
        return aviso("atencao", texto_do_erro(erro))
    texto = texto_409_versao if erro.tipo_curto == "versao-desatualizada" else texto_409_transicao
    return aviso_do_erro(erro, texto)


def _concluir(acao: str, voltar: bool = True) -> None:
    """Depois da ação: resultado no topo (fixo + toast) e volta para a fila (wireframes E04).

    `voltar=False` (Regerar e Tentar de novo) mantém a mesa aberta, já em "Em processamento".
    """
    _limpar_dialogos()
    st.session_state.pop(CONFLITO_DECISAO, None)
    sessao.definir_mensagem("sucesso", SUCESSO[acao])
    if voltar:
        _voltar_para_a_fila()
    st.rerun()


def _executar(
    acao: str,
    chamada: Any,
    texto_409_versao: str = MSG_409_DECISAO,
    protocolo: str | None = None,
    versao: int | None = None,
    texto_409_transicao: str = MSG_409_TRANSICAO,
    voltar: bool = True,
) -> None:
    """Chama a API. 422 → erro no diálogo (ele fica aberto); outros erros → aviso e recarrega a mesa.

    No 409 `versao-desatualizada` guarda a versão decidida e a atual para "Ver diferenças".
    """
    try:
        with st.spinner("Registrando..."):
            chamada()
    except ErroApi as erro:
        if erro.status == 422:
            st.error(mensagens_422(erro.erros, erro.mensagem_amigavel), icon=":material/error:")
            return
        st.session_state[AVISO] = _aviso_do_erro(erro, texto_409_versao, texto_409_transicao)
        _limpar_dialogos()
        atual = erro.extras.get("versao_atual")
        if erro.tipo_curto == "versao-desatualizada" and protocolo and versao and isinstance(atual, int):
            st.session_state[CONFLITO_DECISAO] = (protocolo, versao, atual)
        st.rerun()
    _concluir(acao, voltar)


def _cancelar() -> None:
    _limpar_dialogos()
    st.rerun()


def _botoes_dialogo(confirmar: str, chave: str) -> bool:
    """`botoes_dialogo` com o prefixo e a limpeza dos diálogos desta tela."""
    return botoes_dialogo(confirmar, chave, prefixo=PREFIXO_DIALOGO, ao_cancelar=_cancelar)


# ------------------------------------------------------------------ diálogos (E04)
def _editor_com_alteracoes(protocolo: str, versao: int, minuta: str) -> bool:
    """True se o editor desta versão tem texto diferente da minuta salva."""
    if st.session_state.get(BASE) != (protocolo, versao) or TEXTO not in st.session_state:
        return False
    return st.session_state[TEXTO] != minuta


def _dialogo_aprovar(protocolo: str, versao: int, minuta: str) -> None:
    if _editor_com_alteracoes(protocolo, versao, minuta):
        st.warning(MSG_NAO_SALVO, icon=":material/warning:")
    st.write("A resposta será publicada ao solicitante e ele vai receber um e-mail.")
    st.write("Depois de aprovar, qualquer mudança cria uma nova versão que precisa de nova aprovação.")
    if _botoes_dialogo("Aprovar e publicar", "aprovar"):
        _executar(
            APROVAR,
            lambda: sessao.cliente().revisao_decidir(protocolo, "aprovar", versao),
            protocolo=protocolo,
            versao=versao,
        )


def _dialogo_justificativa(protocolo: str, versao: int, acao: str) -> None:
    """Reprovar e Pedir correção: justificativa obrigatória (o solicitante não vê)."""
    pergunta = "Por que você está reprovando?" if acao == REPROVAR else "O que precisa ser corrigido?"
    st.caption(FRASE_OBRIGATORIOS)
    texto = st.text_area(
        f"{pergunta} (o solicitante não vê este texto)",
        key=f"{PREFIXO_DIALOGO}justificativa",
        max_chars=JUSTIFICATIVA_MAXIMA,
    )
    st.write('O pedido vai para "Em correção".')
    confirmar = "Reprovar" if acao == REPROVAR else "Pedir correção"
    if _botoes_dialogo(confirmar, acao):
        erro = erro_justificativa(texto)
        if erro:
            st.error(erro, icon=":material/error:")
            return
        decisao = "reprovar" if acao == REPROVAR else "corrigir"
        _executar(
            acao,
            lambda: sessao.cliente().revisao_decidir(protocolo, decisao, versao, texto.strip()),
            protocolo=protocolo,
            versao=versao,
        )


def _adicionar_pendencia() -> None:
    st.session_state[PENDENCIAS_N] = st.session_state.get(PENDENCIAS_N, 1) + 1


def _dialogo_complementar(protocolo: str, versao: int) -> None:
    st.caption(FRASE_OBRIGATORIOS)
    st.markdown("**O que falta**")
    linhas = []
    for numero in range(1, st.session_state.get(PENDENCIAS_N, 1) + 1):
        codigo = st.selectbox(
            f"Tipo da pendência {numero}",
            CODIGOS_COMPLEMENTACAO,
            format_func=lambda c: ROTULO_PENDENCIA[c],
            key=f"{PREFIXO_DIALOGO}tipo_{numero}",
        )
        detalhe = st.text_input(
            f"Detalhe da pendência {numero} (o solicitante vai ler)",
            key=f"{PREFIXO_DIALOGO}detalhe_{numero}",
            max_chars=2000,
        )
        linhas.append((codigo, detalhe))
    st.button(
        "Adicionar outra pendência",
        key=f"{PREFIXO_DIALOGO}mais",
        icon=":material/add:",
        on_click=_adicionar_pendencia,
    )
    mensagem = st.text_area(
        "Mensagem ao solicitante (opcional; ele vai ler)",
        key=f"{PREFIXO_DIALOGO}mensagem",
        max_chars=MENSAGEM_MAXIMA,
    )
    st.caption("Prazo: calculado pelo sistema conforme o serviço.")
    if _botoes_dialogo("Pedir complementação", "complementar"):
        pendencias, erro = montar_pendencias(linhas)
        if erro:
            st.error(erro, icon=":material/error:")
            return
        texto = (mensagem or "").strip() or None
        _executar(
            COMPLEMENTAR,
            lambda: sessao.cliente().revisao_pedir_complementacao(protocolo, versao, pendencias, texto),  # type: ignore[arg-type]
            protocolo=protocolo,
            versao=versao,
        )


def _reprocessar(acao: str, protocolo: str) -> None:
    """`POST .../reprocessamento` SEM orientação (a API dá 422 com ela, #256); a mesa fica aberta."""
    _executar(
        acao,
        lambda: sessao.cliente().revisao_reprocessar(protocolo),
        texto_409_transicao=MSG_409_REPROCESSAMENTO,
        voltar=False,
    )


def _dialogo_regerar(protocolo: str) -> None:
    st.write("O pedido volta ao processamento e a IA prepara uma nova versão da minuta.")
    st.info(MSG_REGERAR_SEM_ORIENTACAO, icon=":material/info:")
    if _botoes_dialogo("Regerar", "regerar"):
        _reprocessar(REGERAR, protocolo)


def _dialogo_reprocessar(protocolo: str) -> None:
    st.write("O processamento falhou. Vamos tentar de novo a partir da última etapa concluída.")
    if _botoes_dialogo("Tentar de novo", "reprocessar"):
        _reprocessar(REPROCESSAR, protocolo)


def _fechar_cpf() -> None:
    st.session_state[FECHAR_CPF] = True


def _dialogo_cpf(protocolo: str) -> None:
    """O CPF fica só nesta execução do diálogo: nada vai para `st.session_state` (contrato).

    "Fechar" grava uma marca no clique; na execução seguinte do diálogo a marca fecha tudo.
    """
    if st.session_state.get(FECHAR_CPF):
        _limpar_dialogos()
        st.rerun()
    motivo = st.text_area(
        "Por que você precisa do CPF completo? (mínimo 10 caracteres)",
        key=f"{PREFIXO_DIALOGO}motivo_cpf",
        max_chars=MOTIVO_CPF_MAXIMO,
    )
    st.info(
        'Este acesso fica registrado e aparece para o titular em "Quem acessou meus dados".',
        icon=":material/info:",
    )
    if not _botoes_dialogo("Mostrar CPF", "cpf"):
        return
    erro = erro_motivo_cpf(motivo)
    if erro:
        st.error(erro, icon=":material/error:")
        return
    try:
        with st.spinner("Buscando o CPF..."):
            cpf = sessao.cliente().revisao_ver_cpf(protocolo, motivo.strip())
    except ErroApi as falha:
        texto = mensagens_422(falha.erros, falha.mensagem_amigavel) if falha.status == 422 else None
        st.error(texto or escapar_markdown(falha.mensagem_amigavel), icon=":material/error:")
        return
    st.text(f"CPF: {cpf}")
    st.button("Fechar", key=f"{PREFIXO_DIALOGO}fechar", on_click=_fechar_cpf)


def _abrir_dialogo(titulo: str, corpo: Any, *args: Any) -> None:
    st.dialog(titulo, on_dismiss=_limpar_dialogos)(corpo)(*args)


# ------------------------------------------------------------------ coluna do pedido
def _linha_pendencia(pendencia: Mapping[str, Any]) -> str:
    linha = f"- **{rotulo_pendencia_equipe(str(pendencia.get('codigo')))}:** "
    linha += escapar_markdown(str(pendencia.get("descricao", "")))
    prazo = data_br(pendencia.get("prazo"))
    return linha + (f" — até {prazo}" if prazo else "")


def coluna_pedido(mesa: ItemRevisao, permissoes: Collection[str], cpf_disponivel: bool) -> None:
    """Pedido, solicitante (com "Ver CPF completo..."), dados extraídos, verificações, pendências, anexos."""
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
        ver_cpf = cpf_disponivel and "cpf:ver_completo" in permissoes
        if ver_cpf and st.button("Ver CPF completo...", key="mesa_ver_cpf", icon=":material/badge:"):
            _abrir_dialogo("Ver CPF completo", _dialogo_cpf, solicitacao["protocolo"])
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


# ------------------------------------------------------------------ aba Minuta
def _versao_atual(mesa: ItemRevisao) -> str | None:
    versao = mesa["dicionario"].get("versao")
    escolhida = next((v for v in mesa["versoes"] if v["versao"] == versao), None)
    if escolhida is None and mesa["versoes"]:
        escolhida = mesa["versoes"][-1]
    if escolhida is None:
        return None
    origem = ORIGEM_VERSAO.get(escolhida["origem"], escapar_markdown(str(escolhida["origem"])))
    return f"Versão {escolhida['versao']} · {origem} · {data_hora_br(escolhida['criada_em'])}"


def _preparar_editor(protocolo: str, versao: int, minuta: str, campos_publicos: Collection[str]) -> None:
    """Texto do editor = minuta da versão aberta; no 409 de edição o texto da pessoa fica."""
    base = st.session_state.get(BASE)
    if TEXTO not in st.session_state:  # o Streamlit apaga o valor do campo ao sair da página
        base = None
    if base == (protocolo, versao):
        return
    if base and base[0] == protocolo and st.session_state.get(CONFLITO):
        return  # 409 `versao-desatualizada`: o texto digitado fica (wireframes E03)
    st.session_state[TEXTO] = minuta
    st.session_state[PUBLICAR_PENDENCIAS] = "pendencias" in campos_publicos
    st.session_state[COMENTARIO] = ""
    st.session_state[BASE] = (protocolo, versao)
    for chave in (CONFLITO, ERRO_EDITOR):
        st.session_state.pop(chave, None)


def _recarregar() -> None:
    """Descarta o texto e abre a versão mais nova (409 de edição)."""
    for chave in (BASE, CONFLITO, ERRO_EDITOR, DIFF):
        st.session_state.pop(chave, None)


def _salvar(protocolo: str) -> None:
    texto = st.session_state.get(TEXTO) or ""
    if not texto.strip():
        st.session_state[ERRO_EDITOR] = MSG_MINUTA_VAZIA
        return
    _, versao_base = st.session_state[BASE]
    corpo = montar_edicao(
        versao_base, texto, bool(st.session_state.get(PUBLICAR_PENDENCIAS)), st.session_state.get(COMENTARIO)
    )
    try:
        nova = sessao.cliente().revisao_criar_versao(protocolo, corpo)  # type: ignore[arg-type]
    except ErroApi as erro:
        if erro.status == 422:
            st.session_state[ERRO_EDITOR] = mensagens_422(erro.erros, erro.mensagem_amigavel)
        elif erro.tipo_curto == "versao-desatualizada":
            st.session_state[CONFLITO] = erro.extras.get("versao_atual") or True
            st.session_state[AVISO] = aviso("info", MSG_409_EDICAO)
        else:
            st.session_state[AVISO] = _aviso_do_erro(erro, MSG_409_EDICAO)
        return
    numero = nova["dicionario"].get("versao")
    sessao.definir_mensagem("sucesso", f"Versão {numero} salva. Você passou a ser o último editor.")
    for chave in (BASE, CONFLITO, ERRO_EDITOR):
        st.session_state.pop(chave, None)


def _editor(mesa: ItemRevisao) -> None:
    protocolo = mesa["solicitacao"]["protocolo"]
    dicionario = mesa["dicionario"]
    versao = int(dicionario.get("versao") or 1)
    _preparar_editor(
        protocolo, versao, dicionario.get("minuta_resposta") or "", dicionario.get("campos_publicos") or []
    )
    conflito = st.session_state.get(CONFLITO)
    if conflito:
        st.warning(MSG_409_EDICAO, icon=":material/sync_problem:")
        with st.container(horizontal=True):
            if st.button("Ver diferenças", key="mesa_conflito_diff") and isinstance(conflito, int):
                _comparar(protocolo, st.session_state[BASE][1], conflito)
            st.button("Recarregar", key="mesa_recarregar", on_click=_recarregar)
        _mostrar_diff(protocolo)
    erro = st.session_state.get(ERRO_EDITOR)
    rotulo = "Texto da resposta ao solicitante" + (f" — erro: {erro}" if erro else "")
    st.text_area(rotulo, key=TEXTO, height=260, max_chars=MINUTA_MAXIMA)
    if erro:
        st.caption(f":material/error: Erro: {erro}")
    st.checkbox("Publicar também as pendências", key=PUBLICAR_PENDENCIAS)
    st.text_input("Comentário da edição (interno, opcional)", key=COMENTARIO, max_chars=COMENTARIO_MAXIMO)
    if st.button("Salvar nova versão", key="mesa_salvar", icon=":material/save:"):
        with st.spinner("Salvando nova versão..."):
            _salvar(protocolo)
        st.rerun()


def _aba_minuta(mesa: ItemRevisao, editar: bool) -> None:
    dicionario = mesa["dicionario"]
    minuta = dicionario.get("minuta_resposta") or ""
    resultado = dicionario.get("resultado_proposto")
    if resultado:
        texto = RESULTADO_PROPOSTO.get(resultado, escapar_markdown(str(resultado)))
        st.markdown(f"**Resultado proposto:** {texto}")
    versao = _versao_atual(mesa)
    if versao:
        st.caption(versao)
    if not minuta.strip() and not mesa["versoes"]:
        st.info(MSG_SEM_MINUTA, icon=":material/hourglass_top:")
    elif editar:
        _editor(mesa)
    else:
        st.markdown("**Texto da resposta ao solicitante**")
        st.text(minuta)  # texto gerado ou editado: nunca interpretado como Markdown


def _aba_fontes(mesa: ItemRevisao) -> None:
    dicionario = mesa["dicionario"]
    fontes = dicionario.get("fontes") or []
    if not fontes and (dicionario.get("minuta_resposta") or "").strip():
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


def _aba_dicionario(mesa: ItemRevisao) -> None:
    dicionario = mesa["dicionario"]
    execucao = texto_execucao(dicionario.get("execucao"))
    if execucao:
        st.caption(execucao)
    st.json(dicionario, expanded=False)  # dados, nunca Markdown nem HTML


# ------------------------------------------------------------------ aba Versões e diferenças
def _comparar(protocolo: str, de: int, para: int) -> None:
    """Diff da API (`GET .../diff`) ou, sem ele, calculado na web a partir das duas versões."""
    cliente = sessao.cliente()
    try:
        with st.spinner("Comparando as versões..."):
            if cliente.diff_disponivel:
                diff = cliente.revisao_diff(protocolo, de, para)
                texto, alteracoes = diff.get("diff_unificado") or "", list(diff.get("alteracoes") or [])
            else:
                antes = cliente.revisao_obter_versao(protocolo, de)
                depois = cliente.revisao_obter_versao(protocolo, para)
                texto = diff_texto(
                    str(antes.get("minuta_resposta") or ""),
                    str(depois.get("minuta_resposta") or ""),
                    de,
                    para,
                )
                alteracoes = campos_alterados(antes, depois)
    except ErroApi as erro:
        st.session_state[DIFF] = {"protocolo": protocolo, "erro": escapar_markdown(erro.mensagem_amigavel)}
        return
    st.session_state[DIFF] = {
        "protocolo": protocolo,
        "de": de,
        "para": para,
        "texto": texto,
        "alteracoes": alteracoes,
    }


def _mostrar_diff(protocolo: str) -> None:
    diff = st.session_state.get(DIFF)
    if not diff or diff.get("protocolo") != protocolo:
        return
    if diff.get("erro"):
        st.error(diff["erro"], icon=":material/error:")
        return
    st.markdown(f"**Versão {diff['de']} → versão {diff['para']}**")
    adicionadas, removidas = contar_linhas(diff["texto"])
    st.write(frase_contagem(adicionadas, removidas))  # antes do diff (AC-19)
    if diff["texto"]:
        st.code(diff["texto"], language="diff")
    else:
        st.caption(MSG_SEM_DIFERENCA)
    st.caption(frase_campos(diff["alteracoes"]))


def _aba_versoes(mesa: ItemRevisao) -> None:
    protocolo = mesa["solicitacao"]["protocolo"]
    versoes = mesa["versoes"]
    if not versoes:
        st.caption(MSG_SEM_VERSOES)
        return
    st.table(linhas_versoes(versoes), hide_index=True)
    numeros = [v["versao"] for v in versoes]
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
        comparar = st.button("Comparar", key="mesa_comparar", icon=":material/difference:")
    if comparar:
        if de == para:
            st.error(MSG_VERSOES_IGUAIS, icon=":material/error:")
        else:
            _comparar(protocolo, de, para)
    _mostrar_diff(protocolo)


def _aba_historico(mesa: ItemRevisao) -> None:
    eventos = sorted(mesa["solicitacao"].get("linha_do_tempo") or [], key=lambda e: e["quando"])
    linhas = []
    for evento in eventos:
        rotulo = rotulo_situacao_equipe(evento["situacao"])
        linha = f"- {rotulo.icone} **{rotulo.texto}** — {data_hora_br(evento['quando'])}"
        if evento.get("descricao_publica"):
            linha += f" — {escapar_markdown(evento['descricao_publica'])}"
        linhas.append(linha)
    st.markdown("\n".join(linhas) if linhas else "Sem eventos.")


def coluna_minuta(mesa: ItemRevisao, editar: bool) -> None:
    """Abas da coluna da direita (wireframes E03)."""
    with painel("mesa_minuta"):
        st.header("Minuta")
        minuta, fontes, dicionario, versoes, historico = st.tabs(
            ["Minuta", "Fontes", "Dicionário", "Versões e diferenças", "Histórico"]
        )
        with minuta:
            _aba_minuta(mesa, editar)
        with fontes:
            _aba_fontes(mesa)
        with dicionario:
            _aba_dicionario(mesa)
        with versoes:
            _aba_versoes(mesa)
        with historico:
            _aba_historico(mesa)


# ------------------------------------------------------------------ barra de decisão (E04)
def barra_decisao(mesa: ItemRevisao, permissoes: Collection[str], reprocessamento: bool) -> None:
    """Motivo do bloqueio do Aprovar em texto ANTES dos botões; um diálogo por ação."""
    solicitacao = mesa["solicitacao"]
    protocolo = solicitacao["protocolo"]
    situacao = solicitacao["situacao"]
    versao = int(mesa["dicionario"].get("versao") or 1)
    acoes = acoes_disponiveis(situacao, permissoes, reprocessamento=reprocessamento)
    with painel("mesa_decisao"):
        st.header("Decisão")
        if situacao == "em_correcao" and "minuta:editar" in permissoes:
            st.caption(MSG_EDITE_NA_MINUTA)
        if situacao == "em_processamento":
            st.info(MSG_EM_PROCESSAMENTO, icon=":material/hourglass_top:")
            st.button("Atualizar", key="mesa_atualizar", icon=":material/refresh:")  # o clique recarrega
            return
        if not acoes:
            st.info(MSG_NADA_A_DECIDIR, icon=":material/info:")
            return
        pode_aprovar = bool(mesa.get("pode_aprovar"))
        motivo = mesa.get("motivo_nao_pode_aprovar")
        if APROVAR in acoes and not pode_aprovar:
            st.caption(f":material/block: {escapar_markdown(motivo or 'Você não pode aprovar esta versão.')}")
        with st.container(horizontal=True, key="sx_mesa_barra"):
            if APROVAR in acoes and st.button(
                f"Aprovar versão {versao}...",
                key="mesa_aprovar",
                type="primary",
                icon=":material/verified:",
                disabled=not pode_aprovar,
            ):
                minuta = str(mesa["dicionario"].get("minuta_resposta") or "")
                _abrir_dialogo(f"Aprovar a versão {versao}?", _dialogo_aprovar, protocolo, versao, minuta)
            for acao in (REPROVAR, CORRIGIR):
                if acao in acoes and st.button(ROTULO_BARRA[acao], key=f"mesa_{acao}"):
                    titulo = (
                        f"Reprovar a versão {versao}?"
                        if acao == REPROVAR
                        else f"Pedir correção da versão {versao}?"
                    )
                    _abrir_dialogo(titulo, _dialogo_justificativa, protocolo, versao, acao)
            if COMPLEMENTAR in acoes and st.button(ROTULO_BARRA[COMPLEMENTAR], key="mesa_complementar"):
                _abrir_dialogo(
                    "Pedir complementação ao solicitante", _dialogo_complementar, protocolo, versao
                )
            if REGERAR in acoes and st.button(ROTULO_BARRA[REGERAR], key="mesa_regerar"):
                _abrir_dialogo("Regerar a minuta com IA?", _dialogo_regerar, protocolo)
            if REPROCESSAR in acoes and st.button(ROTULO_BARRA[REPROCESSAR], key="mesa_reprocessar"):
                _abrir_dialogo("Tentar processar de novo?", _dialogo_reprocessar, protocolo)


def _conflito_da_decisao(protocolo: str) -> None:
    """Depois do 409 `versao-desatualizada` de uma decisão: "Ver diferenças" (wireframe E04, fluxos §7)."""
    conflito = st.session_state.get(CONFLITO_DECISAO)
    if not conflito or conflito[0] != protocolo:
        st.session_state.pop(CONFLITO_DECISAO, None)
        return
    _, decidida, atual = conflito
    if st.button("Ver diferenças", key="mesa_decisao_diff", icon=":material/difference:"):
        _comparar(protocolo, decidida, atual)
    diff = st.session_state.get(DIFF) or {}
    if diff.get("de") == decidida and diff.get("para") == atual:
        _mostrar_diff(protocolo)


def mostrar(mesa: ItemRevisao, permissoes: Collection[str], leitura: bool) -> None:
    """Colunas (pedido 5 × minuta 7) e, fora do modo leitura, a barra de decisão."""
    cliente = sessao.cliente()
    editar = not leitura and pode_editar(mesa["solicitacao"]["situacao"], permissoes)
    if not leitura:
        _conflito_da_decisao(mesa["solicitacao"]["protocolo"])
    pedido, minuta = st.columns([5, 7])
    with pedido:
        coluna_pedido(mesa, permissoes, cliente.cpf_completo_disponivel and not leitura)
    with minuta:
        coluna_minuta(mesa, editar)
    if not leitura:
        barra_decisao(mesa, permissoes, cliente.reprocessamento_disponivel)
