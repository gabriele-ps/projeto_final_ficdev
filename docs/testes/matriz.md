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

## Issue #12: catálogo de serviços v1 (Fase F0)

Todos os testes estão em `tests/unit/test_catalogo_servicos.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| SEP01–SEP10 + GERAL com nome, tag e tipo de atendimento iguais ao `docs/01` §2 | `test_catalogo_igual_a_tabela_dos_requisitos`, `test_solicitacao_formal_so_onde_o_tipo_de_atendimento_preve` | Passou | 2026-12-12 |
| Descrição simples em todos os serviços | `test_catalogo_valido` (schema exige de 20 a 160 caracteres) | Passou | 2026-12-12 |
| Prazos marcados como simulação até haver fonte | `test_prazos_sem_fonte_sao_simulacao`, `test_schema_rejeita` (prazo legal sem fonte e simulação com fonte) | Passou | 2026-12-12 |
| JSON Schema do arquivo, validado no CI | `test_schema_rejeita` (11 casos), `test_script_acusa_catalogo_ruim`, `test_script_acusa_schema_ruim`; `python scripts/validar_contratos.py` | Passou | 2026-12-12 |
| Compatível com `ServicoAdmin` do OpenAPI | `test_compativel_com_a_api`, `test_servico_preenchido_atende_ao_schema_e_a_api` | Passou | 2026-12-12 |

## Issue #29: máquina de estados no domínio (Fase F1, parte sem banco)

Evidências completas: [`docs/evidencias/F1/29-maquina-estados.md`](../evidencias/F1/29-maquina-estados.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Transições do §10 validadas em código | `test_dominio_estados.py` (tabela = §10, enums = contrato) e 19 casos válidos em `test_dominio_maquina_estados.py` | Passou | 2026-12-12 |
| Transições do §10 validadas no banco | *Trigger* `app.transicao_permitida` | Tabelas e *trigger* propostas no PR #86 (em revisão); repositório Postgres pendente (TODO(#29)) | 2026-12-12 |
| Inválida → 409 (`TransicaoInvalida`, também para versão desatualizada) com `situacao_atual` | 103 pares inválidos, situação atual ≠ `de`, versão desatualizada, ordem das validações | Passou | 2026-12-12 |
| Cada transição grava histórico e `audit.evento` com cadeia de hash | Testes de atomicidade (falha → nada gravado) e `test_dominio_auditoria.py` (adulteração, remoção, reordenação) | Passou (em memória; Postgres pendente, tabelas propostas no PR #86, em revisão) | 2026-12-12 |
| Ordem do contrato, 404 para não dono, RN10 (segregação), gênese/hash no repositório | `test_ordem_das_validacoes_*`, `test_nao_dono_*`, `test_segregacao_*`, `test_repositorio_recusa_*` | Passou | 2026-12-12 |
| RN10 com versão da IA e `ultimo_editor_id` só UUID/None (`TypeError`), `recebida` → 403, `ator_papel` no CHECK do PR #86 | `test_versao_gerada_pela_ia_*`, `test_destino_sem_transicao_*`, `test_ator_da_equipe_*`, `test_papeis_de_ator_*` | Passou | 2026-12-12 |
| DoD: ruff, segredos, contratos, pytest, cobertura >= 80% | 608 testes; `dominio/` 99% | Passou | 2026-12-12 |
