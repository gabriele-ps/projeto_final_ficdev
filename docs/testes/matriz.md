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

## Issue #12: catálogo de serviços v1 (Fase F0)

Todos os testes estão em `tests/unit/test_catalogo_servicos.py`.

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| SEP01–SEP10 + GERAL com nome, tag e tipo de atendimento iguais ao `docs/01` §2 | `test_catalogo_igual_a_tabela_dos_requisitos`, `test_solicitacao_formal_so_onde_o_tipo_de_atendimento_preve` | Passou | 2026-12-12 |
| Descrição simples em todos os serviços | `test_catalogo_valido` (schema exige de 20 a 160 caracteres) | Passou | 2026-12-12 |
| Prazos marcados como simulação até haver fonte | `test_prazos_sem_fonte_sao_simulacao`, `test_schema_rejeita` (prazo legal sem fonte e simulação com fonte) | Passou | 2026-12-12 |
| JSON Schema do arquivo, validado no CI | `test_schema_rejeita` (11 casos), `test_script_acusa_catalogo_ruim`, `test_script_acusa_schema_ruim`; `python scripts/validar_contratos.py` | Passou | 2026-12-12 |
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
| Repositório Postgres, 2FA, SMTP, rate limit por tabela | Dependem da #11 / #36 / RF21 | Pendente | 2026-12-12 |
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

## Issue #27: RBAC, papéis e permissões + `exige()` (Fase F1, parte sem banco)

Evidências completas: [`docs/evidencias/F1/27-rbac.md`](../evidencias/F1/27-rbac.md).

| Critério de aceite | Teste / evidência | Resultado | Data |
|---|---|---|---|
| Matriz do §5 coberta por testes (403 quando não permitido) | `test_api_permissoes.py::test_matriz_do_paragrafo_5` (7 papéis × 14 permissões = 98 casos) | Passou | 2026-12-12 |
| Fonte única papel → permissões igual ao §5 e ao contrato | `test_dominio_permissoes.py` (§5 lido do Markdown; enums e `x-permissao` lidos do contrato) | Passou | 2026-12-12 |
| Tabelas papel/permissão com seed dos 7 perfis | Seed no PR #86 (Squad Dados, em revisão); `test_catalogo_igual_a_seed_do_banco` pulado até o merge, conferido à mão com o diff do #86 (46 pares iguais) | Pendente do PR #86 | 2026-12-12 |
| `exige('perm')` em todas as rotas | `test_api_conformidade_rbac.py` (percorre as rotas `/v1/*`, cruza com `app.openapi()` e compara com `x-permissao`; aponta Mount/WebSocket, `auth_*` sem `usuario_atual` e contrato incompleto) | Passou | 2026-12-12 |
| 401/403/503 documentados no contrato (1.2.0) | `test_contrato_openapi.py::test_operacoes_protegidas_documentam_401_403_e_503`; `scripts/validar_contratos.py` | Passou | 2026-12-12 |
| DoD: ruff, segredos, contratos, pytest, cobertura >= 80% | 1017 testes; total 99%, `dominio/permissoes.py` 100% | Passou | 2026-12-12 |
