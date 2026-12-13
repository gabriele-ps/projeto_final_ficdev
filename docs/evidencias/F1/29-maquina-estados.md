# Evidências da issue #29: máquina de estados no domínio (parte sem banco)

Data: 2026-12-12 · Branch: `feat/nucleo/29-maquina-estados-dominio` · Linux, Python 3.12.3. Dados fictícios.

Escopo desta entrega: validação das transições **em código** (`src/seplag_ia/dominio/`). A validação no
banco (`app.transicao_permitida` + *trigger*) e a implementação Postgres dos repositórios dependem das
tabelas pedidas no handoff #81 e propostas no PR #86 do Squad Dados (em revisão) (`# TODO(#29)` em `repositorios.py`). O PR usa "Parte de #29".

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
| Concorrência otimista por versão (409 `TransicaoInvalida`, com `situacao_atual`, conforme o contrato) | `test_versao_linha_esperada_desatualizada_e_transicao_invalida`, `test_duas_unidades_concorrentes_so_a_primeira_vence`, `test_concorrencia_da_solicitacao_traz_situacao_atual_e_cadeia_continua_conflito` | Passou |
| Cadeia de auditoria estendida por outra unidade (409 `Conflito`: não é versão de recurso) | `test_cadeia_de_auditoria_nao_bifurca_com_unidades_concorrentes` | Passou |
| O sistema nunca aprova/reprova/pede correção | `test_sistema_nunca_aprova_reprova_nem_pede_correcao` | Passou |
| Automáticas encadeadas: ator sistema, sem motivo, cadeia contínua | `test_transicoes_automaticas_encadeadas_sao_do_sistema_sem_motivo_e_na_ordem` | Passou |
| Sem PII no log nem no evento | `test_evento_e_log_nao_trazem_pii_alem_do_necessario` | Passou |
| Ordem do contrato: posse (404) → permissão (403) → versão (409) → segregação (403) → transição (409) → motivo (400); 403 sem `situacao_atual` | `test_ordem_das_validacoes_posse_permissao_versao_segregacao_transicao_motivo` | Passou |
| Não dono nunca descobre a solicitação (404 sem extensões) | `test_nao_dono_recebe_404_sem_situacao_atual_em_qualquer_transicao` (18 casos) | Passou |
| RN10: último editor não aprova (403 `segregacao-de-funcoes`), outro aprova; não vale para reprovar; `ultimo_editor_id` obrigatório ao aprovar | `test_segregacao_ultimo_editor_nao_aprova`, `test_segregacao_vale_so_para_aprovar`, `test_aprovar_sem_ultimo_editor_e_erro_de_programacao`, `test_api_erros_dominio.py::test_segregacao_vira_problem_json_com_type_do_contrato` | Passou |
| Repositório de auditoria confere gênese e recalcula o hash | `test_repositorio_recusa_primeiro_evento_sem_genesis`, `test_repositorio_recusa_evento_com_hash_que_nao_confere` | Passou |
| `correlation_id` só UUID; relógio com fuso; limite do laço de automáticas | `test_correlation_id_precisa_ser_uuid` (4), `test_correlation_id_maiusculo_e_normalizado`, `test_relogio_sem_fuso_e_recusado_e_nada_e_gravado`, `test_laco_de_automaticas_e_interrompido` | Passou |
| RN10 com versão só da IA (`ultimo_editor_id=None`) aprovável; não informado (`NAO_INFORMADO`) → `ValueError` | `test_versao_gerada_pela_ia_sem_editor_pode_ser_aprovada`, `test_ultimo_editor_nao_informado_ao_aprovar_e_value_error` | Passou |
| Destino que nenhuma transição alcança (`recebida`) → 403 sem `situacao_atual` | `test_destino_sem_transicao_recebida_e_403_sem_situacao_atual` (44 casos) | Passou |
| `ator_papel` sempre no CHECK do PR #86 (`sistema` + enum `Papel`); equipe exige papel do contrato | `test_papeis_de_ator_iguais_ao_check_do_historico`, `test_enum_igual_ao_contrato[Papel]`, `test_ator_da_equipe_exige_papel_do_contrato` (5), `test_ator_papel_gravado_esta_sempre_no_check_do_banco` | Passou |
| `ultimo_editor_id` que não é UUID nem `None` (ex.: id em texto) → `TypeError`, nada gravado; tipo público `EditorDaVersao` | `test_ultimo_editor_que_nao_e_uuid_e_type_error_e_nada_e_gravado` (2) | Passou |
| Cobertura ≥ 80% em `dominio/` | `pytest -q --cov` | 99% |

## Saídas (rodada final da revisão)
```
$ python scripts/verificar_segredos.py --todos
ok: 137 arquivo(s) sem segredos
$ ruff check .
All checks passed!
$ ruff format --check .
116 files already formatted
$ python scripts/validar_contratos.py
contratos ok
$ pytest -q tests/unit/test_dominio_*.py
311 passed in 0.68s
$ pytest -q --cov
src/seplag_ia/core/erros.py                   33      0   100%
src/seplag_ia/dominio/auditoria.py            59      0   100%
src/seplag_ia/dominio/estados.py              57      0   100%
src/seplag_ia/dominio/maquina_estados.py     148      1    99%   362
src/seplag_ia/dominio/permissoes.py           31      0   100%
src/seplag_ia/dominio/repositorios.py        137      2    99%   242, 299
TOTAL                                        556      4    99%
608 passed, 16 skipped in 18.05s   (os 16 pulados são de integração: sem DATABASE_URL)
```

## Demonstração (armazenamento em memória, CPF fictício no motivo)
Reprovar → editar → tentativas barradas → aprovação por outra pessoa → transição inválida:
```
editor aprova a própria edição: 403 segregacao-de-funcoes extensoes={}
não dono tenta cancelar: 404 nao-encontrado extensoes={}
auditor tenta reprovar: 403 sem-permissao extensoes={'permissao': 'minuta:aprovar'}
  aguardando_revisao -> reprovada            auto=False papel=revisor  motivo=Falta a fonte. Contato [CPF]
           reprovada -> em_correcao          auto=True  papel=sistema  motivo=None
         em_correcao -> aguardando_revisao   auto=False papel=revisor  motivo=None
  aguardando_revisao -> aprovada             auto=False papel=gestor   motivo=None
            aprovada -> respondida           auto=True  papel=sistema  motivo=None
final: respondida versao: 6
cadeia: ResultadoVerificacao(integra=True, posicao=None, motivo=None)
409 A solicitação está em "respondida" e não pode ir para "em_correcao". {'situacao_atual': 'respondida'}
```
`versao_linha_esperada` é o controle interno de concorrência da linha `app.solicitacao`; a versão da
minuta do contrato (`DecisaoEntrada.versao`) é conferida pelo serviço de revisão (#31).

## Bug encontrado e corrigido durante os testes
`aprovada → respondida` chamada diretamente (retomada pelo job diário) não publicava a versão aprovada;
só a cadeia automática publicava. Correção: a publicação passou para dentro da gravação de qualquer
transição que chega em `respondida`. Regressão: `test_sistema_retoma_aprovada_parada_publicando` e a
verificação de `pub.chamadas` no teste das transições válidas.
