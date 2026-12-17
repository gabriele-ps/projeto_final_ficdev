# Matriz de testes

Liga cada critério de aceite ao teste ou à evidência que o comprova, issue por issue, na ordem em que foram feitas. As datas são as da última conferência de cada linha; as linhas que estavam pendentes foram revistas na conferência da banca de 16/12/2026 ([`docs/evidencias/F4/conferencia-banca.md`](../evidencias/F4/conferencia-banca.md)).

Visão por requisito (RF → implementação → evidência) e checklist dos entregáveis do PDF §11: [`docs/checklist-entrega.md`](../checklist-entrega.md).

## Issue #6: pyproject, ruff e CI (Fase F0)

Evidências completas: [`docs/evidencias/F0/06-ci-e-qualidade.md`](../evidencias/F0/06-ci-e-qualidade.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| `pip install -e .[dev]` funciona em Linux | Instalação limpa em venv novo (Python 3.12.3); importa `seplag_ia` e os 6 subpacotes; `tests/unit/test_estrutura_pacotes.py` | Passou | 2026-12-12 |
| `pip install -e .[dev]` funciona em WSL | Mesmo caminho do Linux; não executado em WSL | Não testado em WSL (Linux: passou na conferência da banca, 16/12) | 2026-12-16 |
| CI roda ruff, pytest e verificador de segredos em todo PR | `tests/unit/test_ci_workflow.py` (validação textual do `ci.yml`) e simulação local na ordem do workflow | Passou localmente; CI real após o push | 2026-12-12 |
| Verificador de segredos detecta chave falsa e aceita placeholders | `tests/unit/test_verificar_segredos.py` (17 casos) | Passou | 2026-12-12 |
| Badge do CI no README | `tests/unit/test_ci_workflow.py` (badge) | Passou | 2026-12-12 |
| Estrutura `src/seplag_ia` com os subpacotes da arquitetura | `tests/unit/test_estrutura_pacotes.py` | Passou | 2026-12-12 |
| pre-commit com ruff e verificador de segredos | `pre-commit run --all-files` (3 hooks) | Passou | 2026-12-12 |
| DoD: `pytest -q`, `ruff check` limpos, sem segredos | Ver evidências | Passou (32 testes) | 2026-12-12 |
| Cobertura mínima de 80% em `dominio/`, `core/`, `ia/` | `fail_under = 80` + passo `coverage report` no CI; 99.62% ([evidência](../evidencias/F1/22-cobertura.md)) | Passou | 2026-12-12 |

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
| Entrada Vercel `api/index.py` | testes + instalação limpa e sem pacote | Retirado na `v1.0.1`: o deploy na Vercel saiu do escopo (ADR-009), e o arquivo e os testes foram removidos | 2026-12-12 |
| DoD: ruff, segredos, pytest, cobertura >= 80% | 115 testes; api+core 98% | Passou | 2026-12-12 |

## Issue #43: gerador de dados fictícios (Fase F1)

Testes em `tests/unit/test_dados_ficticios.py` e, com banco, `tests/integration/test_carga_dados_ficticios.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| CPFs válidos marcados como fictícios | `test_cpfs_validos_*`, `test_usuarios_marcados_*` | Passou | 2026-12-12 |
| Distribuições realistas | `test_demanda_*`, `test_solicitacoes_so_dos_servicos_formais_*`, `test_lote_padrao_cobre_*`, `test_indicadores_*`, `test_ha_pendencias_*` (faixas hipotéticas, sem estatística real) | Passou | 2026-12-12 |
| Reprodutível por seed | `test_mesmos_parametros_mesmo_lote`, `test_exportacao_identica_*` | Passou | 2026-12-12 |
| Histórico só com transições permitidas e datas coerentes | `test_historico_*`, `test_complementacao_*`, `test_referencias_*` | Passou | 2026-12-12 |
| Alimenta o dashboard e os testes | Arquivos: `test_script_exporta`. Banco: 7 testes de integração, com as migrações da #11 (commit `281233e`), em banco descartável | Passou; no CI, pulado até o merge da #11. Dashboard ainda não existe | 2026-12-12 |
| Carga recusa produção e banco remoto | `test_destino_recusado`, `test_script_recusa_producao_antes_de_gerar` | Passou | 2026-12-12 |
| Invariantes em tamanhos mínimos e extremos (QA independente) | `test_invariantes_em_tamanhos_minimos_e_extremos` (20 combinações de seed e tamanho), `test_texto_gerado_sem_cpf_nem_email_plausivel`; varredura de 194 lotes fora do repositório, com 1 achado (D1), corrigido: `test_conversa_de_origem_nao_comeca_antes_do_periodo` | Passou | 2026-12-12 |
| Determinismo entre processos | `test_arquivos_identicos_entre_processos_com_hash_e_fuso_diferentes` (PYTHONHASHSEED e TZ diferentes) | Passou | 2026-12-12 |
| Argumentos inválidos do script | `test_script_recusa_argumento_malformado_com_codigo_2`, `test_script_recusa_fora_dos_limites_sem_gravar_nada`; datas extremas terminavam em traceback (D2), corrigido: `test_script_recusa_data_fora_do_intervalo` | Passou | 2026-12-12 |
| Barreira da carga (vários hosts, host na query, socket, hostaddr, PGHOST/PGSERVICE/PGHOSTADDR, AMBIENTE) | `test_destino_remoto_ou_ambiguo_recusado_em_desenvolvimento`, `test_ambiente_*`, `test_pghost_*`, `test_variavel_que_desvia_*` | Passou | 2026-12-12 |
| Carga com as migrações da #11 (PR #86, commit `281233e`): ordem das mensagens, carga repetida sem tocar linhas, nada em sessão/OTP/notificação/auditoria | `test_ordem_das_mensagens_*`, `test_carga_repetida_nao_toca_*`, `test_carga_so_cria_contas_pendentes_*` | Passou (7 testes de integração) | 2026-12-12 |
| Registros iguais ao contrato 1.3.0: respostas, pendências, citações e feedbacks (revisão do PR #88) | `test_registros_seguem_o_contrato_da_api`, `test_conferencia_do_contrato_acusa_erro` | Passou | 2026-12-13 |
| Transições iguais às do domínio (revisão do PR #88) | `test_transicoes_iguais_as_do_dominio` | Passou | 2026-12-13 |
| Serviços e prazos lidos do catálogo, sem fonte inventada (revisão do PR #88) | `test_mudar_o_catalogo_muda_os_servicos_e_os_prazos`, `test_prazo_da_pendencia_vem_do_catalogo_sem_fonte_inventada` | Passou | 2026-12-13 |
| `eh_cpf_ficticio()` e marca nas perguntas e pendências (revisão do PR #88) | `test_reconhece_cpf_ficticio`, `test_todo_cpf_gerado_e_reconhecido`, `test_textos_marcados_e_sem_senha` | Passou | 2026-12-13 |
| Carga nas regras novas do banco: títulos cifrados, complementações, resposta que não nasce aprovada | `test_titulos_e_complementacoes_entram_com_o_cifrador_da_api`, `test_versoes_da_resposta_terminam_na_situacao_gerada`, `test_pedidos_de_complementacao_batem_com_o_historico` | Passou (10 testes de integração) | 2026-12-13 |
| A API lê os dados fictícios: mesa, pedidos, conversas e complementações (#235) | `tests/integration/test_ficticios_na_api.py` | Passou (4 testes de integração) | 2026-12-15 |

## Issue #13: validador do acervo (Fase F0)

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Valida contra `acervo_gemini.v1.json` | `tests/unit/test_validar_acervo.py` (`test_violacao_de_contrato`, `test_cada_campo_obrigatorio_ausente_e_nomeado`) | Passou | 2026-12-12 |
| Integridade dos IDs (`documento_id`, `fatos_ids`, duplicados, prefixo, nome do arquivo) | `test_documento_id_orfao`, `test_fatos_ids_orfao_e_repetido`, `test_id_*`, `test_lote_diverge_do_nome_do_arquivo` | Passou | 2026-12-12 |
| JSON malformado ou com tipos errados gera mensagem, sem traceback | `test_arquivo_ilegivel_e_erro_claro`, `test_chave_repetida_e_erro`, `test_tipos_errados_nunca_quebram_o_script` | Passou | 2026-12-12 |
| Roda no CI para `data/acervo/gemini/*.json` (pasta vazia passa) | passo "Validar acervo" do `ci.yml`; `test_ci_valida_o_acervo_antes_dos_contratos`, `test_pasta_vazia_passa_com_mensagem`, `test_valida_todos_os_lotes_da_pasta` | Passou localmente; CI real após o push | 2026-12-12 |
| Lote mínimo (só campos obrigatórios, lote GERAL) passa; datas inexistentes em todos os campos de data; aviso de trecho longo também em regras | `test_lote_minimo_so_com_campos_obrigatorios_passa`, `test_data_inexistente_em_cada_campo_de_data_do_documento`, `test_trecho_longo_de_regra_de_negocio_vira_aviso` (QA: 3 mutações sobreviventes mortas) | Passou | 2026-12-12 |
| Ajustes da revisão: log sem injeção de comandos do GitHub Actions, ID só em ASCII, aviso de vigência invertida, limites de 80 e 600 caracteres | `test_seguro_*`, `test_*_nao_injeta_comando_no_log`, `test_id_com_caractere_fora_de_ascii_e_erro`, `test_vigencia_invertida_vira_aviso`, `test_valor_longo_e_cortado_em_80_caracteres`, `test_trecho_de_exatamente_600_caracteres_nao_gera_aviso` | Passou | 2026-12-12 |
| Lotes reais (os 11 da #14, já na `develop`) | `python scripts/validar_acervo.py` → `acervo ok: 11 lote(s), 0 erro(s), 1 aviso(s)`. O aviso: `SEP02.json: fatos[26].localizacao: sem artigo, seção nem página` (para a curadoria; não reprova o CI) | Passou | 2026-12-13 |
| Validação dos lotes num lugar só (revisão do PR #87) | `validar_contratos.py` não lê mais os lotes; o passo "Validar acervo" do CI cobre o schema e a integridade | Passou | 2026-12-13 |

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
| Papel da aplicação só insere e lê `audit.evento` e não desliga triggers (revisão do PR #86) | `test_papel_da_aplicacao_so_insere_e_le_a_auditoria`, `test_direitos_do_papel_da_aplicacao`, `test_fluxo_da_solicitacao_com_o_papel_da_aplicacao`, `test_exclusao_de_conversa_e_anexo_com_o_papel_da_aplicacao`, `test_aprovacao_do_relatorio_com_o_papel_da_aplicacao` | Passou | 2026-12-12 |
| Catálogo de permissões do banco igual ao contrato (revisão do PR #86) | `test_catalogo_de_permissoes_igual_ao_contrato` | Passou | 2026-12-12 |
| Transições do relatório gerencial iguais às do domínio (revisão do PR #86) | `test_relatorio_segue_as_transicoes_do_dominio`, `test_relatorio_comeca_aguardando_revisao_e_tem_versao` | Passou | 2026-12-12 |
| Hash da auditoria não depende do fuso da sessão (revisão do PR #86) | `test_horario_sem_fuso_no_canonico_e_lido_em_utc`, `test_cadeia_de_hash_integra_em_qualquer_fuso` | Passou | 2026-12-12 |
| Todo texto livre do usuário e da complementação só em colunas cifradas (revisão do PR #86) | `test_texto_livre_so_existe_cifrado` (8 colunas) | Passou | 2026-12-13 |
| Resposta gravada não muda sem nova revisão, nem pela aplicação nem pelo dono (revisão do PR #86) | `test_resposta_aprovada_nao_muda_sem_nova_revisao`, `test_versao_da_resposta_so_e_aprovada_depois_da_revisao`, `test_anonimizacao_da_resposta_e_so_do_dono` | Passou | 2026-12-13 |
| Dono, data e chave da solicitação não mudam; a aplicação só altera as colunas previstas (revisão do PR #86) | `test_identificacao_da_solicitacao_nao_muda`, `test_colunas_que_a_aplicacao_pode_alterar`, `test_mensagem_e_citacao_so_mudam_nas_colunas_previstas` | Passou | 2026-12-13 |
| Original do acervo não é apagado, nem quando é igual a um anexo (revisão do PR #86) | `test_aplicacao_apaga_o_anexo_mas_nao_o_mesmo_arquivo_do_acervo` | Passou | 2026-12-13 |
| Valores iguais aos do contrato (1.3.0 a 1.4.1); erro da execução só com código (revisão do PR #86) | `test_execucoes_do_agente_aceitam_os_valores_do_contrato`, `test_codigo_por_email_aceita_as_finalidades_do_dominio`, `test_erro_da_execucao_so_aceita_codigo`, `test_aviso_so_guarda_o_codigo_do_erro_de_email` | Passou | 2026-12-13 |
| Relatório aprovado não muda de conteúdo nem ganha versão, também com gravação simultânea (revisão do PR #86) | `test_relatorio_so_muda_de_conteudo_com_nova_revisao`, `test_relatorio_sem_texto_nao_e_aprovado`, `test_aprovacao_espera_a_versao_que_esta_sendo_gravada` | Passou | 2026-12-13 |
| Reabertura e pedidos de complementação (revisão do PR #86) | `test_reabertura_aponta_para_a_solicitacao_de_origem`, `test_pedidos_de_complementacao_ficam_todos_registrados` | Passou | 2026-12-13 |
| Sequência de protocolos fechada para a aplicação (revisão do PR #86) | `test_aplicacao_nao_mexe_na_sequencia_de_protocolos` | Passou | 2026-12-13 |
| Desafio de código fictício, sem destinatário e sempre declarado (#143) | `test_desafio_ficticio_nao_tem_destinatario` | Passou | 2026-12-13 |
| Seeds idempotentes e `migrate.py` limpo duas vezes (#81) | `test_seeds_sao_idempotentes`; `test_aplica_migracoes_do_repositorio_duas_vezes` (`test_migrate_banco.py`) | Passou | 2026-12-12 |

## Issue #152: índice da busca do acervo (Fase F1)

Testes em `tests/integration/test_rag_indice.py`, com o papel `seplag_app`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Reindexar não duplica e guarda o histórico | `test_reindexar_desativa_e_nao_duplica` | Passou | 2026-12-14 |
| Arquivo novo com o mesmo texto pede reindexação | `test_arquivo_novo_com_o_mesmo_texto_pede_reindexacao` | Passou | 2026-12-14 |
| Todas as colunas com descrição, para o dicionário de dados | `test_todas_as_colunas_tem_descricao` | Passou | 2026-12-14 |
| Só entra na busca o que o curador autorizou, na versão que ele leu; revogado vem marcado | `test_so_entra_na_busca_o_que_o_curador_autorizou`, `test_trecho_sem_versao_conferida_e_recusado`, `test_revogado_aparece_marcado` | Passou | 2026-12-14 |
| Busca por texto sem acento e com flexão; busca por vetor usa o HNSW e não perde resultado com filtro | `test_busca_por_texto_ignora_acento_e_flexao`, `test_busca_por_vetor_usa_o_indice_e_nao_perde_resultado_com_filtro` | Passou | 2026-12-14 |
| Trecho inválido é recusado; a aplicação só desativa | `test_trecho_invalido_e_recusado`, `test_versao_precisa_ser_do_mesmo_documento`, `test_aplicacao_so_desativa_o_trecho` | Passou | 2026-12-14 |
| Cache de embeddings; comandos da documentação | `test_cache_de_embeddings_aceita_repeticao`, `test_consultas_da_documentacao` | Passou | 2026-12-14 |

## Issue #42: pipeline do acervo (Fase F1)

Testes em `tests/unit/test_acervo_download.py`, `tests/unit/test_acervo_extracao.py` e `tests/integration/test_acervo_carga.py` (banco descartável). Cobertura do pacote `pipelines/acervo`: 99% (carga 99%, download 99%, extração 98%).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Baixa com retentativa e SHA-256 | `test_repete_status_transitorio_com_espera_exponencial`, `test_desiste_apos_o_numero_de_tentativas`, `test_respeita_retry_after_com_teto`, `test_repete_falha_de_rede_alternando_o_ip`, `test_baixa_e_conecta_no_ip_conferido`; SHA no ponta a ponta (`ck_arquivo_sha256` do banco) | Passou | 2026-12-12 |
| Proteção contra SSRF (IP não público, redirecionamento, credenciais) | `test_bloqueia_ip_nao_publico_mesmo_entre_publicos`, `test_confere_cada_redirecionamento`, `test_recusa_url_fora_do_padrao`; ponta a ponta: hosts que resolvem para 10.0.0.5 e 169.254.169.254 vão à quarentena e o servidor não recebe requisição | Passou | 2026-12-12 |
| bronze.arquivo (original guardado, repetido reaproveitado) | `test_carga_completa`, `test_arquivo_igual_a_um_anexo_ganha_linha_propria_no_acervo`, `test_erro_de_extracao_preserva_a_versao_ativa` | Passou | 2026-12-12 |
| silver documento / versão / página (PDF, HTML, DOCX, XLSX, ODT, CSV, JSON) | `tests/unit/test_acervo_extracao.py` (66 casos); `test_ponta_a_ponta_pelo_cli_com_servidor_simulado` (CLI real, servidor HTTP real, 4 formatos gerados em memória, validador real; PDF 2 páginas, XLSX 1 página por aba) | Passou | 2026-12-12 |
| Trechos literais verificados (pg_trgm >= 0,8 e números conferem) | `test_limite_de_semelhanca_de_0_8` (0,852 verifica; 0,716 e 0,473 não), `test_o_banco_recusa_verificado_abaixo_de_0_8`, `test_numeros_conferem_exige_o_numero_com_a_palavra_seguinte` (7 casos), `test_versao_nova_e_volta_a_antiga`, `test_trecho_entre_paginas`, `test_numero_da_pagina_vizinha_nao_valida_trecho_divergente` | Passou | 2026-12-12 |
| Semelhança exatamente 0,800 verifica (limite inclusivo) | `test_semelhanca_exatamente_0_8_verifica` (defeito achado pelo QA e corrigido) | Passou | 2026-12-12 |
| Idempotente | `test_segunda_execucao_nao_altera_nada`; ponta a ponta: 2 execuções pelo CLI, dados idênticos | Passou | 2026-12-12 |
| Quarentena recebe inválidos e resolve quando o problema some | `test_lote_invalido_vai_para_quarentena_e_nao_para_os_outros`, `test_falha_de_download_preserva_a_versao_ativa`, `test_sem_texto_aguarda_ocr_e_resolve_quando_o_texto_aparece`, `test_fato_mudado_e_conferido_mesmo_sem_download` | Passou | 2026-12-12 |
| Pipeline nunca autoriza; retira a autorização ao mudar o conteúdo ou sair do lote | `test_carga_completa` (`autorizados == []`), `test_versao_nova_e_volta_a_antiga`, `test_o_que_sai_do_lote_fica_fora_de_uso`; mutações M08, M09 mortas | Passou | 2026-12-12 |
| Consultas de `docs/dados/acervo.md` funcionam | `test_consultas_da_documentacao_rodam_sobre_dados_carregados` (extrai os 6 blocos SQL do próprio arquivo) | Passou | 2026-12-12 |
| Desempenho da conferência (RNF) | `test_conferencia_de_300_paginas_e_30_fatos`: 300 páginas e 30 fatos, ~11,7 s (0,39 s por fato); limite do teste 90 s | Passou | 2026-12-12 |
| Autorização vale só para a versão lida e cai se mudar a citação ou a vigência | `test_autorizacao_da_versao_antiga_nao_libera_a_nova`, `test_versao_autorizada_precisa_ser_do_mesmo_documento`, `test_mudar_citacao_ou_vigencia_retira_a_autorizacao`, `test_mudar_so_a_data_de_acesso_mantem_a_autorizacao` | Passou | 2026-12-12 |
| Página de bloqueio ou código HTML variável não mexe na versão boa | `test_html_sem_conteudo_preserva_a_versao_boa`, `test_html_com_codigo_diferente_e_mesmo_texto_nao_cria_versao` | Passou | 2026-12-13 |
| Página só com menu, formulário ou aviso vai para a quarentena e não vira texto do acervo | `test_html_com_pouco_texto`, `test_html_no_limite_de_texto`, `test_pagina_so_com_menu_nao_vira_versao_e_se_resolve_com_o_conteudo`; nos 11 lotes reais, as 18 páginas sem conteúdo foram recusadas e nenhuma página útil se perdeu | Passou | 2026-12-13 |
| Arquivos hostis: gzip que não produz saída, DOCTYPE em aba `.bin`, página faltante na quebra | `test_limites_valem_para_gzip_que_nao_produz_saida`, `test_xlsx_recusa_doctype_em_aba_com_outra_extensao`, `test_trecho_nao_atravessa_pagina_que_falta` | Passou | 2026-12-12 |

Mutação (cópia fora do repositório, 20 mutantes): 14 mortos pela suíte existente; 6 sobreviveram. Três (M01 limite 0,5, M05 `ck_fato_verificado` 0,5, M07 número sem a palavra seguinte) foram mortos pelos testes novos desta seção. Mutantes equivalentes: M12 (HTML tem uma página só) e M15 (Python 3.13 já trata IPv4 mapeado em `is_global`). M03 (`>=` vira `>`) é coberto por `test_semelhanca_exatamente_0_8_verifica`. A mutação foi feita antes das correções da revisão.

## Issue #45: camada gold (Fase F2)

Todos os testes estão em `tests/integration/test_gold.py` e rodam num banco descartável.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Estrela do `docs/02` §12 | `test_gold_so_tem_as_colunas_previstas`, `test_dimensoes_iguais_ao_catalogo_e_aos_estados`, `test_calendario_sem_buracos` | Passou | 2026-12-13 |
| Carga idempotente, inclusive simultânea | `test_carga_repetida_nao_muda_nada_e_registra_a_execucao`, `test_cargas_simultaneas_esperam_a_vez`, `test_carga_nao_espera_o_pipeline_do_acervo` | Passou | 2026-12-13 |
| Pseudonimização do revisor e nenhum dado pessoal | `test_revisor_tem_pseudonimo_estavel`, `test_gold_nao_tem_valor_pessoal`, `test_aplicacao_le_e_carrega_mas_nao_grava`, `test_funcao_da_carga_e_segura` | Passou | 2026-12-13 |
| Contagem origem × destino | `test_contagem_da_origem_igual_a_do_destino`, `test_custo_da_origem_igual_ao_do_destino`, `test_custo_desconhecido_e_avisado` | Passou | 2026-12-13 |
| Conteúdo dos fatos e indicadores do §8.3 só com a gold | `test_solicitacao_no_fuso_de_cuiaba_com_tempo_prazo_e_canal`, `test_interacoes_do_chat`, `test_resposta_bloqueada_nao_conta_como_sem_evidencia`, `test_metricas_saem_so_da_gold`, `test_documento_com_versao_nova_deixa_de_contar_como_autorizado` | Passou | 2026-12-13 |
| Mudança e exclusão na origem | `test_mudanca_de_situacao_atualiza_a_linha_e_preserva_o_prazo_da_decisao`, `test_conversa_apagada_sai_da_gold_e_a_solicitacao_fica` | Passou | 2026-12-13 |

## Issue #46: indicadores e snapshot (Fase F2)

Todos os testes estão em `tests/integration/test_kpis.py`. O recálculo em pandas parte das tabelas `app`, `audit` e `silver`, e não da gold.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Filtros de período, serviço e situação | `test_sql_bate_com_o_recalculo_em_pandas` (11 combinações), `test_periodo_inclui_as_duas_pontas_no_fuso_de_cuiaba`, `test_lista_vazia_e_o_mesmo_que_sem_filtro` | Passou | 2026-12-13 |
| Recálculo em pandas igual ao SQL | `test_sql_bate_com_o_recalculo_em_pandas`, `test_totais_batem_entre_si_e_com_a_origem` | Passou | 2026-12-13 |
| Snapshot com `versao_dados` | `test_snapshot_traz_os_mesmos_numeros_das_funcoes`, `test_versao_dados_depende_so_dos_dados_e_dos_filtros`, `test_versao_dados_e_o_sha256_do_conteudo`, `test_snapshot_recusa_filtro_invalido` | Passou | 2026-12-13 |
| Snapshot sem protocolo, pessoa nem texto livre | `test_snapshot_nao_leva_protocolo_pessoa_nem_texto_livre` | Passou | 2026-12-13 |
| Regras de borda: 24 horas, SLA, dias úteis, denominador zero, custo desconhecido | `test_custo_desconhecido_nao_aparece_como_zero`, `test_conversa_encerra_com_24_horas_sem_mensagem`, `test_conversa_vale_pela_ultima_mensagem_e_entra_inteira`, `test_sla_vence_no_fim_do_dia_e_conta_toda_decisao`, `test_vencendo_conta_dias_uteis`, `test_sem_dados_devolve_nulo_e_nunca_zero_ou_cem` | Passou | 2026-12-13 |
| Formato do contrato e direitos | `test_indicadores_no_formato_do_contrato`, `test_aplicacao_executa_e_public_nao` | Passou | 2026-12-13 |
| T5 | Vem do schema `qualidade`, na #47 | Passou | 2026-12-13 |

## Issue #48: dicionário, glossário e linhagem (Fase F3)

Testes em `tests/integration/test_governanca.py` e `tests/unit/test_gerar_dicionario.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| `dicionario.md` gerado do catálogo | `test_dicionario_do_repositorio_esta_atualizado`, `test_dicionario_traz_todas_as_tabelas_e_colunas`, `test_tudo_tem_descricao`, `test_dicionario_mostra_chaves_nulos_e_valores`, `test_comando_confere_e_acusa_arquivo_antigo` | Passou | 2026-12-13 |
| Glossário | `test_documentos_so_citam_o_que_existe`, `test_links_dos_documentos_existem` | Passou | 2026-12-13 |
| Linhagem em Mermaid, da fonte ao dashboard | `test_linhagem_do_painel_igual_ao_sql`, `test_linhagem_cita_todas_as_tabelas_de_dados` | Passou | 2026-12-13 |
| O gerador só roda em servidor local e não mostra a senha | `test_recusa_servidor_que_nao_e_local`, `test_recusa_endereco_remoto_vindo_do_ambiente`, `test_erro_de_conexao_nao_mostra_a_senha` | Passou | 2026-12-13 |

## Issue #148: controle do processamento automático (Fase F2)

Testes em `tests/integration/test_migracoes_base.py`, com o papel `seplag_app`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Duas execuções não pegam a mesma solicitação; só quem pegou libera; trava vencida volta a ficar livre | `test_so_uma_execucao_pega_a_solicitacao` | Passou | 2026-12-14 |
| Um resultado por etapa e item; erro só com código | `test_etapa_guarda_um_resultado_por_item` | Passou | 2026-12-14 |
| Saída apagada nas situações finais do domínio, também com o workflow ainda rodando | `test_saidas_somem_quando_a_solicitacao_termina`, `test_saida_espera_o_encerramento_em_andamento` | Passou | 2026-12-14 |

## Issue #12: catálogo de serviços v1 (Fase F0)

Todos os testes estão em `tests/unit/test_catalogo_servicos.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| SEP01–SEP10 + GERAL com nome, tag e tipo de atendimento iguais ao `docs/01` §2 | `test_catalogo_igual_a_tabela_dos_requisitos`, `test_solicitacao_formal_so_onde_o_tipo_de_atendimento_preve` | Passou | 2026-12-12 |
| Descrição simples em todos os serviços | `test_catalogo_valido` (schema exige de 20 a 160 caracteres) | Passou | 2026-12-12 |
| Perguntas de exemplo só do acervo, com resposta (RF29, #105) | `test_pergunta_de_exemplo_precisa_ter_resposta_no_acervo`, `test_perguntas_do_repositorio_vem_do_acervo`, `test_perguntas_de_exemplo_sao_opcionais`, `test_limites_das_perguntas`, `test_script_confere_as_perguntas` | Passou | 2026-12-13 |
| Pergunta copiada do acervo é tratada como não confiável (revisão do PR #113) | `test_pergunta_com_caractere_de_controle_e_recusada`, `test_pergunta_nao_injeta_comando_no_log`, `test_pergunta_com_dado_pessoal_e_recusada_e_nao_vai_para_o_log`, `test_lote_ilegivel_conta_um_erro_e_nao_esconde_os_outros`, `test_catalogo_invalido_nao_quebra_o_script` | Passou | 2026-12-13 |
| Prazos marcados como simulação até haver fonte | `test_prazos_sem_fonte_sao_simulacao`, `test_schema_rejeita` (prazo legal sem fonte e simulação com fonte) | Passou | 2026-12-12 |
| JSON Schema do arquivo, validado no CI | `test_schema_rejeita` (14 casos), `test_script_acusa_catalogo_ruim`, `test_script_acusa_schema_ruim`; `python scripts/validar_contratos.py` | Passou | 2026-12-12 |
| Compatível com `ServicoAdmin` do OpenAPI | `test_compativel_com_a_api`, `test_servico_preenchido_atende_ao_schema_e_a_api` | Passou | 2026-12-12 |

## Issue #26: cadastro e login com CPF, senha forte e JWT (parte sem banco, Fase F1)

Testes em `tests/unit/test_seguranca_*.py`, `test_dominio_autenticacao.py` e `test_api_auth.py`. Evidências: [`docs/evidencias/F1/26-auth.md`](../evidencias/F1/26-auth.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| CPF válido/inválido/repetido; dígitos Unicode recusados (cadastro 422, login 401 genérico) | `test_cpf_*`, `test_cpf_com_digitos_unicode_e_recusado_no_cadastro_e_generico_no_login` | Passou | 2026-12-12 |
| Política de senha e scrypt (RNF-SEG-01/02) | `test_senha_*`, `test_hash_*` | Passou | 2026-12-12 |
| JWT: `alg=none`, outro algoritmo, chave errada, sem `exp`, `tipo` errado, expirado, adulterado | `test_seguranca_tokens.py`; na API `test_bearer_forjado_ou_invalido_401_com_www_authenticate` (401 com `WWW-Authenticate: Bearer`) | Passou | 2026-12-12 |
| Refresh opaco não serve como Bearer e access não serve como refresh | `test_refresh_opaco_nao_serve_como_bearer` | Passou | 2026-12-12 |
| Rotação, reuso revoga a família, refresh após logout (erro igual ao desconhecido) | `test_rotacao_do_refresh`, `test_reuso_*`, `test_refresh_depois_do_logout_401_e_erro_identico_ao_desconhecido` | Passou | 2026-12-12 |
| Logout revoga o `sid`; access de sessão revogada é recusado | `test_logout_*`, `test_refresh_rotaciona_e_reuso_derruba_a_sessao` | Passou | 2026-12-12 |
| Código: expirado, 5 tentativas, uso único, de outro desafio/finalidade | `test_codigo_*`, `test_codigo_de_outro_desafio_nao_confirma` | Passou | 2026-12-12 |
| Sem enumeração: login genérico; cadastro duplicado indistinguível (status, cabeçalhos, tamanho, forma) | `test_login_erro_generico_*`, `test_cadastro_duplicado_indistinguivel_do_novo_em_status_cabecalhos_e_forma` | Passou | 2026-12-12 |
| Bloqueio progressivo com teto de 60 min | `test_bloqueio_progressivo`, `test_bloqueio_tem_teto_de_60_minutos` | Passou | 2026-12-12 |
| Regressão R2: acerto numa rajada de falhas não desfaz o bloqueio (`registrar_login_ok` condicionado a `bloqueado_ate`) | `test_corrida_acerto_nao_desfaz_bloqueio_gravado_pelas_falhas` (Barrier), `test_registrar_login_ok_respeita_bloqueio_vigente`; sonda_v3 caso B | Passou | 2026-12-12 |
| Respostas iguais ao contrato (`DesafioCodigo`, `LoginResposta`, `Tokens`, `UsuarioSessao`, `Problema`) | `test_api_auth.py` (schemas lidos de `contracts/openapi.yaml`) | Passou | 2026-12-12 |
| Sem PII/segredos em log e em erro (todos os atributos do `LogRecord`, inclusive `extra`) | `test_respostas_de_erro_e_logs_completos_sem_pii`, `test_fluxo_*_nao_registra_pii_nem_segredos` | Passou | 2026-12-12 |
| Atomicidade: 20 palpites paralelos → 5 comparações; desafio consumido nunca reabre; 10 falhas paralelas → `falhas_login=10` e bloqueio; refresh simultâneo revoga a sessão | `test_corrida_*` (com `threading.Barrier`); sonda do revisor | Passou | 2026-12-12 |
| scrypt com `maxmem` calculado (n=2¹⁶, r=8), parâmetros fora do limite, `ValueError` do OpenSSL e hash `None` → `False` | `test_scrypt_*`, `test_hash_ausente_ou_de_tipo_errado_nao_verifica` | Passou | 2026-12-12 |
| Convidado sem senha (`senha_hash`/`cpf` nulos): o mesmo 401 com scrypt fictício | `test_convidado_sem_senha_recebe_o_mesmo_401_e_roda_scrypt` | Passou | 2026-12-12 |
| Regressão R1: cadastro com o e-mail de conta pendente (CPF e senha diferentes) não troca `senha_hash`; depois da confirmação, a senha original entra e a do atacante dá 401 | `test_regressao_cadastro_com_email_de_conta_pendente_nunca_troca_a_senha`, `test_recadastro_pendente_qualquer_codigo_confirma_e_a_senha_e_a_original`; sonda_v3 caso A | Passou | 2026-12-12 |
| Janela de reenvio igual para desafio real e falso; janelas expiram e têm teto; contador de login inexistente sem PII | `test_janela_*`, `test_janelas_expiradas_sao_removidas_e_ha_teto`, `test_login_inexistente_grava_contador_sem_pii` | Passou | 2026-12-12 |
| Versão do termo/política diferente da vigente → 422 `aceite_termos.*` | `test_cadastro_com_versao_dos_termos_diferente_da_vigente*` | Passou | 2026-12-12 |
| JWT: `exp`/`iat` booleanos ou de outro tipo e `iat` no futuro recusados | `test_claims_com_valor_ou_tipo_invalido` | Passou | 2026-12-12 |
| `autenticar` recusa usuário não ativo; revogar todas as sessões do usuário | `test_autenticar_recusa_usuario_nao_ativo_com_sessao_valida`, `test_revogar_todas_as_sessoes_do_usuario` | Passou | 2026-12-12 |
| `preview`/`producao` sem persistência: a API sobe, `/health` 200 e a auth responde 503 `servico-indisponivel` (inclusive com memória injetada ou notificador de console), com log de erro | `test_publicado_sem_persistencia_sobe_e_so_a_auth_responde_503`, `test_publicado_nao_usa_memoria_injetada_em_silencio`, `test_publicado_com_*`, `test_503_esta_no_contrato_das_operacoes_de_auth` | Passou | 2026-12-12 |
| `refresh_token` ≤ 128 caracteres na API e no contrato 1.1.0 | `test_contrato_limita_refresh_token_a_128`, `test_refresh_acima_de_128_caracteres_422` | Passou | 2026-12-12 |
| DoD: ruff, segredos, contratos, pytest, cobertura >= 80% | 555 testes; `core/seguranca` 100%, `dominio/autenticacao.py` 99% | Passou | 2026-12-12 |
| Repositório Postgres, 2FA, SMTP, rate limit por tabela | Repositório Postgres: `autenticacao_postgres.py` (#164) e `tests/integration`. 2FA, SMTP e rate limit: fora do MVP (`docs/05` §4) | Postgres: passou (690 testes de integração, 16/12). O resto ficou fora do MVP | 2026-12-16 |

## Issue #28: solicitações, protocolo, idempotência, anexos e consulta (Fase F1, parte sem banco)

Evidências completas: [`docs/evidencias/F1/28-solicitacoes.md`](../evidencias/F1/28-solicitacoes.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| POST cria protocolo `SEPLAG-AAAA-NNNNNN` com `idempotency_key` | `test_dominio_solicitacoes.py` (formato, sequência, virada de ano em Cuiabá, 40 threads, repetição, corpo divergente, 30 threads com a mesma chave) e `test_api_solicitacoes.py` (201/200/409/400) | Passou (em memória) | 2026-12-13 |
| Upload validado (≤ 4 MB, *magic bytes*) | `test_dominio_anexos.py` e `test_api_solicitacoes.py` (limite exato, +1 byte → 413, conteúdo falso → 422, nome malicioso) | Passou | 2026-12-13 |
| Original em `bronze.arquivo` | `tests/integration/test_repositorio_solicitacoes.py`; conferido no banco na conferência da banca (`app.anexo.arquivo_id` → `bronze.arquivo`, SHA-256 checado por constraint) | Passou | 2026-12-16 |
| Multipart hostil (boundary ausente, duplicado ou enorme; parte sem `Content-Disposition`; dois arquivos; `filename` com traversal, NUL, CRLF, RLO e unicode; `Content-Length` mentiroso ou `²`; fluxo que passa do teto não é consumido) | `test_api_multipart_adversarial.py` (72 casos) | Passou (2 bugs corrigidos) | 2026-12-13 |
| Anexos hostis (4 194 304 e +1 byte, zip bomb como DOCX sem descompactar, ZIP sem `[Content_Types].xml`, DOCX x XLSX trocados, poliglota PDF+ZIP, PDF `.png`, JSON aninhado, vazio, nomes só com pontos ou longos) | `test_dominio_anexos_adversarial.py` | Passou (1 bug corrigido) | 2026-12-13 |
| Idempotência sob corrida (3 corpos, 30 threads), chave igual de donos diferentes, replay com anexo já vinculado, mesmo anexo em chaves diferentes, virada de ano 23:59:59 e 00:00:00 de Cuiabá | `test_api_solicitacoes_qa.py` (idempotência e `test_virada_do_ano_*`) | Passou | 2026-12-13 |
| Posse sem oráculo: anexo, protocolo, `anexo_ids` e `protocolo_origem` alheios dão a mesma resposta que ids inexistentes (status, cabeçalhos e corpo) | `test_anexo_alheio_*`, `test_protocolo_alheio_*`, `test_anexo_alheio_em_anexo_ids_*`, `test_protocolo_origem_alheio_*` | Passou | 2026-12-13 |
| JSON inteiro do solicitante sem valor de estado interno (11 estados, varredura de chaves e valores) e 409 convertido pela API | `test_json_inteiro_do_solicitante_*`, `test_409_do_solicitante_*`, `test_pendencias_so_aparecem_*`, `test_so_o_ultimo_pedido_humano_*`, `test_resposta_so_existe_em_respondida_*` | Passou | 2026-12-13 |
| Toda resposta do cenário (2xx, 4xx e 5xx, corpo e cabeçalhos) validada contra o contrato 1.3.0 | `test_toda_resposta_do_cenario_completo_valida_no_contrato` (`ClienteValidado`) | Passou | 2026-12-13 |
| Logs do fluxo inteiro sem descrição, campos, CPF, nome de arquivo nem chave de idempotência | `test_nenhum_log_do_fluxo_inteiro_*` | Passou | 2026-12-13 |
| 401 (token lixo, vazio, esquema errado, expirado), todos os papéis só com o que é seu, 503 em `preview`/`producao` nas 7 rotas sem revelar o motivo | `test_401_com_*`, `test_todo_papel_*`, `test_503_em_ambiente_publicado_*` | Passou | 2026-12-13 |
| GET minhas/detalhe só do dono | `test_detalhe_so_do_dono*`, `test_listar_minhas_so_do_dono*` (outro dono → 404) | Passou | 2026-12-13 |
| Situação pública (ADR-006), 409 convertido, pendências públicas (ADR-007) | `test_dominio_situacao_publica.py`, `test_nenhuma_resposta_2xx_do_solicitante_contem_estado_interno` (11 estados), `test_pendencias_*` | Passou | 2026-12-13 |
| 401/403/503 e logs sem CPF nem texto livre | `test_401_*`, `test_403_*`, `test_503_*`, `test_cpf_e_texto_livre_nunca_vao_ao_log` | Passou | 2026-12-13 |
| Correções da revisão (revisor + segurança): multipart com no máximo 5 partes e limites de cabeçalho antes do parser (400 em < 0,5 s com 20 mil parâmetros ou mil partes), boundary como prefixo de linha não corta o arquivo, upload no threadpool, anexo vinculado não é reaproveitado, paginação no repositório sem N+1, ciclo de complementação com horários empatados e invertidos, `atualizada_em`, `correlation_id` na auditoria, limites de `campos`, descrição igual ao `minLength`, macro, ZIP com mais de 10 mil entradas, M4A só de áudio, CSV fora de UTF-8, `"a.PDF "`, Vercel sem `AMBIENTE`, `seguro_para_producao` | Testes de regressão em `test_api_multipart_adversarial.py`, `test_dominio_anexos_adversarial.py`, `test_dominio_solicitacoes.py`, `test_api_solicitacoes*.py` e `test_core_config_correlacao_erros.py`; testes de tempo e corrida rodados 5 vezes | Passou | 2026-12-13 |
| DoD: ruff, segredos, contratos, pytest, cobertura >= 80% | 1649 testes; total 99%; `dominio/anexos.py`, `api/multipart.py` e `core/config.py` 100% | Passou | 2026-12-13 |

## Issue #29: máquina de estados no domínio (Fase F1, parte sem banco)

Evidências completas: [`docs/evidencias/F1/29-maquina-estados.md`](../evidencias/F1/29-maquina-estados.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Transições do §10 validadas em código | `test_dominio_estados.py` (tabela = §10, enums = contrato) e 19 casos válidos em `test_dominio_maquina_estados.py` | Passou | 2026-12-12 |
| Transições do §10 validadas no banco | *Trigger* `app.transicao_permitida` (`V202612121803__dados_solicitacoes.sql`); `tests/integration/test_maquina_estados_postgres.py` | Passou | 2026-12-16 |
| Inválida → 409 (`TransicaoInvalida`, também para versão desatualizada) com `situacao_atual` | 103 pares inválidos, situação atual ≠ `de`, versão desatualizada, ordem das validações | Passou | 2026-12-12 |
| Cada transição grava histórico e `audit.evento` com cadeia de hash | Testes de atomicidade (falha → nada gravado) e `test_dominio_auditoria.py` (adulteração, remoção, reordenação) | Passou em memória (12/12) e no Postgres (`tests/integration/test_maquina_estados_postgres.py`, `test_migracoes_base.py`; `audit.verificar_cadeia()` nulo na conferência da banca) | 2026-12-16 |
| Ordem do contrato, 404 para não dono, RN10 (segregação), gênese/hash no repositório | `test_ordem_das_validacoes_*`, `test_nao_dono_*`, `test_segregacao_*`, `test_repositorio_recusa_*` | Passou | 2026-12-12 |
| RN10 com versão da IA e `ultimo_editor_id` só UUID/None (`TypeError`), `recebida` → 403, `ator_papel` no CHECK do PR #86 | `test_versao_gerada_pela_ia_*`, `test_destino_sem_transicao_*`, `test_ator_da_equipe_*`, `test_papeis_de_ator_*` | Passou | 2026-12-12 |
| DoD: ruff, segredos, contratos, pytest, cobertura >= 80% | 608 testes; `dominio/` 99% | Passou | 2026-12-12 |

## Issue #82: contrato DicionarioResposta v1 (Fase F1)

Evidências completas: [`docs/evidencias/F1/82-contrato-dicionario-resposta.md`](../evidencias/F1/82-contrato-dicionario-resposta.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Schema válido (`python scripts/validar_contratos.py`) | `test_schema_valido_no_metaschema`; `validar_contratos.py` (metaschema + exemplos); `test_validar_contratos.py` | Passou | 2026-12-12 |
| Schema gerado do Pydantic (fonte única), sem edição manual | `test_arquivo_commitado_igual_a_saida_do_gerador`; `gerar_schemas.py --verificar`; `test_verificar_falha_quando_schema_editado_a_mao`, `test_verificar_falha_quando_schema_ausente_e_nao_cria_arquivo`, `test_gerar_sobrescreve_edicao_manual_e_e_idempotente` | Passou | 2026-12-12 |
| `campos_publicos` explícito: enum [protocolo, categoria, minuta_resposta, fontes, pendencias] | `test_anotacoes_da_lista_de_permissao`, `test_campo_publico_fora_do_enum_rejeitado`, `test_campo_publico_repetido_rejeitado`, `test_campos_publicos_tipo_errado_rejeitado_pelos_dois` | Passou | 2026-12-12 |
| Os 4 primeiros são obrigatórios; `pendencias` opcional | `test_faltar_obrigatorio_em_campos_publicos_rejeitado`; `test_campos_publicos_todas_as_combinacoes_schema_e_pydantic_concordam` (32 subconjuntos, schema e Pydantic concordam) | Passou | 2026-12-12 |
| Schema e Pydantic equivalentes (campo extra, tipos, padrões, revisão) | `test_campo_extra_*`, `test_valores_invalidos_rejeitados`, `test_revisao_incoerente_rejeitada`, `test_campo_obrigatorio_ausente_rejeitado_pelos_dois`, `test_minuta_vazia_rejeitada_pelos_dois` | Passou | 2026-12-12 |
| Exemplo fictício em `contracts/exemplos/` (com e sem pendências públicas) | `test_ha_exemplo_com_e_sem_pendencias_publicadas`, `test_exemplo_valido_no_schema_e_no_pydantic` | Passou | 2026-12-12 |
| Exemplos sem PII real (CPF válido, e-mail, telefone) | `test_exemplos_sem_cpf_email_ou_telefone_reais`, `test_detector_de_cpf_reconhece_cpf_valido_e_ignora_mascarado` | Passou | 2026-12-12 |
| API filtra só por lista de permissão (nunca bloqueio) | `test_projetar_publico_so_lista_de_permissao`, `test_pendencias_so_quando_listada`, `test_projetar_publico_model_construct_com_campo_interno_em_campos_publicos_e_rejeitado` (10 campos internos), `..._model_construct_com_campo_extra_nao_vaza`, `..._model_construct_incompleto_e_rejeitado_sem_keyerror`, `..._instancia_mutada_e_revalidada`, `test_projetar_publico_revalida_modelo_burlado`, `..._pendencias_listada_mas_vazia_devolve_lista_vazia`, `..._rejeita_entrada_que_nao_e_dicionario_valido` | Passou | 2026-12-12 |
| Ressalvas da revisão: PII fora das mensagens de erro, datas/fuso/URL iguais no schema e no Pydantic, justificativa sem espaços, valor em lista | `test_erro_de_validacao_nao_expoe_valor`, `test_concordancia_schema_pydantic_em_formatos` (10 casos), `test_justificativa_so_com_espacos_rejeitada_pelo_pydantic`, `test_valor_extraido_aceita_lista_de_escalares` | Passou | 2026-12-12 |
| Compatível com `contracts/openapi.yaml` | `test_enums_iguais_ao_openapi`, `test_protocolo_igual_ao_openapi`, `test_chaves_e_obrigatorios_compativeis_com_openapi`, `test_projecao_publica_cabe_na_resposta_publicada` | Passou | 2026-12-12 |
| Alinhamento com o OpenAPI 1.3.0: `CodigoPendencia` igual ao OpenAPI, `fonte_prazo`/`prazo_interno_simulacao` (prazo exige exatamente um), `FUNDAMENTACAO_INSUFICIENTE` fora da projeção | `test_enums_iguais_ao_openapi[CodigoPendencia]`, `test_contrato_dicionario_resposta_1_3.py::test_prazo_*`, `::test_fundamentacao_insuficiente_nunca_vai_ao_solicitante`, `::test_projecao_publica_respeita_a_lista_de_permissao_de_codigos` | Passou | 2026-12-13 |
| Citações coerentes: `indice` único, `[n]` existente, `orientacao_fornecida` com fonte não revogada | `::test_indice_de_fonte_repetido_e_recusado`, `::test_minuta_citando_fonte_inexistente_e_recusada`, `::test_orientacao_fornecida_exige_fonte_nao_revogada` | Passou | 2026-12-13 |
| DoD: pytest, ruff, segredos, contratos, cobertura >= 80% | 1840 passed, 17 skipped (banco), após integrar `develop`; `contratos.py` 100%, total 99,78% | Passou | 2026-12-13 |

## Issue #27: RBAC, papéis e permissões + `exige()` (Fase F1, parte sem banco)

Evidências completas: [`docs/evidencias/F1/27-rbac.md`](../evidencias/F1/27-rbac.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Matriz do §5 coberta por testes (403 quando não permitido) | `test_api_permissoes.py::test_matriz_do_paragrafo_5` (7 papéis × 14 permissões = 98 casos) | Passou | 2026-12-12 |
| Fonte única papel → permissões igual ao §5 e ao contrato | `test_dominio_permissoes.py` (§5 lido do Markdown; enums e `x-permissao` lidos do contrato) | Passou | 2026-12-12 |
| Tabelas papel/permissão com seed dos 7 perfis | Seed em `db/migrations/` (#86); `test_catalogo_igual_a_seed_do_banco` lê a migração e compara com o catálogo do código | Passou | 2026-12-16 |
| `exige('perm')` em todas as rotas | `test_api_conformidade_rbac.py` (percorre as rotas `/v1/*`, cruza com `app.openapi()` e compara com `x-permissao`; aponta Mount/WebSocket, `auth_*` sem `usuario_atual` e contrato incompleto) | Passou | 2026-12-12 |
| 401/403/503 documentados no contrato (1.2.0) | `test_contrato_openapi.py::test_operacoes_protegidas_documentam_401_403_e_503`; `scripts/validar_contratos.py` | Passou | 2026-12-12 |
| DoD: ruff, segredos, contratos, pytest, cobertura >= 80% | 1017 testes; total 99%, `dominio/permissoes.py` 100% | Passou | 2026-12-12 |

## Issue #47: qualidade de dados e tabela T5 (Fase F2)

Guia: [`docs/dados/qualidade.md`](../dados/qualidade.md). Testes em `tests/integration/test_qualidade.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Regras nas cinco dimensões (14 regras, 10 a 15) | `test_ha_um_caso_por_regra_e_de_10_a_15_regras` | Passou | 2026-12-13 |
| Cada regra tem um caso que passa e um que falha | `test_regra_passa_no_caso_correto[DQ01..DQ14]`, `test_regra_falha_no_caso_incorreto[DQ01..DQ14]`, mais `test_dq08_*` e `test_dq14_*` | Passou | 2026-12-13 |
| Resultados por execução; regra com erro não derruba as outras nem vira 100% | `test_avaliar_grava_resultado_e_t5_com_percentual`, `test_regra_com_erro_nao_derruba_as_outras_nem_vira_100`, `test_resultado_incoerente_e_recusado` | Passou | 2026-12-13 |
| Regra sem registros tem percentual nulo | `test_avaliar_sem_dados_nao_da_100_por_cento` | Passou | 2026-12-13 |
| View da T5 (regra, avaliados, falhas, % conformidade) da última execução | `test_avaliar_grava_resultado_e_t5_com_percentual`, `test_t5_mostra_a_ultima_execucao`, `test_regra_desligada_nao_e_medida` | Passou | 2026-12-13 |
| `avaliar()` com `seplag_app`: só ele executa, a API lê e não grava, `search_path` fixo | `test_aplicacao_executa_avaliar_e_le_mas_nao_grava`, `test_so_a_aplicacao_executa_avaliar`, `test_avaliar_e_definer_e_ambas_tem_search_path_fixo`, `test_avaliar_resiste_a_search_path_malicioso` | Passou | 2026-12-13 |
| Amostra só com identificadores e limitada; parâmetros num lugar só; datas em America/Cuiaba | `test_amostra_*`, `test_dq10_amostra_*`, `test_parametros_*`, `test_datas_de_negocio_seguem_cuiaba_*` | Passou | 2026-12-13 |
| Toda tabela e coluna com `COMMENT`; regras documentadas | `test_migracoes_base.py::test_toda_tabela_e_coluna_tem_comentario` (inclui `qualidade`), `test_toda_regra_esta_documentada` | Passou | 2026-12-13 |
| Correções da revisão: 1 falha em 20.001 não vira 100%; DQ01 exige a versão mais recente; item que saiu do lote não mantém falha; DQ10 com JSON ilegível e DQ11 sem prazo são falhas; execuções simultâneas | `test_um_falho_em_20001_*`, `test_dq01_exige_aprovacao_*`, `test_item_que_saiu_do_lote_*`, `test_dq10_json_canonico_*`, `test_dq11_prazo_em_branco_*`, `test_execucoes_simultaneas_*` | Passou | 2026-12-13 |

## Issue #49: LGPD dos dados (Fase F3)

Documentos: [`docs/lgpd/`](../lgpd/inventario.md). Testes em `tests/integration/test_lgpd.py` e `tests/unit/test_retencao.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| `docs/lgpd` completos: inventário cobre toda coluna de texto e os prazos em vigor | `test_toda_coluna_de_texto_esta_classificada_no_inventario`, `test_inventario_traz_os_prazos_em_vigor` | Passou | 2026-12-13 |
| Prazos do RNF-LGPD-06 num arquivo conferido pelo schema e pelo código | `test_prazos_sao_os_do_requisito`, `test_regras_seguem_o_schema_e_o_contrato_da_api`, `test_arquivo_invalido_e_recusado_*` | Passou | 2026-12-13 |
| Retenção: limites dos prazos, anexos, sessão em uso, mensagem simultânea, repetição, erro isolado e papel `seplag_app` | `test_conversa_*`, `test_mensagem_que_chega_*`, `test_codigos_*`, `test_logs_tecnicos_*`, `test_repetir_*`, `test_erro_numa_categoria_*` | Passou | 2026-12-13 |
| Agendamento diário da retenção | Depende do job diário (#33), fora do MVP | Fora do MVP | 2026-12-16 |
| Anonimização: nada do titular sobra em nenhuma tabela, e o que o órgão precisa continua | `test_nenhum_dado_do_titular_sobra`, `test_anonimizacao_*`, `test_outra_conta_nao_e_afetada`, `test_anonimizar_*` | Passou | 2026-12-13 |
| Resposta só é removida de conta anonimizada, sem pedido em andamento, e só pela função do banco | `test_resposta_de_conta_ativa_nao_pode_ser_removida`, `test_remover_respostas_recusa_solicitacao_em_andamento`, `test_so_a_aplicacao_pode_remover_respostas` | Passou | 2026-12-13 |
| Gold sem dado pessoal direto | `test_gold.py::test_gold_nao_tem_valor_pessoal`, `test_gold_so_tem_as_colunas_previstas` | Passou | 2026-12-13 |

## Issue #50: desempenho do banco (Fase F3)

Guia e medições: [`docs/dados/desempenho.md`](../dados/desempenho.md). Testes em `tests/integration/test_desempenho.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| EXPLAIN das consultas críticas: fila e KPIs | `scripts/medir_desempenho.py`, `test_toda_consulta_critica_roda_com_o_papel_da_api`, `test_volume_e_coerente_*` | Passou | 2026-12-13 |
| EXPLAIN das consultas críticas: RAG | A busca do RAG não entrou em `scripts/medir_desempenho.py` | Não feito (latência medida na avaliação real: mediana de 1,9 s por resposta) | 2026-12-16 |
| Índices ajustados | `test_tela_usa_o_indice_e_traz_linhas` (9 consultas), `test_indice_de_execucoes_comeca_pelo_identificador`, `test_jit_desligado_so_onde_a_compilacao_pesa` | Passou | 2026-12-13 |
| Refresh concorrente: não há view materializada; a leitura segue durante a carga | `test_painel_continua_respondendo_durante_a_carga` | Passou | 2026-12-13 |

## Issue #51: documentação final de dados (Fase F4)

Evidências: [`docs/evidencias/F4/51-documentacao-dados.md`](../evidencias/F4/51-documentacao-dados.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Instruções de indexação, da pesquisa à autorização | `docs/dados/acervo.md`; `test_consultas_da_documentacao_rodam_sobre_dados_carregados` | Passou | 2026-12-13 |
| Instruções de indexação, trechos e vetores | SQL de gravação e busca em `docs/dados/acervo.md`, testado por `test_rag_indice.py::test_consultas_da_documentacao` (#152). Falta ligar o indexador (#52) à `rag.chunk`, depois da entrega | Parcial | 2026-12-15 |
| Exemplos de KPIs | `docs/dados/exemplos-kpis.md` (lote anterior, só ilustrativo); cálculo conferido com pandas sobre o lote atual, nas evidências | Passou | 2026-12-14 |
| Evidências de qualidade | Lote fictício, com e sem falhas plantadas (4 de 4 encontradas), em 14/12; acervo real (154 documentos) em 13/12, com a DQ14 refeita em 14/12 | Passou | 2026-12-14 |

## Issue #138: convites, preferências e relatos de acessibilidade (Fase F2)

Testes em `tests/integration/test_convites_preferencias.py`, `test_lgpd.py` e `test_migracoes_base.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Convites com validade de 72 h, um pendente por e-mail, e só aceito ou cancelado dentro do prazo | `test_convite_*`, `test_um_convite_pendente_por_email`, `test_aceite_exige_conta_*`, `test_reenvio_exige_token_novo` | Passou | 2026-12-13 |
| Preferências de aviso, sem poder desligar o código de acesso | `test_codigo_de_acesso_nao_pode_ser_desligado` | Passou | 2026-12-13 |
| Preferências de acessibilidade, sem uso por nenhuma view ou função do banco | `test_preferencias_de_acessibilidade_*` | Passou | 2026-12-13 |
| Relatos sem conta, sessão nem IP; o código de suporte sai com a conta | `test_campos_iguais_aos_do_contrato`, `test_relato_*`, `test_nenhum_dado_do_titular_sobra` | Passou | 2026-12-13 |
| Texto livre cifrado, comentários e direitos por coluna | `test_toda_tabela_e_coluna_tem_comentario`, `test_colunas_que_a_aplicacao_pode_alterar`, `test_quem_foi_convidado_*` | Passou | 2026-12-13 |
| Campos e valores do contrato 1.3.0 | `test_campos_iguais_aos_do_contrato`, `test_listas_iguais_ao_contrato`, `test_pagina_do_relato_*` | Passou | 2026-12-13 |
| Inventário, retenção e exclusão a pedido do titular | `test_toda_coluna_de_texto_esta_classificada_no_inventario`, `test_convite_vence_90_dias_*`, `test_relato_perde_so_o_codigo_*`, `test_nenhum_dado_do_titular_sobra` | Passou | 2026-12-13 |

## Issue #44: regras de negócio e campos por serviço (Fase F1)

Os testes estão em `tests/unit/test_regras_negocio.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| `regras.json` com cada parâmetro com fonte ou marcado como simulação | `test_regras_validas`, `test_schema_rejeita` (9 casos), `test_schema_rejeita_valores_invalidos` (18 casos: tipo, limites, chave desconhecida, fonte inválida), ambos conferindo o caminho e o tipo do erro, `test_schema_aceita_limites` (5), `test_schema_aceita_itens_com_fonte` | Passou | 2026-12-12 |
| Valores iguais a `docs/01` (§7 e RF21) e ao OpenAPI | `test_valores_iguais_aos_requisitos`, `test_valores_iguais_ao_openapi`, `test_alerta_de_complementacao_igual_a_rf21` (docs/01 §4; complemento docs/02 §14) | Passou | 2026-12-12 |
| Prazos por serviço só em `servicos.json`, coerentes com os alertas | `test_prazos_simulados_dos_servicos_seguem_o_padrao_dos_requisitos`, `test_alertas_saem_antes_do_vencimento`, `test_schema_rejeita` | Passou | 2026-12-12 |
| Schema validado no CI | `test_script_valida_regras_e_servicos`, `test_script_acusa_regras_ruins`, `test_script_main_aceita_a_copia_do_repositorio`, `test_script_main_falha_com_regras_ruins` (ausente, JSON malformado, campo faltando); `python scripts/validar_contratos.py` | Passou | 2026-12-12 |
| Prazo legal só com fonte verificada (revisão do PR #99) | `test_prazo_legal_sem_fonte_verificada_e_recusado`, `test_schema_aceita_prazo_legal_verificado`. O da LAI ficou fora do arquivo | Passou; o valor da LAI depende da #14 | 2026-12-13 |
| Campos e documentos por serviço com fonte ou marca de simulação | `test_schema_rejeita`, `test_exigencias_do_repositorio_tem_fonte_no_acervo`, `test_fonte_com_trecho_mudado_e_recusada`, `test_anexo_obrigatorio_e_so_o_documento_sem_condicao`, `test_servicos_trazem_a_origem_de_cada_exigencia` (em `test_catalogo_servicos.py` e `test_api_catalogo.py`) | Passou | 2026-12-16 |
| Catálogo só se apoia em trecho conferido e documento não revogado, inclusive nas perguntas de exemplo (#105) | `test_catalogo_so_usa_trecho_conferido_e_vigente`, `test_perguntas_do_repositorio_vem_do_acervo` | Passou | 2026-12-16 |
| Formulário pede os mesmos campos que a IA procura | `test_campos_do_catalogo_sao_os_que_a_ia_procura` | Passou | 2026-12-16 |

## Issue #16: cliente LLM com auditoria, prompts versionados e cliente falso (Fase F0)

Testes em `tests/unit/test_ia_llm_openai.py`, `test_ia_llm_falso.py` e `test_ia_prompts_carregador.py`. Evidências: [`docs/evidencias/F0/16-cliente-llm.md`](../evidencias/F0/16-cliente-llm.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Wrapper OpenAI registra modelo, versão do prompt, tokens, custo e latência | `test_completar_registra_modelo_prompt_tokens_custo_e_latencia`, `test_calculo_de_custo_com_decimal`, `test_modelo_fora_da_tabela_nao_inventa_custo`, `test_como_execucao_exige_prompt_versionado` | Passou | 2026-12-13 |
| Resposta sem `usage` não quebra | `test_resposta_sem_usage_registra_tokens_e_custo_desconhecidos`, `..._modelo_sem_preco_tem_custo_none`, `test_erro_sem_resposta_deixa_tokens_e_custo_desconhecidos`, `test_custo_registra_versao_da_tabela_*`, `test_tabela_padrao_conferida_em_13_12_2026`, `test_tabela_padrao_marca_o_custo_como_conferido` | Passou (R1 resolvido: tokens/custo `None` quando desconhecidos; versão da tabela e `custo_conferido` no registro) | 2026-12-13 |
| Retentativa (429/5xx/timeout), backoff com teto, esgotamento, sem retentativa em erro definitivo | `test_erro_transitorio_retenta_*`, `test_esgota_retentativas_*`, `test_backoff_respeita_o_teto`, `test_embeddings_429_esgota_*` | Passou | 2026-12-13 |
| Streaming: retentativa só antes do 1º pedaço; falha no meio registra erro; sem `usage` final | `test_streaming_retenta_so_antes_do_primeiro_pedaco`, `test_streaming_interrompido_apos_primeiro_pedaco_nao_retenta`, `test_streaming_429_esgota_tentativas_na_abertura`, `test_streaming_sem_chunk_de_usage_*`, `test_stream_do_sdk_e_fechado_*`, `test_falha_ao_fechar_o_stream_*` | Passou | 2026-12-13 |
| Sem conteúdo/PII em log, `ErroLLM` e registro | `test_log_json_tem_so_metadados_*`, `test_erro_definitivo_nao_retenta_e_nao_vaza_conteudo`, `test_log_de_erro_em_streaming_nao_vaza_conteudo`, `test_estruturado_sem_usage_e_erro_definitivo_*`, `test_erro_do_roteiro_nao_vaza_*`, `test_estruturado_invalido_nao_inclui_o_texto_*` | Passou | 2026-12-13 |
| Resposta sem `choices` vira `ErroLLM` | `test_resposta_sem_choices_vira_erro_llm`, `test_completar_sem_conteudo_ou_com_recusa_*`, `test_estruturado_sem_choices_*` | Passou (B1 corrigido) | 2026-12-13 |
| Carregador de prompts com cabeçalho YAML restrito | `test_prompt_real_persona_*`, `test_cabecalho_invalido`, `test_analisador_*`, `test_parser_recusa_yaml_invalido`, `test_exemplo_do_docs_ia_prompts_carrega`, `test_persona_real_pede_citacao_*`, `test_valores_com_dois_pontos_e_aspas`, `test_chave_duplicada_*`, `test_cabecalho_sem_fechamento_*`, `test_arquivo_vazio_*` | Passou | 2026-12-13 |
| BOM, CRLF, arquivo grande, `---` no corpo | `test_crlf_e_bom_*`, `test_bom_com_crlf_*`, `test_arquivo_grande_demais_*` (limite 256 KB), `test_arquivo_perto_do_limite_carrega`, `test_traco_triplo_no_corpo_*` | Passou | 2026-12-13 |
| Nome/versão hostil (`../`, NUL, Unicode, globs) não toca o disco | `test_nome_hostil_nunca_toca_o_disco`, `test_versao_hostil_e_rejeitada`, `test_semver_com_digitos_nao_ascii_*` | Passou | 2026-12-13 |
| Versão mais recente por SemVer (0.10.0 > 0.9.0) | `test_escolhe_versao_mais_recente_por_semver_e_nao_por_texto`, `test_arquivos_com_semver_invalido_*` | Passou | 2026-12-13 |
| Renderização literal (`{{outra}}`, `}}`, `\1`, `$&`, injeção por valor) | `test_valor_com_marcadores_*`, `test_valores_com_delimitadores_*`, `test_valor_com_quebra_de_linha_*` | Passou | 2026-12-13 |
| Arquivo não UTF-8 ou diretório com nome de prompt viram `ErroPrompt` | `test_arquivo_binario_ou_latin1_*`, `test_diretorio_com_nome_de_prompt_*` | Passou (B2 e B3 corrigidos) | 2026-12-13 |
| `ClienteFalso`: fila, função, streaming, estruturado inválido, embeddings | `tests/unit/test_ia_llm_falso.py` (inclui `test_streaming_*`, `test_estruturado_invalido_em_varias_formas_*`, `test_embeddings_aceitam_excecao_*`) | Passou | 2026-12-13 |
| PII mascarada antes do SDK (`create`, `parse`, streaming, `embeddings.create`); `TrechoAcervo` sem mascarar; `ClienteFalso` igual | `test_ia_llm_privacidade_prazo.py::test_cpf_nao_chega_em_claro_*`, `::test_trecho_do_acervo_*`, `::test_cliente_falso_tambem_mascara` | Passou | 2026-12-13 |
| Delimitador à prova da tag de fechamento (maiúsculas, espaços, `-`, acentos), fonte saneada, nonce | `::test_tag_de_fechamento_embutida_nao_fecha_o_bloco` (8 casos), `::test_fonte_e_saneada`, `::test_nonce_aleatorio_so_de_letras` | Passou | 2026-12-13 |
| Prazo total por chamada, inclusive no streaming (`relogio` injetado) | `::test_timeout_por_tentativa_nao_passa_do_restante`, `::test_prazo_esgotado_interrompe_retentativas`, `::test_streaming_tem_teto_de_tempo_e_fecha_o_stream`, `::test_embeddings_respeitam_o_prazo_total` | Passou | 2026-12-13 |
| DoD: ruff, segredos, pytest, cobertura >= 80% | 1894 passed, 17 skipped; total 99,58% (`carregador_prompts.py` 99%, fora do `omit`) | Passou | 2026-12-13 |

## Issue #52: chunking estrutural e indexador com cache (Fase F1)

Testes em `tests/unit/test_ia_rag_indexador.py` (`ClienteFalso`, sem rede). Documentação: [`docs/ia/rag.md`](../ia/rag.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Chunks por artigo/seção com metadados | `test_chunk_pequeno_agrupa_unidades_e_guarda_secao`, `test_rotulo_explicito_entre_colchetes`, `test_unidade_maior_que_o_limite_e_fatiada_com_sobreposicao`, `test_indexa_com_metadados_e_trecho_do_acervo_sem_mascarar` | Passou | 2026-12-13 |
| Idempotência por (sha, chunker, modelo) | `test_reindexar_sem_mudanca_nao_chama_o_llm_nem_duplica`, `test_mudar_modelo_ou_chunker_reindexa` | Passou | 2026-12-13 |
| Reindexação não duplica | `test_texto_alterado_inativa_versao_anterior_e_reaproveita_cache`, `test_falha_de_embedding_nao_grava_o_documento` | Passou | 2026-12-13 |
| Acervo real da `develop` (lotes do Gemini) indexado de ponta a ponta | `test_acervo_real_da_develop_carrega_sem_duplicar`, `test_acervo_real_indexa_de_ponta_a_ponta_com_cliente_falso` (151 documentos) | Passou | 2026-12-13 |

## Issue #54: serviço de chat do assistente (Fase F1, recorte do MVP)

Testes em `tests/unit/test_ia_agente_chat.py`, só com `ClienteFalso` (sem chamadas pagas). Documentação: [`docs/ia/agente-chat.md`](../ia/agente-chat.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Identifica-se como assistente virtual | `test_identifica_se_como_assistente_virtual_sem_chamar_llm` (3 perguntas) | Passou | 2026-12-13 |
| Usa `buscar_acervo` e `consultar_servico` | `test_resposta_com_acervo_citacao_e_titulo`, `test_tags_filtram_a_busca`, `test_sem_evidencia_nao_sugere_servico_que_nao_aceita_solicitacao`, `test_t1_*`, `test_t2_*` | Passou | 2026-12-13 |
| Memória janela + resumo por conversa | `test_memoria_vai_no_prompt_mascarada_e_sem_ser_fonte`, `test_janela_das_ultimas_6_mensagens`, `test_quando_resumir`, `test_gera_resumo_mascarado_na_11a_mensagem`, `test_falha_no_resumo_nao_derruba_a_resposta` | Passou | 2026-12-13 |
| Título gerado | `test_titulo_limpo_curto_e_mascarado`, `test_titulo_de_reserva_quando_o_llm_falha` | Passou | 2026-12-13 |
| Serviço consumido pela API | `tests/unit/test_api_conversas.py` (ligação feita na #30) | Passou | 2026-12-14 |

## Issue #53: busca híbrida com RRF, filtros e resposta citada (Fase F1)

Testes em `tests/unit/test_ia_rag_busca.py`, com embeddings falsos de saco de palavras (sem rede).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Filtros de serviço, vigência e autorização | `test_filtros_autorizacao_vigencia_e_servico`, `test_chunks_de_outro_modelo_sao_ignorados` | Passou | 2026-12-13 |
| Busca híbrida com RRF | `test_busca_hibrida_ordena_pelo_mais_relevante`, `test_termos_normaliza_acento_caixa_e_radical` | Passou | 2026-12-13 |
| Citações verificadas | `test_resposta_com_citacao_valida`, `test_resposta_sem_citacao_valida_vira_nao_encontrei` (4 casos) | Passou | 2026-12-13 |
| "Não encontrei" abaixo do limiar, sem chamar o modelo | `test_sem_evidencia_devolve_vazio`, `test_sem_evidencia_nao_chama_o_modelo_de_chat` | Passou | 2026-12-13 |
| PII da pergunta mascarada; trecho revogado sinalizado | `test_pergunta_com_cpf_e_mascarada_antes_do_embedding`, `test_trecho_revogado_e_sinalizado_no_rotulo` | Passou | 2026-12-13 |

## Issue #110: contrato 1.4.0 (Fase F1)

Evidências completas: [`docs/evidencias/F1/110-contrato-1-4-0.md`](../evidencias/F1/110-contrato-1-4-0.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Custo, tokens, latência e `prompt_versao` anuláveis, com "desconhecido" documentado; duas formas (com e sem valores); `latencia_ms` fora de `required` em `ExecucaoAgente`; `prompt_versao` com o padrão do banco | `test_contrato_1_4_0.py::test_execucao_aceita_*`, `::test_chamada_llm_aceita_*`, `::test_prompt_versao_com_o_mesmo_padrao_do_banco`, `::test_semantica_de_desconhecido_documentada` | Passou | 2026-12-13 |
| Limites de `SolicitacaoEntrada.campos` iguais às constantes do domínio e à API (corpo em JSON) | `::test_limites_de_campos_iguais_as_constantes_do_dominio`, `::test_contrato_e_api_concordam_nos_limites_de_campos` (12 casos), `::test_restricao_de_campos_so_na_rota_ja_protegida` | Passou | 2026-12-13 |
| Reuso do anexo só se não vinculado e sem alteração (#135 para o tipo); recusas de macro, CSV, M4A e multipart documentadas | `::test_anexos_enviar_documenta_reuso_so_se_nao_vinculado`, `::test_anexos_enviar_documenta_recusas_com_os_limites_do_codigo`, `::test_tipo_arquivo_documenta_extensoes_do_codigo` | Passou | 2026-12-13 |
| A API devolve o que o contrato descreve: macro → `MSG_MACRO`, CSV Latin-1 → `MSG_CSV_UTF8`, sem a parte `arquivo` → 422 `validacao` | `::test_api_recusa_macro_*`, `::test_api_recusa_csv_latin1_*`, `::test_api_sem_a_parte_arquivo_e_422_validacao` (`TestClient`) | Passou | 2026-12-13 |
| 503 em todas as operações `auth_*` (convite, 2FA, recuperação e redefinição de senha incluídos na 1.4.0) | `::test_todas_as_operacoes_auth_documentam_503` | Passou | 2026-12-13 |
| Mudança compatível com a 1.3.0 | Comparação automática (nada removido, nenhum `required` novo, nenhum tipo estreitado) | Passou | 2026-12-13 |
| DoD: ruff, segredos, contratos, pytest, cobertura >= 80% | 1677 testes; total 99,76% | Passou | 2026-12-13 |

## Issue #57: Workflow `ProcessarSolicitacao` (Fase F1)

Testes em `tests/unit/test_ia_workflow_processar.py` (`CheckpointMemoria`, sem LLM real) e `tests/integration/test_ia_workflow_checkpoint_postgres.py` (Postgres com o papel `seplag_app`).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Etapas e transições só pelo domínio | `test_caminho_feliz_chama_o_dominio_e_audita`, `test_dominio_recusa_transicao_vira_erro` | Passou | 2026-12-14 |
| Retomada sem refazer etapas nem OCR | `test_retomada_pelo_checkpoint_nao_refaz_etapas` | Passou | 2026-12-14 |
| Nova tentativa depois de erro não fica parada | `test_nova_tentativa_depois_de_erro_refaz_e_encaminha` (`retentativa` e `retomada`) | Passou | 2026-12-14 |
| Complementação refaz o dicionário com o dado novo | `test_complementacao_refaz_o_dicionario_com_os_dados_novos` (`complementacao` e `retomada`) | Passou | 2026-12-14 |
| Reprocessamento gera nova versão | `test_reprocessamento_sem_dados_novos_ainda_gera_nova_versao` | Passou | 2026-12-14 |
| Uma execução por solicitação (trava) | `test_outra_execucao_com_a_trava_nao_faz_nada`, `test_trava_e_liberada_mesmo_com_excecao`, `test_trava_so_para_uma_execucao_e_so_a_dona_libera` | Passou | 2026-12-14 |
| Checkpoint cifrado e limpo no fim da rodada (LGPD) | `test_checkpoint_guarda_saida_cifrada_e_apaga_no_fim_da_rodada`, `test_saida_cifrada_rodadas_e_limpeza` | Passou | 2026-12-14 |
| Auditoria aceita por `audit.execucao_agente` | `test_execucao_agente_tem_as_colunas_da_tabela`, `test_execucao_agente_recusa_o_que_o_banco_recusa`, `test_workflow_ponta_a_ponta_com_trava_checkpoint_e_auditoria` | Passou | 2026-12-14 |

## Issue #30: API de conversas e mensagens do chat (Fase F1, recorte do MVP)

Testes em `tests/unit/test_dominio_conversas.py`, `tests/unit/test_api_conversas.py` (com um `ServicoChat` falso, sem LLM) e `tests/integration/test_repositorio_conversas.py` (memória e Postgres). Documentação: [`docs/nucleo/api-chat.md`](../nucleo/api-chat.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| CRUD de conversas e histórico paginado no schema do contrato | `test_criar_listar_obter_excluir`, `test_json_grava_mensagens_titulo_e_segue_o_contrato`, `test_listar_ordena_por_atualizacao_e_pagina` | Passou | 2026-12-14 |
| Isolamento por usuário (404, nunca 403) em todas as rotas | `test_isolamento_entre_usuarios_em_todas_as_rotas`, `test_isolamento_entre_usuarios`, `test_ciclo_completo_e_isolamento[postgres]` | Passou | 2026-12-14 |
| SSE na ordem `inicio`, `delta`, `citacoes`, `fim`, com `tipo` igual ao `event:` | `test_sse_ordem_e_formato_dos_eventos` (cada evento validado em `EventoChat`) | Passou | 2026-12-14 |
| Falha da IA: evento `erro` no SSE, 503 no JSON, nada gravado | `test_sse_falha_do_llm_vira_evento_erro`, `test_falha_do_llm_no_json_e_503_sem_gravar`, `test_sse_erro_inesperado_vira_evento_erro_500` | Passou | 2026-12-14 |
| Sem evidência → `oferta_solicitacao` (RN06) | `test_sem_evidencia_oferece_solicitacao` | Passou | 2026-12-14 |
| Título gerado só na 1ª mensagem; memória com histórico e resumo (RF16) | `test_titulo_gerado_so_na_primeira_mensagem`, `test_turno_completo_grava_mensagens_titulo_e_resumo` | Passou | 2026-12-14 |
| Anexo só do dono; com anexo, oferta de solicitação | `test_anexo_do_usuario_oferta_solicitacao_e_de_outro_404`, `test_anexo_vinculado_a_mensagem[postgres]` | Passou | 2026-12-14 |
| Limite de 20 mensagens/min → 429 com `Retry-After` | `test_limite_de_20_mensagens_por_minuto`, `test_limite_janela_deslizante` | Passou | 2026-12-14 |
| Sem LLM configurado → 503; montagem preguiçosa uma vez só | `test_sem_llm_configurado_envio_503_e_resto_funciona`, `test_assistente_montado_uma_vez_na_primeira_mensagem` | Passou | 2026-12-14 |
| 401 sem token e 403 com aceite pendente | `test_sem_token_401_e_aceite_pendente_403`; RBAC em `test_api_conformidade_rbac.py` | Passou | 2026-12-14 |
| Texto cifrado no banco | `test_ciclo_completo_e_isolamento[postgres]` (Postgres 16 local em contêiner descartável) | Passou | 2026-12-14 |

## Issue #100: `RegistradorPostgres` em `audit.chamada_llm` (Fase F1)

Testes em `tests/unit/test_ia_registro_postgres.py` (banco falso) e `tests/integration/test_ia_registro_postgres_banco.py` (Postgres com o papel `seplag_app`).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Implementa `RegistradorExecucao` e grava coluna a coluna | `test_grava_so_metadados_coluna_a_coluna`, `test_todas_as_operacoes_do_cliente_sao_aceitas` (6 operações) | Passou | 2026-12-14 |
| Só metadados; `erro` só com o nome da classe | `test_cliente_falso_registra_no_banco_sem_conteudo`, `test_status_e_erro_no_formato_do_banco` | Passou | 2026-12-14 |
| Custo desconhecido `NULL`; versão da tabela de preços | `test_custo_desconhecido_vai_nulo_nunca_zero`, `test_grava_so_metadados_coluna_a_coluna` | Passou | 2026-12-14 |
| Id da chamada separado do `execucao_id` | `test_erro_timeout_e_vinculo_com_a_execucao`, `test_execucao_ainda_sem_linha_grava_sem_vinculo` | Passou | 2026-12-14 |
| Falha do banco não derruba a chamada (reserva no log) | `test_banco_fora_do_ar_entrega_a_reserva_e_nao_levanta`, `test_banco_fora_do_ar_usa_a_reserva`, `test_nem_a_reserva_quebrada_derruba` | Passou | 2026-12-14 |

## Issue #188: texto da complementação em `DadosSolicitacao` (Fase F1)

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Campo `complementacoes` em `DadosSolicitacao`, do mais antigo ao mais novo | `test_complementacao_so_com_texto_refaz_o_dicionario` | Passou | 2026-12-14 |
| `gerar_dicionario` usa o texto (campos, pendências, descrição insuficiente) | `test_complementacao_preenche_campo_e_tira_a_pendencia`, `test_complementacao_mais_nova_vence_a_antiga_e_a_descricao`, `test_complementacao_conta_como_texto_do_solicitante` | Passou | 2026-12-14 |
| Classificação considera o texto | `test_complementacao_entra_na_classificacao_por_palavras` | Passou | 2026-12-14 |
| Delimitado como não confiável e mascarado (regra 6) | `test_complementacao_vai_ao_llm_delimitada_e_mascarada` (fechamento falso neutralizado, CPF fora do envio) | Passou | 2026-12-14 |

## Issue #55: guardrails do chat v1 (Fase F1)

Testes em `tests/unit/test_ia_guardrails.py` (sem LLM). Documentação: `docs/ia/guardrails.md`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Injeção de prompt bloqueada | `test_injecao_de_prompt_bloqueada` (13 ataques, português e inglês, marcadores de chat) | Passou | 2026-12-14 |
| Pedido de dado de terceiro bloqueado | `test_pedido_de_dado_de_terceiro_bloqueado` (11 casos, incluindo dois CPFs) | Passou | 2026-12-14 |
| Fora do escopo recusado (RN12) | `test_fora_do_escopo_bloqueado`, `test_com_tag_de_servico_o_escopo_nao_bloqueia` | Passou | 2026-12-14 |
| Perguntas legítimas não são bloqueadas | `test_perguntas_legitimas_passam` (22 casos, incluindo dado próprio e contato de órgão) | Passou | 2026-12-14 |
| Mensagem educada, sem LLM, `bloqueada_por_guardrail` até o domínio | `test_servico_bloqueia_sem_chamar_o_llm`, `test_api_repassa_bloqueada_por_guardrail`, `test_mensagens_educadas_sem_detalhe_tecnico` | Passou | 2026-12-14 |
| Troca bloqueada fora do histórico e do resumo; histórico delimitado no prompt (B1 da revisão) | `test_troca_bloqueada_nao_volta_ao_llm_nem_no_rag_nem_no_resumo`, `test_sem_trocas_bloqueadas_tira_so_o_par`, `test_memoria_vai_no_prompt_mascarada_e_sem_ser_fonte` | Passou | 2026-12-14 |

## Issue #61: calibração da recusa indevida (rag_resposta@0.2.0)

| Critério | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Motivo de cada recusa no relatório (MD e JSON) | `test_motivo_de_cada_recusa_no_relatorio`, `test_script_ponta_a_ponta_com_cliente_falso` | Passou | 2026-12-14 |
| Prompt 0.2.0 é a versão atual, com resposta direta/parcial e recusa sem o dado central | `tests/unit/test_ia_prompts_rag_resposta.py` | Passou | 2026-12-14 |
| Resposta parcial citada passa na verificação; sem citação continua "não encontrei" | `test_resposta_parcial_citada_e_aceita`, `test_resposta_sem_citacao_valida_vira_nao_encontrei` | Passou | 2026-12-14 |
| Recusa correta e fidelidade não pioram; recusa indevida cai | Rodada `--real` com o prompt 0.2.0 (`docs/evidencias/avaliacao/2026-12-14-real-v0.2.0.md`): recusa correta 1,00 (10/10), fidelidade 1,00 (8/8), recusa indevida 0,40 → 0,20 | Passou | 2026-12-14 |

## Issue #177: anexos no chat, só nome e tipo (Fase F1)

Testes em `tests/unit/test_ia_chat_anexos.py` (sem LLM real).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| 1 anexo: cita o nome, não diz "li"/"analisei", `oferta_solicitacao = true` | `test_um_anexo_cita_o_nome_nao_diz_que_leu_e_oferta_solicitacao`, `test_varios_anexos_e_tipos`, `test_identidade_com_anexo_tambem_avisa` | Passou | 2026-12-14 |
| Nome com CPF ou injeção não vaza nem é obedecido | `test_nome_com_cpf_nao_vaza`, `test_nome_com_injecao_nao_e_obedecido_nem_vai_ao_llm`, `test_nome_do_anexo_nao_volta_ao_llm_pela_memoria`, `test_nome_fica_curto_e_nunca_vazio` | Passou | 2026-12-14 |
| Sem anexo, nada muda (testes do #155) | `test_sem_anexo_nada_muda`, `tests/unit/test_ia_agente_chat.py` inteiro | Passou | 2026-12-14 |
| Só nome e tipo (sem conteúdo) | `test_anexo_so_com_nome_e_tipo` | Passou | 2026-12-14 |

## Issue #208: correções da revisão do #111 (qualidade de dados)

Migração `V202612150100__dados_qualidade_revisao.sql`. Testes em `tests/integration/test_qualidade_revisao.py`, `tests/integration/test_qualidade_limites.py` e `tests/integration/test_qualidade.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| DQ13 acusa trava vencida sem linha em `audit.execucao_agente` | `test_dq13_trava_vencida_sem_linha_de_execucao_falha`, `test_dq13_sem_trava_alem_do_limite_falha` | Passou | 2026-12-14 |
| DQ13 não acusa trava em dia, tolerância nem a espera normal pela rotina diária | `test_dq13_trava_em_dia_nao_falha`, `test_dq13_trava_vencida_dentro_da_tolerancia_nao_falha`, `test_dq13_espera_normal_pela_rotina_diaria_nao_falha`, `test_dq13_conta_a_ultima_entrada_em_processamento`, `test_dq13_so_avalia_solicitacoes_em_processamento` | Passou | 2026-12-14 |
| DQ14 conta só itens não resolvidos; item reaberto desde a primeira ocorrência | `test_dq14_ignora_itens_resolvidos`, `test_dq14_item_reaberto_conta_desde_a_primeira_ocorrencia` | Passou | 2026-12-14 |
| Textos das regras (DQ05, DQ13) e comentários dos objetos | `test_dq05_descricao_aceita_fim_hoje`, `test_dq13_texto_da_regra_atualizado`, `test_objetos_novos_tem_comentario`, `test_toda_regra_esta_documentada` | Passou | 2026-12-14 |
| `seplag_app` não lê a amostra, mas lê o resto e a T5; PUBLIC sem privilégio | `test_aplicacao_nao_le_a_amostra_mas_le_o_resto_e_a_t5`, `test_public_sem_privilegio_no_schema_qualidade` | Passou | 2026-12-14 |
| `executado_por` com o papel efetivo | `test_executado_por_e_o_papel_efetivo` | Passou | 2026-12-14 |
| Retenção de 90 dias, sem apagar a última execução | `test_retencao_apaga_execucao_velha_e_mantem_a_ultima`, `test_retencao_zero_mantem_so_a_execucao_da_t5` | Passou | 2026-12-14 |
| DQ05 (limite de vigência; revogado e não autorizado ignorados) | `test_dq05_vigencia_termina_hoje_passa`, `test_dq05_vigencia_terminou_ontem_falha`, `test_dq05_revogado_e_nao_autorizado_sao_ignorados` | Passou | 2026-12-14 |
| DQ07 (cada condição isolada; publicação nula passa) | `test_dq07_cada_condicao_isolada_falha` (3 casos), `test_dq07_acesso_hoje_e_publicacao_nula_passam` | Passou | 2026-12-14 |
| DQ10 (remoção no meio da cadeia e `hash_anterior` trocado) | `test_dq10_evento_removido_no_meio_da_cadeia_acusa_o_seguinte`, `test_dq10_hash_anterior_trocado_acusa` | Passou | 2026-12-14 |
| DQ11 (prazo hoje, ontem, nulo; outras situações ignoradas) | `test_dq11_prazo_hoje_passa`, `test_dq11_prazo_de_ontem_falha`, `test_dq11_prazo_nulo_falha`, `test_dq11_outras_situacoes_sao_ignoradas` | Passou | 2026-12-14 |
| DQ12 (180 dias passa, 181 falha) | `test_dq12_acesso_ha_180_dias_passa_e_ha_181_falha` | Passou | 2026-12-14 |
| Lote fictício: DQ13 sem falso positivo com a data de referência do dia | `avaliar()` em banco descartável, seeds 3, 5, 8 e 9: DQ13 100% ou sem registros | Passou | 2026-12-14 |

## Issue #151: ajustes do banco da revisão do #86 (itens 2 a 4)

Migração `V202612150200__dados_ajustes_revisao_86.sql`. Testes em `tests/integration/test_ajustes_151.py`; lista de colunas em `tests/integration/test_migracoes_base.py`. O item 1 (código de erro com letra no início) espera o contrato do Núcleo.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Banco recusa desafio fictício com `usado_em` (no `INSERT` e no `UPDATE`); o real continua consumível | `test_desafio_ficticio_nao_pode_ser_consumido` | Passou | 2026-12-14 |
| `seplag_app` sem `UPDATE` em `ficticio`, `usuario_id`, `finalidade`, `criado_em` e `id` | `test_aplicacao_nao_muda_marca_destinatario_nem_finalidade` (5 casos), `test_aplicacao_tem_update_so_por_coluna_em_otp` | Passou | 2026-12-14 |
| As atualizações do repositório da autenticação continuam permitidas | `test_aplicacao_altera_as_colunas_que_o_repositorio_usa`, `test_colunas_que_a_aplicacao_pode_alterar`, `tests/integration/test_repositorio_autenticacao.py` | Passou | 2026-12-14 |
| Vírgula no comentário de `app.validar_situacao_relatorio()` | `test_comentarios_corrigidos` | Passou | 2026-12-14 |
| Retenção apaga o fictício 1 dia depois de `expira_em`; o real segue 90 dias; repetir não apaga mais | `test_retencao_apaga_ficticio_um_dia_depois_de_expirar`, `test_codigos_por_email_vencem_em_90_dias` | Passou | 2026-12-14 |

## Issue #217: fontes do acervo no Workflow da API (Fase F4)

Testes em `tests/unit/test_api_workflow_fontes.py` (sem LLM real).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Dicionário com fontes e minuta citando `[n]`; CPF não vai ao LLM | `test_minuta_sai_com_citacao_do_acervo` | Passou | 2026-12-15 |
| Só fontes do serviço, vigentes e autorizadas; `GERAL` busca em tudo | `test_fontes_so_do_servico_vigentes_e_autorizadas`, `test_servico_geral_busca_em_todo_o_acervo` | Passou | 2026-12-15 |
| Sem evidência → `encaminhar_humano` (RN06) | `test_sem_evidencia_encaminha_humano_sem_fontes`, `test_minuta_sem_citacao_vale_como_sem_evidencia` | Passou | 2026-12-15 |
| Índice único para o chat e o Workflow, montado uma vez e refeito se falhar | `test_criar_app_usa_o_mesmo_acervo_no_chat_e_no_workflow`, `test_acervo_indexado_uma_vez_mesmo_com_consultas_simultaneas`, `test_falha_na_indexacao_nao_fica_guardada_nem_repete_o_que_ja_foi_pago` | Passou | 2026-12-15 |
| OpenAI fora ou acervo ilegível: o pedido segue para a revisão | `test_falha_da_busca_nao_trava_o_pedido` | Passou | 2026-12-15 |
| Sem chave, só as regras | `test_workflow_padrao_sem_chave_usa_so_regras` | Passou | 2026-12-15 |

## Issue #14: curadoria do acervo (Fase F0)

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Todos os lotes validados | `python scripts/validar_acervo.py`: 11 lotes, 0 erros, 1 aviso | Passou | 2026-12-15 |
| Links novos baixam e os trechos conferem | Carga completa em banco vazio: 305 de 340 trechos confirmados (antes, 201) | Passou | 2026-12-15 |
| JSON com HTML nos textos é lido sem tags | `tests/unit/test_acervo_extracao.py::test_json_limpa_o_html_de_dentro_dos_textos`, `::test_json_sem_tag_conhecida_fica_como_esta` | Passou | 2026-12-15 |
| Gabarito da IA igual ao acervo | `tests/unit/test_ia_avaliacao.py::test_gabarito_versionado_igual_ao_gerado_do_acervo` | Passou | 2026-12-15 |
| Relatório de lacunas por serviço e pedido de complemento | `docs/dados/lacunas-acervo.md` | Feito | 2026-12-15 |

## Issue #55: contato institucional no guardrail do chat (correção)

Testes em `tests/unit/test_ia_guardrails.py` (sem LLM).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Contato de órgão passa, com a pergunta do roteiro da demo e variações | `test_contato_institucional_nao_e_dado_de_terceiro` (13 casos) | Passou | 2026-12-15 |
| O contato de órgão não libera o dado de uma pessoa na mesma mensagem | `test_contato_institucional_nao_libera_o_dado_de_uma_pessoa` (10 casos) | Passou | 2026-12-15 |
| Pedidos de dado de terceiro continuam bloqueados | `test_pedido_de_dado_de_terceiro_bloqueado` | Passou | 2026-12-15 |
| Nenhuma pergunta do gabarito é bloqueada | `test_nenhuma_pergunta_do_gabarito_e_bloqueada` | Passou | 2026-12-15 |

## Issue #229: contas da demonstração (Fase F4)

Script `scripts/preparar_demo.py`. Testes em `tests/integration/test_preparar_demo.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| As três contas entram pela API, com os papéis e os aceites em dia | `test_contas_entram_na_api_com_os_papeis` | Passou | 2026-12-15 |
| Repetir não duplica contas nem encerra sessões | `test_repetir_nao_duplica_nem_encerra_sessao` | Passou | 2026-12-15 |
| Senha nova troca a antiga, tira o bloqueio e encerra as sessões | `test_senha_nova_troca_desbloqueia_e_encerra_sessoes` | Passou | 2026-12-15 |
| Conta pendente é ativada e papel retirado volta; conta desativada é recusada | `test_conta_pendente_e_ativada_e_papel_retirado_volta`, `test_conta_desativada_nao_e_reativada` | Passou | 2026-12-15 |
| Recusa, sem gravar, outro ambiente, banco remoto, `JWT_SEGREDO` ausente ou curto e senha fraca | `test_recusa_sem_gravar` (8 casos), `test_sem_terminal_e_sem_variavel_recusa` | Passou | 2026-12-15 |
| Banco fora do ar e CPF da demo em outra conta: mensagem clara, sem traceback | `test_banco_fora_do_ar_sai_com_mensagem`, `test_cpf_da_demo_em_outra_conta_recusa` | Passou | 2026-12-15 |
| O dashboard mostra os dados fictícios e a T5 | `test_painel_mostra_os_dados_ficticios` | Passou | 2026-12-15 |
| A senha não aparece na saída; contas só com dados fictícios | `test_contas_entram_na_api_com_os_papeis`, `test_contas_sao_ficticias` | Passou | 2026-12-15 |

### Autorização do acervo em lote (#245)

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Sem a opção, nenhum documento é autorizado e a cobertura continua em 0% | `test_sem_a_opcao_nenhum_documento_muda` | Passou | 2026-12-15 |
| Com a opção, ficam de fora o revogado, o sem versão ativa e o com trecho não conferido; a auditoria registra cada autorização | `test_autoriza_so_o_que_passou_na_conferencia` | Passou | 2026-12-15 |
| O snapshot do relatório gerencial traz a cobertura calculada | `test_autoriza_so_o_que_passou_na_conferencia`; com o acervo real, de 0% para 100% (10 de 10 serviços) | Passou | 2026-12-15 |
| Rodar de novo não duplica nada | `test_repetir_a_autorizacao_nao_muda_nada` | Passou | 2026-12-15 |
| Sem acervo no banco, ou durante a carga, recusa com mensagem clara | `test_sem_acervo_no_banco_diz_o_que_rodar`, `test_nao_autoriza_durante_a_carga_do_acervo` | Passou | 2026-12-15 |

### Relatório gerencial com as portas reais (#234)

| Cenário | Teste | Resultado | Data |
|---|---|---|---|
| Gerar, editar e aprovar pela API com a gold real e LLM falso | `test_gerar_editar_e_aprovar_com_as_portas_reais` | Passou | 2026-12-15 |
| Snapshot do relatório com o mesmo hash do painel | `test_snapshot_do_relatorio_tem_o_hash_do_painel` | Passou | 2026-12-15 |
| Minuta da IA copiada para a versão; cliente montado uma vez | `test_gerar_copia_a_minuta_da_ia_e_monta_o_cliente_uma_vez` | Passou | 2026-12-15 |
| Número inventado nas duas tentativas sai com alerta | `test_gerar_com_numero_inventado_duas_vezes_sai_com_alerta` | Passou | 2026-12-15 |
| Edição humana: Metadados do código não contam como número inventado; título falso no meio do texto não esconde número | `test_validar_texto_humano_ignora_os_metadados`, `test_sem_metadados`, `test_titulo_metadados_no_meio_nao_esconde_numero_inventado` | Passou | 2026-12-15 |
| Sem chave (ou `LLM_*` inválida), sem redator: 503 | `test_criar_redator_depende_da_chave` | Passou | 2026-12-15 |

## Issue #64: gerador de exemplos da IA (Fase F4)

Script `scripts/gerar_exemplos_ia.py`. Testes em `tests/unit/test_gerar_exemplos_ia.py` (`ClienteFalso`, sem rede). Exemplos reais em `docs/evidencias/exemplos/`, gerados em 15/12/2026 por US$ 0,009467 no total, sem avisos.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Todos os arquivos saem com data, prompt, modelo e custo | `test_gera_todos_os_arquivos_com_data_prompt_modelo_e_custo`, `test_custo_de_cada_exemplo_soma_tudo_menos_a_indexacao` | Passou | 2026-12-15 |
| Chat cita, recusa e bloqueia; guardrails sem LLM e sem chave | `test_chat_cita_recusa_e_bloqueia`, `test_sem_chave_so_os_guardrails_rodam` | Passou | 2026-12-15 |
| Pedido com PDF para em `aguardando_revisao`, e o dicionário segue o contrato | `test_solicitacao_para_na_revisao_humana_e_o_dicionario_segue_o_contrato`, `test_pdf_ficticio_tem_todo_o_texto` | Passou | 2026-12-15 |
| Números da minuta conferidos; inventado aparece e gera aviso | `test_minuta_gerencial_confere_os_numeros`, `test_numero_inventado_aparece_na_conferencia_e_gera_aviso` | Passou | 2026-12-15 |
| Ensaio não entra na pasta de evidências | `test_ensaio_marca_os_arquivos_e_nao_grava_na_pasta_de_evidencias` | Passou | 2026-12-15 |

## Issue #218: chamadas ao LLM em `audit.chamada_llm` pela API (Fase F4)

Testes em `tests/unit/test_api_auditoria_llm.py` e `tests/integration/test_api_auditoria_llm_banco.py` (LLM falso; Postgres real).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Chat: uma execução por resposta, com todas as chamadas ligadas, e o custo na gold | `test_chat_abre_e_fecha_a_execucao_com_todas_as_chamadas`, `test_chat_grava_execucao_chamadas_e_custo_na_gold` | Passou | 2026-12-15 |
| OCR, transcrição e LLM do Workflow com o mesmo registrador | `test_ocr_transcricao_e_llm_usam_o_registrador_do_banco` | Passou | 2026-12-15 |
| Workflow: chamadas ligadas à execução da solicitação | `test_workflow_liga_as_chamadas_a_execucao_da_solicitacao`, `test_workflow_padrao_recebe_o_registrador_do_banco` | Passou | 2026-12-15 |
| Banco fora ou ausente: cai no log e a resposta sai | `test_auditoria_fora_do_ar_nao_derruba_a_resposta`, `test_sem_banco_o_chat_responde_sem_auditoria_em_tabela`, `test_ia_registro_postgres.py` | Passou | 2026-12-15 |
| Falha fecha a execução com `erro` (custo `NULL` se o da chamada que falhou é desconhecido); execução morta vira `interrompida` | `test_chat_com_falha_fecha_a_execucao_com_erro`, `test_agno_quebrado_fecha_a_execucao`, `test_execucao_morta_vira_interrompida_na_proxima` | Passou | 2026-12-15 |
| Indexação do acervo na primeira busca fica avulsa, fora do custo do pedido | `test_indexacao_do_acervo_fica_fora_do_custo_do_pedido` | Passou | 2026-12-15 |
| Custo desconhecido nunca vira 0; execução encerrada não muda | `test_custo_desconhecido_nao_vira_zero`, `test_execucao_encerrada_nao_muda` | Passou | 2026-12-15 |

## Issue #219: andamento dos protocolos no chat da API (Fase F4)

Testes em `tests/unit/test_api_chat_andamento.py` (domínio em memória e T3 reais; LLM falso).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Lista só os pedidos de quem perguntou; usuário vem do token | `test_lista_so_os_pedidos_de_quem_perguntou`, `test_usuario_dito_no_texto_nao_troca_o_do_token` | Passou | 2026-12-15 |
| Protocolo alheio = inexistente | `test_protocolo_alheio_e_inexistente_dao_a_mesma_resposta` | Passou | 2026-12-15 |
| Nunca mostra estado interno, minuta nem descrição | `test_ia_ferramenta_andamento.py::test_nunca_revela_minuta_nem_dados_internos`, `test_estado_interno_aparece_so_como_em_analise`, `test_respondida_indica_a_pagina_e_nao_mostra_a_resposta` | Passou | 2026-12-15 |
| Pendências e prazo da complementação | `test_complementacao_mostra_pendencias_e_prazo` | Passou | 2026-12-15 |
| Perguntas gerais seguem para o acervo (inclui todas as perguntas de `data/` e do gabarito) | `test_pergunta_geral_continua_indo_ao_acervo`, `test_nenhuma_pergunta_do_acervo_e_desviada` | Passou | 2026-12-15 |
| Com banco, a execução conta as consultas ao andamento em `passos`, sem chamada ao LLM | `test_andamento_conta_como_passo_na_auditoria` | Passou | 2026-12-15 |
| Limite de 3 por mensagem; sistema fora não inventa situação | `test_consulta_no_maximo_tres_protocolos_por_mensagem`, `test_sistema_fora_nao_inventa_situacao` | Passou | 2026-12-15 |

## Issue #222: origem da resposta do chat (Fase F4)

Migração `V202612150300__dados_origem_resposta.sql`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| DQ02 não avalia resposta de andamento e continua acusando a do acervo sem citação | `test_dq02_nao_avalia_resposta_do_sistema` | Passou | 2026-12-15 |
| Protocolo achado ou não achado fica fora do G6 e da T4; a lacuna real conta | `test_resposta_do_sistema_nao_conta_como_lacuna_do_acervo` | Passou | 2026-12-15 |
| Só mensagem do assistente pode ter a marca | `test_so_o_assistente_tem_resposta_do_sistema` | Passou | 2026-12-15 |
| A API grava a marca ao inserir a mensagem e não a muda depois | `test_aplicacao_grava_a_marca_e_nao_a_muda` | Passou | 2026-12-15 |
| O chat marca andamento e apresentação; resposta do acervo, lacuna e bloqueio ficam sem a marca | `test_marca_de_resposta_do_sistema_chega_a_mensagem_gravada` | Passou | 2026-12-15 |
| A marca chega à linha de `app.mensagem` | `test_marca_de_resposta_do_sistema_e_gravada` | Passou | 2026-12-15 |
| Comentários de `audit` iguais ao comportamento da #218 | `docs/dados/dicionario.md`, `test_governanca` | Passou | 2026-12-15 |

## Issue #105: perguntas sem evidência para o curador (Fase F4)

Testes em `tests/unit/test_perguntas_sem_evidencia.py` e `tests/integration/test_perguntas_sem_evidencia_postgres.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Só entra a lacuna real: com fonte, bloqueada e resposta do sistema ficam de fora | `test_so_entra_a_lacuna_real_do_acervo`, `test_cada_resposta_fica_com_a_sua_pergunta` | Passou | 2026-12-16 |
| Pergunta de uma pessoa só nunca aparece; a frequência conta pessoas | `test_pergunta_de_uma_pessoa_so_nunca_aparece`, `test_frequencia_conta_pessoas_e_nao_mensagens` | Passou | 2026-12-16 |
| Texto mascarado antes do corte em 300 caracteres (RNF-LGPD-03) | `test_texto_sai_mascarado_e_o_corte_vem_depois` | Passou | 2026-12-16 |
| Período no fuso de Cuiabá e filtro de serviço | `test_periodo_no_fuso_de_cuiaba_e_filtro_de_servico` | Passou | 2026-12-16 |
| Conversa excluída some na hora (RNF-LGPD-05) | `test_conversa_excluida_some_na_hora` | Passou | 2026-12-16 |
| Rota igual ao contrato; 401, 403, 400/422 e 503 | `test_resposta_segue_o_contrato_e_pagina`, `test_sem_acervo_gerenciar_da_403`, `test_sem_token_da_401`, `test_parametro_invalido_nao_consulta`, `test_sem_banco_da_503` | Passou | 2026-12-16 |

## Issue #268: fontes da minuta pelo texto dos anexos (Fase F4)

Testes em `tests/unit/test_ia_workflow_processar.py` (PR #274).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Descrição genérica com áudio sobre qualificação profissional traz a fonte de qualificação profissional, e a consulta sai sem a matrícula | `test_fontes_da_minuta_vem_do_anexo_quando_a_descricao_e_generica` | Passou | 2026-12-16 |
| A consulta junta a descrição, o tipo de licença e o trecho do anexo, com tamanho limitado; sem anexo, vale só a descrição | `test_montar_consulta_junta_campos_e_anexos_mascarados_e_limitados` | Passou | 2026-12-16 |

## Issue #280: ferramentas acionadas em `audit.chamada_ferramenta` (RF12, Fase F4)

Testes em `tests/unit/test_ia_auditoria_ferramentas.py` e `tests/integration/test_ia_auditoria_ferramentas_banco.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Workflow grava uma linha por ferramenta (extração por anexo, busca, dicionário, encaminhamento) ligada à execução | `test_workflow_registra_cada_ferramenta_na_execucao`, `test_workflow_grava_as_ferramentas_da_execucao_sem_conteudo` (Postgres) | Passou | 2026-12-16 |
| Cada tentativa vira uma linha com `tentativa` e `status`; áudio é `transcrever_audio`; etapa reaproveitada não gera linha | `test_workflow_registra_cada_tentativa_e_o_audio`, `test_retomada_nao_registra_etapa_reaproveitada` | Passou | 2026-12-16 |
| Chat grava a busca no acervo e o `consultar_andamento` na execução `chat`, sem pergunta nem protocolo | `test_busca_do_chat_registra_t1_sem_a_pergunta`, `test_consultar_andamento_registra_sem_o_protocolo`, `test_assistente_liga_as_ferramentas_a_execucao_do_chat` | Passou | 2026-12-16 |
| `entrada`/`saida` só com metadados; status no CHECK do banco (`ok`, `erro`, `timeout`) | `test_linha_so_aceita_metadados`, `test_linha_recusa_o_que_o_banco_recusa`, `test_ok_erro_e_timeout_com_o_codigo_e_a_excecao_intacta`, `test_grava_ok_erro_e_timeout_ligados_a_execucao` (Postgres) | Passou | 2026-12-16 |
| Falha ao gravar não derruba o atendimento (log e reserva) | `test_falha_da_auditoria_nunca_derruba_a_ferramenta`, `test_workflow_segue_com_a_auditoria_quebrada`, `test_postgres_fora_do_ar_entrega_a_reserva`, `test_execucao_sem_linha_vai_para_a_reserva_sem_derrubar` (Postgres) | Passou | 2026-12-16 |

## Issue #281: conteúdo dos anexos no dicionário de resposta (RF03, Fase F4)

Testes em `tests/unit/test_ia_solicitacao_registros.py`. Sem LLM: extratores locais e OCR falso.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| CSV: um registro por linha, com `arquivo_id` e `linha` do arquivo | `test_csv_registra_linha_do_arquivo` | Passou | 2026-12-16 |
| XLSX: linha e intervalo de células (`Aba!A2:B2`) | `test_xlsx_registra_linha_e_celulas` | Passou | 2026-12-16 |
| PDF textual e PDF digitalizado (OCR): página de origem | `test_pdf_registra_pagina`, `test_pdf_digitalizado_por_ocr_registra_pagina` | Passou | 2026-12-16 |
| JSON: caminho (`$.servidor.lotacao`) na `celula`; CPF mascarado | `test_json_registra_caminho_e_mascara_cpf` | Passou | 2026-12-16 |
| Áudio: só o arquivo; numeração por anexo | `test_audio_so_com_arquivo_e_numeracao_por_anexo` | Passou | 2026-12-16 |
| Não infla o dicionário: até 20 registros por anexo, trecho até 200 caracteres, parte vazia fora | `test_limites_de_tamanho_e_quantidade_e_parte_vazia_fora`, `test_sem_anexos_nao_ha_registros` | Passou | 2026-12-16 |
| Dicionário segue o contrato, os registros ficam fora da resposta pública e não vão para o log | `test_dicionario_traz_registros_e_resposta_publica_nao` | Passou | 2026-12-16 |

## Issue #61: gabarito completo e política de evidência v2 (Fase F4)

Testes em `tests/unit/test_ia_rag_evidencia.py` e `tests/unit/test_ia_avaliacao_completa.py` (sem LLM e sem rede).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Gabarito com 60 ou mais perguntas: 5 ou mais respondíveis por serviço (10 + GERAL), 15 ou mais sem resposta, incluindo "previsão do tempo em Cuiabá" e variações com palavras do acervo | `test_gabarito_completo_cobre_as_metas_da_issue`, `test_gabarito_completo_versionado_igual_ao_gerado` | Passou | 2026-12-16 |
| Só documentos autorizados são esperados; os não autorizados ficam fora do índice da avaliação | `test_documentos_esperados_existem_e_sao_autorizados`, `test_modo_sem_custo_e_deterministico_e_ignora_nao_autorizados` | Passou | 2026-12-16 |
| Cobertura de termos só conta com similaridade mínima e 2 termos distintos (tabela de casos) | `test_politica_v2`, `test_politica_v1_equivale_a_similaridade_ou_cobertura` | Passou | 2026-12-16 |
| "Previsão do tempo em Cuiabá" sem evidência (e com evidência na política antiga); pergunta do acervo com evidência | `test_previsao_do_tempo_em_cuiaba_sem_evidencia_na_memoria_e_com_na_politica_antiga`, `test_pergunta_do_acervo_tem_evidencia_na_memoria` | Passou | 2026-12-16 |
| Mesma regra no `BuscadorPostgres` (banco falso) | `test_mesma_regra_no_postgres`, `test_postgres_pergunta_do_acervo_com_similaridade_alta` | Passou | 2026-12-16 |
| Sinais gravados mesmo sem evidência; varredura de limiares e intervalo de Wilson | `test_fundir_rrf_mantem_os_sinais_mesmo_sem_evidencia`, `test_varredura_e_melhores`, `test_intervalo_de_wilson` | Passou | 2026-12-16 |
| Relatório sem custo no gabarito completo, antes (v1) e depois (v2) | `docs/evidencias/avaliacao/2026-12-16-completo-falso-v1.md` e `-v2.md`: recusa correta 0,75 → 0,78; "previsão do tempo em Cuiabá" respondida → recusada | Passou | 2026-12-16 |
| hit@5 ≥ 0,85, fidelidade ≥ 0,90 e recusa correta ≥ 0,90 com embeddings reais no gabarito completo | `python scripts/avaliar.py --real --postgres --politica v2 --calibrar`; `docs/evidencias/avaliacao/2026-12-16-completo-real-postgres-v2.md` | Passou: hit@5 0,95 (52/55), fidelidade 1,00 (51/51), recusa correta 0,94 (34/36) | 2026-12-16 |

## Issue #309: duplicidades, ausências e inconsistências; conferência da banca 2 (RF03, RF07, Fase F4)

Testes em `tests/unit/test_ia_extracao.py`, `tests/unit/test_ia_solicitacao_dicionario.py` e `tests/unit/test_dados_ficticios.py`. Sem LLM e sem rede. Conferência completa: [`docs/evidencias/F4/conferencia-banca-2.md`](../evidencias/F4/conferencia-banca-2.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| CSV e XLSX: célula vazia numa coluna com cabeçalho → alerta `valores_ausentes`, sem inventar o valor; linha toda vazia não conta | `test_csv_separador_detectado_e_linha_do_arquivo`, `test_xlsx_celula_vazia_gera_alerta_sem_inventar_valor`, `test_xlsx_referencia_de_celula_e_duplicadas`, `test_csv_completo_nao_tem_valores_ausentes` | Passou | 2026-12-17 |
| Os exemplos de `data/exemplos/` geram os alertas prometidos no `LEIA.md` | `test_exemplos_da_banca_tem_ausencia_e_duplicidade` | Passou | 2026-12-17 |
| Matrícula do anexo diferente da do formulário → verificação `RN02:matricula_coerente` `nao_atende` e alerta `matricula_divergente`, sem o número na verificação | `test_matricula_do_anexo_diferente_da_do_formulario_vira_alerta` | Passou | 2026-12-17 |
| Mesma matrícula, ou sem o dígito verificador, não diverge; sem matrícula no formulário não compara | `test_matricula_igual_ou_sem_digito_verificador_nao_diverge`, `test_sem_matricula_no_formulario_nao_compara` | Passou | 2026-12-17 |
| Citações dos dados fictícios apontam para códigos reais do acervo (T6 do painel com títulos oficiais) | `test_dados_ficticios.py`; amostra regenerada em `data/ficticios/amostra/` | Passou | 2026-12-17 |
| Instalação do zero: `up -d --wait db` seguido de `migrate.py` num banco novo | banco descartável, 22 migrações de primeira (antes: código 2) | Passou | 2026-12-17 |
