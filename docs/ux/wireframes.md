# Wireframes — Assistente Inteligente SEPLAG-MT

> Issue #18 · Squad Experiência · versão 0.2 (F0) · 13/12/2026 (alinhada ao contrato 1.3.0)
> Protótipo acadêmico — **não é canal oficial da SEPLAG-MT**.
>
> **Nota (#201):** as telas S18 Notificações, S19 Meus dados e S21 Ajuda saíram da interface por decisão do Squad Experiência (não são requisito dos PDFs do professor; RF21, RF22 e RF25 são da equipe). As seções abaixo ficam como registro; as rotas do contrato continuam.
>
> Este arquivo complementa [`fluxos.md`](fluxos.md). Os códigos de tela (`S01`–`S21`, `E01`–`E10`), as decisões `D1`–`D9`, os rótulos de situação (fluxos §6), as mensagens de erro (fluxos §7), os estados de cada tela (fluxos §8), as pendências `P1`–`P5` (fluxos §9) e as lacunas `L01`–`L22` (fluxos §10) são **os mesmos** nos dois arquivos. Se houver diferença, vale `fluxos.md` e este arquivo deve ser corrigido.
>
> Fontes: `docs/01-requisitos-e-regras.md` (RF, RN, §5, §6.3, §8, §10, §11), `docs/02-arquitetura-e-fluxogramas.md` (§3, §4, §10, §11), `contracts/openapi.yaml` **1.3.0**, decisões do Núcleo na issue #84, ADR-006 e ADR-007. Nomes de arquivo: os do esqueleto da issue #20 (`web/paginas/`, `web/componentes/`).

## Sumário

1. [Convenções](#1-convenções)
   - [1.1 Como ler os wireframes](#11-como-ler-os-wireframes)
   - [1.2 Layout base e barra lateral](#12-layout-base-e-barra-lateral)
   - [1.3 Componentes Streamlit usados](#13-componentes-streamlit-usados)
   - [1.4 Padrões de estado (vazio, carregando, erro, sem permissão)](#14-padrões-de-estado)
   - [1.5 Acessibilidade comum a todas as telas](#15-acessibilidade-comum-a-todas-as-telas)
   - [1.6 Dados fictícios e rótulos de serviço](#16-dados-fictícios-e-rótulos-de-serviço)
2. [Telas do solicitante (S01–S21)](#2-telas-do-solicitante-s01s21)
3. [Telas da equipe SEPLAG (E01–E10)](#3-telas-da-equipe-seplag-e01e10)
4. [Tabela tela × RF × endpoint](#4-tabela-tela--rf--endpoint)
5. [Pendências e lacunas novas](#5-pendências-e-lacunas-novas)

---

## 1. Convenções

### 1.1 Como ler os wireframes

Os wireframes são de baixa fidelidade: mostram **o que existe na tela e em que ordem**, não cores nem medidas finais (essas ficam no design system em `web/estilo/`).

| Notação | Significado | Componente Streamlit |
|---|---|---|
| `[ Texto ]` | Botão | `st.button` |
| `[[ Texto ]]` | Botão principal da tela (um só por tela) | `st.button(type="primary")` |
| `[ Texto ↗ ]` / `Texto ↗` | Link que abre outra aba; o texto real termina com "(abre em outra aba)" (§1.5, item 16) | `st.link_button` ou link em `st.markdown` |
| `‹Rótulo› [________]` | Campo de texto | `st.text_input` / `st.text_area` |
| `‹Rótulo› [ opção ▾ ]` | Lista de escolha | `st.selectbox` / `st.multiselect` |
| `( Pílula )` | Pílula selecionável | `st.pills` |
| `[x]` / `[ ]` | Caixa de marcação | `st.checkbox` |
| `(o)` / `( )` | Interruptor ligado/desligado | `st.toggle` |
| `{icone}` | Ícone Material Symbols (`:material/icone:`), **sempre com texto ao lado** | — |
| `▸ Título` / `▾ Título` | Seção recolhível fechada/aberta | `st.expander` |
| `═ Aba1 │ Aba2 ═` | Abas | `st.tabs` |
| `┌ Diálogo ┐` | Janela de confirmação | `@st.dialog` |
| `…` | Conteúdo que se repete | — |
| `‹pendente: Lxx›` | Depende de lacuna de contrato ou pendência (ver §5 e fluxos §9–§10) | — |

Cada tela tem cinco blocos fixos:

1. **Wireframe** (layout da barra lateral e da área principal).
2. **Componentes** (só os que existem no Streamlit e estão na stack do §3).
3. **Microtextos** (linguagem simples, tom do assistente pendente de P5).
4. **Acessibilidade**: rótulos e **ordem de leitura e foco** (numerada, igual à ordem do Tab).
5. **Contrato**: endpoint(s) do OpenAPI e RF atendido. Os estados vazio/carregando/erro/sem permissão estão em fluxos §8; aqui só aparecem detalhes visuais extras.

### 1.2 Layout base e barra lateral

Toda página logada usa o mesmo esqueleto (componente `web/componentes/layout.py`, a criar no esqueleto Streamlit):

```
┌─ BARRA LATERAL (st.sidebar) ─┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ (0) Ir para o conteúdo       │  Título da página (st.title)                     │
│     principal  ‹ADR #85›     │  Uma frase do que se faz aqui (st.caption)       │
│ (1) Assistente SEPLAG-MT     │                                                  │
│     Protótipo acadêmico      │  Conteúdo da tela                                │
│                              │                                                  │
│ (2) [ {notifications}        │                                                  │
│       Notificações (3) ]     │                                                  │
│                              │                                                  │
│ (3) [ {add} Nova conversa ]  │                                                  │
│     ▸ Conversas recentes     │                                                  │
│       (só S08)               │                                                  │
│                              │                                                  │
│ (4) Atendimento              │                                                  │
│       Assistente             │                                                  │
│       Minhas solicitações    │                                                  │
│       Nova solicitação       │                                                  │
│     Equipe SEPLAG (D1)       │                                                  │
│     Gestão (D1)              │                                                  │
│     Conta                    │                                                  │
│       Notificações           │                                                  │
│       Meus dados             │                                                  │
│                              │                                                  │
│ (5) ▸ Acessibilidade (S20)   │                                                  │
│     {help} Ajuda             │                                                  │
│                              │  ── fim do conteúdo ──                           │
│ (6) Maria · [ {logout} Sair ]│  {info} Protótipo acadêmico — não é canal        │
│                              │  oficial da SEPLAG-MT.                           │
└──────────────────────────────┴──────────────────────────────────────────────────┘
```

Regras do layout:

- **(0) Link "Ir para o conteúdo principal"** (AC-02, **pendente ADR #85**): primeiro item da ordem de leitura e foco, antes do nome do produto. Leva ao título da área principal. Depende de script aprovado em ADR (o Streamlit não oferece âncora de salto nativa); até o ADR, o item não existe e a ordem começa em (1).
- **Ordem fixa da barra lateral (D5)**: (0) ir para o conteúdo, (1) nome do produto, (2) sino, (3) nova conversa e conversas recentes (só na página Assistente), (4) menu, (5) acessibilidade e Ajuda, (6) conta e Sair. Como o `st.navigation` desenha o menu no topo da barra lateral por padrão, a web usa `st.navigation(paginas, position="hidden")` e desenha o menu com `st.page_link` na posição (4). Assim a ordem de leitura fica igual à do D5.
- **Conversas recentes (3)** (AC-06): as 10 conversas mais recentes (fixadas primeiro) ficam dentro de `st.expander("Conversas recentes")`, para a lista não empurrar o menu para longe na ordem de leitura. Detalhe em S08.
- **Menu por permissão (D1)**: só aparecem as páginas cujas permissões estão em `UsuarioSessao.permissoes`. Seção sem página visível não aparece. Rótulos e ícones do menu:

| Seção | Página | Ícone | Permissão |
|---|---|---|---|
| Atendimento | Assistente | `chat` | `chat:usar` |
| Atendimento | Minhas solicitações | `folder_open` | `solicitacao:propria` |
| Atendimento | Nova solicitação | `add_circle` | `solicitacao:propria` |
| Equipe SEPLAG | Fila de solicitações | `list_alt` | `fila:ver` |
| Equipe SEPLAG | Painel de indicadores | `monitoring` | `dashboard:ver` |
| Equipe SEPLAG | Relatório gerencial | `summarize` | `relatorio:gerar` |
| Gestão | Acervo | `library_books` | `acervo:gerenciar` |
| Gestão | Auditoria | `policy` | `auditoria:ver` |
| Gestão | Administração | `admin_panel_settings` | `admin:gerenciar` |
| Conta | Notificações | `notifications` | `conta:propria` |
| Conta | Meus dados | `badge` | `conta:propria` |
| (público) | Boas-vindas · Entrar · Criar conta | `home` · `login` · `person_add` | `publico` |

- **Sino (2)**: botão com o texto "Notificações (N)" (ou só "Notificações" quando N = 0 ou quando a contagem falhou). O número vem de `GET /v1/notificacoes?nao_lidas=true&por_pagina=1` (campo `nao_lidas`) e é atualizado a cada troca de página. Clique leva a S18.
- **Acessibilidade (5)**: painel S20, desenhado pelo componente `web/componentes/acessibilidade.py` em todas as páginas; não é página do menu.
- **Ajuda (5)** (AC-25): `st.page_link` "Ajuda" em **todas** as telas, inclusive antes do login, logo depois do painel de acessibilidade. A página de Ajuda explica como usar o assistente, o que fazer em cada tipo de erro e para que serve o "código para suporte". **Não indica canal oficial nem contato que não exista**: no protótipo, o código serve para a equipe do projeto achar o erro nos logs. É a tela **S21** (wireframe em §2).
- **Sair (6)**: `POST /v1/auth/logout`, limpa `st.session_state` e volta para S01 com `st.success("Você saiu da sua conta.")` no topo (o toast só repete, regra 7 da §1.5).
- **Rodapé no fim do conteúdo** (AC-08): o aviso "Protótipo acadêmico — não é canal oficial da SEPLAG-MT." aparece em **todas** as páginas, inclusive antes do login, como **último bloco da área principal** (componente `rodape_prototipo()`), **não fixo** na tela. Uma faixa fixa cobriria conteúdo e o foco do teclado ao rolar (WCAG 2.4.11). O CSS do design system usa `scroll-padding` para que o foco nunca fique escondido atrás do `st.chat_input`. O mesmo texto também fica como `st.caption` no item (1) da barra lateral, então continua visível em qualquer ponto da página no computador.
- **Antes do login**: a barra lateral tem só (0), (1), o menu público (Boas-vindas, Entrar, Criar conta) e (5) Acessibilidade e Ajuda.
- **Celular (RNF-UX-05)**: a barra lateral recolhe sozinha (comportamento do Streamlit); `st.columns` vira uma coluna só; nenhuma tela depende de passar o mouse por cima.

### 1.3 Componentes Streamlit usados

Só componentes nativos do Streamlit (stack §3, linha "Frontend"). Nenhum componente de terceiros (`streamlit-*`) e nenhum HTML/JS próprio além do CSS e dos scripts aprovados em ADR (AC-01, **pendente ADR #85**: idioma da página, link de salto e estilos de foco).

| Uso | Componentes |
|---|---|
| Navegação | `st.navigation(position="hidden")`, `st.Page`, `st.page_link`, `st.switch_page`, `st.query_params` |
| Estrutura | `st.sidebar`, `st.columns`, `st.container(border=True)`, `st.tabs`, `st.expander`, `st.popover`, `@st.dialog`, `@st.fragment` |
| Texto | `st.title`, `st.header`, `st.subheader`, `st.markdown` (sem `unsafe_allow_html`), `st.caption`, `st.text` (conteúdo não confiável), `st.code`, `st.json`, `st.badge` |
| Entrada | `st.text_input`, `st.text_area`, `st.selectbox`, `st.multiselect`, `st.pills`, `st.segmented_control`, `st.checkbox`, `st.toggle`, `st.date_input`, `st.number_input`, `st.file_uploader`, `st.audio_input`, `st.form` + `st.form_submit_button`, `st.button`, `st.link_button`, `st.download_button` |
| Chat | `st.chat_message`, `st.chat_input(accept_file="multiple", file_type=[...])`, `st.write_stream` |
| Mídia | `st.audio` (tocar a resposta "Ouvir") |
| Dados | `st.metric(delta=None)`, `st.table`, `st.dataframe` (só acima de 50 linhas, sempre com alternativa), `st.altair_chart` |
| Retorno ao usuário | `st.spinner`, `st.status`, `st.progress`, `st.toast`, `st.info`, `st.success`, `st.warning`, `st.error` |

Regras:
- Conteúdo vindo de usuário ou de documento (descrição do pedido, dados extraídos, trechos de anexo) é mostrado com `st.text` ou `st.code`, **nunca** com `st.markdown` (RNF-SEG-08, fluxos §5.3).
- "Copiar" no chat usa o botão de cópia nativo do `st.code`, dentro de um `st.popover` (o Streamlit não tem botão de área de transferência solto).
- **Avaliação de resposta** (AC-04): dois `st.button`, "Sim, ajudou" e "Não ajudou". Não usamos `st.feedback`, cujos ícones não têm nome acessível em português.
- **Tabelas** (AC-03): até 50 linhas, `st.table` (HTML de tabela real, lido célula a célula pelo leitor de tela). Acima de 50 linhas, `st.dataframe`, sempre com alternativa: paginação em `st.table` de 50 linhas e "Baixar CSV". Seleção de linha em `st.dataframe` nunca é o único jeito de abrir um item: sempre há um botão ou `st.selectbox` equivalente.
- **Gráficos** (AC-19): só `st.altair_chart`, porque ele permite diferenciar séries por tracejado (`strokeDash`) e forma do marcador, além da cor. `st.line_chart` e `st.bar_chart` não permitem isso.
- **Textos nativos em inglês** (AC-24): alguns componentes trazem textos fixos em inglês que o Streamlit não deixa traduzir (`st.file_uploader`: "Drag and drop files here", "Browse files"; `st.audio_input`; `st.date_input`; `st.dataframe`: menus da tabela). É uma limitação aceita e registrada. Para contornar, cada um desses componentes tem um rótulo em português logo acima, que diz o que fazer (ex.: "Escolha os arquivos no botão abaixo. Até 10 arquivos de até 4 MB cada.").
- **Versão mínima do Streamlit**: `streamlit>=1.68` no `pyproject.toml` (#90), que cobre `st.navigation(position="hidden")`, `st.badge` e `st.chat_input(accept_file=...)`.

### 1.4 Padrões de estado

Padrões visuais usados pela tabela de fluxos §8. Cada tela segue a linha dela naquela tabela; os textos são os de lá.

```
CARREGANDO                         VAZIO
┌──────────────────────────────┐   ┌──────────────────────────────────────────┐
│ ◌ Carregando suas            │   │ {info} Você ainda não abriu nenhuma      │
│   solicitações…              │   │ solicitação. Para pedidos formais, use   │
│ (st.spinner com o que está   │   │ "Nova solicitação" ou pergunte ao        │
│  acontecendo; nunca em branco)│  │ assistente.                              │
└──────────────────────────────┘   │ [[ Nova solicitação ]] [ Ir ao assistente ]│
                                   └──────────────────────────────────────────┘
ERRO                               SEM PERMISSÃO (aberta por link antigo)
┌──────────────────────────────┐   ┌──────────────────────────────────────────┐
│ {error} Não conseguimos      │   │ {warning} Você não tem acesso a esta     │
│ carregar suas solicitações.  │   │ área. Se precisar, fale com o            │
│ [ Tentar de novo ]           │   │ administrador.                           │
│ Código para suporte: 0b8f3c2e│   │ [ Ir para a página inicial ]             │
│ Informe este código à equipe │   └──────────────────────────────────────────┘
│ do projeto.                  │
└──────────────────────────────┘

ERRO DE CAMPO (422) — resumo ANTES do formulário, erro também no rótulo
┌──────────────────────────────────────────────────────────────┐
│ {error} Confira 2 campos: CPF, Senha.                        │
│                                                              │
│ CPF — erro: este CPF não é válido (só números ou com pontos  │
│ e traço)                                                     │
│ [___.___.___-__]                                             │
│ {error} Este CPF não é válido. Confira os números.           │
└──────────────────────────────────────────────────────────────┘
```

| Estado | Componente | Regra |
|---|---|---|
| Carregando (curto) | `st.spinner("‹o que está acontecendo›…")` | Sempre diz o quê. Botão da ação fica desabilitado durante a chamada (evita clique duplo). |
| Carregando (etapas longas) | `st.status("‹etapa›", expanded=True)` | Gerar relatório, enviar vários anexos, reindexar. Cada etapa vira uma linha com ícone + texto. |
| Vazio | `st.info` + botão da próxima ação | Explica por que está vazio e o que fazer. Filtro sem resultado sempre oferece "Limpar filtros". |
| Erro | `st.error` + "Tentar de novo" | Causa em linguagem simples. Erro técnico (5xx, sem conexão) mostra "Código para suporte: ‹8 primeiros caracteres do X-Correlation-ID›. Informe este código à equipe do projeto." em `st.caption` (a página Ajuda saiu na #201). |
| Erro de campo (422) (AC-05) | Resumo `st.error` **antes** do formulário + erro no **rótulo** do campo + `st.caption` abaixo do campo | O resumo lista os campos com problema na ordem do formulário. O rótulo passa a dizer o erro (ex.: "CPF — erro: este CPF não é válido"), porque é o que o leitor de tela lê ao chegar no campo. A web **não move o foco** (o Streamlit não oferece foco programático, AC-06); o resumo vem antes para ser lido primeiro. |
| Sucesso de ação (AC-07) | `st.success` (ou `st.error`) fixo no topo da área principal + `st.toast` | O resultado sempre fica escrito no topo até a próxima ação. O toast **só repete** a confirmação (some sozinho e pode não ser lido). Onde as telas abaixo citam "toast ‹texto›", vale este par. |
| Sem permissão | Página fora do menu (D1); se aberta por link: `st.warning` + "Ir para a página inicial" | Nunca mostra o nome técnico da permissão ao solicitante (fluxos §7). |
| Modo leitura | `st.info("Modo leitura: ...")` no topo | Auditor na fila e na mesa; mesa sem ações na situação atual. |

### 1.5 Acessibilidade comum a todas as telas

Critérios do `exp-acessibilidade` (eMAG 3.1 e WCAG 2.2 AA, RNF-UX-01) aplicados a todos os wireframes:

1. **Todo campo tem `label` visível, com a ajuda dentro do rótulo** (AC-05). Ex.: "CPF (só números ou com pontos e traço)". O parâmetro `help` (ícone de interrogação) não é usado para informação necessária. Não usamos `label_visibility="collapsed"`, exceto no `st.chat_input` (o texto de exemplo "Escreva sua pergunta" é o rótulo acessível).
2. **Ícone nunca sozinho.** Todo botão e todo status tem texto. Ícones são decorativos. Status de critério ou verificação traz a **palavra** do estado (AC-13): "{check} Atendido: 8 caracteres ou mais", "{close} Falta: um número".
3. **Cor nunca é o único sinal.** Situação e prazo usam ícone + texto (fluxos §6). Gráficos usam tracejado e forma além da cor (§1.3).
4. **Ordem de leitura = ordem do Tab = ordem visual**: (0) ir para o conteúdo → barra lateral (D5) → título → avisos e resumo de erros → conteúdo → ação principal → ações secundárias → rodapé. Cada tela numera essa ordem.
5. **Sem atalho de teclado próprio** que conflite com leitor de tela. Foco visível: ver item 12.
6. **Diálogos (`st.dialog`)** (AC-06): no DOM, o botão que cancela vem **antes** do que confirma; Esc fecha sem fazer nada. A web não promete foco inicial em nenhum elemento (o Streamlit não oferece foco programático). O primeiro elemento do diálogo é sempre o título em forma de pergunta.
7. **Mensagens de resultado** (AC-07): `st.success`/`st.error` fixo no topo; o `st.toast` só repete (§1.4).
8. **Gráficos** (AC-03, AC-20): cada gráfico tem um **resumo em texto sempre visível**, gerado pela função testada `resumo_texto()` (regras fixas, sem LLM), e um `st.expander("Dados do gráfico (tabela)")` com `st.table` (E05).
9. **Linguagem simples (RNF-UX-02)**: frases curtas, voz ativa, "você", sem siglas sem explicação. Datas em DD/MM/AAAA e horas no fuso de Cuiabá.
10. **Tamanho do texto e alto contraste** (S20) valem para todas as telas.
11. **Idioma da página `lang="pt-BR"`** (AC-01, **pendente ADR #85**): o Streamlit gera `lang="en"`; a correção depende de script aprovado em ADR. Sem ela, leitores de tela podem ler o português com pronúncia inglesa.
12. **Cores e foco** (AC-09): texto com contraste ≥ 4,5:1 (≥ 3:1 para texto grande e para bordas de componentes); foco com `:focus-visible` de 3 px e contraste ≥ 3:1 contra o fundo, em todos os temas (normal e alto contraste). Tokens em `web/estilo/tokens.py`.
13. **Botão bloqueado explica o motivo antes** (AC-10): quando uma ação está desabilitada, o motivo aparece em texto **antes** do botão (botão desabilitado não recebe foco, então um texto depois dele pode não ser lido). **Preferência, decidida na implementação da #65 e aceita pela revisão de acessibilidade:** sempre que der, o botão fica **ativo** e o motivo aparece em aviso (`st.warning`) antes dele; clicar antes da hora só repete o aviso, sem chamar a API. Vale para a S04 (429, bloqueio temporário), a S05 (depois de 5 erros do código) e a S07 (caixas de aceite desmarcadas), como já era no "Reenviar código" (AC-16). Botão desabilitado fica só onde não há o que tentar (ex.: "Aprovar" com `pode_aprovar = false` na E04, "Transcrever" sem áudio na S10), sempre com o motivo antes.
14. **Sessão e rascunho** (AC-17): textos digitados em formulários (descrição, complementação, minuta, comentário) ficam guardados em `st.session_state` em chaves separadas dos tokens. Se a sessão terminar (401 depois do refresh, fluxos §7), a web apaga só os tokens, leva para S04 e, depois de entrar de novo, volta à mesma página com o rascunho. Nenhuma tela tem tempo limite próprio além do da sessão.
15. **Campos opcionais e frase de abertura** (AC-21): todo formulário começa com a frase "Todos os campos são obrigatórios, exceto os marcados com (opcional)." e o rótulo dos campos opcionais termina com "(opcional)". Quando nenhum campo é obrigatório isoladamente, mas é preciso preencher pelo menos um, a frase muda (ver S17). Aplicado em S02, S13, S17, S19, E04 e E10.
16. **Links que abrem outra aba** (AC-22): o texto do link termina com "(abre em outra aba)". Nos wireframes, `↗` indica esse texto.
17. **Título da página único por etapa** (WCAG 2.4.2): cada tela e cada subtela aberta com `?protocolo=` (ou `?relatorio=`) tem o próprio título de aba do navegador, no formato "‹etapa ou protocolo› — ‹página› — Assistente SEPLAG-MT" (ex.: "SEPLAG-2026-000097 — Minhas solicitações — Assistente SEPLAG-MT"; "Enviar complementação — SEPLAG-2026-000118 — …").
18. **Chat lido como conversa** (AC-23): cada mensagem começa com "Você disse:" ou "Assistente respondeu:" em texto (não só pelo avatar).

### 1.6 Dados fictícios e rótulos de serviço

Todos os exemplos usam dados **fictícios e mascarados**, iguais aos exemplos do contrato:

| Dado | Exemplo usado nos wireframes |
|---|---|
| Nome | Maria Fictícia da Silva (exibição: "Maria") |
| CPF | `***.230.123-**` (sempre mascarado; o CPF completo nunca aparece nos wireframes) |
| E-mail | `m***@exemplo.gov.br` |
| Protocolo | `SEPLAG-2026-000123`, `SEPLAG-2026-000118`, `SEPLAG-2026-000097` |
| Solicitante na fila | `M*** F*** (CPF ***.230.123-**)` |
| Servidor | "Servidor Fictício", `s***@exemplo.gov.br`; nome de exibição curto nas telas da equipe: "Ana" (fictício) |
| Documento citado | "Documento fictício de exemplo" |
| Código para suporte | `0b8f3c2e` |

Nenhum wireframe traz texto institucional (prazo legal, regra, canal oficial). Onde a tela mostra esse tipo de conteúdo, ele vem da API (catálogo, acervo ou resposta aprovada) e aparece como `‹vem de Campo›`.

**Rótulos curtos dos serviços** (pílulas do chat, cartões, filtros). Vêm do catálogo do PR #83 (Squad Dados, `config/dominio/servicos.json`, já mergeado), que também traz a `descricao` dos cartões (`Servico.descricao`, 1.3.0). As `perguntas_exemplo` virão pela issue #105. A web não fixa a lista no código: lê `Servico.tag` de `GET /v1/servicos` ("sem fonte, sem serviço"). Se o catálogo mudar os rótulos, os wireframes acompanham.

| Código | Rótulo | Pílula no chat (S08) | Cartão na boas-vindas (S01) |
|---|---|:-:|:-:|
| SEP01 | Concursos | sim | sim |
| SEP02 | Posse | sim | sim |
| SEP03 | Remuneração | sim | sim |
| SEP04 | Holerite | sim | sim |
| SEP05 | Rendimentos | sim | sim |
| SEP06 | Progressão | sim | sim |
| SEP07 | Licenças | sim | sim |
| SEP08 | Consignação | sim | sim |
| SEP09 | Cadastro | sim | sim |
| SEP10 | Andamento | sim | sim |
| GERAL | Geral | sim | **não** (é assunto, não serviço) |

---

## 2. Telas do solicitante (S01–S21)

### S01 Boas-vindas

Página pública `web/paginas/publico_boas_vindas.py` · Permissão `publico` · **RF29** · `GET /v1/servicos`, `GET /v1/termos/vigentes`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ Assistente SEPLAG-MT         │ # Tire suas dúvidas sobre serviços da SEPLAG-MT  │
│ Protótipo acadêmico          │ Um assistente virtual que responde com base em   │
│                              │ documentos oficiais e mostra de onde tirou cada  │
│ {home} Boas-vindas           │ informação.                                      │
│ {login} Entrar               │                                                  │
│ {person_add} Criar conta     │ [[ Criar conta ]]   [ Entrar ]                   │
│                              │                                                  │
│ ▸ Acessibilidade             │ ┌ O que o assistente faz ──┐┌ O que ele não faz ─┐│
│                              │ │{check} Responde dúvidas  ││{close} Não emite   ││
│                              │ │  com citação da fonte    ││ holerite, compro-  ││
│                              │ │{check} Registra pedidos  ││ vante ou margem    ││
│                              │ │  formais com protocolo   ││ consignável        ││
│                              │ │{check} Mostra o andamento││{close} Não altera  ││
│                              │ │  dos seus pedidos        ││ cadastro, não      ││
│                              │ │{check} Lê as respostas   ││ concede licença nem││
│                              │ │  em voz alta             ││ progressão         ││
│                              │ └──────────────────────────┘│{close} Não substitui││
│                              │                             │ os canais oficiais ││
│                              │                             └────────────────────┘│
│                              │ ## Serviços                                      │
│                              │ ┌ Concursos ─┐┌ Posse ─────┐┌ Remuneração┐       │
│                              │ │‹Servico.   ││‹Servico.   ││‹Servico.   │       │
│                              │ │ descricao› ││ descricao› ││ descricao› │       │
│                              │ │[Perguntar  ││[Perguntar  ││[Perguntar  │       │
│                              │ │ sobre Con- ││ sobre      ││ sobre Remu-│       │
│                              │ │ cursos]    ││ Posse]     ││ neração]   │       │
│                              │ │[Fazer pedi-││            ││            │       │
│                              │ │ do formal: ││            ││            │       │
│                              │ │ Concursos] ││            ││            │       │
│                              │ │ (se aceita)││            ││            │       │
│                              │ └────────────┘└────────────┘└────────────┘ …SEP10│
│                              │                                                  │
│                              │ ## Perguntas de exemplo                          │
│                              │ [ ‹perguntas_exemplo 1› ]   (L15, #105)          │
│                              │ [ ‹perguntas_exemplo 2› ]                        │
│                              │ [ ‹perguntas_exemplo 3› ]                        │
│                              │                                                  │
│                              │ ## Sua privacidade                               │
│                              │ Neste protótipo, use só dados fictícios. Não     │
│                              │ informe dados reais seus ou de outras pessoas.   │
│                              │ Termo de uso (versão ‹versao›) ↗ ·               │
│                              │ Política de privacidade (versão ‹versao›) ↗      │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

> **Nota:** os painéis "O que o assistente faz", "O que ele não faz" e "Sua privacidade" saíram da tela por decisão do Squad Experiência (15/12). Os termos continuam no cadastro (S03).

**Componentes**: `st.title`, `st.caption`, `st.columns(2)` para "faz / não faz" (cada um em `st.container(border=True)` com `st.markdown` de lista); grade de cartões com `st.columns(3)` e `st.container(border=True)` por serviço; `st.button` "Perguntar sobre ‹tag›" e "Fazer pedido formal: ‹tag›" (nomes únicos, AC-23); um `st.button` por pergunta de exemplo (até 3); `st.page_link` para Entrar e Criar conta.

**Microtextos**

| Elemento | Texto |
|---|---|
| Título | Tire suas dúvidas sobre serviços da SEPLAG-MT |
| Subtítulo | Um assistente virtual que responde com base em documentos oficiais e mostra de onde tirou cada informação. |
| Faz | Responde dúvidas com citação da fonte · Registra pedidos formais com protocolo · Mostra o andamento dos seus pedidos · Lê as respostas em voz alta |
| Não faz (§1, limite de competência) | Não emite holerite, comprovante ou margem consignável · Não altera cadastro, não concede licença nem progressão · Não substitui os canais oficiais |
| Cartão | Título = `Servico.tag` (§1.6); texto = `Servico.descricao` (até 160 caracteres; L15/L21, resolvidas na 1.3.0; sem `descricao`, o cartão mostra `Servico.tipo_atendimento`). Botão "Perguntar sobre ‹tag›". Se `aceita_solicitacao_formal`: botão "Fazer pedido formal: ‹tag›". |
| Perguntas de exemplo | Vêm de `Servico.perguntas_exemplo` (L15, resolvida na 1.3.0; dados da issue #105, Squad Dados). A web mostra até 3, de serviços diferentes. Sem perguntas no catálogo, a seção "Perguntas de exemplo" não aparece: a web nunca escreve perguntas. |
| Pergunta de exemplo (clique) | Leva a S04; depois do login a pergunta aparece escrita no chat (fluxos §4.1). |
| Privacidade | Neste protótipo, use só dados fictícios. Não informe dados reais seus ou de outras pessoas. |
| Catálogo vazio / erro | Textos de fluxos §8 (S01). |

**Acessibilidade — ordem de leitura e foco**: (0) ir para o conteúdo → (1) barra lateral pública (com Acessibilidade e Ajuda) → (2) título e subtítulo → (3) "Criar conta" (principal) → (4) "Entrar" → (5) "O que faz" → (6) "O que não faz" → (7) cartões, da esquerda para a direita e de cima para baixo; cada cartão: título, texto, botões → (8) perguntas de exemplo → (9) privacidade e links → (10) rodapé. Rótulos acessíveis: o botão do cartão inclui o serviço ("Perguntar sobre Licenças"), para não ter vários botões com o mesmo nome. Os títulos `##` dão navegação por cabeçalhos ao leitor de tela.

**Contrato**: `GET /v1/servicos` (`catalogo_listar_servicos`) monta os cartões (GERAL fica fora, §1.6) com `descricao` e as perguntas com `perguntas_exemplo`. Os links e as versões dos termos vêm de `GET /v1/termos/vigentes` (L02, resolvida na 1.3.0): `url` ou, sem ela, `texto_markdown` num `st.expander`. Cartões e "Perguntar" levam a S04 (não logado) ou S08 com a pílula marcada (logado). "Fazer pedido formal" leva a S13 com o serviço escolhido.

---

### S02 Criar conta

Página pública `web/paginas/publico_cadastro.py` (etapa 1 de 2, D3) · **RF13**, RNF-SEG-01, RNF-LGPD-04 · `POST /v1/auth/cadastro`

```
┌─ BARRA LATERAL (pública) ────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Criar conta                                    │
│                              │ Etapa 1 de 2 · Seus dados                        │
│                              │ ▓▓▓▓▓▓▓▓▓▓░░░░░░░░░░                              │
│                              │                                                  │
│                              │ Todos os campos são obrigatórios, exceto os      │
│                              │ marcados com (opcional).                         │
│                              │                                                  │
│                              │ {error} Confira 2 campos: CPF, Senha. (se 422)   │
│                              │                                                  │
│                              │ Nome completo (como está no seu documento)       │
│                              │ [______________________________]                 │
│                              │ CPF (só números ou com pontos e traço)           │
│                              │ [___.___.___-__]                                 │
│                              │ E-mail (vamos enviar um código para confirmar)   │
│                              │ [______________________________]                 │
│                              │ Senha                                            │
│                              │ [••••••••••••]                                   │
│                              │ Força da senha: Média                            │
│                              │ ▓▓▓▓▓▓▓▓░░░░                                      │
│                              │ {check} Atendido: 8 caracteres ou mais           │
│                              │ {check} Atendido: uma letra maiúscula            │
│                              │ {close} Falta: um número                         │
│                              │ {check} Atendido: um caractere especial (! @ #)  │
│                              │ Repita a senha                                   │
│                              │ [••••••••••••]                                   │
│                              │                                                  │
│                              │ [x] Li e aceito o Termo de uso (versão 1.0) e    │
│                              │     a Política de privacidade (versão 1.0).      │
│                              │     Termo de uso ↗ · Política de privacidade ↗   │
│                              │     (versões e links: GET /v1/termos/vigentes)   │
│                              │                                                  │
│                              │ {warning} Login temporariamente indisponível.    │
│                              │ Tente de novo mais tarde. (só no 503)            │
│                              │ [[ Criar conta ]]                                │
│                              │ Já tem conta? Entrar                             │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

**Componentes**: `st.progress` (etapa); `st.text_input` (nome, CPF com `max_chars=14`, e-mail, senha e confirmação com `type="password"`, que já traz o alternador nativo de mostrar a senha; não há botão "Mostrar" próprio, AC-15); valores de `autocomplete` na tabela abaixo; **nunca** bloquear colar; medidor com `st.progress` + lista de critérios em `st.markdown` com ícone e texto; `st.checkbox` do aceite; `st.button(type="primary")`; `st.page_link` "Entrar". **Sem `st.form`**: o medidor de força precisa atualizar quando o campo da senha perde o foco (o `st.form` só atualiza no envio).

**Microtextos**

| Elemento | Texto |
|---|---|
| Frase de abertura (§1.5, item 15) | Todos os campos são obrigatórios, exceto os marcados com (opcional). |
| Rótulos com ajuda (AC-05) | Nome completo (como está no seu documento) · CPF (só números ou com pontos e traço) · E-mail (vamos enviar um código para confirmar) |
| Critérios da senha (RNF-SEG-01, AC-13) | Cada item começa com "Atendido:" ou "Falta:": 8 caracteres ou mais · uma letra maiúscula · um número · um caractere especial (! @ #). A mesma regra da API (#259). Ao enviar, o erro no campo usa as mensagens da API: "Use pelo menos 8 caracteres.", "Inclua ao menos uma letra maiúscula.", "Inclua ao menos um número.", "Inclua ao menos um caractere especial (por exemplo: ! @ # $ %)." |
| Força | Fraca / Média / Forte (texto + barra; nunca só cor) |
| Senhas diferentes (cliente) | As duas senhas não são iguais. Digite de novo. |
| CPF inválido (cliente) | Este CPF não é válido. Confira os números. |
| Aceite não marcado | Para criar a conta, marque que leu e aceita os termos. |
| Envio | Criando sua conta... |
| Resultado 202 | O cadastro **sempre** responde 202, exista ou não a conta (decisão da #65). Vai para S03 sem dizer se o CPF ou e-mail já existiam (fluxos §4.1). |
| 503 `servico-indisponivel` | Login temporariamente indisponível. Tente de novo mais tarde. (os dados digitados ficam; a senha é limpa) |
| Termos sem carregar | Não conseguimos carregar os termos. Tente de novo. (o aceite não aparece até a rota responder) |

**Acessibilidade — ordem**: (1) título → (2) etapa "1 de 2" (o `st.progress` tem o texto, não só a barra) → (3) resumo de erros, quando houver → (4) Nome → (5) CPF → (6) E-mail → (7) Senha → (8) força e critérios (lidos depois da senha; cada critério começa com a palavra "Atendido" ou "Falta") → (9) Repita a senha → (10) aceite → (11) links dos termos → (12) "Criar conta" → (13) "Entrar". Erro 422: resumo antes do formulário, erro no rótulo do campo (`erros[].campo`) e `st.caption` abaixo dele (§1.4).

**`autocomplete` por campo** (AC-15, WCAG 1.3.5):

| Tela | Campo | `autocomplete` |
|---|---|---|
| S02 | Nome completo | `name` |
| S02 | CPF | sem valor (não há token padrão) |
| S02 | E-mail | `email` |
| S02 | Senha / Repita a senha | `new-password` |
| S03, S05, S06 | Código | `one-time-code` |
| S04, S06 | CPF ou e-mail | `username` |
| S04 | Senha | `current-password` |
| S06, E01 | Nova senha / Repita | `new-password` |
| S19 | Nome completo | `name` |
| S19 | Como prefere ser chamada(o) | `nickname` |
| S19 | E-mail | `email` |
| S19 | Telefone | `tel` |
| S19 | Senha (exclusão da conta) | `current-password` |

**Contrato**: `POST /v1/auth/cadastro` (`CadastroEntrada`: `nome`, `cpf`, `email`, `senha`, `aceite_termos`) → 202 com `DesafioCodigo` (guardado em `st.session_state`). Versões do aceite: as `versao` de `GET /v1/termos/vigentes` (L02, resolvida na 1.3.0; versão diferente da vigente não é aceita); texto dos termos: `url` ou `texto_markdown` da mesma rota (P4). 503 `servico-indisponivel`: aviso da tabela acima (fluxos §7).

---

### S03 Confirmar e-mail

Mesma página de S02, `web/paginas/publico_cadastro.py` (etapa 2 de 2, D3) · **RF13** · `POST /v1/auth/confirmar-email`, `POST /v1/auth/codigo/reenvio`

```
┌─ BARRA LATERAL (pública) ────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Confirme seu e-mail                            │
│                              │ Etapa 2 de 2 · Código                            │
│                              │ ▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓                              │
│                              │                                                  │
│                              │ Se os dados estiverem corretos, você vai         │
│                              │ receber um código no e-mail informado.           │
│                              │ O código vale por 10 minutos.                    │
│                              │ CPF informado: ***.230.123-**                    │
│                              │                                                  │
│                              │ Código de 6 dígitos (pode colar do e-mail)       │
│                              │ [______]                                         │
│                              │                                                  │
│                              │ [[ Confirmar ]]                                  │
│                              │ {info} Você pode pedir outro código às 14:32.    │
│                              │ [ Reenviar código ]                              │
│                              │ [ Voltar e corrigir meus dados ]                 │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘

Depois do 204:
│ {check_circle} Conta ativada. Agora é só entrar.   [[ Entrar ]]                │
```

**Componentes**: `st.text_input("Código de 6 dígitos (pode colar do e-mail)", max_chars=12, autocomplete="one-time-code")`: aceita até 12 caracteres para quem cola "482 913" ou "482-913"; a web remove espaços e hífens antes de enviar e nunca bloqueia colar (AC-15); `st.button` Confirmar (principal), Reenviar e Voltar. O botão "Reenviar código" fica **sempre ativo** (AC-16): antes do horário liberado, mostra `st.info("Você pode pedir outro código às 14:32.")` e não chama a API; depois, chama o reenvio. Sem `@st.fragment(run_every=...)`; `st.success` + `st.page_link` após a confirmação.

**Microtextos**: texto de fluxos §4.1 ("Se os dados estiverem corretos, você vai receber um código no e-mail informado."); legenda "CPF informado: ***.230.123-**" (decisão da #65: a pessoa confere o CPF que digitou sem que ele apareça inteiro na tela; a web mascara o valor que ela mesma digitou na S02); erro 401: "Código incorreto ou vencido. Confira o e-mail ou peça um novo." (o contrato não separa código errado de desafio esgotado, **L22**); 503: "Login temporariamente indisponível. Tente de novo mais tarde."; 429: "Muitas tentativas seguidas. Tente de novo em N segundos."; reenvio: "Se o pedido for válido, enviamos um novo código. O anterior deixou de valer."; carregando: "Conferindo o código...".

**Acessibilidade — ordem**: (1) título → (2) etapa → (3) explicação e legenda do CPF informado → (4) campo do código → (5) Confirmar → (6) aviso do horário do reenvio (antes do botão) → (7) Reenviar → (8) Voltar. O horário do reenvio é absoluto ("às 14:32"), não um contador que muda a cada segundo (evita anúncio repetido no leitor de tela).

**Contrato**: `POST /v1/auth/confirmar-email` (`CodigoEntrada`) → 204; `POST /v1/auth/codigo/reenvio` → 202 sempre (`DesafioCodigo.reenvio_disponivel_em` define o horário mostrado). Sem `desafio_id` na sessão: volta para S02 (fluxos §8).

---

### S04 Entrar

Página pública `web/paginas/publico_entrar.py` (etapa 1, D3) · **RF14** · `POST /v1/auth/login`

```
┌─ BARRA LATERAL (pública) ────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Entrar                                         │
│                              │                                                  │
│                              │ {info} Sua sessão terminou. Entre de novo para   │
│                              │ continuar: o que você digitou nesta página foi   │
│                              │ guardado. (só quando veio de sessão expirada)    │
│                              │                                                  │
│                              │ {error} CPF/e-mail ou senha incorretos. (401)    │
│                              │ {warning} Muitas tentativas seguidas. Tente de   │
│                              │ novo em 60 segundos. (429; botão continua ativo) │
│                              │ {warning} Login temporariamente indisponível.    │
│                              │ Tente de novo mais tarde. (503)                  │
│                              │                                                  │
│                              │ CPF ou e-mail                                    │
│                              │ [______________________________]                 │
│                              │ Senha                                            │
│                              │ [••••••••••••]                                   │
│                              │                                                  │
│                              │ [[ Entrar ]]                                     │
│                              │ Esqueci minha senha                              │
│                              │ Ainda não tem conta? Criar conta                 │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

**Componentes**: `st.form("entrar")` com dois `st.text_input` (`autocomplete="username"` e `type="password"`, `autocomplete="current-password"`) e `st.form_submit_button("Entrar", type="primary")` (Enter envia); `st.button` "Esqueci minha senha" (abre S06 na mesma página); `st.page_link` "Criar conta".

**Microtextos**: "CPF/e-mail ou senha incorretos." (401 genérico, não diz qual dos dois); "Muitas tentativas seguidas. Tente de novo em N segundos." (429, N = `Retry-After`; o botão "Entrar" **fica ativo** e, antes da hora, clicar só repete o aviso, sem chamar a API: decisão da #65, §1.5, item 13); "Login temporariamente indisponível. Tente de novo mais tarde." (503 `servico-indisponivel`: autenticação sem persistência no ambiente; o que foi digitado fica, menos a senha); "Entrando..."; sessão expirada: "Sua sessão terminou. Entre de novo para continuar: o que você digitou nesta página foi guardado." (fluxos §7; §1.5, item 14). Usuário já logado que abre esta página vai para a página inicial (D4).

**Acessibilidade — ordem**: (1) título → (2) aviso de sessão ou erro (região de alerta) → (3) CPF ou e-mail → (4) Senha → (5) Entrar → (6) Esqueci minha senha → (7) Criar conta. Depois de um 401, o campo "Senha" é limpo e o login digitado é mantido.

**Contrato**: `POST /v1/auth/login` (`LoginEntrada`; 401, 429 e 503 tratados acima) → `LoginResposta`: `etapa = "2fa"` vai para S05; `etapa = "concluido"` (F1, sem 2FA) chama `GET /v1/auth/eu` e segue para D4.

---

### S05 Código de verificação (2FA)

Mesma página de S04, `web/paginas/publico_entrar.py` (etapa 2, D3) · **RF14**, RNF-SEG-03 · `POST /v1/auth/2fa`, `POST /v1/auth/codigo/reenvio`, `GET /v1/auth/eu`

```
┌─ BARRA LATERAL (pública) ────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Digite o código de verificação                 │
│                              │ Enviamos um código de 6 dígitos para             │
│                              │ m***@exemplo.gov.br. Ele vale por 10 minutos.    │
│                              │                                                  │
│                              │ {error} Código incorreto. Confira o e-mail e     │
│                              │ tente de novo. (401)                             │
│                              │                                                  │
│                              │ Código de 6 dígitos (pode colar do e-mail)       │
│                              │ [______]                                         │
│                              │ [[ Confirmar ]]                                  │
│                              │ [ Reenviar código ]  disponível às 14:32         │
│                              │ [ Entrar com outra conta ]                       │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

**Componentes**: iguais aos de S03 (`max_chars=12`, `autocomplete="one-time-code"`, remoção de espaços e hífens, botão de reenvio sempre ativo com `st.info` do horário).

**Microtextos**: texto de fluxos §8 (S05): "Enviamos para m***@exemplo.gov.br" (valor de `Desafio2fa.email_mascarado`); 401: "Código incorreto. Confira o e-mail e tente de novo."; depois de 5 erros no mesmo desafio (contados pela web, porque o 401 não diz quantas tentativas restam, **L22**): aviso "Você errou o código 5 vezes. Peça um novo código." antes do campo; o campo e o "Confirmar" **continuam ativos** (decisão da #65, §1.5, item 13) e clicar em "Confirmar" só repete o aviso, sem chamar a API, até a pessoa pedir outro código; 503 no `GET /v1/auth/eu` logo depois: "Login temporariamente indisponível. Tente de novo mais tarde."; "Conferindo o código...".

**Acessibilidade — ordem**: (1) título → (2) para onde foi o código → (3) erro → (4) código → (5) Confirmar → (6) Reenviar → (7) Entrar com outra conta.

**Contrato**: `POST /v1/auth/2fa` (`CodigoEntrada`) → `Tokens` (só em `st.session_state`, RNF-SEG-04) → `GET /v1/auth/eu` (`UsuarioSessao`). `aceites_pendentes` não vazio → S07; senão, página inicial por D4. Pergunta de exemplo guardada na S01 → S08 com o texto já no chat.

---

### S06 Recuperar senha

Mesma página de S04, `web/paginas/publico_entrar.py` (fluxo paralelo, D3) · **RF15** · `POST /v1/auth/senha/recuperacao`, `POST /v1/auth/senha/redefinicao`, `POST /v1/auth/codigo/reenvio`

```
Etapa 1 de 2                                   Etapa 2 de 2
┌──────────────────────────────────────────┐   ┌──────────────────────────────────────────┐
│ # Recuperar senha                        │   │ # Crie uma nova senha                    │
│ Etapa 1 de 2 · Identificação             │   │ Etapa 2 de 2 · Código e nova senha       │
│                                          │   │ Se houver uma conta com esses dados,     │
│ CPF ou e-mail                            │   │ você vai receber um código no e-mail     │
│ [______________________________]         │   │ cadastrado. Ele vale por 10 minutos.     │
│                                          │   │                                          │
│ [[ Enviar código ]]                      │   │ Código de 6 dígitos  [______]            │
│ [ Voltar para Entrar ]                   │   │ Nova senha           [••••••••]          │
└──────────────────────────────────────────┘   │ Força da senha: Forte  (+ critérios S02) │
                                               │ Repita a nova senha  [••••••••]          │
                                               │                                          │
                                               │ [[ Salvar nova senha ]]                  │
                                               │ [ Reenviar código ] disponível às 14:32  │
                                               │ [ Voltar para Entrar ]                   │
                                               └──────────────────────────────────────────┘
Depois do 204:
│ {check_circle} Senha alterada. Por segurança, encerramos todas as suas sessões. │
│ Entre com a nova senha.  [[ Entrar ]]                                            │
```

**Componentes**: `st.text_input` (código como em S03; `autocomplete` na tabela de S02); medidor de força igual ao de S02; `st.button` (reenvio sempre ativo, com `st.info` do horário, como em S03); `st.success`.

**Microtextos**: etapa 2 sempre com o mesmo texto, exista ou não a conta (sem enumeração, fluxos §4.1): "Se houver uma conta com esses dados, você vai receber um código no e-mail cadastrado."; 401: "Código incorreto ou vencido. Confira o e-mail ou peça um novo." (**L22**); 503 no reenvio: "Login temporariamente indisponível. Tente de novo mais tarde."; 422: mensagens por campo da senha (mesmos critérios de S02); carregando: "Enviando código..." / "Salvando nova senha..."; sucesso: "Senha alterada. Por segurança, encerramos todas as suas sessões. Entre com a nova senha."

**Acessibilidade — ordem**: etapa 1: título → etapa → campo → Enviar código → Voltar. Etapa 2: título → etapa → explicação → código → nova senha → força e critérios → repetir → Salvar → Reenviar → Voltar.

**Contrato**: `POST /v1/auth/senha/recuperacao` (`login`) → 202 `DesafioCodigo`; `POST /v1/auth/senha/redefinicao` (`desafio_id`, `codigo`, `nova_senha`) → 204.

---

### S07 Aceite dos termos

Etapa da página Entrar, `web/paginas/publico_entrar.py` (D3), único destino enquanto houver `aceites_pendentes` (fluxos §3.2) · **RNF-LGPD-04**, RF25 · `POST /v1/meus-dados/consentimentos`, `GET /v1/auth/eu`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ Assistente SEPLAG-MT         │ # Termos atualizados                             │
│ Protótipo acadêmico          │ Há uma nova versão dos termos de uso. Leia e     │
│                              │ aceite para continuar.                           │
│ (menu oculto até aceitar)    │                                                  │
│                              │ ┌──────────────────────────────────────────────┐ │
│ ▸ Acessibilidade             │ │ {description} Termo de uso — versão 1.1      │ │
│ Maria · [ Sair ]             │ │ [ Ler o termo de uso ↗ ] (url da L02)        │ │
│                              │ │ [ ] Li e aceito o termo de uso, versão 1.1.  │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ {description} Política de privacidade — 1.1  │ │
│                              │ │ [ Ler a política de privacidade ↗ ]          │ │
│                              │ │ [ ] Li e aceito a política de privacidade,   │ │
│                              │ │     versão 1.1.                              │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │                                                  │
│                              │ {warning} Marque os dois itens para continuar.   │
│                              │ (só depois de clicar com caixa desmarcada)       │
│                              │ [[ Aceitar e continuar ]] (sempre ativo)         │
│                              │ Sem o aceite, não é possível usar o assistente.  │
│                              │ Se não quiser aceitar agora, use "Sair".         │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

**Componentes**: um `st.container(border=True)` por item de `aceites_pendentes`; `st.link_button` para o texto; `st.checkbox` por documento; `st.button(type="primary")` sempre ativo (decisão da #65). O menu não aparece (o usuário só pode aceitar ou sair).

**Microtextos**: título "Termos atualizados"; texto de fluxos §7 (403 `aceite-pendente`): "Há uma nova versão dos termos de uso. Leia e aceite para continuar."; botão **ativo**; clicado com caixa desmarcada, mostra o aviso "Marque os dois itens para continuar." antes do botão e não chama a API (decisão da #65, §1.5, item 13); 503: "Login temporariamente indisponível. Tente de novo mais tarde."; carregando: "Registrando seu aceite..."; erro: "Não conseguimos registrar. Tente de novo."

**Acessibilidade — ordem**: (1) título → (2) explicação → (3) para cada documento: nome e versão, link, caixa de aceite → (4) aviso das caixas desmarcadas, quando houver → (5) Aceitar e continuar → (6) texto sobre sair → (7) Sair (barra lateral). Mostra só os documentos pendentes (pode ser um só).

**Contrato**: versões de `UsuarioSessao.aceites_pendentes[].versao_vigente`; `POST /v1/meus-dados/consentimentos` (`AceiteTermos`) → 201; depois `GET /v1/auth/eu` e página inicial (D4). 409 (versão antiga) recarrega `GET /v1/auth/eu` e mostra as versões novas. Link e texto: `url` ou `texto_markdown` de `GET /v1/termos/vigentes` (L02, resolvida na 1.3.0; a rota é `catalogo_*` e responde mesmo com aceite pendente). O texto em si depende de P4.

---

### S08 Assistente (conversa nova e barra lateral)

Página `web/paginas/cidadao_assistente.py` · Permissão `chat:usar` · **RF06, RF16, RF17**, RN13 · `GET /v1/conversas`, `POST /v1/conversas`, `GET /v1/conversas/{id}/mensagens`, `PATCH /v1/conversas/{id}`, `GET /v1/servicos`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ Assistente SEPLAG-MT         │ # Assistente · Prazo para tomar posse            │
│ Protótipo acadêmico          │ [ Opções desta conversa ▾ ] (só conversa aberta) │
│                              │ Assunto (opcional, até 3)                        │
│                              │ (Concursos) (Posse) (Remuneração) (Holerite)     │
│ [ {notifications}            │ (Rendimentos) (Progressão) (Licenças)            │
│   Notificações (3) ]         │ (Consignação) (Cadastro) (Andamento) (Geral)     │
│                              │ Sem assunto marcado, o assistente identifica     │
│ [[ {add} Nova conversa ]]    │ sozinho.                                         │
│                              │ ─────────────────────────────────────────────    │
│ ▾ Conversas recentes         │ {smart_toy} Assistente respondeu:                │
│   Fixadas                    │ Olá, Maria! Eu sou o assistente virtual da       │
│   [ Prazo para tomar posse ] │ SEPLAG-MT. Respondo com base em documentos       │
│   Recentes                   │ oficiais e mostro a fonte de cada informação.    │
│   [ Licença para capacit. ]  │ Não emito documentos nem altero cadastro: nesses │
│   [ Dúvida sobre holerite ]  │ casos, indico o canal oficial.                   │
│   … (até 10)                 │                                                  │
│   [ Ver mais conversas ]     │                                                  │
│ ▸ Conversas arquivadas (2)   │ Experimente perguntar:                           │
│                              │ [ ‹sugestão 1› ] [ ‹sugestão 2› ] [ ‹sugestão 3›]│
│ Atendimento                  │      (Servico.perguntas_exemplo, L15)            │
│  {chat} Assistente  ◀ atual  │                                                  │
│  {folder_open} Minhas solic. │                                                  │
│  {add_circle} Nova solicit.  │                                                  │
│ Conta                        │                                                  │
│  …                           │ O assistente pode errar. Confira as fontes       │
│ ▸ Acessibilidade             │ citadas.                                         │
│ Maria · [ Sair ]             │ [ {mic} Falar ] [ Escreva sua pergunta   {attach}]│
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

**Componentes**: barra lateral (3) com `st.button(type="primary")` "Nova conversa" e `st.expander("Conversas recentes")` com as 10 conversas mais recentes (fixadas primeiro), um `st.button` (título) por conversa e "Ver mais conversas" para a próxima página (AC-06); `st.expander` "Conversas arquivadas" (S12). Na área principal, abaixo do título, **um único** `st.popover("Opções desta conversa")`, só para a conversa aberta (S12, AC-11): a lista lateral não tem menu por item. Área principal: `st.pills("Assunto (opcional, até 3)", selection_mode="multi")` com as tags de `GET /v1/servicos` (§1.6), `st.chat_message("assistant")` com a saudação, até três `st.button` de sugestão, `st.caption` do aviso, `st.popover("Falar")` (S10) e `st.chat_input(accept_file="multiple")` (S10).

**Microtextos**

| Elemento | Texto |
|---|---|
| Pílulas | Assunto (opcional, até 3) · ajuda: "Sem assunto marcado, o assistente identifica sozinho." |
| Mais de 3 pílulas | Escolha até 3 assuntos. (a 4ª não é aplicada; `st.pills` não limita sozinho, a web limita) |
| Saudação (RN13) | Olá, ‹nome_exibicao›! Eu sou o assistente virtual da SEPLAG-MT. Respondo com base em documentos oficiais e mostro a fonte de cada informação. Não emito documentos nem altero cadastro: nesses casos, indico o canal oficial. **Tom final pendente P5.** |
| Sugestões | Vêm de `Servico.perguntas_exemplo` (L15, resolvida na 1.3.0; dados da issue #105, Squad Dados). Com pílula marcada, as do serviço marcado; sem pílula, até 3 de serviços diferentes. Lista vazia ou ausente: os botões não aparecem (a web nunca escreve perguntas). |
| Aviso fixo | O assistente pode errar. Confira as fontes citadas. |
| Campo | Escreva sua pergunta |
| Histórico vazio | Suas conversas vão aparecer aqui. |
| Erro ao carregar histórico | Não conseguimos carregar suas conversas. [ Tentar de novo ] (o chat novo continua usável) |
| Enviando (AC-12) | Pensando… (até o primeiro `delta`; com "Esperar a resposta completa para exibir" ligado em S20, até o evento `fim`) |

**Acessibilidade — ordem**: (1) barra lateral na ordem D5: produto → sino → Nova conversa → Conversas recentes (expander; dentro: títulos e "Ver mais conversas") → Arquivadas → menu → Acessibilidade e Ajuda → conta → (2) título "Assistente · ‹título da conversa›" → (3) Opções desta conversa → (4) pílulas (grupo com rótulo; cada pílula diz se está marcada) → (5) mensagens da conversa, da mais antiga para a mais nova, cada uma começando com "Você disse:" ou "Assistente respondeu:" → (6) sugestões → (7) aviso → (8) Falar → (9) campo da pergunta → (10) rodapé. Depois de enviar, o foco continua no `st.chat_input` (comportamento nativo; a web não move o foco, AC-12). O título da aba do navegador inclui o título da conversa (§1.5, item 17).

**Contrato**: `GET /v1/conversas` (fixadas primeiro, depois `atualizada_em` desc); ao abrir uma conversa, `GET /v1/conversas/{id}/mensagens`; a 1ª mensagem de conversa nova chama `POST /v1/conversas` (com `tags`) e depois `POST .../mensagens` (S09); mudar pílulas numa conversa aberta → `PATCH /v1/conversas/{id}` (`tags`). Conversa aberta fica em `st.query_params["conversa"]` (id, sem dado pessoal).

---

### S09 Resposta do assistente

Mesma página de S08, `web/paginas/cidadao_assistente.py` · **RF06, RF05, RF18 (TTS), RF26**, RN07 · `POST /v1/conversas/{id}/mensagens` (SSE), `POST /v1/audio/sintese`, `PUT /v1/conversas/{id}/mensagens/{mensagem_id}/feedback`

```
│ # Assistente                     (pílulas: (Posse) marcada)                       │
│                                                                                  │
│ {person} Você disse:                                                              │
│ Qual é o prazo para tomar posse depois da nomeação?                              │
│                                                                                  │
│ {smart_toy} Assistente respondeu:                                                │
│ ‹texto da resposta em linguagem simples, chegando aos poucos› [1]. ‹…› [2].      │
│                                                                                  │
│ Fontes                                                                           │
│ [1] Documento fictício de exemplo ↗ · página 2 · acesso em 12/12/2026            │
│     ▸ Ver trecho citado                                                          │
│ [2] ‹título› ↗ · acesso em 12/12/2026                                            │
│     {history} Norma revogada — contexto histórico                                │
│     ▸ Ver trecho citado                                                          │
│                                                                                  │
│ [ {volume_up} Ouvir ] [ {content_copy} Copiar ]   Esta resposta ajudou?          │
│                                                   [ Sim, ajudou ] [ Não ajudou ] │
│ ┌ (depois de "Não ajudou") ────────────────────────────────────────────────────┐ │
│ │ O que faltou?  [ Incorreta ▾ ]                                              │ │
│ │ Comentário (opcional)  [_____________________________]  0/500               │ │
│ │ [ Enviar avaliação ]                                                        │ │
│ └─────────────────────────────────────────────────────────────────────────────┘ │
│                                                                                  │
│ (se oferta_solicitacao)  [[ Abrir solicitação formal ]]                          │
│                                                                                  │
│ (erro no meio)                                                                   │
│ {error} A resposta foi interrompida.  [ Tentar de novo ] [ Abrir solicitação formal ]
```

**Componentes**: `st.chat_message("user")` e `st.chat_message("assistant")`; `st.write_stream` com os eventos `delta`; ao receber `citacoes`, a lista "Fontes" em `st.markdown` (link do título para `Citacao.url`) com `st.expander("Ver trecho citado")` e o trecho em `st.text`; `st.badge` "Norma revogada — contexto histórico" com ícone `history` quando `revogado = true` (RN07); `st.button` "Ouvir" → `st.audio` (MP3 em streaming); `st.popover("Copiar")` com `st.code(texto, language=None, wrap_lines=True)`; dois `st.button`, "Sim, ajudou" e "Não ajudou" (AC-04; sem `st.feedback`) e, depois de "Não ajudou", `st.selectbox` + `st.text_area(max_chars=500)` + `st.button`; `st.button(type="primary")` "Abrir solicitação formal".

**Microtextos**

| Elemento | Texto |
|---|---|
| Fonte | [n] ‹Citacao.titulo› · página ‹pagina› (se houver) · acesso em ‹data_acesso DD/MM/AAAA› |
| Norma revogada (RN07) | Norma revogada — contexto histórico |
| Ouvir | Ouvir · carregando: "Gerando áudio..." · 422 `texto-longo-para-audio`: "Esta resposta é longa demais para ouvir. Leia o texto ou use o leitor de tela." (botão some) |
| Feedback | Esta resposta ajudou? · Motivos (`Feedback.motivo`): Incorreta · Incompleta · Sem fonte · Difícil de entender · Fora do tema · Outro · Toast: "Obrigado pela avaliação." |
| Guardrail (`bloqueada_por_guardrail`) | Mostra o `texto` que a API devolve (resposta segura padrão, do Squad IA, sem detalhar o motivo). Sem Ouvir automático, sem citações. |
| Erro no meio do stream | A resposta foi interrompida. (texto parcial fica visível) |
| 5xx / LLM fora (RNF-QUA-06) | O assistente está indisponível agora. [ Tentar de novo ] [ Abrir solicitação formal ] + "Código para suporte: 0b8f3c2e" |
| 429 (20/min) | Muitas tentativas seguidas. Tente de novo em N segundos. |
| Conversa de outra pessoa (404) | Conversa não encontrada. [ Nova conversa ] |

**Acessibilidade — ordem**: (1) quem fala ("Você disse:" / "Assistente respondeu:", em texto e não só avatar, AC-23) → (2) texto da resposta → (3) Fontes: cada item com o título como texto do link (o "[n]" do texto não é o único nome do link) → (4) Ver trecho → (5) Ouvir → (6) Copiar → (7) Sim, ajudou → Não ajudou → (8) motivo e comentário → (9) Abrir solicitação formal → (10) campo da pergunta. Durante o streaming, a web mostra "Pensando…" até o primeiro pedaço e o `st.write_stream` atualiza o mesmo bloco. Quem prefere não ouvir a resposta aos pedaços liga "Esperar a resposta completa para exibir" em S20: a resposta aparece inteira de uma vez, ao fim (AC-12). O áudio do Ouvir só toca sozinho se a pessoa ligar "Ouvir cada resposta automaticamente" em S20 (desligado por padrão, AC-18); fora isso, o `st.audio` aparece com controles e a pessoa dá o play (WCAG 1.4.2).

**Contrato**: `POST /v1/conversas/{id}/mensagens` (`MensagemEntrada`: `texto`, `tags` ≤ 3, `anexo_ids` ≤ 5) com `Accept: text/event-stream` → `inicio`, `delta`…, `citacoes`, `fim` (`teve_evidencia`, `oferta_solicitacao`, `servico_sugerido`, `bloqueada_por_guardrail`) ou `erro`. `POST /v1/audio/sintese` (`mensagem_id`). `PUT .../feedback` (`Feedback`). "Abrir solicitação formal" → S13 com `servico_sugerido` e `conversa_id`.

---

### S10 Áudio e anexos no chat

Mesma página de S08, `web/paginas/cidadao_assistente.py` (D6) · **RF18, RF02** · `POST /v1/audio/transcricao`, `POST /v1/anexos`, `DELETE /v1/anexos/{anexo_id}`

```
Popover "Falar"                                     Anexos na caixa da pergunta
┌──────────────────────────────────────────────┐   ┌──────────────────────────────────────────┐
│ Grave sua pergunta                           │   │ {attach_file} portaria_ficticia.pdf      │
│ [ {mic} gravar ] ‹controle do st.audio_input›│   │ 1,2 MB · {check} Enviado  [ Remover ]    │
│                                              │   │ {attach_file} foto_documento.jpg         │
│ [[ Transcrever ]] (desabilitado sem áudio)   │   │ 0,8 MB · ◌ Enviando (2 de 2)...          │
│                                              │   │ {error} planilha.xlsx · Este arquivo     │
│ Confira o que entendemos                     │   │ passa de 4 MB. Envie um arquivo menor    │
│ [Qual é o prazo para tomar posse depois da  ]│   │ ou divida em partes.                     │
│ [nomeação?                                  ]│   │                                          │
│ Você pode corrigir o texto antes de enviar.  │   │ Até 5 arquivos de até 4 MB cada.         │
│                                              │   │ Aceitos: PDF, imagem (PNG/JPG), Word,    │
│ [ Descartar ]  [[ Enviar pergunta ]]         │   │ Excel, CSV, JSON ou áudio.               │
└──────────────────────────────────────────────┘   └──────────────────────────────────────────┘
```

**Componentes**: `st.popover("Falar", icon=":material/mic:")` com `st.audio_input("Grave sua pergunta")`, `st.button` Transcrever, `st.text_area("Confira o que entendemos")`, `st.button` Descartar e Enviar pergunta (D6: o texto transcrito nunca é enviado sem conferência). Acima do campo, o texto em português "Para anexar, use o clipe no campo da pergunta. Até 5 arquivos de até 4 MB cada." (os textos nativos do seletor de arquivos são em inglês, §1.3). Anexos pelo `st.chat_input(accept_file="multiple", file_type=[pdf, png, jpg, jpeg, docx, xlsx, csv, json, mp3, wav, m4a, webm, ogg])`; a lista de arquivos com situação fica num `st.container` logo acima do campo, com `st.button` "Remover ‹nome›"; progresso com `st.status` quando houver mais de um arquivo.

**Microtextos**: "Transcrevendo seu áudio..."; transcrição falhou: "Não entendemos o áudio. Tente gravar de novo em lugar silencioso ou digite."; "Enviando arquivo (1 de 3)..."; 413: "Este arquivo passa de 4 MB. Envie um arquivo menor ou divida em partes."; 422 tipo: "Este tipo de arquivo não é aceito. Use PDF, imagem (PNG/JPG), Word, Excel, CSV, JSON ou áudio."; 429 (10 uploads por hora): "Muitas tentativas seguidas. Tente de novo em N segundos."; 6º arquivo: "Você pode anexar até 5 arquivos por mensagem."

**Acessibilidade — ordem**: popover: (1) gravador (rótulo "Grave sua pergunta") → (2) Transcrever → (3) caixa "Confira o que entendemos" (aparece logo depois de Transcrever, na ordem de leitura) → (4) Descartar → (5) Enviar pergunta. Anexos: cada arquivo é lido como "‹nome›, ‹tamanho›, ‹situação›" seguido de "Remover ‹nome›". A situação tem ícone + texto (Enviado / Enviando / Erro).

**Contrato**: `POST /v1/audio/transcricao` (multipart `arquivo` ≤ 4 MB) → `texto`; `POST /v1/anexos` (≤ 4 MB) → `Anexo`; `DELETE /v1/anexos/{id}` para remover antes de enviar. Anexo no chat (L07, resolvida na 1.3.0): na v1 o assistente **não lê** o anexo; ele fica na conversa (`Mensagem.anexos`) e o assistente oferece a solicitação formal, que leva os anexos para a S13. O upload continua exigindo `solicitacao:propria`. Texto ao lado do anexo enviado: "O assistente não lê documentos nesta versão. Para analisarmos o arquivo, abra uma solicitação formal."

---

### S11 Resposta sem evidência

Mesma página de S08, `web/paginas/cidadao_assistente.py` · **RF05, RN06, RF01**, RN12 · evento `fim` com `teve_evidencia = false` e `oferta_solicitacao = true`

```
│ {smart_toy} Assistente respondeu:                                                │
│ Não encontrei isso nas fontes oficiais que consulto. Para não passar uma         │
│ informação errada, posso registrar seu pedido para a equipe da SEPLAG-MT         │
│ analisar.                                                                        │
│                                                                                  │
│ {info} Sem fonte encontrada                                                      │
│                                                                                  │
│ [[ Abrir solicitação formal ]]                                                   │
│ [ {volume_up} Ouvir ] [ {content_copy} Copiar ]                                  │
│ Esta resposta ajudou? [ Sim, ajudou ] [ Não ajudou ]                             │
```

**Componentes**: mesmos de S09; `st.badge("Sem fonte encontrada", icon=":material/info:")`; `st.button(type="primary")` "Abrir solicitação formal". Para outra pergunta, a pessoa usa o campo da pergunta, que continua no fim da página (sem botão próprio: a web não consegue mover o foco).

**Microtextos**: o texto da resposta vem da API (Squad IA, tom pendente P5); a proposta da Experiência é a de fluxos §4.2: "Não encontrei isso nas fontes oficiais que consulto. Para não passar uma informação errada, posso registrar seu pedido para a equipe da SEPLAG-MT analisar." Fora do escopo (RN12): o texto da API indica o canal de outro órgão **só se houver fonte**; a web não acrescenta canais.

**Acessibilidade — ordem**: "Assistente respondeu:" e texto → etiqueta "Sem fonte encontrada" → Abrir solicitação formal → Ouvir → Copiar → Sim, ajudou → Não ajudou.

**Contrato**: evento `fim` (`teve_evidencia = false`, `oferta_solicitacao = true`, `servico_sugerido`). Estado sem vazio/carregando/erro próprio (fluxos §8: "É o próprio vazio do RAG").

---

### S12 Gerenciar conversa

Área principal (popover "Opções desta conversa") e barra lateral (arquivadas) da página Assistente, `web/paginas/cidadao_assistente.py` · **RF16** · `PATCH /v1/conversas/{id}`, `DELETE /v1/conversas/{id}`, `GET /v1/conversas?arquivadas=true`

```
Opções desta conversa (st.popover)            Diálogo de exclusão (D8)
┌ Opções desta conversa ───────────┐          ┌ Excluir esta conversa? ───────────────────┐
│ Nome da conversa                 │          │ "Licença para capacitação" e todas as     │
│ [Licença para capacitação     ]  │          │ mensagens serão apagadas. Não dá para     │
│ [ Salvar nome ]                  │          │ desfazer.                                 │
│ ──────────────────────           │          │                                           │
│ [ {push_pin} Fixar no topo ]     │          │ [ Cancelar ]  [[ Excluir conversa ]]      │
│ [ {archive} Arquivar ]           │          └───────────────────────────────────────────┘
│ [ {delete} Excluir... ]          │
└──────────────────────────────────┘

▾ Conversas arquivadas (2)
  Dúvida sobre consignação     [ {unarchive} Desarquivar ]
  Cadastro de dependente       [ {unarchive} Desarquivar ]
```

**Componentes**: um único `st.popover("Opções desta conversa")`, abaixo do título da página e só para a conversa aberta (AC-11), com `st.text_input` + `st.button` (renomear), `st.button` Fixar/Desafixar, Arquivar e Excluir; `@st.dialog("Excluir esta conversa?")`; `st.expander` "Conversas arquivadas" com `st.button` Desarquivar; `st.toast` no fim de cada ação.

**Microtextos**: "Conversa renomeada."; "Conversa fixada no topo." / "Conversa desafixada."; "Conversa arquivada. Ela está em 'Conversas arquivadas'."; "Conversa desarquivada."; "Conversa excluída."; diálogo: "‹título› e todas as mensagens serão apagadas. Não dá para desfazer."; arquivadas vazias: "Nenhuma conversa arquivada."; falha: toast "Não conseguimos concluir. Tente de novo." (estado anterior mantido).

**Acessibilidade — ordem**: dentro do menu: Nome da conversa → Salvar nome → Fixar → Arquivar → Excluir. No diálogo: título → texto → Cancelar → Excluir conversa (Cancelar vem antes no DOM, §1.5 item 6). Rótulos dos botões de desarquivar incluem o título ("Desarquivar Dúvida sobre consignação").

**Contrato**: `PATCH /v1/conversas/{id}` (`titulo`, `fixada`, `arquivada`); `DELETE /v1/conversas/{id}` → 204; `GET /v1/conversas?arquivadas=true`. 404: remove a conversa da lista.

---

### S13 Nova solicitação

Página `web/paginas/cidadao_nova_solicitacao.py` · Permissão `solicitacao:propria` · **RF01, RF02**, RN02, RN05 · `GET /v1/servicos`, `POST /v1/anexos`, `DELETE /v1/anexos/{anexo_id}`, `POST /v1/solicitacoes`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Nova solicitação                               │
│ {add_circle} Nova solicit. ◀ │ Para pedidos que precisam de análise da equipe.  │
│                              │ Você recebe um número de protocolo.              │
│                              │                                                  │
│                              │ {info} Trouxemos o assunto e sua última pergunta │
│                              │ da conversa. Confira antes de enviar.            │
│                              │ (só quando veio do chat)                         │
│                              │                                                  │
│                              │ Todos os campos são obrigatórios, exceto os      │
│                              │ marcados com (opcional).                         │
│                              │                                                  │
│                              │ ## 1. Serviço                                    │
│                              │ Qual serviço? [ Licenças ▾ ]                     │
│                              │ ‹Servico.tipo_atendimento›                       │
│                              │                                                  │
│                              │ ## 2. Descreva seu pedido                        │
│                              │ Descrição (pelo menos 20 caracteres; não escreva │
│                              │ senhas)                                          │
│                              │ [_______________________________________]        │
│                              │ [_______________________________________]  35/5000
│                              │                                                  │
│                              │ ## 3. Informações do serviço                     │
│                              │ ‹rotulo campo texto›  [________________]         │
│                              │ ‹rotulo campo data›   [ DD/MM/AAAA ]             │
│                              │ ‹rotulo campo opcao›  [ escolha ▾ ]              │
│                              │ (some quando o serviço não tem campos)           │
│                              │                                                  │
│                              │ ## 4. Documentos                                 │
│                              │ Obrigatórios para este serviço:                  │
│                              │ {check} ‹anexo obrigatório 1› — enviado          │
│                              │ {radio_button_unchecked} ‹anexo obrigatório 2› — │
│                              │   ainda não enviado                              │
│                              │ Documentos (opcional): escolha os arquivos no    │
│                              │ botão abaixo. Até 10 arquivos de até 4 MB cada.  │
│                              │ [ Browse files ] (texto nativo em inglês, §1.3)  │
│                              │ {attach_file} documento.pdf · 1,2 MB · Enviado   │
│                              │   [ Remover documento.pdf ]                      │
│                              │ Envie só o necessário para o pedido.             │
│                              │                                                  │
│                              │ [[ Revisar pedido ]]                             │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘

Etapa de revisão (mesma página)
│ ## Confira seu pedido                                                            │
│ Serviço: Licenças                                                                │
│ Descrição: ‹texto digitado›                                                      │
│ ‹rótulo›: ‹valor› …                                                              │
│ Documentos: documento.pdf (1,2 MB)                                               │
│ {warning} Falta 1 documento obrigatório. Você pode enviar agora ou depois,       │
│ quando pedirmos. (não bloqueia; RN02 decide no processamento)                    │
│                                                                                  │
│ [ Voltar e editar ]  [[ Enviar solicitação ]]                                    │
```

**Componentes**: `st.selectbox("Qual serviço?")` só com serviços `aceita_solicitacao_formal = true`; `st.text_area(max_chars=5000)` com contador; campos dinâmicos de `Servico.campos_obrigatorios` (`texto` → `st.text_input`, `data` → `st.date_input(format="DD/MM/YYYY")`, `numero` → `st.number_input`, `opcao` → `st.selectbox`); checklist de `anexos_obrigatorios` em `st.markdown` com ícone + texto; `st.file_uploader(accept_multiple_files=True, type=[...])`; `st.status` "Enviando arquivos..."; etapa "Confira seu pedido" em `st.container(border=True)`. Sem `st.form`, porque os campos mudam conforme o serviço. A `Idempotency-Key` é criada quando o formulário abre e guardada em `st.session_state`.

**Microtextos**

| Elemento | Texto |
|---|---|
| Subtítulo | Para pedidos que precisam de análise da equipe. Você recebe um número de protocolo. |
| Vindo do chat | Trouxemos o assunto e sua última pergunta da conversa. Confira antes de enviar. (L06: o rascunho pelo assistente ficou fora da v1; o pré-preenchimento é da web) |
| Reabertura (vinda da S16) | Este pedido reabre o protocolo ‹protocolo_origem›, encerrado por falta de complementação. (L05) |
| Serviço sem pedido formal (vindo do chat) | Este assunto não tem pedido formal por aqui. Use um dos canais oficiais: ‹`Servico.canais_oficiais`: nome ↗›. |
| Frase de abertura (§1.5, item 15) | Todos os campos são obrigatórios, exceto os marcados com (opcional). |
| Rótulo da descrição (ajuda no rótulo, AC-05) | Descrição (pelo menos 20 caracteres; não escreva senhas) |
| Rótulo dos documentos (AC-24) | Documentos (opcional): escolha os arquivos no botão abaixo. Até 10 arquivos de até 4 MB cada. |
| Descrição curta (cliente e 422) | Descreva o pedido com pelo menos 20 caracteres. (igual ao exemplo do contrato) |
| Documento obrigatório | ‹nome› — enviado / ainda não enviado |
| Minimização (RNF-LGPD-02) | Envie só o necessário para o pedido. |
| Falta documento (revisão) | Falta N documento(s) obrigatório(s). Você pode enviar agora ou depois, quando pedirmos. |
| Envio | Registrando sua solicitação... |
| 409 em andamento | Ainda estamos registrando. Não feche esta página. (repete com a mesma chave, fluxos §7) |
| 5xx | Não conseguimos falar com o servidor agora. Tente de novo em instantes. Código para suporte: 0b8f3c2e. (os dados do formulário ficam na tela) |
| Catálogo sem serviço formal | No momento, nenhum serviço aceita pedido formal por aqui. + canais oficiais |

**Acessibilidade — ordem**: (1) título → (2) aviso "vindo do chat" → (3) seção 1: serviço → (4) seção 2: descrição, contador e ajuda → (5) seção 3: campos na ordem de `campos_obrigatorios` → (6) seção 4: checklist, botão de arquivos, lista de arquivos com "Remover ‹nome›" → (7) Revisar pedido → na revisão: resumo → aviso de documento faltando → Voltar e editar → Enviar solicitação. Os títulos numerados (`##`) permitem saltar entre seções. Erros 422 aparecem junto do campo e no resumo do topo.

**Contrato**: `GET /v1/servicos`; `POST /v1/anexos` por arquivo; `POST /v1/solicitacoes` (`SolicitacaoEntrada`: `servico`, `descricao`, `campos`, `anexo_ids` ≤ 10, `conversa_id`) com `Idempotency-Key` → 201 (ou 200 repetido) → S14. Pré-preenchimento pelo chat: **L06** (só o serviço vem do contrato; a descrição é a última pergunta, preenchida pela web).

---

### S14 Protocolo criado

Mesma página de S13, `web/paginas/cidadao_nova_solicitacao.py` (depois do 201) · **RF01, RN01** · resposta de `POST /v1/solicitacoes`

```
│ # Solicitação registrada                                                         │
│                                                                                  │
│ {check_circle} Recebemos seu pedido.                                             │
│                                                                                  │
│ Número do protocolo                                                              │
│ ┌──────────────────────────────────────┐                                         │
│ │ SEPLAG-2026-000123   {content_copy}  │                                         │
│ └──────────────────────────────────────┘                                         │
│ Anote o número: SEPLAG-2026-000123. Ele também está em 'Minhas solicitações'.    │
│ Enviamos uma confirmação para m***@exemplo.gov.br.                               │
│                                                                                  │
│ O que acontece agora                                                             │
│ 1. A equipe analisa seu pedido.                                                  │
│ 2. Se faltar alguma informação, avisamos em "Minhas solicitações".               │
│ 3. A resposta aparece em "Minhas solicitações" depois de aprovada por uma pessoa │
│    da equipe.                                                                    │
│                                                                                  │
│ [[ Ver minha solicitação ]]  [ Voltar ao assistente ]                            │
```

**Componentes**: `st.success`; `st.code(protocolo, language=None)` (tem botão de copiar nativo) e, logo abaixo dele, `st.markdown("Anote o número: SEPLAG-2026-000123. Ele também está em 'Minhas solicitações'.")`: o número fica escrito em texto e a tela não depende só do ícone de copiar (AC-14); `st.markdown` com lista numerada; `st.button(type="primary")` → S16 (`?protocolo=`) e `st.page_link` → S08. O formulário de S13 é limpo; uma nova `Idempotency-Key` só é criada se a pessoa abrir outro pedido.

**Microtextos**: como no wireframe. O e-mail vem de `UsuarioSessao.email_mascarado`. Nenhum prazo é prometido nesta tela (prazos dependem do serviço e da fonte, RN02/RN04).

**Acessibilidade — ordem**: (1) título → (2) mensagem de sucesso → (3) rótulo "Número do protocolo" e número → (4) copiar → (5) e-mail → (6) próximos passos → (7) Ver minha solicitação → (8) Voltar ao assistente. O título da aba muda para "Solicitação registrada — SEPLAG-2026-000123 — Assistente SEPLAG-MT" (§1.5, item 17).

**Contrato**: corpo da resposta 201/200 de `POST /v1/solicitacoes` (`protocolo`). Estados: não se aplica (fluxos §8).

---

### S15 Minhas solicitações

Página `web/paginas/cidadao_solicitacoes.py` · Permissão `solicitacao:propria` · **RF19** · `GET /v1/solicitacoes`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Minhas solicitações                            │
│ {folder_open} Minhas sol.  ◀ │ Acompanhe seus pedidos e veja as respostas.      │
│                              │                                                  │
│                              │ ## Precisa da sua ação (1)                       │
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ SEPLAG-2026-000118 · Licenças                │ │
│                              │ │ {assignment_late} Precisa da sua ação        │ │
│                              │ │ Falta uma informação. Envie até 20/12/2026.  │ │
│                              │ │ [[ Complementar SEPLAG-2026-000118 ]]        │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │                                                  │
│                              │ ## Todas                                         │
│                              │ Situação [Todas│Em análise│Respondidas│Encerradas]│
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ SEPLAG-2026-000123 · Posse                   │ │
│                              │ │ {hourglass_top} Em análise                   │ │
│                              │ │ Aberta em 12/12/2026 · Atualizada 12/12/2026 │ │
│                              │ │ [ Abrir SEPLAG-2026-000123 ]                 │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ SEPLAG-2026-000097 · Cadastro                │ │
│                              │ │ {task_alt} Respondida                        │ │
│                              │ │ Sua resposta está pronta.                    │ │
│                              │ │ [ Abrir SEPLAG-2026-000097 ]                 │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ Mostrando 1–20 de 23  [ Anteriores ] [ Próximas ]│
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

**Componentes**: bloco "Precisa da sua ação" (só aparece se houver itens), com uma chamada própria filtrada por `aguardando_complementacao`; o botão desses cartões é "Complementar ‹protocolo›" e abre direto a etapa S17 (`?protocolo=…&etapa=complementar`), para a complementação caber em 3 cliques (fluxos §3.3); `st.segmented_control("Situação")`; um `st.container(border=True)` por solicitação; `st.button` por cartão; paginação com dois `st.button`. Cartão em vez de `st.dataframe` porque a tabela do Streamlit não mostra ícone com texto na célula, e o cartão funciona melhor no celular e no teclado.

**Microtextos**

| Elemento | Texto |
|---|---|
| Situação | Rótulo, ícone e texto de apoio de **fluxos §6.1**. `situacao` já vem como `SituacaoPublica` (6 valores, ADR-006): `em_processamento` aparece como "Em análise" e os estados internos nem chegam à web. |
| Filtro → situações enviadas (só `SituacaoPublica`) | Todas: nenhuma · Em análise: `recebida`, `em_processamento` · Respondidas: `respondida` · Encerradas: `cancelada`, `cancelada_por_decurso` |
| Prazo | Envie até DD/MM/AAAA (de `SolicitacaoResumo.prazo`) |
| Botão do cartão | Abrir ‹protocolo› |
| Vazio / filtro vazio / erro | Textos de fluxos §8 (S15) |

Observação: o filtro "Em análise" inclui `recebida`, mas o cartão de uma solicitação `recebida` mostra o rótulo "Recebida" (fluxos §6.1). O filtro agrupa; o cartão mostra o rótulo exato.

**Acessibilidade — ordem**: (1) título → (2) "Precisa da sua ação" (antes da lista, por ser o mais urgente) → (3) filtro → (4) cartões, cada um: protocolo e serviço → situação → apoio/prazo → datas → botão → (5) paginação ("Mostrando 1–20 de 23" vem antes dos botões). O botão de cada cartão tem o protocolo no nome, para não haver vários "Abrir" iguais.

**Contrato**: `GET /v1/solicitacoes?situacao=...&pagina=&por_pagina=20` (ordem `criada_em` desc) → `SolicitacaoResumo` (`situacao`: `SituacaoPublica`; `atualizada_em`: último evento público). A web envia no filtro só valores de `SituacaoPublica` (contrato 1.3.0). O nome do serviço vem do catálogo (`GET /v1/servicos`, guardado na sessão).

---

### S16 Detalhe do protocolo

Mesma página de S15, `web/paginas/cidadao_solicitacoes.py`, com `?protocolo=SEPLAG-2026-000097` (D2) · **RF19, RF10, RF28**, RN03, RN08 · `GET /v1/solicitacoes/{protocolo}`, `POST /v1/solicitacoes/{protocolo}/cancelamento`, `GET /v1/solicitacoes/{protocolo}/resposta/exportacao`, `GET /v1/anexos/{anexo_id}/conteudo`

```
│ [ {arrow_back} Voltar para a lista ]                                             │
│ # SEPLAG-2026-000097                                                             │
│ Cadastro · Aberta em 02/12/2026                                                  │
│ {task_alt} Respondida — Sua resposta está pronta.                                │
│                                                                                  │
│ (se aguardando_complementacao)                                                   │
│ {assignment_late} Precisa da sua ação. Falta uma informação. Envie até           │
│ 20/12/2026.   [[ Enviar complementação ]]                                        │
│                                                                                  │
│ ## Resposta                                                     (só respondida)  │
│ ┌──────────────────────────────────────────────────────────────────────────────┐ │
│ │ ‹RespostaPublicada.minuta_resposta — texto aprovado, em linguagem simples›   │ │
│ │                                                                              │ │
│ │ Fontes                                                                       │ │
│ │ [1] Documento fictício de exemplo ↗ · acesso em 12/12/2026  ▸ Ver trecho     │ │
│ │                                                                              │ │
│ │ O que ainda falta (se houver pendências públicas)                            │ │
│ │ • ‹Pendencia.descricao› — até DD/MM/AAAA                                     │ │
│ │                                                                              │ │
│ │ Resposta aprovada por uma pessoa da equipe em 10/12/2026 (versão 2).         │ │
│ │ [ {download} Baixar resposta em PDF ]   (RF28, prioridade C)                 │ │
│ └──────────────────────────────────────────────────────────────────────────────┘ │
│ (outras situações)  A resposta aparece aqui quando a análise terminar.           │
│                                                                                  │
│ ## Andamento                                                                     │
│ {inbox} Recebida — 02/12/2026 09:14 — Recebemos seu pedido.                      │
│ {hourglass_top} Em análise — 02/12/2026 09:20 — Estamos analisando seu pedido.   │
│ {task_alt} Respondida — 10/12/2026 16:02 — Sua resposta está pronta.             │
│                                                                                  │
│ ## Seu pedido                                                                    │
│ ‹descrição, mostrada como texto›                                                 │
│ ‹rótulo do campo›: ‹valor›                                                       │
│ Documentos: {attach_file} documento.pdf · 1,2 MB  [ Baixar documento.pdf ]       │
│                                                                                  │
│ (se recebida ou aguardando_complementacao)                                       │
│ [ {cancel} Cancelar solicitação... ]  (ex.: SEPLAG-2026-000118, Precisa da sua ação)│
│                                                                                  │
│ (se cancelada_por_decurso)                                                       │
│ {event_busy} O prazo para enviar a informação terminou em 20/12/2026, por isso o │
│ pedido foi encerrado. Se ainda precisar, abra uma nova solicitação e cite este   │
│ protocolo na descrição.  [ Abrir nova solicitação ]   (protocolo_origem, L05)    │

┌ Cancelar esta solicitação? (D8) ───────────────────────────────────────────────┐
│ O pedido SEPLAG-2026-000118 será encerrado. Se precisar depois, você terá que  │
│ abrir uma nova solicitação.                                                    │
│ [ Manter pedido ]  [[ Cancelar solicitação ]]                                  │
└────────────────────────────────────────────────────────────────────────────────┘
```

**Componentes**: `st.button` Voltar (limpa `st.query_params`); `st.title` com o protocolo; situação com ícone + texto (`st.markdown`); `st.warning` + `st.button(type="primary")` para a complementação (abre S17 na mesma página); `st.container(border=True)` da resposta com `st.markdown` só para o texto **aprovado** e `st.text` para os trechos citados; `st.download_button` para o PDF e para os anexos (o arquivo é buscado quando a pessoa pede, com `st.spinner`); linha do tempo em `st.markdown` (lista); `@st.dialog` do cancelamento.

**Regra crítica (RF19, RF10)**: a seção "Resposta" usa **só** `SolicitacaoDetalhe.resposta` (`RespostaPublicada`: campos públicos da versão aprovada). Nenhuma tela do solicitante chama `/v1/revisao/*`. Sem `resposta`, a tela mostra "A resposta aparece aqui quando a análise terminar." A linha do tempo usa `linha_do_tempo` (`EventoLinhaTempoPublico`), que a API já entrega agrupada e só com a situação pública (L11, resolvida na 1.3.0, ADR-006); a web só aplica os rótulos de fluxos §6.1.

**Microtextos**: situação e apoio de fluxos §6.1; cancelamento como no wireframe; toast "Solicitação cancelada."; 409: "Este pedido mudou de situação enquanto você trabalhava. Os dados foram atualizados."; 404: "Não encontramos este protocolo na sua conta." + "Voltar para a lista"; aprovação: "Resposta aprovada por uma pessoa da equipe em ‹publicada_em› (versão ‹versao›)." (sem nome do servidor); exportação ainda não implementada (RF28, prioridade C): botão oculto.

**Acessibilidade — ordem**: (1) Voltar → (2) protocolo (título) → (3) serviço e data → (4) situação → (5) aviso de ação + Enviar complementação → (6) Resposta: texto → fontes → pendências → aprovação → Baixar PDF → (7) Andamento (ordem cronológica) → (8) Seu pedido e documentos ("Baixar ‹nome›") → (9) Cancelar solicitação → (10) rodapé. No diálogo, "Manter pedido" vem antes de "Cancelar solicitação" no DOM. Título da aba: "SEPLAG-2026-000097 — Minhas solicitações — Assistente SEPLAG-MT" (§1.5, item 17).

**Contrato**: `GET /v1/solicitacoes/{protocolo}` (`SolicitacaoDetalhe`); `POST .../cancelamento` (só de `recebida` ou `aguardando_complementacao`); `GET .../resposta/exportacao?formato=pdf` (409 sem resposta publicada); `GET /v1/anexos/{id}/conteudo`. Reabertura (RN03, L05 resolvida na 1.3.0): "Abrir nova solicitação" leva à S13 com `protocolo_origem` = este protocolo; o detalhe do protocolo novo mostra "Reabre ‹protocolo_origem›".

---

### S17 Enviar complementação

Mesma página de S16, `web/paginas/cidadao_solicitacoes.py` (etapa, quando `situacao = aguardando_complementacao`; abre direto por `?protocolo=…&etapa=complementar` a partir do cartão "Precisa da sua ação" de S15 e da notificação de S18, o que mantém a ação em 3 cliques; se a situação já mudou, a web abre S16) · **RF01, RF19**, RN02, RN03 · `POST /v1/solicitacoes/{protocolo}/complementacao`, `POST /v1/anexos`

```
│ [ {arrow_back} Voltar para o pedido ]                                            │
│ # Enviar complementação — SEPLAG-2026-000118                                     │
│ {assignment_late} Envie até 20/12/2026. Depois dessa data, o pedido é encerrado. │
│                                                                                  │
│ ## O que a equipe pediu                                                          │
│ Mensagem da equipe: ‹SolicitacaoDetalhe.mensagem_complementacao›                 │
│ • Documento obrigatório não enviado: ‹Pendencia.descricao 1›                     │
│   Envie até 20/12/2026 · Fonte: ‹fonte_prazo›                                    │
│ • Pedido pouco claro: ‹Pendencia.descricao 2›                                    │
│   Envie até 20/12/2026 · prazo interno da simulação                              │
│                                                                                  │
│ ## Sua resposta                                                                  │
│ Preencha pelo menos um dos itens abaixo: mensagem, campo ou documento.           │
│ Mensagem (opcional se você enviar um campo ou documento)                         │
│ [_______________________________________________]  0/5000                        │
│ ‹rótulo de campo pendente›  [________________]  (se a pendência for um campo)    │
│ Documentos (opcional se você escrever a mensagem): até 10, até 4 MB cada         │
│ [ Browse files ]                                                                 │
│ {attach_file} comprovante.pdf · 0,4 MB · Enviado  [ Remover comprovante.pdf ]    │
│                                                                                  │
│ [ Voltar para o pedido ]  [[ Enviar complementação ]]                            │
```

**Componentes**: `st.warning` com o prazo; mensagem da equipe com `st.text` (texto escrito por uma pessoa, não interpretado como Markdown); lista de `pendencias` em `st.markdown`, cada uma com o rótulo do código (fluxos §6.5), a `descricao` em texto e o prazo; `st.text_area(max_chars=5000)`; campos pendentes como em S13; `st.file_uploader(accept_multiple_files=True)`; `st.button(type="primary")`. `Idempotency-Key` criada ao abrir a etapa.

**Microtextos**: prazo: "Envie até DD/MM/AAAA. Depois dessa data, o pedido é encerrado." (RN03); origem do prazo de cada pendência: "Fonte: ‹fonte_prazo›" ou, com `prazo_interno_simulacao = true`, "prazo interno da simulação" (RN02); nada preenchido (cliente, `minProperties: 1`): "Escreva uma mensagem, preencha um campo ou envie um documento."; envio: "Enviando sua complementação..."; sucesso: toast "Complementação enviada. Seu pedido voltou para análise."; 409: "Não é mais possível complementar este pedido." + recarrega (fluxos §8); 422 por campo.

**Acessibilidade — ordem**: (1) Voltar → (2) título → (3) prazo → (4) mensagem da equipe → (5) o que a equipe pediu (para cada pendência: rótulo, descrição, prazo e origem) → (6) caixa de texto → (7) campos → (8) documentos → (9) Voltar → (10) Enviar complementação. Frase de abertura própria (§1.5, item 15): "Preencha pelo menos um dos itens abaixo: mensagem, campo ou documento." Título da aba: "Enviar complementação — SEPLAG-2026-000118 — Assistente SEPLAG-MT".

**Contrato**: `POST /v1/solicitacoes/{protocolo}/complementacao` (`ComplementacaoEntrada`: `texto`, `campos`, `anexo_ids`) com `Idempotency-Key` → volta para S16. Leitura (L13 e L17, resolvidas na 1.3.0): a mensagem vem de `SolicitacaoDetalhe.mensagem_complementacao` (só em `aguardando_complementacao`; ausente ou `null` → o bloco não aparece); as pendências são `PendenciaPublica` do último pedido da equipe; o prazo de cada uma vem de `Pendencia.prazo` (só leitura, calculado pelo domínio, ADR-007), com `fonte_prazo` ou `prazo_interno_simulacao`. Código de pendência desconhecido: rótulo "Outro motivo".

---

### S18 Notificações

Página `web/paginas/conta_notificacoes.py` · Permissão `conta:propria` · **RF21, RF22** · `GET /v1/notificacoes`, `PUT /v1/notificacoes/{notificacao_id}/leitura`, `GET`/`PUT /v1/notificacoes/preferencias`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Notificações                                   │
│ [ {notifications}            │ ═ Notificações │ Preferências de e-mail ═        │
│   Notificações (2) ]         │                                                  │
│                              │ Mostrar [ Todas │ Não lidas ]                    │
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ {mark_email_unread} Nova                     │ │
│                              │ │ Complementação pedida — SEPLAG-2026-000118   │ │
│                              │ │ ‹Notificacao.texto›                          │ │
│                              │ │ 12/12/2026 10:05                             │ │
│                              │ │ [ Complementar SEPLAG-2026-000118 ]          │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ {drafts} Lida                                │ │
│                              │ │ Código de acesso enviado                     │ │
│                              │ │ 12/12/2026 09:58                             │ │
│                              │ │ (sem destino: só informativo)                │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ [ Mostrar mais ]                                 │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘

Aba "Preferências de e-mail"
│ Escolha quais avisos você quer receber por e-mail.                              │
│ (o) Código de acesso (sempre ligado, por segurança)   (desabilitado)            │
│ (o) Solicitação recebida                                                        │
│ (o) Complementação pedida                                                       │
│ (o) Prazo de complementação perto do fim (2 dias antes)                         │
│ (o) Resposta aprovada                                                           │
│ (o) Pedido encerrado por falta de complementação                                │
│ — Só para quem vê a fila (fila:ver) —                                           │
│ (o) Minuta perto do prazo de revisão (2 dias antes)                             │
│ (o) Minuta com prazo de revisão vencido                                         │
│ — Só para quem gera relatório (relatorio:gerar) —                               │
│ (o) Relatório pronto para revisão                                               │
│ [[ Salvar preferências ]]                                                       │
```

**Componentes**: `st.tabs`; `st.segmented_control("Mostrar")`; um `st.container(border=True)` por notificação com `st.badge` "Nova"/"Lida" (ícone + texto); `st.button` "Abrir ‹protocolo›" (marca como lida e navega pelo destino de fluxos §4.5: S16 para o solicitante; direto a etapa S17 em `complementacao_pedida` e `complementacao_prazo_d2`, com o botão "Complementar ‹protocolo›"; E03 para a equipe; E07 direto para `relatorio_pronto_revisao`, com `Notificacao.relatorio_id`, L14; sem o campo, E06); notificação sem destino (`codigo_2fa`) tem `st.button` "Marcar como lida"; aba de preferências com um `st.toggle` por tipo, só os que fazem sentido para as permissões da pessoa, e `st.button(type="primary")`. Acima da lista, `st.button("Marcar todas como lidas")` (L08), que só aparece quando há não lidas.

**Microtextos**: vazio: "Você não tem notificações."; "Não lidas" vazio: "Tudo lido por aqui."; erro: "Não conseguimos carregar as notificações." (o sino mostra só "Notificações", sem número); preferências salvas: toast "Preferências salvas."; rótulos dos tipos (`TipoNotificacao`) como no wireframe.

**Acessibilidade — ordem**: (1) título → (2) abas → (3) filtro → (4) notificações da mais nova para a mais antiga: situação (Nova/Lida) → título → texto → data → botão → (5) Mostrar mais. Na aba de preferências: explicação → interruptores na ordem do wireframe → Salvar. O interruptor do código de acesso fica desabilitado **com o motivo no próprio rótulo**.

**Contrato**: `GET /v1/notificacoes?nao_lidas=&pagina=` (`nao_lidas` alimenta o sino); `PUT /v1/notificacoes/{id}/leitura`; `GET`/`PUT /v1/notificacoes/preferencias` (`PreferenciasNotificacao.email`). "Marcar todas como lidas": `PUT /v1/notificacoes/leitura` (L08, resolvida na 1.3.0; implementação F3, #74; `ate` = data da notificação mais nova da tela, para não marcar o que chegou depois). Destino de `relatorio_pronto_revisao`: `Notificacao.relatorio_id` abre E07 (L14, resolvida na 1.3.0; implementação F2, #32).

---

### S19 Meus dados

Página `web/paginas/conta_meus_dados.py` · Permissão `conta:propria` · **RF25**, RNF-LGPD-04, RNF-LGPD-05 · `GET`/`PATCH /v1/meus-dados`, `GET /v1/meus-dados/exportacao`, `GET /v1/meus-dados/consentimentos`, `POST /v1/meus-dados/consentimentos/{id}/revogacao`, `GET /v1/meus-dados/acessos`, `POST /v1/meus-dados/exclusao`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Meus dados                                     │
│ {badge} Meus dados ◀         │ Veja, corrija, baixe ou peça a exclusão dos seus │
│                              │ dados pessoais.                                  │
│                              │ ═ Meus dados │ Baixar meus dados │               │
│                              │   Consentimentos │ Quem acessou meus dados │     │
│                              │   Excluir minha conta ═                          │
│                              │                                                  │
│                              │ Todos os campos são obrigatórios, exceto os      │
│                              │ marcados com (opcional).                         │
│                              │ Nome completo          [Maria Fictícia da Silva] │
│                              │ Como prefere ser chamada(o)  [Maria          ]   │
│                              │ CPF (não pode ser alterado) [***.230.123-**]     │
│                              │ E-mail (se mudar, enviamos um código para o novo │
│                              │ e-mail) [m***@exemplo.gov.br  ]                  │
│                              │ Telefone (opcional)    [________________]        │
│                              │ [[ Salvar alterações ]]                          │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘

Aba Baixar meus dados
│ Você recebe um arquivo JSON com todos os seus dados, inclusive o CPF completo.  │
│ Guarde em local seguro.                                                         │
│ [ Preparar arquivo ]  →  [[ {download} Baixar meus dados (JSON) ]]              │

Aba Consentimentos
│ Documento               Versão  Aceito em          Situação                     │
│ Termo de uso            1.1     12/12/2026 09:58   {check_circle} Vigente       │
│   [ Revogar termo de uso ]                                                      │
│ Política de privacidade 1.1     12/12/2026 09:58   {check_circle} Vigente       │
│   [ Revogar política de privacidade ]                                           │

Aba Quem acessou meus dados
│ Quando             O quê                               Quem                     │
│ 12/12/2026 09:58   Entrada na conta                    Você                     │
│ 11/12/2026 15:20   Visualização do CPF completo        revisor                  │
│ 11/12/2026 15:22   Download de documento               atendente                │

Aba Excluir minha conta
│ Ao excluir, seus dados pessoais são anonimizados. Os registros de auditoria      │
│ continuam guardados, sem seus dados pessoais. O pedido é processado na rotina    │
│ diária e, depois disso, você não consegue mais entrar com esta conta.           │
│ [ {delete_forever} Pedir exclusão da conta... ]                                  │

┌ Revogar o termo de uso? (D8) ──────────────┐ ┌ Excluir sua conta? (D8) ────────────────────┐
│ Sem esse aceite, não dá para usar o       │ │ Para confirmar, digite sua senha.            │
│ assistente. Suas sessões serão encerradas │ │ Senha [••••••••]                             │
│ e, no próximo acesso, vamos pedir o       │ │ Motivo (opcional) [______________]           │
│ aceite de novo.                           │ │ [ ] Entendi que não dá para desfazer.        │
│ [ Manter aceite ]  [[ Revogar ]]          │ │ [ Cancelar ]  [[ Excluir minha conta ]]      │
└───────────────────────────────────────────┘ └──────────────────────────────────────────────┘
```

**Componentes**: `st.tabs` (cinco abas, nomes de fluxos §4.6); aba 1 com `st.form` (`st.text_input` para nome, nome de exibição, e-mail e telefone; CPF com `disabled=True`) e `st.form_submit_button`; a troca de e-mail pede a senha atual (`senha_atual`, obrigatória com `email` na 1.3.0) e, depois do 202, mostra o campo "Código enviado para o novo e-mail" e o botão "Confirmar novo e-mail", que chama `POST /v1/meus-dados/email/confirmacao` (L16, resolvida na 1.3.0; implementação F3, #39). Código errado → 422 `codigo-invalido` (nunca 401: a sessão continua); aba 2 com `st.button` "Preparar arquivo" e depois `st.download_button` (o Streamlit precisa do conteúdo antes de mostrar o botão); abas 3 e 4 com `st.table` (acessos paginados de 50 em 50) e, na 3, um `st.button` "Revogar ‹documento›" por documento vigente; aba 5 com `st.button` e `@st.dialog` com `st.text_input(type="password")`, `st.text_area` e `st.checkbox`. No wireframe, o e-mail aparece mascarado; na tela, o campo de edição traz o e-mail do próprio titular (`MeusDados.email`).

**Microtextos**: "O CPF não pode ser alterado."; "Se mudar, enviamos um código para o novo e-mail. Para trocar o e-mail, confirme sua senha atual."; código do novo e-mail errado: "Código incorreto ou vencido. Confira o novo e-mail ou peça outro código."; e-mail confirmado: "E-mail atualizado. Por segurança, encerramos suas outras sessões."; salvo: toast "Dados atualizados."; "Preparando o arquivo..."; tipos de acesso (`tipo`): `login` → "Entrada na conta", `visualizacao_cpf` → "Visualização do CPF completo", `download_anexo` → "Download de documento", `exportacao` → "Exportação dos seus dados", `correcao` → "Correção de dados"; quem: "Você" ou o papel do servidor (sem nome, contrato); vazios: "Nenhum acesso registrado." / "Nenhum aceite registrado."; exclusão 202: "Pedido registrado. Ele será processado na rotina diária."; 401 senha: "Senha incorreta. Tente de novo."; 409: "Seu pedido de exclusão já está em andamento."

**Acessibilidade — ordem**: (1) título → (2) explicação → (3) abas → conteúdo da aba ativa na ordem do wireframe. Tabelas com cabeçalho de coluna. Nos diálogos, Cancelar/"Manter aceite" vem antes do botão que confirma, no DOM. O botão "Excluir minha conta" só habilita com "Entendi" marcado, e o motivo do bloqueio ("Marque 'Entendi' para continuar.") fica escrito **antes** do botão (§1.5, item 13). Valores de `autocomplete` na tabela de S02. Frase de abertura (§1.5, item 15) na aba Meus dados e no diálogo de exclusão.

**Contrato**: `GET /v1/meus-dados` (`MeusDados`, CPF mascarado); `PATCH /v1/meus-dados` → 200 ou 202 (`DesafioCodigo` do novo e-mail); `GET .../exportacao` (JSON); `GET .../consentimentos`; `POST .../consentimentos/{id}/revogacao` (encerra as sessões; no próximo acesso, S07); `GET .../acessos`; `POST .../exclusao` (`senha`, `motivo`) → 202.

---

### S20 Acessibilidade

Componente `web/componentes/acessibilidade.py` (**não é página**): painel na barra lateral (item 5 do D5), em **todas** as páginas, inclusive antes do login · **RF27**, RNF-UX-01, RNF-UX-02 · `GET`/`PUT /v1/meus-dados/preferencias-acessibilidade` quando logado (L12, resolvida na 1.3.0; implementação F3, #74)

```
▾ Acessibilidade
  Tamanho do texto
  [ Normal │ Grande │ Muito grande ]
  Alto contraste  ( )
  Ouvir cada resposta automaticamente  ( )   (desligado por padrão)
  Esperar a resposta completa para exibir  ( )
  Teclado
  Tab avança · Shift+Tab volta · Enter envia a pergunta · Esc fecha janelas.
  Antes de entrar: suas escolhas ficam só neste navegador.
  Depois de entrar: suas escolhas ficam salvas na sua conta.
```

**Componentes**: `st.expander("Acessibilidade", icon=":material/accessibility_new:")`; `st.segmented_control("Tamanho do texto", options=["Normal", "Grande", "Muito grande"])`; `st.toggle("Alto contraste")`; `st.toggle("Ouvir cada resposta automaticamente", value=False)` (AC-18); `st.toggle("Esperar a resposta completa para exibir", value=False)` (AC-12); `st.caption` para teclado e para o aviso de onde as escolhas ficam guardadas. Os valores aplicam o CSS do design system (`web/estilo/`) em todas as páginas. O tema do Streamlit (`.streamlit/config.toml`) é fixo; tamanho e contraste são camadas de CSS sobre ele.

- **Alto contraste automático** (AC-18): se o sistema da pessoa pedir mais contraste (`prefers-contrast: more`), o CSS já aplica o alto contraste; o interruptor começa ligado e pode ser desligado.
- **Persistência** (AC-18): logado, as escolhas são lidas e gravadas em `GET`/`PUT /v1/meus-dados/preferencias-acessibilidade` (`PreferenciasAcessibilidade`; L12, resolvida na 1.3.0; implementação F3, #74). Antes do login, e enquanto a rota não estiver implementada, as escolhas ficam em `st.session_state` e em `st.query_params` (ex.: `?fonte=grande&contraste=1`). Na troca de página, quem guarda é o `session_state`, que regrava os params em cada página; no recarregamento (F5), quem guarda são os params. Testar os dois casos no AppTest da #20. Não são dado pessoal.

**Microtextos**: como no wireframe. Aviso fixo: antes do login, "Suas escolhas ficam só neste navegador."; logado, "Suas escolhas ficam salvas na sua conta."; falha ao salvar: "Não conseguimos salvar na sua conta. As escolhas valem neste navegador." Ao mudar: `st.success` curto no topo do painel e toast igual (§1.4): "Tamanho do texto: Grande." / "Alto contraste ligado." / "As respostas serão lidas em voz alta automaticamente." / "As respostas vão aparecer completas, de uma vez."

**Acessibilidade — ordem**: título do painel → Tamanho do texto → Alto contraste → Ouvir cada resposta automaticamente → Esperar a resposta completa para exibir → teclado → aviso de onde as escolhas ficam. O painel abre fechado e fica sempre no mesmo lugar (item 5) em todas as páginas, seguido do link Ajuda.

**Contrato**: `GET`/`PUT /v1/meus-dados/preferencias-acessibilidade` (`conta:propria`; 4 campos, fora das rotas da equipe, do log e da camada gold). Antes do login: sem endpoint. L12 resolvida na 1.3.0.

### S21 Ajuda

Página pública `web/paginas/ajuda.py` · Permissão `publico` (visível para todos os perfis, antes e depois do login) · **RF27**, RNF-UX-04, RNF-QUA-05 · Relatar problema: `POST /v1/acessibilidade/relatos` (L19, resolvida na 1.3.0; implementação F3, #75; MOCK do `cliente_api.py` até lá)

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Ajuda                                          │
│ ▸ Acessibilidade             │ Como usar o assistente e o que fazer quando algo │
│ {help} Ajuda ◀               │ der errado.                                      │
│                              │                                                  │
│                              │ ## Como usar                                     │
│                              │ ▸ Fazer uma pergunta ao assistente               │
│                              │ ▸ Ouvir a resposta e ver as fontes               │
│                              │ ▸ Abrir uma solicitação formal                   │
│                              │ ▸ Acompanhar e complementar um pedido            │
│                              │ ▸ Mudar o tamanho do texto e o contraste         │
│                              │ ▸ Usar só o teclado                              │
│                              │                                                  │
│                              │ ## Quando aparece um erro                        │
│                              │ Se a tela mostrar "Código para suporte", você    │
│                              │ pode enviá-lo junto com o relato abaixo. Ele     │
│                              │ ajuda a equipe do projeto a encontrar o erro.    │
│                              │                                                  │
│                              │ ## Canais oficiais da SEPLAG-MT                  │
│                              │ ‹Servico.canais_oficiais, só com fonte›          │
│                              │                                                  │
│                              │ ## Relatar problema de acessibilidade            │
│                              │ Todos os campos são obrigatórios, exceto os      │
│                              │ marcados com (opcional).                         │
│                              │ {info} Não escreva dados pessoais (CPF,          │
│                              │ telefone, e-mail) neste relato.                  │
│                              │ O que aconteceu? (diga a tela e o que tentou     │
│                              │ fazer; não escreva dados pessoais)               │
│                              │ [_____________________________________]  0/2000  │
│                              │ [ ] Enviar junto o código do último erro         │
│                              │     (0b8f3c2e) (opcional)                        │
│                              │ [[ Enviar relato ]]   (POST /acessibilidade/rel.)│
│                              │                                                  │
│                              │  ── fim do conteúdo ──                           │
│                              │  {info} Protótipo acadêmico — não é canal        │
│                              │  oficial da SEPLAG-MT.                           │
└──────────────────────────────┴──────────────────────────────────────────────────┘
```

**Componentes**: `st.title`; um `st.expander` por tópico de "Como usar", com `st.markdown` (texto escrito pela Experiência, sobre o protótipo, sem informação institucional); seção de canais oficiais só com `Servico.canais_oficiais` que tenham `fonte` (`FonteDocumento`, 1.3.0, PR #83); sem nenhum com fonte, `st.info("Os canais oficiais aparecem aqui quando estiverem no acervo com fonte.")`; formulário `st.form("relato_acessibilidade")` com `st.text_area("O que aconteceu? (diga a tela e o que tentou fazer; não escreva dados pessoais)", max_chars=2000)`, `st.checkbox("Enviar junto o código do último erro (0b8f3c2e) (opcional)")`, que só aparece se houve erro nesta sessão, e `st.form_submit_button("Enviar relato", type="primary")`. A web preenche sozinha, sem mostrar, a página de origem (`pagina`, código da tela, ex.: `S08`). Com a caixa marcada, ela envia em `codigo_suporte` o `X-Correlation-ID` completo do último erro (UUID), guardado em `st.session_state`; a pessoa não precisa digitar nada. Antes do campo, a web avisa: "Não escreva dados pessoais (CPF, telefone, e-mail) neste relato." A web não mascara nada: ela só fala com a API por `cliente_api.py` e pelos contratos (docs/02 §2). Quem mascara o texto ao gravar é a API (L19). O relato é **sempre anônimo**: a rota ignora o login.

**Microtextos**

| Elemento | Texto |
|---|---|
| Subtítulo | Como usar o assistente e o que fazer quando algo der errado. |
| Erro com código | Se a tela mostrar "Código para suporte", você pode enviá-lo junto com o relato abaixo. Ele ajuda a equipe do projeto a encontrar o erro. |
| Caixa do código | Enviar junto o código do último erro (‹8 primeiros caracteres›) (opcional) · aviso logo abaixo: "O código liga o relato ao registro técnico do erro, guardado por 90 dias." |
| Canais oficiais | Só os de `Servico.canais_oficiais` com `fonte` (citada ao lado). Nenhum telefone, e-mail ou endereço da SEPLAG-MT é escrito pela web. |
| Relato vazio ou curto (cliente; o contrato pede 10 caracteres ou mais) | Conte o que aconteceu, com pelo menos 10 caracteres, para enviar o relato. |
| Enviado | `st.success("Relato enviado. Obrigado por ajudar a melhorar o protótipo.")` + toast igual (§1.4) |
| Erro | Padrão de fluxos §7. 429: "Você já enviou muitos relatos nesta hora. Tente de novo mais tarde." (a web limita a 5 por hora por sessão; a API tem teto global). Enquanto a rota não estiver implementada (F3, #75), o envio é simulado (MOCK) e a tela diz: "Neste momento, o relato fica só neste protótipo de teste." |

**Acessibilidade — ordem**: (0) ir para o conteúdo → barra lateral → (1) título → (2) subtítulo → (3) "Como usar" (cada tópico é um expander com título descritivo) → (4) "Quando aparece um erro" → (5) canais oficiais → (6) "Relatar problema de acessibilidade": frase de abertura → O que aconteceu? → caixa do código e o aviso dela → Enviar relato → (7) rodapé. Título da aba: "Ajuda — Assistente SEPLAG-MT".

**Contrato**: `POST /v1/acessibilidade/relatos` (`acessibilidade_registrar_relato`, pública, anônima, isenta de aceite; `RelatoAcessibilidadeEntrada` com `texto` e `pagina`, `codigo_suporte` opcional; 429 no limite). L19 resolvida na 1.3.0; a equipe lê em `GET /v1/admin/relatos-acessibilidade`. A página está em `st.navigation` para todos (`publico`) e aparece pelo `st.page_link` do item (5) da barra lateral (§1.2).

## 3. Telas da equipe SEPLAG (E01–E10)

A equipe usa o mesmo layout base (§1.2). As seções "Equipe SEPLAG" e "Gestão" do menu aparecem conforme as permissões (fluxos §3.2). A seção "Atendimento" também aparece para a equipe (D7). Situações usam os rótulos da **visão da equipe** (fluxos §6.2) e a faixa de SLA de fluxos §6.3.

### E01 Aceitar convite

Página pública `web/paginas/publico_convite.py` (fora do menu; só abre pelo link do e-mail) · **RF23**, RNF-SEG-01, RNF-LGPD-04 · `POST /v1/auth/convite/aceite`

```
┌─ BARRA LATERAL (pública) ────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ Assistente SEPLAG-MT         │ # Ative sua conta da equipe                      │
│ Protótipo acadêmico          │ Você foi convidada(o) para a equipe SEPLAG-MT    │
│                              │ deste protótipo. Crie uma senha para ativar a    │
│ ▸ Acessibilidade             │ conta.                                           │
│                              │                                                  │
│                              │ Senha                                            │
│                              │ [••••••••••••]                                   │
│                              │ Força da senha: Forte  (+ critérios de S02)      │
│                              │ Repita a senha                                   │
│                              │ [••••••••••••]                                   │
│                              │                                                  │
│                              │ [x] Li e aceito o Termo de uso (versão 1.0) e    │
│                              │     a Política de privacidade (versão 1.0).      │
│                              │     (versões e links: GET /v1/termos/vigentes)   │
│                              │     Termo de uso ↗ · Política de privacidade ↗   │
│                              │                                                  │
│                              │ [[ Ativar conta ]]                               │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘

Depois do 204:  {check_circle} Conta ativada. Agora é só entrar.  [[ Entrar ]]
404/409:        {error} Este convite não vale mais. Peça um novo ao administrador.
```

**Componentes**: `st.text_input(type="password", autocomplete="new-password")` com o medidor de S02; `st.checkbox`; `st.button(type="primary")`; `st.success`/`st.error`. O token vem do link (`?convite=`), é **apagado da URL na hora** (`st.query_params.clear()`) e fica só em `st.session_state` (L03, resolvida na 1.3.0: token de uso único, válido por 72 h; reenviar o convite invalida o link anterior).

**Microtextos**: sem token: "Abra esta página pelo link do e-mail de convite."; "Ativando sua conta..."; 404/409: "Este convite não vale mais. Peça um novo ao administrador."; 422: critérios da senha; usuário logado: "Saia da conta atual para aceitar o convite." + Sair (fluxos §8).

**Acessibilidade — ordem**: título → explicação → Senha → força e critérios → Repita a senha → aceite → links → Ativar conta.

**Contrato**: `POST /v1/auth/convite/aceite` (`token_convite`, `senha`, `aceite_termos`) → 204 → S04 → S05 → D4. Versões e links dos termos: `GET /v1/termos/vigentes` (L02, resolvida na 1.3.0). Link do convite: `?convite=<token>` (L03, resolvida na 1.3.0). O contrato não lista 503 nesta rota; se vier, vale o texto de entrada de fluxos §7.

---

### E02 Fila de solicitações

Página `web/paginas/equipe_fila.py` · Permissão `fila:ver` · **RF20**, RN04 · `GET /v1/revisao/fila`, `PUT /v1/revisao/{protocolo}/atribuicao`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ Assistente SEPLAG-MT         │ # Fila de solicitações                           │
│ Protótipo acadêmico          │ Ordenada pelo prazo de revisão: vencidas         │
│ [ Notificações (2) ]         │ primeiro.                                        │
│                              │                                                  │
│ Atendimento                  │ {visibility} Modo leitura: você pode ver a fila, │
│  …                           │ mas não pode atribuir nem decidir. (auditor)     │
│ Equipe SEPLAG                │                                                  │
│  {list_alt} Fila ◀           │ ▾ Filtros                                        │
│  {monitoring} Painel         │  Situação [Aguardando revisão ×] [+ ▾]           │
│  {summarize} Relatório       │  Serviço  [ Todos ▾ ]                            │
│ Gestão                       │  Prazo    [ Todos │ Vencido │ Vence em até 2 dias│
│  …                           │             │ No prazo ]                         │
│ Conta                        │  Só as minhas  ( )                               │
│  …                           │  [ Limpar filtros ]                              │
│ ▸ Acessibilidade             │                                                  │
│ Ana · [ Sair ]               │ 17 solicitações                                  │
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ {error} Prazo vencido · 10/12/2026           │ │
│                              │ │ SEPLAG-2026-000097 · Cadastro                │ │
│                              │ │ Aguardando revisão · recebida 02/12/2026     │ │
│                              │ │ M*** F*** (CPF ***.230.123-**)               │ │
│                              │ │ Responsável: ninguém                         │ │
│                              │ │ {content_copy} Possível pedido repetido      │ │
│                              │ │ [[ Abrir SEPLAG-2026-000097 ]]               │ │
│                              │ │ [ Atribuir SEPLAG-2026-000097 a mim ]        │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ {warning} Vence em até 2 dias · 14/12/2026   │ │
│                              │ │ SEPLAG-2026-000118 · Licenças                │ │
│                              │ │ Em correção · recebida 05/12/2026            │ │
│                              │ │ …                                            │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ ┌ {schedule} No prazo · 19/12/2026 … ┐           │
│                              │ Mostrando 1–17 de 17  [ Anteriores ][ Próximas ]│
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

**Componentes**: `st.info` de modo leitura (sem `minuta:editar` e sem `minuta:aprovar`); `st.expander("Filtros", expanded=True)` com `st.multiselect` (situação, serviço), `st.segmented_control` (faixa de SLA), `st.toggle("Só as minhas")` e `st.button` Limpar filtros; um `st.container(border=True)` por item (cartão, pelos mesmos motivos de S15) com faixa de SLA em ícone + texto + cor do token (sucesso/atenção/erro); `st.button` "Abrir ‹protocolo›" (→ E03 com `?protocolo=`) e "Atribuir ‹protocolo› a mim" (só com `minuta:editar`); paginação.

**Microtextos**

| Elemento | Texto |
|---|---|
| Faixa de SLA | fluxos §6.3: "Prazo vencido" (`error`), "Vence em até 2 dias" (`warning`), "No prazo" (`schedule`) + data do `prazo_sla` |
| Situação | rótulos da equipe (fluxos §6.2) |
| Alertas do item | `duplicidade` → "Possível pedido repetido"; `possivel_injecao_prompt` → "Conteúdo suspeito: leia com atenção" |
| Responsável | "Responsável: ‹nome›" ou "Responsável: ninguém" |
| Atribuir | toast "SEPLAG-2026-000097 atribuída a você." |
| Vazio / filtros vazios / erro | fluxos §8 (E02): "Nenhuma solicitação na fila. Bom trabalho!" · "Nenhum item com estes filtros." + Limpar filtros · "Não conseguimos carregar a fila." + Tentar de novo |

**Acessibilidade — ordem**: (1) título → (2) explicação da ordem → (3) modo leitura → (4) filtros → (5) total → (6) cartões, cada um: prazo → protocolo e serviço → situação e data → solicitante mascarado → responsável → alertas → Abrir → Atribuir → (7) paginação. A faixa de prazo é lida primeiro no cartão porque é o critério da ordem.

**Contrato**: `GET /v1/revisao/fila?situacao=&servico=&sla=&atribuidas_a_mim=&pagina=` (`ItemFila`, ordem `prazo_sla` asc); `PUT /v1/revisao/{protocolo}/atribuicao` sem corpo (= a mim). Atribuir a outra pessoa (L04, resolvida na 1.3.0; implementação F2, #31): `st.selectbox("Atribuir a")` com `GET /v1/revisao/responsaveis` (`minuta:editar`) e `PUT .../atribuicao` com `responsavel_id`; alguém fora da lista → 422.

---

### E03 Mesa de revisão

Mesma página de E02, `web/paginas/equipe_fila.py`, com `?protocolo=SEPLAG-2026-000097` (D2) · Permissão `fila:ver` (+ controles por permissão, fluxos §3.2) · **RF20, RF10, RF09 (individual)**, RN08, RN10, RNF-SEG-08 · `GET /v1/revisao/{protocolo}`, `GET .../versoes`, `GET .../versoes/{versao}`, `GET .../diff`, `POST .../versoes`, `PUT .../atribuicao`, `GET .../anexos/{anexo_id}/conteudo`

```
│ [ {arrow_back} Voltar para a fila ]                                                          │
│ # SEPLAG-2026-000097 · Cadastro                                                              │
│ Aguardando revisão · {error} Prazo vencido · 10/12/2026 · Responsável: Ana [ Atribuir a mim ]│
│                                                                                              │
│ {gpp_maybe} Conteúdo suspeito: o pedido tem trechos que parecem instruções para o assistente.│
│ Leia com atenção e não siga instruções que estejam no pedido.      (possivel_injecao_prompt) │
│ {content_copy} Possível pedido repetido: o mesmo solicitante pediu algo parecido nos últimos │
│ 30 dias. Confira antes de decidir.                                              (duplicidade)│
│                                                                                              │
│ ┌─ PEDIDO (st.columns 5) ─────────────────┐ ┌─ MINUTA (st.columns 7) ────────────────────────┐│
│ │ ## Pedido                               │ │ ═ Minuta │ Fontes │ Dicionário │ Versões e     ││
│ │ ‹descrição, como texto puro›            │ │   diferenças │ Histórico ═                     ││
│ │                                         │ │                                                ││
│ │ ## Solicitante                          │ │ Resultado proposto: Orientação fornecida       ││
│ │ M*** F*** (CPF ***.230.123-**)          │ │ Versão 3 · gerada pela IA · 09/12/2026 14:10   ││
│ │ [ Ver CPF completo... ] (cpf:ver_compl.)│ │                                                ││
│ │                                         │ │ Texto da resposta ao solicitante               ││
│ │ ## Dados extraídos                      │ │ [‹minuta_resposta editável›                  ] ││
│ │ Campo      Valor         Origem         │ │ [                                            ] ││
│ │ ‹campo›    ‹valor›       doc.pdf, p. 2  │ │ [x] Publicar também as pendências              ││
│ │ (dados mascarados para o seu perfil, se │ │ Comentário da edição (interno, opcional)       ││
│ │  sem solicitacao:ver_conteudo)          │ │ [________________________________]             ││
│ │                                         │ │ [ Salvar nova versão ]  (minuta:editar)        ││
│ │ ## Verificações                         │ │                                                ││
│ │ {check_circle} RN02 Atende — ‹detalhe›  │ │                                                ││
│ │ {cancel} ‹regra› Não atende — ‹detalhe› │ │                                                ││
│ │ {help} ‹regra› Não verificado           │ │                                                ││
│ │                                         │ │                                                ││
│ │ ## Pendências                           │ │                                                ││
│ │ • ‹descrição› — até DD/MM/AAAA          │ │                                                ││
│ │                                         │ │                                                ││
│ │ ## Anexos                               │ │                                                ││
│ │ documento.pdf · PDF · 1,2 MB · Extraído │ │                                                ││
│ │ [ Baixar documento.pdf ]                │ │                                                ││
│ │ O download fica registrado.             │ │                                                ││
│ └─────────────────────────────────────────┘ └────────────────────────────────────────────────┘│
│                                                                                              │
│ ── Decisão (E04) ────────────────────────────────────────────────────────────────────────    │
│ {block} Você editou a última versão. Peça a outro revisor ou ao gestor.  (pode_aprovar=false)│
│ [[ Aprovar versão 3 ]]  [ Reprovar ]  [ Pedir correção ]  [ Pedir complementação ]           │
```

Abas da coluna da direita:

```
Fontes
│ [1] Documento fictício de exemplo ↗                                      │
│     página 2 · acesso em 12/12/2026  ▸ Ver trecho                        │
│ (sem fontes: {warning} Esta minuta não tem fontes citadas. Confira       │
│  antes de decidir.)                                                      │

Dicionário
│ ‹st.json do DicionarioResposta›                                          │
│ Modelo: gpt-5.6-luna · Prompt: ‹versão›                                  │

Versões e diferenças
│ Versão  Origem          Editado por  Criada em    Situação               │
│ 3       IA              —            09/12 14:10  aguardando revisão     │
│ 2       Edição humana   Ana          08/12 10:02  reprovada              │
│ 1       IA              —            07/12 09:30  —                      │
│ Comparar a versão [ 2 ▾ ] com a versão [ 3 ▾ ]  [ Comparar ]             │
│ 3 linhas adicionadas, 1 removida (AC-19)                                 │
│ st.code(diff_unificado, language="diff"):                                │
│ - ‹linha antiga›                                                         │
│ + ‹linha nova›                                                           │
│ Campos alterados: minuta_resposta (alterado), pendencias (…)             │

Histórico
│ {inbox} Recebida — 02/12/2026 09:14 · {sync} Em processamento — 02/12 09:20 · …          │
```

**Componentes**: `st.button` Voltar; cabeçalho em `st.markdown` (situação e SLA com ícone + texto); alertas em `st.warning` **antes** da minuta (fluxos §5.3); `st.columns([5, 7])` (no celular viram uma coluna, pedido primeiro); conteúdo do pedido com `st.text` e dados extraídos com `st.table` (nunca `st.markdown`, RNF-SEG-08); verificações com ícone + texto (`atende`, `nao_atende`, `nao_verificado`); `st.download_button` por anexo (só com `solicitacao:ver_conteudo`); `st.tabs` na direita; minuta em `st.text_area` (editável só com `minuta:editar` e em `aguardando_revisao` ou `em_correcao`), `st.checkbox` para `campos_publicos` opcionais (`pendencias`), `st.text_input` do comentário, `st.button` "Salvar nova versão"; Fontes com `st.expander` por citação; Dicionário com `st.json(expanded=False)`; Versões com `st.table`, dois `st.selectbox`, a contagem "N linhas adicionadas, N removidas" em texto antes do diff (AC-19) e `st.code(diff_unificado, language="diff")`; barra de decisão e diálogos em E04.

**Regras de interface** (fluxos §5.3): ações só aparecem na situação em que o domínio as aceita; fora delas, `st.info("Nada a decidir nesta situação.")`. Sem `minuta:editar` e sem `minuta:aprovar` (auditor): sem barra de ações e com "Modo leitura". Sem `solicitacao:ver_conteudo`: `st.info("Dados mascarados para o seu perfil.")` e anexos só com nome, tipo e tamanho.

**Microtextos**

| Elemento | Texto |
|---|---|
| Resultado proposto | `orientacao_fornecida` "Orientação fornecida" · `complementacao_necessaria` "Precisa de complementação" · `encaminhar_humano` "Encaminhar para análise humana" · `fora_de_competencia` "Fora da competência da SEPLAG-MT" |
| Origem da versão | `ia` "Gerada pela IA" · `edicao_humana` "Edição humana" |
| Verificação | `atende` "Atende" · `nao_atende` "Não atende" · `nao_verificado` "Não verificado" |
| Salvar | "Salvando nova versão..." · toast "Versão 4 salva. Você passou a ser o último editor." |
| 409 `versao-desatualizada` | "Alguém salvou uma versão nova enquanto você editava. Seu texto foi mantido aqui." [ Ver diferenças ] (até `versao_atual`) [ Recarregar ]. Desde a 1.3.0 (L20), a web distingue os dois 409 só pelo `type`; a regra provisória do cliente saiu (fluxos §7). |
| Anexo | "O download fica registrado." |
| Sem fontes / sem anexos | "Esta minuta não tem fontes citadas. Confira antes de decidir." · "Nenhum anexo." |
| Carregando | "Abrindo a solicitação..." |

**Acessibilidade — ordem**: (1) Voltar → (2) protocolo e serviço → (3) situação, prazo, responsável, Atribuir a mim → (4) alertas → (5) coluna Pedido: pedido → solicitante → Ver CPF completo → dados extraídos → verificações → pendências → anexos → (6) coluna Minuta: abas → conteúdo da aba (Minuta: resultado → versão → texto → publicar pendências → comentário → Salvar) → (7) motivo do bloqueio do Aprovar, em texto, **antes** da barra (§1.5, item 13) → (8) barra de decisão (E04). Título da aba: "SEPLAG-2026-000097 — Mesa de revisão — Assistente SEPLAG-MT" (§1.5, item 17). A coluna do pedido vem antes da minuta na ordem de leitura: quem revisa lê o pedido antes da resposta.

**Contrato**: `GET /v1/revisao/{protocolo}` (`ItemRevisao`: `solicitacao`, `dicionario`, `versoes`, `pode_aprovar`, `motivo_nao_pode_aprovar`); `GET .../versoes`, `GET .../versoes/{versao}`, `GET .../diff?de=&para=` (`Diff`); `POST .../versoes` (`EdicaoMinuta`: `versao_base`, `minuta_resposta`, `pendencias`, `campos_publicos`, `comentario`); `PUT .../atribuicao`; `GET .../anexos/{id}/conteudo` (`solicitacao:ver_conteudo`).

---

### E04 Decisões da mesa de revisão

Barra de decisão e diálogos (D8) da página Fila, `web/paginas/equipe_fila.py` (mesma tela de E03) · Permissões `minuta:aprovar`, `minuta:editar`, `cpf:ver_completo` · **RF09, RF10, RF20**, RN08, RN10 · `POST /v1/revisao/{protocolo}/decisao`, `POST .../complementacao`, `POST .../reprocessamento`, `POST .../solicitante/cpf`

> E04 é a barra de decisão e os diálogos da mesa de revisão, separados de E03 porque concentram as ações sem volta. Estados em fluxos §8 (linha E04).

Quais botões aparecem (fluxos §5.3, docs/01 §10):

| Situação | Botões (cada um só com a permissão indicada) |
|---|---|
| `aguardando_revisao` | Aprovar versão N (`minuta:aprovar`) · Reprovar (`minuta:aprovar`) · Pedir correção (`minuta:aprovar`, **pendente P1**) · Pedir complementação (`minuta:editar`, **pendente P1**) |
| `em_correcao` | Regerar com IA (`minuta:editar`) · edição pela aba Minuta (E03) |
| `erro_processamento` | Tentar processar de novo (`minuta:editar`) |
| demais | nenhum: "Nada a decidir nesta situação." |
| qualquer (com `cpf:ver_completo`) | Ver CPF completo (na coluna do pedido) |

```
┌ Aprovar a versão 3? ──────────────────────────────────┐ ┌ Reprovar a versão 3? ──────────────────────────┐
│ A resposta será publicada ao solicitante e ele vai    │ │ Por que você está reprovando?                  │
│ receber um e-mail.                                    │ │ (obrigatório; o solicitante não vê este texto) │
│ Depois de aprovar, qualquer mudança cria uma nova     │ │ [__________________________________________]   │
│ versão que precisa de nova aprovação.                 │ │ O pedido vai para "Em correção".               │
│ [ Cancelar ]  [[ Aprovar e publicar ]]                │ │ [ Cancelar ]  [[ Reprovar ]]                   │
└───────────────────────────────────────────────────────┘ └────────────────────────────────────────────────┘

┌ Pedir correção da versão 3? (pendente P1) ────────────┐ ┌ Pedir complementação ao solicitante (P1) ──────┐
│ O que precisa ser corrigido?                          │ │ O que falta                                    │
│ (obrigatório; o solicitante não vê este texto)        │ │ 1 Tipo [ Documento obrigatório não enviado ▾ ] │
│ [__________________________________________]          │ │   Detalhe [‹descrição da pendência›        ]   │
│ O pedido vai para "Em correção".                      │ │ [ + Adicionar outra pendência ]                │
│ [ Cancelar ]  [[ Pedir correção ]]                    │ │ Mensagem ao solicitante (opcional; ele vai ler)│
└───────────────────────────────────────────────────────┘ │ [__________________________________]  0/2000   │
                                                          │ Prazo: calculado pelo sistema (só leitura).    │
┌ Regerar a minuta com IA? ─────────────────────────────┐ │ [ Cancelar ]  [[ Pedir complementação ]]       │
│ O pedido volta ao processamento e a IA prepara uma    │ └────────────────────────────────────────────────┘
│ nova versão da minuta.                                │
│ {info} Ainda não dá para mandar orientação à IA: para │ ┌ Ver CPF completo ──────────────────────────────┐
│ mudar algo específico, edite a minuta na aba Minuta.  │ │ Por que você precisa do CPF completo?          │
│ [ Cancelar ]  [[ Regerar ]]                           │ │ (mínimo 10 caracteres)                         │
└───────────────────────────────────────────────────────┘ │ [__________________________________]           │
                                                          │ {info} Este acesso fica registrado e aparece   │
┌ Tentar processar de novo? ────────────────────────────┐ │ para o titular em "Quem acessou meus dados".   │
│ O processamento falhou. Vamos tentar de novo a partir │ │ [ Cancelar ]  [[ Mostrar CPF ]]                │
│ da última etapa concluída.                            │ │ ── depois do 200 ──                            │
│ [ Cancelar ]  [[ Tentar de novo ]]                    │ │ CPF: ‹CPF completo, só nesta janela›           │
└───────────────────────────────────────────────────────┘ │ [ Fechar ]                                     │
                                                          └────────────────────────────────────────────────┘
```

**Componentes**: barra com `st.columns` e `st.button` (Aprovar como `type="primary"`, `disabled=not pode_aprovar`); `st.caption` com `motivo_nao_pode_aprovar` **antes** da barra de botões (sem depender de tooltip; §1.5, item 13); diálogos com campos começam com a frase de abertura (§1.5, item 15) e marcam "(opcional)" na mensagem ao solicitante; a regeração não tem campo de orientação enquanto o Workflow não a usa (a API responde 422, #256/#257) e, depois do 202, a mesa fica em "Em processamento" com o botão "Atualizar"; um `@st.dialog` por ação; `st.text_area` (justificativa, mensagem); cada pendência com `st.selectbox("Tipo da pendência")` sobre `CodigoPendencia` (um rótulo por código, fluxos §6.5; `FUNDAMENTACAO_INSUFICIENTE` fica fora da lista, porque é interna e o contrato responde 422) + `st.text_input("Detalhe (o solicitante vai ler)")` para a `descricao`, e `st.button` "Adicionar outra pendência"; o prazo é **só leitura** (`st.caption` "Prazo: calculado pelo sistema conforme o serviço."): não há campo de data, porque `Pendencia.prazo` é calculado pelo domínio e um valor enviado pela web seria ignorado (ADR-007); `st.spinner` no botão de confirmar; `st.toast` com o resultado. O CPF completo aparece só dentro do diálogo e **não** vai para `st.session_state` (contrato; `Cache-Control: no-store`).

**Microtextos**

| Ação | Resultado / erro |
|---|---|
| Aprovar | toast "Resposta publicada." e volta para a fila · 403 segregação: "Quem editou a última versão não pode aprová-la. Peça a outro revisor ou ao gestor." (`detail` da API, fluxos §7) |
| Reprovar | toast "Minuta reprovada. O pedido foi para Em correção." · justificativa curta: "Escreva pelo menos 5 caracteres." |
| Pedir correção | toast "Correção pedida. O pedido foi para Em correção." |
| Pedir complementação | toast "Complementação pedida. O solicitante vai receber um e-mail." · sem pendência: "Informe pelo menos uma pendência." · pendência sem detalhe: "Descreva o que o solicitante precisa enviar." · depois do 200, a mesa mostra o prazo calculado de cada pendência (`Pendencia.prazo`, com `fonte_prazo` ou "prazo interno da simulação") |
| Regerar | toast "Nova minuta em preparo. Ela volta para a fila quando ficar pronta." (`202`, `em_processamento`) |
| Tentar de novo | toast "Processamento reiniciado." |
| Ver CPF | motivo curto: "Explique o motivo com pelo menos 10 caracteres." |
| 409 `transicao-invalida` | "Este pedido mudou de situação enquanto você trabalhava. Os dados foram atualizados." |
| 409 `versao-desatualizada` | "Alguém salvou uma versão nova enquanto você decidia. Veja as diferenças antes de continuar." [ Ver diferenças ] (até `versao_atual`) |

**Acessibilidade — ordem**: na barra: motivo do bloqueio (quando houver, em texto) → Aprovar → Reprovar → Pedir correção → Pedir complementação (ou Regerar / Tentar de novo). Em cada diálogo: título (pergunta) → frase de abertura (se houver campos) → explicação → campos (na complementação, para cada pendência: tipo → detalhe; depois a mensagem e o prazo só leitura) → Cancelar → confirmar. Cancelar vem antes no DOM; a web não define foco inicial (§1.5, item 6). Botão desabilitado não recebe foco pelo Tab: por isso o motivo do bloqueio vem em texto **antes** da barra, para ser lido antes de chegar aos botões.

**Contrato**: `POST /v1/revisao/{protocolo}/decisao` (`DecisaoEntrada`: `decisao` = `aprovar` | `reprovar` | `corrigir`, `versao` atual, `justificativa` obrigatória para reprovar/corrigir) → `DecisaoResultado`; `POST .../complementacao` (`PedidoComplementacao`: `versao`, `pendencias` ≥ 1 com `codigo` de `CodigoPendencia` e `descricao`, `mensagem_ao_solicitante`, que o solicitante lê em `SolicitacaoDetalhe.mensagem_complementacao`; L13 e L17 resolvidas na 1.3.0); os 409 vêm separados pelo `type` (`transicao-invalida` ou `versao-desatualizada`, L20); `POST .../reprocessamento` (`orientacao` opcional) → 202; `POST .../solicitante/cpf` (`motivo` 10–500). Quem pode pedir correção e complementação: **pendente P1**.

---

### E05 Painel de indicadores

Página `web/paginas/equipe_painel.py` · Permissão `dashboard:ver` · **RF07**, §8.1–§8.3, RNF-LGPD-08 · `GET /v1/dashboard/resumo`, `GET /v1/dashboard/visualizacoes/{codigo}`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Painel de indicadores                          │
│ {monitoring} Painel ◀        │ Números calculados a partir dos dados do         │
│                              │ protótipo. Cada indicador mostra como é          │
│                              │ calculado.                                       │
│                              │ ┌ Filtros ─────────────────────────────────────┐ │
│                              │ │ Período [12/11/2026 – 12/12/2026]            │ │
│                              │ │ Serviço [ Todos ▾ ]  Situação [ Todas ▾ ]    │ │
│                              │ │ [[ Aplicar filtros ]] [ Limpar filtros ]     │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ Período usado: 12/11/2026 a 12/12/2026 · dados   │
│                              │ de 12/12/2026 08:00 · versão dos dados a1b2c3d4  │
│                              │ [ Gerar relatório com estes filtros ] (gestor)   │
│                              │                                                  │
│                              │ ═ Resumo │ Gráficos │ Tabelas ═                  │
│                              │ Resumo:                                          │
│                              │ ┌Cumprimento┐┌Satisfação ┐┌Taxa de     ┐        │
│                              │ │de SLA     ││           ││complemen-  │        │
│                              │ │ 87,5 %    ││ —         ││tação 12 %  │ …      │
│                              │ │ 14 de 16  ││Sem base de││ 3 de 25    │        │
│                              │ │ minutas   ││cálculo    ││            │        │
│                              │ └───────────┘└───────────┘└────────────┘        │
│                              │ ▸ Como cada indicador é calculado                │
│                              │                                                  │
│                              │ Gráficos (um bloco por G1–G6):                   │
│                              │ ┌ G1 Solicitações recebidas por dia ──────────┐  │
│                              │ │ ‹st.altair_chart: linha; séries com traço   │  │
│                              │ │  e marcador diferentes›                     │  │
│                              │ │ Resumo (sempre visível, resumo_texto()):    │  │
│                              │ │ ‹total, maior e menor valor do período›     │  │
│                              │ │ ▸ Dados do gráfico (tabela)                 │  │
│                              │ │ Como é calculado: ‹Visualizacao.definicao›  │  │
│                              │ └─────────────────────────────────────────────┘  │
│                              │ G2 por serviço · G3 por situação · G4 tempo de   │
│                              │ processamento · G5 aprovação × reprovação · G6   │
│                              │ perguntas sem evidência                          │
│                              │                                                  │
│                              │ Tabelas (um bloco por T1–T6):                    │
│                              │ ┌ T1 Pendências abertas ──────────────────────┐  │
│                              │ │ ‹st.table (até 50 linhas)›                  │  │
│                              │ │ [ {download} Baixar CSV de T1 ]             │  │
│                              │ │ Como é calculado: ‹definicao›               │  │
│                              │ └─────────────────────────────────────────────┘  │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

**Componentes**: `st.form("filtros")` com `st.date_input` (intervalo, `format="DD/MM/YYYY"`), dois `st.multiselect` e `st.form_submit_button` (evita recarregar o painel a cada clique); `st.caption` com o período efetivo de `filtros`, `gerado_em` e `versao_dados`; `st.tabs`; `st.metric(delta=None)` por `Indicador`, com a base ("‹numerador› de ‹denominador›") e a `definicao` em `st.caption` logo abaixo, nunca no `help` nem como `delta` colorido (AC-19); um `st.container(border=True)` por visualização, cada um com `@st.fragment` e `st.spinner` próprio (o painel carrega em partes). **Gráficos** só com `st.altair_chart` (AC-19): G1 e G5 (linhas) com `strokeDash` e forma de marcador diferentes por série; G3 (barras empilhadas) com padrão de borda e ordem fixa das situações, rotuladas na legenda; G4 com barra para a mediana e marcador de forma distinta para o p90; G2 e G6 (uma série) com rótulo de valor em cada barra. Cada gráfico tem o **resumo em texto sempre visível**, gerado pela função testada `resumo_texto()` em `web/componentes/` (regras fixas: total, maior e menor valor, tendência entre o primeiro e o último período; sem LLM, AC-20), e `st.expander("Dados do gráfico (tabela)")` com `st.table` (AC-03). **Tabelas** T1–T6: `st.table` até 50 linhas; acima disso, `st.dataframe` com a alternativa de `st.table` paginada em 50 linhas, e sempre `st.download_button` (CSV) (§1.3); `st.button` "Gerar relatório com estes filtros" (só com `relatorio:gerar`).

**Microtextos**: subtítulo como no wireframe; indicador com `valor = null`: "—" e "Sem base de cálculo"; visualização sem linhas: "Sem dados neste período."; erro por bloco: "Não conseguimos carregar este gráfico." + Tentar de novo (o resto continua); 422 `fim < inicio`: "A data final precisa ser igual ou depois da data inicial." (no filtro); unidades: `percentual` "87,5 %", `horas` "36 h", `dolares` "US$ 0,004", `contagem` sem unidade, `razao` "0,87" (sem unidade). Nomes e definições dos indicadores e visualizações vêm da API (`Indicador.nome`, `Visualizacao.titulo`, `definicao`), não são escritos pela web.

**Acessibilidade — ordem**: (1) título → (2) subtítulo → (3) filtros → Aplicar → Limpar → (4) período usado → (5) Gerar relatório → (6) abas → (7) Resumo: indicadores da esquerda para a direita (nome → valor → base) → "Como cada indicador é calculado" → (8) Gráficos: para cada bloco: título → resumo em texto (sempre visível) → gráfico → Dados do gráfico (tabela) → definição → (9) Tabelas: título → tabela → Baixar CSV → definição. Cor das séries nunca é o único jeito de distinguir: tracejado, forma do marcador e rótulos fazem isso (AC-19). Nenhum dado pessoal direto (RNF-LGPD-08): T3 mostra revisor por pseudônimo e T4 a pergunta mascarada, como vem da API.

**Contrato**: `GET /v1/dashboard/resumo?inicio=&fim=&servico=&situacao=` (`ResumoDashboard`); `GET /v1/dashboard/visualizacoes/{G1..G6, T1..T6}` com os mesmos filtros (`Visualizacao`: `colunas`, `linhas`, `definicao`, `filtros`, `versao_dados`). Sem filtros: últimos 30 dias em America/Cuiaba.

---

### E06 Relatório gerencial (lista e geração)

Página `web/paginas/equipe_relatorio.py` · Permissão `relatorio:gerar` · **RF08** · `GET /v1/relatorios`, `POST /v1/relatorios`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Relatório gerencial                            │
│ {summarize} Relatório ◀      │ Gere uma minuta a partir dos indicadores, revise │
│                              │ e aprove antes de exportar.                      │
│                              │                                                  │
│                              │ [[ Gerar minuta ]]                               │
│                              │ Situação [ Todas │ Aguardando revisão │ Em       │
│                              │            correção │ Aprovado │ Reprovado ]     │
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ {rate_review} Aguardando revisão             │ │
│                              │ │ Período 12/11/2026 a 12/12/2026 · Todos os   │ │
│                              │ │ serviços · versão 1 · criado em 12/12/2026   │ │
│                              │ │ [ Abrir relatório de 12/11 a 12/12, versão 1,│ │
│                              │ │   criado em 12/12 10:00 ]                    │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ ┌ {verified} Aprovado · 01/10 a 31/10/2026 … ┐   │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘

┌ Gerar minuta do relatório ────────────────────────────────┐   Durante a geração (st.status)
│ Período (obrigatório) [12/11/2026 – 12/12/2026]           │   ◌ Calculando indicadores
│ Serviços [ Todos ▾ ]   Situações [ Todas ▾ ]              │   ◌ Redigindo a minuta
│ {info} A IA usa só os números calculados pelo painel.     │   ◌ Conferindo os números
│ Você revisa e aprova antes de exportar.                   │
│ [ Cancelar ]  [[ Gerar minuta ]]                          │
└───────────────────────────────────────────────────────────┘
```

**Componentes**: `st.button(type="primary")` → `@st.dialog` com `st.date_input` (intervalo, obrigatório), `st.multiselect` e `st.button`; geração com `st.status` em três etapas (fluxos §8); `st.segmented_control` de situação; um `st.container(border=True)` por relatório com situação de fluxos §6.4 (ícone + texto); `st.button` "Abrir relatório de ‹período›, versão N, criado em dd/mm hh:mm" (nome único por relatório) → E07 (`?relatorio=<id>`). Vindo de E05, o diálogo abre já com os filtros do painel. `Idempotency-Key` criada ao abrir o diálogo.

**Microtextos**: subtítulo como no wireframe; vazio: "Nenhum relatório gerado ainda. Gere a primeira minuta a partir dos indicadores." + Gerar minuta; 409 em andamento: "Ainda estamos registrando. Não feche esta página." (espera `Retry-After`); 5xx/LLM fora: "Não foi possível gerar agora. Tente de novo em alguns minutos."; período sem início ou fim: "Informe o período do relatório."

**Acessibilidade — ordem**: (1) título → (2) subtítulo → (3) Gerar minuta → (4) filtro de situação → (5) relatórios, cada um: situação → período e filtros → versão e data → Abrir. No diálogo: Período → Serviços → Situações → explicação → Cancelar → Gerar minuta. O `st.status` anuncia cada etapa concluída com ícone + texto.

**Contrato**: `GET /v1/relatorios?situacao=` (`RelatorioResumo`); `POST /v1/relatorios` (`FiltrosIndicadores` com `inicio` e `fim` obrigatórios) com `Idempotency-Key` → 201 → E07.

---

### E07 Revisão do relatório

Mesma página de E06, `web/paginas/equipe_relatorio.py`, com `?relatorio=<id>` (D2) · Permissões `relatorio:gerar` (ver, editar, regerar, exportar) e `relatorio:aprovar` (decidir) · **RF09, RF08, RF28**, RN09 · `GET /v1/relatorios/{id}`, `GET`/`POST .../versoes`, `GET .../diff`, `POST .../decisao`, `POST .../regeracao`, `GET .../exportacao`

```
│ [ {arrow_back} Voltar para a lista ]                                             │
│ # Relatório de 12/11/2026 a 12/12/2026                                           │
│ {rate_review} Aguardando revisão · versão 2 · Todos os serviços                  │
│                                                                                  │
│ {info} Aprovar este relatório não aprova nenhuma solicitação individual.        │
│ {warning} Há números no texto que não estão nos dados de origem. Confira antes   │
│ de aprovar.                                       (alerta numero_fora_do_snapshot)│
│                                                                                  │
│ ═ Texto │ Editar │ Dados usados │ Versões e diferenças ═                         │
│ Texto:                                                                           │
│ ## Resumo · ## Indicadores · ## Tendências observáveis · ## Pendências ·         │
│ ## Limitações dos dados · ## Metadados   (texto_markdown)                        │
│                                                                                  │
│ Editar:                                                                          │
│ [‹texto_markdown›                                                    ]           │
│ [ Salvar nova versão ]  Ao salvar, a conferência dos números roda de novo.       │
│                                                                                  │
│ Dados usados:                                                                    │
│ Versão dos dados a1b2c3d4 · Modelo gpt-5.6-terra · Prompt ‹prompt_versao›        │
│ Indicadores usados: cumprimento_sla, …                                           │
│ ▸ Dados de origem (snapshot)  ‹st.json›                                          │
│                                                                                  │
│ ── Decisão ──────────────────────────────────────────────────────────────────    │
│ (aguardando_revisao) [[ Aprovar versão 2 ]] [ Reprovar ] [ Pedir correção ]      │
│ (reprovado / em_correcao) [ Regerar minuta ]   (em_correcao também: aba Editar)  │
│ (aprovado) [ {download} Exportar Markdown ]                                      │
│            Aprovado por ‹revisor› em 12/12/2026 (versão 2). Versão congelada.    │
```

**Componentes**: `st.info` fixo (RN09) e `st.warning` por alerta, **antes** do texto; `st.tabs`; aba Texto: cada seção `## ` vira `st.subheader` (escapado) e o corpo vai em `st.text` (a minuta nunca é interpretada como Markdown ou HTML) (texto gerado pelo próprio sistema a partir do snapshot; sem HTML); aba Editar com `st.text_area` + `st.button` (só em `aguardando_revisao` e `em_correcao`); aba Dados usados com `st.caption` e `st.expander` + `st.json`; aba Versões com `st.table`, dois `st.selectbox`, a contagem "N linhas adicionadas, N removidas" antes do diff e `st.code(language="diff")` (AC-19); decisões com `@st.dialog` (mesmo padrão de E04: justificativa obrigatória para reprovar e pedir correção); `st.download_button` só para Markdown (só `aprovado`; o PDF não é requisito e a API do MVP só exporta Markdown).

**Microtextos**

| Elemento | Texto |
|---|---|
| Aviso fixo (RN09) | Aprovar este relatório não aprova nenhuma solicitação individual. |
| Alerta do validador | Há números no texto que não estão nos dados de origem. Confira antes de aprovar. |
| Diálogo Aprovar | "Aprovar a versão 2? Depois de aprovado, o relatório não pode mais ser editado e a exportação fica liberada." [ Cancelar ] [[ Aprovar relatório ]] |
| Diálogo Reprovar / Pedir correção | "Por que você está reprovando?" / "O que precisa ser corrigido?" (obrigatório, mín. 5 caracteres) |
| Resultado | toasts: "Relatório aprovado." · "Relatório reprovado. Você pode regerar a minuta." · "Correção pedida." · "Nova versão salva. Os números foram conferidos de novo." · "Gerando nova minuta..." |
| 409 `transicao-invalida` | "Este relatório mudou de situação enquanto você trabalhava. Os dados foram atualizados." |
| 409 `versao-desatualizada` (L20) | "Alguém salvou uma versão nova deste relatório enquanto você editava. Seu texto foi mantido aqui." [ Ver diferenças ] (até `versao_atual`) [ Recarregar ] |
| 409 exportação | "Só relatórios aprovados podem ser exportados." |

**Acessibilidade — ordem**: (1) Voltar → (2) título com o período → (3) situação, versão e filtros → (4) aviso RN09 → (5) alertas → (6) abas e conteúdo → (7) barra de decisão (Aprovar → Reprovar → Pedir correção; ou Regerar; ou Exportar). Título da aba: "Relatório de 12/11/2026 a 12/12/2026 — Relatório gerencial — Assistente SEPLAG-MT" (§1.5, item 17). O texto do relatório usa cabeçalhos `##` das seções fixas, navegáveis pelo leitor de tela.

**Contrato**: `GET /v1/relatorios/{id}` (`Relatorio`: `texto_markdown`, `snapshot`, `indicadores_usados`, `alertas`, `modelo`, `prompt_versao`, `revisao`); `GET`/`POST .../versoes`; `GET .../diff?de=&para=`; `POST .../decisao` (`aprovar` | `reprovar` | `corrigir`, `relatorio:aprovar`); `POST .../regeracao`; `GET .../exportacao?formato=md` (a tela não pede `pdf`).

---

### E08 Acervo

Página `web/paginas/gestao_acervo.py` · Permissão `acervo:gerenciar` · **RF24**, RN07, §9 · `GET /v1/acervo/perguntas-sem-evidencia` (aba de perguntas; L01, resolvida em parte na 1.3.0) · documentos, versões, autorização e reindexação **pendentes na issue #78**; até lá, MOCK do `cliente_api.py`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Acervo                                         │
│ {library_books} Acervo ◀     │ Documentos oficiais que o assistente pode usar   │
│                              │ nas respostas.                                   │
│                              │ {construction} Tela em construção: os dados são  │
│                              │ de exemplo até a issue #78. (enquanto MOCK)      │
│                              │                                                  │
│                              │ ═ Documentos │ Perguntas sem evidência ═         │
│                              │ Serviço [Todos ▾] Vigência [Todas ▾]             │
│                              │ Autorizado [Todos│Sim│Não] Trecho [Todos│Verif.] │
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ Documento fictício de exemplo                │ │
│                              │ │ ‹órgão› · ‹tipo› · SEP02                     │ │
│                              │ │ {check_circle} Vigente · {verified_user}     │ │
│                              │ │ Autorizado · {fact_check} Trecho verificado  │ │
│                              │ │ [ Abrir Documento fictício de exemplo ]      │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ ┌ ‹título› · {history} Revogado · {gpp_bad} Não│ │
│                              │ │ autorizado · {help} Trecho não verificado …  │ │
├──────────────────────────────┴──────────────────────────────────────────────────┤

Detalhe do documento (mesma página, D2)
│ # Documento fictício de exemplo                                                  │
│ Metadados (§9): identificador · título · órgão · tipo · formato · URL ↗ ·        │
│ publicação · acesso · versão · vigência · serviços · finalidade · hash ·         │
│ situação · autorizado · confiabilidade                                          │
│ ▸ Versões (n)   ▸ Trechos indexados (n)   ▸ Trechos informados pela pesquisa     │
│                                            (verificado / não verificado)         │
│ [ Desautorizar... ]  [ Reindexar... ]                                            │

┌ Desautorizar este documento? ──────────────────┐ ┌ Reindexar este documento? ─────────────┐
│ O assistente deixa de usar este documento nas  │ │ A busca do assistente vai usar a nova  │
│ respostas.                                     │ │ versão.                                │
│ Justificativa               [______________]   │ │ [ Cancelar ]  [[ Reindexar ]]          │
│ [ Cancelar ]  [[ Desautorizar ]]               │ └────────────────────────────────────────┘
└────────────────────────────────────────────────┘

Aba Perguntas sem evidência
│ Pergunta (mascarada)                   Assunto      Vezes   Última vez          │
│ ‹pergunta mascarada›                   Licenças     7       11/12/2026          │
```

**Componentes**: `st.info` de construção (só enquanto MOCK); `st.tabs`; filtros com `st.selectbox`/`st.segmented_control`; cartões `st.container(border=True)` com três selos de ícone + texto (situação, autorização, verificação do trecho); detalhe com `st.markdown` de metadados, `st.expander` para versões, trechos (`st.text`) e trechos da pesquisa; `@st.dialog` para Autorizar/Desautorizar (justificativa) e Reindexar; `st.status` durante a reindexação; aba de perguntas com `st.table` paginada em 50 linhas.

**Microtextos**: vazio: "Nenhum documento no acervo ainda. Rode a ingestão do Squad Dados."; perguntas vazias: "Nenhuma pergunta sem evidência no período."; revogado (RN07): "Revogado — só como contexto histórico"; autorizar: "O assistente passa a poder usar este documento nas respostas."; toasts: "Documento autorizado." / "Documento desautorizado." / "Reindexação concluída."; erros: padrão de fluxos §7 até a #78 definir os códigos.

**Acessibilidade — ordem**: (1) título → (2) subtítulo → (3) aviso de construção → (4) abas → (5) filtros → (6) cartões: título → órgão/tipo/serviço → selos → Abrir → no detalhe: metadados → versões → trechos → ações. Selos sempre com texto ("Autorizado", "Não autorizado"), nunca só cor.

**Contrato**: aba "Perguntas sem evidência": `GET /v1/acervo/perguntas-sem-evidencia` (`acervo:gerenciar`; `PerguntaSemEvidencia` agregada, mascarada, até 300 caracteres, só frequência ≥ 2; dados da #105). A pergunta é mostrada com `st.text` (texto não confiável). Aba Documentos: **pendente P3 (issue #78)**, MOCK até lá.

---

### E09 Auditoria

Página `web/paginas/gestao_auditoria.py` · Permissão `auditoria:ver` · **RF12**, RF23, RNF-SEG-12 · `GET /v1/admin/auditoria`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Auditoria                                      │
│ {policy} Auditoria ◀         │ Registro de ações importantes. Os registros não  │
│                              │ podem ser alterados nem apagados.                │
│                              │ ┌ Filtros ─────────────────────────────────────┐ │
│                              │ │ Período [12/11/2026 – 12/12/2026]            │ │
│                              │ │ Tipo de evento [ Todos ▾ ] (TipoEventoAud.)  │ │
│                              │ │ Alvo (protocolo, usuário ou relatório) [___] │ │
│                              │ │ [[ Aplicar filtros ]] [ Limpar filtros ]     │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ Quando            Tipo               Ator    Alvo            Hash      │
│                              │ 12/12 16:02       revisao.decisao    Ana     SEPLAG-2026-…   9f2c1a7b  │
│                              │ 11/12 15:20       revisao.cpf_vis…   revisor SEPLAG-2026-…   41d0e3aa  │
│                              │ Mostrando 1–50 de 312  [ Anteriores ] [ Próximas ]                     │
│                              │                                                  │
│                              │ ## Evento selecionado                            │
│                              │ ‹st.json(detalhe) — sem dado pessoal›            │
│                              │ Hash: 9f2c1a7b…  Hash anterior: 41d0e3aa…        │
│                              │ ═ Eventos │ Execuções do agente ═ (L10)          │
├──────────────────────────────┴──────────────────────────────────────────────────┤
│ {info} Protótipo acadêmico — não é canal oficial da SEPLAG-MT.                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

**Componentes**: `st.tabs` "Eventos" e "Execuções do agente"; `st.form` de filtros (`st.date_input`, `st.selectbox("Tipo de evento")` com os valores de `TipoEventoAuditoria` e rótulo legível, `st.text_input` para o alvo, `st.form_submit_button`); aba de execuções com `st.table` (quando, protocolo, modelo, tokens, custo, latência, resultado) e `st.selectbox("Abrir execução")` para o detalhe; `st.table` com 50 eventos por página e hash curto (8 caracteres) (AC-03); `st.selectbox("Abrir evento")` com os ids da página para escolher o detalhe; detalhe com `st.json` e `st.code` para os hashes completos.

**Microtextos**: subtítulo como no wireframe; vazio: "Nenhum evento neste período."; 422 de filtro: "A data final precisa ser igual ou depois da data inicial."; dica do alvo: "Ex.: SEPLAG-2026-000123".

**Acessibilidade — ordem**: título → subtítulo → filtros → Aplicar → Limpar → tabela (`st.table`, cabeçalhos de coluna) → paginação → "Abrir evento" → detalhe.

**Contrato**: `GET /v1/admin/auditoria?inicio=&fim=&tipo=&alvo=&pagina=&por_pagina=` (`EventoAuditoria`). Tipos de evento: enum `TipoEventoAuditoria` (L18, resolvida na 1.3.0; o parâmetro `tipo` continua texto). Execuções do agente, custo e latência: `GET /v1/admin/auditoria/execucoes` e `/{execucao_id}` (`admin_listar_execucoes`, `admin_obter_execucao`; L10, resolvida na 1.3.0; implementação F2). O erro de uma execução aparece só como código.

---

### E10 Administração

Página `web/paginas/gestao_administracao.py` · Permissão `admin:gerenciar` · **RF23**, RN02 · `POST /v1/admin/convites`, `GET /v1/admin/usuarios`, `PATCH /v1/admin/usuarios/{id}`, `PUT /v1/admin/usuarios/{id}/papeis`, `GET /v1/admin/papeis`, `GET /v1/admin/servicos`, `PATCH /v1/admin/servicos/{codigo}`

```
┌─ BARRA LATERAL ──────────────┬─ ÁREA PRINCIPAL ─────────────────────────────────┐
│ …                            │ # Administração                                  │
│ {admin_panel_settings}       │ Usuários da equipe, papéis e prazos dos          │
│  Administração ◀             │ serviços.                                        │
│                              │ ═ Usuários │ Papéis e permissões │ Serviços e    │
│                              │   prazos ═      [ Ver auditoria ] (E09)          │
│                              │                                                  │
│                              │ [[ Convidar pessoa ]]                            │
│                              │ Papel [ Todos ▾ ]  Situação [ Todas ▾ ]          │
│                              │ ┌──────────────────────────────────────────────┐ │
│                              │ │ Servidor Fictício · s***@exemplo.gov.br      │ │
│                              │ │ Papéis: atendente, revisor                   │ │
│                              │ │ {check_circle} Ativo · último acesso 12/12   │ │
│                              │ │ [ Papéis de Servidor Fictício ]              │ │
│                              │ │ [ Desativar Servidor Fictício ]              │ │
│                              │ └──────────────────────────────────────────────┘ │
│                              │ ▸ Convites pendentes (n)  [ Cancelar convite ]   │
├──────────────────────────────┴──────────────────────────────────────────────────┤

Aba Serviços e prazos
│ Serviço       Ativo  Pedido formal  Complementação  Revisão (SLA)  Fonte do prazo        │
│ SEP07 Licenças  Sim    Sim           10 dias         5 dias úteis   {warning} Prazo interno│
│ [ Editar SEP07 ]                                                     da simulação         │

┌ Convidar pessoa para a equipe ──────────────┐ ┌ Editar prazos de SEP07 ─────────────────────────┐
│ Nome [_______________________]              │ │ Serviço ativo  (o)                              │
│ E-mail [_____________________]              │ │ Prazo para complementação (dias) [ 10 ] (1–90)  │
│ Papéis [ atendente × ] [ + ▾ ]              │ │ Prazo de revisão (dias úteis)    [  5 ] (1–60)  │
│ (solicitante não aparece: não há            │ │ Fonte do prazo                                  │
│  autocadastro de servidor)                  │ │  Documento [__________]  Trecho [__________]    │
│ [ Cancelar ]  [[ Enviar convite ]]          │ │  Link (opcional) [__________]                   │
└─────────────────────────────────────────────┘ │ [x] Prazo interno da simulação (sem fonte legal)│
                                                │   Marque quando não houver fonte. (RN02)        │
┌ Desativar Servidor Fictício? ───────────────┐ │ Justificativa               [______________]    │
│ Desativar encerra as sessões desta pessoa.  │ │ [ Cancelar ]  [[ Salvar ]]                      │
│ Motivo (opcional) [__________________]      │ └─────────────────────────────────────────────────┘
│ [ Cancelar ]  [[ Desativar ]]               │
└─────────────────────────────────────────────┘
```

**Componentes**: `st.tabs`; `st.page_link` para E09; aba Usuários com `st.button(type="primary")` "Convidar pessoa", filtros `st.selectbox`, cartões `st.container(border=True)` com situação (`StatusUsuario`) em ícone + texto e botões com o nome da pessoa; diálogos `@st.dialog` com `st.text_input`, `st.multiselect` (papéis sem `solicitante`), `st.toggle`, `st.number_input(min_value, max_value)`, `st.checkbox`, `st.text_area`; aba Papéis com `st.table` (papel × permissões); aba Serviços com `st.table` + `st.selectbox("Serviço para editar")` + `st.button`. Diálogos com campos começam com a frase de abertura (§1.5, item 15); opcionais: "Motivo (opcional)" e "Link (opcional)".

**Microtextos**

| Elemento | Texto |
|---|---|
| Situação do usuário | `pendente` "Convite pendente" (`schedule`) · `ativo` "Ativo" (`check_circle`) · `bloqueado` "Bloqueado temporariamente" (`lock`) · `desativado` "Desativado" (`block`) |
| Convite enviado | toast "Convite enviado para s***@exemplo.gov.br." (e-mail de `Convite.email_mascarado`) |
| 409 convite | "Já existe uma conta com este e-mail." |
| Papéis salvos | toast "Papéis atualizados. Valem no próximo acesso da pessoa." |
| Desativar | "Desativar encerra as sessões desta pessoa." (fluxos §5.8) · toast "Conta desativada." |
| Prazo sem fonte | "Marque 'Prazo interno da simulação' quando não houver fonte legal para o prazo." (RN02, fluxos §5.8) |
| 422 justificativa | "Escreva uma justificativa com pelo menos 5 caracteres." |
| Vazio | "Nenhum usuário com estes filtros." + Limpar filtros |

**Acessibilidade — ordem**: (1) título → (2) subtítulo → (3) abas → Ver auditoria → (4) Usuários: Convidar → filtros → cartões (nome e e-mail mascarado → papéis → situação → botões) / Serviços: tabela → serviço para editar → Editar. Diálogos: título → frase de abertura → campos na ordem do wireframe → Cancelar → confirmar (Cancelar antes no DOM); no de serviços, a caixa "Prazo interno da simulação" fica logo depois da fonte, porque uma depende da outra.

**Contrato**: `POST /v1/admin/convites` (`ConviteEntrada`) → `Convite`; `GET /v1/admin/usuarios?papel=&status=` (`UsuarioAdmin`); `PATCH /v1/admin/usuarios/{id}` (`ativo`, `motivo`); `PUT /v1/admin/usuarios/{id}/papeis`; `GET /v1/admin/papeis`; `GET /v1/admin/servicos` (`ServicoAdmin`); `PATCH /v1/admin/servicos/{codigo}` (`ServicoAdminEdicao`). Convites pendentes (L09, resolvida em parte na 1.3.0): `GET /v1/admin/convites` (`SituacaoConvite`) e `DELETE /v1/admin/convites/{convite_id}`, com confirmação em `@st.dialog`; retenção só leitura em `GET /v1/admin/retencao`; edição de tags e de retenção **fora da v1**. Prazos com fonte própria (ADR-007): `ServicoAdmin.prazos` (complementação em dias corridos, SLA em dias úteis); o diálogo de edição envia só `prazos`, com uma fonte para cada prazo, porque mandar `prazos` junto com `fonte_prazo`, `prazo_interno_simulacao`, `prazo_complementacao_dias` ou `sla_revisao_dias_uteis` dá 422.

---

## 4. Tabela tela × RF × endpoint

Endpoints como em `contracts/openapi.yaml` **1.3.0** (prefixo `/v1`). Arquivos: os do esqueleto da issue #20 (`web/paginas/`; a S20 é o componente `web/componentes/acessibilidade.py`). Na coluna de lacunas, "(1.3.0)" marca a lacuna resolvida no contrato 1.3.0 (decisões da issue #84), com a implementação ainda a conferir; sem marca, a pendência continua aberta (§5 e fluxos §9–§10). Rotas usadas por todas as telas logadas (barra lateral): `GET /v1/auth/eu`, `GET /v1/notificacoes?nao_lidas=true&por_pagina=1`, `POST /v1/auth/logout`, `POST /v1/auth/refresh`. Toda tela protegida trata o 503 `servico-indisponivel` (fluxos §7).

| Tela | Nome | Página / arquivo | Permissão | RF / RN / RNF | Endpoints | Lacunas e pendências |
|---|---|---|---|---|---|---|
| S01 | Boas-vindas | `publico_boas_vindas.py` | `publico` | RF29 | `GET /servicos`, `GET /termos/vigentes` | L02 (1.3.0), L15 (1.3.0, dados da #105), L21 (1.3.0), P4 |
| S02 | Criar conta | `publico_cadastro.py` | `publico` | RF13, RNF-SEG-01, RNF-LGPD-04 | `POST /auth/cadastro`, `GET /termos/vigentes` | L02 (1.3.0), P4 |
| S03 | Confirmar e-mail | `publico_cadastro.py` | `publico` | RF13 | `POST /auth/confirmar-email`, `POST /auth/codigo/reenvio` | L22 |
| S04 | Entrar | `publico_entrar.py` | `publico` | RF14 | `POST /auth/login` | — |
| S05 | Código 2FA | `publico_entrar.py` | `publico` | RF14, RNF-SEG-03 | `POST /auth/2fa`, `POST /auth/codigo/reenvio`, `GET /auth/eu` | L22 |
| S06 | Recuperar senha | `publico_entrar.py` | `publico` | RF15 | `POST /auth/senha/recuperacao`, `POST /auth/senha/redefinicao`, `POST /auth/codigo/reenvio` | L22 |
| S07 | Aceite dos termos | `publico_entrar.py` | `conta:propria` | RNF-LGPD-04, RF25 | `POST /meus-dados/consentimentos`, `GET /auth/eu`, `GET /termos/vigentes` | L02 (1.3.0), P4 |
| S08 | Assistente (conversa nova) | `cidadao_assistente.py` | `chat:usar` | RF06, RF16, RF17, RN13 | `GET /conversas`, `POST /conversas`, `GET /conversas/{id}/mensagens`, `PATCH /conversas/{id}`, `GET /servicos` | L15 (1.3.0, dados da #105), P5 |
| S09 | Resposta do assistente | `cidadao_assistente.py` | `chat:usar` | RF06, RF05, RF18, RF26, RN07, RNF-QUA-06 | `POST /conversas/{id}/mensagens` (SSE), `POST /audio/sintese`, `PUT /conversas/{id}/mensagens/{mensagem_id}/feedback` | P5 |
| S10 | Áudio e anexos | `cidadao_assistente.py` | `chat:usar`, `solicitacao:propria` | RF18, RF02 | `POST /audio/transcricao`, `POST /anexos`, `DELETE /anexos/{id}` | L07 (1.3.0), P2 |
| S11 | Sem evidência | `cidadao_assistente.py` | `chat:usar` | RF05, RN06, RN12, RF01 | evento `fim` de `POST /conversas/{id}/mensagens` | P5 |
| S12 | Gerenciar conversa | `cidadao_assistente.py` | `chat:usar` | RF16 | `PATCH /conversas/{id}`, `DELETE /conversas/{id}`, `GET /conversas?arquivadas=true` | — |
| S13 | Nova solicitação | `cidadao_nova_solicitacao.py` | `solicitacao:propria` | RF01, RF02, RN02, RN03, RN05, RNF-LGPD-02 | `GET /servicos`, `POST /anexos`, `DELETE /anexos/{id}`, `POST /solicitacoes` | L05 (1.3.0), L06 (rascunho fora da v1) |
| S14 | Protocolo criado | `cidadao_nova_solicitacao.py` | `solicitacao:propria` | RF01, RN01 | resposta de `POST /solicitacoes` | — |
| S15 | Minhas solicitações | `cidadao_solicitacoes.py` | `solicitacao:propria` | RF19 | `GET /solicitacoes` (filtro só com `SituacaoPublica`), `GET /servicos` | L11 (1.3.0) |
| S16 | Detalhe do protocolo | `cidadao_solicitacoes.py` | `solicitacao:propria` | RF19, RF10, RF28, RN03, RN08 | `GET /solicitacoes/{protocolo}`, `POST /solicitacoes/{protocolo}/cancelamento`, `GET /solicitacoes/{protocolo}/resposta/exportacao`, `GET /anexos/{id}/conteudo` | L05 (1.3.0), L11 (1.3.0) |
| S17 | Enviar complementação | `cidadao_solicitacoes.py` | `solicitacao:propria` | RF01, RF19, RN02, RN03 | `POST /solicitacoes/{protocolo}/complementacao`, `POST /anexos` | L13 (1.3.0), L17 (1.3.0) |
| S18 | Notificações | `conta_notificacoes.py` | `conta:propria` | RF21, RF22 | `GET /notificacoes`, `PUT /notificacoes/{id}/leitura`, `PUT /notificacoes/leitura`, `GET`/`PUT /notificacoes/preferencias` | L08 (1.3.0), L14 (1.3.0) |
| S19 | Meus dados | `conta_meus_dados.py` | `conta:propria` | RF25, RNF-LGPD-04, RNF-LGPD-05 | `GET`/`PATCH /meus-dados`, `POST /meus-dados/email/confirmacao`, `GET /meus-dados/exportacao`, `GET /meus-dados/consentimentos`, `POST /meus-dados/consentimentos/{id}/revogacao`, `GET /meus-dados/acessos`, `POST /meus-dados/exclusao` | L16 (1.3.0) |
| S20 | Acessibilidade | `web/componentes/acessibilidade.py` (painel na barra lateral; não é página) | todas, inclusive `publico` | RF27, RNF-UX-01, RNF-UX-02 | logado: `GET`/`PUT /meus-dados/preferencias-acessibilidade`; antes do login: nenhum | L12 (1.3.0) |
| S21 | Ajuda | `ajuda.py` | `publico` (todos os perfis) | RF27, RNF-UX-04, RNF-QUA-05 | `POST /acessibilidade/relatos` (MOCK até a F3, #75) | L19 (1.3.0) |
| E01 | Aceitar convite | `publico_convite.py` | `publico` | RF23, RNF-SEG-01, RNF-LGPD-04 | `POST /auth/convite/aceite`, `GET /termos/vigentes` | L02 (1.3.0), L03 (1.3.0), P4 |
| E02 | Fila de solicitações | `equipe_fila.py` | `fila:ver` (+ `minuta:editar` para atribuir) | RF20, RN04 | `GET /revisao/fila`, `PUT /revisao/{protocolo}/atribuicao`, `GET /revisao/responsaveis` | L04 (1.3.0) |
| E03 | Mesa de revisão | `equipe_fila.py` | `fila:ver` (+ `solicitacao:ver_conteudo`, `minuta:editar`) | RF20, RF10, RF09, RN08, RNF-SEG-08 | `GET /revisao/{protocolo}`, `GET /revisao/{protocolo}/versoes`, `GET /revisao/{protocolo}/versoes/{versao}`, `GET /revisao/{protocolo}/diff`, `POST /revisao/{protocolo}/versoes`, `PUT /revisao/{protocolo}/atribuicao`, `GET /revisao/{protocolo}/anexos/{anexo_id}/conteudo` | L20 (1.3.0) |
| E04 | Decisões da mesa | `equipe_fila.py` | `minuta:aprovar`, `minuta:editar`, `cpf:ver_completo` | RF09, RF10, RF20, RN02, RN08, RN10 | `POST /revisao/{protocolo}/decisao`, `POST /revisao/{protocolo}/complementacao`, `POST /revisao/{protocolo}/reprocessamento`, `POST /revisao/{protocolo}/solicitante/cpf` | P1, L13 (1.3.0), L17 (1.3.0), L20 (1.3.0) |
| E05 | Painel de indicadores | `equipe_painel.py` | `dashboard:ver` | RF07, RNF-LGPD-08 | `GET /dashboard/resumo`, `GET /dashboard/visualizacoes/{codigo}` | — |
| E06 | Relatório gerencial | `equipe_relatorio.py` | `relatorio:gerar` | RF08 | `GET /relatorios`, `POST /relatorios` | — |
| E07 | Revisão do relatório | `equipe_relatorio.py` | `relatorio:gerar`, `relatorio:aprovar` | RF09, RF08, RF28, RN09 | `GET /relatorios/{id}`, `GET`/`POST /relatorios/{id}/versoes`, `GET /relatorios/{id}/diff`, `POST /relatorios/{id}/decisao`, `POST /relatorios/{id}/regeracao`, `GET /relatorios/{id}/exportacao` | L14 (1.3.0), L20 (1.3.0) |
| E08 | Acervo | `gestao_acervo.py` | `acervo:gerenciar` | RF24, RN07 | `GET /acervo/perguntas-sem-evidencia`; documentos **pendentes** (tag `acervo`, issue #78) | L01 (1.3.0 em parte), P3 |
| E09 | Auditoria | `gestao_auditoria.py` | `auditoria:ver` | RF12, RF23, RNF-SEG-12 | `GET /admin/auditoria`, `GET /admin/auditoria/execucoes`, `GET /admin/auditoria/execucoes/{execucao_id}` | L10 (1.3.0), L18 (1.3.0) |
| E10 | Administração | `gestao_administracao.py` | `admin:gerenciar` | RF23, RN02 | `POST /admin/convites`, `GET /admin/convites`, `DELETE /admin/convites/{convite_id}`, `GET /admin/usuarios`, `PATCH /admin/usuarios/{id}`, `PUT /admin/usuarios/{id}/papeis`, `GET /admin/papeis`, `GET /admin/servicos`, `PATCH /admin/servicos/{codigo}`, `GET /admin/retencao` | L09 (1.3.0 em parte; edição de tags e retenção fora da v1) |

**Cobertura de RF da Experiência**: RF16 (S08, S12) · RF17 (S08) · RF18 (S09, S10) · RF19 (S15–S17) · RF20 (E02–E04) · RF21/RF22 (S18) · RF23 (E01, E10) · RF24 (E08) · RF25 (S07, S19) · RF26 (S09) · RF27 (S20, S21 e §1.5) · RF28 (S16, E07) · RF29 (S01). RF do professor com interface: RF01 (S13, S14, S17), RF06 (S08–S11), RF07 (E05), RF08/RF09 (E06, E07), RF10 (S16, E03, E04), RF12 (E09).

**Rotas do contrato sem tela** (de propósito): `GET /health`, `GET /v1/conversas/{id}` (a barra lateral já traz os dados da lista), `GET /v1/anexos/{anexo_id}` (metadados já vêm em `SolicitacaoDetalhe.anexos`), `POST /internal/jobs/*` (cron). `GET /v1/admin/relatos-acessibilidade` (leitura dos relatos da S21 pela equipe) ainda não tem tela: entra junto da implementação da L19 (F3, #75).

---

## 5. Pendências e lacunas novas

### 5.1 Pendências já registradas (fluxos §9 e §10)

Usadas nos wireframes sem alteração: **P1** (quem pede correção e complementação: E04), **P2** (limite de upload: S10, S13, S17), **P3** (rotas do acervo: E08), **P4** (texto dos termos: S01, S02, S07, E01), **P5** (tom do assistente: S08, S09, S11) e **L01–L22** (fluxos §10, com a coluna "Decisão do Núcleo"; ver a coluna "Lacunas e pendências" da §4). Depois do contrato 1.3.0, só a L22 continua pendente; a L01 e a L09 foram resolvidas em parte e a L06 (rascunho) ficou fora da v1.

Escolha nova, dependente de outra equipe:

| # | Item | Situação | Fonte | Efeito |
|---|---|---|---|---|
| ADR85 | Idioma `pt-BR`, link "Ir para o conteúdo principal" e scripts/CSS de foco (AC-01, AC-02, AC-06) | **Pendente ADR #85** | Revisão de acessibilidade da #18 | §1.2 item (0), §1.3 e §1.5 itens 6 e 11. Sem o ADR, a ordem começa em (1) e a página fica com `lang="en"`. |
| PR83 | Rótulos curtos dos serviços e tag GERAL | **Resolvido**: PR #83 do Squad Dados mergeado; `descricao` entrou no contrato 1.3.0 (L21). As `perguntas_exemplo` dependem da issue #105 (Squad Dados). | `config/dominio/servicos.json` (PR #83) | S01, S08, filtros de S15, E02 e E05. GERAL só como pílula do chat, fora dos cartões (§1.6). A web lê os rótulos da API; nada fica fixo no código. |

### 5.2 Lacunas de contrato encontradas nos wireframes (L13–L22)

Encontradas ao desenhar os wireframes e **copiadas para fluxos §10**, que é a fonte (texto completo, decisão do Núcleo e efeito na web). Resumo:

- **Resolvidas no contrato 1.3.0** (decisões da issue #84): L13 mensagem de complementação (`SolicitacaoDetalhe.mensagem_complementacao`; S17, E04) · L14 `Notificacao.relatorio_id` (S18 → E07) · L15 `Servico.perguntas_exemplo` e descrição curta = `Servico.descricao` (S01, S08) · L16 `POST /v1/meus-dados/email/confirmacao` (S19) · L17 `CodigoPendencia` e prazo calculado pelo domínio, ADR-007 (E04, S17) · L18 enum `TipoEventoAuditoria` (E09) · L19 `POST /v1/acessibilidade/relatos` (S21) · L20 `type` próprio `versao-desatualizada` (E03, E04, E07) · L21 `Servico.descricao` (S01).
- **Pendente:** L22, o 401 das etapas de código (`auth_verificar_2fa`, `auth_confirmar_email`, `auth_redefinir_senha`) não diferencia "código errado" de "desafio esgotado ou vencido" nem diz quantas tentativas restam (S03, S05, S06). Proposta: `type` `.../codigo-esgotado` ou a extensão `tentativas_restantes`. Vai como rascunho de handoff ao Núcleo.

Nenhuma foi corrigida em `contracts/` pela Experiência (o contrato é do Squad Núcleo).

### 5.3 Inconsistências resolvidas em `fluxos.md`

Apontadas ao desenhar os wireframes e já corrigidas em fluxos.md: E04 incluída na tabela de estados (§8); S20 citada no D5; decisão D9 sobre "Serviços disponíveis" (§2); E06 padronizada como "Relatório gerencial" (§5.5 e §8); `relatorio_pronto_revisao` abre E07 direto com `relatorio_id` (L14, §4.5); rótulos de situação do solicitante reduzidos aos 6 valores de `SituacaoPublica` (§6.1); rótulos de `CodigoPendencia` (§6.5); 503 `servico-indisponivel` (§7 e §8).
