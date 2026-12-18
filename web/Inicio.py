"""Ponto de entrada da web do Assistente SEPLAG-MT (Streamlit). Rode: `MOCK=1 streamlit run web/Inicio.py`.

Sem `st.set_page_config(page_title=...)`: o título da aba vem de cada `st.Page`
("‹página› — Assistente SEPLAG-MT"), único por página (WCAG 2.4.2).

Fluxo de cada execução (moldura do protótipo aprovado, #124):
1. preferências de acessibilidade (sessão ou URL) e CSS do design system;
2. `st.navigation` com TODAS as páginas (escondido, `position="hidden"`), para que uma página sem
   permissão aberta por link mostre o estado "sem permissão" em vez de sumir;
3. cabeçalho azul (logo, Acessibilidade, conta); sem login, aba Início; com login, menu lateral
   montado pelas permissões de `GET /v1/auth/eu` (D1). Notificações, Meus dados e Ajuda saíram (#201);
4. a página escolhida, ou o estado de bloqueio (sem permissão, precisa entrar, já conectado);
   com aceite de termos pendente, a única página é Entrar, que mostra a S07 (fluxos §3.2);
5. rodapé com o aviso de protótipo, último bloco da área principal (AC-08).
"""

from __future__ import annotations

import streamlit as st
from componentes import sessao
from componentes.acessibilidade import sincronizar_preferencias
from componentes.layout import (
    abas_portal,
    barra_lateral,
    cabecalho,
    mostrar_bloqueio,
    mostrar_mensagem_topo,
    nota_mock,
)
from componentes.navegacao import ENTRAR, PAGINAS, acesso, pagina_inicial
from componentes.visual import aplicar_estilo, aviso_prototipo

sessao.entrar_automatico_mock()  # só com MOCK=1 e MOCK_ENTRAR_COMO=<perfil> (desenvolvimento)
usuario = sessao.usuario()
# Com login, o menu lateral começa aberto em qualquer perfil e largura de janela (o botão « o
# recolhe). Sem login não há menu: ele começa fechado e o portal.css o esconde.
st.set_page_config(initial_sidebar_state="collapsed" if usuario is None else "expanded")

prefs = sincronizar_preferencias(st.query_params, st.session_state)
topo = st.container(key="sx_topo")  # estilo + cabeçalho num bloco só (sem espaço extra no topo)
with topo:
    aplicar_estilo(prefs)  # mesmas escolhas que acabaram de ser regravadas em st.query_params

permissoes = sessao.permissoes()
inicial = pagina_inicial(permissoes)
paginas = {
    definicao.arquivo: st.Page(
        definicao.arquivo,
        title=definicao.titulo_aba,
        icon=definicao.icone,
        url_path=definicao.url_path,
        default=definicao is inicial,
    )
    for definicao in PAGINAS
}
atual = st.navigation(list(paginas.values()), position="hidden")

if sessao.consumir_ir_inicio():
    st.switch_page(paginas[inicial.arquivo])

definicao_atual = next(d for d in PAGINAS if paginas[d.arquivo] is atual)
sessao.registrar_pagina(definicao_atual.arquivo)  # a S13 sabe se acabou de chegar (atalho ou menu)

aceite_pendente = bool(sessao.aceites_pendentes())
if aceite_pendente and definicao_atual is not ENTRAR:
    st.switch_page(paginas[ENTRAR.arquivo])  # S07 é o único destino até o aceite

cabecalho(topo, paginas, usuario, prefs)
if usuario is None:
    # Telas de entrada (Entrar, Criar conta, Convite) não têm abas: o protótipo usa "Voltar ao portal".
    if not definicao_atual.so_anonimo or definicao_atual.url_path == "boas-vindas":
        abas_portal(paginas, definicao_atual)
else:
    barra_lateral(paginas, usuario, definicao_atual)
mostrar_mensagem_topo()

situacao = "permitido" if aceite_pendente else acesso(definicao_atual, permissoes)
if situacao == "permitido":
    atual.run()
else:
    mostrar_bloqueio(situacao, definicao_atual, paginas, inicial.arquivo)

aviso_prototipo(nota_mock())
