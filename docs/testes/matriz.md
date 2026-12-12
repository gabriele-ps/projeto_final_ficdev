# Matriz de testes

Liga cada critério de aceite ao teste ou à evidência que o comprova. Atualize a cada issue.

## Issue #6: pyproject, ruff e CI (Fase F0)

Evidências completas: [`docs/evidencias/F0/06-ci-e-qualidade.md`](../evidencias/F0/06-ci-e-qualidade.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| `pip install -e .[dev]` funciona em Linux | Instalação limpa em venv novo (Python 3.12.3); importa `seplag_ia` e os 6 subpacotes; `tests/unit/test_estrutura_pacotes.py` | Passou | 2026-12-12 |
| `pip install -e .[dev]` funciona em WSL | Mesmo caminho do Linux; não executado em WSL | Pendente | 2026-12-12 |
| CI roda ruff, pytest e verificador de segredos em todo PR | `tests/unit/test_ci_workflow.py` (validação textual do `ci.yml`) e simulação local na ordem do workflow | Passou localmente; CI real após o push | 2026-12-12 |
| Verificador de segredos detecta chave falsa e aceita placeholders | `tests/unit/test_verificar_segredos.py` (17 casos) | Passou | 2026-12-12 |
| Badge do CI no README | `tests/unit/test_ci_workflow.py` (badge) | Passou | 2026-12-12 |
| Estrutura `src/seplag_ia` com os subpacotes da arquitetura | `tests/unit/test_estrutura_pacotes.py` | Passou | 2026-12-12 |
| pre-commit com ruff e verificador de segredos | `pre-commit run --all-files` (3 hooks) | Passou | 2026-12-12 |
| DoD: `pytest -q`, `ruff check` limpos, sem segredos | Ver evidências | Passou (32 testes) | 2026-12-12 |
| Cobertura mínima de 80% em `dominio/`, `core/`, `ia/` | Cobertura configurada sem `fail_under`; piso fica para a issue #22 | Adiado (#22) | 2026-12-12 |

## Issue #9: esqueleto da API (Fase F0)

Evidências completas: [`docs/evidencias/F0/09-esqueleto-api.md`](../evidencias/F0/09-esqueleto-api.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| GET /health 200 com versão (schema `Saude`) | `tests/unit/test_api_esqueleto.py`, `tests/unit/test_api_contrato_e_bordas.py`; validação ao vivo | Passou | 2026-12-12 |
| Erro padronizado RFC 7807 (schema `Problema`) em 400/404/405/422/500 | `test_api_contrato_e_bordas.py::test_erros_batem_com_schema_problema` | Passou | 2026-12-12 |
| correlation_id propagado (maiúsculo, vazio, 10 KB, CRLF) | `test_api_esqueleto.py`, `test_api_contrato_e_bordas.py` | Passou | 2026-12-12 |
| Sem PII/valor enviado em 422, 500 e logs | `test_422_nao_ecoa_*`, `test_500_nao_vaza_*`, `test_log_json_*`, `test_privacidade.py` | Passou | 2026-12-12 |
| CORS (permitida, negada, preflight inválido) | `test_api_esqueleto.py`, `test_api_contrato_e_bordas.py` | Passou | 2026-12-12 |
| /docs e /openapi.json só fora de produção | `test_docs_e_openapi_por_ambiente` | Passou | 2026-12-12 |
| Entrada Vercel `api/index.py` | testes + instalação limpa e sem pacote | Passou (versão `desconhecida` sem metadados, risco B1) | 2026-12-12 |
| DoD: ruff, segredos, pytest, cobertura >= 80% | 115 testes; api+core 98% | Passou | 2026-12-12 |

## Issues #11 e #81: migrações base (Fase F0)

Todos os testes estão em `tests/integration/test_migracoes_base.py` e rodam num banco descartável.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| 8 schemas criados | `test_schemas_existem` | Passou | 2026-12-12 |
| Tabelas do ER do §15, com `COMMENT ON` em todas as tabelas e colunas | `test_tabelas_do_modelo_existem`, `test_toda_tabela_e_coluna_tem_comentario` | Passou | 2026-12-12 |
| `transicao_permitida` com 18 pares + trigger | `test_transicoes_iguais_ao_diagrama`, `test_trigger_aceita_so_as_transicoes_da_tabela` (110 pares), `test_historico_recusa_transicao_invalida` | Passou | 2026-12-12 |
| Protocolo sequencial por ano, sem colisão | `test_protocolo_*` (inclui 4 conexões simultâneas e virada de ano em Cuiabá) | Passou | 2026-12-12 |
| `audit.evento` append-only com cadeia de hash | `test_auditoria_so_aceita_insercao`, `test_evento_inconsistente_e_recusado`, `test_cadeia_*`, `test_adulteracao_e_detectada` | Passou | 2026-12-12 |
| Permissões iguais à matriz do `docs/01` §5 e ao contrato (#81) | `test_permissoes_iguais_a_matriz_dos_requisitos` | Passou | 2026-12-12 |
| Seeds idempotentes e `migrate.py` limpo duas vezes (#81) | `test_seeds_sao_idempotentes`; `test_aplica_migracoes_do_repositorio_duas_vezes` (`test_migrate_banco.py`) | Passou | 2026-12-12 |
