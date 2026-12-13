# Evidências da issue #82: contrato DicionarioResposta v1

Data: 2026-12-12 · Branch: `feat/ia/82-contrato-dicionario-resposta` · Ambiente: Windows 11, Git Bash, Python 3.12 (`.venv`).

## Como reproduzir
```bash
export PATH="$PWD/.venv/Scripts:$PATH"
python -m pytest -q --cov=seplag_ia.dominio.contratos --cov-report=term-missing
python -m ruff check . && python -m ruff format --check .
python scripts/validar_contratos.py
python scripts/gerar_schemas.py --verificar
python scripts/verificar_segredos.py --todos
```

## Resultados
```text
$ pytest -q            -> 386 passed, 16 skipped (testes de integração exigem DATABASE_URL)
contratos.py           -> 145 stmts, 0 miss, 100%
$ ruff check .         -> All checks passed!
$ ruff format --check . -> 110 files already formatted
$ validar_contratos.py -> contratos ok
$ gerar_schemas.py --verificar -> schemas ok
$ verificar_segredos.py --todos -> ok: 132 arquivo(s) sem segredos
```

## Testes
- `tests/unit/test_contrato_dicionario_resposta.py` (engenharia): schema, exemplos, lista de permissão, projeção e compatibilidade com o OpenAPI.
- `tests/unit/test_contrato_dicionario_resposta_bordas.py` (QA, 72 casos): entradas inválidas em `projetar_publico`; `model_construct` com campo extra e com cada um dos 10 campos internos pedidos em `campos_publicos`; `pendencias` listada porém vazia; 32 subconjuntos de `campos_publicos` com schema e Pydantic concordando; tipos errados e campos ausentes rejeitados pelos dois; exemplos sem CPF válido, e-mail fora de domínio reservado ou telefone; regressão do gerador (`--verificar` falha com arquivo editado à mão ou ausente, e `gerar` é idempotente).

## Observações
- `model_construct` com dicts aninhados gera avisos de serialização do Pydantic (ignorados no teste com `filterwarnings`); o resultado continua correto.
- Integração com banco não se aplica a esta issue.
