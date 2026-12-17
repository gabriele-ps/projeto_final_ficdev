# Evidências da issue #16: cliente LLM, prompts versionados e cliente falso

Data: 2026-12-13 · Branch: `feat/ia/16-cliente-llm` · Windows (Git Bash), Python 3.12. Dados fictícios, nenhuma chamada de rede.

## Como reproduzir
```bash
export PATH="$PWD/.venv/Scripts:$PATH"   # Windows (Git Bash); no Linux/WSL: source .venv/bin/activate
python scripts/verificar_segredos.py --todos
ruff check . && ruff format --check .
pytest -q --cov=seplag_ia.ia --cov-report=term-missing
```
Configuração de cobertura da `develop` (`omit = ["*/ia/prompts/*"]` + `fail_under = 80`). O carregador saiu de `ia/prompts/` para `ia/carregador_prompts.py` (#98) e por isso continua medido; em `ia/prompts/` ficam só os `.md` e um `__init__.py` sem código.

## Resultados (após a revisão do Squad Núcleo no PR #103, com a `develop` integrada)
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

## Atualização de 16/12/2026: itens não bloqueantes da revisão (#150)

Os números de testes e cobertura acima são de 13/12. Mudanças feitas depois, na #150 (branch `fix/ia/150-ajustes-cliente-llm`):

| Item | Situação |
|---|---|
| 5. Preço da transcrição | **Não incluído.** Não há preço oficial conferido no repositório e o registro não guarda a duração do áudio; o custo da transcrição continua `None` (desconhecido). Limitação documentada em `ia/llm/precos.py` |
| 6. Custo no `ClienteFalso` | Sem tabela de preços o custo é `None`, não 0. `RegistradorMemoria.custo_total_usd` devolve `None` se algum custo for desconhecido; `custos_desconhecidos` conta quantos |
| 7. Latência | `RegistroExecucao.latencia_ms` é `None` quando não medida (cliente falso). `consolidar_execucao(..., duracao_ms=...)` usa a duração da execução; sem ela, a soma das chamadas (um piso) |
| 8. `prompt_versao` → `prompt_semver` | **Não feito**, para não mexer às vésperas da entrega em um nome usado pelo log JSON, pelo cliente de mídia e pelos testes de outros módulos. O banco e o contrato já usam `nome@semver` (`prompt_versao_completa`); a docstring do módulo explica a diferença |
| 10. `LLM_MAX_TOKENS_SAIDA` | Novo campo `max_tokens_saida` da configuração; vazio = sem teto (comportamento anterior) |
| 11. `finish_reason="length"` | `RespostaTexto.truncada` e `FluxoTexto.truncada`, com aviso no log. Na saída estruturada o SDK já lança erro, que vira `SaidaInvalida` |
| 429 `insufficient_quota` | Não é retentado; vira `erro_tipo="CotaEsgotada"` (`status = erro`) |
| `Retry-After` e jitter | A espera usa o maior entre o backoff (com até +25% de jitter, teto de 8 s) e o `Retry-After`/`retry-after-ms` (teto de 30 s); espera que estoura o prazo total vira `PrazoEsgotado` sem dormir |
| `usage` em erro de `finish_reason` | Lido de `erro.completion`: os tokens gastos entram no custo |
| `embeddings([])` | Não chama a API e não grava linha em `audit.chamada_llm` (cliente real e falso) |
| Segunda iteração do `FluxoTexto` | `RuntimeError`: não repete a chamada paga |
| Registrador no `ClienteFalso` | Falha do registrador só vai ao log, como no cliente real |
| Docstring de `dominio.contratos` | O módulo já existe; a docstring cita `seplag_ia.dominio.contratos.Execucao` |
| Mapeamento para `status` | Documentado no topo de `ia/llm/openai_cliente.py` |
| `exemplo.com` → `example.com` | Feito nos testes do cliente (RFC 2606) |
| Versão do `openai` | `openai>=1.92,<4` (testado com 3.68) |

O carregador de prompts passou a usar `yaml.safe_load` (ADR-010, #101); o que este documento diz do carregador vale para a versão de 13/12.
