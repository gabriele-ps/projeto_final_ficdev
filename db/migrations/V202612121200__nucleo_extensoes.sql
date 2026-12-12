-- Extensões exigidas pelo projeto (ADR-001). Idempotente.
-- Garante as extensões também no Postgres do CI, que não executa infra/postgres/init.sql.
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
