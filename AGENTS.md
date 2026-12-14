# AGENTS.md — instruções para o Codex (e outros agentes que não são o Claude Code)

> Este projeto foi montado para o Claude Code, mas qualquer squad pode continuar no **Codex** se acabarem os tokens.
> **As regras são as mesmas:** leia e siga o `CLAUDE.md` inteiro, pois ele vale para você também. Este arquivo só explica o que muda no Codex.

## 0. Ao iniciar qualquer sessão (na ordem)

1. **Leia o `CLAUDE.md`.** Ele traz as regras inegociáveis: segredos, dados fictícios, aprovação humana no código, git, contratos e idioma.
2. **Leia o `docs/05-plano-mvp-e-continuidade.md`.** Ele define o escopo até 17/12/2026 e vale mais que o backlog: o que está na lista de corte não se faz. Siga também a regra de revisão enxuta do §2.
3. **Descubra quem é a pessoa** pelo `.claude/perfil.local.json` (campos `nome` e `squad`). Se o arquivo não existir, pergunte o nome e o squad e crie o arquivo como descrito em `.claude/commands/configurar.md`. Pule a parte do WhatsApp.
4. **Leia o playbook do squad** em `equipes/`:

   | Squad | Pessoa | Playbook |
   |---|---|---|
   | nucleo | Gabriele | `equipes/nucleo-gabriele.md` |
   | dados | Leandro | `equipes/dados-leandro.md` |
   | ia | Adriano | `equipes/ia-adriano.md` |
   | experiencia | Maria Luiza | `equipes/experiencia-maria-luiza.md` |

5. **Retome de onde o último agente parou:** siga `.claude/commands/retomar.md`. O estado está no GitHub, no último comentário de handoff da issue e na issue fixada "Status — Squad X" (#1 Núcleo, #2 Dados, #3 IA, #4 Experiência).

## 1. Agentes do squad (papéis)

O Claude Code tem subagentes; o Codex não tem o mesmo mecanismo. Os papéis estão em `.claude/agents/<squad>-<papel>.md`, em Markdown comum com frontmatter.

**Para trabalhar como um agente:** leia o arquivo dele e assuma a persona, as responsabilidades, as regras e o formato de relatório que estão lá. Ignore o campo `model:` do frontmatter.

**Ciclo de trabalho:** como não há subagentes em paralelo, siga a ordem do ciclo do playbook, **um papel de cada vez**:

1. **implementar:** `arquiteta`, `backend`, `engenheiro` etc.;
2. **testar:** `qa`;
3. **revisar:** `revisor`, lendo o diff com olhos novos, sem editar, e listando só bloqueadores reais (docs/05 §2);
4. **corrigir** o que ele apontar;
5. **abrir o PR.**

Para economizar tokens, faça **uma** revisão por PR. A revisão de segurança (`nucleo-seguranca`) só entra quando o PR mexe com autenticação ou dados pessoais.

## 2. Comandos do time

No Claude Code são comandos `/`. No Codex, leia o arquivo e execute os passos dele:

| Quando | Arquivo |
|---|---|
| Começar ou retomar | `.claude/commands/retomar.md` |
| Escolher a próxima issue | `.claude/commands/proxima-tarefa.md` |
| Abrir o PR | `.claude/commands/abrir-pr.md` |
| Corrigi a revisão ou o PR anterior entrou | `.claude/commands/pronto-merge.md` |
| Parar (fim de sessão ou de tokens) | `.claude/commands/handoff.md` |
| Panorama do projeto | `.claude/commands/status-projeto.md` |

**Atalho opcional:** `bash scripts/codex_instalar_prompts.sh` copia esses arquivos para `~/.codex/prompts/`, e o Codex passa a oferecê-los como prompts personalizados no menu `/`.

## 3. Proibido: o Codex não tem as travas do Claude Code, então siga à risca

O Claude Code bloqueia estas ações por configuração (`.claude/settings.json`). No Codex quem garante é você:

- **Segredos:** nunca leia, imprima nem copie `.env`, `.env.*`, `.streamlit/secrets.toml` ou `.claude/whatsapp.local.json`. Nunca use `cat .env`.
- **Git:**
  - nunca `git push --force` ou `-f`;
  - nunca push para `main` ou `develop` (nem `HEAD:main` ou `HEAD:develop`);
  - nunca `git reset --hard origin/...`;
  - trabalhe só em `feat|fix|docs|test|chore/<squad>/<issue>-slug`;
  - no `git add`, use caminhos explícitos.
- **GitHub:** nunca `gh pr merge` (o merge é humano), `gh repo delete` ou `gh release delete`.
- **Sistema:**
  - nunca `rm -rf /` ou `rm -rf ~`;
  - não mexa no PostgreSQL do sistema (porta 5432); para testes, use o Postgres do `docker compose` ou um descartável em outra porta.
- Antes de qualquer ação difícil de desfazer ou visível para outras pessoas (comentário em PR de colega, fechar issue), **pergunte à pessoa**.

**Configuração recomendada:** rode o Codex no modo com sandbox no workspace e aprovação para comandos de rede, por exemplo `codex --sandbox workspace-write --ask-for-approval on-request`.

## 4. O que muda na prática

- **Avisos de WhatsApp:** os hooks de `.claude/hooks/` não rodam no Codex. Antes de parar, faça o handoff (§2) na issue e dê push da branch.
- **Testes em worktree:** rode com `PYTHONPATH=<worktree>/src`, porque o `.venv` aponta para o `src` da pasta principal.
- **Comandos de qualidade:** `ruff check .`, `ruff format --check .`, `pytest -q`, `python scripts/validar_contratos.py` e `python scripts/verificar_segredos.py --todos`.
- **Commits:** Conventional Commits em português, com `(#issue)`. Na linha de coautoria, use a do agente que fez o trabalho, ou nenhuma.
- **Idioma:** responda e escreva sempre em português.
