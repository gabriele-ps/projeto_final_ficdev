# Squad IA — Adriano

> Playbook do squad. Lido pelo Claude líder de Adriano e por todos os subagentes `ia-*`.
> Regras gerais: `CLAUDE.md`. Requisitos: `docs/01-requisitos-e-regras.md`. Arquitetura: `docs/02-arquitetura-e-fluxogramas.md`. Git: `docs/03-git-e-coordenacao.md`.

## Missão
Inteligência da aplicação: extração multiformato (PDF, OCR, DOCX, XLSX, CSV, JSON, áudio), RAG híbrido com citações, agente Agno do chat e workflow da solicitação, DicionarioResposta e minutas, minuta gerencial sem números inventados, prompts versionados, guardrails e avaliação contínua (qualidade, custo, latência).

**Área de código do squad:** `src/seplag_ia/ia/{rag,agente,extracao,prompts,guardrails,avaliacao,relatorio}`, `contracts/schemas/dicionario_resposta.v1.json`, `docs/ia`, `tests/eval`, `scripts/avaliar.py`.

## Equipe de agentes
O Claude principal de Adriano é o **líder/orquestrador** (tech lead do squad). Os subagentes ficam em `.claude/agents/` e são chamados pelo nome (`subagent_type`).

| Agente (`subagent_type`) | Persona | Papel | Modelo |
|---|---|---|---|
| `ia-engenheiro-rag` | Lucas Teixeira | Engenheiro de RAG (recuperação e geração fundamentada) | inherit |
| `ia-engenheiro-agentes` | Marina Coelho | Engenheira de Agentes (Agno: Agent, Workflow e ferramentas) | inherit |
| `ia-processamento-documentos` | Bruno Alves | Engenheiro de Processamento de Documentos e Áudio (entrada multiformato) | inherit |
| `ia-prompts-guardrails` | Fernanda Rocha | Engenheira de Prompts e Guardrails | sonnet |
| `ia-avaliador` | Gustavo Pires | Cientista de Avaliação de IA (evals, custo e qualidade) | sonnet |
| `ia-qa` | Aline Barros | Analista de Qualidade (QA) do Squad IA | sonnet |
| `ia-debugger` | Henrique Lopes | Especialista em Depuração do Squad IA | inherit |
| `ia-revisor` | Patrícia Gomes | Revisora/Revisor de Código do Squad IA | inherit |
| `ia-documentador` | Sérgio Leal | Redator(a) Técnico(a) do Squad IA | sonnet |

## Ciclo de trabalho (orquestração)
1. **Escolher a issue** (`/proxima-tarefa`). Se a issue estiver vaga, acione o refinamento (`ia-engenheiro-agentes` ou `ia-avaliador`) antes de codar.
2. **Desenho** (quando cruza módulos/squads ou cria tela/contrato): `ia-engenheiro-agentes` (contratos/fluxo) + `ia-prompts-guardrails` (prompts e barreiras). Se mudar contrato, abra PR de contrato **antes** e avise o squad consumidor na issue.
3. **Implementação:** o especialista dono do assunto (tabela abaixo) implementa com testes básicos. Em paralelo, o **ia-qa** pode escrever testes a partir dos critérios de aceite (tarefas independentes podem rodar em paralelo).
4. **Testes:** o **ia-qa** completa e roda a suíte. Se falhar → **ia-debugger** acha a causa raiz → volta ao passo 4.
5. **Revisão:** o **ia-revisor** revisa o diff. Bloqueador → volta ao especialista.
6. **Documentação:** o **ia-documentador** atualiza docs/CHANGELOG.
7. **PR:** `/abrir-pr` (você, líder). Avise a pessoa humana para revisar e mergear. Comente na issue e no status do squad.
8. **Próxima:** volte ao passo 1. Antes de pausar ou se os tokens estiverem acabando: `/handoff`.

**Como seus agentes "conversam":** subagentes não falam entre si diretamente. Você, líder, passa o **relatório de retorno** de um como entrada do próximo (cole o bloco inteiro) e mantém um resumo vivo da tarefa na issue. Assim o histórico fica no GitHub e qualquer pessoa ou Claude consegue retomar.

## Interfaces com os outros squads
- **Núcleo:** entrega o serviço de chat e o workflow com a interface de `docs/ia/ferramentas.md`; consome os serviços de domínio (estados, encaminhar revisão) e `core.privacidade`
- **Dados:** consome o texto do acervo (silver) e as views gold (snapshot); entrega os chunks/embeddings em `rag.chunk`
- **Experiência:** entrega o formato das mensagens (citações, streaming) e a persona; recebe o feedback de UX sobre o tom e o tamanho das respostas

## Backlog por fase
Este backlog vira issues no GitHub (`scripts/github/backlog.json` → `scripts/github/criar_backlog.py`). A issue no GitHub é a fonte da verdade; esta tabela é o plano inicial.

| Fase | Issue | Critérios de aceite (resumo) | Agente principal | Requisitos |
|---|---|---|---|---|
| F0 | Contrato do DicionarioResposta e contratos das ferramentas | Modelo Pydantic + JSON Schema v1 em contracts/schemas; docs/ia/ferramentas.md com entrada/saída/erros de cada ferramenta e do serviço de chat/workflow. | `ia-engenheiro-agentes` | RF10, RF11 |
| F0 | Cliente LLM com auditoria e custo + prompts versionados + mocks | Wrapper OpenAI registra modelo, versão do prompt, tokens, custo e latência; carregador de prompts com cabeçalho YAML; fake client para testes. | `ia-prompts-guardrails` | RF12, RNF-QUA-04 |
| F0 | Spike: Agno + PostgresDb + gpt-5.6-luna com 1 ferramenta | Prova de conceito local com custo medido e limites (máx. 8 tool calls, timeout); recomendações registradas no ADR-003. | `ia-engenheiro-agentes` | RF11 |
| F1 | Chunking estrutural e indexador com cache de embeddings | Chunks por artigo/seção com metadados; idempotência por (sha, chunker, modelo); reindexação não duplica. | `ia-engenheiro-rag` | RF05 |
| F1 | Busca híbrida (pgvector + full-text) com RRF, filtros e resposta citada | Filtros de serviço/vigência/autorização no SQL; citações verificadas; 'não encontrei' abaixo do limiar; testes com embeddings falsos. | `ia-engenheiro-rag` | RF05, RN06, RN07 |
| F1 | Agent do chat (persona, ferramentas, memória e título automático) | Identifica-se como assistente virtual; usa buscar_acervo e consultar_servico; memória janela + resumo por conversa; título gerado; serviço consumido pela API. | `ia-engenheiro-agentes` | RF06, RF16, RN13 |
| F1 | Guardrails v1: moderação, injeção, PII e escopo | Entrada moderada e mascarada; detector de injeção; recusa fora do escopo; filtro de PII na saída; testes com ataques. | `ia-prompts-guardrails` | RNF-SEG-08, RN12 |
| F2 | Extratores multiformato + transcrição e TTS | PDF textual, digitalizado (visão), DOCX, XLSX, CSV, JSON, áudio; origem preservada; erros sem derrubar; fixtures por formato. | `ia-processamento-documentos` | RF02, RF03, RF18 |
| F2 | Workflow ProcessarSolicitacao com checkpoints e retomada | Etapas idempotentes com estado persistido; retentativa com backoff; limites; auditoria completa; chama o domínio para transições. | `ia-engenheiro-agentes` | RF11, RF12 |
| F2 | Classificação, extração estruturada, DicionarioResposta e minuta individual | Classifica SEP com confiança; campos ausentes viram pendência; dicionário validado; minuta em linguagem simples com fontes. | `ia-engenheiro-agentes` | RF03, RF10 |
| F2 | Minuta gerencial com validador de números | Usa só o snapshot; validador bloqueia números fora do JSON; seções fixas; metadados registrados. | `ia-engenheiro-agentes` | RF08, §8.4 |
| F2 | Ferramenta consultar_andamento (SEP10) segura | Só protocolos do usuário do token; nunca revela minuta não aprovada; testes de isolamento. | `ia-engenheiro-agentes` | RN11 |
| F3 | Gabarito de avaliação (≥ 60 perguntas) e metas do RAG | hit@5 ≥ 0,85; fidelidade ≥ 0,90; recusa correta ≥ 0,90; relatório em docs/evidencias/avaliacao. | `ia-avaliador` | RNF-QUA-03 |
| F3 | Red team e endurecimento dos guardrails | Conjunto de ataques (direto, indireto, exfiltração, fora do escopo) com taxa de bloqueio reportada; correções. | `ia-prompts-guardrails` | RNF-SEG-08 |
| F3 | Otimização de custo e latência | Primeiro token ≤ 3 s; custo por pergunta ≤ US$ 0,005; cache de embeddings e de respostas idênticas por versão do acervo. | `ia-avaliador` | RNF-UX-07, RNF-QUA-04 |
| F4 | Documentação final de IA (PEAS, RAG, prompts, avaliação, custos) | docs/ia completos e exemplos de minutas e respostas em docs/evidencias/exemplos. | `ia-documentador` | PDF §11 |

## Tarefas humanas de Adriano
1. Revisar e mergear os PRs do squad.
2. Acompanhar o custo da OpenAI (painel de uso da conta) e avisar a equipe se passar do orçamento combinado.
3. Validar com olho humano 20 respostas do chat por fase (amostra), além do juiz automático.

## PROMPT INICIAL (cole no Claude Code na primeira sessão)

```text
Você é o Claude LÍDER do Squad IA do projeto "Assistente Inteligente SEPLAG-MT" (projeto final FIC Dev IA) e trabalha para Adriano.

1. Se `.claude/perfil.local.json` não existir, rode primeiro o fluxo do comando /configurar: pergunte meu sistema operacional (Linux, Windows com WSL2, Windows sem WSL ou macOS) e minhas preferências de aviso, confira as ferramentas e configure o WhatsApp. Adapte todos os comandos ao meu SO (no Windows, prefira WSL2).
2. Leia CLAUDE.md, docs/00-LEIA-PRIMEIRO.md, docs/01-requisitos-e-regras.md, docs/02-arquitetura-e-fluxogramas.md, docs/03-git-e-coordenacao.md, docs/04-equipes-de-agentes.md e equipes/ia-adriano.md.
3. Você é o ORQUESTRADOR da equipe de subagentes `ia-*` (lista no playbook). Não faça tudo sozinho: delegue cada etapa ao subagente certo seguindo o "Ciclo de trabalho" do playbook e passe o relatório de um agente como entrada do próximo. Rode em paralelo o que for independente.
4. Coordene com os outros três squads SOMENTE pelo GitHub (issues, labels, PRs, issue de status). Antes de começar, rode /status-projeto para ver o que mudou.
5. Siga as fases do backlog (F0 → F4). Comece pela F0: confira quais issues do seu squad existem no GitHub; se ainda não existirem, peça autorização para criá-las a partir de scripts/github/backlog.json (`python scripts/github/criar_backlog.py --squad ia`).
6. Trabalhe de forma autônoma: pegue a issue com /proxima-tarefa, conclua-a seguindo a Definição de Pronto, abra o PR com /abrir-pr (nunca faça merge) e passe para a próxima issue desbloqueada. Quando estiver bloqueado por outro squad, abra o handoff e pegue outra tarefa.
7. Só me interrompa para: permissões, credenciais, decisões de escopo/arquitetura ou merge. Antes de pausar ou se os tokens estiverem acabando, rode /handoff.
8. No fim de cada sessão, atualize a issue "Status — Squad IA".

Comece agora: confirme em 5 linhas o seu entendimento do papel do squad e mostre as 3 primeiras issues que pretende atacar.
```

## Prompt curto para as sessões seguintes

```text
Retome como líder do Squad IA: rode /retomar, depois continue o ciclo de trabalho com /proxima-tarefa até eu interromper. Lembre-se do /handoff antes de parar.
```
