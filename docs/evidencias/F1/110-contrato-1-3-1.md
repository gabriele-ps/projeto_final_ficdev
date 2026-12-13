# Evidências — #110 Contrato 1.3.1: nulo para desconhecido e limites que a API já aplica

**Branch:** `feat/nucleo/110-contrato-1-3-1` · **Agente:** nucleo-arquiteta · **Data:** 13/12/2026

A 1.3.1 só acrescenta ou documenta. Ela alinha o contrato ao banco (`audit.chamada_llm`, PR #86), ao cliente LLM (`RegistroExecucao`, PR #103) e ao que a API das solicitações já faz (#28). Origem: revisão do #86 e achados das revisões da #28 e do #89.

## O que mudou, por item

| # | Item | Onde no contrato | Por que é compatível | Teste |
|---|---|---|---|---|
| 1 | `tokens_entrada`, `tokens_saida`, `custo_usd`, `latencia_ms` e `prompt_versao` aceitam `null` = desconhecido | `ExecucaoAgente`, `ExecucaoAgenteDetalhe.chamadas_llm`, `info.description` item 11 | Nenhum campo saiu de `required` (a presença continua garantida). O tipo foi ampliado numa resposta que nenhuma rota implementada devolve ainda (`admin_listar_execucoes`/`admin_obter_execucao`, F2); a web usa MOCK | `test_execucao_aceita_valores_conhecidos_e_desconhecidos`, `test_chamada_llm_aceita_valores_conhecidos_e_desconhecidos`, `test_semantica_de_desconhecido_documentada` |
| 2 | `SolicitacaoEntrada.campos`: `maxProperties: 50`, `propertyNames: {minLength: 1, maxLength: 64}`, `maxLength: 1000` no valor | `SolicitacaoEntrada.properties.campos` | Restrição de entrada usada só em `solicitacoes_criar`, que já recusa esses mesmos casos com 422 desde a #28. Os `TODO(#110)` de `dominio/solicitacoes_modelos.py` e `api/solicitacoes.py` viraram referência ao contrato | `test_limites_de_campos_iguais_as_constantes_do_dominio`, `test_contrato_e_api_concordam_nos_limites_de_campos` (12 casos: 50/51 campos, chave 64/65, chave acentuada, chave vazia, texto 1000/1001, número/bool/nulo, lista, objeto), `test_restricao_de_campos_so_na_rota_ja_protegida` |
| 3 | Reuso do anexo só se ainda não vinculado; se vinculado, anexo novo que reaproveita o original | `anexos_enviar.description` | Só documentação do comportamento de `RepositorioAnexos.salvar` (#28) | `test_anexos_enviar_documenta_reuso_so_se_nao_vinculado` (o comportamento já é coberto por `test_anexo_repetido_do_mesmo_dono_devolve_o_existente` e `test_mesmo_arquivo_em_duas_solicitacoes_cria_anexo_novo_reusando_o_blob`) |
| 4 | 422 para macro/ActiveX, 422 com mensagem própria para CSV fora de UTF-8, `audio/mp4` só com `.m4a`, 400 para multipart com mais de 5 partes, cabeçalho de parte acima de 4 KiB ou `Content-Disposition` duplicado | `anexos_enviar.description`, `TipoArquivo.description` | Só documentação; todos os status já estavam na lista de respostas | `test_anexos_enviar_documenta_recusas_com_os_limites_do_codigo` (compara com `MAXIMO_PARTES`, `MAXIMO_CABECALHO_PARTE`, `MAXIMO_CABECALHOS`, `MAXIMO_CONTENT_TYPE`), `test_tipo_arquivo_documenta_extensoes_do_codigo` (compara com `EXTENSOES`) |
| 5 | 503 `servico-indisponivel` em toda `auth_*`: entram `auth_aceitar_convite`, `auth_verificar_2fa`, `auth_iniciar_recuperacao_senha` e `auth_redefinir_senha` | `responses` dessas quatro operações | Resposta nova só documentada (a mesma `ServicoIndisponivel` das outras `auth_*`); nenhuma das quatro está implementada na API ainda | `test_todas_as_operacoes_auth_documentam_503` (percorre todas as 11 operações `auth_*`) |

`info.version` e o cabeçalho do arquivo passaram para 1.3.1 (`test_versao_1_3_1`).

## Comparação automática 1.3.0 → 1.3.1

Script de comparação (fora do repositório) que lê os dois YAML e confere operações (`operationId`, `x-permissao`, respostas), schemas, todas as propriedades, todos os `required` e os tipos de cada nó. Base: `git show origin/develop:contracts/openapi.yaml`.

```
versão: 1.3.0 -> 1.3.1
rotas: 77 -> 77; operações: 92 -> 92
schemas: 97 -> 97

MUDANÇAS (todas aditivas/documentação):
  + maxLength: SolicitacaoEntrada/properties/campos/additionalProperties None -> 1000
  + maxProperties: SolicitacaoEntrada/properties/campos None -> 50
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

Nada foi removido, nenhum `required` mudou e nenhum tipo foi estreitado. As únicas restrições novas são as de `campos`, na entrada, e espelham a API.

## Verificações (DoD)

Rodadas no worktree com `PYTHONPATH=<worktree>/src`:

| Comando | Resultado |
|---|---|
| `ruff check .` | All checks passed |
| `ruff format --check .` | 161 arquivos já formatados |
| `python scripts/validar_contratos.py` | contratos ok |
| `python scripts/verificar_segredos.py --todos` | ok: 193 arquivos sem segredos |
| `pytest -q --cov` | 1673 passaram, 17 pulados (banco e seed do PR #86); cobertura total 99,76% |

## Consumidores a marcar no PR

- **Squad IA (@AdrianoFroes):** #103 (o `RegistroExecucao` já usa `None` = desconhecido; `como_execucao` deve mandar `prompt_versao` no formato `nome@semver` ou `null`) e #94.
- **Squad Dados (@Leandro-JCSouza):** #86 (`audit.chamada_llm` já anulável; as views de custo devem tratar `null` como desconhecido, não como 0).
- **Squad Experiência:** #95 e #119 (mostrar "desconhecido" para `null` na auditoria das execuções; mensagens de recusa do upload já documentadas).

## Pendências e riscos

- `RegistroExecucao.latencia_ms` (PR #103) é `int` com padrão 0; o contrato aceita `null` para "não medida". Se o cliente LLM não medir, o ideal é mandar `null` em vez de 0.
