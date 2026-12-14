"""S04–S07 Entrar (RF14, RF15, RNF-SEG-03, RNF-LGPD-04). Pública.

Etapas da mesma página, controladas por `st.session_state` (D3), sem como pular pela URL:
S04 login → S05 código 2FA → (S07 aceite, se `aceites_pendentes`) → página inicial (D4).
S06 recuperar senha é um fluxo paralelo (identificação → código e nova senha → S04).
Com aceite pendente, o `Inicio.py` devolve qualquer outra página para cá e esta página só mostra
a S07 (fluxos §3.2). Tokens ficam só em `sessao_tokens` (`componentes/sessao.py`).

No MOCK, o login de teste é automático pela variável `MOCK_ENTRAR_COMO` (`componentes/sessao.py`);
esta tela não tem mais o quadro "Entrar como (MOCK)" (pedido da Maria Luiza, #124).
"""

import contextlib

import streamlit as st
from cliente_api import ErroApi, Tokens
from componentes import sessao
from componentes.codigo import TENTATIVAS_MAXIMAS, normalizar_codigo, pode_reenviar
from componentes.cpf import normalizar_cpf
from componentes.entrada import (
    AVISO_REENVIADO,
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
    NOMES,
    TermosIncompletos,
    links_documentos,
    rotulo_aceite,
    versoes_aceite,
    versoes_vigentes,
    vigentes_ou_nada,
)
from componentes.validacao import validar_codigo, validar_login, validar_nova_senha

ETAPA = "entrar_etapa"
DESAFIO = "entrar_desafio"
TENTATIVAS = "entrar_tentativas"
ERROS = "entrar_erros"
AVISO = "entrar_aviso"
IDENTIFICACAO = "entrar_identificacao"  # login digitado na S06, só para o medidor de senha
AVISO_ACEITE = "aceite_aviso"
ERROS_ACEITE = "aceite_erros"

ROTULOS = {
    "login": "CPF ou e-mail",
    "senha": "Senha",
    "codigo": "Código de 6 dígitos",
    "nova_senha": "Nova senha",
    "nova_senha2": "Repita a nova senha",
}
CAMPOS_API = {"login": "login", "senha": "senha", "codigo": "codigo", "nova_senha": "nova_senha"}

MSG_LOGIN_401 = "CPF/e-mail ou senha incorretos."
MSG_FALHA_LOGIN = "Não conseguimos entrar agora. Tente de novo."
MSG_CODIGO_401 = "Código incorreto. Confira o e-mail e tente de novo."
MSG_CODIGO_VENCIDO = "Código incorreto ou vencido. Confira o e-mail ou peça um novo."
MSG_CINCO_ERROS = f"Você errou o código {TENTATIVAS_MAXIMAS} vezes. Peça um novo código."
MSG_FALHA_CODIGO = "Não conseguimos conferir o código agora. Tente de novo."
MSG_SENHA_ALTERADA = (
    "Senha alterada. Por segurança, encerramos todas as suas sessões. Entre com a nova senha."
)
MSG_ACEITE_FALHA = "Não conseguimos registrar. Tente de novo."
MSG_ACEITE_SEM_SESSAO = (
    "Seu aceite foi registrado, mas não conseguimos abrir sua conta agora. Tente de novo em instantes."
)
MSG_ACEITE_409 = "Os termos mudaram enquanto você lia. Confira as versões novas e aceite de novo."


def _ir_para(etapa: str) -> None:
    """Troca de etapa limpando erros e avisos da etapa anterior.

    Voltar para a S04 também apaga o desafio, as tentativas e o CPF/e-mail digitado na S06
    (minimização, LGPD): nada do fluxo anterior fica na sessão.
    """
    st.session_state[ETAPA] = etapa
    st.session_state[ERROS] = {}
    st.session_state.pop(AVISO, None)
    if etapa == "login":
        for chave in (DESAFIO, TENTATIVAS, IDENTIFICACAO):
            st.session_state.pop(chave, None)


def _abrir_sessao(tokens: Tokens) -> None:
    """Tokens recebidos: lê `GET /v1/auth/eu`; sem aceite pendente, vai para a página inicial."""
    try:
        sessao.iniciar(tokens)
    except ErroApi as erro:
        st.session_state[AVISO] = aviso_de_erro(erro, MSG_FALHA_LOGIN)
        return
    sessao.limpar_fluxos_de_entrada()
    if not sessao.aceites_pendentes():
        sessao.definir_mensagem("sucesso", "Você entrou na sua conta.")


# ------------------------------------------------------------------ S04 Entrar
def _entrar(login: str, senha: str) -> None:
    erros = validar_login(login, senha)
    st.session_state[ERROS] = erros
    st.session_state.pop(AVISO, None)
    if erros:
        return
    try:
        with st.spinner("Entrando..."):
            resposta = sessao.cliente().auth_login(login.strip(), senha)
    except ErroApi as erro:
        sessao.agendar_limpeza("entrar_senha")  # depois de um erro, a senha é limpa e o login fica
        if erro.status == 401:
            st.session_state[AVISO] = aviso("erro", MSG_LOGIN_401)
        elif erro.status == 422:
            st.session_state[ERROS] = erros_da_api(erro, CAMPOS_API)
            if not st.session_state[ERROS]:
                st.session_state[AVISO] = aviso("erro", MSG_LOGIN_401)
        else:
            st.session_state[AVISO] = aviso_de_erro(erro, MSG_FALHA_LOGIN)
        return
    sessao.agendar_limpeza("entrar_senha")
    if resposta["etapa"] == "concluido":  # F1 sem 2FA: o contrato manda tratar as duas formas
        _abrir_sessao(resposta["tokens"])
        return
    _ir_para("codigo")
    st.session_state[DESAFIO] = resposta["desafio"]
    st.session_state[TENTATIVAS] = 0


def _etapa_login() -> None:
    st.title("Entrar")
    mostrar_aviso(st.session_state.get(AVISO))
    erros = st.session_state.get(ERROS, {})
    resumo(erros, ROTULOS, ("login", "senha"))
    with st.form("entrar_formulario", border=False):
        login = st.text_input(
            rotulo_campo(ROTULOS["login"], erro=erros.get("login")),
            key="entrar_login",
            autocomplete="username",
            max_chars=254,
        )
        senha = st.text_input(
            rotulo_campo(ROTULOS["senha"], erro=erros.get("senha")),
            key="entrar_senha",
            type="password",
            autocomplete="current-password",
            max_chars=TAMANHO_MAXIMO,
        )
        enviado = st.form_submit_button("Entrar", type="primary")
    if enviado:
        _entrar(login or "", senha or "")
        st.rerun()
    if st.button("Esqueci minha senha", key="entrar_esqueci", type="tertiary"):
        _ir_para("recuperar")
        st.rerun()
    st.page_link(
        "paginas/publico_cadastro.py", label="Ainda não tem conta? Criar conta", icon=":material/person_add:"
    )


# ------------------------------------------------------------------ S05 Código 2FA
def _confirmar_2fa(desafio_id: str, codigo: str) -> None:
    st.session_state.pop(AVISO, None)
    if st.session_state.get(TENTATIVAS, 0) >= TENTATIVAS_MAXIMAS:
        st.session_state[AVISO] = aviso("erro", MSG_CINCO_ERROS)  # botão ativo: explica, sem chamar a API
        return
    erros = validar_codigo(codigo)
    st.session_state[ERROS] = erros
    if erros:
        return
    try:
        with st.spinner("Conferindo o código..."):
            tokens = sessao.cliente().auth_verificar_2fa(desafio_id, normalizar_codigo(codigo))
    except ErroApi as erro:
        sessao.agendar_limpeza("entrar_codigo")
        if erro.status == 401:
            st.session_state[TENTATIVAS] = st.session_state.get(TENTATIVAS, 0) + 1
            final = st.session_state[TENTATIVAS] >= TENTATIVAS_MAXIMAS
            st.session_state[AVISO] = aviso("erro", MSG_CINCO_ERROS if final else MSG_CODIGO_401)
        elif erro.status == 422:
            st.session_state[ERROS] = erros_da_api(erro, CAMPOS_API) or {"codigo": MSG_CODIGO_401}
        else:
            st.session_state[AVISO] = aviso_de_erro(erro, MSG_FALHA_CODIGO)
        return
    _abrir_sessao(tokens)


def _reenviar() -> None:
    desafio = st.session_state[DESAFIO]
    if not pode_reenviar(desafio["reenvio_disponivel_em"]):
        st.session_state[AVISO] = aviso_reenvio_cedo(desafio)
        return
    try:
        novo = sessao.cliente().auth_reenviar_codigo(desafio["desafio_id"])
    except ErroApi as erro:
        st.session_state[AVISO] = aviso_de_erro(erro, "Não conseguimos pedir outro código. Tente de novo.")
        return
    st.session_state[DESAFIO] = {**desafio, **novo}  # mantém o e-mail mascarado do desafio do login
    st.session_state[TENTATIVAS] = 0
    st.session_state[ERROS] = {}
    st.session_state[AVISO] = AVISO_REENVIADO


def _etapa_codigo() -> None:
    desafio = st.session_state[DESAFIO]
    st.title("Digite o código de verificação")
    destino = desafio.get("email_mascarado") or "o e-mail da sua conta"
    st.text(f"Enviamos um código de 6 dígitos para {destino}. Ele vale por 10 minutos.")
    mostrar_aviso(st.session_state.get(AVISO))
    erros = st.session_state.get(ERROS, {})
    resumo(erros, ROTULOS, ("codigo",))
    codigo = campo_codigo("entrar_codigo", erros.get("codigo"))
    if st.button("Confirmar", type="primary", key="entrar_confirmar"):
        _confirmar_2fa(desafio["desafio_id"], codigo)
        st.rerun()
    if reenvio(desafio, "entrar_reenviar"):
        _reenviar()
        st.rerun()
    if st.button("Entrar com outra conta", key="entrar_outra_conta", icon=":material/arrow_back:"):
        _ir_para("login")
        st.rerun()


# ------------------------------------------------------------------ S06 Recuperar senha
def _pedir_codigo(login: str) -> None:
    erros = {} if len(login.strip()) >= 5 else {"login": "Digite seu CPF ou e-mail."}
    st.session_state[ERROS] = erros
    st.session_state.pop(AVISO, None)
    if erros:
        return
    try:
        with st.spinner("Enviando código..."):
            desafio = sessao.cliente().auth_iniciar_recuperacao_senha(login.strip())
    except ErroApi as erro:
        if erro.status == 422:
            st.session_state[ERROS] = erros_da_api(erro, CAMPOS_API) or {"login": "Digite seu CPF ou e-mail."}
        else:
            st.session_state[AVISO] = aviso_de_erro(erro, "Não conseguimos enviar o código. Tente de novo.")
        return
    _ir_para("recuperar_codigo")
    st.session_state.update({DESAFIO: desafio, TENTATIVAS: 0, IDENTIFICACAO: login.strip()})


def _etapa_recuperar() -> None:
    st.title("Recuperar senha")
    st.progress(50, text="Etapa 1 de 2 · Identificação")
    mostrar_aviso(st.session_state.get(AVISO))
    erros = st.session_state.get(ERROS, {})
    resumo(erros, ROTULOS, ("login",))
    login = campo(
        ROTULOS["login"], "recuperar_login", erros.get("login"), autocomplete="username", max_chars=254
    )
    if st.button("Enviar código", type="primary", key="recuperar_enviar"):
        _pedir_codigo(login)
        st.rerun()
    if st.button("Voltar para Entrar", key="recuperar_voltar", icon=":material/arrow_back:"):
        _ir_para("login")
        st.rerun()


def _dados_pessoais() -> dict[str, str]:
    """CPF ou e-mail digitado na identificação, para o critério "não usa seu nome, CPF ou e-mail"."""
    identificacao = st.session_state.get(IDENTIFICACAO, "")
    return {"cpf": identificacao} if normalizar_cpf(identificacao) else {"email": identificacao}


def _salvar_senha(desafio_id: str, codigo: str, senha: str, senha2: str) -> None:
    erros = validar_codigo(codigo)
    erros.update(
        validar_nova_senha(
            senha, senha2, campo="nova_senha", campo_repetida="nova_senha2", **_dados_pessoais()
        )
    )
    st.session_state[ERROS] = erros
    st.session_state.pop(AVISO, None)
    if erros:
        return
    try:
        with st.spinner("Salvando nova senha..."):
            sessao.cliente().auth_redefinir_senha(desafio_id, normalizar_codigo(codigo), senha)
    except ErroApi as erro:
        if erro.status == 401:
            sessao.agendar_limpeza("recuperar_codigo")
            st.session_state[AVISO] = aviso("erro", MSG_CODIGO_VENCIDO)
        elif erro.status == 422:
            st.session_state[ERROS] = erros_da_api(erro, CAMPOS_API)
            if not st.session_state[ERROS]:
                st.session_state[AVISO] = aviso("erro", "Confira o código e a nova senha.")
        else:
            st.session_state[AVISO] = aviso_de_erro(
                erro, "Não conseguimos salvar a nova senha. Tente de novo."
            )
        return
    sessao.agendar_limpeza("recuperar_codigo", "recuperar_senha", "recuperar_senha2")
    _ir_para("login")
    st.session_state[AVISO] = aviso("sucesso", MSG_SENHA_ALTERADA)


def _etapa_recuperar_codigo() -> None:
    desafio = st.session_state[DESAFIO]
    st.title("Crie uma nova senha")
    st.progress(100, text="Etapa 2 de 2 · Código e nova senha")
    mostrar_aviso(st.session_state.get(AVISO))
    erros = st.session_state.get(ERROS, {})
    resumo(erros, ROTULOS, ("codigo", "nova_senha", "nova_senha2"))
    st.write(
        "Se houver uma conta com esses dados, você vai receber um código no e-mail cadastrado. "
        "Ele vale por 10 minutos."
    )
    codigo = campo_codigo("recuperar_codigo", erros.get("codigo"))
    senha = campo(
        ROTULOS["nova_senha"],
        "recuperar_senha",
        erros.get("nova_senha"),
        type="password",
        autocomplete="new-password",
        max_chars=TAMANHO_MAXIMO,
    )
    medidor_senha(avaliar_senha(senha, **_dados_pessoais()))
    senha2 = campo(
        ROTULOS["nova_senha2"],
        "recuperar_senha2",
        erros.get("nova_senha2"),
        type="password",
        autocomplete="new-password",
        max_chars=TAMANHO_MAXIMO,
    )
    if st.button("Salvar nova senha", type="primary", key="recuperar_salvar"):
        _salvar_senha(desafio["desafio_id"], codigo, senha, senha2)
        st.rerun()
    if reenvio(desafio, "recuperar_reenviar"):
        _reenviar()
        st.rerun()
    if st.button("Voltar para Entrar", key="recuperar_voltar2", icon=":material/arrow_back:"):
        _ir_para("login")
        st.rerun()


# ------------------------------------------------------------------ S07 Aceite dos termos
def _aceitar(pendentes: dict[str, str]) -> None:
    """Registra o aceite (POST) e, só depois, relê a sessão (`GET /v1/auth/eu`): falhas separadas.

    As duas versões vêm de `GET /v1/termos/vigentes`; a de um documento pendente é a que a sessão
    informou em `aceites_pendentes` (se divergirem, a API responde 409 e a tela relê tudo).
    """
    faltando = [t for t in pendentes if not st.session_state.get(f"aceite_{t}")]
    st.session_state[ERROS_ACEITE] = faltando
    st.session_state.pop(AVISO_ACEITE, None)
    if faltando:
        texto = (
            "Marque os dois itens para continuar." if len(pendentes) > 1 else "Marque o item para continuar."
        )
        st.session_state[AVISO_ACEITE] = aviso("erro", texto)
        return
    try:
        with st.spinner("Registrando seu aceite..."):
            versoes = versoes_aceite({**versoes_vigentes(), **pendentes})
            sessao.cliente().titular_aceitar_termos(versoes)
    except TermosIncompletos:
        st.session_state[AVISO_ACEITE] = aviso("erro", MSG_ACEITE_FALHA)
        return
    except ErroApi as erro:
        if erro.status == 409:  # versão antiga: relê as versões vigentes e pede o aceite de novo
            with contextlib.suppress(ErroApi):
                sessao.atualizar_usuario()
            with contextlib.suppress(ErroApi):
                versoes_vigentes(recarregar=True)
            sessao.agendar_limpeza(*(f"aceite_{t}" for t in NOMES))
            st.session_state[AVISO_ACEITE] = aviso("info", MSG_ACEITE_409)
        else:
            st.session_state[AVISO_ACEITE] = aviso_de_erro(erro, MSG_ACEITE_FALHA)
        return
    try:
        sessao.concluir_aceite()
    except ErroApi as erro:
        st.session_state[AVISO_ACEITE] = aviso_de_erro(erro, MSG_ACEITE_SEM_SESSAO)
        return
    if not sessao.aceites_pendentes():
        sessao.limpar_fluxos_de_entrada()
        sessao.definir_mensagem("sucesso", "Aceite registrado. Você já pode usar o assistente.")


def _etapa_aceite() -> None:
    pendentes = {item["tipo"]: item["versao_vigente"] for item in sessao.aceites_pendentes()}
    st.title("Termos atualizados")
    mostrar_aviso(st.session_state.get(AVISO_ACEITE))
    faltando = st.session_state.get(ERROS_ACEITE, [])
    resumo({t: "" for t in faltando}, NOMES, tuple(NOMES))
    st.write("Há uma nova versão dos termos de uso. Leia e aceite para continuar.")
    documentos = vigentes_ou_nada()
    for tipo, versao in pendentes.items():
        with st.container(border=True):
            st.text(f"{NOMES[tipo]} — versão {versao}")  # versão vem da API: st.text
            links_documentos(documentos, (tipo,))
            erro = "marque para continuar" if tipo in faltando else None
            st.checkbox(rotulo_campo(rotulo_aceite(tipo, versao), erro=erro), key=f"aceite_{tipo}")
    if st.button("Aceitar e continuar", type="primary", key="aceite_enviar"):
        _aceitar(pendentes)
        st.rerun()
    st.write('Sem o aceite, não é possível usar o assistente. Se não quiser aceitar agora, use "Sair".')


# ------------------------------------------------------------------ roteamento das etapas (D3)
sessao.aplicar_limpeza()
with tela_dividida(voltar=sessao.usuario() is None):  # visual do protótipo aprovado (#124)
    if sessao.usuario() is not None and sessao.aceites_pendentes():
        _etapa_aceite()
    else:
        etapa = st.session_state.get(ETAPA, "login")
        if etapa in ("codigo", "recuperar_codigo") and not st.session_state.get(DESAFIO):
            etapa = "login"  # sem desafio na sessão: volta para S04 (fluxos §8)
        {
            "login": _etapa_login,
            "codigo": _etapa_codigo,
            "recuperar": _etapa_recuperar,
            "recuperar_codigo": _etapa_recuperar_codigo,
        }[etapa]()
