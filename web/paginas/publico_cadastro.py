"""S02–S03 Criar conta (RF13, RNF-SEG-01, RNF-LGPD-04). Pública.

Duas etapas da mesma página, controladas por `st.session_state` (D3): S02 dados → S03 código do
e-mail → conta ativada. A validação daqui só avisa cedo; a API é a autoridade (422 por campo).
O cadastro responde 202 mesmo se o CPF ou o e-mail já existem (sem enumeração, fluxos §4.1); o
contrato não tem 409 aqui, então status inesperado cai na mensagem genérica, sem citar CPF.
Depois do envio, o CPF e as senhas saem da sessão e o CPF só aparece mascarado. Depois de
"Conta ativada", nome, e-mail, desafio e CPF mascarado também saem.
As versões do aceite vêm de `GET /v1/termos/vigentes` (`componentes/termos.py`).

Sem `st.form`: o medidor de força precisa atualizar quando o campo da senha perde o foco.
"""

import streamlit as st
from cliente_api import DesafioCodigo, ErroApi
from componentes import sessao
from componentes.codigo import normalizar_codigo, pode_reenviar
from componentes.cpf import mascarar_cpf
from componentes.entrada import (
    AVISO_REENVIADO,
    FRASE_OBRIGATORIOS,
    aviso,
    aviso_de_erro,
    aviso_reenvio_cedo,
    campo,
    campo_codigo,
    erros_da_api,
    medidor_senha,
    mostrar_aviso,
    reenvio,
    resumo,
)
from componentes.formulario import rotulo_campo
from componentes.portal import tela_dividida
from componentes.senha import TAMANHO_MAXIMO, avaliar_senha
from componentes.termos import (
    TermosIncompletos,
    links_documentos,
    rotulo_versao,
    versoes_aceite,
    versoes_vigentes,
    vigentes_ou_nada,
)
from componentes.validacao import validar_cadastro, validar_codigo

ETAPA = "cadastro_etapa"
DESAFIO = "cadastro_desafio"
ERROS = "cadastro_erros"
AVISO = "cadastro_aviso"
RASCUNHO = "cadastro_rascunho"
CPF_MASCARADO = "cadastro_cpf_mascarado"
CAMPOS_SENSIVEIS = ("cadastro_cpf", "cadastro_senha", "cadastro_senha2", "cadastro_aceite")

ROTULOS = {
    "nome": "Nome completo",
    "cpf": "CPF",
    "email": "E-mail",
    "senha": "Senha",
    "senha2": "Repita a senha",
    "aceite": "Aceite dos termos",
    "codigo": "Código de 6 dígitos",
}
ORDEM = ("nome", "cpf", "email", "senha", "senha2", "aceite")
CAMPOS_API = {
    "nome": "nome",
    "cpf": "cpf",
    "email": "email",
    "senha": "senha",
    "aceite_termos": "aceite",
    "termo_uso_versao": "aceite",
    "politica_privacidade_versao": "aceite",
    "codigo": "codigo",
}
MSG_FALHA_CADASTRO = "Não conseguimos criar sua conta agora. Confira os dados e tente de novo."
MSG_CODIGO_401 = "Código incorreto ou vencido. Confira o e-mail ou peça um novo."
MSG_FALHA_CODIGO = "Não conseguimos conferir o código agora. Tente de novo."


def _criar_conta(nome: str, cpf: str, email: str, senha: str, senha2: str, aceite: bool) -> None:
    erros = validar_cadastro(nome, cpf, email, senha, senha2, aceite)
    st.session_state[ERROS] = erros
    if erros:
        return
    try:
        with st.spinner("Criando sua conta..."):
            aceite_termos = versoes_aceite(versoes_vigentes())
            desafio = sessao.cliente().auth_cadastrar(
                nome.strip(), cpf.strip(), email.strip(), senha, aceite_termos
            )
    except TermosIncompletos:
        st.session_state[AVISO] = aviso("erro", MSG_FALHA_CADASTRO)
        return
    except ErroApi as erro:
        if erro.status == 422:
            st.session_state[ERROS] = erros_da_api(erro, CAMPOS_API)
            if "aceite" in st.session_state[ERROS]:
                st.session_state.pop(sessao.CHAVE_TERMOS, None)  # versão mudou: relê os termos
            if not st.session_state[ERROS]:
                st.session_state[AVISO] = aviso("erro", MSG_FALHA_CADASTRO)
        else:  # 429, 503 e técnicos; qualquer outro status: texto genérico, sem CPF
            st.session_state[AVISO] = aviso_de_erro(erro, MSG_FALHA_CADASTRO)
        return
    st.session_state.update(
        {
            ETAPA: "codigo",
            DESAFIO: desafio,
            ERROS: {},
            RASCUNHO: {"cadastro_nome": nome, "cadastro_email": email},
            CPF_MASCARADO: mascarar_cpf(cpf),
        }
    )
    st.session_state.pop(AVISO, None)
    sessao.agendar_limpeza("cadastro_nome", "cadastro_email", *CAMPOS_SENSIVEIS)


def _etapa_dados() -> None:
    rascunho = st.session_state.pop(RASCUNHO, None)
    if rascunho:  # "Voltar e corrigir": nome e e-mail voltam; CPF e senha precisam ser digitados
        st.session_state.update(rascunho)
    st.title("Criar conta")
    st.progress(50, text="Etapa 1 de 2 · Seus dados")
    mostrar_aviso(st.session_state.get(AVISO))
    erros = st.session_state.get(ERROS, {})
    st.write(FRASE_OBRIGATORIOS)
    resumo(erros, ROTULOS, ORDEM)
    nome = campo(
        ROTULOS["nome"],
        "cadastro_nome",
        erros.get("nome"),
        ajuda="como está no seu documento",
        autocomplete="name",
        max_chars=150,
    )
    cpf = campo(
        ROTULOS["cpf"],
        "cadastro_cpf",
        erros.get("cpf"),
        ajuda="só números ou com pontos e traço",
        max_chars=14,
    )
    email = campo(
        ROTULOS["email"],
        "cadastro_email",
        erros.get("email"),
        ajuda="vamos enviar um código para confirmar",
        autocomplete="email",
        max_chars=254,
    )
    senha = campo(
        ROTULOS["senha"],
        "cadastro_senha",
        erros.get("senha"),
        type="password",
        autocomplete="new-password",
        max_chars=TAMANHO_MAXIMO,
    )
    medidor_senha(avaliar_senha(senha, nome, cpf, email))
    senha2 = campo(
        ROTULOS["senha2"],
        "cadastro_senha2",
        erros.get("senha2"),
        type="password",
        autocomplete="new-password",
        max_chars=TAMANHO_MAXIMO,
    )
    documentos = vigentes_ou_nada()
    if documentos and all(t in documentos for t in ("termo_uso", "politica_privacidade")):
        versoes = (
            f"{rotulo_versao('termo_uso', documentos['termo_uso']['versao'])} e a "
            f"{rotulo_versao('politica_privacidade', documentos['politica_privacidade']['versao'])}"
        )
    else:  # sem a lista: o envio tenta ler de novo e explica se falhar
        versoes = "Termo de uso e a Política de privacidade"
    aceite = st.checkbox(
        rotulo_campo(f"Li e aceito o {versoes}", erro=erros.get("aceite")), key="cadastro_aceite"
    )
    if erros.get("aceite"):
        st.caption(f":material/error: Erro: {erros['aceite']}")
    links_documentos(documentos)
    if st.button("Criar conta", type="primary", key="cadastro_enviar"):
        _criar_conta(nome, cpf, email, senha, senha2, aceite)
        st.rerun()
    st.page_link("paginas/publico_entrar.py", label="Já tem conta? Entrar", icon=":material/login:")


def _etapa_codigo() -> None:
    desafio = st.session_state[DESAFIO]
    st.title("Confirme seu e-mail")
    st.progress(100, text="Etapa 2 de 2 · Código")
    mostrar_aviso(st.session_state.get(AVISO))
    erros = st.session_state.get(ERROS, {})
    resumo(erros, ROTULOS, ("codigo",))
    st.write(
        "Se os dados estiverem corretos, você vai receber um código no e-mail informado. "
        "O código vale por 10 minutos."
    )
    st.caption(f"CPF informado: {st.session_state.get(CPF_MASCARADO, '***.***.***-**')}")
    codigo = campo_codigo("cadastro_codigo", erros.get("codigo"))
    if st.button("Confirmar", type="primary", key="cadastro_confirmar"):
        _confirmar(desafio["desafio_id"], codigo)
        st.rerun()
    if reenvio(desafio, "cadastro_reenviar"):
        _reenviar(desafio)
        st.rerun()
    if st.button("Voltar e corrigir meus dados", key="cadastro_voltar", icon=":material/arrow_back:"):
        st.session_state.update({ETAPA: "dados", ERROS: {}})
        st.session_state.pop(AVISO, None)
        st.rerun()


def _confirmar(desafio_id: str, codigo: str) -> None:
    erros = validar_codigo(codigo)
    st.session_state[ERROS] = erros
    st.session_state.pop(AVISO, None)
    if erros:
        return
    try:
        with st.spinner("Conferindo o código..."):
            sessao.cliente().auth_confirmar_email(desafio_id, normalizar_codigo(codigo))
    except ErroApi as erro:
        sessao.agendar_limpeza("cadastro_codigo")
        if erro.status == 401:
            st.session_state[AVISO] = aviso("erro", MSG_CODIGO_401)
        elif erro.status == 422:
            st.session_state[ERROS] = erros_da_api(erro, CAMPOS_API) or {"codigo": MSG_CODIGO_401}
        else:
            st.session_state[AVISO] = aviso_de_erro(erro, MSG_FALHA_CODIGO)
        return
    # Conta ativada: nada do cadastro fica na sessão (minimização, LGPD); só a etapa final.
    for chave in (DESAFIO, ERROS, AVISO, RASCUNHO, CPF_MASCARADO):
        st.session_state.pop(chave, None)
    sessao.agendar_limpeza("cadastro_nome", "cadastro_email", "cadastro_codigo")
    st.session_state[ETAPA] = "concluido"


def _reenviar(desafio: DesafioCodigo) -> None:
    if not pode_reenviar(desafio["reenvio_disponivel_em"]):
        st.session_state[AVISO] = aviso_reenvio_cedo(desafio)
        return
    try:
        novo = sessao.cliente().auth_reenviar_codigo(desafio["desafio_id"])
    except ErroApi as erro:
        st.session_state[AVISO] = aviso_de_erro(erro, "Não conseguimos pedir outro código. Tente de novo.")
        return
    st.session_state[DESAFIO] = {**desafio, **novo}
    st.session_state[AVISO] = AVISO_REENVIADO


def _etapa_concluida() -> None:
    st.title("Conta ativada")
    st.success("Conta ativada. Agora é só entrar.", icon=":material/check_circle:")
    # Os dois caminhos saem da etapa final: voltar a "Criar conta" começa do zero.
    if st.button("Entrar", type="primary", key="cadastro_ir_entrar", icon=":material/login:"):
        st.session_state.pop(ETAPA, None)
        st.switch_page("paginas/publico_entrar.py")
    if st.button("Criar outra conta", key="cadastro_outra", icon=":material/person_add:"):
        st.session_state.pop(ETAPA, None)
        st.rerun()


sessao.aplicar_limpeza()
with tela_dividida():  # visual do protótipo aprovado (#124)
    etapa = st.session_state.get(ETAPA, "dados")
    if etapa == "codigo" and not st.session_state.get(DESAFIO):
        etapa = "dados"  # sem desafio na sessão: volta para S02 (fluxos §8)
    {"dados": _etapa_dados, "codigo": _etapa_codigo, "concluido": _etapa_concluida}[etapa]()
