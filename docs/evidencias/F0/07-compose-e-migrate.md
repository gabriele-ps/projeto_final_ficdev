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

## QA (nucleo-qa): matriz critério -> teste -> resultado

Ambiente do QA: banco do compose do zero (`-p seplag-ia-qa`, porta 5434) e Postgres puro `pgvector/pgvector:pg16` sem `init.sql` (porta 5435), que simula o CI.

| Critério | Teste | Resultado |
|---|---|---|
| Compose sobe Postgres 16 saudável | `up -d db` do zero, `ps` -> `Up (healthy)` | ok |
| 4 extensões em `seplag` e `seplag_test` | `\dx` nos dois bancos (init.sql) | ok |
| Migração cria as extensões sem `init.sql` (CI) | Postgres puro na 5435, `migrate.py` 2x: 1ª aplica, 2ª `aplicadas_agora: 0`; extensões presentes | ok |
| Ordem e tabela de controle | `test_ordena_por_versao`, `test_aplica_migracoes_do_repositorio_duas_vezes` | ok |
| Idempotência | idem (registros e checksums iguais após 2ª execução) | ok |
| SQL inválido no meio: anteriores ficam, inválida faz rollback, seguinte não roda, exit 1 | `test_falha_para_e_faz_rollback`, `test_falha_no_meio_nao_executa_seguinte_e_main_sai_com_1` | ok |
| Nome fora do padrão / versão duplicada / arquivo vazio: erro claro, nada aplicado | `test_rejeita_*` (unit), `test_pasta_invalida_nao_aplica_nada` (3 casos, integração) | ok |
| Checksum alterado após aplicar | `test_checksum_alterado_e_erro` | ok |
| CRLF vs LF mesmo checksum | `test_checksum_de_arquivo_crlf_e_igual_ao_lf`, `test_crlf_depois_de_aplicar_lf_nao_e_divergencia` | ok |
| Execuções simultâneas (advisory lock) | `test_duas_execucoes_simultaneas_aplicam_uma_vez` (2 conexões, 1 registro); manual com 2 processos: um aplicou, o outro 0 | ok |
| `DATABASE_URL` ausente: exit 2 | `test_main_sem_database_url_sai_com_2_e_mensagem` | ok |
| Senha nunca em claro na saída | `test_main_conexao_recusada_sai_com_2_sem_vazar_senha`; manual com senha errada/porta fechada: 0 ocorrências | ok |
| `--dry-run` não altera nada | `test_dry_run_e_status_nao_aplicam`, `test_dry_run_via_main_nao_altera_tabela_de_controle` | ok |
| Avisos (sem arquivo local, fora de ordem) não são erro | `test_aplicada_sem_arquivo_local_e_fora_de_ordem_so_avisam` | ok |

Números: `pytest -q` com `DATABASE_URL` (5434 compose e 5435 CI): 35 passed, 0 skipped. Sem `DATABASE_URL`: 23 passed, 12 skipped. `ruff check`, `ruff format --check`, `verificar_segredos.py --todos` (90 arquivos) e `validar_contratos.py` limpos.

Observação: `migrate.py` carrega `.env` da raiz; por isso o caso "sem `DATABASE_URL`" é testado com `carregar_ambiente` neutralizado.
