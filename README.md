# Assistente Inteligente SEPLAG-MT

[![ci](https://github.com/gabriele-ps/projeto_final_ficdev/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/gabriele-ps/projeto_final_ficdev/actions/workflows/ci.yml)

> **Protótipo acadêmico** do projeto final do curso FIC Dev — Programador de Sistemas com IA. **Não é canal oficial da SEPLAG-MT.** Todos os dados pessoais são fictícios.

Aplicação web com IA para orientar cidadãos e servidores sobre os serviços da Secretaria de Estado de Planejamento e Gestão de Mato Grosso: chat com respostas **fundamentadas em fontes oficiais** (RAG com citações), solicitações com protocolo, minutas de resposta com **revisão humana obrigatória**, dashboards e relatório gerencial.

| | |
|---|---|
| **Stack** | Python 3.12 · FastAPI · Streamlit · Agno · OpenAI · PostgreSQL 16 + pgvector · Docker |
| **Hospedagem** | API na Vercel · Web no Streamlit Community Cloud · Banco no Neon |
| **Equipe** | Gabriele (Núcleo) · Leandro (Dados) · Adriano (IA) · Maria Luiza (Experiência) |

## Comece por aqui
1. [`docs/00-LEIA-PRIMEIRO.md`](docs/00-LEIA-PRIMEIRO.md): instalação (Linux, Windows/WSL2, macOS), permissões e WhatsApp
2. [`docs/01-requisitos-e-regras.md`](docs/01-requisitos-e-regras.md): requisitos, regras de negócio, perfis, estados
3. [`docs/02-arquitetura-e-fluxogramas.md`](docs/02-arquitetura-e-fluxogramas.md): arquitetura e todos os fluxogramas
4. [`docs/03-git-e-coordenacao.md`](docs/03-git-e-coordenacao.md): branches, commits, PRs, coordenação entre squads
5. [`docs/04-equipes-de-agentes.md`](docs/04-equipes-de-agentes.md): squads e agentes do Claude Code
6. [`equipes/`](equipes/): playbook e prompt inicial de cada pessoa
7. [`docs/testes/matriz.md`](docs/testes/matriz.md): matriz de testes; evidências em [`docs/evidencias/`](docs/evidencias/F0/06-ci-e-qualidade.md)

## Desenvolvimento local (Linux e Windows/WSL2)
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pre-commit install          # ganchos de lint e segredos a cada commit
cp .env.example .env        # preencha a OPENAI_API_KEY
docker compose -f infra/docker-compose.yml up -d db
pytest -q && ruff check .
```

## API (FastAPI)
```bash
uvicorn seplag_ia.api.main:app --reload --env-file .env   # http://localhost:8000
curl -i http://localhost:8000/health                       # 200 {"status":"ok","versao":...}
curl -i -H "X-Correlation-ID: 0b8f3c2e-5d1a-4c6b-9e7f-112233445566" http://localhost:8000/health
```
- Variáveis: `AMBIENTE` (`desenvolvimento`, `teste`, `preview`, `producao`; em produção `/docs` fica desligado), `WEB_ORIGEM` (origens do CORS separadas por vírgula; padrão `http://localhost:8501`; `*` é recusado) e `NIVEL_LOG` (padrão `INFO`). O código não carrega `.env` sozinho: use `--env-file`.
- Erros sempre em `application/problem+json` (RFC 7807) com `correlation_id`; o cabeçalho `X-Correlation-ID` (UUID) é aceito e devolvido em toda resposta. Logs em JSON, com CPF, e-mail e telefone mascarados.
- Na Vercel, a entrada é `api/index.py` e o `vercel.json` reescreve todas as rotas para ela.
