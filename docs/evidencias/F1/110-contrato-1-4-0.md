# Evidências — #110 Contrato 1.4.0: nulo para desconhecido e limites que a API já aplica

**Branch:** `feat/nucleo/110-contrato-1-3-1` · **Agente:** nucleo-arquiteta · **Data:** 13/12/2026

A 1.4.0 só acrescenta, documenta ou restringe o que a API já faz. Ela alinha o contrato ao banco (`audit.chamada_llm`, PR #86), ao cliente LLM (`RegistroExecucao`, PR #103) e à API das solicitações (#28). Origem: revisão do #86 e achados das revisões da #28 e do #89.

**Versão:** a issue pedia 1.3.1, mas a líder decidiu por **1.4.0**. A regra do próprio contrato manda subir o MINOR em mudança compatível, como na 1.1.0 e na 1.2.0. O cabeçalho do contrato passa a registrar a exceção ao "mudar tipo": ampliar com `null` o tipo de uma resposta de rota ainda não implementada é compatível.

## O que mudou, por item

| # | Item | Onde no contrato | Por que é compatível | Teste (`tests/unit/test_contrato_1_4_0.py`) |
|---|---|---|---|---|
| 1 | `ExecucaoAgente`: `tokens_entrada`, `tokens_saida` e `custo_usd` sempre presentes e anuláveis; `latencia_ms` (duração da execução) pode faltar ou vir `null` e fica fora de `required`. `chamadas_llm`: os 5 campos obrigatórios e anuláveis; `prompt_versao` com `pattern` igual ao CHECK do banco | `ExecucaoAgente`, `ExecucaoAgenteDetalhe.chamadas_llm`, `info.description` item 11 | Nenhum `required` mudou. O tipo foi ampliado e o `pattern` foi incluído em respostas que nenhuma rota implementada devolve ainda (`admin_listar_execucoes` e `admin_obter_execucao`, F2); a web usa MOCK | `test_execucao_aceita_valores_conhecidos_e_desconhecidos` (inclui `"latencia_ms" not in required`), `test_chamada_llm_aceita_valores_conhecidos_e_desconhecidos` (inclui 5 `prompt_versao` fora do padrão), `test_prompt_versao_com_o_mesmo_padrao_do_banco`, `test_semantica_de_desconhecido_documentada` |
| 2 | `SolicitacaoEntrada.campos`: `maxProperties: 50`, `propertyNames: {minLength: 1, maxLength: 64}`, `maxLength: 1000` no valor | `SolicitacaoEntrada.properties.campos` | Restrição de entrada usada só em `solicitacoes_criar`, que já recusa esses mesmos casos com 422 desde a #28. Os `TODO(#110)` do domínio e da API viraram referência ao contrato | `test_limites_de_campos_iguais_as_constantes_do_dominio`, `test_contrato_e_api_concordam_nos_limites_de_campos` (12 casos; a API recebe o corpo como JSON, via `model_validate_json`), `test_restricao_de_campos_so_na_rota_ja_protegida` |
| 3 | Reuso do anexo só se ainda não vinculado, devolvido **sem alteração** (mesmo `id`, `nome_arquivo`, `tipo` e `criado_em` do primeiro envio); se vinculado, um anexo novo reaproveita o original. Incluir o tipo na deduplicação é a **#135** | `anexos_enviar.description` | Só documentação do comportamento de `RepositorioAnexos.salvar` (#28) | `test_anexos_enviar_documenta_reuso_so_se_nao_vinculado` |
| 4 | As 422 de conteúdo do arquivo usam `tipo-arquivo-nao-permitido` (macro/ActiveX; CSV fora de UTF-8 com mensagem própria); `audio/mp4` só com `.m4a`; 400 para multipart com mais de 5 partes, cabeçalho de parte acima de 4 KiB (contando as quebras de linha) ou `Content-Disposition` duplicado; sem a parte `arquivo` → 422 `validacao` com `erros[0].campo = "arquivo"` | `anexos_enviar.description`, `TipoArquivo.description` | Só documentação; todos os status já estavam na lista de respostas | `test_anexos_enviar_documenta_recusas_com_os_limites_do_codigo`, `test_tipo_arquivo_documenta_extensoes_do_codigo` e, com `TestClient`, `test_api_recusa_macro_com_o_detail_do_contrato` (`detail == MSG_MACRO`), `test_api_recusa_csv_latin1_com_o_detail_do_contrato` (`detail == MSG_CSV_UTF8`), `test_api_sem_a_parte_arquivo_e_422_validacao` |
| 5 | 503 `servico-indisponivel` em toda `auth_*`: entram `auth_aceitar_convite`, `auth_verificar_2fa`, `auth_iniciar_recuperacao_senha` e `auth_redefinir_senha` | `responses` dessas quatro operações | Resposta nova só documentada (a mesma `ServicoIndisponivel` das outras `auth_*`) | `test_todas_as_operacoes_auth_documentam_503` (percorre as 11 operações `auth_*`) |

`info.version` e o cabeçalho do arquivo passaram para 1.4.0 (`test_versao_1_4_0`).

## Comparação automática 1.3.0 → 1.4.0

Script de comparação (fora do repositório) que lê os dois YAML e confere operações (`operationId`, `x-permissao`, respostas), schemas, todas as propriedades, todos os `required` e os tipos e restrições de cada nó. Base: `contracts/openapi.yaml` do commit `7403729` (origin/develop).

```
versão: 1.3.0 -> 1.4.0
rotas: 77 -> 77; operações: 92 -> 92
schemas: 97 -> 97

MUDANÇAS (aditivas, documentação ou restrições justificadas no CHANGELOG):
  + maxLength: SolicitacaoEntrada/properties/campos/additionalProperties None -> 1000
  + maxProperties: SolicitacaoEntrada/properties/campos None -> 50
  + pattern: ExecucaoAgenteDetalhe/allOf[1]/properties/chamadas_llm/items/properties/prompt_versao None -> '^[a-z][a-z0-9_]*@[0-9]+\\.[0-9]+\\.[0-9]+$'
  + propertyNames: SolicitacaoEntrada/properties/campos None -> {'minLength': 1, 'maxLength': 64}
  + resposta nova (documentação): auth_aceitar_convite 503
  + resposta nova (documentação): auth_iniciar_recuperacao_senha 503
  + resposta nova (documentação): auth_redefinir_senha 503
  + resposta nova (documentação): auth_verificar_2fa 503
  + tipo ampliado: ExecucaoAgente/properties/custo_usd ['number'] -> ['null', 'number']
  + tipo ampliado: ExecucaoAgente/properties/tokens_entrada ['integer'] -> ['integer', 'null']
  + tipo ampliado: ExecucaoAgente/properties/tokens_saida ['integer'] -> ['integer', 'null']
  + tipo ampliado: ExecucaoAgenteDetalhe/allOf[1]/properties/chamadas_llm/items/properties/custo_usd ['number'] -> ['null', 'number']
  + tipo ampliado: ExecucaoAgenteDetalhe/allOf[1]/properties/chamadas_llm/items/properties/latencia_ms ['integer'] -> ['integer', 'null']
  + tipo ampliado: ExecucaoAgenteDetalhe/allOf[1]/properties/chamadas_llm/items/properties/prompt_versao ['string'] -> ['null', 'string']
  + tipo ampliado: ExecucaoAgenteDetalhe/allOf[1]/properties/chamadas_llm/items/properties/tokens_entrada ['integer'] -> ['integer', 'null']
  + tipo ampliado: ExecucaoAgenteDetalhe/allOf[1]/properties/chamadas_llm/items/properties/tokens_saida ['integer'] -> ['integer', 'null']

INCOMPATIBILIDADES: nenhuma
```

Nada foi removido, nenhum `required` mudou e nenhum tipo foi estreitado. As restrições novas são as de `campos`, na entrada, que espelham a API, e o `pattern` de `prompt_versao`, que só o produtor de uma resposta ainda não implementada precisa cumprir. As duas estão justificadas no CHANGELOG.

## Verificações (DoD)

Rodadas no worktree com `PYTHONPATH=<worktree>/src`:

| Comando | Resultado |
|---|---|
| `ruff check .` | All checks passed |
| `ruff format --check .` | 161 arquivos já formatados |
| `python scripts/validar_contratos.py` | contratos ok |
| `python scripts/verificar_segredos.py --todos` | ok: 193 arquivos sem segredos |
| `pytest -q --cov` | 1677 passaram, 17 pulados (banco e seed do PR #86); cobertura total 99,76% |

## Consumidores a marcar no PR

- **Squad IA (@AdrianoFroes):** #103 e #94. Com a 1.4.0, `como_execucao` manda `prompt_versao` como `nome@semver` (o `pattern` novo) ou `null`, e `latencia_ms` deve ser `null` quando não for medida, em vez do padrão 0. Ver também as incoerências 1 e 3 abaixo.
- **Squad Dados (@Leandro-JCSouza):** #86. `audit.chamada_llm` já aceita nulo, mas ver a incoerência 2 abaixo, sobre o total por execução.
- **Squad Experiência:** #95 e #119. Mostrar "desconhecido" quando vier `null` na auditoria das execuções (e quando `latencia_ms` faltar). As mensagens de recusa do upload agora estão no contrato.

## Pendências e riscos

**Incoerências com "desconhecido nunca vira 0"**, para os consumidores corrigirem nos próprios PRs:

1. **#103, `RegistradorMemoria.custo_total_usd`:** soma `None` como 0. Deve devolver `None` quando houver custo desconhecido, ou devolver a soma parcial junto com a contagem de desconhecidos.
2. **#86, documentação das somas:** manda somar parcial, mas no contrato o total por execução é `null` quando qualquer chamada for desconhecida. No total por execução, use `CASE WHEN count(*) = count(col) THEN sum(col) END`. Nos painéis agregados, mostre a soma parcial junto com a contagem de desconhecidos.
3. **#103, `consolidar_execucao`:** usa a soma das latências das chamadas, mas no contrato a `latencia_ms` da execução é a duração dela (as chamadas podem ser concorrentes e há tempo fora do LLM). Use `concluida_em - iniciada_em`, ou `null`/ausente enquanto a execução estiver em andamento.

**Outros pontos:**

- A deduplicação de anexos considera só dono e SHA-256. Um reenvio com outro nome ou outra extensão devolve o anexo do primeiro envio. Incluir o tipo na regra é a #135.
- `RegistroExecucao.latencia_ms` (PR #103) é `int` com padrão 0; o contrato aceita `null` para "não medida".
