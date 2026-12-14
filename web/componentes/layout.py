"""Layout base no padrão do protótipo aprovado (`docs/ux/prototipo/`, #124).

- Cabeçalho azul fixo (todas as telas): logo negativa à esquerda; à direita, "Acessibilidade" (S20)
  e "Acessar minha conta" (sem login) ou "Sair da conta" (com login).
- Sem login: abas "Início" e "Ajuda" abaixo do cabeçalho e nenhum menu lateral.
- Com login: menu lateral azul com o nome do produto, o perfil, as seções por permissão (D1/D5),
  Notificações com o número de não lidas, Ajuda e, no fim, a conta conectada (desenhada depois da
  página por `conta_na_barra_lateral`, para a página poder pôr uma seção própria antes dela).
  Com aceite de termos pendente (S07), o menu fica vazio: só "Acessibilidade" e "Sair da conta".
O item da página atual vai dentro de um bloco com chave (`sx_menu_atual`/`sx_aba_atual`) para o
CSS destacá-lo; o leitor de tela recebe o título da página (WCAG 2.4.2).
O menu é desenhado com `st.page_link`, porque o `st.navigation` fica com `position="hidden"`.
"""

from __future__ import annotations

import html
from collections.abc import Collection, Mapping

import streamlit as st
from cliente_api import ErroApi, UsuarioSessao, modo_mock
from estilo.preferencias import PreferenciasAcessibilidade
from streamlit.delta_generator import DeltaGenerator
from streamlit.navigation.page import StreamlitPage

from componentes import sessao
from componentes.acessibilidade import painel_acessibilidade
from componentes.marca import html_cabecalho
from componentes.navegacao import (
    AJUDA,
    ENTRAR,
    NOME_PRODUTO,
    NOTIFICACOES,
    POR_URL,
    Acesso,
    DefinicaoPagina,
    menu,
)
from componentes.portal import destaque, painel
from componentes.texto import escapar_markdown

TEXTO_MOCK = "Modo de teste (MOCK): dados fictícios, sem API de verdade."
TEXTO_SEM_PERMISSAO = "Você não tem acesso a esta área. Se precisar, fale com o administrador."
TEXTO_PRECISA_ENTRAR = "Entre na sua conta para abrir esta página."
ROTULO_ACESSAR = "Acessar minha conta"
ROTULO_SAIR = "Sair da conta"
# Abas antes do login (protótipo): rótulo da aba -> página.
ABAS_PORTAL: tuple[tuple[str, DefinicaoPagina], ...] = (("Início", POR_URL["boas-vindas"]), ("Ajuda", AJUDA))
# Papel do contrato -> nome mostrado no menu lateral.
# Na interface valem as 3 visões do protótipo e do PDF (Cidadão, Analista, Gestor): atendente e
# revisor aparecem como "Analista". Os papéis e permissões da API não mudam (docs/01 §5, #124).
NOME_PAPEL: dict[str, str] = {
    "solicitante": "Cidadão",
    "atendente": "Analista",
    "revisor": "Analista",
    "gestor": "Gestor",
    "auditor": "Auditor",
    "curador_acervo": "Curador do acervo",
    "admin": "Administrador",
}

Paginas = Mapping[str, StreamlitPage]


def rotulo_sino(nao_lidas: int | None) -> str:
    """Rótulo de Notificações: "Notificações (N)"; só "Notificações" com zero ou quando a contagem falhou."""
    return f"Notificações ({nao_lidas})" if nao_lidas else "Notificações"


def nome_perfil(papeis: Collection[str]) -> str:
    """Perfis da pessoa, por extenso, separados por " · " (papel desconhecido: o próprio código)."""
    nomes = [NOME_PAPEL.get(p, p.replace("_", " ").capitalize()) for p in papeis]
    return " · ".join(dict.fromkeys(nomes))  # sem repetir (atendente + revisor = um só "Analista")


def _contar_nao_lidas() -> int | None:
    try:
        return sessao.cliente().contar_notificacoes_nao_lidas()
    except ErroApi:
        return None


def _link(pagina: StreamlitPage, rotulo: str, icone: str | None, atual: bool, chave: str) -> None:
    if atual:
        with st.container(key=chave):
            st.page_link(pagina, label=rotulo, icon=icone)
    else:
        st.page_link(pagina, label=rotulo, icon=icone)


def cabecalho(
    topo: DeltaGenerator,
    paginas: Paginas,
    usuario: UsuarioSessao | None,
    prefs: PreferenciasAcessibilidade,
) -> None:
    """Cabeçalho azul fixo com a logo e as ações (Acessibilidade e conta)."""
    with topo:
        st.html(html_cabecalho())
        with st.container(key="sx_cabecalho_acoes", horizontal=True):
            painel_acessibilidade(prefs)
            if usuario is None:
                st.page_link(paginas[ENTRAR.arquivo], label=ROTULO_ACESSAR, icon=":material/login:")
            else:
                st.button(ROTULO_SAIR, icon=":material/logout:", on_click=sessao.encerrar, key="botao_sair")


def abas_portal(paginas: Paginas, atual: DefinicaoPagina) -> None:
    """Abas do portal antes do login (Início e Ajuda), com a aba atual destacada."""
    with st.container(key="sx_abas", horizontal=True):
        for rotulo, definicao in ABAS_PORTAL:
            _link(paginas[definicao.arquivo], rotulo, None, definicao is atual, "sx_aba_atual")


def barra_lateral(paginas: Paginas, usuario: UsuarioSessao, atual: DefinicaoPagina) -> None:
    """Menu lateral azul depois do login (D5), com a página atual destacada."""
    so_aceite = bool(sessao.aceites_pendentes())
    with st.sidebar:
        st.html(
            '<div class="sx-menu-topo">'
            f"<strong>{html.escape(NOME_PRODUTO)}</strong>"
            f"<span>{html.escape(nome_perfil(usuario['papeis']))}</span>"  # papel vem da API: escapado
            "</div>"
        )
        if so_aceite:  # S07: nada além do aceite (Acessibilidade e Sair ficam no cabeçalho)
            return
        for secao, definicoes in menu(usuario["permissoes"]).items():
            st.markdown(f"**{secao}**")
            for definicao in definicoes:
                rotulo = rotulo_sino(_contar_nao_lidas()) if definicao is NOTIFICACOES else definicao.titulo
                _link(
                    paginas[definicao.arquivo], rotulo, definicao.icone, definicao is atual, "sx_menu_atual"
                )
        _link(paginas[AJUDA.arquivo], AJUDA.titulo, AJUDA.icone, AJUDA is atual, "sx_menu_atual")


def conta_na_barra_lateral(usuario: UsuarioSessao) -> None:
    """Mostra "Conectado como…", último item do menu lateral.

    O `Inicio.py` chama depois da página, para uma seção própria da página (ex.: as conversas do
    Assistente, #66) ficar entre o menu e a conta. Com aceite pendente (S07) não aparece.
    """
    if sessao.aceites_pendentes():
        return
    with st.sidebar:
        st.caption(f"Conectado como {escapar_markdown(usuario['nome_exibicao'])}")


def nota_mock() -> str | None:
    """Nota do rodapé no modo MOCK (None fora dele)."""
    return TEXTO_MOCK if modo_mock() else None


def mostrar_mensagem_topo() -> None:
    """Mensagem agendada (entrar, sair, salvar...) fixa no topo, repetida num toast (§1.4)."""
    mensagem = sessao.consumir_mensagem()
    if mensagem is None:
        return
    tipo, texto = mensagem
    {"sucesso": st.success, "erro": st.error, "info": st.info}[tipo](texto)
    st.toast(texto)


def mostrar_bloqueio(situacao: Acesso, definicao: DefinicaoPagina, paginas: Paginas, inicial: str) -> None:
    """Estado da página quando ela não pode ser mostrada (wireframes §1.4, fluxos §8)."""
    st.title(definicao.titulo)
    if situacao == "sem_permissao":
        st.warning(TEXTO_SEM_PERMISSAO, icon=":material/warning:")
        st.page_link(paginas[inicial], label="Ir para a página inicial", icon=":material/home:")
    elif situacao == "precisa_entrar":
        st.warning(TEXTO_PRECISA_ENTRAR, icon=":material/lock:")
        st.page_link(paginas["paginas/publico_entrar.py"], label="Entrar", icon=":material/login:")
    elif situacao == "ja_conectado":
        st.info(definicao.mensagem_conectado, icon=":material/info:")
        st.page_link(paginas[inicial], label="Ir para a página inicial", icon=":material/home:")


def pagina_em_construcao(titulo: str, descricao: str, issue: int) -> None:
    """Placeholder do esqueleto: título único, frase do que se faz aqui e a issue que constrói a tela."""
    with destaque():  # mesma abertura das telas prontas (protótipo, #124)
        st.title(titulo)
        st.write(descricao)
    with painel("construcao"):
        st.info(f"Em construção — issue #{issue}.", icon=":material/construction:")


def mostrar_erro(causa: str, erro: ErroApi, chave: str) -> bool:
    """Estado de erro (§1.4): causa simples, "Tentar de novo" e código para suporte se for técnico.

    Devolve True quando a pessoa clica em "Tentar de novo" (a página repete a chamada).
    """
    st.error(causa, icon=":material/error:")
    if erro.tecnico and erro.codigo_suporte:
        st.caption(f"Código para suporte: {erro.codigo_suporte}. Informe este código em Ajuda.")
    return st.button("Tentar de novo", key=chave, icon=":material/refresh:")
