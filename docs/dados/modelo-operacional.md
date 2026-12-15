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
| `V202612150200__dados_ajustes_revisao_86` | desafio fictício sem uso e `UPDATE` por coluna em `app.otp`, texto de comentário (#151) |
| `V202612150300__dados_origem_resposta` | `app.mensagem.resposta_do_sistema`, para o andamento no chat não contar como lacuna do acervo (#222) |

Todas as tabelas e colunas estão no [dicionário de dados](dicionario.md); os termos, no [glossário](glossario.md); o caminho dos dados, na [linhagem](linhagem.md).

Outras camadas: acervo (`silver`, `quarentena`) e índice da busca (`rag`) em [`acervo.md`](acervo.md), gold em [`gold.md`](gold.md) e [`metricas.md`](metricas.md), e qualidade em [`qualidade.md`](qualidade.md). Medições: [`desempenho.md`](desempenho.md).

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
- **Retomada (#148):** `app.processamento_etapa` guarda uma linha por solicitação, rodada, etapa e item (o id do anexo, ou `-`). Reaproveite a linha `concluida` com a mesma `chave_entrada`. Grave sempre com `INSERT ... ON CONFLICT (solicitacao_id, rodada, etapa, item) DO UPDATE`: um `UPDATE` direto da saída pode dar deadlock com o encerramento da solicitação. Se a mesma transação também altera `app.solicitacao` (para liberar a trava, por exemplo), altere a solicitação antes da etapa, pelo mesmo motivo. A saída vai cifrada e some sozinha quando a solicitação chega a uma situação final; a limpeza do fim de cada rodada fica com o workflow. O banco não confere se `execucao_id` existe na auditoria.
- **Chamadas de LLM:** em `audit.chamada_llm`, custo e tokens desconhecidos ficam nulos, nunca zero. Ao somar, avise quantas chamadas estão sem custo, porque `sum()` ignora nulos. `erro` aceita só o nome da classe, e `prompt_versao`, só `nome@1.2.3`.
- **Tamanho da descrição:** o banco não lê o texto cifrado. Confira na aplicação o mínimo de 20 caracteres, sem contar espaços nas pontas.

## Convites, preferências e relatos

- **Convite (RF23):** grave só o SHA-256 do token, em hexadecimal. Vale por 72 horas, e cada e-mail tem no máximo um convite pendente.
  - **Validade:** use o relógio do banco. No `INSERT`, omita `enviado_em` e `expira_em`. Calculada na aplicação, a validade pode passar de 72 horas por milissegundos e ser recusada.
  - **Reenviar:** no mesmo `UPDATE`, troque `token_hash` e grave `enviado_em = now()` e `expira_em = now() + interval '72 hours'`. O link anterior deixa de valer.
  - **Aceitar:** numa transação só, busque com `SELECT ... WHERE token_hash = ... FOR UPDATE`, ative a conta e grave `situacao = 'aceito'` com o `usuario_id`. Sem o `FOR UPDATE`, um link trocado por reenvio nesse intervalo ainda seria aceito. O banco recusa convite vencido ou já encerrado; a API responde 404 nos dois casos.
  - **Vencido:** trate `expira_em <= now()` como expirado em toda leitura e filtro. A rotina diária só muda a situação depois. Para convidar de novo o mesmo e-mail antes disso, reenvie o convite ou marque-o como `expirado`.
  - **Perfis:** não mudam depois do envio. Cancele e convide de novo.
- **Preferências de aviso (RF21):** uma linha por evento. Evento sem linha vai por e-mail. O banco recusa desligar `codigo_2fa`, e o contrato manda **ignorar** esse valor: descarte-o antes de gravar.
- **Preferências de acessibilidade (RF27):** sem linha, valem os padrões. Podem sugerir uma deficiência: nunca use no painel, em log, na auditoria nem em tela da equipe.
- **Relato de acessibilidade:** mascare e depois cifre o texto. Confira na aplicação o tamanho de 10 a 2000 caracteres, que o banco não vê. Não grave conta, sessão, IP nem o `correlation_id` do próprio envio: em `codigo_suporte` vai só o que a pessoa escolheu mandar. A API não pode mudar nem apagar o texto: se um dado pessoal escapar da máscara, quem administra o banco apaga a linha com o usuário dono das tabelas.

## Anonimização (LGPD)

Contas com solicitações não são apagadas: anule os campos pessoais de `app.usuario`, preencha `anonimizado_em` e use o status `desativado`. `seplag_ia.dados.titular.anonimizar_titular()` faz isso e tudo o que está abaixo, numa transação. O banco recusa a marcação se sobrar algum dado cifrado, HMAC ou hash de senha. Troque também o `nome_exibicao`, que é obrigatório e o banco não confere.

- **Descrição da solicitação:** é obrigatória. Na anonimização, grave cifrado um texto como `[conteúdo removido a pedido do titular]` e anule `campos_cifrado`.
- **Processamento automático:** saem as linhas de `app.processamento_etapa` das solicitações da conta. Uma execução atrasada ainda pode gravar uma linha depois, mas sem a saída.
- **Anexos:** excluir uma conversa não apaga os anexos dela. Apague antes as linhas de `app.anexo` sem solicitação e, depois, os arquivos de `bronze.arquivo` que ficaram sem uso.
- **Respostas:** `dicionario_resposta.conteudo` vira `{"removido": true}`, que não segue o schema do dicionário. Quem lê precisa tratar esse caso. A API não tem direito de alterar o conteúdo: a troca é feita por `app.remover_respostas_do_titular()`, que só aceita conta já anonimizada e sem solicitação em andamento.
- **Relatos de acessibilidade:** sai o código de suporte dos que apontam para um registro do titular.
- **Pedidos de complementação:** as linhas ficam, com as datas e quem pediu. Saem a mensagem, a resposta e as pendências.
- **`idempotency_key`** fica: não pode mudar depois do `INSERT`. O contrato pede um UUID v4, mas o formato ainda não é conferido: a API deve recusar outro texto antes de gravar.
- **Solicitação em andamento:** a função recusa (`Conflito`). Conclua ou cancele antes.
- **Pedido, senha e auditoria:** são do Núcleo (#39). Grave o evento de auditoria na mesma transação, depois da chamada. Na rotina diária, rode antes de `gold.carregar()`.
- **Conta removida não pode voltar a receber dado.** O banco não impede: uma solicitação que comece durante a anonimização é gravada depois dela. Por isso, toda escrita em nome do titular deve conferir `SELECT status ... FOR KEY SHARE` na mesma transação e seguir só se for `ativo`.
- **Excluir uma conversa:** use `excluir_conversa()`, e não um `DELETE`. Sem a conversa, não há como achar o texto que o agente guardou sobre ela.

Os dados, as finalidades e os prazos estão no [inventário](../lgpd/inventario.md).

## Retenção (LGPD)

`seplag_ia.dados.retencao.aplicar_retencao(conn)` apaga o que passou dos prazos de [`config/dominio/retencao.json`](../../config/dominio/retencao.json). A rotina diária `retencao_lgpd` deve chamá-la **antes** de `gold.carregar()`, com a conexão sem transação aberta.

- **Cada categoria tem a própria transação.** O resultado traz `ok` ou `erro` por categoria e quantas linhas mudaram por tabela. Se uma falhar, as outras seguem, e a próxima execução tenta de novo.
- **Exclui em vez de anonimizar.** O RNF-LGPD-06 fala em anonimizar o que venceu. Escolhemos excluir, que protege mais e não deixa texto livre para trás. O efeito é que o painel perde o histórico do chat com mais de 180 dias. A confirmar com a líder técnica.
- **Conversas** vencem pela última mensagem. O anexo que foi para uma solicitação fica com ela.
- **Códigos por e-mail** saem 90 dias depois de criados. O desafio fictício (#143), que não tem destinatário e nunca é consumido, sai 1 dia depois de `expira_em` (#151). Esse prazo fica no código, não em `retencao.json`, para não mudar o contrato `retencao.v1.json`.
- **Arquivos originais** de anexos que nada mais usa saem depois de um dia. Isso limpa também o que sobrou de anexo excluído pelo usuário. Ao reaproveitar um anexo antigo (RN05), crie outra linha em `app.anexo`: a antiga pode vencer antes do uso.
- **Chamadas de ferramenta** são tratadas como log técnico: depois de 90 dias, só o texto é apagado (`entrada`, `saida`), inclusive de solicitação ainda aberta. A confirmar com a líder técnica. O banco aceita apagar, mas não reescrever.
- **Convites** seguem o prazo dos códigos por e-mail, contado do fim da validade. É proposta nossa, porque o RNF-LGPD-06 não fala deles. A confirmar com a líder técnica. A rotina também marca como `expirado` o pendente que venceu.
- **Relatos de acessibilidade** ficam. Depois de 90 dias sai só o código de suporte, que pode levar à conta pela auditoria.
- **Custos e execuções do agente** ficam, porque alimentam o painel. Só o texto do erro sai.
- **Auditoria não é apagada.** Cada evento depende do hash do anterior: sem os primeiros, `audit.verificar_cadeia()` acusa adulteração. A rotina só conta os vencidos. Para apagar, será preciso antes guardar os eventos e o último hash fora do banco e mudar a verificação para partir dele. Nada vence antes de dezembro de 2031.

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
- A auditoria com mais de 5 anos é contada, mas não apagada (ver [Retenção](#retenção-lgpd)).
- Solicitações, contas inativas, avisos, relatórios e relatos de acessibilidade não têm prazo definido (ver [inventário](../lgpd/inventario.md#por-quanto-tempo)).
- Ainda não há tabelas para troca de e-mail pendente e pedidos de exclusão (#39).
