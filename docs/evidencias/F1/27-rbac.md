# Evidências da issue #27: RBAC com papéis, permissões e a dependência `exige()` (parte sem banco)

Data: 2026-12-12 · Branch: `feat/nucleo/27-rbac-exige` (a partir de `origin/develop`, `5fe9dcd`) · Linux, Python 3.12.3.
Dados fictícios: os usuários dos testes são criados em memória (`tests/unit/apoio_auth.py::entrar_como`), com e-mails `@exemplo.gov.br` e sem CPF.

Escopo: o código. As tabelas `app.papel` e `app.papel_permissao` e a seed dos 7 perfis são do Squad Dados e estão no PR #86 (em revisão). A leitura de `app.papel_permissao` no repositório Postgres de autenticação entra junto com esse repositório (depois da #11).

## Decisões
| Tema | Decisão | Fonte |
|---|---|---|
| Fonte única da matriz | `dominio/permissoes.py::PERMISSOES_POR_PAPEL` (`MappingProxyType` com `frozenset`). A cópia `_PERMISSOES_POR_PAPEL` de `dominio/autenticacao.py` foi removida e o repositório em memória passou a usar `permissoes_dos_papeis()` | docs/01 §5 |
| 1ª linha do §5 | `conta:propria`, `chat:usar` e `solicitacao:propria` valem para os 7 perfis (`PERMISSOES_COMUNS`), como na seed do PR #86 | §5; tabela do `info` do contrato |
| Fora de papel | `publico` e `cron` não são dados a nenhum papel, e `exige` os recusa na montagem da rota | contrato; RNF-SEG-10 |
| Permissões efetivas | São lidas dos papéis **atuais** do usuário no repositório (`ServicoAutenticacao.permissoes_do_usuario`), não dos papéis do token. Assim, retirar um papel vale na próxima requisição | RNF-SEG-09 (menor privilégio) |
| Ordem das respostas | 503 (auth desligada) → 401 → 403 `aceite-pendente` → 403 `sem-permissao` | #26; contrato |
| Corpo do 403 | `Problema` + a extensão `permissao` e nada mais (sem papéis nem id do usuário) | resposta `Proibido` do contrato |
| Posse | `exige` confere só o papel. Em `conta:propria`, `chat:usar` e `solicitacao:propria`, a posse é verificada no domínio, com 404 para quem não é dono (como na #29) | RNF-SEG-09 |
| Aceites | `exigir_aceites=False` só em `titular_*` e `catalogo_*` (o usuário precisa conseguir aceitar termos novos) | `info` do contrato ("Aceite pendente") |
| `auth_*` fora do `exige` | `auth_logout` e `auth_eu` usam `usuario_atual` direto. Não dependem de papel nem de aceite | #26; contrato |
| Conformidade | O teste percorre as rotas efetivas com `fastapi.routing.iter_route_contexts`, o mesmo iterador que gera o OpenAPI. No FastAPI 0.168, `app.routes` guarda os routers incluídos como um nó só (piso `fastapi>=0.168` no `pyproject.toml`). Mount, sub-app e WebSocket sob `/v1` viram problema, nunca são descartados; `auth_*` não público precisa de `usuario_atual` na árvore | FastAPI 0.168.0; revisão do nucleo-revisor |
| Contrato 1.2.0 | 503 `ServicoIndisponivel` em 63 operações protegidas e 403 `Proibido` em `titular_aceitar_termos`. Ficaram de fora `publico`, `cron` (usa `CRON_SECRET`) e `auth_*` (que já documentavam o 503) | revisão da #26 |

## Matriz critério → teste → resultado
| Critério | Teste | Resultado |
|---|---|---|
| Matriz do §5 coberta por testes (403 quando não permitido) | `test_api_permissoes.py::test_matriz_do_paragrafo_5`: 7 papéis × 14 permissões de papel = 98 casos, com 200 ou 403 `sem-permissao` + `permissao` | Passou (98/98) |
| Catálogo = §5 (lido do Markdown) | `test_dominio_permissoes.py::test_catalogo_igual_a_matriz_do_paragrafo_5` | Passou |
| Catálogo = contrato: toda permissão usada existe no enum e todo valor do enum é usado ou justificado | `test_x_permissao_do_contrato_existe_no_enum_e_todo_valor_e_usado_ou_justificado` (`acervo:gerenciar` justificada: as rotas entram na #78) | Passou |
| Catálogo = seed de `app.papel_permissao` | `test_catalogo_igual_a_seed_do_banco`: lê a migração `V*__dados_papeis_permissoes.sql` e é pulado até o merge do PR #86 (`TODO(#27)`). O parser foi rodado sobre a migração do PR #86 (via `gh pr diff 86`): 46 pares, iguais ao catálogo | Pulado na develop; conferido à mão: igual |
| `exige('perm')` em todas as rotas | `test_api_conformidade_rbac.py::test_rotas_da_api_seguem_o_x_permissao_do_contrato` (app real) e `test_verificador_aponta_cada_tipo_de_falha` (rota sem `exige`, permissão errada, `exige` em rota pública, aceite errado em `titular_*`, rota fora do contrato; `exige` herdado do router conta) e `test_verificador_aponta_rotas_nao_verificaveis_auth_sem_usuario_e_contrato_incompleto` (Mount/sub-app, WebSocket, `auth_*` sem `usuario_atual`, operação sem `x-permissao`/`operationId`). O teste da app real cruza as rotas vistas com as operações `/v1` de `app.openapi()` | Passou |
| 401 sem token, 503 com auth desligada, 403 aceite pendente | `test_sem_token_ou_token_invalido_401`, `test_autenticacao_desligada_503`, `test_aceite_pendente_403_antes_da_permissao` | Passou |
| Papel retirado vale na hora; usuário desativado → 401 | `test_papel_retirado_vale_na_hora_mesmo_com_token_antigo`, `test_usuario_desativado_401` | Passou |
| Modos `todas`/`alguma` e montagem inválida | `test_modos_todas_e_alguma`, `test_exige_recusa_*`, `test_faltante_*` | Passou |
| Contrato documenta 401, 403 e 503 nas protegidas | `test_contrato_openapi.py::test_operacoes_protegidas_documentam_401_403_e_503` | Passou |

## Comandos e saídas
```
$ python scripts/verificar_segredos.py --todos
ok: 156 arquivo(s) sem segredos
$ ruff check . && ruff format --check .
All checks passed!
135 files already formatted
$ python scripts/validar_contratos.py
contratos ok
$ pytest -q --cov
src/seplag_ia/dominio/permissoes.py           60      0   100%
TOTAL                                       1306      5    99%
1017 passed, 17 skipped
```

## Pendências
- Seed e tabelas: PR #86 (Squad Dados). Quando ele for mergeado, `test_catalogo_igual_a_seed_do_banco` passa a rodar sozinho.
- O repositório Postgres de autenticação deve implementar `permissoes_dos_papeis` com `SELECT permissao FROM app.papel_permissao WHERE papel = ANY(...)` (depois da #11).
- Nenhuma rota de negócio existe ainda: cada router novo (conversas, solicitações, revisão...) entra com `exige` e é conferido pelo teste de conformidade.

## Revisão de QA (lacunas procuradas e testes de regressão)
Nenhum bug de produção encontrado. Foram acrescentados 14 testes (comandos acima, rodados de novo no fim):

| Lacuna investigada | Teste | Resultado |
|---|---|---|
| Claim `papeis` adulterado, com assinatura válida, ganhando permissão | `test_claim_papeis_adulterado_com_assinatura_valida_nao_da_permissao` (token diz admin+revisor, repositório diz solicitante: 403) | Passou |
| Papel concedido (e não só retirado) vale na hora | `test_papel_concedido_vale_na_hora_mesmo_com_token_antigo` | Passou |
| Usuário sem papéis ou com papel desconhecido (`sistema`) | `test_usuario_sem_papeis_so_recebe_403`, `test_papel_desconhecido_no_repositorio_nao_concede_nada` | Passou |
| Sessão revogada; desativado em rota `exigir_aceites=False` | `test_sessao_revogada_401_*`, `test_usuario_desativado_perde_acesso_a_rota_sem_aceite` | Passou |
| Ordem 503 → 401 → 403 aceite → 403 permissão | `test_503_vem_antes_do_401_mesmo_sem_token`, `test_401_vem_antes_do_403_de_permissao`, `test_aceite_pendente_vem_antes_de_sem_permissao`, `test_rota_sem_exigir_aceites_ainda_confere_permissao` | Passou |
| 403 vazando papéis, id do usuário ou token | `test_403_nao_vaza_papeis_nem_id_do_usuario` | Passou |
| Conformidade burlada: `exige` duplicado, parâmetro + `dependencies=`, modo `alguma`, `exige` a mais, `exigir_aceites` errado, `exige` aninhado em outra dependência, método extra de uma rota | `test_verificador_nao_deixa_burlar_*`, `test_verificador_aponta_cada_metodo_da_rota` | Passou (todos apontados) |
| Parser do §5 quebrando em silêncio | `test_parser_do_paragrafo_5_le_cabecalho_e_nao_fica_vazio` (cabeçalho = 7 papéis, >= 40 pares; mudança de formato quebra o `split`, o `zip(strict=True)` ou a comparação) | Passou |
