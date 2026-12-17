# Design system — Assistente Inteligente SEPLAG-MT

> Issue #19 · Squad Experiência · versão 0.1 (F0) · 12/12/2026
> Protótipo acadêmico. Desde a #121, segue a paleta e a tipografia do **manual de marca do Governo de MT (abril/2026)**
> e mostra a logo SEPLAG + Governo de MT, **sempre** com a faixa "Protótipo acadêmico — não é canal oficial" (§8).
> Decisão do Squad Experiência (13/12/2026), pendente de validação do Squad Núcleo antes do deploy.
> Código: `web/estilo/` (tokens, CSS, preferências) e `web/componentes/`. Tema: `.streamlit/config.toml`.
> Acessibilidade: [`acessibilidade.md`](acessibilidade.md). Telas: `wireframes.md` (PR #89).

## 1. Princípios

1. Contraste medido, não estimado: todo par de cores tem teste em `tests/unit/web/test_web_tokens.py`.
2. Cor nunca é o único sinal: situação, prazo e erro têm **ícone + palavra** (RNF-UX-01).
3. Só CSS e componentes nativos do Streamlit. Nada de JS próprio: idioma, link de salto e foco programático esperam o ADR #85.
4. O tema (`config.toml`) é fixo e claro. Tamanho do texto e alto contraste são **camadas de CSS** por cima (tela S20).

## 2. Paleta e contraste medido

Razão de contraste WCAG 2.2 (luminância relativa, calculada em `web/estilo/tokens.py`, sem biblioteca externa). Mínimos: texto 4,5:1 (1.4.3); bordas, componentes e foco 3:1 (1.4.11, 2.4.13).

### 2.1 Camada normal (tema claro)

| Token | Hex | Uso |
|---|---|---|
| `texto` | `#253047` | texto do corpo |
| `texto_suave` | `#687185` | `st.caption`, ajudas, apoio |
| `fundo` | `#F5F6FA` | página |
| `fundo_secundario` | `#FFFFFF` | cartões, painéis, campos, abas e rodapé |
| `primaria` | `#293273` | botão primário, links, títulos (azul do protótipo aprovado, família do azul institucional C100 M90 Y0 K20) |
| `texto_sobre_primaria` | `#FFFFFF` | texto do botão primário |
| `borda` | `#6B7785` | borda de campos e botões |
| `foco` | `#0B57D0` | anel de foco |
| `sucesso` / `fundo_sucesso` | `#1B6B3A` / `#E8F0EB` | sucesso, SLA "No prazo" |
| `atencao` / `fundo_atencao` | `#875C17` / `#FFF3D9` | atenção, SLA "Vence em até 2 dias" |
| `erro` / `fundo_erro` | `#B3261E` / `#F7E9E8` | erro, SLA "Prazo vencido" |
| `info` / `fundo_info` | `#293273` / `#EDF0F8` | informação |
| `neutro` / `fundo_neutro` | `#4A5563` / `#EEF1F4` | situações encerradas |
| `primaria_escura` | `#1E2559` | hover sobre o azul |
| `borda_suave` | `#DCE1EA` | contorno decorativo de cartões (não é borda de controle) |
| `menu_fundo` | `#293273` | cabeçalho e menu lateral |
| `menu_texto` | `#FFFFFF` | texto do cabeçalho e do menu |
| `foco_sobre_primaria` | `#FFFFFF` | anel de foco sobre o azul |

| Par (primeiro plano / fundo) | Uso | Razão | Mínimo |
|---|---|---:|---:|
| texto / fundo | texto do corpo | 12,21 | 4,5 |
| texto / fundo_secundario | texto na barra lateral e em cartões | 13,19 | 4,5 |
| texto_suave / fundo | st.caption, ajudas e textos de apoio | 4,53 | 4,5 |
| texto_suave / fundo_secundario | st.caption na barra lateral | 4,90 | 4,5 |
| texto_sobre_primaria / primaria | texto branco no botão primário | 11,68 | 4,5 |
| texto_sobre_primaria / primaria_escura | texto branco sobre o azul escuro (hover) | 14,34 | 4,5 |
| menu_texto / menu_fundo | itens do menu lateral e do cabeçalho | 11,68 | 4,5 |
| foco_sobre_primaria / menu_fundo | anel de foco no menu e no cabeçalho | 11,68 | 3 |
| link / fundo | links no corpo | 10,81 | 4,5 |
| link / fundo_secundario | links na barra lateral | 11,68 | 4,5 |
| sucesso / fundo | texto de sucesso e SLA no prazo | 6,06 | 4,5 |
| atencao / fundo | texto de atenção e SLA vence em até 2 dias | 5,44 | 4,5 |
| erro / fundo | texto de erro e SLA vencido | 6,05 | 4,5 |
| info / fundo | texto informativo | 10,81 | 4,5 |
| neutro / fundo | situação neutra (cancelada) | 7,02 | 4,5 |
| sucesso / fundo_sucesso | selo de sucesso | 5,64 | 4,5 |
| atencao / fundo_atencao | selo de atenção | 5,34 | 4,5 |
| erro / fundo_erro | selo de erro | 5,53 | 4,5 |
| info / fundo_info | selo informativo | 10,24 | 4,5 |
| neutro / fundo_neutro | selo neutro | 6,69 | 4,5 |
| texto / fundo_sucesso | texto do st.success | 11,36 | 4,5 |
| texto / fundo_atencao | texto do st.warning e selo de protótipo (ADR-008) | 11,98 | 4,5 |
| texto / fundo_erro | texto do st.error | 11,16 | 4,5 |
| texto / fundo_info | texto do st.info | 11,57 | 4,5 |
| borda / fundo | borda de campos e botões | 4,22 | 3 |
| borda / fundo_secundario | borda de campos na barra lateral | 4,56 | 3 |
| primaria / fundo | botão primário contra a página | 10,81 | 3 |
| foco / fundo | anel de foco no corpo | 5,91 | 3 |
| foco / fundo_secundario | anel de foco na barra lateral | 6,39 | 3 |
| primaria / fundo_info | cartão de serviço e cabeçalho em hover | 10,24 | 4,5 |
| foco / fundo_info | anel de foco no cartão em hover | 5,60 | 3 |

### 2.2 Camada de alto contraste (S20)

Todos os tokens de texto chegam a 7:1 ou mais (AAA); o teste `test_alto_contraste_textos_atingem_7_para_1` garante. A exceção são os selos, descrita abaixo.

| Token | Hex | Razão sobre `fundo` (`#FFFFFF`) |
|---|---|---:|
| `texto` | `#000000` | 21,00 |
| `texto_suave` | `#262626` | 15,13 |
| `primaria` / `link` / `info` | `#141A5C` | 15,77 |
| `sucesso` | `#0B4F26` | 9,72 |
| `atencao` | `#5C3200` | 10,99 |
| `erro` | `#8C0000` | 9,93 |
| `borda` | `#000000` | 21,00 (borda de 2 px) |
| `foco` | `#0000CC` | 11,22 |

Nesta camada os fundos dos avisos (`st.success`, `st.warning`, `st.error`, `st.info`) ficam brancos, com borda preta de 2 px: o que separa um aviso do outro é o ícone, a palavra e a borda, não um tom de cor. Os selos (`st.badge`) mantêm a paleta normal, que já passa no AA (menor razão: 5,53:1) **[verificar]** na F3 (#75). O rótulo do botão primário mantém a cor clara sobre `primaria` (13,31:1).

### 2.3 Cores semânticas no Streamlit

`config.toml` define `red/orange/yellow/green/blue/gray` (cor, texto e fundo) com os tokens acima. Assim `st.success`, `st.warning`, `st.error`, `st.info` e `st.badge` usam a mesma paleta medida. Cores do Streamlit não usadas (violeta) ficam no padrão e **não devem ser usadas** nas telas.

## 3. Tipografia

- Fonte: **Segoe UI**, como no protótipo aprovado (#124), com equivalentes de sistema: `Segoe UI, Calibri, Carlito, Arial, sans-serif` (token `FONTE`, `theme.font`). Corpo do texto em 16 px (o protótipo usa 14 px; 16 px por legibilidade, eMAG). Nenhuma fonte é baixada de terceiros.
- Tamanhos em **rem**, para crescer com a escolha do usuário: pequeno `0.875rem` (nunca menos; legendas), corpo `1rem`, destaque `1.125rem`, subtítulo `1.25rem`, título `1.75rem`.
- Tamanho do texto (S20): Normal 100%, Grande 125%, Muito grande 150% sobre o `<html>`.
- Largura: a área principal usa a largura toda da tela (protótipo).
- Links sempre sublinhados (cor não é o único sinal, WCAG 1.4.1).

## 4. Espaçamento, forma e foco

| Token | Valor |
|---|---|
| `xs` · `sm` · `md` · `lg` · `xl` | `0.25rem` · `0.5rem` · `1rem` · `1.5rem` · `2rem` |
| raio | `0.5rem` |
| alvo mínimo de botão e link | `2.5rem` (≥ 24 px, WCAG 2.5.8) |
| foco | `:focus-visible` com **3 px**, deslocamento 2 px, cor `foco`; vale também para campos (`:focus-within` do BaseWeb) |
| `scroll-padding` | topo `4rem`, base `8rem`: o foco não fica atrás do `st.chat_input` (WCAG 2.4.11) |

Também no CSS: `prefers-reduced-motion` (sem animação), `prefers-contrast: more` (liga o alto contraste quando o interruptor está em "automático") e `forced-colors: active` (cores do sistema, foco `Highlight`).

## 5. Como usar

```python
# web/Inicio.py e cada página (#20)
from componentes.visual import aplicar_estilo, aviso_prototipo
from estilo.preferencias import PreferenciasAcessibilidade

prefs = PreferenciasAcessibilidade.de_query_params(st.query_params)
aplicar_estilo(prefs)  # 1ª coisa da página
...  # conteúdo
aviso_prototipo()  # ÚLTIMO bloco da área principal
```

`streamlit run web/Inicio.py` põe a pasta `web/` no `sys.path`; por isso os imports são `componentes.*` e `estilo.*`. Os testes imitam isso com `tests/unit/web/conftest.py`, que põe `web/` no `sys.path` (sem mexer no `pyproject.toml`, que é do Squad Núcleo).

## 6. Componentes base

Cada componente tem uma função **pura** (testável sem navegador) e, quando precisa desenhar, uma função de renderização em `web/componentes/visual.py`.

| Pura (texto/dados) | Renderização | O que faz |
|---|---|---|
| `estilo.css.montar_css(prefs)` | `aplicar_estilo(prefs)` | Gera e aplica o CSS (tema, tamanho do texto, alto contraste) por `st.html("<style>…")`. Sem JS. |
| `situacao.rotulo_situacao(situacao, publico, prazo_complementacao=None)` | `mostrar_situacao(...)` | Selo com **ícone + palavra** e frase de apoio. `publico="solicitante"` mostra "Em análise" para os estados internos (`em_processamento`, `aguardando_revisao`, `em_correcao`, `reprovada`, `erro_processamento`, `aprovada`); `"equipe"` mostra o nome legível. Situação desconhecida levanta `ValueError`. |
| `situacao.rotulo_sla(faixa)` | `mostrar_sla(faixa, prazo=None)` | "No prazo", "Vence em até 2 dias", "Prazo vencido", cada uma com ícone distinto. |
| `visual.TEXTO_AVISO_PROTOTIPO` | `aviso_prototipo()` | "Atenção: Protótipo acadêmico — não é canal oficial da SEPLAG-MT." (texto da ADR-008) como último bloco da área principal, não fixo. O mesmo texto vai no selo do cabeçalho (`marca.html_cabecalho()`). |
| `formulario.resumo_erros(erros)` | `mostrar_resumo_erros(erros)` | "Confira 2 campos: CPF, Senha." em `st.error`, **antes** do formulário. |
| `formulario.rotulo_campo(texto, erro=None, opcional=False, ajuda=None)` | (usar como `label=` do campo) | Sem erro: "CPF (só números)". Com erro, o erro vem antes da ajuda (wireframes §1.4): "CPF — erro: este CPF não é válido (só números)". Erro e ajuda dentro do rótulo, que é o que o leitor de tela lê. |
| `graficos.resumo_texto(serie, titulo="", unidade="")` | (use com `st.caption`/`st.markdown`) | Resumo de gráfico por regras fixas, sem LLM: pontos, maior, menor e variação. Fica visível ao lado de cada gráfico, mais a tabela equivalente. |
| `preferencias.PreferenciasAcessibilidade` | — | Tamanho, contraste (`None` = seguir o sistema), voz automática, resposta completa. `para_query_params`/`de_query_params` guardam em `?fonte=grande&contraste=1`. |

Exemplo de formulário:

```python
erros = {"CPF": "este CPF não é válido"}
mostrar_resumo_erros(list(erros))
cpf = st.text_input(rotulo_campo("CPF", erro=erros.get("CPF"), ajuda="só números ou com pontos e traço"))
```

## 7. Limites conhecidos

- O Streamlit pinta a tela com cores do tema (emotion), não com variáveis CSS. O alto contraste por CSS cobre os elementos principais (fundo, texto, bordas, botão primário, alertas, barra lateral) por seletores `data-testid`, que **podem mudar entre versões do Streamlit**. A versão em uso é a 1.68.0; reconferir ao atualizar.
- O `st.html` com `<style>` cria um bloco vazio no topo da página (pequeno espaço). Aceito.
- Fica **[verificar]** no navegador (feito na #20, com a primeira página real): efeito do `html{font-size}` em todos os componentes, alto contraste nos elementos não listados e `forced-colors`.

## 8. Marca (manual do Governo de MT, issue #121)

Fonte: *Manual de Marca do Governo de Mato Grosso*, versão de abril/2026, enviado pelo Squad Experiência em 13/12/2026 (arquivo PDF; não está versionado no repositório). A logo SEPLAG + Governo de MT veio na mesma data. Vale de propósito a repetição do aviso (topo e fim da página, ADR-008): quem chega por qualquer ponto da página encontra o aviso.
**Pendente (ADR-008, item 4; #134):** citar aqui a URL oficial do Manual de Marca e a data de acesso; o Squad Experiência vai informar a URL (não inventamos).

- **Logo:** `web/estilo/marca/seplag-governo-mt.png` (SEPLAG + Governo de Mato Grosso), na versão negativa, no cabeçalho azul de todas as telas (`componentes/marca.py`; detalhes na §9).
  - Texto alternativo: "SEPLAG — Secretaria de Estado de Planejamento e Gestão — Governo de Mato Grosso".
  - Regras do manual respeitadas: largura acima do mínimo do manual (57 px), proporção mantida (nunca distorcida), negativa derivada da versão monocromática oficial.
  - Embutida em base64: nenhum pedido a servidor externo.
- **Faixa de protótipo, obrigatória junto da logo:** "Atenção: Protótipo acadêmico — não é canal oficial da SEPLAG-MT."
  - Topo: **selo** no mesmo cabeçalho da logo, ao lado dela (em telas de até 1100 px, faixa logo abaixo do cabeçalho, com o texto inteiro). Fim: aviso no rodapé (AC-08).
  - O teste `test_logo_nunca_aparece_sem_o_selo_de_prototipo` falha se a logo for desenhada sem o selo.
  - Texto + borda de atenção (nunca só cor); `role="note"`.
  - Motivo: as telas pedem CPF e senha; o protótipo não pode ser confundido com um serviço oficial.
- **Cores:** o azul institucional do manual (`#232C77`, o mesmo azul da logo) é a `primaria`. As cores de estado (sucesso, atenção, erro) continuam as do design system, porque o manual não define cores de interface.
- **Pendente:** validação do Squad Núcleo antes de qualquer deploy público (Streamlit Community Cloud).

## 9. Moldura do protótipo aprovado (#124)

Referência visual aprovada pelo Squad Experiência: [`prototipo/SEPLAG_Inteligente_Prototipo.html`](prototipo/SEPLAG_Inteligente_Prototipo.html). A implementação em Streamlit segue o protótipo, sem JS (`web/estilo/portal.css`).

- **Cabeçalho azul fixo** (`menu_fundo`, altura `ALTURA_CABECALHO`): logo **negativa** à esquerda (`web/estilo/marca/seplag-governo-mt-negativa.png`, derivada por inversão da versão monocromática oficial enviada pelo Squad Experiência em 13/12/2026; 44 px de altura, cerca de 160 px de largura). À direita: **Acessibilidade** (painel S20, em todas as telas) e **Acessar minha conta** (sem login) ou **Sair da conta** (com login).
- **Sem login:** barra de abas só com **Início** (aba atual sublinhada em azul, 3 px), sem menu lateral. A aba Ajuda saiu na #201; a barra fica, com o mesmo visual.
- **Com login:** menu lateral azul com o nome do produto, o perfil, as seções por permissão (D1/D5) e, no fim, "Conectado como…". Notificações, Meus dados e Ajuda saíram da interface (#201): não são requisito dos PDFs do professor. Página atual com fundo claro translúcido e negrito.
- **Nomes do menu (protótipo):** "Assistente virtual", "Fila de atendimento", "Dashboard", "Relatórios gerenciais".
- **Ordem do menu da equipe:** Equipe SEPLAG e Gestão primeiro; depois **"Meus atendimentos"** (o Atendimento de uso pessoal, que continua para todos os perfis: docs/01 §5). O cidadão vê Atendimento. A seção Conta saiu na #201.
- **Perfis na interface:** 3 visões, como no protótipo e no PDF: **Cidadão**, **Analista** (papéis `atendente` e `revisor`) e **Gestor**. O **Dashboard é só da gestão**: atendente e revisor não têm `dashboard:ver` (docs/01 §5, #132). Curador, auditor e administrador seguem existindo na API (docs/01 §5) e aparecem com o próprio nome só para quem os tem.
- **Telas em construção:** mesma abertura das telas prontas (título e frase de apoio) e o aviso num painel.
- **Aviso de protótipo (ADR-008):** selo "Atenção: Protótipo acadêmico — não é canal oficial da SEPLAG-MT." ao lado da logo no cabeçalho (texto escuro sobre `fundo_atencao`, borda `atencao`; faixa abaixo do cabeçalho em telas de até 1100 px) e o mesmo texto no **rodapé**, último bloco da área principal (AC-08). No modo MOCK, uma nota antes do rodapé.
- **Elementos do Streamlit ocultos:** menu "⋮", botão de deploy, faixa decorativa e indicador "running". O botão de reabrir o menu lateral continua disponível.
- **Foco:** anel branco sobre o azul (`foco_sobre_primaria`), azul `foco` no resto.
- **Celular (≤ 640 px):** logo menor; os botões do cabeçalho mostram só o ícone (o nome continua para o leitor de tela).
- **Tabela de solicitações (S15, #67):** painel com cabeçalho (Protocolo, Serviço, Situação) e uma linha por solicitação (`st.container(horizontal=True)`, chaves `sx_tabela_cabecalho` e `sx_linha_<protocolo>`), padding 13 px × 7 px e linha divisória clara, como a `table` do protótipo. A situação é o selo com ícone + palavra (`mostrar_selo_situacao`) e o botão claro "Consultar ‹protocolo›" leva o protocolo no nome, para não haver vários "Consultar" iguais. Coluna do botão com 15rem fixos, para as colunas alinharem. No celular (≤ 640 px), o cabeçalho some e o botão desce para baixo dos dados.
- **Fila de atendimento (E02, #68):** a mesma tabela (mesmas chaves e CSS, sem estilo novo), com as colunas do wireframe: Prazo (selo da faixa de SLA com cor + ícone + palavra e a data em legenda), Protocolo (alertas em legenda com ícone + texto), Serviço, Situação (rótulo da equipe e "Recebida em"), Solicitante (sempre mascarado) e Responsável. A coluna do botão leva "Consultar ‹protocolo›" e, com `minuta:editar`, "Atribuir ‹protocolo› a mim" embaixo. Filtros num `st.expander` aberto, acima da tabela. As células mostram só o valor ("Ana" ou "Ninguém"): a web não tem versão para celular, e a coluna já diz o que é (decisão do Squad Experiência). **Ordem de leitura da linha:** prazo → protocolo com os alertas logo abaixo → serviço → situação e data → solicitante → responsável → Consultar → Atribuir. O wireframe E02 põe os alertas depois do responsável; aqui vale a ordem das colunas do protótipo (o protótipo vence no visual). **Limitação:** o contrato só manda o nome de exibição do responsável (`ItemFila.responsavel`, sem id); por isso esconder "Atribuir a mim" quando o item já é seu compara pelo nome, e duas pessoas com o mesmo nome se confundem. Com a API real (sem `PUT .../atribuicao`, `atribuicao_disponivel = False`) "Atribuir a mim" e "Só as minhas" não aparecem. Na mesa (E03), sem `solicitacao:ver_conteudo`, a descrição não vem e a tela mostra "Conteúdo do pedido oculto para o seu perfil."
- **Mesa de revisão (E03/E04, #69; `componentes/mesa.py`):** duas colunas (pedido 5 × minuta 7) em painéis, sem CSS novo. A coluna da minuta usa `st.tabs` na ordem do wireframe: Minuta, Fontes, Dicionário, Versões e diferenças, Histórico (o histórico, que na #68 ficava embaixo, entrou nas abas). O editor é um `st.text_area` (texto puro; nunca Markdown) com "Salvar nova versão"; no 409 de versão desatualizada o texto digitado fica, com "Ver diferenças" e "Recarregar" (descarta o rascunho); no 409 de uma decisão, "Ver diferenças" compara a versão decidida com a atual. O diff vem em `st.code(language="diff")`, com a frase "N linhas adicionadas, M removidas" ANTES do bloco (AC-19) e os campos do dicionário que mudaram em legenda. A barra "Decisão" fica abaixo das colunas; o motivo de "Aprovar" desabilitado aparece em texto (ícone + frase) ANTES dos botões. Os botões da barra terminam em "..." (abrem diálogo) para não repetir o nome do botão de confirmar do diálogo; nos diálogos, Cancelar vem antes de confirmar (D8). Depois de qualquer decisão a tela volta para a fila com a mensagem fixa + toast. Auditor e admin: nada editável e sem barra. **Limite:** trocar de página apaga o rascunho do editor (o Streamlit limpa o campo); ao voltar, a mesa abre a versão atual.
- **Documentos (S13, S17; `componentes/documentos.py`):** cada arquivo escolhido vai para a API na hora (`st.status` "Enviando arquivos..."); a lista mostra "‹nome› · tamanho · Enviado" e o botão "Remover ‹nome›". O campo de arquivos volta vazio depois do envio, para haver uma lista só.
- **Dashboard (E05, #70; `paginas/equipe_painel.py`, `componentes/painel.py`, `componentes/graficos_painel.py`):** abertura igual às outras telas (título "Dashboard", o mesmo do menu); filtros num painel (`sx_painel_filtros`) com Período, Serviço, Situação e os botões "Aplicar filtros" (primário) e "Limpar filtros"; "Período usado" em `st.caption`; abas Resumo | Gráficos | Tabelas.
  - **Indicadores:** cartões brancos na grade automática (`sx_grade_indicadores`, mínimo 11rem; protótipo `.metric`), nome em texto escuro, número em azul `primaria` e negrito, base ("14 de 16") em `st.caption`. Sem base: "—" e "Sem base de cálculo". Definições no expansor "Como cada indicador é calculado".
  - **Visualizações:** um painel por G1–G6 e T1–T6 (`sx_painel_vis_<código>`, 14 px de margem). Gráfico: título "G1 · ‹título da API›" → resumo em texto → gráfico → "Dados do gráfico (tabela)" (tabela + CSV) → "Como é calculado" e "Período · versão dos dados". Tabela: título → `st.table` (paginada em 50) → "Baixar CSV de T1" → rodapé.
  - **Cores dos gráficos:** série única no azul `primaria` (`#293273`) com rótulo de valor na barra. Duas ou mais séries: paleta categórica de referência validada pelo script da skill de dataviz (ordem fixa `#257de0`, `#f47230`, `#00b894`, `#f2a600`, `#ee7fac`, `#008a17`, `#6a4ce2`, `#ec4647`; pares vizinhos passam CVD e visão normal no fundo branco). Situações sem matiz próprio (reprovada, cancelada, cancelada por decurso) usam cinzas. Cores abaixo de 3:1 no branco exigem alívio, e ele existe: legenda, rótulo, dica, resumo em texto e tabela equivalente.
  - **Nunca só cor (AC-19):** G1/G5 com traço e marcador diferentes por série; G3 com borda tracejada por situação e ordem fixa da pilha; G4 com barra (mediana) e losango (p90) num eixo só. A cor segue a entidade: filtrar não repinta.
  - **CSV:** separador `;`, vírgula decimal, datas DD/MM/AAAA, UTF-8 com BOM (abre direto no Excel em português) e células que começam com `=`, `+`, `-`, `@`, tab ou CR prefixadas com apóstrofo (injeção de fórmula).
  - **Pendente de aprovação do Squad Experiência:** ver as decisões listadas no PR da #70.
- **Relatórios gerenciais (E06/E07, #71; `paginas/equipe_relatorio.py`, `componentes/relatorio.py`):** título "Relatórios gerenciais" (o mesmo do menu) e o subtítulo do wireframe E06.
  - **Lista (E06):** painel de ações com "Gerar minuta" (primário) e o filtro "Situação"; um painel por relatório (`sx_painel_rel_<id>`) com a situação (ícone + palavra, fluxos §6.4: Aguardando revisão `rate_review`, Em correção `edit_note`, Aprovado `verified`, Reprovado `block`), a linha "Período dd/mm a dd/mm · serviços · versão N · criado em" em `st.caption` e o botão claro "Abrir relatório de ‹período›, versão N, criado em dd/mm hh:mm" (versão e criação no nome para não haver dois botões iguais para o leitor de tela). O diálogo "Gerar minuta do relatório" traz o aviso de que a IA usa só os números do painel, Período (obrigatório; sem filtros do dashboard, os últimos 30 dias), Serviços e Situações (opcionais) e o `st.status` com as três etapas do wireframe. Os filtros do dashboard abrem o diálogo já preenchido.
  - **Relatório (E07, `?relatorio=<id>`):** "Voltar para a lista" → título "Relatório de dd/mm/aaaa a dd/mm/aaaa" → situação → "versão N · serviços" → aviso fixo da RN09 em `st.info` → alerta do validador de números em `st.warning` → abas Texto | Editar | Dados usados | Versões e diferenças (num painel) → painel "Decisão".
  - **Texto:** cada seção `## ` da minuta vira `st.subheader` (escapado) e o corpo vai em `st.text`: a minuta nunca é interpretada como Markdown ou HTML.
  - **Dados usados:** "Versão dos dados · Modelo · Prompt" em `st.caption`; tabela "Indicadores usados" (valor e base, como no dashboard); "Gráficos e tabelas usados" (cada visualização com título "‹código› · ‹título›" em h4, um nível abaixo, em azul `primaria` e negrito no tamanho do corpo) com o mesmo desenho do dashboard (resumo em texto, gráfico, tabela no expansor) feito a partir do snapshot; o snapshot inteiro em `st.json` no expansor "Dados de origem (snapshot)".
  - **Decisão:** como na mesa de revisão (#69): o motivo do bloqueio em `st.caption` antes dos botões, "Aprovar versão N..." (primário, desabilitado com alerta de número ou para quem editou a última versão), "Reprovar..." e "Pedir correção..." com justificativa obrigatória (5 a 2000), Cancelar antes de confirmar. Reprovado ou em correção: "Regerar minuta..." (primário). Aprovado: "Aprovado por ‹revisor› em dd/mm/aaaa (versão N). Versão congelada." e "Exportar Markdown" (download do arquivo da API, primário). Sem PDF: não é requisito e a API do MVP só exporta Markdown. Com justificativa: "Última decisão: ‹revisor› em dd/mm/aaaa hh:mm (versão N). Justificativa:". Motivo da RN10: "Peça a outra pessoa com perfil de gestor para aprovar." (a API real ainda não recusa por RN10, pendente em #202).
  - **Pendente de aprovação do Squad Experiência:** ver as decisões listadas no PR da #71.
- **Assistente (S08–S12, #66; `paginas/cidadao_assistente.py`):** duas colunas (`sx_assistente`, `st.columns([1, 3])`): à esquerda o painel "Conversas" (~1/4), à direita o painel do chat com o título "Assistente SEPLAG" (h1 no tamanho do h2 do protótipo, com margem própria; " · ‹serviço›" quando a conversa veio de um cartão da S01 ou tem `tags`). Sem pílulas de assunto: o serviço da S01 vai nas `tags` sem aparecer como controle. No celular (≤ 640 px) as colunas empilham e o painel "Conversas" fica **abaixo** do chat (`column-reverse`, só CSS; a ordem do teclado continua painel → chat).
  - **Conversas** (`sx_painel_conversas`, decisão do Squad Experiência: fora do menu azul): "Conversas" (h2), "Nova conversa" no topo (largura toda), a lista com "Fixadas" primeiro e "Recentes", "Ver mais conversas" e o expansor recolhido "Conversas arquivadas (N)" ("Desarquivar ‹título›"). A lista (`sx_lista_conversas`) é **compacta e sem caixa**, para não se confundir com os cartões de exemplo (pedido do Squad Experiência): linhas transparentes alinhadas à esquerda, ícone `history` (ou `push_pin` se fixada) em `texto_suave`, título em `texto`, tamanho `pequeno`, numa linha só com reticências, e hover `fundo_neutro`. A conversa aberta (`sx_conversa_atual`) tem faixa `primaria` de 3px à esquerda, fundo `fundo_info`, negrito e, logo abaixo, "Opções desta conversa" (renomear, fixar, arquivar, excluir com diálogo).
  - **Conversa vazia** (`sx_chat_vazio`): "Como posso ajudar?" (h2) e "Faça uma pergunta sobre os serviços da SEPLAG." no centro e as perguntas de exemplo de `Servico.perguntas_exemplo` em **cartões clicáveis** numa grade (`sx_grade_perguntas` com `sx_tile_pergunta_<n>`, os cartões da S01 com raio `--sx-raio-cartao`, borda suave e foco visível por dentro; colunas de no mínimo 14rem). Para lerem como **sugestão**, têm fundo `fundo_info` (hover: branco com borda `primaria`) e ícone `lightbulb`. Até 6 cartões, um por serviço, rótulo escapado e único; clicar envia a pergunta. Sem perguntas no catálogo, nenhum cartão (a web não inventa perguntas). As perguntas de exemplo ficam só aqui (decisão do Squad Experiência).
  - **Balões** (`sx_msg_usuario_<n>`, `sx_msg_assistente_<n>`, protótipo `.bubble`): padding 14 px, raio 8 px, até 90% da largura. Os da pessoa ficam à direita, em azul com texto claro (`.bubble.mine`); os do assistente usam `fundo_info`. Cada balão começa com "Você disse:" ou "Assistente respondeu:" em texto (AC-23).
  - **Resposta:** texto escapado (nunca link, imagem ou HTML vindo do LLM); "Fontes" com "[n] ‹título› (abre em outra aba) · página · acesso em DD/MM/AAAA", link só para `https` seguro; selo "Norma revogada — contexto histórico"; sem evidência, selo "Sem fonte encontrada" e "Abrir solicitação formal" (primário). "Ver trecho", "Copiar", "Sim, ajudou" / "Não ajudou" e a oferta de solicitação aparecem **só na última resposta**, para cada controle ter nome único.
  - **Caixa da pergunta** (`sx_chat_compor`, protótipo `.compose`): `st.chat_input` "Digite sua mensagem..." dentro do painel, depois do aviso "O assistente pode errar. Confira as fontes citadas.". Áudio e anexos entram aqui na #72 (S10).
