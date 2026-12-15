# API do chat (#30): RF06, RF16, RN06

Código: `src/seplag_ia/dominio/conversas*.py` (domínio, memória e Postgres) e `src/seplag_ia/api/conversas.py` (rotas `/v1/conversas` do contrato). Todas exigem `chat:usar`; o `usuario_id` vem sempre do token.

## Rotas

| Operação | Rota | Observação |
|---|---|---|
| `conversas_listar` | `GET /v1/conversas` | Só as do usuário; fixadas primeiro, depois `atualizada_em` desc. `arquivadas=true` volta vazio no MVP (nada arquiva). |
| `conversas_criar` | `POST /v1/conversas` | Corpo opcional (`titulo`, `tags`). 201 com `Location`. Sem título, aparece "Nova conversa" até a 1ª resposta. |
| `conversas_obter` | `GET /v1/conversas/{id}` | De outro usuário ou id inválido → 404 (nunca 403). |
| `conversas_excluir` | `DELETE /v1/conversas/{id}` | 204; mensagens e citações vão em cascata; o anexo fica, sem vínculo. |
| `mensagens_listar` | `GET /v1/conversas/{id}/mensagens` | Ordem de gravação, paginada. `feedback` sempre nulo (RF26 fora do MVP). |
| `mensagens_enviar` | `POST /v1/conversas/{id}/mensagens` | SSE ou JSON, conforme o `Accept` (abaixo). |

Fora do MVP (`docs/05`): `conversas_atualizar` (renomear, fixar, arquivar) e `mensagens_registrar_feedback`.

## Envio de mensagem

1. O domínio (`ServicoConversas.preparar_turno`) confere o limite (20 mensagens por minuto por usuário → 429 com `Retry-After`), o dono da conversa e dos anexos (→ 404) e carrega o histórico e o resumo. Tags: as da mensagem; sem elas, as da conversa (até 3). `gerar_titulo` só quando a conversa ainda não tem título.
2. A API chama o `ServicoChat` da IA (`docs/ia/guia-integracao.md` §1).
3. `ServicoConversas.concluir_turno` grava numa transação a pergunta, a resposta, as citações, o vínculo dos anexos, o título (só se vazio) e o resumo, e atualiza `atualizado_em`. Se a IA falhar, nada é gravado.

- `Accept: text/event-stream`: eventos `inicio` → `delta` (o texto em pedaços de ~80 caracteres, cortados entre palavras) → `citacoes` → `fim`. O `tipo` do JSON é igual ao `event:`. Falha depois do `inicio` vira o evento `erro` com um `Problema` (503 se a IA falhou; 500 genérico, sem detalhe, para erro inesperado). O `ServicoChat` devolve a resposta inteira: o "streaming" é feito pela API.
- Qualquer outro `Accept`: `RespostaAssistente` em JSON; falha da IA → 503 `servico-indisponivel`.
- Erros antes da resposta (401, 403, 404, 422, 429, 503) saem como `problem+json` nos dois casos.
- **Anexos:** só do próprio usuário (de outro → 404). O assistente não lê o conteúdo e não recebe o arquivo; a resposta sai com `oferta_solicitacao = true`, e os anexos aparecem em `Mensagem.anexos` para a web pré-preencher a solicitação.
- **Andamento (#219; RF19, RN11):** "como está meu pedido?" ou um protocolo na mensagem é respondido com a situação pública das solicitações do usuário logado. A API cria a ferramenta T3 por mensagem, com o `usuario_id` do token e o `ServicoSolicitacoes` (a mesma consulta do `GET /v1/solicitacoes`). Protocolo de outra pessoa = protocolo inexistente.
- **Sem evidência (RN06):** a decisão vem da IA (`teve_evidencia = false`, `oferta_solicitacao = true`, `servico_sugerido` quando a tag aceita pedido formal).

## Montagem

- `criar_app(..., servico_conversas=None, servico_chat=None)`. Persistência: Postgres com `DATABASE_URL`, memória sem ela; em `preview`/`producao`, memória ou cifrador de teste deixam as rotas em 503 (mesma regra das solicitações).
- `servico_chat` injetado (testes) é usado direto. Sem ele, com `OPENAI_API_KEY`, o `ServicoChat` é montado na **primeira** mensagem (indexa o acervo Gemini em memória, com cache de embeddings) e reaproveitado; se a montagem falhar, 503 e nova tentativa na próxima mensagem. Sem a chave, só o envio de mensagem responde 503; o resto do chat funciona.
- Auditoria (#218): com banco, cada resposta abre uma linha em `audit.execucao_agente` (`alvo = chat`, `alvo_id` = id da mensagem do assistente) e a fecha com status e custo. As chamadas ao LLM daquela resposta vão para `audit.chamada_llm`, ligadas a ela: é por aí que a gold soma o custo do chat. Sem banco, ou se ele falhar, cada chamada vai para o log JSON e a resposta sai do mesmo jeito. Se a IA falhar, a linha fecha com `erro` e a mensagem não é gravada. A API também loga `assistente_respondeu` (`execucao_id`, número de chamadas e citações). Nada disso tem conteúdo.

## Sigilo e isolamento

- Título, resumo e conteúdo vão cifrados para `titulo_cifrado`, `resumo_cifrado` e `conteudo_cifrado` (`Cifrador`; o real com pgcrypto é a #37).
- Toda consulta do repositório Postgres filtra pelo dono no SQL (`c.usuario_id = %(usuario)s`).
- O limite de 20/min é por instância (memória), como os demais limites do MVP; em várias instâncias da Vercel ele é aproximado.
