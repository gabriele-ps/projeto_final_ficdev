# Squad Núcleo — Gabriele

> Playbook do squad. Lido pelo Claude líder de Gabriele e por todos os subagentes `nucleo-*`.
> Regras gerais: `CLAUDE.md`. Requisitos: `docs/01-requisitos-e-regras.md`. Arquitetura: `docs/02-arquitetura-e-fluxogramas.md`. Git: `docs/03-git-e-coordenacao.md`.

## Missão
Liderança técnica, plataforma e backend: arquitetura, contratos da API, autenticação e segurança, LGPD aplicada, domínio (solicitações, estados, revisão), notificações, CI/CD e deploy. A Gabriele também é a **integradora**: faz os merges de release e responde pelas decisões de arquitetura.

**Área de código do squad:** `src/seplag_ia/{api,core,dominio,notificacoes}`, `api/`, `infra/`, `.github/`, `contracts/openapi.yaml`, `scripts/` (exceto dados/IA), `docs/adr`, `docs/seguranca`, `README.md`.

## Equipe de agentes
O Claude principal de Gabriele é o **líder/orquestrador** (tech lead do squad). Os subagentes ficam em `.claude/agents/` e são chamados pelo nome (`subagent_type`).

| Agente (`subagent_type`) | Persona | Papel | Modelo |
|---|---|---|---|
| `nucleo-gerente-projeto` | Marta Prado | Gerente de Projeto / Scrum Master (projeto inteiro) | sonnet |
| `nucleo-arquiteta` | Helena Duarte | Arquiteta de Software (guardiã da arquitetura e dos contratos) | inherit |
| `nucleo-backend` | Rafael Nogueira | Desenvolvedor Backend Sênior (FastAPI e domínio) | inherit |
| `nucleo-seguranca` | Sofia Andrade | Engenheira de Segurança de Aplicações e Privacidade (AppSec + LGPD) | inherit |
| `nucleo-devops` | Otávio Ribeiro | Engenheiro DevOps / SRE | sonnet |
| `nucleo-qa` | Tânia Moraes | Analista de Qualidade (QA) do Squad Núcleo | sonnet |
| `nucleo-debugger` | Diego Fonseca | Especialista em Depuração do Squad Núcleo | inherit |
| `nucleo-revisor` | Paulo Mendes | Revisora/Revisor de Código do Squad Núcleo | inherit |
| `nucleo-documentador` | Clara Vieira | Redator(a) Técnico(a) do Squad Núcleo | sonnet |

## Ciclo de trabalho (orquestração)
1. **Escolher a issue** (`/proxima-tarefa`). Se a issue estiver vaga, acione o refinamento (`nucleo-gerente-projeto`) antes de codar.
2. **Desenho** (quando cruza módulos/squads ou cria tela/contrato): `nucleo-arquiteta` (e `nucleo-seguranca` se tocar autenticação/dados pessoais). Se mudar contrato, abra PR de contrato **antes** e avise o squad consumidor na issue.
3. **Implementação:** o especialista dono do assunto (tabela abaixo) implementa com testes básicos. Em paralelo, o **nucleo-qa** pode escrever testes a partir dos critérios de aceite (tarefas independentes podem rodar em paralelo).
4. **Testes:** o **nucleo-qa** completa e roda a suíte. Se falhar → **nucleo-debugger** acha a causa raiz → volta ao passo 4.
5. **Revisão:** o **nucleo-revisor** revisa o diff. Bloqueador → volta ao especialista.
6. **Documentação:** o **nucleo-documentador** atualiza docs/CHANGELOG.
7. **PR:** `/abrir-pr` (você, líder). Avise a pessoa humana para revisar e mergear. Comente na issue e no status do squad.
8. **Próxima:** volte ao passo 1. Antes de pausar ou se os tokens estiverem acabando: `/handoff`.

**Como seus agentes "conversam":** subagentes não falam entre si diretamente. Você, líder, passa o **relatório de retorno** de um como entrada do próximo (cole o bloco inteiro) e mantém um resumo vivo da tarefa na issue. Assim o histórico fica no GitHub e qualquer pessoa ou Claude consegue retomar.

## Interfaces com os outros squads
- **Dados:** consome as migrações e `config/dominio`; entrega OpenAPI e os serviços de domínio
- **IA:** consome os serviços de chat/workflow (contrato em `docs/ia/ferramentas.md`); entrega os serviços de domínio que o agente chama
- **Experiência:** entrega `contracts/openapi.yaml` e a API; recebe o feedback de usabilidade dos erros da API

## Backlog por fase
Este backlog vira issues no GitHub (`scripts/github/backlog.json` → `scripts/github/criar_backlog.py`). A issue no GitHub é a fonte da verdade; esta tabela é o plano inicial.

| Fase | Issue | Critérios de aceite (resumo) | Agente principal | Requisitos |
|---|---|---|---|---|
| F0 | Configurar repositório: develop, proteção de branches, labels, milestones, board e CODEOWNERS | Branch develop padrão; main/develop protegidas (PR + CI + 1 aprovação); labels e milestones criados por script; Project board com 5 colunas; CODEOWNERS por área. | `nucleo-gerente-projeto` | — |
| F0 | pyproject, estrutura src/, pre-commit, ruff e CI básico | `pip install -e .[dev]` funciona em Linux e WSL; CI roda ruff + pytest + verificador de segredos em todo PR; badge no README. | `nucleo-devops` | RNF-QUA-01, RNF-SEG-11 |
| F0 | Docker Compose de desenvolvimento e scripts/migrate.py | `docker compose -f infra/docker-compose.yml up -d` sobe Postgres 16 com vector, pgcrypto, unaccent, pg_trgm; migrate.py aplica migrações em ordem com tabela de controle e é idempotente. | `nucleo-devops` | RNF-QUA-01 |
| F0 | Contrato OpenAPI v1 e ADRs 001–004 | `contracts/openapi.yaml` com auth, conversas, mensagens, solicitações, anexos, revisão, dashboard, relatório, admin e jobs; ADR-001 stack, ADR-002 hospedagem (limites conferidos), ADR-003 Agno, ADR-004 ETL sem Hop. | `nucleo-arquiteta` | RF01–RF12 |
| F0 | Esqueleto da API FastAPI (health, erros RFC 7807, correlation_id, CORS) | GET /health 200 com versão; erro padronizado; correlation_id propagado; testes unitários; entrada Vercel `api/index.py`. | `nucleo-backend` | RNF-QUA-05 |
| F0 | Deploy inicial: Vercel (API) + Neon + Streamlit Cloud ligados à develop | URLs públicas da API (/health) e da web (hello) funcionando; variáveis de ambiente configuradas nos provedores; `docs/infra.md` com o passo a passo. | `nucleo-devops` | — |
| F1 | Cadastro e login com CPF, senha forte (scrypt) e JWT + refresh | Cadastro valida CPF e política de senha; login devolve access (15 min) + refresh com rotação; logout revoga; erro genérico; testes de borda. | `nucleo-seguranca` | RF13, RNF-SEG-01/02/04 |
| F1 | RBAC: papéis e permissões no banco + dependência exige() | Tabelas papel/permissão com seed dos 7 perfis; `exige('perm')` em todas as rotas; matriz do §5 coberta por testes (403 quando não permitido). | `nucleo-backend` | §5 |
| F1 | Solicitações: protocolo, idempotência, anexos e consulta | POST cria protocolo SEPLAG-AAAA-NNNNNN com idempotency_key; upload validado (≤4 MB, magic bytes) para bronze.arquivo; GET minhas/detalhe só do dono. | `nucleo-backend` | RF01, RF02, RN01 |
| F1 | Máquina de estados no domínio com histórico e auditoria | Transições do §10 validadas em código e no banco; inválida → 409; cada transição grava histórico e audit.evento com cadeia de hash. | `nucleo-backend` | §10, RF12, RNF-SEG-12 |
| F1 | API de conversas e mensagens com streaming (integra o serviço de chat da IA) | CRUD de conversas (renomear, arquivar, excluir); POST mensagem chama o serviço do Squad IA e devolve o stream + citações; isolamento por usuário testado. | `nucleo-backend` | RF06, RF16 |
| F2 | Revisão humana da minuta individual (fila, decisões, versões, publicação) | Fila ordenada por SLA; decisões aprovar/reprovar/corrigir/complementar; segregação de funções; nova versão a cada edição; publica só os campos públicos da versão aprovada. | `nucleo-backend` | RF09, RF10, RN08, RN10 |
| F2 | Notificações por e-mail (outbox, backends console/smtp, templates) | Eventos do RF21 geram registros na outbox; envio com retentativa; templates acessíveis; preferências por usuário. | `nucleo-backend` | RF21 |
| F2 | Jobs diários via Vercel Cron | /internal/jobs/diario protegido por CRON_SECRET executa SLA D-2, decurso, retentativas, refresh gold e retenção; idempotente; log de execução. | `nucleo-devops` | RF21, RN03, RN04 |
| F2 | Endpoints do relatório gerencial (gerar, revisar, exportar) | Gestor gera a minuta (chama a IA com o snapshot), revisa (editar, aprovar, reprovar) e exporta o aprovado (MD/PDF); aprovação congela a versão. | `nucleo-backend` | RF08, RF09, RN09 |
| F2 | Administração: convites, papéis, serviços e prazos | Admin convida usuário da equipe por e-mail, atribui papéis, ativa/desativa; edita serviços/prazos (com auditoria). | `nucleo-backend` | RF23 |
| F3 | 2FA por e-mail, bloqueio progressivo e recuperação de senha | OTP de 6 dígitos (10 min, 5 tentativas, reenvio após 60 s, uso único); bloqueio progressivo; recuperação invalida sessões. | `nucleo-seguranca` | RF14, RF15, RNF-SEG-03 |
| F3 | Criptografia de dados pessoais (pgcrypto + HMAC) e RLS | CPF, e-mail, telefone e nome completo cifrados; busca por HMAC; RLS ativo nas tabelas do solicitante; testes de isolamento. | `nucleo-seguranca` | RNF-SEG-05, RNF-SEG-09 |
| F3 | Rate limiting, cabeçalhos e modelo de ameaças | Limites do RNF-SEG-06; cabeçalhos de segurança; `docs/seguranca/ameacas.md` (STRIDE) com mitigações e testes. | `nucleo-seguranca` | RNF-SEG-06/07/10 |
| F3 | Direitos do titular (exportar, corrigir, excluir/anonimizar) | Endpoints e job do RF25 integrados com Dados; exportação JSON; exclusão anonimiza e preserva a auditoria. | `nucleo-seguranca` | RF25, RNF-LGPD-05 |
| F3 | Release v0.3.0 em produção com checklist | Produção na main; smoke test pós-deploy; painel de custos; rollback documentado. | `nucleo-devops` | — |
| F4 | README final, relatório técnico, rastreabilidade e apresentação | Checklist do PDF §11 completo; relatório técnico com limitações, custos e riscos; matriz requisito→evidência; tag v1.0.0. | `nucleo-gerente-projeto` | PDF §11 |

## Tarefas humanas de Gabriele
1. **Primeiro de tudo:** publicar este bootstrap no GitHub (`git push -u origin main develop`) e configurar o repositório (`docs/03-git-e-coordenacao.md` §9).
2. Convidar Leandro, Adriano e Maria Luiza como colaboradores e mandar a cada um, **em privado**: o link do repo, o `docs/00-LEIA-PRIMEIRO.md`, o playbook dele e a chave da OpenAI.
3. Rodar o prompt do Gemini (`docs/prompts/gemini-pesquisa-fontes.md`), lote por lote, e salvar os JSONs em `data/acervo/gemini/` (PR com `squad:dados`).
4. Confirmar com o professor: (a) o uso de ferramentas de engenharia (ruff, GitHub Actions, Claude Code); (b) a hospedagem dividida Vercel + Streamlit Cloud + Neon; (c) a data de entrega, para definir os milestones.
5. Criar as contas gratuitas (Vercel, Neon pela Vercel, Streamlit Community Cloud) e uma conta Gmail do projeto com senha de app para o SMTP.
6. Fazer os merges em `develop` (com os outros humanos) e as releases para `main`.

## PROMPT INICIAL (cole no Claude Code na primeira sessão)

```text
Você é o Claude LÍDER do Squad Núcleo do projeto "Assistente Inteligente SEPLAG-MT" (projeto final FIC Dev IA) e trabalha para Gabriele.

1. Se `.claude/perfil.local.json` não existir, rode primeiro o fluxo do comando /configurar: pergunte meu sistema operacional (Linux, Windows com WSL2, Windows sem WSL ou macOS) e minhas preferências de aviso, confira as ferramentas e configure o WhatsApp. Adapte todos os comandos ao meu SO (no Windows, prefira WSL2).
2. Leia CLAUDE.md, docs/00-LEIA-PRIMEIRO.md, docs/01-requisitos-e-regras.md, docs/02-arquitetura-e-fluxogramas.md, docs/03-git-e-coordenacao.md, docs/04-equipes-de-agentes.md e equipes/nucleo-gabriele.md.
3. Você é o ORQUESTRADOR da equipe de subagentes `nucleo-*` (lista no playbook). Não faça tudo sozinho: delegue cada etapa ao subagente certo seguindo o "Ciclo de trabalho" do playbook e passe o relatório de um agente como entrada do próximo. Rode em paralelo o que for independente.
4. Coordene com os outros três squads SOMENTE pelo GitHub (issues, labels, PRs, issue de status). Antes de começar, rode /status-projeto para ver o que mudou.
5. Siga as fases do backlog (F0 → F4). Comece pela F0: confira quais issues do seu squad existem no GitHub; se ainda não existirem, peça autorização para criá-las a partir de scripts/github/backlog.json (`python scripts/github/criar_backlog.py --squad nucleo`).
6. Trabalhe de forma autônoma: pegue a issue com /proxima-tarefa, conclua-a seguindo a Definição de Pronto, abra o PR com /abrir-pr (nunca faça merge) e passe para a próxima issue desbloqueada. Quando estiver bloqueado por outro squad, abra o handoff e pegue outra tarefa.
7. Só me interrompa para: permissões, credenciais, decisões de escopo/arquitetura ou merge. Antes de pausar ou se os tokens estiverem acabando, rode /handoff.
8. No fim de cada sessão, atualize a issue "Status — Squad Núcleo".

Comece agora: confirme em 5 linhas o seu entendimento do papel do squad e mostre as 3 primeiras issues que pretende atacar.
```

## Prompt curto para as sessões seguintes

```text
Retome como líder do Squad Núcleo: rode /retomar, depois continue o ciclo de trabalho com /proxima-tarefa até eu interromper. Lembre-se do /handoff antes de parar.
```
