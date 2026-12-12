# Evidências da issue #9: esqueleto da API

Data: 2026-12-12 · Branch: `feat/nucleo/9-esqueleto-api` · Linux, Python 3.12.3. Dados fictícios.

Contrato de referência (só leitura): `components.schemas.Problema`, `Saude` e header `XCorrelationID`
do `openapi.yaml` do worktree do contrato (ainda não está nesta branch). Os testes embutem cópia desses schemas.

## Como reproduzir
```bash
source .venv/bin/activate
ruff check . && ruff format --check .
python scripts/verificar_segredos.py --todos
pytest -q --cov=seplag_ia.api --cov=seplag_ia.core --cov-report=term-missing
uvicorn seplag_ia.api.main:app --port 8011 --no-access-log   # validação ao vivo
```

## Matriz critério -> teste -> resultado
| Critério | Teste / verificação | Resultado |
|---|---|---|
| GET /health 200 com versão | `test_api_esqueleto.py::test_health_200_com_versao`; ao vivo: `{"status":"ok","versao":"0.0.1","ambiente":"desenvolvimento"}` validado contra `Saude` | Passou |
| /health fora de /v1 | `test_health_fora_do_v1` | Passou |
| Corpo de /health bate com `Saude` | `test_api_contrato_e_bordas.py::test_health_bate_com_schema_saude` + jsonschema ao vivo | Passou |
| Erros 404/405/422/400/500 batem com `Problema` e `application/problem+json` | `test_erros_batem_com_schema_problema` (5 casos) + jsonschema ao vivo (404, 405) e em processo (422, 400, 500) | Passou |
| 422 não ecoa valor enviado | `test_422_nao_ecoa_cpf_no_corpo_nem_no_log`, `test_422_sem_ecoar_valores` | Passou |
| 500 sem mensagem/stacktrace, com X-Correlation-ID | `test_500_nao_vaza_*` (2 testes) | Passou |
| correlation_id propagado/gerado | `test_correlation_id_propagado`, `_gerado_e_unico`, `_invalido_substituido` | Passou |
| UUID maiúsculo normalizado | `test_correlation_id_maiusculo_e_normalizado` | Passou |
| Vazio e 10 KB descartados | `test_correlation_id_vazio_gera_novo`, `test_correlation_id_de_10kb_e_descartado` | Passou |
| CRLF (injeção de header) | `test_correlation_id_com_crlf_nunca_e_ecoado` (4), `..._chega_ao_middleware_e_nao_vaza_na_resposta` (ASGI cru); ao vivo: CR isolado rejeitado pelo uvicorn (400) | Passou |
| CORS origem permitida / negada | `test_cors_preflight_origem_permitida`, `test_cors_origem_nao_permitida`, `test_cors_nunca_usa_curinga` | Passou |
| Preflight com método/header não permitido | `test_cors_preflight_metodo_nao_permitido`, `test_cors_preflight_cabecalho_nao_permitido` (400, com X-Correlation-ID) | Passou |
| mascarar(): CPF com/sem pontuação, e-mail, telefone, texto limpo | `test_privacidade.py` (16 casos, ReDoS incluído) | Passou |
| Log JSON sem PII | `test_log_json_nunca_contem_pii_em_nenhum_campo`, `test_log_de_acesso_mascara_pii_no_caminho` | Passou |
| /docs e /openapi.json por ambiente | `test_docs_e_openapi_por_ambiente` (dev 200 / producao 404) | Passou |
| Entrada Vercel `api/index.py` | `test_entrada_vercel_exporta_app`, `test_vercel_json_reescreve_para_api_index`; manual abaixo | Passou |
| Testes unitários, ruff, segredos | Saídas abaixo | Passou |

## Validação ao vivo (uvicorn :8011, processo encerrado depois)
```
GET /health      200 application/json          Saude    VALIDO
GET /nao-existe  404 application/problem+json  Problema VALIDO
DELETE /health   405 application/problem+json  Problema VALIDO
em processo: 422 VALIDO, 400 (JSON malformado) VALIDO, 500 VALIDO
CORS permitida -> allow-origin http://localhost:8501; negada -> sem cabecalho
preflight TRACE -> 400 "Disallowed CORS method" (text/plain, ver bug B2)
```

## api/index.py em instalação limpa
- venv novo, `pip install -e .` (sem `[dev]`): importa `app`, versão `0.0.1`.
- Pacote desinstalado, só `sys.path` de `src/`, `python -I`: importa `app`, `/health` 200.
  Sem `src/seplag_ia.egg-info` a versão sai `desconhecida` (ver bug B1).

## Qualidade
```
ruff check .                  All checks passed!
ruff format --check .         178 files already formatted
verificar_segredos --todos    ok: 110 arquivo(s) sem segredos
validar_contratos (cópia git archive HEAD)   contratos ok
pytest -q --cov=seplag_ia.api --cov=seplag_ia.core   115 passed; cobertura 98%
  (middleware.py 92%: linhas 30-31 e 53 = ramo websocket e re-raise com resposta iniciada)
```
