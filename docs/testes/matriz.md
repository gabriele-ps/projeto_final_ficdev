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
| DoD: pytest, ruff, segredos, cobertura >= 80% em `contratos.py` | 386 passed, 16 skipped (banco); `contratos.py` 100% | Passou | 2026-12-12 |
