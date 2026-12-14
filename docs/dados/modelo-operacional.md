# Modelo operacional do banco

Guia para quem vai ler ou gravar nas tabelas dos schemas `app` e `audit` (e em `bronze.arquivo`). Tipos, restrições e descrições ficam nas migrações `db/migrations/V2026121218*__dados_*.sql`; o diagrama está em [`docs/02`](../02-arquitetura-e-fluxogramas.md) §15.

## Migrações

| Arquivo | Conteúdo |
|---|---|
| `..1800__dados_schemas_e_funcoes` | 8 schemas, domínios e funções comuns |
| `..1801__dados_identidade` | usuário, papéis, sessões, refresh tokens, códigos por e-mail (inclusive os desafios fictícios, sem destinatário, #143), limite de requisições, consentimentos |
| `..1802__dados_conversas` | conversas, mensagens, citações, feedback |
| `..1803__dados_solicitacoes` | protocolo, transições, solicitações, histórico, pedidos de complementação, anexos, respostas, relatórios, revisões, notificações, idempotência |
| `..1804__dados_auditoria` | eventos com cadeia de hash, execuções do agente, chamadas de ferramenta e de LLM |
| `..1805__dados_papeis_permissoes` | papéis e permissões de `docs/01` §5 |
| `..1806__dados_papel_aplicacao` | papel `seplag_app` e os direitos dele |
| `V202612141000__dados_controle_processamento` | trava e checkpoint do processamento automático da solicitação (#148) |

Todas as tabelas e colunas estão no [dicionário de dados](dicionario.md); os termos, no [glossário](glossario.md); o caminho dos dados, na [linhagem](linhagem.md).

Outras camadas: acervo (`silver`, `quarentena`) em [`acervo.md`](acervo.md), gold em [`gold.md`](gold.md) e [`metricas.md`](metricas.md), e qualidade em [`qualidade.md`](qualidade.md). As tabelas de `rag` virão com a issue do Squad IA.
O acervo (`silver`, `quarentena`) está descrito em [`acervo.md`](acervo.md) e a qualidade, em [`qualidade.md`](qualidade.md). As tabelas de `rag` e `gold` virão com as issues de cada camada.
Outras camadas: acervo em [`acervo.md`](acervo.md) e gold em [`gold.md`](gold.md). As tabelas de `rag` e `qualidade` virão com as issues de cada camada.
O acervo (`silver` e `quarentena`) e o índice da busca (`rag`) estão em [`acervo.md`](acervo.md). As tabelas de `gold` e `qualidade` virão com as issues de cada camada.

## O que o banco faz sozinho

| Regra | Como usar |
|---|---|
| **Protocolo (RN01)** | Não informe `protocolo` no `INSERT`: o banco gera e devolve com `RETURNING protocolo`. O ano segue o fuso America/Cuiaba. Criações simultâneas no mesmo ano esperam umas pelas outras até o fim da transação, então mantenha essa transação curta. |
| **Identificação da solicitação** | Protocolo, dono, serviço, data de criação, origem da reabertura e `idempotency_key` não mudam depois do `INSERT`. |
| **Resposta gravada** | Em `app.dicionario_resposta`, só `situacao` e `publicado_em` mudam. A versão não nasce aprovada: só passa a `aprovada` vindo de `aguardando_revisao`, e a `respondida` vindo de `aprovada`. A data de publicação não muda depois de gravada. O banco **não** confere se há decisão em `app.revisao`: isso é da aplicação. Para corrigir o conteúdo, grave outra versão, que passa por nova revisão (RN08, RN10). |
| **Situação da solicitação** | Começa em `recebida`. Mudança fora de `app.transicao_permitida` dá erro `check_violation` (23514). |
| **Situação do relatório** | Começa em `aguardando_revisao`. Mudança fora de `app.transicao_relatorio_permitida` dá erro 23514. `versao_atual`, `filtros` e período só mudam se o relatório ficar em `aguardando_revisao`, e relatório aprovado não aceita versão nova. Grave o texto em `app.relatorio_versao` antes: sem ele, o relatório não é aprovado. |
| **Auditoria** | O domínio calcula `sequencia`, `canonico`, `hash_anterior` e `hash`; o banco confere tudo e recusa com erro 23000 o evento que não continua a cadeia. `UPDATE`, `DELETE` e `TRUNCATE` dão erro 42501. `SELECT audit.verificar_cadeia()` devolve nulo se a cadeia está íntegra. |
| **Histórico** | `app.historico_situacao` não aceita `DELETE`, e o único campo que pode mudar é `motivo`, para anonimização. |
| **Arquivo original** | `bronze.arquivo` confere tamanho e SHA-256 e não aceita `UPDATE`. O hash é único **por origem** (`anexo` ou `acervo`): use `ON CONFLICT (sha256, origem_dado) DO NOTHING` e, ao reaproveitar, filtre pela origem. Original do acervo não pode ser apagado. |
| **`atualizado_em`** | Atualizado por trigger. |

## Com que papel a API se conecta

A API deve usar o papel `seplag_app`, que não é dono das tabelas. Em `audit.evento` ele só insere e lê, e por não ser dono não consegue desligar os triggers. O dono fica para as migrações.

`seplag_app` não faz login. Crie um usuário de login para a API **por SQL** (`CREATE ROLE ... LOGIN`), com o mesmo usuário que rodou as migrações e com a senha fora do repositório. Depois, dê o papel a ele. No Neon, não use o usuário criado pelo console: ele recebe direito de escrita em todas as tabelas, inclusive na auditoria.

```sql
GRANT seplag_app TO <usuario_de_login>;
```

Em várias tabelas, `seplag_app` só altera as colunas que mudam de fato (lista em `..1806`). Um `UPDATE` que cite outra coluna, mesmo sem mudar o valor, dá erro 42501. A sequência de protocolos também é só leitura: só o trigger gera números.

Tabela nova que a API use precisa de `GRANT` na própria migração, e schema novo, de `GRANT USAGE`: sem eles, a API recebe erro 42501. `REFRESH MATERIALIZED VIEW` só funciona para o dono. Enquanto a API se conectar com o dono do banco, esta proteção não vale.

## O que fica com a aplicação

- **Histórico:** grave `app.historico_situacao` na mesma transação da mudança de situação, **inclusive o registro inicial** (de nulo para `recebida`) ao criar a solicitação. A regra DQ08 da qualidade falha quando o último histórico difere da situação. O banco não grava por você, porque não conhece o ator nem o motivo. Ele só recusa transições inválidas.
- **Gravar auditoria:** siga esta ordem, na mesma transação.
  1. `SELECT pg_advisory_xact_lock(7300000002)`. Sem a trava, duas transações leem o mesmo último evento e uma delas falha.
  2. Leia o último evento, calcule o próximo e faça o `INSERT`.

  A trava dura até o commit e bloqueia toda outra gravação de auditoria. Por isso, deixe a auditoria por último, não chame LLM nem e-mail dentro da transação e use `READ COMMITTED`.
- **Concorrência (solicitação e relatório):** `UPDATE app.solicitacao SET ..., versao = versao + 1 WHERE id = :id AND versao = :esperada`. Zero linhas alteradas significa conflito. No relatório, `versao` é este contador e `versao_atual` é o número do texto em vigor.
- **Segregação de funções (RN10):** compare o revisor com `dicionario_resposta.editado_por` da versão atual. Nas versões geradas pela IA:
  - com orientação humana, grave quem orientou;
  - **sem orientação, copie o valor da versão anterior.** Senão, quem editou uma versão poderia regerar e aprovar a seguinte;
  - nulo significa que ninguém editou nenhuma versão.
- **Complementação:** cada pedido é uma linha de `app.pedido_complementacao`, gravada na mesma transação da mudança para `aguardando_complementacao`. `ator_id` nulo significa pedido do sistema, que não vai ao solicitante. A resposta dele vai para `resposta_cifrado` do mesmo pedido. Não reescreva pedido já respondido, a não ser na anonimização: o banco não impede.
- **Reabertura (RN03):** `app.solicitacao.protocolo_origem` guarda o **id** da solicitação de origem, não o texto do protocolo. Conferir dono e situação da origem é da aplicação.
- **Ordem das mensagens:** ordene `app.mensagem` por `ordem`, não por `criado_em`.
- **Idempotência (RF12):** `app.idempotencia` guarda o hash do corpo. `app.solicitacao.idempotency_key` é a última barreira contra solicitação duplicada.
- **Dados pessoais:** grave cifrados, com os HMAC para busca. Em `motivo`, `justificativa`, `dados`, `entrada` e `saida`, grave só texto mascarado. Nos campos de erro, só o código. Em `dicionario_resposta.conteudo`, CPF, e-mail e telefone vão mascarados. O texto livre do usuário também é cifrado:
  - `app.mensagem.conteudo_cifrado` e `app.solicitacao.descricao_cifrado`;
  - `app.conversa.titulo_cifrado` e `resumo_cifrado`. Título nulo: mostre "Nova conversa";
  - `app.feedback.comentario_cifrado`, com o máximo de 500 caracteres conferido na aplicação;
  - `app.pedido_complementacao.mensagem_cifrado` (texto da equipe) e `resposta_cifrado` (texto do solicitante);
  - `app.solicitacao.campos_cifrado`, um objeto JSON com os campos de texto livre do serviço. Em `campos` ficam só datas, números e opções de lista.

  Se a cifragem é feita na aplicação ou no banco será decidido no ADR de criptografia do Núcleo. Depois de decifrar, mascare antes de enviar ao LLM e nunca copie o texto para logs ou para `gold`.
- **Execuções do agente:** em `audit.execucao_agente`, `alvo` é o tipo do contrato (`chat`, `processar_solicitacao` ou `relatorio_gerencial`) e `alvo_id` é o id da mensagem, da solicitação ou do relatório. `erro` aceita só o código (`^[a-z0-9_.]{1,60}$`), nunca a mensagem. Tempo esgotado é `timeout`, em ferramenta e em LLM.
- **Uma execução por solicitação (#148):** antes de processar, pegue a solicitação com o comando abaixo. Zero linhas significa que outra execução está com ela. A trava vence sozinha se a execução morrer. Ao terminar, libere com `processando_ate = NULL` **e** `processando_execucao_id = :execucao` no `WHERE`. O comando não mexe em `versao`, mas muda `atualizado_em`.

  ```sql
  UPDATE app.solicitacao SET processando_ate = now() + interval '5 minutes', processando_execucao_id = :execucao
  WHERE id = :id AND (processando_ate IS NULL OR processando_ate < now());
  ```
- **Retomada (#148):** `app.processamento_etapa` guarda uma linha por solicitação, rodada, etapa e item (o id do anexo, ou `-`). Reaproveite a linha `concluida` com a mesma `chave_entrada`. Grave sempre com `INSERT ... ON CONFLICT (solicitacao_id, rodada, etapa, item) DO UPDATE`: um `UPDATE` direto da saída pode dar deadlock com o encerramento da solicitação. A saída vai cifrada e some sozinha quando a solicitação chega a uma situação final; a limpeza do fim de cada rodada fica com o workflow. O banco não confere se `execucao_id` existe na auditoria.
- **Chamadas de LLM:** em `audit.chamada_llm`, custo e tokens desconhecidos ficam nulos, nunca zero. Ao somar, avise quantas chamadas estão sem custo, porque `sum()` ignora nulos. `erro` aceita só o nome da classe, e `prompt_versao`, só `nome@1.2.3`.
- **Tamanho da descrição:** o banco não lê o texto cifrado. Confira na aplicação o mínimo de 20 caracteres, sem contar espaços nas pontas.

## Anonimização (LGPD)

Contas com solicitações não são apagadas: anule os campos pessoais de `app.usuario`, preencha `anonimizado_em` e use o status `desativado`. O banco recusa a marcação se sobrar algum dado cifrado, HMAC ou hash de senha. Troque também o `nome_exibicao`, que é obrigatório e o banco não confere.

- **Descrição da solicitação:** é obrigatória. Na anonimização, grave cifrado um texto como `[conteúdo removido a pedido do titular]` e anule `campos_cifrado`.
- **Resposta:** o conteúdo só pode virar `{"removido": true}`, e só pelo dono do banco. A função que a API chamará vem com a #49.
- **Processamento automático:** apague as linhas de `app.processamento_etapa` das solicitações da conta. O banco só limpa as saídas em situação final, e uma solicitação com erro pode ter texto de anexo guardado.
- **Anexos:** excluir uma conversa não apaga os anexos dela. Apague antes as linhas de `app.anexo` sem solicitação e, depois, os arquivos de `bronze.arquivo` que ficaram sem uso.

## Travas do banco (advisory locks)

Cada trava precisa de um número próprio: dois processos com o mesmo número bloqueiam um ao outro. Para uma trava nova, use `73000000` + o número da issue.

| Número | Quem usa |
|---|---|
| 7300000001 | `scripts/migrate.py` |
| 7300000002 | gravação em `audit.evento` |
| 7300000003 | pipeline do acervo |
| 7300000043 | carga dos dados fictícios |
| 7300000045 | `gold.carregar()` |
| 7300000047 | `qualidade.avaliar()` |

## Limitações conhecidas

- **O dono das tabelas ainda pode desligar os triggers** e apagar a auditoria. Por isso a API deve usar o `seplag_app`. O RLS fica para a #37.
- **Ainda há texto em claro:** `historico_situacao.motivo`, `notificacao.texto`, `anexo.nome_arquivo`, `usuario.nome_exibicao`, `revisao.justificativa`, `solicitacao.pendencias`, `pedido_complementacao.pendencias`, `dicionario_resposta.conteudo` e os originais em `bronze.arquivo`. Quais serão cifrados depende do ADR de criptografia.
- `audit.verificar_cadeia()` não percebe a remoção dos últimos eventos. Para isso, guarde o último hash fora do banco.
- A retenção de 5 anos da auditoria ainda não tem rotina: o bloqueio de `DELETE` também vale para ela (#49).
- Ainda não há tabelas para convites, troca de e-mail pendente, pedidos de exclusão, preferências de notificação e de acessibilidade e relatos de acessibilidade.
