# Fluxos de navegação — Assistente Inteligente SEPLAG-MT

> Issue #18 · Squad Experiência · versão 0.1 (F0) · 12/12/2026
> Protótipo acadêmico — **não é canal oficial da SEPLAG-MT**.
>
> Fontes da verdade usadas aqui (não contrariar sem issue): `docs/01-requisitos-e-regras.md` (RF, RN, perfis §5, estados §10 e §10.1, dicionário §11), `docs/02-arquitetura-e-fluxogramas.md` (§3, §4, §5, §6, §10, §11), `contracts/openapi.yaml` v1.0.0 e `docs/perguntas-professor.md`.
> Wireframes de cada tela: [`wireframes.md`](wireframes.md). Os códigos de tela (`S01`, `E03` etc.) são os mesmos nos dois arquivos.

## Sumário

1. [Convenções](#1-convenções)
2. [Decisões de navegação](#2-decisões-de-navegação)
3. [Mapa de páginas por perfil (`st.navigation`)](#3-mapa-de-páginas-por-perfil-stnavigation)
4. [Fluxos do solicitante](#4-fluxos-do-solicitante)
5. [Fluxos da equipe SEPLAG](#5-fluxos-da-equipe-seplag)
6. [Como a interface mostra situações e prazos](#6-como-a-interface-mostra-situações-e-prazos)
7. [Tratamento transversal de erros](#7-tratamento-transversal-de-erros)
8. [Estados de cada tela (vazio, carregando, erro, sem permissão)](#8-estados-de-cada-tela)
9. [Itens pendentes](#9-itens-pendentes)
10. [Lacunas no contrato](#10-lacunas-no-contrato)

---

## 1. Convenções

| Termo | Significado neste documento |
|---|---|
| **Perfis** | Exatamente os do §5: `solicitante`, `atendente`, `revisor`, `gestor`, `curador_acervo`, `auditor`, `admin`. Um usuário pode ter vários. |
| **Permissões** | As de `x-permissao` do contrato (`chat:usar`, `fila:ver`, `minuta:aprovar`...). A interface decide o que mostrar **pela lista `permissoes` de `GET /v1/auth/eu`**, nunca pelo nome do papel. |
| **Situações** | Valores exatos de `SituacaoSolicitacao` (§10) e `SituacaoRelatorio` (§10.1). Os rótulos amigáveis da interface estão na seção 6. |
| **Pendente** | Item que depende de resposta do professor ou de outra issue. Sempre com a fonte citada. |
| **Tela `Sxx`** | Tela do solicitante. **Tela `Exx`**: tela da equipe SEPLAG. |
| **Ícones** | Material Symbols do Streamlit (`:material/nome:`). Todo status tem **ícone + texto** (RNF-UX-01). |

Regras que valem para todas as telas:

- Rodapé no fim do conteúdo de todas as páginas, inclusive antes do login (não fixo na tela; wireframes §1.2): **"Protótipo acadêmico — não é canal oficial da SEPLAG-MT."**
- O token fica só em `st.session_state` (RNF-SEG-04). Nenhum token vai para a URL. A URL só leva identificadores sem dado pessoal (protocolo, conversa, relatório) e preferências; o token de convite é apagado na hora (L03).
- Toda ação do usuário gera um `X-Correlation-ID` (UUID) em `web/cliente_api.py`. Mensagens de erro técnico mostram os 8 primeiros caracteres como "código para suporte".
- **Ação principal em até 3 cliques** a partir da barra lateral (RNF-UX-04). A seção 3.3 confere isso.

## 2. Decisões de navegação

| # | Decisão | Por quê |
|---|---|---|
| D1 | **Navegação por permissão.** Cada página declara a permissão que exige; o menu monta só as páginas cujas permissões estão em `UsuarioSessao.permissoes`. | O §5 diz que as permissões ficam em `app.papel_permissao`, não no código. Se o professor mudar quem pede correção (pergunta 1), o menu não muda. |
| D2 | **Uma página por tarefa, detalhe dentro da lista.** "Detalhe do protocolo" e "Mesa de revisão" abrem na mesma página da lista, com `st.query_params["protocolo"]`. | Evita páginas ocultas no menu e permite link direto (ex.: link do e-mail para o protocolo). O botão "Voltar para a lista" limpa o parâmetro. |
| D3 | **Fluxos de entrada como etapas de uma página.** Cadastro → confirmar e-mail, e Entrar → código 2FA → (aceite pendente), são etapas controladas por `st.session_state`, não páginas soltas. | O usuário não se perde em páginas intermediárias e não consegue pular etapas pela URL. |
| D4 | **Página inicial depende das permissões.** `chat:usar` e nenhuma permissão interna → "Assistente". Com `fila:ver` → "Fila de solicitações". Só `acervo:gerenciar` → "Acervo". Só `auditoria:ver` → "Auditoria". | Cada pessoa cai direto na tarefa mais frequente dela. |
| D5 | **Barra lateral com ordem fixa:** (0) link "Ir para o conteúdo principal" (pendente ADR #85), (1) nome do produto, (2) sino de notificações, (3) "+ Nova conversa" e "Conversas recentes" (10 itens em `st.expander`, só na página do Assistente), (4) menu de páginas, (5) acessibilidade (painel S20, não é página do menu) e link "Ajuda" (S21), (6) conta e Sair. | Ordem de leitura previsível para leitor de tela e teclado; o histórico de conversas só aparece onde faz sentido. |
| D6 | **Áudio no chat com confirmação.** Gravar com `st.audio_input` dentro de um `st.popover` "Falar"; o texto transcrito aparece em `st.text_area` editável antes de enviar. | O contrato pede que o texto volte para o usuário confirmar/editar (`audio_transcrever`). O `st.chat_input` com áudio enviaria direto, sem conferência. |
| D7 | **A equipe também usa o chat.** O §5 dá `chat:usar` e `solicitacao:propria` a todos os perfis. A seção "Atendimento" do menu aparece para todos. | Fidelidade à matriz de perfis. |
| D8 | **Confirmação em diálogo (`st.dialog`) para ações sem volta ou que mudam situação:** excluir conversa, cancelar solicitação, aprovar, reprovar, pedir correção, pedir complementação, ver CPF completo, pedir exclusão de dados, desativar usuário. | Prevenção de erro (Nielsen 5). |
| D9 | **Sem página "Serviços disponíveis" na barra lateral.** A arquitetura (docs/02 §3) coloca "Serviços disponíveis" na barra lateral; aqui os serviços aparecem onde a pessoa os usa: cartões na Boas-vindas (S01), pílulas de assunto no Assistente (S08) e seletor da Nova solicitação (S13). | Uma página só de lista repetiria o catálogo sem levar a nenhuma ação, e o item a mais no menu aumenta a carga de escolha (RNF-UX-04). Todos os caminhos leem o mesmo `GET /v1/servicos`. Pode ser revista se o teste de usabilidade (RNF-UX-06) mostrar que as pessoas procuram a lista. **Pendente de validação do Núcleo**, pois docs/02 §3 prevê a página. |

## 3. Mapa de páginas por perfil (`st.navigation`)

### 3.1 Antes do login

`st.navigation` com uma seção só, sem exigir permissão (`x-permissao: publico`):

| Página | Arquivo previsto | Telas | Endpoints |
|---|---|---|---|
| Boas-vindas | `web/paginas/publico_boas_vindas.py` | S01 | `GET /v1/servicos` |
| Entrar | `web/paginas/publico_entrar.py` | S04 → S05 → S07; S06 (recuperar senha) | `POST /v1/auth/login`, `/2fa`, `/codigo/reenvio`, `/senha/recuperacao`, `/senha/redefinicao`, `GET /v1/auth/eu` |
| Criar conta | `web/paginas/publico_cadastro.py` | S02 → S03 | `POST /v1/auth/cadastro`, `/confirmar-email`, `/codigo/reenvio` |
| Aceitar convite (equipe) | `web/paginas/publico_convite.py` | E01 | `POST /v1/auth/convite/aceite` |
| Ajuda | `web/paginas/ajuda.py` | S21 | nenhum; relato de acessibilidade sem rota (L19) |

"Aceitar convite" não aparece no menu público: só abre pelo link do e-mail de convite (ver lacuna L03).

### 3.2 Depois do login: página × permissão × perfil

As seções do `st.navigation` são **Atendimento**, **Equipe SEPLAG**, **Gestão** e **Conta**. Uma seção sem páginas visíveis não aparece. A Ajuda (S21) não pertence a nenhuma seção: fica no item (5) da barra lateral, como no D5.

| Seção | Página (menu) | Telas | Permissão exigida | solicitante | atendente | revisor | gestor | curador_acervo | auditor | admin |
|---|---|---|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| Atendimento | Assistente | S08–S12 | `chat:usar` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Atendimento | Minhas solicitações | S15–S17 | `solicitacao:propria` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Atendimento | Nova solicitação | S13–S14 | `solicitacao:propria` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Equipe SEPLAG | Fila de solicitações | E02, E03, E04 | `fila:ver` | | ✅ | ✅ | ✅ | | ✅ leitura | ✅ |
| Equipe SEPLAG | Painel de indicadores | E05 | `dashboard:ver` | | ✅ | ✅ | ✅ | | ✅ | ✅ |
| Equipe SEPLAG | Relatório gerencial | E06, E07 | `relatorio:gerar` | | | | ✅ | | | |
| Gestão | Acervo | E08 | `acervo:gerenciar` | | | | | ✅ | | ✅ |
| Gestão | Auditoria | E09 | `auditoria:ver` | | | | | | ✅ | ✅ |
| Gestão | Administração | E10 | `admin:gerenciar` | | | | | | | ✅ |
| Conta | Notificações | S18 | `conta:propria` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Conta | Meus dados | S19 | `conta:propria` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| — (fora das seções: item 5 da barra lateral, D5) | Ajuda | S21 | `publico` | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

Controles **dentro** das páginas também dependem de permissão (a página aparece, mas o botão não):

| Controle | Página | Permissão | Perfis |
|---|---|---|---|
| Conteúdo em claro (`dados_extraidos`) e baixar anexos | Mesa de revisão | `solicitacao:ver_conteudo` | atendente, revisor, gestor |
| Atribuir a mim, editar minuta, pedir complementação, regerar com IA | Mesa de revisão | `minuta:editar` | atendente, revisor |
| Aprovar, reprovar, pedir correção | Mesa de revisão | `minuta:aprovar` | revisor, gestor |
| Ver CPF completo | Mesa de revisão | `cpf:ver_completo` | revisor |
| Aprovar, reprovar, pedir correção do relatório | Relatório gerencial | `relatorio:aprovar` | gestor |

Pedir correção e pedir complementação: **divisão pendente** de confirmação com o professor (`docs/perguntas-professor.md`, item 1). A interface segue o contrato atual (opção "misto") e, por D1, se ajusta sozinha se a permissão mudar.

```mermaid
flowchart LR
    EU["GET /v1/auth/eu<br/>permissoes[]"] --> NAV{"Monta st.navigation"}
    NAV --> A["Atendimento<br/>Assistente · Minhas solicitações · Nova solicitação<br/>(chat:usar · solicitacao:propria)"]
    NAV --> EQ["Equipe SEPLAG<br/>Fila (fila:ver) · Painel (dashboard:ver)<br/>Relatório gerencial (relatorio:gerar)"]
    NAV --> GS["Gestão<br/>Acervo (acervo:gerenciar) · Auditoria (auditoria:ver)<br/>Administração (admin:gerenciar)"]
    NAV --> CT["Conta<br/>Notificações · Meus dados<br/>(conta:propria)"]
    EU -- "aceites_pendentes não vazio" --> AC["S07 Aceite dos termos<br/>(único destino até aceitar)"]
```

### 3.3 Conferência dos 3 cliques (RNF-UX-04)

| Ação principal | Caminho | Cliques |
|---|---|:-:|
| Fazer uma pergunta | Assistente (página inicial) → digitar → Enter | 1 |
| Abrir solicitação a partir do chat | botão "Abrir solicitação formal" na resposta → "Revisar pedido" → "Enviar solicitação" | 3 |
| Ver resposta aprovada | Minhas solicitações → linha do protocolo | 2 |
| Complementar | Sino → "Complementar ‹protocolo›" na notificação `complementacao_pedida` (abre direto a etapa S17, `?protocolo=…&etapa=complementar`) → "Enviar complementação"; ou Minhas solicitações → "Complementar ‹protocolo›" no cartão "Precisa da sua ação" (S17 direto) → "Enviar complementação" | 3 |
| Revisar uma minuta | Fila (página inicial da equipe) → linha → "Aprovar" → confirmar | 3 |
| Ver o painel | Painel de indicadores | 1 |
| Gerar relatório | Relatório gerencial → "Gerar minuta" → confirmar período | 3 |

## 4. Fluxos do solicitante

### 4.1 Entrada: boas-vindas, cadastro, login e 2FA (RF29, RF13, RF14, RF15)

```mermaid
flowchart TD
    A([Abre o site]) --> S01["S01 Boas-vindas<br/>o que o assistente faz e não faz · cartões SEP01–SEP10<br/>perguntas de exemplo · aviso de protótipo · privacidade"]
    S01 -- "Criar conta" --> S02["S02 Criar conta<br/>nome · CPF · e-mail · senha forte (medidor) · aceite dos termos"]
    S01 -- "Entrar" --> S04["S04 Entrar<br/>CPF ou e-mail + senha"]
    S01 -- "pergunta de exemplo" --> S04
    S02 -- "POST /v1/auth/cadastro → 202" --> S03["S03 Confirmar e-mail<br/>código de 6 dígitos"]
    S02 -- "422" --> S02E["Erros por campo<br/>(CPF inválido, senha fraca...)"] --> S02
    S03 -- "POST /v1/auth/confirmar-email → 204" --> OK1["Conta ativada<br/>'Agora é só entrar.'"] --> S04
    S03 -- "401 código errado ou vencido" --> S03
    S03 -- "Reenviar (após 60 s)" --> R1["POST /v1/auth/codigo/reenvio"] --> S03
    S04 -- "POST /v1/auth/login → etapa 2fa" --> S05["S05 Código de verificação<br/>enviado para m***@exemplo.gov.br"]
    S04 -- "etapa concluido (F1, sem 2FA)" --> EU
    S04 -- "401 genérico" --> S04
    S04 -- "429 bloqueio" --> BL["Aviso de bloqueio temporário<br/>com tempo de espera (Retry-After)"] --> S04
    S04 -- "Esqueci minha senha" --> S06["S06 Recuperar senha<br/>login → código → nova senha"]
    S06 -- "204" --> S04
    S05 -- "POST /v1/auth/2fa → tokens" --> EU["GET /v1/auth/eu"]
    S05 -- "401" --> S05
    EU -- "aceites_pendentes vazio" --> HOME{"Página inicial (D4)"}
    EU -- "aceites_pendentes" --> S07["S07 Aceite dos termos<br/>POST /v1/meus-dados/consentimentos"] --> HOME
    HOME -- "só permissões de atendimento" --> S08["S08 Assistente"]
    HOME -- "fila:ver" --> E02["E02 Fila"]
```

Observações:
- O cadastro, o reenvio e a recuperação **não dizem se o CPF ou e-mail já existe** (contrato: sem enumeração). O microtexto segue isso: "Se os dados estiverem corretos, você vai receber um código no e-mail informado."
- A pergunta de exemplo clicada na S01 é guardada em `st.session_state` e aparece já escrita no chat depois do login (o usuário só aperta Enter).
- Sessão expirada no meio do uso (401 depois do refresh falhar) → volta para S04 com aviso, e a página de origem é lembrada para depois do login.

### 4.2 Chat (RF06, RF16, RF17, RF18, RF26, RN06, RN07, RN11, RN13)

```mermaid
flowchart TD
    S08["S08 Assistente<br/>barra lateral: + Nova conversa · histórico"] --> NC{"Conversa aberta?"}
    NC -- "não" --> V["Estado vazio<br/>saudação + pílulas + sugestões"]
    NC -- "sim" --> H["GET /v1/conversas/{id}/mensagens"]
    V --> P["Escolhe até 3 pílulas (st.pills)<br/>ou nenhuma: o classificador infere"]
    H --> P
    P --> IN{"Como pergunta?"}
    IN -- "digita" --> TX["st.chat_input"]
    IN -- "fala" --> AU["Popover 'Falar': st.audio_input"] --> TR["POST /v1/audio/transcricao"] --> ED["Texto editável<br/>'Confira o que entendemos'"] --> TX
    IN -- "anexa" --> AN["st.chat_input com arquivos<br/>POST /v1/anexos (≤ 4 MB, até 5)"] --> TX
    TX --> C0{"Primeira mensagem<br/>de conversa nova?"}
    C0 -- "sim" --> CC["POST /v1/conversas<br/>(título gerado depois pelo LLM)"] --> MSG
    C0 -- "não" --> MSG["POST /v1/conversas/{id}/mensagens<br/>Accept: text/event-stream"]
    MSG --> ST["st.write_stream<br/>inicio → delta... → citacoes → fim"]
    ST --> R{"Evento fim"}
    R -- "teve_evidencia" --> OK["Resposta + citações [n] clicáveis<br/>aviso 'norma revogada' quando revogado"]
    R -- "oferta_solicitacao" --> NF["'Não encontrei isso nas fontes oficiais...'<br/>+ botão Abrir solicitação formal"]
    R -- "bloqueada_por_guardrail" --> BG["Resposta segura padrão<br/>(sem detalhar o motivo)"]
    ST -- "evento erro / 5xx / LLM fora" --> ER["'O assistente está indisponível agora.'<br/>Tentar de novo · Abrir solicitação formal"]
    OK --> ACT["Ouvir (POST /v1/audio/sintese)<br/>Copiar · Sim, ajudou / Não ajudou com motivo (PUT .../feedback)"]
    NF --> ACT
    OK -- "Abrir solicitação formal" --> S13["S13 Nova solicitação<br/>serviço = servico_sugerido · conversa_id"]
    NF --> S13
```

Gestão de conversas (barra lateral, RF16):

```mermaid
flowchart LR
    L["Histórico<br/>GET /v1/conversas<br/>fixadas primeiro"] --> M["Opções desta conversa<br/>(um st.popover, só a conversa aberta)"]
    M --> RN["Renomear<br/>PATCH titulo"]
    M --> FX["Fixar / Desafixar<br/>PATCH fixada"]
    M --> AR["Arquivar<br/>PATCH arquivada=true"]
    M --> EX["Excluir<br/>st.dialog de confirmação<br/>DELETE /v1/conversas/{id}"]
    L --> AQ["Ver arquivadas<br/>GET /v1/conversas?arquivadas=true"] --> DA["Desarquivar<br/>PATCH arquivada=false"]
```

Regras de interface ligadas a regras de negócio:
- O assistente se apresenta como **assistente virtual** na saudação (RN13).
- Pergunta sobre andamento (SEP10) só mostra protocolos **do próprio usuário** (RN11); a interface não oferece campo para digitar protocolo de outra pessoa.
- Citação com `revogado = true` mostra a etiqueta ":material/history: Norma revogada — contexto histórico" (RN07).
- Mudar as pílulas de uma conversa já aberta grava em `PATCH /v1/conversas/{id}` (`tags`).

### 4.3 Abrir solicitação formal (RF01, RF02, RN01, RN02, RN05)

```mermaid
flowchart TD
    O1["Do chat: 'Abrir solicitação formal'"] --> S13
    O2["Menu: Nova solicitação"] --> S13
    O3["Boas-vindas: cartão de serviço<br/>com solicitação formal"] --> S13
    S13["S13 Nova solicitação<br/>1 Serviço (só aceita_solicitacao_formal)<br/>2 Descrição (≥ 20 caracteres)<br/>3 Campos do serviço<br/>4 Anexos obrigatórios e opcionais"] --> UP["Cada anexo: POST /v1/anexos<br/>mostra nome, tamanho, situação"]
    UP --> S13
    S13 --> RV["Revisar antes de enviar<br/>(resumo do pedido)"]
    RV -- "Enviar solicitação" --> POST["POST /v1/solicitacoes<br/>Idempotency-Key gerada ao abrir o formulário"]
    POST -- "201" --> S14["S14 Protocolo criado<br/>SEPLAG-2026-000123 · e-mail de confirmação"]
    POST -- "422" --> S13
    POST -- "409 em andamento" --> WAIT["'Estamos registrando seu pedido...'<br/>repete com a mesma chave"] --> POST
    S14 --> S16["S16 Detalhe do protocolo"]
    S14 --> S08["Voltar ao Assistente"]
```

- A `Idempotency-Key` é criada uma vez por formulário. Clicar duas vezes em "Enviar" ou perder a conexão não cria dois protocolos.
- Serviço sem solicitação formal (`aceita_solicitacao_formal = false`) não aparece no seletor. Se vier do chat com um serviço assim, a tela explica e mostra os canais oficiais (`Servico.canais_oficiais`).
- "Sem fonte, sem serviço" (§2): a lista vem de `GET /v1/servicos`; a interface não tem lista fixa.

### 4.4 Minhas solicitações, detalhe, complementação e cancelamento (RF19, RN02, RN03, RN08, RF28)

```mermaid
flowchart TD
    S15["S15 Minhas solicitações<br/>GET /v1/solicitacoes<br/>filtro por situação"] -- "clica na linha" --> S16["S16 Detalhe<br/>GET /v1/solicitacoes/{protocolo}<br/>linha do tempo · pendências · anexos"]
    S16 --> Q{"situacao"}
    Q -- "aguardando_complementacao" --> S17["S17 Complementar<br/>texto · campos · anexos<br/>prazo em destaque"]
    S17 -- "POST .../complementacao (Idempotency-Key)" --> S16
    Q -- "respondida" --> RESP["Resposta aprovada<br/>minuta_resposta + fontes + pendências públicas"]
    RESP --> EXP["Baixar resposta em PDF<br/>GET .../resposta/exportacao (RF28, prioridade C)"]
    Q -- "recebida ou aguardando_complementacao" --> CAN["Cancelar solicitação<br/>st.dialog → POST .../cancelamento"]
    CAN --> S16
    Q -- "cancelada_por_decurso" --> RE["Explica o decurso de prazo (RN03)<br/>'Abrir nova solicitação' (ver lacuna L05)"]
    Q -- "demais situações" --> AN["'Em análise' — sem minuta (RF19)"]
```

- **O solicitante nunca vê minuta não aprovada** (RF19, RF10). A única resposta exibida é `SolicitacaoDetalhe.resposta` (`RespostaPublicada`, só campos públicos da versão aprovada). Nenhuma tela do solicitante chama `/v1/revisao/*`.
- A linha do tempo usa `EventoLinhaTempo` (sem nome de servidor, sem minuta) e os rótulos públicos da seção 6.1.

### 4.5 Notificações (RF21, RF22)

```mermaid
flowchart LR
    SINO["Sino na barra lateral<br/>GET /v1/notificacoes?nao_lidas=true&por_pagina=1<br/>(usa o campo nao_lidas)"] -- "clique" --> S18["S18 Notificações<br/>GET /v1/notificacoes"]
    S18 -- "clica num item" --> LID["PUT /v1/notificacoes/{id}/leitura"]
    LID -- "tem protocolo" --> S16["S16 Detalhe do protocolo<br/>(ou E03 para a equipe)"]
    LID -- "relatorio_pronto_revisao" --> E06["E06 Relatório gerencial<br/>(lista; E07 direto só após L14)"]
    S18 -- "aba Preferências de e-mail" --> PR["GET/PUT /v1/notificacoes/preferencias<br/>código 2FA sempre ligado"]
```

- O contador do sino é atualizado ao trocar de página (o Streamlit não tem push). Não há atualização automática em segundo plano.
- Destino da notificação por tipo: `complementacao_pedida`, `complementacao_prazo_d2` → direto a etapa S17 (`?protocolo=…&etapa=complementar`; se a situação já não for `aguardando_complementacao`, abre S16); `solicitacao_recebida`, `resposta_aprovada`, `solicitacao_cancelada_decurso` → S16; `minuta_sla_d2`, `minuta_sla_vencida` → E03; `relatorio_pronto_revisao` → E06 (lista do Relatório gerencial), porque `Notificacao` não traz o id do relatório; passa a abrir E07 direto quando a lacuna L14 for resolvida; `codigo_2fa` → sem destino (só informativo).

### 4.6 Meus dados — LGPD (RF25, RNF-LGPD-04, RNF-LGPD-05)

```mermaid
flowchart TD
    S19["S19 Meus dados<br/>GET /v1/meus-dados"] --> T1["Aba Meus dados<br/>nome · CPF mascarado · e-mail · telefone"]
    T1 -- "Corrigir" --> PA["PATCH /v1/meus-dados"]
    S19 --> T2["Aba Baixar meus dados<br/>GET /v1/meus-dados/exportacao → st.download_button (JSON)"]
    S19 --> T3["Aba Consentimentos<br/>GET /v1/meus-dados/consentimentos"]
    T3 -- "Revogar" --> RV["st.dialog explica o efeito<br/>POST .../{id}/revogacao"]
    RV --> AV["Próximo uso pede novo aceite (S07)"]
    S19 --> T4["Aba Quem acessou meus dados<br/>GET /v1/meus-dados/acessos"]
    S19 --> T5["Aba Excluir minha conta<br/>st.dialog + senha<br/>POST /v1/meus-dados/exclusao → 202"]
    T5 -- "409 pedido já aberto" --> T5
```

## 5. Fluxos da equipe SEPLAG

### 5.1 Entrada da equipe (RF23, RF14)

```mermaid
flowchart TD
    ADM["Admin convida (E10)<br/>POST /v1/admin/convites"] --> MAIL["E-mail com link do convite"]
    MAIL --> E01["E01 Aceitar convite<br/>define senha forte + aceite dos termos<br/>POST /v1/auth/convite/aceite"]
    E01 -- "204" --> S04["S04 Entrar"] --> S05["S05 Código 2FA"] --> EU["GET /v1/auth/eu"]
    E01 -- "404 convite inválido / 409 já usado" --> MSG["'Este convite não vale mais.<br/>Peça um novo ao administrador.'"]
    EU --> D4{"Página inicial (D4)"}
    D4 -- "fila:ver<br/>(atendente, revisor, gestor, auditor, admin)" --> E02["E02 Fila"]
    D4 -- "só acervo:gerenciar<br/>(curador_acervo)" --> E08["E08 Acervo"]
```

Não há autocadastro de servidor interno (RF23). A página "Criar conta" sempre cria `solicitante`.

### 5.2 Fila com SLA (RF20, RN04)

```mermaid
flowchart TD
    E02["E02 Fila<br/>GET /v1/revisao/fila<br/>ordem: prazo_sla crescente (vencidas primeiro)"] --> F["Filtros: situação · serviço · faixa de SLA · 'Só as minhas'"]
    F --> E02
    E02 -- "Atribuir a mim (minuta:editar)" --> AT["PUT /v1/revisao/{protocolo}/atribuicao"] --> E02
    E02 -- "clica na linha" --> E03["E03 Mesa de revisão<br/>?protocolo=SEPLAG-2026-000123"]
```

- Solicitante sempre mascarado na fila, para todos os perfis (`solicitante_mascarado`).
- `auditor` vê a fila **só para leitura**: sem "Atribuir a mim" e, na mesa, sem ações.

### 5.3 Mesa de revisão (RF09, RF10, RF20, RN08, RN10)

```mermaid
flowchart TD
    E03["E03 Mesa de revisão<br/>GET /v1/revisao/{protocolo}"] --> COL["Esquerda: pedido, dados extraídos, anexos, verificações, alertas<br/>Direita: minuta editável + fontes citadas"]
    COL --> TAB["Abas: Minuta · Fontes · Dicionário · Versões e diferenças · Histórico"]
    TAB -- "Versões" --> DF["GET .../versoes · GET .../diff?de=&para=<br/>st.code(language='diff')"]
    COL -- "Salvar nova versão (minuta:editar)" --> NV["POST .../versoes (versao_base = atual)<br/>você vira o último editor"]
    NV -- "409 edição concorrente" --> CONF["'Alguém salvou uma versão nova enquanto você editava.'<br/>Ver diferenças · Recarregar"]
    NV --> E03
    COL --> DEC{"Ações"}
    DEC -- "Aprovar (minuta:aprovar)<br/>desabilitado se pode_aprovar = false" --> AP["st.dialog: confirma versão N<br/>'A resposta será publicada ao solicitante.'<br/>POST .../decisao {aprovar}"]
    AP -- "200 situacao=respondida" --> FIM["Toast 'Resposta publicada' · volta à fila"]
    AP -- "403 segregação" --> SEG["'Você editou a última versão.<br/>Peça a outro revisor ou ao gestor.'"]
    DEC -- "Reprovar (minuta:aprovar)" --> RP["st.dialog com justificativa obrigatória<br/>POST .../decisao {reprovar}"]
    DEC -- "Pedir correção (minuta:aprovar — pendente)" --> CO["st.dialog com justificativa obrigatória<br/>POST .../decisao {corrigir}"]
    RP --> EC["situacao = em_correcao"]
    CO --> EC
    EC --> NEXT{"Próximo passo (minuta:editar)"}
    NEXT -- "Editar" --> NV
    NEXT -- "Regerar com IA" --> RG["st.dialog com orientação opcional<br/>POST .../reprocessamento → 202 em_processamento"]
    DEC -- "Pedir complementação (minuta:editar — pendente)" --> PC["st.dialog: pendências + mensagem ao solicitante<br/>POST .../complementacao → aguardando_complementacao"]
    COL -- "Ver CPF completo (cpf:ver_completo)" --> CPF["st.dialog com motivo (≥ 10 caracteres)<br/>POST .../solicitante/cpf<br/>CPF só na tela, não vai para session_state"]
    COL -- "Baixar anexo (solicitacao:ver_conteudo)" --> DL["GET .../anexos/{id}/conteudo<br/>aviso: 'O download fica registrado.'"]
    E03 -- "situacao = erro_processamento" --> RT["Tentar processar de novo (minuta:editar)<br/>POST .../reprocessamento"]
```

Regras de interface:
- O botão **Aprovar** segue `ItemRevisao.pode_aprovar`. Quando `false`, ele fica desabilitado e **o motivo aparece em texto logo antes dos botões** (`motivo_nao_pode_aprovar`), sem depender de tooltip (botão desabilitado não recebe foco). O domínio verifica de novo (o 403 de segregação também é tratado).
- Ações só aparecem na situação em que o domínio as aceita (ver §10 dos requisitos): decisões e complementação em `aguardando_revisao`; editar e regerar em `em_correcao`; editar também em `aguardando_revisao`; retentativa em `erro_processamento`. Em outras situações, a mesa fica em modo leitura com o aviso "Nada a decidir nesta situação".
- Alertas do dicionário (`possivel_injecao_prompt`, `duplicidade`) aparecem no topo com ícone + texto, antes da minuta.
- Conteúdo do pedido e dos anexos é exibido como texto, nunca como HTML/Markdown interpretado (RNF-SEG-08).

### 5.4 Painel de indicadores (RF07)

```mermaid
flowchart LR
    E05["E05 Painel<br/>filtros globais: período · serviço · situação"] --> RS["GET /v1/dashboard/resumo<br/>KPIs do topo + §8.3"]
    E05 --> VZ["GET /v1/dashboard/visualizacoes/{G1..G6, T1..T6}"]
    VZ --> GR["Gráfico (st.altair_chart) + resumo em texto sempre visível<br/>+ 'Dados do gráfico (tabela)' + definição e denominador"]
    VZ --> TB["Tabela st.table (até 50 linhas) + Baixar CSV"]
    E05 -- "gestor: Gerar relatório com estes filtros" --> E06["E06 Relatório gerencial"]
```

Sem filtros, o período é **os últimos 30 dias** em America/Cuiaba (contrato). O período efetivo de `filtros` é sempre mostrado acima dos gráficos.

### 5.5 Relatório gerencial (RF08, RF09, RN09)

```mermaid
flowchart TD
    E06["E06 Relatório gerencial<br/>GET /v1/relatorios"] -- "Gerar minuta" --> GEN["st.dialog: período e filtros<br/>POST /v1/relatorios (Idempotency-Key)"]
    GEN -- "201" --> E07
    GEN -- "409 em andamento" --> W["st.status 'Gerando a minuta...'<br/>repete com a mesma chave após Retry-After"] --> GEN
    E06 -- "clica na linha" --> E07["E07 Revisão do relatório<br/>GET /v1/relatorios/{id}"]
    E07 --> VIEW["Texto (Markdown) · snapshot e indicadores usados<br/>alertas do validador · versões e diferenças"]
    E07 -- "Editar texto" --> ED["POST .../versoes → validador roda de novo"] --> E07
    E07 -- "Aprovar (relatorio:aprovar)" --> AP["st.dialog → POST .../decisao {aprovar}<br/>situação aprovado (final)"]
    AP --> EXP["Exportar Markdown / PDF<br/>GET .../exportacao?formato="]
    E07 -- "Reprovar" --> RP["justificativa → reprovado"] --> RG["Regerar<br/>POST .../regeracao"] --> E07
    E07 -- "Pedir correção" --> CO["justificativa → em_correcao"] --> ED
    CO --> RG
```

- Aviso fixo na E07: **"Aprovar este relatório não aprova nenhuma solicitação individual."** (RN09).
- Alerta `numero_fora_do_snapshot` aparece no topo, em destaque, com o texto "Há números no texto que não estão nos dados de origem. Confira antes de aprovar."

### 5.6 Curadoria do acervo (RF24) — **pendente de contrato (issue #78)**

```mermaid
flowchart TD
    E08["E08 Acervo<br/>(acervo:gerenciar — curador_acervo, admin)"] --> L["Lista de documentos<br/>título · órgão · tipo · vigência · situação · autorizado · serviços"]
    L --> F["Filtros: serviço · vigência · autorizado · trecho verificado"]
    L -- "clica" --> D["Detalhe: metadados do §9 · versões · chunks<br/>trechos do Gemini verificados ou não"]
    D -- "Autorizar / Desautorizar" --> AU["st.dialog com justificativa<br/>(gera audit.evento)"]
    D -- "Reindexar" --> RI["st.dialog: 'A busca do assistente vai usar a nova versão.'"]
    E08 --> PS["Aba Perguntas sem evidência<br/>pergunta mascarada · tag · frequência · última ocorrência"]
```

Todas as chamadas desta tela dependem das rotas da tag `acervo` da issue #78 (lacuna L01). Até lá, a tela usa o MOCK do `cliente_api.py`.

### 5.7 Auditoria (RF12, RF23, RNF-SEG-12)

```mermaid
flowchart LR
    E09["E09 Auditoria<br/>(auditoria:ver — auditor, admin)"] --> F["Filtros: período · tipo · alvo (protocolo, usuário ou relatório)"]
    F --> L["GET /v1/admin/auditoria<br/>st.dataframe: quando · tipo · ator · alvo · hash"]
    L -- "seleciona linha" --> D["Detalhe (JSON sem dado pessoal)<br/>hash e hash_anterior"]
```

### 5.8 Administração (RF23)

```mermaid
flowchart TD
    E10["E10 Administração<br/>(admin:gerenciar)"] --> U["Aba Usuários<br/>GET /v1/admin/usuarios (filtro papel, status)"]
    U -- "Convidar" --> CV["st.dialog: nome · e-mail · papéis (exceto solicitante)<br/>POST /v1/admin/convites"]
    U -- "Papéis" --> PP["st.dialog: multiselect de papéis<br/>PUT /v1/admin/usuarios/{id}/papeis"]
    U -- "Ativar / Desativar" --> AD["st.dialog: 'Desativar encerra as sessões desta pessoa.'<br/>PATCH /v1/admin/usuarios/{id}"]
    E10 --> P["Aba Papéis e permissões<br/>GET /v1/admin/papeis (leitura)"]
    E10 --> S["Aba Serviços e prazos<br/>GET /v1/admin/servicos"]
    S -- "Editar" --> SE["st.dialog: ativo · prazo de complementação · SLA · prazo interno da simulação · fonte do prazo · justificativa<br/>PATCH /v1/admin/servicos/{codigo}"]
    E10 --> AU["Atalho: Auditoria (E09)"]
```

- Prazo sem fonte legal: o formulário exige marcar "Prazo interno da simulação" quando a fonte fica vazia (RN02). O texto do campo explica isso.

## 6. Como a interface mostra situações e prazos

Nenhuma situação nova é criada aqui: são **rótulos** para os valores exatos do contrato. Cor nunca é o único sinal (ícone + texto sempre).

### 6.1 Situação da solicitação — visão do solicitante (S15, S16)

O solicitante não pode receber decisão não aprovada (RF06, RF19). Por isso as situações internas da revisão aparecem com um rótulo neutro.

| `situacao` | Rótulo para o solicitante | Ícone | Texto de apoio |
|---|---|---|---|
| `recebida` | Recebida | `:material/inbox:` | Recebemos seu pedido. |
| `em_processamento` | Em análise | `:material/hourglass_top:` | Estamos analisando seu pedido. |
| `aguardando_revisao` | Em análise | `:material/hourglass_top:` | Estamos analisando seu pedido. |
| `em_correcao` | Em análise | `:material/hourglass_top:` | Estamos analisando seu pedido. |
| `reprovada` | Em análise | `:material/hourglass_top:` | Estamos analisando seu pedido. |
| `erro_processamento` | Em análise | `:material/hourglass_top:` | Estamos analisando seu pedido. |
| `aprovada` | Em análise | `:material/hourglass_top:` | Estamos analisando seu pedido. |
| `aguardando_complementacao` | Precisa da sua ação | `:material/assignment_late:` | Falta uma informação. Envie até DD/MM/AAAA. |
| `respondida` | Respondida | `:material/task_alt:` | Sua resposta está pronta. |
| `cancelada` | Cancelada por você | `:material/cancel:` | Você cancelou este pedido. |
| `cancelada_por_decurso` | Encerrada por falta de complementação | `:material/event_busy:` | O prazo para enviar a informação terminou. |

`aprovada` aparece como "Em análise" porque, pelo contrato, aprovar e publicar acontecem na mesma transação; se algum dia a solicitação ficar parada em `aprovada`, a resposta ainda não foi publicada. **Validar com o Núcleo** se a API já devolve a linha do tempo do solicitante com esses eventos agrupados (ver seção 9, V1).

### 6.2 Situação da solicitação — visão da equipe (E02, E03)

A equipe vê o nome técnico, com rótulo legível: `recebida` "Recebida", `em_processamento` "Em processamento", `aguardando_revisao` "Aguardando revisão", `aprovada` "Aprovada", `respondida` "Respondida", `aguardando_complementacao` "Aguardando complementação", `erro_processamento` "Erro no processamento", `reprovada` "Reprovada", `em_correcao` "Em correção", `cancelada_por_decurso` "Cancelada por decurso", `cancelada` "Cancelada".

### 6.3 Faixa de SLA (`FaixaSla`, RN04)

| `faixa_sla` | Rótulo | Ícone | Cor (token do design system) |
|---|---|---|---|
| `no_prazo` | No prazo | `:material/schedule:` | sucesso |
| `vence_d2` | Vence em até 2 dias | `:material/warning:` | atenção |
| `vencida` | Prazo vencido | `:material/error:` | erro |

### 6.4 Situação do relatório (`SituacaoRelatorio`)

`aguardando_revisao` "Aguardando revisão" (`:material/rate_review:`), `em_correcao` "Em correção" (`:material/edit_note:`), `aprovado` "Aprovado" (`:material/verified:`), `reprovado` "Reprovado" (`:material/block:`).

## 7. Tratamento transversal de erros

Implementado uma vez em `web/cliente_api.py` e num componente de mensagem. Todos os textos são acionáveis (dizem o que fazer).

| Resposta da API | Comportamento | Mensagem (padrão) |
|---|---|---|
| 401 `nao-autenticado` | Tenta `POST /v1/auth/refresh` uma vez. Se falhar, apaga só os tokens (o rascunho digitado fica em `session_state`, wireframes §1.5 item 14) e vai para S04 lembrando a página. | "Sua sessão terminou. Entre de novo para continuar: o que você digitou nesta página foi guardado." |
| 403 `sem-permissao` | Mostra o estado "sem permissão" da tela (seção 8). Não mostra a permissão técnica ao solicitante. | "Você não tem acesso a esta área. Se precisar, fale com o administrador." |
| 403 `segregacao-de-funcoes` | Mantém a mesa aberta; mostra o aviso junto do botão Aprovar. | `detail` da API: "Quem editou a última versão não pode aprová-la. Peça a outro revisor ou ao gestor." |
| 403 `aceite-pendente` | Vai para S07. | "Há uma nova versão dos termos de uso. Leia e aceite para continuar." |
| 404 | Estado "não encontrado" da tela. Não diz se o recurso existe de outra pessoa. | "Não encontramos este item na sua conta. Confira o número do protocolo." |
| 409 `transicao-invalida` | Recarrega a tela e mostra a situação atual (`situacao_atual`). Mesmo `type` do 409 de versão (L20): ver a regra da linha abaixo. | "Este pedido mudou de situação enquanto você trabalhava. Os dados foram atualizados." |
| 409 de versão (edição concorrente) | Oferece ver diferenças e recarregar; o texto digitado fica no campo. Até a L20: se `situacao_atual` for igual à situação carregada na tela, é edição concorrente; se for diferente, é transição inválida (linha acima). | "Alguém salvou uma versão nova enquanto você editava. Seu texto foi mantido aqui." |
| 409 `em-andamento` (idempotência) | Espera `Retry-After` e repete com a mesma chave, com `st.status`. | "Ainda estamos registrando. Não feche esta página." |
| 413 (com ou sem corpo) | Remove o arquivo da lista. | "Este arquivo passa de 4 MB. Envie um arquivo menor ou divida em partes." |
| 422 | Mostra cada erro de `erros[]` abaixo do campo correspondente e um resumo no topo com links para os campos. | `detail` + mensagem por campo. |
| 422 `tipo-arquivo-nao-permitido` | Remove o arquivo. | "Este tipo de arquivo não é aceito. Use PDF, imagem (PNG/JPG), Word, Excel, CSV, JSON ou áudio." |
| 422 `texto-longo-para-audio` | Esconde o botão Ouvir dessa mensagem. | "Esta resposta é longa demais para ouvir. Leia o texto ou use o leitor de tela." |
| 429 | Desabilita a ação até `Retry-After`. | "Muitas tentativas seguidas. Tente de novo em N segundos." |
| 5xx, sem conexão, timeout | Estado de erro com "Tentar de novo". No chat, oferece abrir solicitação (RNF-QUA-06). | "Não conseguimos falar com o servidor agora. Tente de novo em instantes. Código para suporte: 0b8f3c2e. Informe este código em Ajuda." |

## 8. Estados de cada tela

Padrões visuais (detalhados em [`wireframes.md` §1.4](wireframes.md#14-padrões-de-estado)):
- **Carregando:** `st.spinner` com texto do que está acontecendo, ou `st.status` em etapas longas (gerar relatório, enviar anexos). Nunca tela em branco.
- **Vazio:** `st.info` com explicação + próxima ação (botão).
- **Erro:** `st.error` com causa em linguagem simples + ação ("Tentar de novo") + código para suporte quando técnico.
- **Sem permissão:** a página não aparece no menu (D1). Se aberta por link antigo, mostra `st.warning` "Você não tem acesso a esta área" + botão "Ir para a página inicial".

| Tela | Vazio | Carregando | Erro | Sem permissão |
|---|---|---|---|---|
| S01 Boas-vindas | Catálogo vazio: "Os serviços estão sendo atualizados. Você ainda pode conversar com o assistente." | Cartões em `st.spinner` "Carregando serviços..." | Falha no `GET /v1/servicos`: mostra o texto fixo da página sem cartões + "Tentar de novo". | Não se aplica (pública). Usuário logado vai para a página inicial. |
| S02 Criar conta | Formulário em branco com dicas de cada campo. | Botão desabilitado + "Criando sua conta...". | 422 por campo; 5xx genérico. | Não se aplica (pública). Logado: "Você já está conectado." |
| S03 Confirmar e-mail | Campo de código vazio + horário a partir do qual dá para pedir outro código: "Você pode pedir outro código às 14:32." (botão Reenviar sempre ativo). | "Conferindo o código...". | 401: "Código incorreto ou vencido. Confira o e-mail ou peça um novo." 429: espera. | Sem `desafio_id` na sessão: volta para S02. |
| S04 Entrar | Campos vazios. | "Entrando...". | 401 genérico: "CPF/e-mail ou senha incorretos." 429: bloqueio com tempo. | Não se aplica. |
| S05 Código 2FA | Campo de código + "Enviamos para m***@exemplo.gov.br". | "Conferindo o código...". | 401: código incorreto; após 5 tentativas: "Peça um novo código." | Sem desafio: volta para S04. |
| S06 Recuperar senha | Campo de login. | "Enviando código..." / "Salvando nova senha...". | 401 código; 422 senha fraca. | Não se aplica. |
| S07 Aceite dos termos | Não tem estado vazio (sempre há documento pendente). | "Registrando seu aceite...". | Falha: "Não conseguimos registrar. Tente de novo." | Sem pendência: vai para a página inicial. |
| S08 Assistente (vazio) | Saudação, pílulas e 3 sugestões de pergunta. Histórico vazio: "Suas conversas vão aparecer aqui." | Histórico com `st.spinner`; envio com mensagem "Pensando…" até o primeiro `delta`. | Lista de conversas falhou: "Não conseguimos carregar suas conversas." + Tentar de novo (o chat novo continua usável). | Sem `chat:usar`: estado padrão sem permissão. |
| S09 Resposta | Não se aplica. | Streaming visível; citações aparecem ao final. "Gerando áudio..." no Ouvir. | Evento `erro` ou 5xx no meio: mantém o texto parcial, avisa "A resposta foi interrompida" + Tentar de novo + Abrir solicitação formal. | Conversa de outra pessoa (404): "Conversa não encontrada." + Nova conversa. |
| S10 Áudio e anexos | Sem áudio gravado: botão "Transcrever" desabilitado. | "Transcrevendo seu áudio..." / "Enviando arquivo (1 de 3)...". | 413, 422 tipo, 429 (10 uploads/h), transcrição falhou: "Não entendemos o áudio. Tente gravar de novo em lugar silencioso ou digite." | Sem `chat:usar`/`solicitacao:propria`: botões não aparecem. |
| S11 Sem evidência | É o próprio "vazio" do RAG: mensagem "não encontrei" + oferta de solicitação. | — | — | — |
| S12 Gerenciar conversa | Arquivadas vazias: "Nenhuma conversa arquivada." | Ação com `st.spinner` curto; `st.toast` ao concluir. | Falha: `st.toast` de erro e estado anterior mantido. | 404: remove da lista. |
| S13 Nova solicitação | Catálogo sem serviço com solicitação formal: "No momento, nenhum serviço aceita pedido formal por aqui." + canais oficiais. | "Enviando arquivos..." e "Registrando sua solicitação...". | 422 por campo; 409 em andamento; 5xx: dados do formulário preservados. | Sem `solicitacao:propria`: padrão. |
| S14 Protocolo criado | Não se aplica. | Não se aplica. | Não se aplica (só abre após 201). | — |
| S15 Minhas solicitações | "Você ainda não abriu nenhuma solicitação. Para pedidos formais, use 'Nova solicitação' ou pergunte ao assistente." + botões. Filtro sem resultado: "Nenhuma solicitação nesta situação." + Limpar filtro. | `st.spinner` "Carregando suas solicitações...". | "Não conseguimos carregar suas solicitações." + Tentar de novo. | Padrão. |
| S16 Detalhe | Sem pendências: seção oculta. Sem resposta: "A resposta aparece aqui quando a análise terminar." | `st.spinner`. | 404: "Não encontramos este protocolo na sua conta." + Voltar para a lista. | Padrão. |
| S17 Complementar | Campos vazios com as pendências listadas acima. | "Enviando sua complementação...". | 409 (prazo venceu ou situação mudou): "Não é mais possível complementar este pedido." + recarrega. 422 por campo. | Padrão. |
| S18 Notificações | "Você não tem notificações." Filtro não lidas vazio: "Tudo lido por aqui." | `st.spinner`. | "Não conseguimos carregar as notificações." Sino mostra só o ícone, sem número. | Padrão. |
| S19 Meus dados | Consentimentos vazios (não deveria ocorrer): "Nenhum aceite registrado." Acessos vazios: "Nenhum acesso registrado." | `st.spinner`; exportação com "Preparando o arquivo...". | 422 (correção), 401 senha incorreta na exclusão, 409 exclusão já pedida: "Seu pedido de exclusão já está em andamento." | Padrão. |
| S20 Acessibilidade | Não se aplica (valores padrão). | Não se aplica (local). | Não se aplica. | Disponível para todos, inclusive antes do login. |
| S21 Ajuda | Canais oficiais sem fonte no acervo: "Os canais oficiais aparecem aqui quando estiverem no acervo com fonte." | Envio do relato: "Enviando seu relato…". | Relato vazio: "Conte o que aconteceu para enviar o relato."; envio: padrão da seção 7. Enquanto a L19 estiver aberta, o envio é MOCK e a tela avisa: "Neste momento, o relato fica só neste protótipo de teste." | Não se aplica (pública, todos os perfis, inclusive antes do login). |
| E01 Aceitar convite | Sem token no link: "Abra esta página pelo link do e-mail de convite." | "Ativando sua conta...". | 404/409: "Este convite não vale mais. Peça um novo ao administrador." 422 senha. | Logado: "Saia da conta atual para aceitar o convite." |
| E02 Fila | "Nenhuma solicitação na fila. Bom trabalho!" Com filtros: "Nenhum item com estes filtros." + Limpar filtros. | `st.spinner` "Carregando a fila...". | "Não conseguimos carregar a fila." + Tentar de novo. | Sem `fila:ver`: padrão. `auditor`: aviso "Modo leitura" no topo. |
| E03 Mesa de revisão | Sem fontes: aviso "Esta minuta não tem fontes citadas. Confira antes de decidir." Sem anexos: "Nenhum anexo." | `st.spinner` "Abrindo a solicitação..."; ações com spinner no botão. | 404; 409 concorrência; 403 segregação (seção 7). | Sem `solicitacao:ver_conteudo`: dados mascarados com aviso "Dados mascarados para o seu perfil" e anexos só com metadados. Sem `minuta:*`: barra de ações oculta, aviso "Modo leitura". |
| E04 Decisões da mesa | Não se aplica (só aparece com a mesa aberta). Situação sem ação possível: "Nada a decidir nesta situação." | Spinner no botão de confirmar do diálogo; o diálogo fica aberto até a resposta. | 403 segregação (texto junto do Aprovar, seção 7); 409 transição (recarrega a mesa); 422 justificativa curta: "Escreva pelo menos 5 caracteres."; motivo do CPF: "Explique o motivo com pelo menos 10 caracteres." | Sem `minuta:aprovar`/`minuta:editar`: botões ocultos e aviso "Modo leitura". Sem `cpf:ver_completo`: botão "Ver CPF completo" oculto. Aprovar desabilitado quando `pode_aprovar = false`, com `motivo_nao_pode_aprovar` em texto antes dos botões. |
| E05 Painel | Período sem dados: cada gráfico mostra "Sem dados neste período." e o KPI mostra "—" com "Sem base de cálculo" quando `valor = null`. | Cada visualização com seu próprio `st.spinner` (o painel carrega em partes). | Erro por visualização: só o bloco afetado mostra erro + Tentar de novo; o resto continua. 422 `fim < inicio`: mensagem no filtro. | Sem `dashboard:ver`: padrão. |
| E06 Relatório gerencial | "Nenhum relatório gerado ainda. Gere a primeira minuta a partir dos indicadores." + Gerar minuta. | Geração com `st.status` em etapas: "Calculando indicadores" → "Redigindo a minuta" → "Conferindo os números". | 409 em andamento (espera); 5xx/LLM fora: "Não foi possível gerar agora. Tente de novo em alguns minutos." | Sem `relatorio:gerar`: padrão. |
| E07 Revisão do relatório | Sem alertas: seção oculta. | `st.spinner`. | 409 transição; 409 exportação de não aprovado: "Só relatórios aprovados podem ser exportados." | Sem `relatorio:aprovar`: botões de decisão ocultos. |
| E08 Acervo | "Nenhum documento no acervo ainda. Rode a ingestão do Squad Dados." Perguntas sem evidência vazias: "Nenhuma pergunta sem evidência no período." | `st.spinner`; reindexação com `st.status`. | **Pendente (#78):** códigos de erro dependem do contrato. Padrão da seção 7. | Sem `acervo:gerenciar`: padrão. |
| E09 Auditoria | "Nenhum evento neste período." | `st.spinner`. | Padrão + 422 de filtro. | Sem `auditoria:ver`: padrão. |
| E10 Administração | Usuários: "Nenhum usuário com estes filtros." | `st.spinner`. | 409 convite para e-mail já cadastrado; 422 justificativa curta. | Sem `admin:gerenciar`: padrão. |

## 9. Itens pendentes

| # | Item | Situação | Fonte | Efeito na interface |
|---|---|---|---|---|
| P1 | Quem pode **pedir correção** e **pedir complementação** | Pendente de resposta do professor (conversa prevista para 14/12/2026) | `docs/perguntas-professor.md`, item 1; `contracts/openapi.yaml` (`revisao_decidir`, `revisao_pedir_complementacao`) | Nenhuma mudança de tela: os botões seguem a permissão (D1). Os wireframes marcam os dois botões como "pendente". |
| P2 | Hospedagem dividida | Pendente de resposta do professor | `docs/perguntas-professor.md`, item 3 | Não muda os fluxos. Pode mudar o limite de upload (hoje 4 MB por causa da Vercel). |
| P3 | Rotas de curadoria do acervo | Issue #78 aberta | `contracts/openapi.yaml` (`acervo:gerenciar` sem rotas) | E08 usa MOCK até a #78. |
| P4 | Texto do termo de uso e da política de privacidade | Sem documento no repositório | RNF-LGPD-04, RNF-LGPD-07 (`docs/lgpd/`) | S01, S02, S07 e E01 precisam do link para o texto. Usar marcador até o Squad Dados/Núcleo publicar. |
| P5 | Persona e tom de voz do assistente | A definir com o Squad IA (`ia-prompts-guardrails`) | Playbook do squad, "Interfaces com os outros squads" | Os microtextos deste documento são a proposta da Experiência; o guia final vai para `docs/ux/microtextos.md`. |

## 10. Lacunas no contrato

Encontradas ao desenhar as telas contra `contracts/openapi.yaml` v1.0.0. **Nenhuma foi corrigida aqui** (`contracts/` é do Squad Núcleo); cada uma vira rascunho de issue `tipo:handoff` para o líder.

| # | Tela | O que falta | Impacto | Sugestão (mudança compatível 1.x) |
|---|---|---|---|---|
| L01 | E08 Acervo | Nenhuma rota da tag `acervo` (listar documentos, versões, chunks, autorizar/desautorizar, reindexar, perguntas sem evidência). | Tela inteira sem backend. | Já coberto pela **issue #78**. Pedir que inclua "perguntas sem evidência" para o curador: hoje T4/G6 estão só no painel, que exige `dashboard:ver`, e o `curador_acervo` não tem essa permissão. |
| L02 | S01, S02, E01, S07 | Não há rota pública com a **versão vigente e o link** do termo de uso e da política de privacidade. `CadastroEntrada.aceite_termos` e `auth_aceitar_convite` exigem as versões, mas antes do login a web não tem de onde lê-las (`aceites_pendentes` só existe depois do login). | A web teria de fixar a versão no código e o aceite pode registrar versão errada. | `GET /v1/termos/vigentes` (`publico`) com `tipo`, `versao`, `url` ou `texto_markdown`. |
| L03 | E01 Aceitar convite | O contrato não define como o `token_convite` chega à web (formato do link do e-mail). | Sem isso, não dá para montar o link nem a tela. | Definir o link `https://<web>/?convite=<token>`; a web lê o token, **apaga da URL na hora** (`st.query_params.clear()`) e guarda em `session_state`. Validar com `nucleo-seguranca`. |
| L04 | E02/E03 Atribuição | `PUT .../atribuicao` aceita `responsavel_id`, mas não há rota para listar quem pode receber a atribuição; `GET /v1/admin/usuarios` exige `admin:gerenciar`. | Só é possível "Atribuir a mim". | `GET /v1/revisao/responsaveis` (`minuta:editar`) com id, nome de exibição e papéis. Ou manter só "Atribuir a mim" na v1 (decisão do Núcleo). |
| L05 | S16 `cancelada_por_decurso` | RN03 diz que o cidadão "pode reabrir citando o protocolo", mas `SolicitacaoEntrada` não tem campo de protocolo de origem e não há rota de reabertura. | A tela só pode sugerir "Abrir nova solicitação" sem vínculo. | Campo opcional `protocolo_origem` em `SolicitacaoEntrada` (e o domínio registra o vínculo). |
| L06 | S13 vindo do chat | O §3 da arquitetura fala em "formulário pré-preenchido pelo chat", mas o chat só devolve `servico_sugerido`. Não há rascunho de descrição nem lista de anexos já enviados na conversa. | O formulário só pré-seleciona o serviço; a web pré-preenche a descrição com a última pergunta do usuário (lado cliente). | Opcional: `GET /v1/conversas/{id}/rascunho-solicitacao` (Squad IA) com `servico`, `descricao_sugerida` e `anexo_ids`. Se não houver, a solução no cliente basta. |
| L07 | S10 Anexos no chat | `MensagemEntrada.anexo_ids` existe, mas o upload (`POST /v1/anexos`) exige `solicitacao:propria`, não `chat:usar`. Também não está claro se o agente lê o anexo no chat ou só na solicitação formal. | Hoje todos os perfis têm as duas permissões, então não quebra; mas a semântica fica confusa. | Confirmar com Núcleo e IA: o que o assistente faz com anexo no chat (extrai e responde? só guarda para a solicitação?). Documentar na descrição de `mensagens_enviar`. |
| L08 | S18 Notificações | Não há "marcar todas como lidas". | Usuário com muitas notificações precisa clicar uma a uma. | `PUT /v1/notificacoes/leitura` (todas) — prioridade baixa. |
| L09 | E10 Administração | Não há listagem nem cancelamento de **convites pendentes**; nem rotas para **tags** e **retenção** (citados em RF23 e na arquitetura §4: "serviços/tags · prazos · retenção"). | Admin não vê convites enviados nem ajusta retenção pela tela. | `GET /v1/admin/convites`, `DELETE /v1/admin/convites/{id}`; decidir se tags e retenção ficam só em `config/dominio/` (somente leitura na tela). |
| L10 | E09 Auditoria | A arquitetura §4 cita "execuções do agente · chamadas LLM" na auditoria, mas `GET /v1/admin/auditoria` devolve só `EventoAuditoria` genérico; não há rota para `audit.execucao_agente`, `audit.chamada_ferramenta` e `audit.chamada_llm` (modelo, tokens, custo, latência). | O auditor não vê custo e latência por execução (RF12, RNF-QUA-04). | `GET /v1/admin/auditoria/execucoes` e `/execucoes/{id}` (`auditoria:ver`), ou confirmar que esses dados entram como `tipo` em `audit.evento`. |
| L11 | S16 Linha do tempo | Não está escrito no contrato se `linha_do_tempo` do solicitante inclui eventos internos (`reprovada`, `em_correcao`). | Risco de expor decisão não aprovada (RF06/RF19) se a web esquecer de agrupar. | Documentar em `EventoLinhaTempo` que a API já agrupa ou omite estados internos para o solicitante, ou que a web aplica a tabela da seção 6.1. |
| L12 | S20 Acessibilidade | Preferências de fonte, contraste e leitura em voz não têm onde ser salvas. | Valem só neste navegador. | **Pendente na issue #84** (campo em `PreferenciasNotificacao` ou rota própria). Até lá, a web guarda as escolhas em `st.query_params` e avisa: "Esta página guarda suas escolhas só neste navegador até a conta salvar preferências." (wireframes S20). |
| L13 | S17 Complementar, E04 | `PedidoComplementacao.mensagem_ao_solicitante` não aparece em nenhuma resposta para o solicitante (`SolicitacaoDetalhe` não tem o campo; `EventoLinhaTempo.descricao_publica` não está ligada a ela). | O solicitante não lê a mensagem que a equipe escreveu; só vê as pendências. | Campo opcional `mensagem_complementacao` em `SolicitacaoDetalhe` (só em `aguardando_complementacao`) ou documentar que ela vira `descricao_publica` do evento. |
| L14 | S18 → E07 | `Notificacao` só tem `protocolo`; `relatorio_pronto_revisao` não traz o id do relatório. | A notificação não abre o relatório certo; até lá, abre a lista E06 (seção 4.5). | Campo opcional `relatorio_id` em `Notificacao` (ou um `destino` genérico com tipo e id). |
| L15 | S01, S08 | `Servico` não tem descrição curta nem perguntas de exemplo. RF29 pede perguntas de exemplo e a web não pode inventá-las. | Sem sugestões na boas-vindas e no chat vazio; o cartão mostra só `tipo_atendimento`. | Campos opcionais `descricao_curta` e `perguntas_exemplo[]` em `Servico`, vindos do acervo pesquisado (Squad Dados). |
| L16 | S19 Meus dados | `PATCH /v1/meus-dados` com e-mail novo devolve 202 `DesafioCodigo`, mas não há rota documentada para confirmar o código do novo e-mail (`auth_confirmar_email` é pública e "ativa a conta"). | A tela não sabe qual rota chamar para concluir a troca de e-mail. | Documentar o reuso de `POST /v1/auth/confirmar-email` ou criar `POST /v1/meus-dados/email/confirmacao` (`conta:propria`). |
| L17 | E04 Pedir complementação | `Pendencia.codigo` é texto livre, sem lista; não está dito quem define `Pendencia.prazo` (atendente ou domínio, a partir de `prazo_complementacao_dias`). | O atendente não sabe que código usar; risco de prazo digitado sem fonte (RN02). | Catálogo de códigos de pendência em `config/dominio/` exposto pela API; documentar que o prazo é calculado pelo domínio. |
| L18 | E09 Auditoria | O filtro `tipo` de `GET /v1/admin/auditoria` é texto livre, sem lista dos tipos de evento. | O auditor precisa lembrar os nomes técnicos (contra "reconhecer em vez de lembrar"). | Enum `TipoEventoAuditoria` no contrato ou `GET /v1/admin/auditoria/tipos` (`auditoria:ver`). |
| L19 | S21 Ajuda | Não há rota para receber o relato de problema de acessibilidade (texto livre + código para suporte + página de origem). | O formulário da S21 fica em MOCK; os relatos não chegam à equipe. | `POST /v1/relatos/acessibilidade` (`publico`, com limite de taxa), corpo `texto` (≤ 2000, mascarado antes de gravar), `codigo_suporte` opcional, `pagina` e `correlation_id`; resposta 202. Guardar sem dado pessoal (RNF-LGPD-03). |
| L20 | E03 Mesa de revisão, E04, E07 | O 409 de edição concorrente (`versao_base` desatualizada) e o 409 de transição inválida usam a mesma resposta `TransicaoInvalida` e o mesmo `type` (`.../transicao-invalida`). | A web não distingue com certeza "alguém salvou outra versão" de "o pedido mudou de situação"; as mensagens e as ações (ver diferenças × recarregar) são diferentes. | `type` próprio `.../versao-desatualizada` para o 409 de versão (com `versao_atual`). Até lá, a regra do cliente: se `situacao_atual` for igual à situação carregada, é edição concorrente. |
