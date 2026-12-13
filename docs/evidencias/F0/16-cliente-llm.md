# Evidências da issue #16: cliente LLM, prompts versionados e cliente falso

Data: 2026-12-13 · Branch: `feat/ia/16-cliente-llm` · Windows (Git Bash), Python 3.12. Dados fictícios, nenhuma chamada de rede.

## Como reproduzir
```bash
export PATH="$PWD/.venv/Scripts:$PATH"
python scripts/verificar_segredos.py --todos
ruff check . && ruff format --check .
pytest -q --cov=seplag_ia.ia.llm --cov=seplag_ia.ia.prompts --cov-config=/dev/null --cov-report=term-missing
```
`--cov-config=/dev/null` desliga o `omit = ["*/ia/prompts/*"]` do `pyproject`, para medir o carregador (é código, não prompt).

## Resultados
- `pytest -q`: 767 passed, 16 skipped, 3 xfailed.
- Cobertura: `falso.py` 100%, `openai_cliente.py` 99% (linhas 225-226), `registro.py` 99%, `prompts/carregador.py` 99% (linha 137); total 99%.
- `ruff check .`: limpo. `verificar_segredos.py --todos`: ok, 152 arquivos.
- `ruff format --check .`: só `docs/ia/cliente-llm.md` (bloco de código do engenheiro, comentários desalinhados); arquivos de teste ok.

## Bugs e riscos encontrados (testes xfail strict reproduzem)
- **B1** `ClienteOpenAI.completar` com resposta sem `choices` lança `IndexError` cru: não vira `ErroLLM` e o registro sai como sucesso. Teste: `test_resposta_sem_choices_vira_erro_llm`.
- **B2** `carregar_arquivo` com arquivo não UTF-8 lança `UnicodeDecodeError` (a docstring promete `ErroPrompt`). Teste: `test_arquivo_binario_ou_latin1_vira_erro_prompt`.
- **B3** Diretório chamado `p@1.0.0.md` casa o glob e lança `IsADirectoryError`. Teste: `test_diretorio_com_nome_de_prompt_vira_erro_prompt`.
- **R1** Sem `usage` (ou sem chunk final no streaming), tokens saem 0 e o custo 0.0 para modelo com preço: indistinguível de gratuito; o ideal seria `None`/desconhecido. Testes documentam o comportamento.
- **R2** Sem limite de tamanho do arquivo de prompt (1,4 MB carrega). Risco baixo: o diretório é do repositório.
