"""Peças de tela comuns a S13–S17: nome do serviço, selo da situação e campo dinâmico do serviço.

O solicitante só vê a `SituacaoPublica` (ADR-006), com o rótulo de `componentes/situacao.py`
(ícone + palavra; a cor é só reforço). Texto vindo da API vai escapado.
"""

from __future__ import annotations

import contextlib
from collections.abc import Mapping
from datetime import date
from typing import Any

import streamlit as st
from cliente_api import CampoObrigatorio, ErroApi, Servico

from componentes import sessao
from componentes.documentos import anexos_enviados, limpar_documentos
from componentes.entrada import Aviso, aviso
from componentes.formulario import rotulo_campo
from componentes.solicitacoes import ler_data
from componentes.texto import escapar_markdown
from componentes.visual import mostrar_situacao

# Chaves da S13 (`paginas/cidadao_nova_solicitacao.py`), aqui para a S16 também poder reiniciá-la.
PREFIXO_NOVA = "nova"
NOVA_ETAPA = "nova_etapa"
NOVA_ERROS = "nova_erros"
NOVA_AVISO = "nova_aviso"
NOVA_CHAVE = "nova_chave"
NOVA_CORPO_TENTADO = "nova_corpo_tentado"
NOVA_ORIGEM = "nova_protocolo_origem"
NOVA_CRIADA = "nova_criada"
NOVA_SERVICO = "nova_servico"
NOVA_DESCRICAO = "nova_descricao"
NOVA_PREFIXO_CAMPO = "nova_campo_"
NOVA_CONVERSA = "nova_conversa_id"  # S13 aberta pelo chat (#66): conversa de origem
NOVA_SERVICO_CHAT = "nova_servico_chat"  # serviço da conversa (pode não aceitar pedido formal)
NOVA_VEIO_DE = "nova_veio_de"  # marca do atalho (chat ou reabertura), consumida na entrada da S13


def texto_do_erro(erro: ErroApi) -> str:
    """Mensagem amigável escapada: ela pode repetir o `detail` da API, que é texto não confiável."""
    return escapar_markdown(erro.mensagem_amigavel)


def aviso_do_erro(erro: ErroApi, texto_409: str | None = None) -> Aviso:
    """Aviso do topo para um erro da API: 409 com o texto fixo da tela (se houver); técnico com o
    código para suporte; nos outros casos, a mensagem amigável escapada."""
    if erro.status == 409 and texto_409:
        return aviso("info", texto_409)
    return aviso("erro", texto_do_erro(erro), erro.codigo_suporte if erro.tecnico else "")


def reiniciar_nova_solicitacao(excluir_documentos: bool = True) -> None:
    """S13 do zero: rascunhos, campos, etapa, erros, aviso, documentos, chave, origem e S14.

    `excluir_documentos=True` apaga na API os documentos enviados e ainda soltos (sem pedido); depois
    do 201 eles já estão na solicitação e só saem da lista. Falha ao apagar não impede o reinício.
    """
    if excluir_documentos:
        for anexo in anexos_enviados(PREFIXO_NOVA):
            with contextlib.suppress(ErroApi):  # ficou solto na API; a lista some do mesmo jeito
                sessao.cliente().anexos_excluir(anexo["id"])
    sessao.apagar_rascunhos(PREFIXO_NOVA)
    sessao.agendar_limpeza(NOVA_SERVICO, NOVA_DESCRICAO)
    limpar_documentos(PREFIXO_NOVA)
    for chave in (
        NOVA_ETAPA,
        NOVA_ERROS,
        NOVA_AVISO,
        NOVA_CHAVE,
        NOVA_CORPO_TENTADO,
        NOVA_ORIGEM,
        NOVA_CRIADA,
        NOVA_CONVERSA,
        NOVA_SERVICO_CHAT,
        NOVA_VEIO_DE,
    ):
        st.session_state.pop(chave, None)


def preparar_reabertura(protocolo: str) -> None:
    """S13 do zero para reabrir `protocolo` (RN03), vinda da S16."""
    reiniciar_nova_solicitacao()
    st.session_state[NOVA_VEIO_DE] = "reabertura"
    st.session_state[NOVA_ORIGEM] = protocolo


def esquecer_atalho_se_entrou_sem_ele(arquivo_s13: str) -> None:
    """Na chegada à S13 sem o atalho (ex.: pelo menu), sai o vínculo com conversa e reabertura.

    O texto digitado continua como rascunho (AC-17); só `conversa_id`, o serviço do chat e o
    protocolo de origem saem. A marca do atalho vale para uma chegada só.
    """
    if not sessao.entrou_agora(arquivo_s13):
        return
    if st.session_state.pop(NOVA_VEIO_DE, None):
        return
    for chave in (NOVA_CONVERSA, NOVA_SERVICO_CHAT, NOVA_ORIGEM):
        st.session_state.pop(chave, None)


def preencher_nova_pelo_chat(servico: str | None, descricao: str, conversa_id: str) -> None:
    """S13 vinda do chat (#66, L06): começa do zero com o serviço da conversa e a última pergunta.

    O serviço e a descrição entram como rascunho (a pessoa confere e edita antes de enviar); o
    `conversa_id` vai no corpo do pedido. Serviço sem pedido formal fica guardado para a S13 avisar.
    """
    reiniciar_nova_solicitacao()
    st.session_state[NOVA_VEIO_DE] = "chat"
    st.session_state[NOVA_CONVERSA] = conversa_id
    if servico:
        st.session_state[NOVA_SERVICO_CHAT] = servico
        sessao.guardar_rascunho(NOVA_SERVICO, servico)
    sessao.guardar_rascunho(NOVA_DESCRICAO, descricao)


def catalogo_ou_vazio() -> dict[str, Servico]:
    """Catálogo por código; se a API falhar, vazio (a tela mostra o código do serviço)."""
    try:
        return {s["codigo"]: s for s in sessao.catalogo_servicos()}
    except ErroApi:
        return {}


def nome_servico(catalogo: Mapping[str, Servico], codigo: str) -> str:
    """Nome do serviço do catálogo, já escapado (ou o próprio código, se o catálogo não o tiver)."""
    servico = catalogo.get(codigo)
    return escapar_markdown(servico["nome"] if servico else codigo)


def situacao_com_apoio(situacao: str, prazo: str | date | None = None) -> None:
    """Selo + frase de apoio (com "Envie até DD/MM/AAAA" em `aguardando_complementacao`)."""
    mostrar_situacao(situacao, "solicitante", ler_data(prazo))


def campo_servico(
    campo: CampoObrigatorio, chave: str, erro: str | None = None, *, opcional: bool = False
) -> Any:
    """Campo de `Servico.campos_obrigatorios` (wireframes S13): texto, data, número ou opção.

    O rótulo vem da API (escapado); o valor fica guardado como rascunho (AC-17).
    """
    rotulo = rotulo_campo(escapar_markdown(campo["rotulo"]), erro=erro, opcional=opcional)
    sessao.restaurar_rascunho(chave)
    tipo = campo["tipo"]
    if tipo == "data":
        valor = st.date_input(rotulo, value=None, format="DD/MM/YYYY", key=chave)
    elif tipo == "numero":
        valor = st.number_input(rotulo, value=None, key=chave)
    elif tipo == "opcao":
        opcoes = list(campo.get("opcoes") or [])
        valor = st.selectbox(rotulo, opcoes, index=None, placeholder="Escolha uma opção", key=chave)
    else:
        valor = st.text_input(rotulo, key=chave)
    sessao.guardar_rascunho(chave, valor)
    if erro:
        st.caption(f":material/error: Erro: {erro}")
    return valor


def valor_legivel(valor: Any) -> str:
    """Valor de campo para ler na revisão e no detalhe (data em DD/MM/AAAA), escapado."""
    if isinstance(valor, date):
        return valor.strftime("%d/%m/%Y")
    if isinstance(valor, str):
        try:
            return date.fromisoformat(valor).strftime("%d/%m/%Y")
        except ValueError:
            return escapar_markdown(valor)
    return escapar_markdown(str(valor))
