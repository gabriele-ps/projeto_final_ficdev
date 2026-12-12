# Evidência F0 / #7: Docker Compose e `scripts/migrate.py`

Ambiente: Linux, Docker 29 + Compose v5, Python 3.12. A porta 5432 do host estava ocupada pelo PostgreSQL do sistema, então o teste usou `POSTGRES_PORTA_HOST=5433`.

## Subida do banco (Postgres 16 + pgvector)

```text
$ POSTGRES_PORTA_HOST=5433 docker compose -f infra/docker-compose.yml up -d db
$ docker compose -f infra/docker-compose.yml ps
NAME             IMAGE                    SERVICE   STATUS                   PORTS
seplag-ia-db-1   pgvector/pgvector:pg16   db        Up 7 seconds (healthy)   127.0.0.1:5433->5432/tcp
```

## Extensões (bancos `seplag` e `seplag_test`)

```text
$ docker compose -f infra/docker-compose.yml exec -T db psql -U seplag -c '\dx'
  pg_trgm  | 1.6   | public     | text similarity measurement and index searching based on trigrams
  pgcrypto | 1.3   | public     | cryptographic functions
  plpgsql  | 1.0   | pg_catalog | PL/pgSQL procedural language
  unaccent | 1.1   | public     | text search dictionary that removes accents
  vector   | 0.8.6 | public     | vector data type and ivfflat and hnsw access methods
```

O mesmo resultado em `-d seplag_test`.

## Migrações: dry-run, 1ª execução, 2ª execução (idempotência) e status

```text
$ export DATABASE_URL=postgresql+psycopg://seplag:seplag@localhost:5433/seplag_test
$ python scripts/migrate.py --dry-run
{"evento": "pendente", "arquivo": "V202612121200__nucleo_extensoes.sql"}
{"evento": "dry_run", "pendentes": 1}
$ python scripts/migrate.py
{"evento": "aplicada", "arquivo": "V202612121200__nucleo_extensoes.sql", "duracao_ms": 0}
{"evento": "concluido", "aplicadas_agora": 1, "total": 1}
$ python scripts/migrate.py
{"evento": "concluido", "aplicadas_agora": 0, "total": 1}
$ python scripts/migrate.py --status
{"evento": "status", "aplicadas": ["202612121200"], "pendentes": []}
```

Tabela de controle `public.schema_migracoes` (versão, arquivo, checksum SHA-256, aplicada_em, duracao_ms).

## Erro de conexão não vaza a senha

```text
$ DATABASE_URL=postgresql+psycopg://seplag:segredo123@localhost:5999/x python scripts/migrate.py
{"evento": "erro", "motivo": "não foi possível conectar a postgresql+psycopg://seplag:***@localhost:5999/x: ..."}   # exit 2
```

## Testes e verificações

```text
$ pytest -q tests/unit tests/integration        # com DATABASE_URL apontando para o banco acima
21 passed
$ pytest -q                                     # sem DATABASE_URL
15 passed, 4 skipped (integração pulada com mensagem clara)
$ ruff check . && ruff format --check .         # All checks passed! / already formatted
$ python scripts/verificar_segredos.py --todos  # ok: 85 arquivo(s) sem segredos
$ python scripts/validar_contratos.py           # contratos ok
```

Os testes de integração criam um banco descartável (`seplag_mig_<id>`) no servidor de `DATABASE_URL`. Como ele nasce de `template1` (sem as extensões do `init.sql`), eles também provam que a migração `nucleo_extensoes` sozinha cria as 4 extensões, que é o caso do Postgres do CI.
