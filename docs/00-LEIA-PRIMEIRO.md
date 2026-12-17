# 00 — Instalação do ambiente

> Tempo estimado: 20 a 30 minutos. Faça na ordem. Depois siga o README, seção "Rodar o protótipo completo", para carregar os dados e subir a API e a web.

## 1. Instalar as ferramentas (escolha o seu sistema)

### Linux (Mint/Ubuntu)
```bash
sudo apt update && sudo apt install -y git python3 python3-venv python3-pip curl
# Docker: https://docs.docker.com/engine/install/ubuntu/  (depois: sudo usermod -aG docker $USER e reinicie a sessão)
```

### Windows — **recomendado: WSL2** (o projeto todo roda dentro do Linux do WSL)
1. PowerShell **como administrador**: `wsl --install -d Ubuntu-24.04` → reinicie → crie usuário e senha do Ubuntu.
2. Instale o **Docker Desktop** e marque *Settings → Resources → WSL integration → Ubuntu-24.04*.
3. Instale o **VS Code** com a extensão **WSL**. Abra o VS Code pelo terminal do Ubuntu com `code .` para ele rodar "dentro" do WSL.
4. No terminal do Ubuntu (WSL), siga os passos de **Linux** acima (sem o Docker Engine, que já vem do Docker Desktop).
5. **Clone o projeto dentro do WSL** (`~/projeto_final_ficdev`), **não** em `/mnt/c/...` (fica lento e quebra permissões).

### Windows sem WSL (só se não der para usar WSL)
Instale o Git for Windows (inclui o Git Bash), o Python 3.12 (marque "Add to PATH") e o Docker Desktop. Use o terminal **Git Bash**.

### macOS
`brew install git python@3.12` + Docker Desktop.

## 2. Baixar o projeto

A versão entregue é a tag `v1.0.5` (branch `main`).

- **Recebeu o `.zip`:** descompacte e entre na pasta, de preferência dentro da sua pasta pessoal (no WSL, em `~`, não em `/mnt/c/...`):

  ```bash
  cd ~ && unzip projeto_final_ficdev-1.0.5.zip && cd projeto_final_ficdev-1.0.5
  ```

  O nome da pasta pode variar conforme o arquivo recebido. A cópia do `.zip` não tem o histórico do Git: todos os comandos abaixo funcionam igual, exceto o `pre-commit install` do README (que só serve para quem vai fazer commits).
- **Com acesso ao GitHub:**

  ```bash
  cd ~ && git clone --branch v1.0.5 https://github.com/gabriele-ps/projeto_final_ficdev.git && cd projeto_final_ficdev
  ```

## 3. Ambiente Python e segredos

```bash
python3 -m venv .venv && source .venv/bin/activate      # Windows sem WSL: .venv\Scripts\activate
pip install -U pip && pip install -e ".[dev]"
cp .env.example .env                                    # depois abra o .env e preencha
docker compose --env-file .env -f infra/docker-compose.yml up -d --wait db   # Postgres + pgvector local
python scripts/migrate.py                               # aplica as migrações
```

**Porta 5432 ocupada?** (Postgres do sistema) Ponha `POSTGRES_PORTA_HOST=5433` no seu `.env` e suba com `docker compose --env-file .env -f infra/docker-compose.yml up -d --wait db` (sem o `--env-file`, o compose lê `infra/.env`, não o `.env` da raiz; também funciona prefixar a variável no comando). Ajuste a porta no `DATABASE_URL` do seu `.env` (`...@127.0.0.1:5433/seplag`; use `127.0.0.1`, porque no Windows `localhost` deixa a API lenta, #247).

No `.env`, preencha pelo menos `OPENAI_API_KEY` (chave própria, que nunca vai para o GitHub) e `JWT_SEGREDO` (gere com `python -c "import secrets; print(secrets.token_urlsafe(48))"`). Sem o `JWT_SEGREDO`, as contas da demo deixam de ser encontradas quando a API reinicia. Escreva os valores sem espaços, porque o README carrega o `.env` com `source`. **Nunca** commite o `.env`: ele está no `.gitignore` e o CI barra segredos.

## 4. Próximo passo

Com o banco no ar e as migrações aplicadas, siga o [README](../README.md#rodar-o-protótipo-completo): dados fictícios, acervo, contas da demo, API e web. Para conferir o ambiente: `pytest -q && ruff check .` (a suíte leva de 8 a 15 min; os testes que precisam de banco são pulados).
