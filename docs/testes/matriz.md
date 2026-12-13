# Matriz de testes

Liga cada critério de aceite ao teste ou à evidência que o comprova. Atualize a cada issue.

## Issue #6: pyproject, ruff e CI (Fase F0)

Evidências completas: [`docs/evidencias/F0/06-ci-e-qualidade.md`](../evidencias/F0/06-ci-e-qualidade.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| `pip install -e .[dev]` funciona em Linux | Instalação limpa em venv novo (Python 3.12.3); importa `seplag_ia` e os 6 subpacotes; `tests/unit/test_estrutura_pacotes.py` | Passou | 2026-12-12 |
| `pip install -e .[dev]` funciona em WSL | Mesmo caminho do Linux; não executado em WSL | Pendente | 2026-12-12 |
| CI roda ruff, pytest e verificador de segredos em todo PR | `tests/unit/test_ci_workflow.py` (validação textual do `ci.yml`) e simulação local na ordem do workflow | Passou localmente; CI real após o push | 2026-12-12 |
| Verificador de segredos detecta chave falsa e aceita placeholders | `tests/unit/test_verificar_segredos.py` (17 casos) | Passou | 2026-12-12 |
| Badge do CI no README | `tests/unit/test_ci_workflow.py` (badge) | Passou | 2026-12-12 |
| Estrutura `src/seplag_ia` com os subpacotes da arquitetura | `tests/unit/test_estrutura_pacotes.py` | Passou | 2026-12-12 |
| pre-commit com ruff e verificador de segredos | `pre-commit run --all-files` (3 hooks) | Passou | 2026-12-12 |
| DoD: `pytest -q`, `ruff check` limpos, sem segredos | Ver evidências | Passou (32 testes) | 2026-12-12 |
| Cobertura mínima de 80% em `dominio/`, `core/`, `ia/` | Cobertura configurada sem `fail_under`; piso fica para a issue #22 | Adiado (#22) | 2026-12-12 |

## Issue #9: esqueleto da API (Fase F0)

Evidências completas: [`docs/evidencias/F0/09-esqueleto-api.md`](../evidencias/F0/09-esqueleto-api.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| GET /health 200 com versão (schema `Saude`) | `tests/unit/test_api_esqueleto.py`, `tests/unit/test_api_contrato_e_bordas.py`; validação ao vivo | Passou | 2026-12-12 |
| Erro padronizado RFC 7807 (schema `Problema`) em 400/404/405/422/500 | `test_api_contrato_e_bordas.py::test_erros_batem_com_schema_problema` | Passou | 2026-12-12 |
| correlation_id propagado (maiúsculo, vazio, 10 KB, CRLF) | `test_api_esqueleto.py`, `test_api_contrato_e_bordas.py` | Passou | 2026-12-12 |
| Sem PII/valor enviado em 422, 500 e logs | `test_422_nao_ecoa_*`, `test_500_nao_vaza_*`, `test_log_json_*`, `test_privacidade.py` | Passou | 2026-12-12 |
| CORS (permitida, negada, preflight inválido) | `test_api_esqueleto.py`, `test_api_contrato_e_bordas.py` | Passou | 2026-12-12 |
| /docs e /openapi.json só fora de produção | `test_docs_e_openapi_por_ambiente` | Passou | 2026-12-12 |
| Entrada Vercel `api/index.py` | testes + instalação limpa e sem pacote | Passou (versão `desconhecida` sem metadados, risco B1) | 2026-12-12 |
| DoD: ruff, segredos, pytest, cobertura >= 80% | 115 testes; api+core 98% | Passou | 2026-12-12 |

## Issues #11 e #81: migrações base (Fase F0)

Todos os testes estão em `tests/integration/test_migracoes_base.py` e rodam num banco descartável.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| 8 schemas criados | `test_schemas_existem` | Passou | 2026-12-12 |
| Tabelas do ER do §15, com `COMMENT ON` em todas as tabelas e colunas | `test_tabelas_do_modelo_existem`, `test_toda_tabela_e_coluna_tem_comentario` | Passou | 2026-12-12 |
| `transicao_permitida` com 18 pares + trigger | `test_transicoes_iguais_ao_diagrama`, `test_trigger_aceita_so_as_transicoes_da_tabela` (110 pares), `test_historico_recusa_transicao_invalida` | Passou | 2026-12-12 |
| Protocolo sequencial por ano, sem colisão | `test_protocolo_*` (inclui 4 conexões simultâneas e virada de ano em Cuiabá) | Passou | 2026-12-12 |
| `audit.evento` append-only com cadeia de hash | `test_auditoria_so_aceita_insercao`, `test_evento_inconsistente_e_recusado`, `test_cadeia_*`, `test_adulteracao_e_detectada` | Passou | 2026-12-12 |
| Permissões iguais à matriz do `docs/01` §5 e ao contrato (#81) | `test_permissoes_iguais_a_matriz_dos_requisitos` | Passou | 2026-12-12 |
| Seeds idempotentes e `migrate.py` limpo duas vezes (#81) | `test_seeds_sao_idempotentes`; `test_aplica_migracoes_do_repositorio_duas_vezes` (`test_migrate_banco.py`) | Passou | 2026-12-12 |

## Issue #13: validador do acervo (Fase F0)

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Valida contra `acervo_gemini.v1.json` | `tests/unit/test_validar_acervo.py` (`test_violacao_de_contrato`, `test_cada_campo_obrigatorio_ausente_e_nomeado`) | Passou | 2026-12-12 |
| Integridade dos IDs (`documento_id`, `fatos_ids`, duplicados, prefixo, nome do arquivo) | `test_documento_id_orfao`, `test_fatos_ids_orfao_e_repetido`, `test_id_*`, `test_lote_diverge_do_nome_do_arquivo` | Passou | 2026-12-12 |
| JSON malformado ou com tipos errados gera mensagem, sem traceback | `test_arquivo_ilegivel_e_erro_claro`, `test_chave_repetida_e_erro`, `test_tipos_errados_nunca_quebram_o_script` | Passou | 2026-12-12 |
| Roda no CI para `data/acervo/gemini/*.json` (pasta vazia passa) | passo "Validar acervo" do `ci.yml`; `test_ci_valida_o_acervo_antes_dos_contratos`, `test_pasta_vazia_passa_com_mensagem`, `test_valida_todos_os_lotes_da_pasta` | Passou localmente; CI real após o push | 2026-12-12 |
| Lote mínimo (só campos obrigatórios, lote GERAL) passa; datas inexistentes em todos os campos de data; aviso de trecho longo também em regras | `test_lote_minimo_so_com_campos_obrigatorios_passa`, `test_data_inexistente_em_cada_campo_de_data_do_documento`, `test_trecho_longo_de_regra_de_negocio_vira_aviso` (QA: 3 mutações sobreviventes mortas) | Passou | 2026-12-12 |
| Ajustes da revisão: log sem injeção de comandos do GitHub Actions, ID só em ASCII, aviso de vigência invertida, limites de 80 e 600 caracteres | `test_seguro_*`, `test_*_nao_injeta_comando_no_log`, `test_id_com_caractere_fora_de_ascii_e_erro`, `test_vigencia_invertida_vira_aviso`, `test_valor_longo_e_cortado_em_80_caracteres`, `test_trecho_de_exatamente_600_caracteres_nao_gera_aviso` | Passou | 2026-12-12 |

## Issue #42: pipeline do acervo (Fase F1)

Testes em `tests/unit/test_acervo_download.py`, `tests/unit/test_acervo_extracao.py` e `tests/integration/test_acervo_carga.py` (banco descartável). Cobertura do pacote `pipelines/acervo`: 99% (carga 99%, download 99%, extração 98%).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Baixa com retentativa e SHA-256 | `test_repete_status_transitorio_com_espera_exponencial`, `test_desiste_apos_o_numero_de_tentativas`, `test_respeita_retry_after_com_teto`, `test_repete_falha_de_rede_alternando_o_ip`, `test_baixa_e_conecta_no_ip_conferido`; SHA no ponta a ponta (`ck_arquivo_sha256` do banco) | Passou | 2026-12-12 |
| Proteção contra SSRF (IP não público, redirecionamento, credenciais) | `test_bloqueia_ip_nao_publico_mesmo_entre_publicos`, `test_confere_cada_redirecionamento`, `test_recusa_url_fora_do_padrao`; ponta a ponta: hosts que resolvem para 10.0.0.5 e 169.254.169.254 vão à quarentena e o servidor não recebe requisição | Passou | 2026-12-12 |
| bronze.arquivo (original guardado, repetido reaproveitado) | `test_carga_completa`, `test_arquivo_ja_guardado_como_anexo_e_reaproveitado`, `test_erro_de_extracao_preserva_a_versao_ativa` | Passou | 2026-12-12 |
| silver documento / versão / página (PDF, HTML, DOCX, XLSX, ODT, CSV, JSON) | `tests/unit/test_acervo_extracao.py` (66 casos); `test_ponta_a_ponta_pelo_cli_com_servidor_simulado` (CLI real, servidor HTTP real, 4 formatos gerados em memória, validador real; PDF 2 páginas, XLSX 1 página por aba) | Passou | 2026-12-12 |
| Trechos literais verificados (pg_trgm >= 0,8 e números conferem) | `test_limite_de_semelhanca_de_0_8` (0,852 verifica; 0,716 e 0,473 não), `test_o_banco_recusa_verificado_abaixo_de_0_8`, `test_numeros_conferem_exige_o_numero_com_a_palavra_seguinte` (7 casos), `test_versao_nova_e_volta_a_antiga`, `test_trecho_entre_paginas`, `test_numero_da_pagina_vizinha_nao_valida_trecho_divergente` | Passou | 2026-12-12 |
| Semelhança exatamente 0,800 verifica (limite inclusivo) | `test_semelhanca_exatamente_0_8_verifica` (defeito achado pelo QA e corrigido) | Passou | 2026-12-12 |
| Idempotente | `test_segunda_execucao_nao_altera_nada`; ponta a ponta: 2 execuções pelo CLI, dados idênticos | Passou | 2026-12-12 |
| Quarentena recebe inválidos e resolve quando o problema some | `test_lote_invalido_vai_para_quarentena_e_nao_para_os_outros`, `test_falha_de_download_preserva_a_versao_ativa`, `test_sem_texto_aguarda_ocr_e_resolve_quando_o_texto_aparece`, `test_fato_mudado_e_conferido_mesmo_sem_download` | Passou | 2026-12-12 |
| Pipeline nunca autoriza; retira a autorização ao mudar o conteúdo ou sair do lote | `test_carga_completa` (`autorizados == []`), `test_versao_nova_e_volta_a_antiga`, `test_o_que_sai_do_lote_fica_fora_de_uso`; mutações M08, M09 mortas | Passou | 2026-12-12 |
| Consultas de `docs/dados/acervo.md` funcionam | `test_consultas_da_documentacao_rodam_sobre_dados_carregados` (extrai os 6 blocos SQL do próprio arquivo) | Passou | 2026-12-12 |
| Desempenho da conferência (RNF) | `test_conferencia_de_300_paginas_e_30_fatos`: 300 páginas e 30 fatos, ~11,7 s (0,39 s por fato); limite do teste 90 s | Passou | 2026-12-12 |
| Autorização vale só para a versão lida e cai se mudar a citação ou a vigência | `test_autorizacao_da_versao_antiga_nao_libera_a_nova`, `test_versao_autorizada_precisa_ser_do_mesmo_documento`, `test_mudar_citacao_ou_vigencia_retira_a_autorizacao`, `test_mudar_so_a_data_de_acesso_mantem_a_autorizacao` | Passou | 2026-12-12 |
| Página de bloqueio ou código HTML variável não mexe na versão boa | `test_html_sem_texto_preserva_a_versao_boa`, `test_html_com_codigo_diferente_e_mesmo_texto_nao_cria_versao` | Passou | 2026-12-12 |
| Arquivos hostis: gzip que não produz saída, DOCTYPE em aba `.bin`, página faltante na quebra | `test_limites_valem_para_gzip_que_nao_produz_saida`, `test_xlsx_recusa_doctype_em_aba_com_outra_extensao`, `test_trecho_nao_atravessa_pagina_que_falta` | Passou | 2026-12-12 |

Mutação (cópia fora do repositório, 20 mutantes): 14 mortos pela suíte existente; 6 sobreviveram. Três (M01 limite 0,5, M05 `ck_fato_verificado` 0,5, M07 número sem a palavra seguinte) foram mortos pelos testes novos desta seção. Mutantes equivalentes: M12 (HTML tem uma página só) e M15 (Python 3.13 já trata IPv4 mapeado em `is_global`). M03 (`>=` vira `>`) é coberto por `test_semelhanca_exatamente_0_8_verifica`. A mutação foi feita antes das correções da revisão.
