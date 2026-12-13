# Evidências da issue #16: cliente LLM, prompts versionados e cliente falso

Data: 2026-12-13 · Branch: `feat/ia/16-cliente-llm` · Windows (Git Bash), Python 3.12. Dados fictícios, nenhuma chamada de rede.

## Como reproduzir
```bash
export PATH="$PWD/.venv/Scripts:$PATH"
python scripts/verificar_segredos.py --todos
ruff check . && ruff format --check .
pytest -q --cov=seplag_ia.ia --cov-report=term-missing
```
Sem `--cov-config=/dev/null`: o `omit` de `ia/prompts/*` saiu do `pyproject` (o carregador é código; os `.md` não são medidos).

## Resultados (após as ressalvas da revisão e do QA)
- `pytest -q`: 793 passed, 16 skipped, 0 xfail (os 3 `xfail(strict)` B1-B3 passaram a verdes).
- Cobertura `seplag_ia.ia`: `falso.py` 100%, `registro.py` 100%, `openai_cliente.py` 98%, `prompts/carregador.py` 99%; total 99%.
- `ruff check .` e `ruff format --check .`: limpos. `verificar_segredos.py --todos`: ok, 153 arquivos.

## Bugs e riscos (status)
- **B1** resposta sem `choices`: corrigido (`SaidaInvalida`, `sucesso=False`, tokens do `usage` mantidos).
- **B2** arquivo não UTF-8: corrigido (`ErroPrompt`). **B3** diretório com nome de prompt: corrigido (`is_file()`).
- **R1** tokens/custo 0 sem `usage`: corrigido (`None` = desconhecido; `tabela_precos_versao` e `custo_conferido` no registro).
- **R2** tamanho do arquivo de prompt: limite de 256 KB (`ErroPrompt`).
