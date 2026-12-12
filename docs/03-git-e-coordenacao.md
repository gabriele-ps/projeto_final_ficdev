# 03 — Git, GitHub e Coordenação entre Squads

> Vale para humanos e para todos os agentes. O GitHub é o **único** canal oficial entre as quatro equipes.

## 1. Branches

| Branch | Papel | Quem escreve | Proteção |
|---|---|---|---|
| `main` | Versão entregável/produção. Só recebe merge de `develop` em releases. | Gabriele (release) | PR obrigatório, CI verde, 1 aprovação, sem force-push |
| `develop` | Integração contínua de todos os squads. Gera preview na Vercel. | humanos via merge de PR | PR obrigatório, CI verde, 1 aprovação (CODEOWNER), sem force-push |
| `feat/<squad>/<issue>-<slug>` | Funcionalidade | agentes do squad | — |
| `fix/<squad>/<issue>-<slug>` | Correção | agentes do squad | — |
| `docs/…`, `test/…`, `chore/…`, `refactor/…` | idem | agentes | — |
| `hotfix/<issue>-<slug>` | Correção urgente a partir de `main` | Núcleo | merge em `main` **e** `develop` |

Squads: `nucleo`, `dados`, `ia`, `experiencia`. Exemplo: `feat/ia/27-busca-hibrida`.

**Regras:**
1. Uma branch = uma issue = um PR pequeno (ideal < 400 linhas alteradas).
2. Atualize sua branch com `git fetch && git rebase origin/develop` antes de abrir o PR. Se a branch já tiver PR aberto, use `git merge origin/develop` para não reescrever o histórico revisado.
3. Proibido: commit direto em `main`/`develop`, `push --force` em branch de outra pessoa, merge feito por agente, commitar `.env`, dados reais ou arquivos > 5 MB.

## 2. Commits (Conventional Commits, em português)

```
<tipo>(<escopo>): <resumo no imperativo, ≤ 72 caracteres> (#<issue>)

<corpo opcional: o porquê da mudança>

Refs #<issue>
Co-Authored-By: Claude <noreply@anthropic.com>
```

Tipos: `feat`, `fix`, `docs`, `test`, `refactor`, `perf`, `chore`, `ci`, `build`, `revert`.
Escopos: `api`, `core`, `dominio`, `auth`, `ia`, `rag`, `agente`, `extracao`, `dados`, `gold`, `db`, `web`, `ux`, `a11y`, `infra`, `docs`.

## 3. Issues

Todo trabalho nasce de uma issue (templates em `.github/ISSUE_TEMPLATE/`). Toda issue tem:
- **Labels**: `squad:<x>`, `tipo:<feat|bug|tarefa|duvida|adr|contrato|handoff>`, `fase:F0..F4`, `prio:<alta|media|baixa>`. Quando for o caso: `bloqueado`, `precisa:<squad>`, `contrato`, `seguranca`, `lgpd`, `a11y`, `bom-primeiro-issue`.
- **Milestone**: a fase.
- **Critérios de aceite** verificáveis (checklist).
- **Rastreabilidade**: RF/RNF/RN atendidos (ex.: `Atende: RF05, RNF-QUA-03`).

Estados no Project board: `Backlog → Pronto → Em andamento → Em revisão → Feito`. O agente que pegar a issue se atribui (`gh issue edit N --add-assignee @me`), move o cartão e comenta "iniciando — branch `feat/...`".

## 4. Pull Requests

- Título = mensagem de commit principal. Corpo com o template `.github/pull_request_template.md`: o quê, por quê, como testar, evidências, checklist da DoD, `Closes #N`.
- Revisão: (1) o agente **revisor** do squad roda e cola o relatório; (2) se mexer em `contracts/`, `db/migrations/`, `src/seplag_ia/core/` ou segurança, o CODEOWNER do outro squad precisa aprovar; (3) **o merge é sempre humano**.
- PR em rascunho (`--draft`) para trabalho em andamento que outros precisem ver cedo.
- CI obrigatório: `ruff`, `pytest`, verificador de segredos, aplicação das migrações em Postgres efêmero, validação de `contracts/`.

## 5. Contratos entre squads

| Contrato | Arquivo | Dono | Consumidores |
|---|---|---|---|
| API REST | `contracts/openapi.yaml` | Núcleo | Experiência, IA |
| Dicionário de resposta | `contracts/schemas/dicionario_resposta.v1.json` | IA + Núcleo | Experiência, Dados |
| Catálogo do acervo (Gemini) | `contracts/schemas/acervo_gemini.v1.json` | Dados | IA |
| Esquema do banco | `db/migrations/` | Dados | todos |
| Views gold / métricas | `docs/dados/metricas.md` + `db/migrations/*gold*` | Dados | Experiência, IA (relatório) |
| Ferramentas do agente | `docs/ia/ferramentas.md` | IA | Núcleo |
| Serviços/tags/prazos | `config/dominio/*.json` | Dados (analista) | todos |

**Processo:** a mudança de contrato vai em PR próprio (label `contrato`) e é mergeada **antes** da implementação. Enquanto o provedor não entrega, o consumidor usa *mock* gerado do contrato (ex.: `web/cliente_api.py` com modo `MOCK=1`; fixtures em `tests/fixtures/`). Mudança incompatível exige versão nova (`v2`) e aviso na issue de status.

## 6. Comunicação entre squads (assíncrona, pelo GitHub)

| Situação | Como fazer |
|---|---|
| Preciso de algo de outro squad | Abrir issue `tipo:handoff` com label `squad:<deles>` + `precisa:<deles>`, descrevendo entrada, saída esperada, prazo e contrato. Linkar na sua issue bloqueada. |
| Estou bloqueado | Label `bloqueado` na sua issue + comentário mencionando a issue de handoff. Pegue outra tarefa. |
| Terminei algo que outro squad espera | Comentar na issue de handoff com o PR e como usar; mencionar `@<github-da-pessoa>`. |
| Status diário | O agente gerente/líder de cada squad comenta na issue fixada **"Status — Squad X"** (modelo abaixo) ao fim de cada sessão. |
| Decisão de arquitetura | Issue `tipo:adr` → arquivo `docs/adr/ADR-NNN-*.md` → aprovação da Gabriele. |
| Dúvida sobre requisito | Issue `tipo:duvida` com referência ao PDF; a Gabriele leva ao professor se preciso. |

Modelo de status:
```
### Status <AAAA-MM-DD HH:MM> — Squad <x> (<pessoa>)
**Feito:** #12, #15 (PR #18 aguardando merge)
**Em andamento:** #20 (60%) — branch feat/ia/20-...
**Próximo:** #22
**Bloqueios:** #25 aguarda contrato de @squad-nucleo (#30)
**Riscos/avisos:** ...
**Tokens:** sessão encerrada por limite; retomada prevista ~15h
```

## 7. Ordem de trabalho e dependências críticas (caminho crítico)

```mermaid
flowchart LR
    N0["Núcleo F0: repo, CI, docker, openapi v1, auth base"] --> E1
    D0["Dados F0: migrações base, schemas, servicos.json, acervo validado"] --> I1
    D0 --> N1
    I0["IA F0: contratos de ferramentas, dicionário v1, prompts v0"] --> N1
    E0["Experiência F0: wireframes, design system, cliente_api mock"] --> E1
    I1["IA F1: ingestão + RAG híbrido"] --> I2["IA F2: agente + workflow"]
    N1["Núcleo F1: solicitações + estados + fila"] --> N2["Núcleo F2: revisão + notificações"]
    E1["Experiência F1: chat + sidebar + solicitações"] --> E2["Experiência F2: mesa de revisão + dashboard"]
    D1["Dados F1/F2: silver/gold + KPIs + dados fictícios"] --> E2
    I2 --> N2
    N2 --> F3["F3: endurecimento (todos)"]
    E2 --> F3
    D1 --> F3
```

Para começar em paralelo **sem bloquear**:
- Dados entrega primeiro `servicos.json`, as migrações base e o schema do acervo.
- Núcleo entrega `openapi.yaml` v1 e o esqueleto da API.
- IA entrega o schema do dicionário e os contratos das ferramentas.
- Experiência trabalha com mocks desde o dia 1.

## 8. Releases

SemVer: `v0.x` durante o desenvolvimento (F1 = `v0.1.0`, F2 = `v0.2.0`, F3 = `v0.3.0`), `v1.0.0` na entrega. A Gabriele abre o PR `develop → main`, atualiza `CHANGELOG.md` (seções Adicionado/Alterado/Corrigido/Segurança) e cria a tag anotada.

## 9. Configuração única do repositório (Gabriele, uma vez, na interface do GitHub)

1. Convidar Leandro, Adriano e Maria Luiza como colaboradores (Settings → Collaborators).
2. Criar a branch `develop` e defini-la como padrão para PRs.
3. Proteger `main` e `develop` (Settings → Branches → Add rule): PR obrigatório, 1 aprovação, status check `ci` obrigatório, bloquear force-push e exclusão.
4. Criar labels, milestones e as 4 issues fixadas de status: `python scripts/github/configurar_repo.py` (precisa do `gh` autenticado).
5. Criar o Project (board) "SEPLAG IA" com as colunas da seção 3.
6. Criar as issues do backlog: `python scripts/github/criar_backlog.py --fase F0` (depois F1, F2… conforme as fases avançam; `--dry-run` para conferir antes).
