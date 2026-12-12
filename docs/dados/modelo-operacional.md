# Modelo operacional do banco

Guia para quem vai ler ou gravar nas tabelas dos schemas `app` e `audit` (e em `bronze.arquivo`). Tipos, restrições e descrições ficam nas migrações `db/migrations/V2026121218*__dados_*.sql`; o diagrama está em [`docs/02`](../02-arquitetura-e-fluxogramas.md) §15.

## Migrações

| Arquivo | Conteúdo |
|---|---|
| `..1800__dados_schemas_e_funcoes` | 8 schemas, domínios e funções comuns |
| `..1801__dados_identidade` | usuário, papéis, sessões, refresh tokens, códigos por e-mail, limite de requisições, consentimentos |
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
| **Auditoria** | O domínio calcula `sequencia`, `canonico`, `hash_anterior` e `hash`; o banco confere tudo e recusa com erro 23000 o evento que não continua a cadeia. `UPDATE`, `DELETE` e `TRUNCATE` dão erro 42501. `SELECT audit.verificar_cadeia()` devolve nulo se a cadeia está íntegra. |
| **Histórico** | `app.historico_situacao` não aceita `DELETE`, e o único campo que pode mudar é `motivo`, para anonimização. |
| **Arquivo original** | `bronze.arquivo` confere tamanho e SHA-256 e não aceita `UPDATE`. Se o hash já existir, reaproveite a linha. |
| **`atualizado_em`** | Atualizado por trigger. |

## O que fica com a aplicação

- **Histórico:** grave `app.historico_situacao` na mesma transação da mudança de situação. O banco não grava por você, porque não conhece o ator nem o motivo. Ele só recusa transições inválidas.
- **Gravar auditoria:** siga esta ordem, na mesma transação.
  1. `SELECT pg_advisory_xact_lock(7300000002)`. Sem a trava, duas transações leem o mesmo último evento e uma delas falha.
  2. Leia o último evento, calcule o próximo e faça o `INSERT`.

  A trava dura até o commit e bloqueia toda outra gravação de auditoria. Por isso, deixe a auditoria por último, não chame LLM nem e-mail dentro da transação e use `READ COMMITTED`.
- **Concorrência:** `UPDATE app.solicitacao SET ..., versao = versao + 1 WHERE id = :id AND versao = :esperada`. Zero linhas alteradas significa conflito.
- **Segregação de funções (RN10):** compare o revisor com `dicionario_resposta.editado_por` da versão atual. Nas versões geradas pela IA:
  - com orientação humana, grave quem orientou;
  - **sem orientação, copie o valor da versão anterior.** Senão, quem editou uma versão poderia regerar e aprovar a seguinte;
  - nulo significa que ninguém editou nenhuma versão.
- **Ordem das mensagens:** ordene `app.mensagem` por `ordem`, não por `criado_em`.
- **Idempotência (RF12):** `app.idempotencia` guarda o hash do corpo. `app.solicitacao.idempotency_key` é a última barreira contra solicitação duplicada.
- **Dados pessoais:** cifre e calcule os HMAC na aplicação antes de gravar. Em `motivo`, `dados`, `entrada`, `saida` e `erro`, grave só texto mascarado. Em `dicionario_resposta.conteudo`, CPF, e-mail e telefone vão mascarados. `descricao` e `campos` da solicitação e `conteudo` das mensagens podem trazer dado pessoal digitado pelo usuário, hoje em claro: mascare antes de enviar ao LLM e nunca os copie para logs ou para `gold`.

## Anonimização (LGPD)

Contas com solicitações não são apagadas: anule os campos pessoais de `app.usuario`, preencha `anonimizado_em` e use o status `desativado`. O banco recusa a marcação se sobrar algum dado cifrado, HMAC ou hash de senha. Troque também o `nome_exibicao`, que é obrigatório e o banco não confere.

- **Descrição da solicitação:** exige 20 caracteres sem contar espaços nas pontas. Na anonimização, use um texto como `[conteúdo removido a pedido do titular]`.
- **Anexos:** excluir uma conversa não apaga os anexos dela. Apague antes as linhas de `app.anexo` sem solicitação e, depois, os arquivos de `bronze.arquivo` que ficaram sem uso.

## Limitações conhecidas

- **O dono das tabelas pode desligar os triggers** e apagar a auditoria. A API deve usar um papel que não seja dono, com apenas `INSERT` e `SELECT` em `audit.evento`. Fica para a #37, junto com o RLS.
- `audit.verificar_cadeia()` não percebe a remoção dos últimos eventos. Para isso, guarde o último hash fora do banco.
- A retenção de 5 anos da auditoria ainda não tem rotina: o bloqueio de `DELETE` também vale para ela (#49).
- Ainda não há tabelas para convites, troca de e-mail pendente, pedidos de exclusão e preferências de notificação.
