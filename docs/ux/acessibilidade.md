# Acessibilidade — checklist eMAG 3.1 e WCAG 2.2 AA

> Issue #19 · Squad Experiência (`exp-acessibilidade`) · versão 0.1 (F0) · 12/12/2026
> Requisitos: RF27, RNF-UX-01, RNF-UX-02 (`docs/01-requisitos-e-regras.md`). Telas: `wireframes.md` §1.5 (PR #89).
> Valores de cor e contraste: [`design-system.md`](design-system.md).
> **Legenda:** `[ok]` feito no código desta issue · `[tela]` feito pelas telas (#20 em diante) · `[ADR #85]` pendente de decisão sobre script · `[verificar]` só se confirma com NVDA e navegador na F3 (#75).

## 1. Checklist de 15 itens (aplicar em todo PR de interface)

Os códigos AC-nn são os achados da revisão dos wireframes.

| # | Item | Como cumprir | WCAG · eMAG | Estado |
|---|---|---|---|---|
| 1 | **Idioma da página** `pt-BR` (AC-01) | O Streamlit gera `lang="en"`. A correção exige script. | 3.1.1 · eMAG 3.1 | `[ADR #85]` limitação até a aprovação |
| 2 | **Link "Ir para o conteúdo principal"** (AC-02) | Sem âncora nativa; exige script. A ordem de leitura começa no nome do produto. | 2.4.1 · eMAG 1.5 | `[ADR #85]` limitação |
| 3 | **Tabelas reais** (AC-03) | `st.table` até 50 linhas; acima, `st.dataframe` com paginação em `st.table` e "Baixar CSV". Seleção em tabela nunca é o único caminho. | 1.3.1 · eMAG 3.5 | `[tela]` |
| 4 | **Rótulo visível, com ajuda e erro dentro dele** (AC-05, AC-21) | `rotulo_campo()`; `help=` nunca carrega informação necessária; sem `label_visibility="collapsed"` (exceto `st.chat_input`). Opcionais terminam com "(opcional)". | 1.3.1, 3.3.2, 3.3.1 · eMAG 6.1 | `[ok]` função · `[tela]` uso |
| 5 | **Foco visível e foco não escondido** (AC-06, AC-09) | `:focus-visible` 3 px ≥ 3:1 e `scroll-padding` contra o `st.chat_input`. Foco programático (ex.: ir ao resumo de erros) não existe no Streamlit: o resumo vem **antes** do formulário. | 2.4.7, 2.4.11, 2.4.13 · eMAG 1.4 | `[ok]` CSS · foco programático `[ADR #85]` |
| 6 | **Resultado de ação no topo; toast só repete** (AC-07) | `st.success`/`st.error` fixo no topo + `st.toast` igual. | 4.1.3 | `[tela]` |
| 7 | **Contraste e cor não é único sinal** (AC-09, AC-13) | Pares medidos nos testes; situação, SLA e critérios com ícone + palavra (`rotulo_situacao`, `rotulo_sla`). | 1.4.1, 1.4.3, 1.4.11 · eMAG 3.11 | `[ok]` |
| 8 | **Gráficos com resumo e tabela** (AC-19, AC-20) | `resumo_texto()` sempre visível + `st.expander("Dados do gráfico (tabela)")` com `st.table`; só `st.altair_chart`, com `strokeDash` e forma além da cor. | 1.1.1, 1.4.1 · eMAG 3.6 | `[ok]` função · `[tela]` uso |
| 9 | **Ordem de leitura = Tab = visual** | Menu na barra lateral com `st.page_link` na ordem D5; um `st.title` por página; sem `st.columns` que invertam a leitura. | 1.3.2, 2.4.3 · eMAG 1.1 | `[tela]` · `[verificar]` |
| 10 | **Botão bloqueado explica o motivo antes** (AC-10) | Texto antes do botão (botão desabilitado não recebe foco). | 3.3.2 | `[tela]` |
| 11 | **Link que abre outra aba avisa** (AC-22) | Texto termina com "(abre em outra aba)". | 3.2.5 (AAA, adotado) · eMAG 1.8 | `[tela]` |
| 12 | **Título de aba único por etapa** | "‹etapa› — ‹página› — Assistente SEPLAG-MT" com `st.Page(title=...)`. | 2.4.2 · eMAG 1.6 | `[tela]` |
| 13 | **Chat lido como conversa** (AC-23) | Cada mensagem começa com "Você disse:" / "Assistente respondeu:" em texto. | 1.3.1, 4.1.3 | `[tela]` · `[verificar]` |
| 14 | **Textos nativos em inglês têm rótulo em português** (AC-24) | `st.file_uploader`, `st.audio_input`, `st.date_input`, menus do `st.dataframe`: rótulo em português logo acima dizendo o que fazer. | 3.1.2 (parcial) | limitação aceita · `[tela]` |
| 15 | **Texto grande, alto contraste, reflow e preferências** (AC-17, AC-18) | Camadas S20 (`montar_css`): 125% e 150%, alto contraste manual ou por `prefers-contrast`; reflow sem rolagem horizontal a 400%; escolhas em `st.session_state` + `st.query_params`; rascunho de formulário preservado; voz e resposta completa desligadas por padrão. | 1.4.4, 1.4.10, 1.4.12, 2.2.1 · eMAG 3.9 | `[ok]` CSS · `[verificar]` a 400% · persistência na conta `[L12, #84]` |

Itens de apoio já previstos nas telas: diálogos com o cancelar antes do confirmar e Esc fecha (regra 6), linguagem simples (RNF-UX-02, regra 9). A página "Ajuda" (AC-25, S21) saiu da interface por decisão da #201.

## 2. Matriz WCAG 2.2 AA e eMAG 3.1

Colunas: **possível** (o Streamlit entrega ou basta configurar), **contornado** (solução própria sem script) e **limitação** (não dá sem script ou sem mudar o Streamlit).

| Critério | Possível | Contornado | Limitação |
|---|---|---|---|
| 1.1.1 Conteúdo não textual | Texto alternativo em imagens (`st.image(caption=)`) | Resumo textual + tabela ao lado de cada gráfico | Altair sem descrição nativa para leitor de tela |
| 1.3.1 Informação e relações | `st.table`, títulos (`st.title`/`header`), rótulos de campo | Erro e ajuda dentro do rótulo | `st.dataframe` é canvas: não é lido célula a célula |
| 1.3.2 Sequência significativa | Ordem do DOM = ordem da tela | Menu com `st.page_link` na ordem D5 (`st.navigation(position="hidden")`) | Colunas no celular empilham na ordem do código |
| 1.4.1 Uso de cor | — | Ícone + palavra em todo status; gráficos com tracejado e forma | — |
| 1.4.3 Contraste mínimo | Tema em `config.toml` | Tokens medidos; `st.caption` sem opacidade reduzida | Texto dentro de componentes de terceiros do Streamlit não é medido por nós `[verificar]` |
| 1.4.4 Redimensionar texto | Zoom do navegador a 200% | Camadas "Grande" e "Muito grande" em rem | `[verificar]` a 200% |
| 1.4.10 Reflow | Layout responsivo do Streamlit | `st.columns` vira uma coluna; sem largura fixa em px | `st.dataframe` rola na horizontal `[verificar]` a 400% |
| 1.4.11 Contraste não textual | `borderColor` do tema | Borda de campo 4,56:1; foco 6,39:1 | — |
| 1.4.12 Espaçamento de texto | Não bloqueamos CSS do usuário | Sem alturas fixas em texto | `[verificar]` |
| 2.1.1 Teclado | Widgets nativos (BaseWeb) são operáveis | Toda ação tem botão; nada depende de arrastar, passar o mouse ou clicar em linha de tabela | Gráfico Altair não é navegável por teclado; a tabela cumpre o papel |
| 2.1.2 Sem armadilha de teclado | `st.dialog` fecha com Esc | — | `[verificar]` no NVDA |
| 2.4.1 Blocos | Barra lateral e regiões nativas | — | **Link de salto `[ADR #85]`** |
| 2.4.2 Título da página | `st.Page(title=)` | Título por etapa e por `?protocolo=` | — |
| 2.4.3 Ordem do foco | Ordem do DOM | Texto de bloqueio antes do botão | Sem foco programático `[ADR #85]` |
| 2.4.6 Cabeçalhos e rótulos | `st.title/header/subheader` | Um `st.title` por página; rótulos descritivos | — |
| 2.4.7 Foco visível | Padrão do navegador | `:focus-visible` 3 px próprio | — |
| 2.4.11 Foco não encoberto (2.2) | — | `scroll-padding`; rodapé não fixo | `st.chat_input` é fixo no fim da página `[verificar]` |
| 2.4.13 Aparência do foco (2.2, AAA, adotado) | — | 3 px, ≥ 3:1 | — |
| 2.5.7 Movimentos de arrastar (2.2) | — | Sem arrastar | — |
| 2.5.8 Tamanho do alvo (2.2) | — | `min-height: 2.5rem` em botões e links | Itens internos do `st.selectbox` `[verificar]` |
| 3.1.1 Idioma da página | — | — | **`lang="en"` no `<html>` `[ADR #85]`** |
| 3.1.2 Idioma das partes | — | — | Textos nativos em inglês (item 14) |
| 3.2.2 Na entrada | Sem mudança de contexto ao digitar | Envio só por botão | — |
| 3.3.1 Identificação do erro | `st.error` | Resumo antes do formulário + erro no rótulo | Foco não vai ao resumo `[ADR #85]` |
| 3.3.2 Rótulos ou instruções | `label` obrigatório nos widgets | Frase de abertura "Todos os campos são obrigatórios, exceto…" | — |
| 3.3.7 Entrada redundante (2.2) | `st.session_state` | Rascunho preservado após 401 | — |
| 3.3.8 Autenticação acessível (2.2) | Campo de senha aceita colar e gerenciador de senhas | Código de 6 dígitos aceita colar | `[verificar]` |
| 4.1.2 Nome, função, valor | Widgets nativos expõem nome e função | `st.feedback` evitado (ícone sem nome) | `[verificar]` com NVDA |
| 4.1.3 Mensagens de status | `st.spinner`, `st.status`, alertas | Resultado escrito no topo; toast só repete | Nem todo alerta anuncia no leitor de tela `[verificar]` |
| eMAG: marcação, conteúdo, apresentação, comportamento, multimídia, formulários | Conforme linhas acima | Áudio com transcrição editável e botão "Ouvir" (F2) | VLibras: ver §3 |

## 3. Registro de limitações do Streamlit

| # | Limitação | Impacto | Mitigação atual | Decisão |
|---|---|---|---|---|
| L-A1 | `lang="en"` no `<html>` (AC-01) | Leitor de tela pode ler português com pronúncia inglesa | Nenhuma por CSS | `[ADR #85]` |
| L-A2 | Sem link de salto (AC-02) | Usuário de teclado passa pela barra lateral toda vez | Menu curto; conversas recentes dentro de `st.expander` | `[ADR #85]` |
| L-A3 | Sem foco programático (AC-06) | Após erro ou diálogo o foco não vai ao lugar certo | Resumo de erros antes do formulário; título do diálogo como pergunta; cancelar antes de confirmar | `[ADR #85]` |
| L-A4 | `st.dataframe` é canvas | Não é lido célula a célula | `st.table` até 50 linhas; paginação e CSV acima | Aceita |
| L-A5 | Altair/Vega é imagem para leitor de tela | Gráfico sem alternativa | `resumo_texto()` + tabela equivalente | Aceita |
| L-A6 | Textos fixos em inglês em `file_uploader`, `audio_input`, `date_input`, `dataframe` (AC-24) | Mistura de idiomas | Rótulo em português acima | Aceita |
| L-A7 | Tema só claro/escuro; alto contraste é CSS sobre seletores `data-testid` | Pode quebrar em atualização do Streamlit | Versão fixada na #20; teste manual a cada upgrade | Aceita |
| L-A8 | `st.chat_input` fixo no fim | Pode cobrir foco (2.4.11) | `scroll-padding-bottom: 8rem` | `[verificar]` |
| L-A9 | `st.toast` some sozinho | Pode não ser lido | Mensagem fixa no topo | Aceita |
| L-A10 | Persistência das preferências na conta (L12) | Perde ao trocar de navegador | `st.session_state` + `st.query_params` | Pendente #84 |
| L-A11 | **VLibras** (Libras) | Widget oficial exige carregar script externo do governo federal | Não implementado: depende do ADR #85 (script) e de avaliar privacidade (script de terceiro) | Viabilidade técnica incerta; **documentada como limitação** até o ADR. Alternativas hoje: linguagem simples, áudio (TTS) e texto |

## 4. Procedimento de teste manual (por tela, antes de cada PR de interface)

**Preparo:** Chrome ou Edge atualizados, NVDA (gratuito) com voz em português, dados fictícios, tela a 100%.

1. **Só teclado (sem mouse)**
   - `Tab` percorre todos os controles na ordem visual; `Shift+Tab` volta; nada fica inalcançável.
   - `Enter`/`Espaço` ativam botões; `Esc` fecha diálogos e popovers; não há armadilha.
   - O anel de foco (3 px) aparece em cada controle e nunca fica atrás do campo do chat.
   - Todas as ações possíveis com mouse são possíveis só com o teclado (inclusive abrir um item de lista).
2. **NVDA** (`Ctrl+Alt+N` abre; `Insert+Espaço` alterna modo de navegação)
   - Cada campo é anunciado com rótulo, ajuda, "opcional" e erro.
   - Títulos (`H`) formam um esboço coerente; regiões (`D`) e tabelas (`T`) são anunciadas.
   - Status e erros são anunciados (spinner, `st.error`, resultado no topo).
   - Selos de situação e SLA são lidos como palavra ("Prazo vencido"), não só pelo ícone.
   - No chat, cada mensagem é lida como "Você disse:" / "Assistente respondeu:".
   - Anotar o idioma da pronúncia (limitação L-A1).
3. **Zoom 200%** (Ctrl +): sem perda de conteúdo ou função, sem rolagem horizontal exceto tabelas largas.
4. **Zoom 400%** (equivale a 320 px de largura): conteúdo em uma coluna, sem rolagem horizontal exceto tabelas; botões inteiros e legíveis.
5. **Camadas S20:** repetir 1 e 3 com "Grande", "Muito grande" e "Alto contraste"; conferir que nada sobrepõe nada.
6. **Cores:** simular escala de cinza (DevTools > Renderização): situação e prazo continuam distinguíveis.
7. **Sistema:** ativar "Contraste alto" do Windows e conferir `forced-colors`; ativar "Reduzir animações".
8. Registrar achados em `docs/evidencias/acessibilidade/` (data, tela, navegador, leitor, item do checklist, passou ou falhou).

## 5. Tabela de contraste

Tabela completa (camada normal e alto contraste) em [`design-system.md` §2](design-system.md#2-paleta-e-contraste-medido). Gerada por `web/estilo/tokens.py` e verificada em `tests/unit/web/test_web_tokens.py` (cada par vira um caso de teste: se alguém mudar uma cor e o contraste cair, o teste falha).

## 6. Itens `[verificar]` para o teste real com NVDA (F3, #75)

- V1: leitura do menu `st.page_link` na ordem D5 e da barra lateral recolhida no celular.
- V2: anúncio de `st.error`, `st.status` e `st.spinner` como mensagem de status (4.1.3).
- V3: `st.badge` com ícone: o ícone Material é lido como texto estranho? (se sim, `st.markdown` só com o texto).
- V4: `st.dialog`: onde o foco cai ao abrir e ao fechar.
- V5: `st.segmented_control` e `st.pills`: lidos como grupo de opções, com estado "selecionado".
- V6: `st.chat_input` fixo: foco encoberto (2.4.11) e `scroll-padding`.
- V7: alto contraste por CSS em todos os componentes e `forced-colors`.
- V8: texto de 150% e zoom de 400% em páginas com `st.columns` e `st.dataframe`.
- V9: tamanho do alvo (2.5.8) em itens internos de `st.selectbox` e `st.multiselect`.
- V10: `st.html` com `<style>` não deve criar região vazia anunciada.

## 7. Pendentes do ADR #85 (script no navegador)

Não há script nesta entrega. Até a aprovação do ADR, os itens abaixo são **limitações registradas**:

| Item | Wireframes | Por que precisa de script | Se aprovado |
|---|---|---|---|
| AC-01 `lang="pt-BR"` | §1.5 item 11 | `<html lang>` só se altera pelo DOM | Script mínimo que define `lang` |
| AC-02 link "Ir para o conteúdo principal" | §1.2 item (0) | Âncora de salto não existe no Streamlit | Componente HTML ou script que cria o link |
| AC-06 foco programático | §1.4, §1.5 item 6 | `focus()` só por JS | Foco no resumo de erros e no diálogo |
| VLibras | — | Widget oficial é script externo | Avaliar privacidade e viabilidade |

## 8. Como este checklist se mantém

Cada PR de interface cola neste formato: itens 1 a 15 com `passou`, `não se aplica` ou `limitação (L-An)`, mais o resultado do `pytest tests/unit/web`. A auditoria completa das telas é a issue da F3 (#75).
