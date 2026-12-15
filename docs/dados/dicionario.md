# Dicionário de dados

<!-- Arquivo gerado por scripts/gerar_dicionario.py. Não edite à mão. -->

Todas as tabelas, colunas, funções e listas de valores do banco, com a descrição que está no próprio banco (`COMMENT ON`). Para mudar um texto, mude o comentário em uma migração e gere o arquivo de novo:

```bash
python scripts/gerar_dicionario.py
```

Veja também o [glossário](glossario.md), com os termos do negócio, e a [linhagem](linhagem.md), com o caminho de cada dado até o painel.

Chaves: **PK** identifica a linha, **FK** aponta para outra tabela e **UK** não se repete (sozinha ou junto com outras colunas). "Pode faltar" indica as colunas que aceitam nulo.

Ficam de fora a tabela de controle das migrações (`public.schema_migracoes`) e a unicidade criada só por índice. Numa chave de várias colunas, cada coluna mostra a tabela de destino da chave inteira.

## `app`

Dados operacionais da aplicação

### `app.anexo`

Arquivos enviados pelos usuários. O conteúdo fica em bronze.arquivo

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `usuario_id` | `uuid` |  | FK → app.usuario | Quem enviou |
| `solicitacao_id` | `uuid` | sim | FK → app.solicitacao | Solicitação. Nula até o vínculo ou em anexo do chat |
| `mensagem_id` | `uuid` | sim | FK → app.mensagem | Mensagem do chat em que foi enviado |
| `arquivo_id` | `uuid` |  | FK → bronze.arquivo | Arquivo original |
| `nome_arquivo` | `text` |  |  | Nome já sanitizado |
| `tipo` | `text` |  |  | Tipo permitido (RF02). Valores: `application/pdf`, `image/png`, `image/jpeg`, `application/vnd.openxmlformats-officedocument.wordprocessingml.document`, `application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, `text/csv`, `application/json`, `audio/mpeg`, `audio/wav`, `audio/mp4`, `audio/webm`, `audio/ogg` |
| `tamanho_bytes` | `integer` |  |  | Tamanho (máximo 4 MB) |
| `situacao_extracao` | `text` |  |  | Andamento da leitura do conteúdo. Valores: `pendente`, `extraido`, `erro` |
| `criado_em` | `timestamp with time zone` |  |  | Envio |

### `app.citacao`

Fontes citadas nas respostas do assistente. Cópia do que foi mostrado ao usuário

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `mensagem_id` | `uuid` |  | FK → app.mensagem, UK | Resposta que cita |
| `indice` | `integer` |  | UK | Número [n] usado no texto |
| `documento_id` | `text` |  |  | Documento do acervo (ex.: SEP07-DOC-001) |
| `chunk_id` | `text` | sim |  | Trecho do índice de busca |
| `titulo` | `text` |  |  | Título do documento |
| `url` | `text` |  |  | Endereço da fonte |
| `trecho` | `text` |  |  | Trecho citado |
| `pagina` | `integer` | sim |  | Página, quando houver |
| `data_acesso` | `date` |  |  | Data de acesso à fonte |
| `revogado` | `boolean` |  |  | Norma revogada, mostrada com aviso (RN07) |

### `app.consentimento`

Aceites do termo de uso e da política de privacidade (RNF-LGPD-04)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `usuario_id` | `uuid` |  | FK → app.usuario | Quem aceitou |
| `tipo` | `text` |  |  | Documento aceito. Valores: `termo_uso`, `politica_privacidade` |
| `versao` | `text` |  |  | Versão aceita |
| `aceito_em` | `timestamp with time zone` |  |  | Quando aceitou |
| `revogado_em` | `timestamp with time zone` | sim |  | Quando revogou |

### `app.conversa`

Conversas do chat. Retenção de 180 dias (RNF-LGPD-06)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `usuario_id` | `uuid` |  | FK → app.usuario | Dono da conversa |
| `titulo_cifrado` | `bytea` | sim |  | Título, gerado da primeira mensagem ou editado, cifrado (ver ADR de criptografia). Nulo = mostrar Nova conversa |
| `tags` | `text[]` |  |  | Serviços marcados na conversa |
| `resumo_cifrado` | `bytea` | sim |  | Resumo das mensagens antigas (memória do agente), cifrado (ver ADR de criptografia) |
| `fixada` | `boolean` |  |  | Fixada no topo da barra lateral |
| `arquivada` | `boolean` |  |  | Fora da lista principal |
| `criado_em` | `timestamp with time zone` |  |  | Criação |
| `atualizado_em` | `timestamp with time zone` |  |  | Última alteração. O repositório atualiza a conversa a cada mensagem |

### `app.convite`

Convites para a equipe da SEPLAG (RF23). Não há autocadastro de servidor interno

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `nome_cifrado` | `bytea` |  |  | Nome da pessoa convidada, cifrado |
| `email_cifrado` | `bytea` |  |  | E-mail que recebe o convite, cifrado. A API mostra só mascarado |
| `email_hmac` | `text` |  |  | HMAC-SHA256 do e-mail normalizado, igual ao de app.usuario |
| `papeis` | `app.codigo_papel[]` |  |  | Perfis que a conta recebe no aceite. Nunca solicitante, e sem repetição |
| `token_hash` | `text` |  | UK | SHA-256 do token do link. O token nunca é gravado. Reenviar troca o hash e invalida o link anterior |
| `situacao` | `text` |  |  | Situação. Pendente com expira_em no passado já não vale, mesmo antes de a rotina diária marcar como expirado. Valores: `pendente`, `aceito`, `cancelado`, `expirado` |
| `convidado_por` | `uuid` |  | FK → app.usuario | Quem convidou |
| `usuario_id` | `uuid` | sim | FK → app.usuario | Conta ativada pelo aceite. Nulo nas outras situações |
| `criado_em` | `timestamp with time zone` |  |  | Criação do convite |
| `enviado_em` | `timestamp with time zone` |  |  | Último envio |
| `expira_em` | `timestamp with time zone` |  |  | Fim da validade: no máximo 72 horas depois do último envio |

### `app.dicionario_resposta`

Versões do DicionarioResposta de cada solicitação (RF10)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador da versão |
| `solicitacao_id` | `uuid` |  | FK → app.solicitacao, UK | Solicitação |
| `versao` | `integer` |  | UK | Número da versão. Toda edição cria outra |
| `conteudo` | `jsonb` |  |  | Dicionário conforme contracts/schemas/dicionario_resposta.v1.json. CPF, e-mail e telefone só mascarados |
| `origem` | `text` |  |  | Quem produziu a versão. Valores: `ia`, `edicao_humana` |
| `editado_por` | `uuid` | sim | FK → app.usuario | Último editor, para a segregação de funções (RN10). Versão da IA com orientação: quem orientou. Sem orientação: copie da versão anterior |
| `situacao` | `app.situacao_solicitacao` |  |  | Situação registrada para a versão |
| `publicado_em` | `timestamp with time zone` | sim |  | Quando foi publicada ao solicitante. Só a versão aprovada |
| `criado_em` | `timestamp with time zone` |  |  | Criação da versão |

### `app.feedback`

Avaliação de uma resposta do chat (uma por mensagem)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `mensagem_id` | `uuid` |  | FK → app.mensagem, PK | Resposta avaliada |
| `avaliacao` | `text` |  |  | Positiva ou negativa. Valores: `positivo`, `negativo` |
| `motivo` | `text` | sim |  | Motivo. Valores: `incorreta`, `incompleta`, `sem_fonte`, `dificil_de_entender`, `fora_do_tema`, `outro` |
| `comentario_cifrado` | `bytea` | sim |  | Comentário livre, cifrado (ver ADR de criptografia). O máximo de 500 caracteres é conferido na aplicação |
| `criado_em` | `timestamp with time zone` |  |  | Primeira avaliação |
| `atualizado_em` | `timestamp with time zone` |  |  | Última alteração |

### `app.historico_situacao`

Linha do tempo da solicitação. Gravada pelo domínio na mesma transação da mudança

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `bigint` |  | PK | Ordem de gravação |
| `solicitacao_id` | `uuid` |  | FK → app.solicitacao | Solicitação |
| `de` | `app.situacao_solicitacao` | sim | FK → app.transicao_permitida | Situação anterior. Nula só no recebimento |
| `para` | `app.situacao_solicitacao` |  | FK → app.transicao_permitida | Nova situação |
| `ator_id` | `uuid` | sim | FK → app.usuario | Quem provocou. Nulo quando foi o sistema |
| `ator_papel` | `text` |  |  | Papel exercido, ou sistema. Valores: `sistema`, `solicitante`, `atendente`, `revisor`, `gestor`, `curador_acervo`, `auditor`, `admin` |
| `motivo` | `text` | sim |  | Justificativa, já com dados pessoais mascarados |
| `automatica` | `boolean` |  |  | Se foi feita pelo sistema, sem ação humana direta |
| `correlation_id` | `text` | sim |  | Liga o registro aos logs da requisição |
| `ocorrido_em` | `timestamp with time zone` |  |  | Quando ocorreu |

### `app.idempotencia`

Respostas das operações com Idempotency-Key (RF12)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `usuario_id` | `uuid` |  | FK → app.usuario, PK | Quem chamou |
| `operacao` | `text` |  | PK | operationId da API (ex.: solicitacoes_criar) |
| `chave` | `text` |  | PK | Valor de Idempotency-Key |
| `corpo_hash` | `text` |  |  | SHA-256 do corpo. Mesma chave com corpo diferente é conflito (409) |
| `recurso_id` | `uuid` | sim |  | Recurso criado. Nulo enquanto a primeira chamada está em andamento |
| `criado_em` | `timestamp with time zone` |  |  | Primeira chamada |

### `app.limite_requisicao`

Contadores de limite de requisições por janela de tempo (RNF-SEG-06)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `chave` | `text` |  | PK | Operação e origem (ex.: login:hash). Sem IP, CPF ou e-mail em claro |
| `janela_inicio` | `timestamp with time zone` |  | PK | Início da janela |
| `contagem` | `integer` |  |  | Requisições na janela. Some com INSERT ... ON CONFLICT DO UPDATE |

### `app.mensagem`

Mensagens das conversas

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `conversa_id` | `uuid` |  | FK → app.conversa | Conversa |
| `papel` | `text` |  |  | Quem escreveu. Valores: `usuario`, `assistente` |
| `conteudo_cifrado` | `bytea` |  |  | Texto da mensagem, cifrado (ver ADR de criptografia). Pode conter dado pessoal digitado pelo usuário |
| `tags` | `text[]` |  |  | Serviços da pergunta |
| `ordem` | `bigint` |  |  | Ordem de gravação. Use para ordenar: criado_em repete dentro da mesma transação |
| `teve_evidencia` | `boolean` | sim |  | Se a resposta teve fonte: no acervo ou, quando resposta_do_sistema, no próprio sistema. Nulo nas mensagens do usuário |
| `oferta_solicitacao` | `boolean` |  |  | Se a resposta ofereceu abrir solicitação |
| `bloqueada_por_guardrail` | `boolean` |  |  | Se um guardrail bloqueou a resposta |
| `criado_em` | `timestamp with time zone` |  |  | Envio |
| `resposta_do_sistema` | `boolean` |  |  | Se a resposta foi montada com dados do próprio sistema (ex.: andamento de protocolo), sem consultar o acervo. Fica fora da DQ02, do G6 e da T4 |

### `app.notificacao`

Avisos na aplicação e fila de e-mails (outbox, RF21 e RF22)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `usuario_id` | `uuid` |  | FK → app.usuario, UK | Destinatário |
| `tipo` | `text` |  |  | Evento que gerou o aviso. Valores: `codigo_2fa`, `solicitacao_recebida`, `complementacao_pedida`, `complementacao_prazo_d2`, `resposta_aprovada`, `minuta_sla_d2`, `minuta_sla_vencida`, `relatorio_pronto_revisao`, `solicitacao_cancelada_decurso` |
| `solicitacao_id` | `uuid` | sim | FK → app.solicitacao | Solicitação relacionada |
| `relatorio_id` | `uuid` | sim | FK → app.relatorio_gerencial | Relatório relacionado |
| `titulo` | `text` |  |  | Título |
| `texto` | `text` | sim |  | Texto do aviso. Nunca contém o código de verificação |
| `email_status` | `text` |  |  | Envio por e-mail. nao_enviar quando o usuário desligou o aviso. Valores: `pendente`, `enviada`, `falhou`, `nao_enviar` |
| `email_tentativas` | `smallint` |  |  | Tentativas de envio |
| `email_enviado_em` | `timestamp with time zone` | sim |  | Envio concluído |
| `email_erro` | `text` | sim |  | Só o código do último erro, nunca a mensagem |
| `chave_unica` | `text` | sim | UK | Evita aviso repetido ao mesmo usuário (ex.: minuta_sla_d2:protocolo:data) |
| `lida_em` | `timestamp with time zone` | sim |  | Quando foi lida na aplicação |
| `criado_em` | `timestamp with time zone` |  |  | Criação |

### `app.otp`

Desafios de código de 6 dígitos por e-mail (RF14, RF15, RNF-SEG-03)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | desafio_id da API |
| `usuario_id` | `uuid` | sim | FK → app.usuario | Destinatário; NULL = desafio fictício, sem destinatário (#115) |
| `ficticio` | `boolean` |  |  | Desafio que nunca confere, para a resposta da API não revelar se a conta existe (#143). Nunca é consumido, a aplicação não muda esta marca e a retenção o apaga 1 dia depois de expira_em |
| `finalidade` | `text` |  |  | Para que serve o código. Valores: `confirmar_email`, `2fa`, `recuperacao_senha`, `troca_email` |
| `codigo_hmac` | `text` |  |  | HMAC do código. O código nunca é gravado. No desafio fictício, hexadecimal aleatório de 64 caracteres |
| `tentativas` | `integer` |  |  | Tentativas erradas do código atual. O limite de 5 é do domínio |
| `reenvios` | `integer` |  |  | Reenvios do desafio. O limite de 5 é do domínio |
| `criado_em` | `timestamp with time zone` |  |  | Criação do desafio |
| `enviado_em` | `timestamp with time zone` | sim |  | Último envio. Novo envio só depois de 60 s |
| `expira_em` | `timestamp with time zone` |  |  | Validade do código atual (10 minutos) |
| `usado_em` | `timestamp with time zone` | sim |  | Uso único. Consumo: UPDATE ... WHERE usado_em IS NULL |

### `app.papel`

Perfis de usuário (docs/01 §5)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `codigo` | `app.codigo_papel` |  | PK | Código do perfil |
| `descricao` | `text` |  |  | Descrição do perfil |

### `app.papel_permissao`

Permissões de cada perfil. Os códigos são os de x-permissao em contracts/openapi.yaml

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `papel` | `app.codigo_papel` |  | FK → app.papel, PK | Perfil |
| `permissao` | `text` |  | PK | Permissão concedida. Todas as do contrato, menos publico e cron, que nenhum perfil recebe. Valores: `conta:propria`, `chat:usar`, `solicitacao:propria`, `fila:ver`, `solicitacao:ver_conteudo`, `minuta:editar`, `minuta:aprovar`, `cpf:ver_completo`, `dashboard:ver`, `relatorio:gerar`, `relatorio:aprovar`, `acervo:gerenciar`, `auditoria:ver`, `admin:gerenciar` |

### `app.pedido_complementacao`

Pedidos de complementação e respostas do solicitante (RN02, RF19). Grave na mesma transação da mudança para aguardando_complementacao

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `solicitacao_id` | `uuid` |  | FK → app.solicitacao | Solicitação |
| `pendencias` | `jsonb` |  |  | O que foi pedido. Sem dado pessoal |
| `mensagem_cifrado` | `bytea` | sim |  | Texto da equipe ao solicitante (mensagem_complementacao no contrato), cifrado (ver ADR de criptografia) |
| `ator_id` | `uuid` | sim | FK → app.usuario | Quem pediu. Nulo quando foi o sistema: esse pedido não é mostrado ao solicitante |
| `registrado_em` | `timestamp with time zone` |  |  | Quando foi pedido |
| `resposta_cifrado` | `bytea` | sim |  | Texto do solicitante (ComplementacaoEntrada.texto), cifrado (ver ADR de criptografia). Nulo se ele só mandou campos ou anexos |
| `respondido_em` | `timestamp with time zone` | sim |  | Quando o solicitante complementou |

### `app.preferencia_acessibilidade`

Preferências de acessibilidade (RF27). Podem sugerir uma deficiência: não usar no painel, em log, na auditoria nem em tela da equipe

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `usuario_id` | `uuid` |  | FK → app.usuario, PK | Dono. Sem linha: valem os padrões |
| `tamanho_texto` | `text` |  |  | Tamanho do texto. Valores: `normal`, `grande`, `muito_grande` |
| `alto_contraste` | `boolean` | sim |  | Alto contraste. Nulo: segue o sistema da pessoa |
| `leitura_automatica` | `boolean` |  |  | Ouvir cada resposta automaticamente |
| `resposta_completa` | `boolean` |  |  | Mostrar a resposta só quando estiver completa |

### `app.preferencia_notificacao`

Escolhas de e-mail por evento (RF21). Evento sem linha: envia

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `usuario_id` | `uuid` |  | FK → app.usuario, PK | Dono da escolha |
| `tipo` | `text` |  | PK | Evento, com os valores de app.notificacao.tipo. Valores: `codigo_2fa`, `solicitacao_recebida`, `complementacao_pedida`, `complementacao_prazo_d2`, `resposta_aprovada`, `minuta_sla_d2`, `minuta_sla_vencida`, `relatorio_pronto_revisao`, `solicitacao_cancelada_decurso` |
| `enviar_email` | `boolean` |  |  | Se o evento vai por e-mail. O código de acesso não pode ser desligado |

### `app.processamento_etapa`

Resultado de cada etapa do processamento automático, para retomar de onde parou sem refazer

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `solicitacao_id` | `uuid` |  | FK → app.solicitacao, PK | Solicitação |
| `rodada` | `integer` |  | PK | Sobe 1 a cada complementação, reprocessamento ou nova tentativa |
| `etapa` | `text` |  | PK | Nome da etapa do workflow (ex.: extrair) |
| `item` | `text` |  | PK | Id do anexo, nas etapas por anexo. Nas demais, um hífen |
| `chave_entrada` | `text` |  |  | SHA-256 da entrada da etapa. Mudou a entrada, a etapa é refeita |
| `status` | `text` |  |  | Resultado. Valores: `concluida`, `erro` |
| `saida_cifrado` | `bytea` | sim |  | Saída da etapa, cifrada (ver ADR de criptografia): pode ter texto de anexo. O banco apaga quando a solicitação termina |
| `erro_codigo` | `text` | sim |  | Só o código do erro, nunca a mensagem |
| `execucao_id` | `uuid` |  |  | Execução que gravou. Sem chave estrangeira: a gravação da linha em audit.execucao_agente pode falhar sem parar o processamento |
| `concluida_em` | `timestamp with time zone` |  |  | Fim da etapa |

### `app.protocolo_sequencia`

Sequência de protocolos por ano (RN01). Uso exclusivo de app.proximo_protocolo

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `ano` | `integer` |  | PK | Ano do protocolo |
| `ultimo` | `integer` |  |  | Último número emitido no ano |

### `app.refresh_token`

Refresh tokens de cada sessão. Cada uso gera outro (rotação)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `hash` | `text` |  | PK | SHA-256 do token. O token nunca é gravado |
| `sessao_id` | `uuid` |  | FK → app.sessao | Sessão. Reuso de token já usado revoga a sessão inteira |
| `criado_em` | `timestamp with time zone` |  |  | Emissão |
| `expira_em` | `timestamp with time zone` |  |  | Validade (7 dias) |
| `usado_em` | `timestamp with time zone` | sim |  | Quando foi trocado por outro. Consumo: UPDATE ... WHERE usado_em IS NULL |

### `app.relato_acessibilidade`

Problemas de acessibilidade enviados pela tela Ajuda (RF27). Não guardar conta, sessão nem IP

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador (relato_id da API) |
| `recebido_em` | `timestamp with time zone` |  |  | Recebimento |
| `texto_cifrado` | `bytea` |  |  | O que aconteceu. Mascarado pela aplicação e depois cifrado |
| `pagina` | `text` |  |  | Código da tela, como S08 ou E04 |
| `codigo_suporte` | `uuid` | sim |  | correlation_id do erro, só se a pessoa marcar a opção. Pode levar à conta pela auditoria, então é anulado em 90 dias |

### `app.relatorio_gerencial`

Relatórios gerenciais (RF08, RF09)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `situacao` | `app.situacao_relatorio` |  |  | Situação atual. Mudança conferida por trigger |
| `periodo_inicio` | `date` |  |  | Início do período, inclusive (America/Cuiaba) |
| `periodo_fim` | `date` |  |  | Fim do período, inclusive (America/Cuiaba) |
| `filtros` | `jsonb` |  |  | Serviços e situações filtrados |
| `versao_atual` | `integer` |  |  | Versão do texto em vigor (app.relatorio_versao) |
| `versao` | `integer` |  |  | Concorrência otimista: UPDATE ... SET versao = versao + 1 WHERE versao = :esperada |
| `criado_por` | `uuid` |  | FK → app.usuario | Quem pediu o relatório |
| `criado_em` | `timestamp with time zone` |  |  | Pedido |
| `atualizado_em` | `timestamp with time zone` |  |  | Última alteração |

### `app.relatorio_versao`

Versões do texto de cada relatório gerencial

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `relatorio_id` | `uuid` |  | FK → app.relatorio_gerencial, PK | Relatório |
| `versao` | `integer` |  | PK | Número da versão |
| `origem` | `text` |  |  | Quem produziu a versão. Valores: `ia`, `edicao_humana` |
| `editado_por` | `uuid` | sim | FK → app.usuario | Editor, quando a versão é humana |
| `texto_markdown` | `text` |  |  | Texto do relatório |
| `snapshot` | `jsonb` |  |  | Números das views gold, única entrada do LLM (docs/01 §8.4) |
| `versao_dados` | `text` |  |  | Hash do snapshot |
| `indicadores_usados` | `text[]` |  |  | Códigos dos indicadores citados |
| `alertas` | `text[]` |  |  | Alertas do validador (ex.: numero_fora_do_snapshot) |
| `modelo` | `text` | sim |  | Modelo de IA usado |
| `prompt_versao` | `text` | sim |  | Versão do prompt |
| `criado_em` | `timestamp with time zone` |  |  | Criação da versão |

### `app.revisao`

Decisões humanas sobre minutas individuais e relatórios (RF09, RF10)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `alvo_tipo` | `text` |  |  | O que foi revisado. Valores: `dicionario_resposta`, `relatorio_gerencial` |
| `alvo_id` | `uuid` |  |  | Id em app.dicionario_resposta ou app.relatorio_gerencial, conforme alvo_tipo (sem chave estrangeira) |
| `versao` | `integer` |  |  | Versão revisada |
| `decisao` | `text` |  |  | Decisão. Valores: `aprovar`, `reprovar`, `corrigir` |
| `revisor_id` | `uuid` |  | FK → app.usuario | Quem decidiu |
| `justificativa` | `text` | sim |  | Obrigatória ao reprovar ou pedir correção |
| `decidido_em` | `timestamp with time zone` |  |  | Quando decidiu |

### `app.sessao`

Sessões de login. O id vai no claim sid do token de acesso

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador da sessão |
| `usuario_id` | `uuid` |  | FK → app.usuario | Dono da sessão |
| `criado_em` | `timestamp with time zone` |  |  | Login |
| `revogado_em` | `timestamp with time zone` | sim |  | Quando foi revogada (logout, troca de senha ou reuso de refresh token) |

### `app.solicitacao`

Solicitações formais (RF01)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador interno |
| `protocolo` | `text` |  | UK | Protocolo SEPLAG-AAAA-NNNNNN, gerado por trigger e imutável |
| `usuario_id` | `uuid` |  | FK → app.usuario, UK | Solicitante |
| `servico_codigo` | `app.codigo_servico` |  |  | Serviço pedido |
| `descricao_cifrado` | `bytea` |  |  | Pedido do solicitante, cifrado (ver ADR de criptografia). O mínimo de 20 caracteres é conferido na aplicação |
| `campos` | `jsonb` |  |  | Campos do serviço com valor controlado (data, número, opção de lista). Nunca texto livre nem dado pessoal |
| `campos_cifrado` | `bytea` | sim |  | Objeto JSON com os campos de texto livre do serviço, cifrado (ver ADR de criptografia). Nulo quando não há |
| `pendencias` | `jsonb` |  |  | O que falta o solicitante enviar agora. O histórico dos pedidos fica em app.pedido_complementacao |
| `situacao` | `app.situacao_solicitacao` |  |  | Situação atual. Mudança conferida por trigger |
| `prazo` | `date` | sim |  | Prazo de complementação do solicitante (America/Cuiaba) |
| `prazo_sla` | `date` | sim |  | Vencimento da revisão (RN04, America/Cuiaba) |
| `responsavel_id` | `uuid` | sim | FK → app.usuario | Servidor responsável pela análise |
| `conversa_id` | `uuid` | sim | FK → app.conversa | Conversa de origem |
| `protocolo_origem` | `uuid` | sim | FK → app.solicitacao | Solicitação reaberta por esta (RN03). Guarda o id, e não o texto do protocolo. A API confere se é do mesmo usuário e se foi cancelada por decurso |
| `idempotency_key` | `text` | sim | UK | Idempotency-Key da criação. Única por usuário |
| `versao` | `integer` |  |  | Concorrência otimista: UPDATE ... SET versao = versao + 1 WHERE versao = :esperada |
| `criado_em` | `timestamp with time zone` |  |  | Recebimento |
| `atualizado_em` | `timestamp with time zone` |  |  | Última alteração |
| `processando_ate` | `timestamp with time zone` | sim |  | Até quando uma execução tem a solicitação só para ela. Nulo ou vencido = livre. Só quem pegou libera |
| `processando_execucao_id` | `uuid` | sim |  | Última execução que pegou a solicitação. Sem chave estrangeira: a trava é pega antes de a linha em audit.execucao_agente abrir, e a gravação dela pode falhar |

### `app.transicao_permitida`

Mudanças de situação aceitas (docs/01 §10)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `de` | `app.situacao_solicitacao` |  | PK | Situação de origem |
| `para` | `app.situacao_solicitacao` |  | PK | Situação de destino |
| `descricao` | `text` |  |  | O que provoca a mudança |

### `app.transicao_relatorio_permitida`

Mudanças de situação aceitas no relatório gerencial (docs/01 §10.1)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `de` | `app.situacao_relatorio` |  | PK | Situação de origem |
| `para` | `app.situacao_relatorio` |  | PK | Situação de destino |
| `descricao` | `text` |  |  | O que provoca a mudança |

### `app.usuario`

Contas de solicitantes e da equipe. Dados pessoais só cifrados (pgcrypto); busca por HMAC.

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador interno |
| `nome_cifrado` | `bytea` | sim |  | Nome completo cifrado (pgp_sym_encrypt) |
| `cpf_cifrado` | `bytea` | sim |  | CPF cifrado. Nulo em contas da equipe criadas por convite |
| `cpf_hmac` | `text` | sim | UK | HMAC-SHA256 do CPF, para busca e unicidade |
| `email_cifrado` | `bytea` | sim |  | E-mail cifrado |
| `email_hmac` | `text` | sim | UK | HMAC-SHA256 do e-mail normalizado, para busca e unicidade |
| `telefone_cifrado` | `bytea` | sim |  | Telefone cifrado (opcional) |
| `nome_exibicao` | `text` |  |  | Primeiro nome ou apelido mostrado na tela |
| `senha_hash` | `text` | sim |  | Hash scrypt com salt. Nulo até o convidado definir a senha |
| `status` | `text` |  |  | Situação da conta. Valores: `pendente`, `ativo`, `bloqueado`, `desativado` |
| `falhas_login` | `integer` |  |  | Falhas de login seguidas (bloqueio progressivo) |
| `bloqueado_ate` | `timestamp with time zone` | sim |  | Fim do bloqueio temporário |
| `ultimo_login_em` | `timestamp with time zone` | sim |  | Último login concluído |
| `anonimizado_em` | `timestamp with time zone` | sim |  | Quando os dados pessoais foram eliminados (LGPD, RF25) |
| `criado_em` | `timestamp with time zone` |  |  | Criação da conta |
| `atualizado_em` | `timestamp with time zone` |  |  | Última alteração |

### `app.usuario_papel`

Perfis atribuídos a cada usuário

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `usuario_id` | `uuid` |  | FK → app.usuario, PK | Usuário |
| `papel` | `app.codigo_papel` |  | FK → app.papel, PK | Perfil atribuído |
| `atribuido_por` | `uuid` | sim | FK → app.usuario | Quem atribuiu. Nulo quando foi o sistema |
| `atribuido_em` | `timestamp with time zone` |  |  | Quando foi atribuído |

### Listas de valores de `app`

| Tipo | Base | Descrição |
|---|---|---|
| `codigo_papel` | `text` | Perfis de usuário (docs/01 §5). Valores: `solicitante`, `atendente`, `revisor`, `gestor`, `curador_acervo`, `auditor`, `admin` |
| `codigo_servico` | `text` | Código do catálogo config/dominio/servicos.json. Valores: `GERAL`, `SEP01`, `SEP02`, `SEP03`, `SEP04`, `SEP05`, `SEP06`, `SEP07`, `SEP08`, `SEP09`, `SEP10` |
| `situacao_relatorio` | `text` | Estados do relatório gerencial (docs/01 §10.1). Valores: `aguardando_revisao`, `em_correcao`, `aprovado`, `reprovado` |
| `situacao_solicitacao` | `text` | Estados da solicitação (docs/01 §10). Valores: `recebida`, `em_processamento`, `aguardando_revisao`, `aprovada`, `respondida`, `aguardando_complementacao`, `erro_processamento`, `reprovada`, `em_correcao`, `cancelada_por_decurso`, `cancelada` |

### Funções de `app`

| Função | Devolve | Descrição |
|---|---|---|
| `apagar_saidas_do_processamento()` | `trigger` | Trigger: apaga as saídas das etapas quando a solicitação chega a uma situação final |
| `conferir_convite()` | `trigger` | Trigger: convite começa pendente, só é aceito ou cancelado dentro da validade e não muda depois de encerrado |
| `definir_atualizado_em()` | `trigger` | Trigger: mantém atualizado_em em cada UPDATE |
| `preparar_solicitacao()` | `trigger` | Trigger: gera o protocolo e exige a situação inicial recebida |
| `proteger_dicionario()` | `trigger` | Trigger: versão do dicionário não nasce aprovada, só é aprovada a partir de aguardando_revisao e não muda de conteúdo |
| `proximo_protocolo(p_ano integer)` | `text` | Próximo protocolo do ano. A linha do ano fica travada até o fim da transação: não há colisão nem número pulado |
| `recusar_saida_de_solicitacao_encerrada()` | `trigger` | Trigger: grava a etapa sem a saída quando a solicitação já terminou |
| `remover_respostas_do_titular(p_usuario_id uuid)` | `integer` | Troca por {"removido": true} o conteúdo das respostas de uma conta já anonimizada e devolve quantas mudou |
| `validar_alteracao_solicitacao()` | `trigger` | Trigger: recusa transição fora de app.transicao_permitida e mudança nos dados que identificam a solicitação |
| `validar_situacao_relatorio()` | `trigger` | Trigger: exige a situação inicial aguardando_revisao, recusa transição fora de app.transicao_relatorio_permitida, mudança de conteúdo sem nova revisão e aprovação sem texto |
| `validar_versao_relatorio()` | `trigger` | Trigger: recusa versão nova em relatório aprovado |

## `bronze`

Dados brutos e imutáveis

### `bronze.acervo_catalogo_raw`

Lotes de pesquisa de fontes, como foram recebidos (data/acervo/gemini)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `lote` | `text` |  |  | Lote informado no arquivo (ex.: SEP07) |
| `origem_dado` | `text` |  |  | Nome do arquivo de origem |
| `sha256` | `text` |  | UK | SHA-256 do arquivo. Lote repetido não é gravado de novo |
| `conteudo` | `jsonb` |  |  | Conteúdo do lote |
| `id_execucao` | `uuid` |  | FK → silver.execucao_pipeline | Execução que gravou |
| `data_ingestao` | `timestamp with time zone` |  |  | Gravação |

### `bronze.arquivo`

Arquivos originais, sem alteração (anexos e documentos do acervo)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `sha256` | `text` |  | UK | SHA-256 do conteúdo. Arquivo repetido na mesma origem não é gravado de novo (RN05) |
| `mime` | `text` |  |  | Tipo verificado pelo conteúdo |
| `tamanho_bytes` | `integer` |  |  | Tamanho |
| `conteudo` | `bytea` |  |  | Conteúdo original. Anexos podem conter dado pessoal |
| `origem_dado` | `text` |  | UK | Anexo ou acervo. O mesmo arquivo nas duas origens ocupa duas linhas: assim, apagar o anexo (LGPD) não afeta o acervo. Valores: `anexo`, `acervo` |
| `id_execucao` | `uuid` | sim |  | Execução do pipeline que gravou. Nulo em anexos |
| `data_ingestao` | `timestamp with time zone` |  |  | Gravação |

## `silver`

Dados limpos, tipados e validados

### `silver.documento`

Documentos do acervo, com os metadados de docs/01 §9

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `text` |  | FK → silver.documento_versao, PK | Identificador do catálogo (ex.: SEP07-DOC-001) |
| `titulo` | `text` |  |  | Denominação oficial |
| `orgao` | `text` |  |  | Órgão que publicou |
| `tipo` | `text` |  |  | Tipo do documento, conforme acervo_gemini.v1.json |
| `numero_ato` | `text` | sim |  | Número do ato (ex.: LC nº 04/1990) |
| `formato` | `text` |  |  | Formato informado no catálogo |
| `url` | `text` |  |  | Página da fonte |
| `url_arquivo` | `text` | sim |  | Endereço direto do arquivo, se houver |
| `data_publicacao` | `date` | sim |  | Publicação |
| `data_acesso` | `date` |  |  | Acesso à fonte, usado na citação |
| `versao_informada` | `text` | sim |  | Edição ou compilação informada no catálogo |
| `situacao` | `text` |  |  | Vigência. Revogado só aparece com aviso (RN07). Valores: `vigente`, `revogado`, `alterado`, `desconhecida` |
| `vigencia_inicio` | `date` | sim |  | Início da vigência |
| `vigencia_fim` | `date` | sim |  | Fim da vigência |
| `alterado_por` | `text[]` |  |  | Atos que alteraram ou revogaram |
| `servicos` | `text[]` |  |  | Serviços relacionados |
| `finalidade` | `text` |  |  | Como o assistente deve usar o documento |
| `publico_alvo` | `text[]` |  |  | Público a que se destina |
| `confiabilidade` | `text` |  |  | Confiabilidade da fonte. Valores: `oficial_primaria`, `oficial_secundaria`, `nao_oficial` |
| `autorizado` | `boolean` |  |  | Se a busca pode usar. Só o curador muda para true; versão nova volta para false |
| `autorizado_por` | `uuid` | sim | FK → app.usuario | Curador que autorizou |
| `autorizado_em` | `timestamp with time zone` | sim |  | Quando autorizou |
| `versao_autorizada_id` | `uuid` | sim | FK → silver.documento_versao | Versão que o curador leu. A busca só usa o documento se ela ainda for a ativa |
| `id_execucao` | `uuid` |  | FK → silver.execucao_pipeline | Última execução que gravou |
| `criado_em` | `timestamp with time zone` |  |  | Primeira carga |
| `atualizado_em` | `timestamp with time zone` |  |  | Última alteração |

### `silver.documento_pagina`

Texto de cada página. É a entrada do chunking do Squad IA

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `versao_id` | `uuid` |  | FK → silver.documento_versao, PK | Versão do documento |
| `numero` | `integer` |  | PK | Página, a partir de 1. Formatos sem página usam 1; planilhas, uma por aba |
| `texto` | `text` |  |  | Texto extraído, com as quebras de linha preservadas |
| `metodo` | `text` |  |  | Como o texto foi obtido. Valores: `texto`, `ocr` |

### `silver.documento_versao`

Versões baixadas de cada documento. Muda o conteúdo do arquivo, muda a versão

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK, UK | Identificador |
| `documento_id` | `text` |  | FK → silver.documento, UK | Documento |
| `versao` | `integer` |  | UK | Número da versão |
| `arquivo_id` | `uuid` |  | FK → bronze.arquivo, UK | Arquivo original |
| `url_final` | `text` |  |  | Endereço depois dos redirecionamentos |
| `ativa` | `boolean` |  |  | Se é a versão em uso. Só uma por documento |
| `status_extracao` | `text` |  |  | Resultado da leitura. aguarda_ocr quando o arquivo é imagem, sem texto. Valores: `extraido`, `aguarda_ocr` |
| `extrator` | `text` | sim |  | Extrator e versão (ex.: pdf-pymupdf@1) |
| `id_execucao` | `uuid` |  | FK → silver.execucao_pipeline | Execução que gravou |
| `baixado_em` | `timestamp with time zone` |  |  | Download |

### `silver.execucao_pipeline`

Execuções dos pipelines de dados. É o id_execucao das demais tabelas

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador da execução |
| `pipeline` | `text` |  |  | Nome do pipeline (ex.: acervo) |
| `status` | `text` |  |  | Resultado. Com pendências quando algo foi para a quarentena. Valores: `em_andamento`, `concluida`, `concluida_com_pendencias`, `erro` |
| `resumo` | `jsonb` |  |  | Contagens da execução |
| `iniciado_em` | `timestamp with time zone` |  |  | Início |
| `concluido_em` | `timestamp with time zone` | sim |  | Fim |

### `silver.fato`

Afirmações pesquisadas, com o trecho que as sustenta e o resultado da conferência

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `text` |  | PK | Identificador do catálogo (ex.: SEP07-FATO-001) |
| `documento_id` | `text` |  | FK → silver.documento | Documento de origem |
| `servico_codigo` | `app.codigo_servico` |  |  | Serviço |
| `tipo_fato` | `text` |  |  | Tipo, conforme acervo_gemini.v1.json |
| `afirmacao` | `text` |  |  | Afirmação em linguagem simples |
| `trecho_literal` | `text` |  |  | Cópia do trecho que sustenta a afirmação |
| `localizacao` | `jsonb` |  |  | Página, artigo, parágrafo, inciso ou seção informados |
| `confianca` | `text` |  |  | Confiança informada na pesquisa. Valores: `alta`, `media`, `baixa` |
| `verificado` | `boolean` |  |  | Se o trecho foi encontrado na versão ativa do documento |
| `similaridade` | `numeric(4,3)` | sim |  | Melhor semelhança encontrada. Nula se ainda não conferido |
| `pagina_encontrada` | `integer` | sim |  | Página em que o trecho começa |
| `versao_id` | `uuid` | sim | FK → silver.documento_versao | Versão em que foi conferido |
| `verificado_em` | `timestamp with time zone` | sim |  | Quando foi conferido |
| `id_execucao` | `uuid` |  | FK → silver.execucao_pipeline | Última execução que gravou |

### `silver.revisor_pseudonimo`

Liga o pseudônimo do revisor à conta. Acesso restrito ao dono do banco: não dê GRANT a seplag_app nem copie para gold

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `numero` | `integer` |  | PK | Número do pseudônimo. Não muda nem é reaproveitado |
| `usuario_id` | `uuid` |  | FK → app.usuario, UK | Conta. O vínculo some se ela for apagada |

### Funções de `silver`

| Função | Devolve | Descrição |
|---|---|---|
| `conferir_trecho(p_trecho text, p_texto text, OUT similaridade numeric, OUT numeros_conferem boolean)` | `record` | Semelhança de 0 a 1 entre um trecho e o melhor ponto do texto, e se cada número do trecho aparece no texto com a palavra seguinte |
| `normalizar_texto(p_texto text)` | `text` | Texto em minúsculas, sem acentos nem pontuação, para comparação |

## `quarentena`

Registros rejeitados na ingestão, com o motivo

### `quarentena.registro`

Itens que o pipeline não conseguiu aproveitar, com o motivo

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `etapa` | `text` |  | UK | Etapa que rejeitou. Valores: `validacao`, `download`, `extracao`, `verificacao` |
| `referencia` | `text` |  | UK | O que foi rejeitado (nome do arquivo do lote, id do documento ou do fato) |
| `motivo` | `text` |  | UK | Código do motivo (ex.: http_404, sem_texto, trecho_nao_encontrado) |
| `detalhe` | `text` | sim |  | Explicação para quem vai corrigir, sem dado pessoal |
| `ocorrencias` | `integer` |  |  | Quantas execuções encontraram o mesmo problema |
| `id_execucao` | `uuid` |  | FK → silver.execucao_pipeline | Última execução que encontrou |
| `criado_em` | `timestamp with time zone` |  |  | Primeira ocorrência |
| `atualizado_em` | `timestamp with time zone` |  |  | Última ocorrência |
| `resolvido_em` | `timestamp with time zone` | sim |  | Quando deixou de ocorrer. Nulo enquanto pendente |

## `rag`

Acervo indexado para busca (chunks e embeddings)

### `rag.chunk`

Trechos do acervo para a busca. Reindexar desativa os antigos e grava novos. Título, URL e autorização vêm de silver.documento

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador da linha. O chunk_id se repete a cada reindexação |
| `chunk_id` | `text` |  |  | Documento e ordem (ex.: SEP07-DOC-001-c0001). Único entre os ativos |
| `documento_id` | `text` |  | FK → silver.documento, FK → silver.documento_versao | Documento de origem |
| `versao_id` | `uuid` |  | FK → silver.documento_versao | Versão do arquivo de onde saiu o texto. O trecho só vai para a busca se ela for a ativa e a que o curador autorizou |
| `ordem` | `integer` |  |  | Posição no documento, a partir de 1 |
| `secao` | `text` | sim |  | Parte do documento (ex.: Art. 103) |
| `pagina` | `integer` | sim |  | Página em que começa, para a citação. Nula se desconhecida |
| `texto` | `text` |  |  | Texto do trecho. Conteúdo não confiável: delimite antes de enviar ao LLM |
| `tokens_estimados` | `integer` |  |  | Tamanho estimado em tokens |
| `sha256` | `text` |  |  | SHA-256 do texto. Com o modelo, é a chave do cache de embeddings |
| `sha256_documento` | `text` |  |  | SHA-256 do texto do documento. Com versao_id, chunker e modelo, diz se é preciso reindexar |
| `versao_chunker` | `text` |  |  | Versão e parâmetros do corte (ex.: estrutural@1.0.0:800:0.15) |
| `modelo_embedding` | `text` |  |  | Modelo que gerou o vetor. Só compare vetores do mesmo modelo |
| `embedding` | `public.vector(1536)` |  |  | Vetor do trecho |
| `tsv` | `tsvector` |  |  | Índice de texto, gerado pelo banco |
| `ativo` | `boolean` |  |  | Se vale para a busca. Os inativos são o histórico |
| `criado_em` | `timestamp with time zone` |  |  | Indexação |

### `rag.chunk_ativo` (view)

Trechos ativos com os dados do documento, sempre atuais. A busca lê daqui e filtra por autorizado, revogado e servicos

| Coluna | Tipo | Descrição |
|---|---|---|
| `id` | `uuid` | Identificador da linha. O chunk_id se repete a cada reindexação |
| `chunk_id` | `text` | Documento e ordem (ex.: SEP07-DOC-001-c0001). Único entre os ativos |
| `documento_id` | `text` | Documento de origem |
| `versao_id` | `uuid` | Versão do arquivo de onde saiu o texto. O trecho só vai para a busca se ela for a ativa e a que o curador autorizou |
| `ordem` | `integer` | Posição no documento, a partir de 1 |
| `secao` | `text` | Parte do documento (ex.: Art. 103) |
| `pagina` | `integer` | Página em que começa, para a citação. Nula se desconhecida |
| `texto` | `text` | Texto do trecho. Conteúdo não confiável: delimite antes de enviar ao LLM |
| `tokens_estimados` | `integer` | Tamanho estimado em tokens |
| `sha256` | `text` | SHA-256 do texto. Com o modelo, é a chave do cache de embeddings |
| `sha256_documento` | `text` | SHA-256 do texto do documento. Com versao_id, chunker e modelo, diz se é preciso reindexar |
| `versao_chunker` | `text` | Versão e parâmetros do corte (ex.: estrutural@1.0.0:800:0.15) |
| `modelo_embedding` | `text` | Modelo que gerou o vetor. Só compare vetores do mesmo modelo |
| `embedding` | `public.vector(1536)` | Vetor do trecho |
| `tsv` | `tsvector` | Índice de texto, gerado pelo banco |
| `titulo` | `text` | Denominação oficial do documento, para a citação |
| `url` | `text` | Página da fonte, para a citação |
| `data_acesso` | `date` | Acesso à fonte, para a citação |
| `servicos` | `text[]` | Serviços relacionados ao documento |
| `vigente` | `boolean` | Se o documento não foi revogado |
| `revogado` | `boolean` | Se o documento foi revogado. Só aparece com aviso (RN07) |
| `autorizado` | `boolean` | Se a busca pode usar: o curador liberou o documento, e o trecho é da versão ativa que ele leu |

### `rag.embedding_cache`

Vetores já calculados, para não pagar duas vezes pelo mesmo texto. Só texto do acervo, nunca pergunta de usuário

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `sha256` | `text` |  | PK | SHA-256 do trecho |
| `modelo` | `text` |  | PK | Modelo que gerou o vetor |
| `embedding` | `public.vector(1536)` |  |  | Vetor |
| `criado_em` | `timestamp with time zone` |  |  | Cálculo |

### Funções de `rag`

| Função | Devolve | Descrição |
|---|---|---|
| `vetor_texto(p_texto text)` | `tsvector` | Texto sem acentos em tsvector de português. É o que a coluna tsv guarda |

## `gold`

Modelo dimensional e KPIs, sem dado pessoal direto

### `gold.dim_canal`

Por onde a solicitação foi aberta

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `codigo` | `text` |  | PK | Código |
| `nome` | `text` |  |  | Nome para exibição |

### `gold.dim_documento`

Documentos do acervo, no estado atual. Inclui FORA_DO_ACERVO, para citação de documento que não está em silver.documento

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `text` |  | PK | Identificador do catálogo (ex.: SEP07-DOC-001) |
| `titulo` | `text` |  |  | Denominação oficial |
| `servicos` | `text[]` |  |  | Serviços relacionados |
| `situacao` | `text` |  |  | Vigência: vigente, revogado, alterado ou desconhecida |
| `vigencia_inicio` | `date` | sim |  | Início da vigência |
| `vigencia_fim` | `date` | sim |  | Fim da vigência |
| `autorizado` | `boolean` |  |  | Se a busca pode usar: o curador autorizou e a versão que ele leu ainda é a ativa |
| `conteudo_atualizado_em` | `date` | sim |  | Download da versão ativa (America/Cuiaba). Nulo se o arquivo nunca foi baixado |

### `gold.dim_revisor`

Servidores que decidem minutas ou respondem por solicitações, só por pseudônimo (RNF-LGPD-08)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `integer` |  | PK | Número do pseudônimo |
| `pseudonimo` | `text` |  | UK | Nome exibido (ex.: Revisor 01) |

### `gold.dim_servico`

Serviços de config/dominio/servicos.json, mais NAO_INFORMADO. Mudou o catálogo, crie uma migração

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `codigo` | `text` |  | PK | Código do serviço. NAO_INFORMADO só aparece em pergunta do chat sem serviço marcado |
| `nome` | `text` |  |  | Nome |
| `tag` | `text` |  |  | Rótulo curto |

### `gold.dim_situacao`

Situações da solicitação (docs/01 §10)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `codigo` | `text` |  | PK | Código, igual a app.situacao_solicitacao |
| `nome` | `text` |  |  | Nome para exibição |
| `aberta` | `boolean` |  |  | Se a solicitação ainda está em andamento. Falso nas situações finais |

### `gold.dim_tempo`

Calendário de 2020 a 2040, com todos os dias. Permite mostrar dia sem movimento como zero

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `data` | `date` |  | PK | Dia (America/Cuiaba) |
| `semana_inicio` | `date` |  |  | Segunda-feira da semana do dia |

### `gold.fato_citacao`

Uma linha por citação em resposta do chat

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `conversa_id` | `uuid` |  | FK → gold.fato_interacao_chat, PK | Conversa |
| `numero` | `integer` |  | FK → gold.fato_interacao_chat, PK | Interação da conversa |
| `indice` | `integer` |  | PK | Número [n] da citação na resposta |
| `documento_id` | `text` |  | FK → gold.dim_documento | Documento citado |
| `data` | `date` |  | FK → gold.dim_tempo | Dia da resposta (America/Cuiaba) |

### `gold.fato_interacao_chat`

Uma linha por pergunta do chat com a resposta. Mensagens seguidas do usuário contam como uma pergunta. Conversa apagada sai daqui na carga seguinte

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `conversa_id` | `uuid` |  | PK | Conversa, para contar conversas. É pseudônimo: quem lê app.conversa chega à conta |
| `numero` | `integer` |  | PK | Ordem na conversa, a partir de 1 |
| `data` | `date` |  | FK → gold.dim_tempo | Dia da última mensagem da interação (America/Cuiaba) |
| `ocorrida_em` | `timestamp with time zone` |  |  | Horário da última mensagem da interação |
| `servicos` | `text[]` |  |  | Serviços da pergunta; sem eles, os da conversa; sem nenhum, NAO_INFORMADO. Pode ter mais de um: a soma por serviço passa do total |
| `teve_evidencia` | `boolean` | sim |  | Se a resposta teve fonte no acervo. Nulo sem resposta, com resposta bloqueada por guardrail ou com resposta do sistema (ex.: andamento de protocolo) |
| `avaliacao` | `text` | sim |  | positivo ou negativo. Nula sem feedback |
| `conversa_com_solicitacao` | `boolean` |  |  | Se a conversa gerou solicitação. Repete em todas as linhas da conversa |
| `custo_usd` | `numeric(14,8)` |  |  | Custo conhecido das chamadas de IA ligadas às mensagens, em dólares |

### `gold.fato_revisao`

Uma linha por decisão humana sobre minuta individual. Decisões sobre relatório gerencial não entram

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Decisão (app.revisao) |
| `protocolo` | `text` |  | FK → gold.fato_solicitacao | Solicitação da minuta |
| `revisor_id` | `integer` |  | FK → gold.dim_revisor | Quem decidiu |
| `decisao` | `text` |  |  | aprovar, reprovar ou corrigir |
| `data` | `date` |  | FK → gold.dim_tempo | Dia da decisão (America/Cuiaba) |
| `prazo_sla` | `date` | sim |  | Vencimento da revisão na primeira carga depois da decisão. Não muda se a solicitação ganhar prazo novo |

### `gold.fato_solicitacao`

Uma linha por solicitação, atualizada a cada carga

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `protocolo` | `text` |  | PK | Protocolo |
| `servico_codigo` | `text` |  | FK → gold.dim_servico | Serviço pedido |
| `situacao_codigo` | `text` |  | FK → gold.dim_situacao | Situação atual |
| `canal_codigo` | `text` |  | FK → gold.dim_canal | Canal de abertura. Continua chat mesmo depois que a conversa é apagada |
| `responsavel_id` | `integer` | sim | FK → gold.dim_revisor | Servidor responsável. Nulo se ninguém assumiu |
| `data_recebimento` | `date` |  | FK → gold.dim_tempo | Dia do recebimento (America/Cuiaba) |
| `prazo_sla` | `date` | sim |  | Vencimento atual da revisão (RN04) |
| `prazo_complementacao` | `date` | sim |  | Prazo do solicitante para complementar (RN03) |
| `horas_ate_resposta` | `numeric` | sim |  | Horas corridas do recebimento à situação respondida. Nula se não respondida |
| `custo_usd` | `numeric(14,8)` |  |  | Custo conhecido das chamadas de IA do processamento, em dólares |

### `gold.fato_transicao`

Uma linha por mudança de situação (app.historico_situacao)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `bigint` |  | PK | Ordem de gravação na origem |
| `protocolo` | `text` |  | FK → gold.fato_solicitacao | Solicitação |
| `de` | `text` | sim | FK → gold.dim_situacao | Situação anterior. Nula no recebimento |
| `para` | `text` |  | FK → gold.dim_situacao | Nova situação |
| `data` | `date` |  | FK → gold.dim_tempo | Dia da mudança (America/Cuiaba) |

### Funções de `gold`

| Função | Devolve | Descrição |
|---|---|---|
| `carregar()` | `jsonb` | Atualiza a gold a partir de app, audit e silver, tudo ou nada, e devolve as contagens gravadas em silver.execucao_pipeline. Pode ser repetida |
| `data_referencia()` | `date` | Dia da última carga da gold (America/Cuiaba) |
| `indicadores(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(codigo text, nome text, valor numeric, unidade text, numerador numeric, denominador numeric, definicao text)` | Números do topo do dashboard e indicadores de docs/01 §8.3, no formato Indicador do contrato |
| `interacoes_do_filtro(p_inicio date, p_fim date, p_servicos text[])` | `SETOF gold.fato_interacao_chat` | Base interna dos indicadores: perguntas do chat no período, com ao menos um dos serviços. Chat não tem situação |
| `kpi_g1(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(dia date, quantidade bigint)` | Solicitações por dia de recebimento. Dia sem movimento aparece com zero, até o dia da última carga. |
| `kpi_g2(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(servico text, servico_nome text, quantidade bigint, percentual numeric)` | Solicitações recebidas no período, por serviço. Percentual = solicitações do serviço / solicitações do filtro. |
| `kpi_g3(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(semana date, situacao text, situacao_nome text, quantidade bigint)` | Solicitações por semana de recebimento (segunda-feira) e situação atual. Combinação sem solicitação não aparece. |
| `kpi_g4(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(servico text, servico_nome text, respondidas bigint, mediana_horas numeric, p90_horas numeric)` | Horas corridas do recebimento à resposta, por serviço: mediana e percentil 90. Só solicitações respondidas, pelo dia do recebimento. |
| `kpi_g5(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(semana date, aprovadas bigint, reprovadas bigint, taxa_aprovacao numeric)` | Decisões por semana (segunda-feira). Taxa = aprovadas / (aprovadas + reprovadas). Pedido de correção não entra. Semana sem decisão tem taxa nula. |
| `kpi_g6(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(servico text, servico_nome text, quantidade bigint)` | Perguntas do chat respondidas sem evidência no acervo, por serviço. Pergunta com dois serviços conta nos dois. O filtro de situação não se aplica. |
| `momento_referencia()` | `timestamp with time zone` | Fim da última carga da gold. É o "agora" dos indicadores: o que veio depois ainda não está na gold |
| `prazo_conversa_encerrada()` | `interval` | Parâmetro da simulação: tempo sem mensagem para a conversa contar como encerrada |
| `revisoes_do_filtro(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `SETOF gold.fato_revisao` | Base interna dos indicadores: decisões tomadas no período, por serviço e situação atual da solicitação |
| `snapshot_indicadores(filtros jsonb)` | `jsonb` | Todos os indicadores num só JSON, única entrada do LLM no relatório (docs/01 §8.4). Filtros: inicio, fim, servicos, situacoes. versao_dados é o SHA-256 do conteúdo, sem gerado_em |
| `solicitacoes_do_filtro(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `SETOF gold.fato_solicitacao` | Base interna dos indicadores: solicitações recebidas no período, por serviço e situação atual |
| `tab_t1(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(protocolo text, servico text, servico_nome text, situacao text, situacao_nome text, dias_em_aberto integer, prazo date, responsavel text)` | Solicitações do período ainda abertas, da mais antiga para a mais nova. Prazo: o do solicitante em aguardando_complementacao, o da revisão nas demais. |
| `tab_t2(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(servico text, servico_nome text, quantidade bigint, percentual numeric, aprovadas bigint, reprovadas bigint, pendentes bigint, mediana_horas numeric)` | Solicitações recebidas no período, por serviço. Aprovadas e reprovadas: solicitações com ao menos uma decisão desse tipo; a mesma pode estar nas duas. Pendentes: ainda abertas. |
| `tab_t3(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(revisor text, em_analise bigint, vencendo bigint, vencidas bigint)` | Solicitações do período em aguardando_revisao ou em_correcao, por responsável. Vencendo: prazo de hoje até 2 dias úteis à frente. Revisor nulo: ninguém assumiu. |
| `tab_t4(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(servico text, servico_nome text, frequencia bigint, ultima_ocorrencia date)` | Perguntas do chat respondidas sem evidência, por serviço, com a data da última. O texto da pergunta ainda não está disponível. O filtro de situação não se aplica. |
| `tab_t6(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])` | `TABLE(documento_id text, titulo text, vigencia text, vigencia_inicio date, vigencia_fim date, citacoes bigint, ultima_atualizacao date)` | Citações nas respostas do chat, por documento. Duas citações do mesmo documento na mesma resposta contam duas vezes. O filtro de situação não se aplica. |

## `qualidade`

Regras de qualidade de dados e resultados

### `qualidade.execucao`

Uma linha por chamada de qualidade.avaliar(). Retenção: dias_retencao_qualidade (90 dias), apagada pela própria avaliar(); a última execução concluída é sempre mantida

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador da execução |
| `status` | `text` |  |  | concluida_com_erros: alguma regra falhou ao ser medida; as demais foram medidas. Valores: `em_andamento`, `concluida`, `concluida_com_erros` |
| `executado_por` | `text` |  |  | Papel de banco efetivo de quem chamou a avaliação (o SET ROLE; sem ele, o usuário da sessão). Nome técnico, não é pessoa |
| `iniciada_em` | `timestamp with time zone` |  |  | Início da avaliação |
| `concluida_em` | `timestamp with time zone` | sim |  | Fim da avaliação |

### `qualidade.parametro`

Prazos e limites usados pelas regras. É o único lugar onde eles ficam

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `codigo` | `text` |  | PK | Nome do parâmetro |
| `valor` | `integer` |  |  | Valor inteiro, na unidade indicada |
| `unidade` | `text` |  |  | Unidade do valor (dias, minutos, itens) |
| `simulacao` | `boolean` |  |  | Verdadeiro quando o valor é prazo interno da simulação, sem fonte oficial |
| `fonte` | `text` |  |  | De onde vem o valor, ou por que é simulação |

### `qualidade.regra`

Regras de qualidade de dados. O cálculo de cada uma está em qualidade.medir(), com o mesmo código

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `codigo` | `text` |  | PK | Código da regra (DQ01, DQ02...) |
| `nome` | `text` |  |  | Nome curto, mostrado na tabela T5 |
| `dimensao` | `text` |  |  | Dimensão de qualidade avaliada. Valores: `completude`, `unicidade`, `validade`, `consistencia`, `atualidade` |
| `descricao` | `text` |  |  | O que a regra confere e o que conta como falha, em linguagem simples |
| `severidade` | `text` |  |  | Gravidade de uma falha: alta, media ou baixa. Valores: `alta`, `media`, `baixa` |
| `como_corrigir` | `text` |  |  | Primeiro passo para investigar e corrigir quando a regra falha |
| `ativa` | `boolean` |  |  | Regra desligada não é medida nem aparece na T5 |

### `qualidade.resultado`

Resultado de cada regra em cada execução. Falha ao medir é erro, nunca 100%. Retenção: sai junto com a execução (dias_retencao_qualidade)

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `execucao_id` | `uuid` |  | FK → qualidade.execucao, PK | Execução a que o resultado pertence |
| `regra_codigo` | `text` |  | FK → qualidade.regra, PK | Regra medida |
| `situacao` | `text` |  |  | avaliada, sem_registros (nada a avaliar, conformidade nula) ou erro (não foi possível medir). Valores: `avaliada`, `sem_registros`, `erro` |
| `avaliados` | `bigint` | sim |  | Registros que a regra examinou. Nulo em caso de erro |
| `falhas` | `bigint` | sim |  | Registros que violam a regra. Nulo em caso de erro |
| `conformidade` | `numeric(5,2)` | sim |  | Percentual de registros sem falha, de 0 a 100, truncado (100 só se não há falha). Nulo quando não há registros ou houve erro |
| `amostra` | `text[]` |  |  | Até tamanho_amostra identificadores técnicos de registros com falha (id, protocolo, sequência). Nunca texto nem dado pessoal. Fora do alcance da API: seplag_app não lê esta coluna |
| `erro_sqlstate` | `text` | sim |  | Código SQLSTATE do erro ao medir. A mensagem não é guardada, pois pode conter valores dos dados |
| `medido_em` | `timestamp with time zone` |  |  | Quando a regra foi medida |

### `qualidade.vw_t5` (view)

Tabela T5: regra, registros avaliados, falhas e % de conformidade da última execução. Sem registros ou com erro, o % é nulo

| Coluna | Tipo | Descrição |
|---|---|---|
| `codigo` | `text` | Código da regra (DQ01 a DQ14) |
| `regra` | `text` | Nome da regra |
| `dimensao` | `text` | Aspecto da qualidade que a regra mede |
| `severidade` | `text` | Gravidade da falha: alta, media ou baixa |
| `registros_avaliados` | `bigint` | Quantos registros a regra avaliou. Nulo se deu erro ou se ainda não foi medida |
| `falhas` | `bigint` | Quantos registros falharam. Nulo se deu erro ou se ainda não foi medida |
| `conformidade_pct` | `numeric(5,2)` | Percentual sem falha, de 0 a 100, truncado em 2 casas. Nulo se não havia registros, se deu erro ou se ainda não foi medida |
| `situacao` | `text` | Resultado da medição; nao_executada se a regra não foi medida na última execução |
| `medido_em` | `timestamp with time zone` | Fim da última execução concluída. Nulo se nunca houve |

### Funções de `qualidade`

| Função | Devolve | Descrição |
|---|---|---|
| `avaliar()` | `uuid` | Mede todas as regras ativas, apaga execuções além de dias_retencao_qualidade (mantendo a última concluída) e devolve o id da execução. A rotina diária deverá chamá-la com o papel seplag_app (depende do Núcleo; ainda não chama) |
| `medir(p_codigo text, OUT avaliados bigint, OUT falhas bigint, OUT amostra text[])` | `record` | Calcula uma regra: registros avaliados, falhas e amostra de identificadores. Uso exclusivo de qualidade.avaliar(), que a chama com os direitos do dono |

## `audit`

Auditoria append-only e execuções do agente

### `audit.chamada_ferramenta`

Ferramentas chamadas em cada execução

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `execucao_id` | `uuid` |  | FK → audit.execucao_agente | Execução |
| `ferramenta` | `text` |  |  | Nome da ferramenta |
| `entrada` | `jsonb` | sim |  | Parâmetros, com dados pessoais mascarados. Anulado pela retenção ou pela anonimização do titular |
| `saida` | `jsonb` | sim |  | Resultado resumido, com dados pessoais mascarados. Anulado pela retenção ou pela anonimização do titular |
| `status` | `text` |  |  | Resultado. Valores: `ok`, `erro`, `timeout` |
| `tentativa` | `smallint` |  |  | Número da tentativa |
| `latencia_ms` | `integer` | sim |  | Duração em milissegundos |
| `criado_em` | `timestamp with time zone` |  |  | Chamada |

### `audit.chamada_llm`

Chamadas a modelos de IA, com consumo e custo. Só metadados, nunca o texto enviado ou recebido

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador desta chamada (chamada_id no cliente LLM) |
| `execucao_id` | `uuid` | sim | FK → audit.execucao_agente | Execução do agente, que reúne várias chamadas. O título da conversa fica na execução da mensagem que o gerou. Nula em chamada avulsa ou se a execução não foi gravada |
| `operacao` | `text` |  |  | Tipo de chamada: completar, completar_estruturado, transmitir, embeddings, ocr (visão) ou transcricao (áudio). Valores: `completar`, `completar_estruturado`, `transmitir`, `embeddings`, `ocr`, `transcricao` |
| `modelo` | `text` |  |  | Modelo usado |
| `prompt_versao` | `text` | sim |  | Prompt e versão, no formato nome@1.2.3 |
| `tokens_entrada` | `integer` | sim |  | Tokens enviados. Nulo = desconhecido |
| `tokens_entrada_cache` | `integer` | sim |  | Parte dos tokens enviados lida do cache. Nulo = desconhecido |
| `tokens_saida` | `integer` | sim |  | Tokens recebidos. Nulo = desconhecido |
| `custo_usd` | `numeric(14,8)` | sim |  | Custo em dólares. Nulo = desconhecido, que não é zero |
| `tabela_precos_versao` | `text` | sim |  | Versão da tabela de preços usada no cálculo |
| `custo_conferido` | `boolean` |  |  | Se o preço foi conferido na tabela oficial |
| `latencia_ms` | `integer` | sim |  | Duração em milissegundos |
| `primeiro_token_ms` | `integer` | sim |  | Tempo até o primeiro token, em milissegundos |
| `tentativas` | `smallint` |  |  | Quantas tentativas a chamada usou |
| `status` | `text` |  |  | Resultado. Valores: `ok`, `erro`, `timeout` |
| `erro` | `text` | sim |  | Só o nome da classe do erro (ex.: RateLimitError), nunca a mensagem |
| `correlation_id` | `text` | sim |  | Liga a chamada aos logs da requisição |
| `criado_em` | `timestamp with time zone` |  |  | Chamada |

### `audit.evento`

Eventos de auditoria. Só aceita INSERT, por trigger e porque o papel seplag_app não tem outro direito; cada linha guarda o hash da anterior

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `sequencia` | `bigint` |  | PK | Posição na cadeia, a partir de 1 e sem lacunas |
| `tipo` | `text` |  |  | Tipo do evento (ex.: revisao.decisao) |
| `entidade` | `text` |  |  | Tipo do alvo (ex.: solicitacao) |
| `entidade_id` | `text` | sim |  | Identificador do alvo |
| `ator_id` | `uuid` | sim |  | Quem provocou. Nulo quando foi o sistema. Sem chave estrangeira, para sobreviver à exclusão da conta |
| `ator_papel` | `text` |  |  | Papel exercido, ou sistema |
| `dados` | `jsonb` |  |  | Detalhes, sem dado pessoal em claro |
| `correlation_id` | `text` | sim |  | Liga o evento aos logs da requisição |
| `ocorrido_em` | `timestamp with time zone` |  |  | Quando ocorreu |
| `canonico` | `text` |  |  | JSON canônico do evento, exatamente como entrou no hash (seplag_ia.dominio.auditoria) |
| `hash_anterior` | `text` |  | UK | Hash do evento anterior. 64 zeros no primeiro |
| `hash` | `text` |  | UK | SHA-256 de hash_anterior + canonico |

### `audit.execucao_agente`

Execuções do agente e do workflow (RF12). A linha abre no início, em_andamento, e é fechada no fim com status, custo e erro

| Coluna | Tipo | Pode faltar | Chave | Descrição |
|---|---|---|---|---|
| `id` | `uuid` |  | PK | Identificador |
| `alvo` | `text` |  |  | Tipo da execução (TipoExecucaoAgente no contrato). Valores: `chat`, `processar_solicitacao`, `relatorio_gerencial` |
| `alvo_id` | `uuid` | sim |  | O que foi processado: id da mensagem (chat), da solicitação ou do relatório, conforme alvo |
| `status` | `text` |  |  | Andamento. em_andamento: aberta e ainda não fechada. interrompida: encerrada no meio (tempo limite da hospedagem, deploy ou queda). Se o processo morrer, a linha só vira interrompida quando outra execução do mesmo alvo começa; no chat, continua em_andamento. Valores: `em_andamento`, `concluida`, `erro`, `interrompida` |
| `passos` | `integer` |  |  | Etapas executadas |
| `custo_usd` | `numeric(14,8)` | sim |  | Custo total em dólares. Nulo se o custo de alguma chamada for desconhecido, enquanto em_andamento ou se a execução foi interrompida |
| `erro` | `text` | sim |  | Código do erro. Anulado pela retenção ou pela anonimização do titular |
| `correlation_id` | `text` | sim |  | Liga a execução aos logs da requisição |
| `iniciado_em` | `timestamp with time zone` |  |  | Início |
| `concluido_em` | `timestamp with time zone` | sim |  | Fim. Nulo enquanto em_andamento |

### Funções de `audit`

| Função | Devolve | Descrição |
|---|---|---|
| `bloquear_alteracao()` | `trigger` | Trigger: recusa a operação em tabelas imutáveis |
| `conferir_evento()` | `trigger` | Trigger: recusa evento que não continua a cadeia ou com hash errado |
| `evento_integro(e audit.evento)` | `boolean` | Se o hash confere com o JSON canônico e o JSON canônico confere com as colunas |
| `verificar_cadeia()` | `bigint` | Primeira sequência adulterada, ou nulo se a cadeia está íntegra. Não detecta a remoção dos últimos eventos |
