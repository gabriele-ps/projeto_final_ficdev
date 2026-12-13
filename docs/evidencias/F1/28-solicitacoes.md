# Evidências da issue #28: solicitações (protocolo, idempotência, anexos e consulta), parte sem banco

Data: 2026-12-13 · Branch: `feat/nucleo/28-solicitacoes` (a partir de `origin/develop`, `5bc3307`, contrato 1.3.0) · Linux, Python 3.12. Dados fictícios: usuários criados em memória (`tests/unit/apoio_auth.py::entrar_como`), CPF de teste gerado com dígitos válidos, arquivos sintéticos.

Escopo: domínio, API e testes com persistência **em memória**. O repositório Postgres (`app.solicitacao`, `app.idempotencia`, `app.anexo`, `bronze.arquivo`) depende do PR #86 do Squad Dados, ainda não mergeado (`# TODO(#28)` em `dominio/solicitacoes.py`). O PR usa "Parte de #28".

## Como reproduzir
```bash
source .venv/bin/activate
python scripts/verificar_segredos.py --todos
ruff check . && ruff format --check .
python scripts/validar_contratos.py
pytest -q --cov
```

## O que entrou
| Módulo | Conteúdo |
|---|---|
| `dominio/solicitacoes.py` | Entidades, portas (`RepositorioSolicitacoes`, `RepositorioAnexos`) e `ServicoSolicitacoes`: criar, listar minhas, detalhe, anexos (enviar, obter, baixar, excluir) e a projeção pública |
| `dominio/solicitacoes_memoria.py` | Implementação em memória das duas portas, dividindo o armazenamento com a máquina de estados da #29 |
| `dominio/situacao_publica.py` | `SituacaoPublica`, a tabela do docs/01 §10.2, a linha do tempo agrupada e `conflito_para_solicitante()` (409) |
| `dominio/anexos.py` | Limite de 4 MB, tipo por *magic bytes* + extensão, nome saneado |
| `dominio/catalogo.py` | Leitura de `config/dominio/servicos.json` e prazo de complementação com fonte (ADR-007), fuso America/Cuiaba |
| `core/seguranca/cifragem.py` | Porta `Cifrador` e `CifradorDeTeste` (sem sigilo; recusado em preview/produção) |
| `core/erros.py` | `RequisicaoInvalida` (400), `DadosInvalidos` (422, movido de `dominio/autenticacao.py`), `TipoArquivoNaoPermitido` (422), `ArquivoGrandeDemais` (413) |
| `api/solicitacoes.py` | Rotas `solicitacoes_criar`, `solicitacoes_listar_minhas`, `solicitacoes_obter`, `anexos_enviar`, `anexos_obter`, `anexos_excluir`, `anexos_baixar`, todas com `exige(solicitacao:propria)` |
| `api/multipart.py` | Leitor de `multipart/form-data` só com a biblioteca padrão, com teto de leitura |

## Decisões
| Tema | Decisão | Fonte |
|---|---|---|
| Protocolo | Sequência por ano gerada na mesma operação atômica que grava a solicitação; o ano é o da criação em America/Cuiaba (como `app.proximo_protocolo` do PR #86). Sequência esgotada → 503 | RN01; PR #86 |
| Idempotência | Chave por `(usuario_id, operacao, Idempotency-Key)` + SHA-256 do corpo canônico (formato de `app.idempotencia`). Leitura rápida antes de validar e conferência final dentro da operação atômica do repositório. Repetição devolve o estado **atual** da solicitação | Contrato (`IdempotencyKey`); RF12 |
| 409 `em-andamento` | Não ocorre em memória (a criação é atômica). Fica para o repositório Postgres, se a criação for dividida em etapas | Contrato (`IdempotencyKey`) |
| Serviço sem solicitação formal | `servico` inativo ou com `aceita_solicitacao_formal = false` no catálogo → 422 no campo `servico` | `config/dominio/servicos.json` (#12) |
| Reabertura | `protocolo_origem` do próprio usuário em `cancelada_por_decurso`; caso contrário, 422 com a mesma mensagem | Contrato 1.3.0 (L05); RN03 |
| Posse | Protocolo ou anexo de outro usuário, inexistente ou com formato inválido → 404 (o caminho não é validado com 400, porque a operação não documenta 400) | Contrato (`NaoEncontrado`); RNF-SEG-09 |
| Situação pública | O domínio converte todo estado interno; a linha do tempo começa no recebimento (`criada_em`) e junta eventos seguidos com a mesma situação pública; `atualizada_em` = horário do último evento público; textos fixos | ADR-006; docs/01 §10.2 |
| 409 do solicitante | `conflito_para_solicitante()` troca `situacao_atual` pela situação pública e o `detail` por um texto fixo | ADR-006, decisão 4 |
| Pendências públicas | Só em `aguardando_complementacao`, só do último pedido **humano** e só se ele for do ciclo atual (registrado depois da última entrada em `aguardando_complementacao`); sem `FUNDAMENTACAO_INSUFICIENTE` | ADR-007; docs/01 §10.2 |
| Prazo | Data (em Cuiabá) da última entrada em `aguardando_complementacao` + dias corridos do catálogo (`prazos.complementacao` se existir; senão os campos comuns). Fonte só quando não é simulação | ADR-007 |
| Resposta publicada | Só aparece com a situação interna `respondida` e só com os campos públicos; pendências internas filtradas | RF10, RN08 |
| Texto livre | Descrição e campos vão ao repositório só como `bytes` do `Cifrador`. Nenhum log leva texto livre, CPF ou nome de arquivo | Decisão da Gabriele; RNF-SEG-05 |
| Auditoria da criação | Evento `solicitacao.transicao` (`de = null`, `para = recebida`) na mesma cadeia de hash da #29 | RF12; `TipoEventoAuditoria` |
| Upload | `multipart/form-data` lido com a biblioteca padrão: o `python-multipart` não está nas dependências de produção (ADR-001) | ADR-001 |
| Ambiente publicado | Persistência em memória ou `CifradorDeTeste` em `preview`/`producao` → as rotas respondem 503 `servico-indisponivel` e a API continua no ar | Padrão da #26 |

## Matriz critério → teste → resultado
| Critério | Teste | Resultado |
|---|---|---|
| POST cria protocolo `SEPLAG-AAAA-NNNNNN` | `test_protocolo_tem_formato_e_sequencia_por_ano`, `test_criar_201_com_location_e_corpo_do_contrato` | Passou |
| Unicidade sob concorrência (40 threads) e virada de ano em Cuiabá | `test_protocolos_unicos_com_criacoes_simultaneas`, `test_virada_de_ano_segue_o_fuso_de_cuiaba` | Passou |
| Idempotência: repetição (200 + `Idempotency-Replayed`), corpo divergente (409), chave por dono, concorrência (30 threads com dois corpos) | `test_mesma_chave_*`, `test_repeticao_idempotente_200_com_cabecalho`, `test_mesma_chave_simultanea_cria_uma_so`, `test_corrida_entre_validacao_e_gravacao_*` | Passou |
| Upload ≤ 4 MB (exato passa, +1 byte → 413), teto de leitura, *magic bytes* falsos com extensão certa → 422, nome malicioso saneado | `test_limite_exato_de_4_mb*`, `test_corpo_acima_do_teto_*`, `test_conteudo_falso_ou_extensao_trocada_e_recusado`, `test_nome_malicioso_e_saneado`, `test_tipo_nao_permitido_422` | Passou |
| GET minhas e detalhe só do dono (outro → 404) | `test_detalhe_so_do_dono*`, `test_listar_minhas_so_do_dono*` | Passou |
| Tabela do §10.2 = código (lida do Markdown) e enum = contrato | `test_mapa_igual_a_tabela_do_paragrafo_10_2_e_cobre_todo_o_enum`, `test_enums_iguais_ao_contrato` | Passou |
| Nenhuma resposta 2xx do solicitante contém estado interno (11 estados) | `test_nenhuma_resposta_2xx_do_solicitante_contem_estado_interno` | Passou |
| Reprovação não aparece na linha do tempo nem no horário | `test_reprovacao_nao_aparece_na_linha_do_tempo`, `test_estado_interno_nunca_sai_e_horario_nao_revela_movimento` | Passou |
| 409 convertido (`situacao_atual` e `detail` públicos) | `test_conflito_convertido_nunca_cita_estado_interno` (11 casos), `test_conflito_da_maquina_convertido_para_o_solicitante` | Passou |
| Pendências públicas (sem `FUNDAMENTACAO_INSUFICIENTE`, só último pedido humano, só no ciclo atual) e prazo com fonte | `test_pendencias_*`, `test_pedido_humano_de_ciclo_anterior_nao_reaparece`, `test_pendencias_e_resposta_publica_validam_contra_o_contrato` | Passou |
| 401 / 403 (`sem-permissao` e `aceite-pendente`) / 503 nas 7 rotas | `test_401_sem_token`, `test_403_sem_papel_e_com_aceite_pendente`, `test_503_sem_persistencia`, `test_preparar_recusa_*`, `test_app_em_preview_*` | Passou |
| CPF e texto livre fora dos logs e das respostas de erro | `test_cpf_e_texto_livre_nunca_vao_ao_log`, `test_logs_sem_texto_livre_nem_cpf`, `test_422_da_descricao_nao_ecoa_cpf`, `test_texto_livre_so_cifrado_no_armazenamento` | Passou |
| `exige(solicitacao:propria)` em todas as rotas novas | `test_api_conformidade_rbac.py::test_rotas_da_api_seguem_o_x_permissao_do_contrato` | Passou |
| Original em `bronze.arquivo` | Repositório Postgres pendente (PR #86) | Pendente |

Os testes com threads usam `threading.Barrier` e não dependem de tempo; foram repetidos 8 vezes seguidas sem falha. Os 266 testes da rodada de QA rodaram 5 vezes seguidas sem falha (266 passed em cada).

## Rodada de QA adversarial (Tânia Moraes)
Três arquivos novos, 266 testes, sem rede nem banco: `tests/unit/test_api_multipart_adversarial.py`, `tests/unit/test_dominio_anexos_adversarial.py` e `tests/unit/test_api_solicitacoes_qa.py`. A matriz de `docs/testes/matriz.md` lista cada critério.

Bugs achados por teste que falhava primeiro e corrigidos com o mínimo:

| # | Bug | Reprodução | Correção |
|---|---|---|---|
| 1 | `Content-Length` com dígito Unicode (`²`, `①`) passava em `str.isdigit()` e estourava `ValueError` em `int()`: 500 em vez de seguir o fluxo | `test_content_length_estranho_nao_derruba_e_o_fluxo_decide[²]` | `src/seplag_ia/api/multipart.py` (`ler_corpo_limitado`): só ASCII decimal conta, com `strip()` |
| 2 | JSON com aninhamento absurdo (`[[[...]]]`, 100 mil níveis) estourava `RecursionError` em `json.loads`: 500 em vez de 422 | `test_json_profundamente_aninhado_nao_derruba_com_500` | `src/seplag_ia/dominio/anexos.py` (`_json_valido`): captura `RecursionError` |
| 3 | Duas partes `arquivo` no mesmo envio: a primeira valia e a segunda sumia em silêncio (o usuário achava que enviou os dois) | `test_dois_arquivos_no_campo_arquivo_sao_recusados` | `src/seplag_ia/api/multipart.py` (`extrair_arquivo`): segunda parte → 400 `requisicao-invalida` |

Comportamentos verificados e mantidos (documentados nos testes): o delimitador `CRLF--boundary` dentro do conteúdo encerra a parte, como manda a RFC 7578; espaço depois do boundary (LWSP) é 400, mais estrito que a RFC e sem efeito para clientes reais; PNG, JPG e áudio só têm a assinatura inicial conferida (conteúdo malicioso depois do cabeçalho válido não é detectável sem decodificar a imagem, e o arquivo nunca é executado nem servido com tipo de renderização: o download usa `application/octet-stream`, `attachment` e `nosniff`).

## Comandos e saídas
```
$ python scripts/verificar_segredos.py --todos
ok: 173 arquivo(s) sem segredos
$ ruff check . && ruff format --check .
All checks passed!
152 files already formatted
$ python scripts/validar_contratos.py
contratos ok
$ pytest -q --cov
dominio/solicitacoes.py 99% · dominio/solicitacoes_memoria.py 100% · dominio/situacao_publica.py 100%
dominio/anexos.py 99% · dominio/catalogo.py 100% · core/seguranca/cifragem.py 100%
TOTAL 99%
1508 passed, 17 skipped (cobertura total 99,75%; anexos, solicitações e memória a 100%)
```

## Pendências
- Repositório Postgres (`TODO(#28)`) quando o PR #86 for mergeado. O histórico do banco tem a linha do recebimento com `de = NULL`; o `RegistroHistorico` de hoje não aceita `de` nulo. O repositório pode pular essa linha, porque a linha do tempo já começa em `criada_em`.
- `solicitacoes_complementar` e `solicitacoes_cancelar` não estão no critério da #28 nem têm issue própria; o 409 delas já tem a conversão pronta (`conflito_para_solicitante`).
- Cifrador real (`TODO(#37)`), rate limit de upload (`TODO(#38)`) e posse de `conversa_id` (`TODO(#30)`).
