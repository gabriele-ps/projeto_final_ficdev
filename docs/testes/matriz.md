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

## Issue #12: catálogo de serviços v1 (Fase F0)

Todos os testes estão em `tests/unit/test_catalogo_servicos.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| SEP01–SEP10 + GERAL com nome, tag e tipo de atendimento iguais ao `docs/01` §2 | `test_catalogo_igual_a_tabela_dos_requisitos`, `test_solicitacao_formal_so_onde_o_tipo_de_atendimento_preve` | Passou | 2026-12-12 |
| Descrição simples em todos os serviços | `test_catalogo_valido` (schema exige de 20 a 160 caracteres) | Passou | 2026-12-12 |
| Prazos marcados como simulação até haver fonte | `test_prazos_sem_fonte_sao_simulacao`, `test_schema_rejeita` (prazo legal sem fonte e simulação com fonte) | Passou | 2026-12-12 |
| JSON Schema do arquivo, validado no CI | `test_schema_rejeita` (11 casos), `test_script_acusa_catalogo_ruim`, `test_script_acusa_schema_ruim`; `python scripts/validar_contratos.py` | Passou | 2026-12-12 |
| Compatível com `ServicoAdmin` do OpenAPI | `test_compativel_com_a_api`, `test_servico_preenchido_atende_ao_schema_e_a_api` | Passou | 2026-12-12 |

## Issue #29: máquina de estados no domínio (Fase F1, parte sem banco)

Evidências completas: [`docs/evidencias/F1/29-maquina-estados.md`](../evidencias/F1/29-maquina-estados.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Transições do §10 validadas em código | `test_dominio_estados.py` (tabela = §10, enums = contrato) e 19 casos válidos em `test_dominio_maquina_estados.py` | Passou | 2026-12-12 |
| Transições do §10 validadas no banco | *Trigger* `app.transicao_permitida` | Tabelas e *trigger* propostas no PR #86 (em revisão); repositório Postgres pendente (TODO(#29)) | 2026-12-12 |
| Inválida → 409 (`TransicaoInvalida`, também para versão desatualizada) com `situacao_atual` | 103 pares inválidos, situação atual ≠ `de`, versão desatualizada, ordem das validações | Passou | 2026-12-12 |
| Cada transição grava histórico e `audit.evento` com cadeia de hash | Testes de atomicidade (falha → nada gravado) e `test_dominio_auditoria.py` (adulteração, remoção, reordenação) | Passou (em memória; Postgres pendente, tabelas propostas no PR #86, em revisão) | 2026-12-12 |
| Ordem do contrato, 404 para não dono, RN10 (segregação), gênese/hash no repositório | `test_ordem_das_validacoes_*`, `test_nao_dono_*`, `test_segregacao_*`, `test_repositorio_recusa_*` | Passou | 2026-12-12 |
| RN10 com versão da IA e `ultimo_editor_id` só UUID/None (`TypeError`), `recebida` → 403, `ator_papel` no CHECK do PR #86 | `test_versao_gerada_pela_ia_*`, `test_destino_sem_transicao_*`, `test_ator_da_equipe_*`, `test_papeis_de_ator_*` | Passou | 2026-12-12 |
| DoD: ruff, segredos, contratos, pytest, cobertura >= 80% | 608 testes; `dominio/` 99% | Passou | 2026-12-12 |

## Issue #16: cliente LLM com auditoria, prompts versionados e cliente falso (Fase F0)

Testes em `tests/unit/test_ia_llm_openai.py`, `test_ia_llm_falso.py` e `test_ia_prompts_carregador.py`. Evidências: [`docs/evidencias/F0/16-cliente-llm.md`](../evidencias/F0/16-cliente-llm.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Wrapper OpenAI registra modelo, versão do prompt, tokens, custo e latência | `test_completar_registra_modelo_prompt_tokens_custo_e_latencia`, `test_calculo_de_custo_com_decimal`, `test_modelo_fora_da_tabela_nao_inventa_custo`, `test_como_execucao_exige_prompt_versionado` | Passou | 2026-12-13 |
| Resposta sem `usage` não quebra | `test_resposta_sem_usage_registra_tokens_e_custo_desconhecidos`, `..._modelo_sem_preco_tem_custo_none`, `test_erro_sem_resposta_deixa_tokens_e_custo_desconhecidos`, `test_custo_registra_versao_da_tabela_*`, `test_tabela_padrao_nao_esta_conferida_*` | Passou (R1 resolvido: tokens/custo `None` quando desconhecidos; versão da tabela e `custo_conferido` no registro) | 2026-12-13 |
| Retentativa (429/5xx/timeout), backoff com teto, esgotamento, sem retentativa em erro definitivo | `test_erro_transitorio_retenta_*`, `test_esgota_retentativas_*`, `test_backoff_respeita_o_teto`, `test_embeddings_429_esgota_*` | Passou | 2026-12-13 |
| Streaming: retentativa só antes do 1º pedaço; falha no meio registra erro; sem `usage` final | `test_streaming_retenta_so_antes_do_primeiro_pedaco`, `test_streaming_interrompido_apos_primeiro_pedaco_nao_retenta`, `test_streaming_429_esgota_tentativas_na_abertura`, `test_streaming_sem_chunk_de_usage_*`, `test_stream_do_sdk_e_fechado_*`, `test_falha_ao_fechar_o_stream_*` | Passou | 2026-12-13 |
| Sem conteúdo/PII em log, `ErroLLM` e registro | `test_log_json_tem_so_metadados_*`, `test_erro_definitivo_nao_retenta_e_nao_vaza_conteudo`, `test_log_de_erro_em_streaming_nao_vaza_conteudo`, `test_estruturado_sem_usage_e_erro_definitivo_*`, `test_erro_do_roteiro_nao_vaza_*`, `test_estruturado_invalido_nao_inclui_o_texto_*` | Passou | 2026-12-13 |
| Resposta sem `choices` vira `ErroLLM` | `test_resposta_sem_choices_vira_erro_llm`, `test_completar_sem_conteudo_ou_com_recusa_*`, `test_estruturado_sem_choices_*` | Passou (B1 corrigido) | 2026-12-13 |
| Carregador de prompts com cabeçalho YAML restrito | `test_prompt_real_persona_*`, `test_cabecalho_invalido`, `test_analisador_*`, `test_parser_recusa_o_que_nao_entende`, `test_exemplo_do_docs_ia_prompts_carrega`, `test_persona_real_pede_citacao_*`, `test_valores_com_dois_pontos_e_aspas`, `test_chave_duplicada_*`, `test_cabecalho_sem_fechamento_*`, `test_arquivo_vazio_*` | Passou | 2026-12-13 |
| BOM, CRLF, arquivo grande, `---` no corpo | `test_crlf_e_bom_*`, `test_bom_com_crlf_*`, `test_arquivo_grande_demais_*` (limite 256 KB), `test_arquivo_perto_do_limite_carrega`, `test_traco_triplo_no_corpo_*` | Passou | 2026-12-13 |
| Nome/versão hostil (`../`, NUL, Unicode, globs) não toca o disco | `test_nome_hostil_nunca_toca_o_disco`, `test_versao_hostil_e_rejeitada`, `test_semver_com_digitos_nao_ascii_*` | Passou | 2026-12-13 |
| Versão mais recente por SemVer (0.10.0 > 0.9.0) | `test_escolhe_versao_mais_recente_por_semver_e_nao_por_texto`, `test_arquivos_com_semver_invalido_*` | Passou | 2026-12-13 |
| Renderização literal (`{{outra}}`, `}}`, `\1`, `$&`, injeção por valor) | `test_valor_com_marcadores_*`, `test_valores_com_delimitadores_*`, `test_valor_com_quebra_de_linha_*` | Passou | 2026-12-13 |
| Arquivo não UTF-8 ou diretório com nome de prompt viram `ErroPrompt` | `test_arquivo_binario_ou_latin1_*`, `test_diretorio_com_nome_de_prompt_*` | Passou (B2 e B3 corrigidos) | 2026-12-13 |
| `ClienteFalso`: fila, função, streaming, estruturado inválido, embeddings | `tests/unit/test_ia_llm_falso.py` (inclui `test_streaming_*`, `test_estruturado_invalido_em_varias_formas_*`, `test_embeddings_aceitam_excecao_*`) | Passou | 2026-12-13 |
| DoD: ruff, segredos, pytest, cobertura >= 80% | 793 passed, 16 skipped, 0 xfail; `seplag_ia.ia` 99% (`ia/prompts` já medido, sem `omit`) | Passou | 2026-12-13 |
