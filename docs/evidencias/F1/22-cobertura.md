# Evidências da issue #22: piso de cobertura de 80%

Data: 2026-12-12 · Branch: `feat/nucleo/22-cobertura-streamlit` · Linux, Python 3.12.

Requisito: RNF-QUA-02 (cobertura ≥ 80% em `dominio`, `core` e `ia`, exceto prompts).

## Forma escolhida
- `[tool.coverage.run] source` já limita a medição a `seplag_ia.dominio`, `seplag_ia.core` e `seplag_ia.ia`, e `omit` exclui `*/ia/prompts/*`. Por isso o `fail_under = 80` de `[tool.coverage.report]` mede só o que o CONTRIBUTING.md §3 manda, sem precisar de `include`.
- O CI tem um passo explícito depois dos testes: `coverage report --fail-under=80 --skip-empty`. Ele falha com exit 2 se o piso não for cumprido e deixa o requisito visível no log. Os dois mecanismos usam o mesmo `.coverage`.
- `tests/unit/test_ci_workflow.py` fixa o passo (com o número 80), a ordem depois do `pytest` e o `fail_under` no pyproject.

## Demonstração
```text
$ pytest -q --cov
TOTAL  1306  5  99%
Required test coverage of 80.0% reached. Total coverage: 99.62%
1020 passed, 17 skipped
$ coverage report --fail-under=80 --skip-empty   -> exit 0
$ coverage report --fail-under=100 --skip-empty  -> exit 2   (valor artificial, não commitado)
```
