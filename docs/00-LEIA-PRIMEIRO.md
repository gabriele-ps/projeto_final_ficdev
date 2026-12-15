# 00 — LEIA PRIMEIRO: configuração inicial de cada integrante

> Tempo estimado: 30–45 min. Faça na ordem. No fim você cola o **prompt inicial** do seu squad (arquivo `equipes/<seu-squad>.md`) no Claude Code.

| Pessoa | Squad | Playbook |
|---|---|---|
| Gabriele | Núcleo (plataforma, backend, segurança, DevOps, liderança técnica) | `equipes/nucleo-gabriele.md` |
| Leandro | Dados (banco, medalhão, acervo, KPIs, governança, LGPD de dados) | `equipes/dados-leandro.md` |
| Adriano | IA (RAG, agente, extração multiformato, prompts, guardrails, avaliação) | `equipes/ia-adriano.md` |
| Maria Luiza | Experiência (Streamlit, UX/IHC, acessibilidade, telas do cidadão e da equipe) | `equipes/experiencia-maria-luiza.md` |

---

## 1. Instalar as ferramentas (escolha o seu sistema)

### Linux (Mint/Ubuntu)
```bash
sudo apt update && sudo apt install -y git python3 python3-venv python3-pip curl
# GitHub CLI
sudo apt install -y gh || (type -p wget >/dev/null || sudo apt install wget -y; \
  sudo mkdir -p -m 755 /etc/apt/keyrings && wget -qO- https://cli.github.com/packages/githubcli-archive-keyring.gpg | sudo tee /etc/apt/keyrings/githubcli-archive-keyring.gpg > /dev/null && \
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/githubcli-archive-keyring.gpg] https://cli.github.com/packages stable main" | sudo tee /etc/apt/sources.list.d/github-cli.list > /dev/null && \
  sudo apt update && sudo apt install gh -y)
# Docker: https://docs.docker.com/engine/install/ubuntu/  (depois: sudo usermod -aG docker $USER e reinicie a sessão)
```

### Windows — **recomendado: WSL2** (o projeto todo roda dentro do Linux do WSL)
1. PowerShell **como administrador**: `wsl --install -d Ubuntu-24.04` → reinicie → crie usuário e senha do Ubuntu.
2. Instale o **Docker Desktop** e marque *Settings → Resources → WSL integration → Ubuntu-24.04*.
3. Instale o **VS Code** com a extensão **WSL** e a extensão **Claude Code**. Abra o VS Code pelo terminal do Ubuntu com `code .` para ele rodar "dentro" do WSL.
4. No terminal do Ubuntu (WSL), siga os passos de **Linux** acima (sem o Docker Engine, que já vem do Docker Desktop).
5. **Clone o projeto dentro do WSL** (`~/projeto_final_ficdev`), **não** em `/mnt/c/...` (fica lento e quebra permissões).
6. Instale o Claude Code **dentro do WSL** (`curl -fsSL https://claude.ai/install.sh | bash`) ou use a extensão do VS Code conectada ao WSL.

### Windows sem WSL (só se não der para usar WSL)
Instale Git for Windows (inclui Git Bash, necessário para os hooks), Python 3.12 (marque "Add to PATH"), Docker Desktop e `winget install GitHub.cli`. Use o terminal **Git Bash**. Avise o seu Claude no `/configurar`: ele adapta os comandos.

### macOS
`brew install git gh python@3.12` + Docker Desktop.

## 2. GitHub

```bash
gh auth login            # GitHub.com → HTTPS → Login with a web browser
gh auth setup-git        # faz o git usar o login do gh no push
git config --global user.name  "Seu Nome"
git config --global user.email "seu-email-do-github"
cd ~ && gh repo clone gabriele-ps/projeto_final_ficdev && cd projeto_final_ficdev
git switch develop
```

> Leandro, Adriano e Maria Luiza: aceitem o convite de colaborador que a Gabriele enviar (chega por e-mail/GitHub) **antes** do primeiro push.

## 3. Ambiente Python e segredos

```bash
python3 -m venv .venv && source .venv/bin/activate      # Windows sem WSL: .venv\Scripts\activate
pip install -U pip && pip install -e ".[dev]"
cp .env.example .env                                    # depois abra o .env e preencha
pre-commit install                                      # ganchos de lint e segredos
docker compose --env-file .env -f infra/docker-compose.yml up -d db   # Postgres + pgvector local
python scripts/migrate.py                               # aplica as migrações
```

**Porta 5432 ocupada?** (Postgres do sistema) Ponha `POSTGRES_PORTA_HOST=5433` no seu `.env` e suba com `docker compose --env-file .env -f infra/docker-compose.yml up -d db` (sem o `--env-file`, o compose lê `infra/.env`, não o `.env` da raiz; também funciona prefixar a variável no comando). Ajuste a porta no `DATABASE_URL` do seu `.env` (`...@127.0.0.1:5433/seplag`; use `127.0.0.1`, porque no Windows `localhost` deixa a API lenta, #247).

No `.env`, preencha pelo menos `OPENAI_API_KEY` (a chave compartilhada que a Gabriele passar **por mensagem privada**, nunca pelo GitHub). **Nunca** commite o `.env`: ele está no `.gitignore` e o CI barra segredos.

## 4. WhatsApp: avisos do Claude (permissão pendente, limite de tokens e retorno dos tokens)

Usamos o **CallMeBot** (gratuito, só envia para o seu próprio número):

1. Salve nos contatos o número do bot indicado em https://www.callmebot.com/blog/free-api-whatsapp-messages/ (o número muda de tempos em tempos; confira no site).
2. Mande por WhatsApp para esse contato: `I allow callmebot to send me messages`.
3. Você recebe a sua **apikey**.
4. **Você mesmo** cria o arquivo `.claude/whatsapp.local.json` (o Claude é proibido de ler esse arquivo):
   ```json
   {"telefone": "+5565999999999", "apikey": "SUA_APIKEY", "ativo": true, "avisar_ocioso": false, "reset_padrao_horas": 5}
   ```
5. Teste: `python3 .claude/hooks/notificar.py teste "Olá do Claude"`.

O que você vai receber:

| Situação | Mensagem |
|---|---|
| O Claude pediu permissão e você não respondeu em ~6 s | 🔐 O Claude precisa de você: … |
| A sessão parou por limite de uso/tokens | ⛔ Limite atingido, com o horário de retorno (lido da mensagem do Claude ou estimado em 5 h) |
| No horário estimado do retorno | 🔄 Seus tokens devem ter voltado: rode `/retomar` |
| (opcional) O Claude terminou e está ocioso | ✅ … |

Se o WhatsApp falhar, o script mostra uma notificação no desktop. A mensagem agendada é um processo leve em segundo plano: se o computador for **desligado** antes do horário, ela não sai. Nesse caso use `python3 .claude/hooks/notificar.py agendamentos` para ver o horário.

## 5. Permissões do Claude Code (o que você autoriza no início)

O arquivo `.claude/settings.json` (versionado) já libera o rotineiro e bloqueia o perigoso. **Leia e aceite** quando o Claude Code perguntar se confia na pasta do projeto.

**Liberado sem perguntar:** editar arquivos do projeto; `git status/diff/log/add/commit/fetch/pull/switch`; `git push` **só** para branches `feat/`, `fix/`, `docs/`, `test/`, `chore/`, `refactor/`; `gh issue *`, `gh pr create/view/list/comment/edit/checks`; `python`, `pip install`, `pytest`, `ruff`, `uvicorn`, `streamlit run`, `docker compose`, `psql`; busca na web e leitura de documentação oficial.

**Bloqueado sempre:** ler `.env`, `.claude/whatsapp.local.json` e `.streamlit/secrets.toml`; `git push --force`; push direto em `main`/`develop`; `gh pr merge` (merge é sempre humano); `gh repo delete`; `rm -rf` na raiz ou no home.

**Vai perguntar (e você recebe aviso no WhatsApp):** qualquer comando fora das listas, por exemplo instalar pacotes do sistema (`sudo apt`), acessar sites fora da lista ou apagar arquivos.

Recomendação para deixar os agentes trabalhando sozinhos por mais tempo: deixe o modo padrão (`acceptEdits`). **Não** use `--dangerously-skip-permissions`.

## 6. Primeira execução no Claude Code

Abra o Claude Code na pasta do projeto e rode:

```
/configurar
```

Ele vai perguntar **quem é você, seu sistema operacional (Linux / Windows com WSL2 / Windows sem WSL / macOS) e as preferências de aviso**. Depois confere as ferramentas, cria `.claude/perfil.local.json` e testa o WhatsApp. Em seguida, cole o **PROMPT INICIAL** do seu playbook em `equipes/`.

### Primeira execução (o que o Claude faz; referência para o `/configurar`)

1. Perguntar nome, SO e preferências de aviso.
2. Conferir `git`, `gh` (logado), `python3`, `docker`, `docker compose`.
3. Gravar `.claude/perfil.local.json`.
4. Orientar a criação do `whatsapp.local.json` (feita pela pessoa) e testar.
5. Conferir a existência do `.env` sem lê-lo.
6. Apresentar o playbook do squad.

## 7. Rotina diária sugerida

1. Abra o Claude Code e rode `/retomar` (ou `/status-projeto` no começo do dia).
2. `/proxima-tarefa` → o Claude escolhe a issue, cria a branch e coordena os subagentes.
3. Ao concluir: `/abrir-pr`. **Você** revisa e faz o merge quando o CI estiver verde e houver aprovação.
4. Antes de sair (ou quando os tokens estiverem acabando): `/handoff`.
