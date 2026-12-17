"""S01 Boas-vindas (RF29). Pública.

Saudação e cartões dos serviços (`GET /v1/servicos`, sem GERAL, com `descricao` na dica).
Os painéis "faz / não faz" e "Sua privacidade" saíram da tela (decisão do Squad Experiência, 15/12);
os termos continuam no cadastro.
As perguntas de exemplo ficam no Assistente (S08, #66), como no protótipo (Squad Experiência, #124).
O aviso de protótipo é o último bloco (desenhado pelo `Inicio.py`).

Visual do protótipo aprovado (#124): destaque (sem botões: "Acessar minha conta" fica no cabeçalho e
a tela de entrar leva a "Criar conta"), grade de cartões com ícone, painel "Precisa de ajuda?"
e as seções obrigatórias (RF29) em painéis brancos (`componentes/portal.py`).

Dado da API (tag) vai escapado no rótulo do botão do cartão.
"""

import streamlit as st
from cliente_api import ErroApi, Servico
from componentes import sessao
from componentes.layout import mostrar_erro
from componentes.portal import cartao, destaque, grade, icone_servico, painel
from componentes.texto import escapar_markdown


def _ir_para_entrar(servico: Servico) -> None:
    """Guarda o serviço escolhido (o Assistente o usa depois do login, #66) e vai para Entrar."""
    sessao.guardar_intencao("perguntar", servico["codigo"])
    st.switch_page("paginas/publico_entrar.py")


def _dica(servico: Servico, rotulo: str) -> str:
    """Dica do cartão (passar o mouse ou focar): a ação e, se vier, a descrição do serviço, escapada."""
    descricao = servico.get("descricao")
    return f"Perguntar sobre {rotulo}" + (f". {escapar_markdown(descricao)}" if descricao else "")


def _cartao(servico: Servico) -> None:
    """Cartão do protótipo (`.tile`): o cartão inteiro é o botão "perguntar" (ícone + nome).

    O pedido formal fica depois do login, em "Nova solicitação" (decisão do Squad Experiência, #124).
    A descrição vai para a dica do cartão; o tipo de atendimento fica fora (grade sem poluição).
    O nome vem da API: no rótulo do botão vai escapado (nunca vira markdown).
    """
    codigo = servico["codigo"]
    rotulo = escapar_markdown(servico["tag"])
    with cartao(codigo):
        if st.button(
            rotulo,
            key=f"bv_perguntar_{codigo}",
            icon=icone_servico(codigo),
            help=_dica(servico, rotulo),
            width="stretch",
        ):
            _ir_para_entrar(servico)


with destaque():
    st.title("Tire suas dúvidas sobre serviços da SEPLAG-MT")
    st.write(
        "Um assistente virtual que responde com base em documentos oficiais e mostra de onde tirou "
        "cada informação."
    )

st.header("Serviços", divider=False)
servicos: list[Servico] = []
try:
    with st.spinner("Carregando serviços..."):
        servicos = sessao.cliente().listar_servicos()
except ErroApi as erro:
    if mostrar_erro("Não conseguimos carregar a lista de serviços.", erro, chave="servicos_tentar"):
        st.rerun()
else:
    # GERAL é assunto do chat, não serviço: não vira cartão (wireframes §1.6).
    cartoes = [s for s in servicos if s["codigo"] != "GERAL"]
    if not cartoes:
        st.info("Os serviços estão sendo atualizados. Você ainda pode conversar com o assistente.")
    with grade("servicos"):
        for servico in cartoes:
            _cartao(servico)

with painel("ajuda"):
    st.markdown("**Precisa de ajuda?**")
    st.write("Converse com o assistente virtual para obter orientações.")
    if st.button("Acessar assistente virtual", key="bv_assistente", type="primary"):
        st.switch_page("paginas/publico_entrar.py")
