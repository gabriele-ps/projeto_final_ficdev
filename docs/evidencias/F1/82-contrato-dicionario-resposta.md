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
$ pytest -q            -> 402 passed, 16 skipped (testes de integração exigem DATABASE_URL)
contratos.py           -> 158 stmts, 0 miss, 100%
$ ruff check .         -> All checks passed!
$ ruff format --check . -> 111 files already formatted
$ validar_contratos.py -> contratos ok
$ gerar_schemas.py --verificar -> schemas ok
$ verificar_segredos.py --todos -> ok: 134 arquivo(s) sem segredos
```

## Testes
- `tests/unit/test_contrato_dicionario_resposta.py` (engenharia): schema, exemplos, lista de permissão, projeção e compatibilidade com o OpenAPI.
- `tests/unit/test_contrato_dicionario_resposta_bordas.py` (QA, 74 casos): entradas inválidas em `projetar_publico`; `model_construct` (com campo extra, incompleto ou pedindo cada um dos 10 campos internos em `campos_publicos`) e instância mutada são revalidados e rejeitados ou não vazam nada; `pendencias` listada porém vazia; 32 subconjuntos de `campos_publicos` com schema e Pydantic concordando; tipos errados e campos ausentes rejeitados pelos dois; exemplos sem CPF válido, e-mail fora de domínio reservado ou telefone; regressão do gerador (`--verificar` falha com arquivo editado à mão ou ausente, e `gerar` é idempotente).

- Ressalvas da revisão (I1–I3, M1–M3, S1): `test_erro_de_validacao_nao_expoe_valor`, `test_concordancia_schema_pydantic_em_formatos`, `test_justificativa_so_com_espacos_rejeitada_pelo_pydantic`, `test_valor_extraido_aceita_lista_de_escalares`, `test_data_aceita_date_e_recusa_datetime_em_python`.

- Revisão do PR #94 (alinhamento com a 1.3.0 e citações): `tests/unit/test_contrato_dicionario_resposta_1_3.py`. Os casos de prazo, código e `orientacao_fornecida` conferem que schema e Pydantic dão o mesmo veredito. `FUNDAMENTACAO_INSUFICIENTE` nunca sai na projeção (8 códigos testados contra a lista de permissão), e há índice repetido e `[n]` sem fonte. `test_enums_iguais_ao_openapi` passa a incluir `CodigoPendencia`.

## Observações
- `model_construct` com dicts aninhados gera avisos de serialização do Pydantic (ignorados no teste com `filterwarnings`); `projetar_publico` revalida a instância e rejeita o que não segue o contrato.
- Integração com banco não se aplica a esta issue.
