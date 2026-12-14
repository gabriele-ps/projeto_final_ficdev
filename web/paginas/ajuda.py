"""S21 Ajuda. Pública, para todos os perfis, antes e depois do login (item 5 da barra lateral, D5).

Placeholder do esqueleto (#20). O conteúdo de "Como usar" e o relato de acessibilidade (L19) entram
com a auditoria de acessibilidade, issue #75.
"""

import streamlit as st
from componentes.layout import pagina_em_construcao
from componentes.sessao import CHAVE_CORRELACAO

pagina_em_construcao(
    "Ajuda",
    "Como usar o assistente e o que fazer quando algo der errado.",
    issue=75,
)
st.subheader("Quando aparece um erro")
st.markdown(
    'Se a tela mostrar "Código para suporte", anote o código. Ele ajuda a equipe do projeto a '
    "encontrar o erro."
)
codigo = str(st.session_state.get(CHAVE_CORRELACAO) or "")[:8]
if codigo:
    st.caption(f"Código para suporte da sua última ação: {codigo}")
st.subheader("Canais oficiais da SEPLAG-MT")
st.info("Os canais oficiais aparecem aqui quando estiverem no acervo com fonte.", icon=":material/info:")
