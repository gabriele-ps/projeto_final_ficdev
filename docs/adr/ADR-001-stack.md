# ADR-001 — Stack tecnológica restrita ao conteúdo do curso

**Status:** aceito (12/12/2026) · **Decisor:** Gabriele (Squad Núcleo) · **Revisado:** 12/12/2026 na issue #8 (sem mudança de decisão)

## Contexto
O professor exige usar o que foi visto nos módulos (Python para IA, Fundamentos de Dados, IA Generativa, Agentes). O produto precisa de API, interface web, RAG, agente, banco relacional + vetorial + analítico, e-mail e dashboards.

## Decisão
Python 3.12, FastAPI, Streamlit, Agno, OpenAI (luna/terra, embeddings, STT/TTS, moderação), PostgreSQL 16 com pgvector/pgcrypto/unaccent/pg_trgm, SQLAlchemy + psycopg, pandas, pymupdf, smtplib, Docker Compose e pytest. A tabela completa, com as aulas de origem, está em `docs/01-requisitos-e-regras.md` §3.

**Ferramentas de engenharia fora do produto:** ruff, pre-commit, GitHub Actions, gh, Claude Code e `jsonschema` (validação dos contratos). Uso **a confirmar com o professor** pela Gabriele.

**Contratos:** a API é descrita em OpenAPI 3.1 (`contracts/openapi.yaml`), gerável/conferível pelo próprio FastAPI (Pydantic v2). Os contratos de dados são JSON Schema 2020-12 (`contracts/schemas/`). Não há gerador de código nem lib de validação OpenAPI na stack (proposta em ADR-005).

## Alternativas descartadas
- LangChain/CrewAI: vistos no curso, mas mais pesados para serverless; o Agno foi o framework do Desafio 01 de Agentes (com memória e guardrails).
- LangFlow/n8n: exigem servidor próprio sem hospedagem gratuita estável.
- ChromaDB/FAISS: um único Postgres resolve OLTP, vetores e analítico, com transações e backup únicos.

## Consequências
Menos peças para operar; toda lib nova exige ADR.

## Revisão de 12/12/2026 (issue #8)
Conferido contra `docs/01` §3 e o `pyproject.toml` da `develop`:

- Coerente com a tabela do §3: FastAPI, Pydantic v2, Uvicorn, Streamlit (+ Altair), Agno, OpenAI, SQLAlchemy 2, psycopg 3, pandas, pymupdf, pytest, Docker Compose.
- **Dependências de apoio presentes no `pyproject.toml` que a tabela do §3 não cita nominalmente** (registradas aqui para transparência; a decisão de mantê-las é da Gabriele):
  - `pyjwt` — JWT HS256 exigido pelo RNF-SEG-04;
  - `httpx` — exigido pelo `fastapi.testclient` (citado no §3) e pelo cliente da web;
  - `python-dotenv` — leitura do `.env` local (RNF-SEG-11);
  - `openpyxl` — leitor de XLSX usado pelo pandas (RF02);
  - `pytest-cov` — medição da cobertura mínima de 80% (RNF-QUA-02).
- O runtime Python da Vercel usa 3.12 como padrão (ver ADR-002), alinhado com a escolha da linguagem.
