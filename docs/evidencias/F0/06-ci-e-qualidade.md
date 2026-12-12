# Evidências da issue #6: pyproject, ruff e CI

Data: 2026-12-12 · Branch: `feat/nucleo/6-pyproject-ruff-ci` · Ambiente: Linux, Python 3.12.3.

## Como reproduzir
```bash
source .venv/bin/activate
python scripts/verificar_segredos.py --todos
ruff check . && ruff format --check .
python scripts/validar_contratos.py
pytest -q --cov
pre-commit run --all-files
```

## Instalação limpa
`pip install -e ".[dev]"` em venv novo terminou sem erros. Importação dos subpacotes:
```text
$ python -c "import seplag_ia, seplag_ia.api, seplag_ia.core, seplag_ia.dominio, seplag_ia.ia, seplag_ia.dados, seplag_ia.notificacoes; print('imports ok')"
imports ok
```
WSL não foi testado (mesmo caminho do Linux). Pendência.

## Simulação local do CI (ordem de `.github/workflows/ci.yml`)
```text
$ python scripts/verificar_segredos.py --todos
ok: 96 arquivo(s) sem segredos
$ ruff check .
All checks passed!
$ ruff format --check .
80 files already formatted
$ python scripts/validar_contratos.py
contratos ok
$ python scripts/migrate.py      # pulado: o script ainda não existe (issue #7)
$ pytest -q --cov
................................                                            [100%]
TOTAL       0      0   100%
32 passed in 0.15s
```
A cobertura está em 100% de zero linhas porque `dominio/`, `core/` e `ia/` ainda não têm código. Não há `fail_under`; o piso de 80% será ativado na issue #22.

## Testes novos
- `tests/unit/test_estrutura_pacotes.py`: pacotes existem e importam.
- `tests/unit/test_verificar_segredos.py`: 17 casos, incluindo chaves falsas `sk-` e token GitHub detectados e placeholders aceitos.
- `tests/unit/test_ci_workflow.py`: validação textual do `ci.yml` (sem PyYAML; 7 casos, inclusive regressão de ReDoS e timeout do job) e do badge no README.

## pre-commit
```text
$ pre-commit run --all-files
verificar segredos.......................................................Passed
ruff check...............................................................Passed
ruff format..............................................................Passed
```
`.claude/hooks/notificar.py` não é alterado (`--force-exclude`).

## Pendências
- Rodar o CI real no GitHub após o push do PR.
- Testar `pip install -e .[dev]` em WSL.
- Piso de cobertura de 80% (issue #22).
- `scripts/migrate.py` (issue #7) entra no CI quando existir.
