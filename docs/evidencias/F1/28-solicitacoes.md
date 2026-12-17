# Evidências da issue #28: solicitações (protocolo, idempotência, anexos e consulta), parte sem banco

Data: 2026-12-13 · Branch: `feat/nucleo/28-solicitacoes` (a partir de `origin/develop`, `5bc3307`, contrato 1.3.0) · Linux, Python 3.12. Dados fictícios: usuários criados em memória (`tests/unit/apoio_auth.py::entrar_como`), CPF de teste gerado com dígitos válidos, arquivos sintéticos.

Escopo: domínio, API e testes com persistência **em memória**. O repositório Postgres (`app.solicitacao`, `app.idempotencia`, `app.anexo`, `bronze.arquivo`) depende do PR #86 do Squad Dados, ainda não mergeado (`# TODO(#28)` em `dominio/solicitacoes_portas.py`). O PR usa "Parte de #28".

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
| Texto livre | Descrição e campos vão ao repositório só como `bytes` do `Cifrador`. Nenhum log leva texto livre, CPF ou nome de arquivo | Decisão do Squad Núcleo; RNF-SEG-05 |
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

Comportamentos verificados e mantidos (documentados nos testes): o delimitador `CRLF--boundary` seguido de CRLF ou `--` dentro do conteúdo encerra a parte, como manda a RFC 7578 (uma linha que só começa com o boundary não encerra); espaço ou tab depois do boundary (*transport padding*) é aceito, como na RFC; PNG, JPG e áudio só têm a assinatura inicial conferida (conteúdo malicioso depois do cabeçalho válido não é detectável sem decodificar a imagem, e o arquivo nunca é executado nem servido com tipo de renderização: o download usa `application/octet-stream`, `attachment` e `nosniff`).

## Correções da revisão (revisor + segurança)

| # | Item | Correção | Regressão |
|---|---|---|---|
| 1 | Multipart DoS | Até 5 partes, 4 KiB de cabeçalho por parte, 16 KiB no total e 1 KiB de `Content-Type`, conferidos antes do `HeaderParser`; `extrair_arquivo` e `enviar_anexo` no threadpool | `test_*_rapido` (< 0,5 s), `test_limite_de_partes_e_de_cabecalhos`, `test_upload_roda_parsing_e_validacao_no_threadpool` |
| 2 | Reuso de anexo | Só reaproveita anexo idêntico **solto**; vinculado gera anexo novo com o nome novo e reusa o blob pelo SHA-256 (no Postgres, `bronze.arquivo` com `ON CONFLICT (sha256)`) | `test_mesmo_arquivo_em_duas_solicitacoes_*` (domínio e API, 201 nas duas) |
| 3 | Paginação | `listar_do_usuario(usuario_id, situacoes_internas, limite, deslocamento) -> (itens, total)`; filtro público vira estados internos (mapa invertido); histórico em lote | `test_listagem_pagina_no_repositorio_e_carrega_historico_em_lote` |
| 4 | Pedido x transição | Invariante documentada (mesma transação); o pedido exibido precisa ser posterior à última **saída** de `aguardando_complementacao` (`<=` conta como ciclo antigo) | `test_pedido_no_mesmo_instante_ou_antes_da_entrada_aparece`, `test_pedido_do_ciclo_antigo_com_horario_empatado_ou_invertido_nao_reaparece` |
| 5 | `campos` | Até 50, chave de 1 a 64, texto até 1000; aninhado já era 422 (no contrato desde a 1.4.0, #110) | `test_criar_422_por_campo`, `test_campos_no_limite_passam` |
| 6 | Arquivo grande | `solicitacoes_modelos.py`, `solicitacoes_portas.py` e `solicitacoes.py` (reexporta) | Suíte inteira sem mudança de import |
| 7 | `anexos.py` | Regex compilada de controle; teto de 10 000 entradas no ZIP (EOCD antes do diretório central e contagem real depois); validação no threadpool | `test_zip_com_mais_de_10_mil_*`, `test_eocd_*`, `test_texto_com_controle_*` |
| 8 | `correlation_id` | Vai de `core.correlacao` ao evento de auditoria da criação | `test_criacao_leva_o_correlation_id_ao_evento_de_auditoria` |
| 9 | Boundary prefixo | Delimitador só com padding + CRLF/`--` depois | `test_linha_do_conteudo_que_comeca_com_o_boundary_*`, `test_upload_via_api_com_linha_parecida_com_o_boundary` |
| 10 | Macro | `vbaProject*.bin`, `vbaData.xml` e entradas em `activeX/` em DOCX/XLSX → 422 com mensagem própria (só nomes do ZIP, sem descompactar) | `test_office_com_macro_*` |
| 11 | `ftyp` | Recusa marcas exclusivas de vídeo/QuickTime (`qt  `, `mp41`, `avc1`...); `mp42`/`isom` são genéricas e aceitas (lista: `M4A `, `M4B `, `mp42`, `isom`, `dash`); só `.m4a` | `test_m4a_so_com_marca_de_audio`, `test_mp4_de_video_ou_extensao_mp4_*` |
| 12 | CSV fora de UTF-8 | 422 "Salve o CSV como UTF-8 e envie de novo." | `test_csv_fora_de_utf8_*`, `test_csv_latin1_via_api_*` |
| 13 | `atualizada_em` | Maior entre último evento público, pedido exibido e resposta exibida | `test_atualizada_em_considera_pedido_e_resposta_exibidos` |
| 14 | Idempotência no Postgres | Docstring de `criar`: `INSERT ... ON CONFLICT` em `app.idempotencia` antes do protocolo, 409 `em-andamento` com `Retry-After`, retenção ≥ 24 h (`TODO(#28)`) | Documentação |
| 15 | `"a.PDF "` | `strip()` antes da extensão | `test_espacos_nas_pontas_nao_derrubam_a_extensao` |
| 16 | Ambiente | `VERCEL`/`VERCEL_ENV` sem `AMBIENTE` → `ErroConfiguracao` | `test_config_na_vercel_*`, `test_criar_app_na_vercel_sem_ambiente_falha_ao_subir`; testes da #26 passando |
| 17 | Cifrador | `seguro_para_producao` na porta (`CifradorDeTeste` = False); a API confere o atributo (ausente ou não `True` → 503) | `test_preparar_recusa_memoria_e_cifrador_de_teste_*` |
| 18 | RN03 | Reabrir o mesmo protocolo mais de uma vez é permitido (decisão da líder); clique duplo coberto pela idempotência | `test_reabrir_o_mesmo_protocolo_mais_de_uma_vez_e_permitido` |
| 19 | Descrição | `DESCRICAO_MINIMA_CARACTERES` no domínio, contada como o `minLength` (sem strip); só espaços é regra à parte com a mesma mensagem (`TODO(#44)`: ler de `regras.json` quando o PR #99 entrar) | `test_descricao_minima_igual_ao_min_length_do_contrato`, `test_descricao_conta_como_o_contrato_sem_strip` |

Ajustes da 2ª rodada: `AMBIENTE` derivado do `VERCEL_ENV` (contradição, valor desconhecido ou `VERCEL` sem `VERCEL_ENV` → `ErroConfiguracao`; testes `test_ambiente_derivado_do_vercel_env`, `test_vercel_*`, `test_fora_da_vercel_nada_muda`), ActiveX e `vbaData.xml` recusados (`test_office_com_macro_*`), `Content-Disposition` duplicado na mesma parte → 400 (`test_content_disposition_duplicado_na_parte_e_400`).

### Risco residual: objeto OLE embutido
DOCX/XLSX com `oleObject*.bin` (objeto embutido, como uma planilha dentro de um documento) **continuam aceitos**: são comuns em documentos legítimos, e recusá-los barraria anexos reais. Um objeto OLE pode carregar conteúdo ativo que só roda se a pessoa abrir o arquivo no Office e ativar o objeto. Mitigação: o sistema nunca abre nem executa o arquivo; o download sai como `application/octet-stream`, `attachment` e `nosniff`. **Recomendação para a equipe:** abrir anexos no **Modo de Exibição Protegido** do Office (padrão para arquivos baixados) e não ativar objetos embutidos nem conteúdo. Não existe `docs/seguranca/ameacas.md` no repositório; quando o modelo de ameaças for criado, este risco deve ir para lá.

## Comandos e saídas
```
$ python scripts/verificar_segredos.py --todos
ok: 178 arquivo(s) sem segredos
$ ruff check . && ruff format --check .
All checks passed!
157 files already formatted
$ python scripts/validar_contratos.py
contratos ok
$ pytest -q --cov
dominio/solicitacoes*.py 100% · dominio/situacao_publica.py 100% · dominio/anexos.py 100%
api/multipart.py 100% · api/solicitacoes.py 100% · core/config.py 100% · core/seguranca/cifragem.py 100%
TOTAL 99%
1649 passed, 17 skipped (após a 2ª rodada)
$ for i in 1 2 3 4 5; do pytest -q -k "rapido or simultane or corrida or threadpool or ..."; done
12 passed (5 de 5 rodadas; 20 mil parâmetros em 0,01 s)
```

## Pendências
- Repositório Postgres (`TODO(#28)`) quando o PR #86 for mergeado. O histórico do banco tem a linha do recebimento com `de = NULL`; o `RegistroHistorico` de hoje não aceita `de` nulo. O repositório pode pular essa linha, porque a linha do tempo já começa em `criada_em`.
- `solicitacoes_complementar` e `solicitacoes_cancelar` não estão no critério da #28 nem têm issue própria; o 409 delas já tem a conversão pronta (`conflito_para_solicitante`).
- Cifrador real (`TODO(#37)`), rate limit de upload (`TODO(#38)`) e posse de `conversa_id` (`TODO(#30)`).
