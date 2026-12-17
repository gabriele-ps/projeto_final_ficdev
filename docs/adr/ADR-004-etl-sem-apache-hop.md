# ADR-004 — ETL/ELT em Python + SQL (sem Apache Hop em produção)

**Status:** aceito · **Decisão:** liderança técnica (Squad Núcleo) · **Revisado:** 12/12/2026 na issue #8 (sem mudança de decisão)

## Contexto
O Apache Hop foi visto no módulo de Dados, mas exige runtime Java e servidor próprio, sem hospedagem gratuita compatível com a Vercel ou o Neon.

## Decisão
Arquitetura medalhão no próprio Postgres: **ETL na ingestão** (Python: extração, validação, quarentena, pseudonimização) e **ELT no banco** (SQL versionado: silver → gold, views de KPI). Mesmo padrão híbrido da resolução do Desafio de Dados 2 (`id_execucao`, `origem_dado`, `data_ingestao`, quarentena), com código testável no CI.

## Alternativas
- **Apache Hop** (Dados): pipelines visuais, mas exige Java e servidor contínuo; não cabe no serverless da Vercel nem no plano gratuito do Neon.
- **Superset/OpenMetadata** para BI e catálogo: pesados e sem hospedagem gratuita; o Superset fica opcional em perfil Docker local (`docs/01` §3).

## Consequências
Sem interface gráfica de pipeline: a linhagem e o catálogo são documentados em `docs/dados/` (Mermaid + dicionário gerado do `COMMENT ON`). O Hop e o OpenMetadata ficam como evolução documentada no relatório técnico.

**Conferência de 12/12/2026 (issue #8) contra a hospedagem (ADR-002):**
- As cargas rodam como funções de até 300 s (Vercel Hobby) ou localmente; lotes grandes são divididos e idempotentes (`ON CONFLICT` por chave natural e hash), o que também absorve a entrega duplicada do Vercel Cron.
- O refresh das views `gold` roda no job diário (`/internal/jobs/diario`, tarefa `refresh_gold`); o dashboard e o relatório leem essas views pela API (`/v1/dashboard/*`, `/v1/relatorios`), sempre com `versao_dados` (hash do snapshot).
- O Neon Free tem 1 GB por projeto: bronze (originais em `bytea`), silver e `rag.chunk` precisam de política de retenção e de estimativa de volume do acervo (pendência registrada no ADR-002).
