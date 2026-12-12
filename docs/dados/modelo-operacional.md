# Modelo operacional do banco

Guia para quem vai ler ou gravar nas tabelas dos schemas `app` e `audit` (e em `bronze.arquivo`). Tipos, restrições e descrições ficam nas migrações `db/migrations/V2026121218*__dados_*.sql`; o diagrama está em [`docs/02`](../02-arquitetura-e-fluxogramas.md) §15.

## Migrações

| Arquivo | Conteúdo |
|---|---|
| `..1800__dados_schemas_e_funcoes` | 8 schemas, domínios e funções comuns |
| `..1801__dados_identidade` | usuário, papéis, sessões, códigos por e-mail, consentimentos |
| `..1802__dados_conversas` | conversas, mensagens, citações, feedback |
| `..1803__dados_solicitacoes` | protocolo, transições, solicitações, histórico, anexos, respostas, relatórios, revisões, notificações, idempotência |
| `..1804__dados_auditoria` | eventos com cadeia de hash, execuções do agente, chamadas de ferramenta e de LLM |
| `..1805__dados_papeis_permissoes` | papéis e permissões de `docs/01` §5 |

As tabelas de `rag`, `silver`, `gold`, `quarentena` e `qualidade` virão com as issues de cada camada.

## O que o banco faz sozinho

| Regra | Como usar |
|---|---|
| **Protocolo (RN01)** | Não informe `protocolo` no `INSERT`: o banco gera e devolve com `RETURNING protocolo`. O ano segue o fuso America/Cuiaba. Criações simultâneas no mesmo ano esperam umas pelas outras até o fim da transação, então mantenha essa transação curta. |
| **Situação da solicitação** | Começa em `recebida`. Mudança fora de `app.transicao_permitida` dá erro `check_violation` (23514). |
| **Auditoria** | Em `audit.evento`, não calcule `sequencia`, `hash_anterior` nem `hash`: o banco preenche. `UPDATE`, `DELETE` e `TRUNCATE` dão erro 42501. `SELECT audit.verificar_cadeia()` devolve nulo se a cadeia está íntegra. |
| **Arquivo original** | `bronze.arquivo` confere tamanho e SHA-256 e não aceita `UPDATE`. Se o hash já existir, reaproveite a linha. |
| **`atualizado_em`** | Atualizado por trigger. |

## O que fica com a aplicação

- **Histórico:** grave `app.historico_situacao` na mesma transação da mudança de situação. O banco não grava por você, porque não conhece o ator nem o motivo. Ele só recusa transições inválidas.
- **Concorrência:** `UPDATE app.solicitacao SET ..., versao = versao + 1 WHERE id = :id AND versao = :esperada`. Zero linhas alteradas significa conflito.
- **Segregação de funções (RN10):** compare o revisor com `dicionario_resposta.editado_por` da versão atual. O campo também é preenchido quando a IA gera a minuta com orientação humana.
- **Idempotência (RF12):** `app.idempotencia` guarda o hash do corpo. `app.solicitacao.idempotency_key` é a última barreira contra solicitação duplicada.
- **Dados pessoais:** cifre e calcule os HMAC na aplicação antes de gravar. Em `motivo`, `dados`, `entrada`, `saida` e `erro`, grave só texto mascarado.

## Anonimização (LGPD)

Contas com solicitações não são apagadas: anule os campos pessoais de `app.usuario`, preencha `anonimizado_em` e use o status `desativado`. O banco recusa a marcação se sobrar algum dado cifrado, HMAC ou hash de senha. Troque também o `nome_exibicao`, que é obrigatório e o banco não confere.
