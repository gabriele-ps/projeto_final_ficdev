# Evidências da issue #29: máquina de estados no domínio (parte sem banco)

Data: 2026-12-12 · Branch: `feat/nucleo/29-maquina-estados-dominio` · Linux, Python 3.12.3. Dados fictícios.

Escopo desta entrega: validação das transições **em código** (`src/seplag_ia/dominio/`). A validação no
banco (`app.transicao_permitida` + *trigger*) e a implementação Postgres dos repositórios dependem das
tabelas da issue #11 (`# TODO(#29)` em `repositorios.py`).

## Como reproduzir
```bash
source .venv/bin/activate
python scripts/verificar_segredos.py --todos
ruff check . && ruff format --check .
python scripts/validar_contratos.py
pytest -q --cov
```

## Matriz critério -> teste -> resultado
| Critério | Teste | Resultado |
|---|---|---|
| Enums iguais ao contrato (`SituacaoSolicitacao`, `SituacaoRelatorio`, `Permissao`) | `test_dominio_estados.py::test_enum_igual_ao_contrato` (lê o YAML) | Passou |
| Tabela = §10 e §10.1 (sem duplicata, finais sem saída, tudo alcançável) | `test_tabela_da_solicitacao_igual_ao_paragrafo_10`, `..._10_1`, `test_situacoes_finais_nao_tem_saida`, `test_toda_situacao_e_alcancavel_a_partir_de_recebida` | Passou |
| Todas as 18 transições válidas, com cada ator autorizado | `test_toda_transicao_valida_com_cada_ator_autorizado` (19 casos) | Passou |
| Transição inválida → 409 com `situacao_atual`, nada gravado | `test_transicao_fora_da_tabela_e_409_e_nada_e_gravado` (as 103 do produto cartesiano), `test_de_diferente_da_situacao_atual_e_409_com_situacao_atual` | Passou |
| Ator não autorizado → 403, nada gravado | `test_ator_nao_autorizado_e_403_e_nada_e_gravado` (61 casos), `test_permissao_negada_informa_a_permissao_exigida` | Passou |
| Sistema (e portanto o agente) nunca aprova/reprova | `test_sistema_nunca_aprova_nem_reprova` + casos "sistema" do teste de 403 | Passou |
| Justificativa obrigatória em reprovar e pedir correção | `test_reprovar_e_pedir_correcao_exigem_justificativa` (6 casos) | Passou |
| Automáticas: `reprovada → em_correcao`; aprovar → publicar → `respondida` | `test_reprovar_grava_reprovada_e_em_correcao_na_mesma_transacao`, `test_aprovar_publica_e_vai_para_respondida_numa_transacao`, `test_sistema_retoma_aprovada_parada_publicando` | Passou |
| Histórico e auditoria juntos (falha → nada gravado) | `test_falha_ao_gravar_historico_ou_auditoria_nao_grava_nada` (4 casos), `test_falha_ao_publicar_desfaz_a_aprovacao`, `test_unidade_sem_commit_nao_grava_nada` | Passou |
| Cadeia de hash íntegra, adulterada, removida, reordenada | `test_dominio_auditoria.py` (15 testes) | Passou |
| Nenhuma PII no evento, no histórico nem no log | `test_motivo_com_pii_e_mascarado_no_historico_na_auditoria_e_no_log`, `test_dados_sao_mascarados_e_so_escalares` | Passou |
| Concorrência otimista por versão (409 `TransicaoInvalida`, com `situacao_atual`, conforme o contrato) | `test_versao_esperada_desatualizada_e_transicao_invalida`, `test_duas_unidades_concorrentes_so_a_primeira_vence`, `test_concorrencia_da_solicitacao_traz_situacao_atual_e_cadeia_continua_conflito` | Passou |
| Cadeia de auditoria estendida por outra unidade (409 `Conflito`: não é versão de recurso) | `test_cadeia_de_auditoria_nao_bifurca_com_unidades_concorrentes` | Passou |
| Ordem das validações (404, versão, estado, permissão, motivo) | `test_ordem_das_validacoes_inexistente_versao_estado_permissao_motivo` | Passou |
| O sistema nunca aprova/reprova/pede correção | `test_sistema_nunca_aprova_reprova_nem_pede_correcao` | Passou |
| Automáticas encadeadas: ator sistema, sem motivo, cadeia contínua | `test_transicoes_automaticas_encadeadas_sao_do_sistema_sem_motivo_e_na_ordem` | Passou |
| Sem PII no log nem no evento | `test_evento_e_log_nao_trazem_pii_alem_do_necessario` | Passou |
| Cobertura ≥ 80% em `dominio/` | `pytest -q --cov` | 99% |

## Saídas
```
$ python scripts/verificar_segredos.py --todos
ok: 132 arquivo(s) sem segredos
$ ruff check .
All checks passed!
$ ruff format --check .
112 files already formatted
$ python scripts/validar_contratos.py
contratos ok
$ pytest -q tests/unit/test_dominio_*.py
240 passed in 0.59s
$ pytest -q --cov
src/seplag_ia/dominio/auditoria.py            59      0   100%
src/seplag_ia/dominio/estados.py              57      0   100%
src/seplag_ia/dominio/maquina_estados.py     100      1    99%   134
src/seplag_ia/dominio/permissoes.py           19      0   100%
src/seplag_ia/dominio/repositorios.py        133      1    99%   227
TOTAL                                        489      3    99%
517 passed, 16 skipped in 14.91s   (os 16 pulados são de integração: sem DATABASE_URL)
```

## Demonstração (armazenamento em memória, CPF fictício no motivo)
Reprovar → editar → aprovar, depois uma transição inválida:
```
  aguardando_revisao -> reprovada            auto=False papel=revisor  motivo=Falta a fonte. Contato [CPF]
           reprovada -> em_correcao          auto=True  papel=sistema  motivo=None
         em_correcao -> aguardando_revisao   auto=False papel=revisor  motivo=None
  aguardando_revisao -> aprovada             auto=False papel=revisor  motivo=None
            aprovada -> respondida           auto=True  papel=sistema  motivo=None
final: respondida versao: 6
1 000000000000 -> 9577f8d1ef35
2 9577f8d1ef35 -> 2103a10ae09c
3 2103a10ae09c -> a2042a4618a2
4 a2042a4618a2 -> e19a43acd76e
5 e19a43acd76e -> 8dbcc9a71471
cadeia: ResultadoVerificacao(integra=True, posicao=None, motivo=None)
409 A solicitação está em "respondida" e não pode ir para "em_correcao". {'situacao_atual': 'respondida'}
```
Na demo o mesmo revisor edita e aprova: a segregação de funções (RN10) não é desta camada; ela depende
do último editor da versão da minuta e fica no serviço de revisão, antes de chamar `transicionar`.

## Bug encontrado e corrigido durante os testes
`aprovada → respondida` chamada diretamente (retomada pelo job diário) não publicava a versão aprovada;
só a cadeia automática publicava. Correção: a publicação passou para dentro da gravação de qualquer
transição que chega em `respondida`. Regressão: `test_sistema_retoma_aprovada_parada_publicando` e a
verificação de `pub.chamadas` no teste das transições válidas.
