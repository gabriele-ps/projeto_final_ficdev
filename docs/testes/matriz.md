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
