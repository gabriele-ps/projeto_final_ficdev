# 05 — Plano do produto mínimo (MVP) e continuidade do trabalho

> Proposta do Núcleo para a reunião de 14/12/2026. Entrega: **17/12/2026, 23:59**.
> Regra: **tudo o que o PDF do professor exige fica**. O que a equipe acrescentou (marcado [EQUIPE] em `docs/01`) sai ou fica na versão mais simples possível.
> Conferido contra o PDF do professor (`1 - projeto_final.pdf`, v1.0) em 13/12/2026. Se algo conflitar, o PDF vence.

## 1. Por que simplificar

- São 87 issues abertas e 23 PRs abertos, e faltam 4 dias.
- O limite semanal de tokens dos Claudes não dá para tudo.
- O maior gargalo hoje **não é código: é revisão**. Quase todos os PRs estão em "pedir mudanças" por ressalvas que não impedem a entrega.

## 2. Nova regra de revisão (vale a partir de agora)

Um PR só volta para o autor por um destes motivos:

1. **Bug** que quebra o fluxo do PDF, ou CI vermelho;
2. **Segurança real**: segredo, dado pessoal real, vazamento de dados entre usuários, LLM aprovando sozinho;
3. **Requisito [PDF] não atendido**;
4. **Quebra de contrato** com outro squad.

O resto (texto, estilo, sugestões, testes extras) vira **comentário não bloqueante** ou uma issue `prio:baixa` que pode nunca ser feita. A regra "zero ressalvas" está suspensa até a entrega.

**Sinal de pronto para merge:** depois de corrigir uma revisão, ou quando o PR anterior da pilha entrar, o autor roda `/pronto-merge <N>`. Esse comando traz a develop, roda ruff, format e testes, espera o CI e marca o PR com o label `pronto-merge`. Não precisa avisar pelo WhatsApp: a Gabriele acompanha o label e manda o merge.

PRs que já estão prontos para itens que saíram do escopo: **mescla se não tiver bloqueador real** (o trabalho já está feito) e **fecha se ainda precisar de trabalho**.

## 3. O que fica (MVP = o fluxo do PDF de ponta a ponta)

O fluxo a demonstrar no vídeo:

> cidadão entra → pergunta no chat → resposta com citação (ou "não encontrei") → abre solicitação com anexo → agente extrai, classifica e gera minuta + dicionário → revisor aprova → cidadão vê a resposta aprovada → gestor vê o dashboard 5+5 → gera a minuta do relatório → revisa e aprova.

| Requisito | Versão mínima | Issues |
|---|---|---|
| RF01 Solicitações | protocolo, consulta e complementação; Postgres | #28 (parte Postgres), #29, #114 (só complementar), #67/#145 |
| RF02 Multiformato | **todos os 8 formatos são exigidos** (PDF §4): texto, áudio (transcrição), PDF textual, PDF digitalizado (OCR), DOCX, JSON, XLSX e CSV. Validar, preservar o original e não derrubar o serviço por erro de leitura | #56; o anexo de áudio na solicitação sai da #72 |
| RF03 Extração e classificação | extração com referência de origem, classificação SEP01–10, pendência quando falta dado | #58 |
| RF04 Persistência | Postgres separando operacional (`app`, `audit`) e acervo (`rag`), que é o que o PDF exige. Medalhão `bronze/silver/gold` só no que já estiver pronto (o `gold` serve ao dashboard). **Sem RLS:** o filtro por `usuario_id` no código garante o isolamento | #86, #11 |
| RF05 RAG | chunking + embeddings + busca (híbrida se já estiver pronta; senão, só vetorial), citação obrigatória, "não encontrei" | #42/#92, #52, #53 |
| RF06 Chatbot | perguntas com RAG e citação, esclarecer requisitos, **pedir complementação** e **consultar o andamento** (só dos próprios protocolos), identificar-se como assistente virtual. Histórico simples. **Sem** renomear, fixar, arquivar, feedback, voz ou TTS | #30, #54, #60, #66 |
| RF07 Dashboard | 5 gráficos + 5 tabelas + filtros de período, categoria e situação | #45/#109, #46/#112, #70 |
| RF08 Minuta gerencial | LLM só recebe números calculados; validador de números | #59, #34, #71 |
| RF09 Revisão do relatório | aprovar, reprovar ou pedir correção, com versões | #34, #71 |
| RF10 Dicionário de resposta | aprovação humana; só a versão aprovada vai ao cidadão | #15/#94, #82, #31, #69 (mesa simples) |
| RF11 Agente | Agno Workflow + Agent, ferramentas testadas, quadro PEAS | #17, #57 |
| RF12 Auditoria e falhas | `audit.*`, limite de chamadas, timeout, novas tentativas, idempotência | #16/#103, #100 |
| Acesso (PDF §10: autenticação e autorização por perfil, isolamento de sessões) | cadastro e login **com senha + JWT** (já existe) e RBAC (já existe). Usuários da equipe criados pelo seed | #26, #27, #65/#119 (sem 2FA) |
| Segurança mínima | senha com scrypt, segredos fora do código, dados fictícios, mascarar PII antes do LLM, delimitar conteúdo de documentos (prompt injection) | #55 (guardrails v1), #107 |
| Avaliação | gabarito **reduzido** (~20 perguntas, 2 por serviço, com perguntas sem resposta) e métricas hit@5, fidelidade e recusa | #61 |
| Entregáveis (PDF §11) | README, ficha de contexto, dados fictícios, esquemas, acervo, arquitetura + PEAS, matriz de testes, exemplos, relatório técnico, vídeo | #41, #51/#137, #64, #77, #43/#88, #44/#99, #13/#87 |
| Deploy | **não é exigido** (o PDF pede "configuração reproduzível"). A entrega roda localmente com `docker compose` + README. O deploy só entra se sobrar tempo no dia 16 | #10 vira `prio:baixa` |

## 4. O que sai (proposta de corte)

As issues são fechadas com o label `wontfix` e o comentário "fora do MVP (docs/05)". Nada é apagado.

| Item [EQUIPE] | Issues |
|---|---|
| 2FA, bloqueio progressivo, recuperação de senha, código esgotado | #36, #115 (a branch fica sem PR), #143, #144, parte 2FA de #74 |
| E-mails reais, outbox e cron | #32, #33 (o protótipo não envia e-mail: o log do console registra só "código enviado", sem o código e sem o e-mail; para ver o fluxo completo, use `pytest tests/unit/test_api_auth.py` ou a web com `MOCK=1`, em que o código é sempre `123456`) |
| Criptografia pgcrypto, RLS, rate limiting, modelo de ameaças | #37, #38 |
| Direitos do titular, telas LGPD, retenção automática | #39, #74, #127 (o documento de LGPD do #118 entra se estiver pronto) |
| Administração (convites, papéis, serviços, prazos) e curadoria por tela | #35, #73, #78, #138/#139 |
| Voz no chat, TTS, sino de notificações, feedback 👍/👎 | #72 (exceto o anexo de áudio, que é RF02), #74 |
| Teste de usabilidade com SUS; auditoria completa de acessibilidade | #76; #75 vira só o checklist básico |
| Red team, otimização de custo e latência, performance do banco | #62, #63, #50/#120 |
| Governança (glossário, linhagem), qualidade de dados além da T5 | #48/#117; #47/#111 só se a T5 for uma das 5 tabelas |
| Marca e protótipo visual além do que já está pronto | #121/#123, #124/#136, #134: mesclar o que estiver pronto, sem novas rodadas |
| Exportação em PDF, melhorias do migrate, CSV na mesa | #28 RF28, #24, #128, #135 |
| Release v0.3.0 separado | #40 (vira a tag v1.0.0 da entrega) |

## 5. Ordem de trabalho até 17/12

1. **14/12:**
   - reunião: aprovar este plano;
   - fechar as issues cortadas;
   - mesclar os PRs sem bloqueador real, **começando pelo #86**, que destrava 7 PRs do Dados e a parte Postgres do Núcleo.
2. **14–15/12:**
   - IA: RAG + chat com citação (#52, #53, #54) e API do chat (#30);
   - Núcleo: Postgres das solicitações (#28) e máquina de estados (#29);
   - Experiência: chat (#66) e fila simples (#68).
3. **15–16/12:**
   - IA: workflow da solicitação (#57, #58) e minuta gerencial (#59);
   - Núcleo e Experiência: revisão humana (#31, #69, #34, #71);
   - Experiência: dashboard (#70).
4. **16/12:** demo de ponta a ponta, gabarito reduzido (#61), correção de bugs.
5. **17/12:** documentação final (#41, #51, #64, #77), vídeo e tag `v1.0.0`. **Nada de funcionalidade nova no dia 17.**

## 6. Continuidade: trocar de conta do Claude sem perder o fio

Tudo o que um Claude precisa para continuar está no **GitHub** e no **repositório**, não na conversa:

| O quê | Onde |
|---|---|
| Regras do projeto | `CLAUDE.md` |
| Agentes e comandos (`/retomar`, `/handoff`, `/proxima-tarefa`, `/abrir-pr`) | `.claude/agents/`, `.claude/commands/` (versionados) |
| Este plano e o escopo | `docs/05-plano-mvp-e-continuidade.md` |
| Em que pé está cada tarefa | último comentário de handoff na issue + status do squad nas issues #1 a #4 |
| Perfil da pessoa | `.claude/perfil.local.json` (local; se faltar, `/configurar` recria) |

**Mesma máquina, outra conta:**
1. No Claude Code, rode `/login` e entre com a outra conta.
2. Abra o projeto e rode `/retomar`.

A memória local (`~/.claude/projects/...`), o perfil e as permissões continuam valendo, porque ficam no computador e não na conta.

**Outra máquina:**
1. `git clone`.
2. Crie o `.env` a partir do `.env.example` (a própria pessoa preenche).
3. Rode `/configurar`.
4. Rode `/retomar`.

**Continuar no Codex (OpenAI), se acabarem os tokens do Claude:**
1. Abra o Codex na pasta do projeto. Ele lê o `AGENTS.md` sozinho, e esse arquivo manda seguir o `CLAUDE.md`, este plano e o playbook do squad.
2. Opcional: `bash scripts/codex_instalar_prompts.sh` instala `/retomar`, `/handoff` etc. como prompts do Codex.
3. Peça "retome o trabalho do meu squad". Os papéis dos agentes (`.claude/agents/`) são executados um de cada vez, na ordem do ciclo.
4. As travas de segurança do Claude Code não existem no Codex. A lista do que é proibido está no `AGENTS.md` §3.

**Antes de parar por falta de tokens:**
1. Rode `/handoff`. Ele registra na issue o que foi feito, o que falta e a branch.
2. Faça commit e push da branch. Trabalho só no disco local não passa para outra máquina.

**Regras de trabalho da Gabriele, para qualquer conta seguir:**
- responder em português;
- trabalhar sozinho no backlog e só parar para permissão, credencial, decisão de escopo ou merge;
- o merge é feito pela Gabriele, com `gh pr merge N --squash --admin`. O Claude entrega o comando pronto, incluindo a limpeza do worktree e da branch e o `git pull`;
- revisão de PR de colega: o Claude escreve o texto e só publica depois que a Gabriele aprovar;
- revisão no modo enxuto (seção 2 deste documento);
- em worktree, rodar os testes com `PYTHONPATH=<worktree>/src`, porque o `.venv` aponta para o `src` da pasta principal;
- economizar tokens: usar subagentes só quando valer a pena (implementação grande), e fazer uma revisão por PR, não três.
