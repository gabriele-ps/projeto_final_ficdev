# Evidências da issue #16: cliente LLM, prompts versionados e cliente falso

Data: 2026-12-13 · Branch: `feat/ia/16-cliente-llm` · Windows (Git Bash), Python 3.12. Dados fictícios, nenhuma chamada de rede.

## Como reproduzir
```bash
export PATH="$PWD/.venv/Scripts:$PATH"
python scripts/verificar_segredos.py --todos
ruff check . && ruff format --check .
pytest -q --cov=seplag_ia.ia --cov-report=term-missing
```
Configuração de cobertura da `develop` (`omit = ["*/ia/prompts/*"]` + `fail_under = 80`). O carregador saiu de `ia/prompts/` para `ia/carregador_prompts.py` (#98) e por isso continua medido; em `ia/prompts/` ficam só os `.md` e um `__init__.py` sem código.

## Resultados (após a revisão da Gabriele no PR #103, com a `develop` integrada)
- `pytest -q` (Windows, `PYTHONUTF8=1`): 1894 passed, 17 skipped.
- Cobertura: `delimitador.py`, `falso.py`, `registro.py`, `tipos.py`, `precos.py` 100%; `openai_cliente.py` 98%; `carregador_prompts.py` 99%; total do piso 99,58% (`fail_under = 80`).
- `ruff check .` e `ruff format --check .`: limpos. `verificar_segredos.py --todos`: ok, 214 arquivos.

## Bloqueadores da revisão do PR #103
- **Mascaramento (regra 3):** `ClienteOpenAI` e `ClienteFalso` mascaram toda parte `str` das mensagens e dos embeddings; opt-out só com `TrechoAcervo`. Testes em `tests/unit/test_ia_llm_privacidade_prazo.py` conferem o que chega a `create`, `parse`, streaming e `embeddings.create` (CPF, e-mail e telefone nunca em claro).
- **Delimitador (regra 6):** `ia/delimitador.py::delimitar_nao_confiavel` com nonce e tags embutidas neutralizadas (8 variações de ataque testadas, inclusive maiúsculas, espaços, `-` e acentos); persona atualizada.
- **Prazo total:** `prazo_total_s` (60 s) com `relogio` injetado: timeout por tentativa limitado ao restante, backoff que não estoura, teto no streaming com o stream fechado.
- **Preço do embedding:** `text-embedding-3-small` US$ 0,02 por 1 M de entrada, conferido em 13/12/2026. Demais itens não bloqueantes: #150.

## Bugs e riscos (status)
- **B1** resposta sem `choices`: corrigido (`SaidaInvalida`, `sucesso=False`, tokens do `usage` mantidos).
- **B2** arquivo não UTF-8: corrigido (`ErroPrompt`). **B3** diretório com nome de prompt: corrigido (`is_file()`).
- **R1** tokens/custo 0 sem `usage`: corrigido (`None` = desconhecido; `tabela_precos_versao` e `custo_conferido` no registro).
- **R2** tamanho do arquivo de prompt: limite de 256 KB (`ErroPrompt`).
