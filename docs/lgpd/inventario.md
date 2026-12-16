# Inventário de dados pessoais

Que dados pessoais o sistema guarda, para quê, por quanto tempo e quem vê (RNF-LGPD-07; registro das operações do art. 37 da [LGPD](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm)).

> Protótipo acadêmico: todos os dados são **fictícios** (RNF-LGPD-01). As bases legais são uma **proposta da equipe**. Num uso real, quem confirma é o encarregado e o jurídico do órgão.

Relacionados: [RIPD](ripd.md), [política de privacidade](politica-privacidade.md), [termo de uso](termo-de-uso.md), [dicionário de dados](../dados/dicionario.md).

## Tratamentos

| Tratamento | Dados | Finalidade | Base legal proposta | Quem vê |
|---|---|---|---|---|
| Conta e acesso | Nome, CPF, e-mail, telefone (opcional), nome de exibição, hash da senha, códigos por e-mail, sessões | Identificar quem pede e proteger a conta | Art. 7º, III, e art. 23 (atendimento de finalidade pública) | O titular. A equipe vê o CPF mascarado; o completo exige `cpf:ver_completo`, com registro previsto no contrato da API |
| Chat | Mensagens, título, resumo, avaliações, anexos | Responder dúvidas sobre os serviços e apontar lacunas do acervo | Art. 7º, III, e art. 23 | O titular. Quem tem `acervo:gerenciar` vê as perguntas sem resposta feitas por 2 ou mais pessoas, com o texto mascarado e sem o autor. O modelo de IA recebe o texto mascarado; áudio, foto e PDF digitalizado vão como estão |
| Solicitações | Descrição, campos, anexos, situação, histórico, minutas e revisões | Analisar e responder o pedido | Art. 7º, III, e art. 23. Dado sensível (art. 5º, II), como um laudo anexado: art. 11, II, "b" | O titular (só a parte pública) e a equipe com `solicitacao:ver_conteudo` |
| Avisos | Destinatário, título, texto, resultado do envio | Avisar prazos e respostas | Art. 7º, III, e art. 23 | O titular ou o servidor avisado |
| Preferências de acessibilidade | Tamanho do texto, contraste, leitura em voz, resposta completa | Mostrar a tela do jeito que a pessoa precisa | Podem sugerir uma deficiência, então seguem o cuidado do dado sensível: art. 11, II, "b" | Só o titular. Não vão para painel, log, auditoria nem tela da equipe |
| Preferências de aviso | Quais avisos vão por e-mail | Respeitar a escolha da pessoa | Art. 7º, III, e art. 23 | O titular |
| Convites da equipe | Nome e e-mail do convidado, perfis, quem convidou | Dar acesso a servidores sem autocadastro | Art. 7º, III, e art. 23 | `admin:gerenciar`, com o e-mail mascarado |
| Relatos de acessibilidade | Texto do problema, tela e, se a pessoa quiser, o código do erro | Corrigir barreiras | Sem conta, sessão nem IP. Mas a pessoa pode se identificar no texto, e o código do erro pode levar à conta por até 90 dias: art. 7º, III, e art. 23, e art. 11, II, "b", se ela contar algo de saúde | `admin:gerenciar`, com o texto mascarado |
| Aceites | Documento, versão e data do aceite | Provar que o titular foi informado | Art. 7º, II (dever de transparência do art. 9º) | O titular |
| Equipe | Quem editou, revisou e decidiu | Segregação de funções e prestação de contas | Art. 7º, II e III | Gestor e auditor. No painel, só `Revisor 01` |
| Auditoria e logs técnicos | Identificador interno de quem agiu, ação, data, erros | Segurança e prestação de contas | Art. 7º, II (registro das operações, art. 37) | `auditoria:ver` |
| Acervo | Nomes de autoridades que aparecem em normas e páginas oficiais | Fundamentar as respostas | Art. 7º, § 3º (acesso público) | Todos, nas citações |
| Painel e relatório | Nada direto: contagens, protocolos e pseudônimos | Gestão do serviço | Art. 7º, III, e art. 23 | `dashboard:ver` |

**Com quem é compartilhado:** OpenAI (modelo de IA: texto mascarado, e áudio, foto e PDF digitalizado como foram enviados), e Gmail (e-mails). A API, as telas e o banco rodam localmente (ADR-009), sem hospedagem de terceiros. Eles podem processar dados fora do Brasil, o que exige uma das garantias do art. 33. Não há compartilhamento com outros órgãos.

## Por quanto tempo

Os prazos vêm de [`config/dominio/retencao.json`](../../config/dominio/retencao.json) (RNF-LGPD-06). A rotina que os aplica está pronta e testada, mas **nada a executa todo dia**: o agendamento ficou fora do MVP (#33).

| Categoria | Prazo | Como termina |
|---|---|---|
| `conversas` | 180 dias | Exclusão, contada da última mensagem. Leva junto os anexos que não foram para uma solicitação |
| `otp` | 90 dias | Exclusão. O desafio fictício (sem destinatário, #143) sai 1 dia depois de expirar. Os convites da equipe seguem os 90 dias, contados do fim da validade (proposta da equipe) |
| `logs_tecnicos` | 90 dias | Sessões, contadores e chaves: exclusão. Texto das ferramentas, códigos de erro do agente e código de suporte dos relatos: apagados, e a linha fica sem ele |
| `auditoria` | 1825 dias | **Ainda não é apagada:** a rotina só conta o que venceu ([motivo](../dados/modelo-operacional.md#retenção-lgpd)) |

**Resultados de qualidade** (`qualidade.execucao` e `qualidade.resultado`, com a `amostra` de protocolos): 90 dias, pelo parâmetro `dias_retencao_qualidade` em `qualidade.parametro`, fora do `retencao.json`. A própria `qualidade.avaliar()` apaga as execuções mais antigas e os resultados delas, nunca a última execução concluída ([`qualidade.md`](../dados/qualidade.md)). Hoje nada chama a função: a limpeza depende da rotina diária (Núcleo, #10).

**Sem prazo definido.** O RNF-LGPD-06 não trata destes dados, e a equipe precisa decidir:

- conta inativa e cadastro nunca confirmado;
- solicitações, com anexos, etapas do processamento, minutas e revisões;
- avisos, aceites e relatórios;
- texto dos relatos de acessibilidade.

Até lá, se o titular pedir a exclusão da conta, os avisos dele são apagados e as solicitações perdem os textos e os anexos. Aceites, relatórios e relatos de acessibilidade ficam sem prazo.

## Quando o titular pede a exclusão

`seplag_ia.dados.titular.anonimizar_titular()` apaga as conversas, os anexos, as etapas do processamento, os códigos, as sessões, os avisos, as preferências e os convites do titular, e remove os textos das solicitações dele. Ficam o protocolo, o serviço, as datas, as decisões, os aceites e a auditoria, ligados só a um identificador interno.

Esse identificador é um pseudônimo, mas deixa de levar a uma pessoa, porque os dados da conta são eliminados. Limites:

- o pedido é recusado enquanto houver solicitação em andamento;
- dado pessoal gravado por engano em `audit.evento` ou em `app.solicitacao.idempotency_key` não pode ser removido;
- os contadores de login (`app.limite_requisicao`) não têm ligação com a conta e só saem pelo prazo de 90 dias;
- o relato de acessibilidade não guarda quem enviou. A exclusão retira o código de suporte que leva aos registros do titular, mas não acha o texto;
- convite não aceito, enviado para um e-mail que o titular já trocou, só sai pelo prazo;
- arquivo que um servidor anexou à solicitação de outra pessoa fica com a solicitação.

Para excluir uma conversa só, a API deve usar `excluir_conversa()`, que limpa também o que o agente guardou sobre ela.

## Colunas com dado pessoal

Tudo que é texto, JSON ou binário no banco está em uma das duas listas abaixo, e um teste (`tests/integration/test_lgpd.py`) falha quando uma coluna nova não está. Ficam de fora as colunas com lista fechada de valores no banco (situação, serviço e papel). A camada `gold` fica de fora porque tem a própria lista fechada de colunas, conferida em `test_gold.py`.

| Tabela | Colunas | O que pode ter |
|---|---|---|
| `app.usuario` | `nome_cifrado`, `cpf_cifrado`, `cpf_hmac`, `email_cifrado`, `email_hmac`, `telefone_cifrado`, `nome_exibicao`, `senha_hash` | Identificação e credencial. Só `nome_exibicao` fica em claro |
| `app.otp` | `codigo_hmac` | Código por e-mail, só como HMAC |
| `app.refresh_token` | `hash` | Credencial de sessão, só como hash |
| `app.limite_requisicao` | `chave` | Hash do CPF ou e-mail digitado no login. **Hoje é SHA-256 sem chave**, que permite descobrir o CPF por tentativa: precisa virar HMAC antes de ir para o banco |
| `app.idempotencia` | `chave`, `corpo_hash` | Hash do pedido enviado |
| `app.conversa` | `titulo_cifrado`, `resumo_cifrado` | Texto derivado do que o titular escreveu |
| `app.mensagem` | `conteudo_cifrado` | Qualquer dado que o titular digitar |
| `app.feedback` | `comentario_cifrado` | Texto livre |
| `app.solicitacao` | `protocolo`, `descricao_cifrado`, `campos`, `campos_cifrado`, `pendencias` | O pedido. O protocolo identifica o titular para quem tem acesso à conta |
| `app.processamento_etapa` | `item`, `chave_entrada`, `saida_cifrado` | Identificador do anexo, hash da entrada e saída da etapa, que pode ter texto de anexo. O banco apaga a saída quando a solicitação termina |
| `app.pedido_complementacao` | `pendencias`, `mensagem_cifrado`, `resposta_cifrado` | O que a equipe pediu e o que o titular respondeu |
| `app.historico_situacao` | `motivo` | Texto livre mascarado |
| `app.anexo` | `nome_arquivo` | Nome dado pelo titular |
| `bronze.arquivo` | `conteudo`, `sha256` | Documento enviado, inclusive com dado sensível, em claro |
| `app.dicionario_resposta` | `conteudo` | Análise e minuta, com CPF, e-mail e telefone mascarados |
| `app.revisao` | `justificativa` | Texto livre do revisor |
| `app.notificacao` | `titulo`, `texto`, `chave_unica` | Aviso e protocolo |
| `app.convite` | `nome_cifrado`, `email_cifrado`, `email_hmac`, `token_hash` | Identificação do convidado e credencial, só como hash |
| `app.preferencia_acessibilidade` | `tamanho_texto` | Pode sugerir uma deficiência, como as outras colunas da tabela (`alto_contraste`, `leitura_automatica` e `resposta_completa`) |
| `app.relato_acessibilidade` | `texto_cifrado` | Texto livre, sem conta, mascarado e cifrado. `codigo_suporte` pode levar à conta por até 90 dias |
| `app.relatorio_versao` | `texto_markdown` | Texto editável pelo gestor. Não deveria ter dado pessoal |
| `audit.evento` | `entidade_id`, `dados`, `canonico` | Identificadores internos. Não deveria ter dado pessoal direto |
| `audit.chamada_ferramenta` | `entrada`, `saida` | Pergunta e resultado, mascarados |
| `qualidade.resultado` | `amostra` | Protocolos e identificadores (pseudônimo). Só o dono do banco lê: `seplag_app` não tem acesso à coluna (#208) |
| `app.citacao` | `trecho` | Nomes de autoridades em norma pública |
| `bronze.acervo_catalogo_raw` | `conteudo` | Idem |
| `silver.documento_pagina` | `texto` | Idem |
| `quarentena.registro` | `detalhe` | Idem |
| `rag.chunk` | `texto` | Idem |
| `silver.fato` | `afirmacao`, `trecho_literal` | Idem |

As colunas que guardam o identificador da conta (`usuario_id`, `ator_id`, `revisor_id` e outras) também são dado pessoal enquanto a conta existir. `silver.revisor_pseudonimo` liga o servidor ao pseudônimo do painel, e a API não a lê.

**Ainda não têm tabela:** troca de e-mail e pedidos de exclusão (#39). Entram aqui junto com a migração.

## Colunas sem dado pessoal

Códigos, situações, hashes técnicos e textos do próprio sistema. Duas ressalvas:

- `app.solicitacao.idempotency_key` deve ser um UUID aleatório, como pede o contrato, mas hoje nem a API nem o banco conferem o formato. Como a chave não pode mudar, o que estiver nela fica depois da anonimização.
- Os campos de erro só aceitam um código curto (letras sem acento, números, ponto e `_`). O banco recusa frases e e-mails, mas não distingue um código de uma sequência de números.

| Tabela | Colunas |
|---|---|
| `app.anexo` | `tipo`, `situacao_extracao` |
| `app.citacao` | `documento_id`, `chunk_id`, `titulo`, `url` |
| `app.consentimento` | `tipo`, `versao` |
| `app.conversa` | `tags` |
| `app.convite` | `situacao` |
| `app.dicionario_resposta` | `origem` |
| `app.feedback` | `avaliacao`, `motivo` |
| `app.historico_situacao` | `ator_papel`, `correlation_id` |
| `app.idempotencia` | `operacao` |
| `app.mensagem` | `papel`, `tags` |
| `app.notificacao` | `tipo`, `email_status`, `email_erro` |
| `app.otp` | `finalidade` |
| `app.papel` | `descricao` |
| `app.papel_permissao` | `permissao` |
| `app.preferencia_notificacao` | `tipo` |
| `app.processamento_etapa` | `etapa`, `status`, `erro_codigo` |
| `app.relato_acessibilidade` | `pagina` |
| `app.relatorio_gerencial` | `filtros` |
| `app.relatorio_versao` | `origem`, `snapshot`, `versao_dados`, `indicadores_usados`, `alertas`, `modelo`, `prompt_versao` |
| `app.revisao` | `alvo_tipo`, `decisao` |
| `app.solicitacao` | `idempotency_key` |
| `app.transicao_permitida` | `descricao` |
| `app.transicao_relatorio_permitida` | `descricao` |
| `app.usuario` | `status` |
| `audit.chamada_ferramenta` | `ferramenta`, `status` |
| `audit.chamada_llm` | `operacao`, `modelo`, `prompt_versao`, `tabela_precos_versao`, `status`, `erro`, `correlation_id` |
| `audit.evento` | `tipo`, `entidade`, `ator_papel`, `correlation_id`, `hash_anterior`, `hash` |
| `audit.execucao_agente` | `alvo`, `status`, `erro`, `correlation_id` |
| `bronze.acervo_catalogo_raw` | `lote`, `origem_dado`, `sha256` |
| `bronze.arquivo` | `mime`, `origem_dado` |
| `qualidade.execucao` | `status`, `executado_por` |
| `qualidade.parametro` | `codigo`, `unidade`, `fonte` |
| `qualidade.regra` | `codigo`, `nome`, `dimensao`, `descricao`, `severidade`, `como_corrigir` |
| `qualidade.resultado` | `regra_codigo`, `situacao`, `erro_sqlstate` |
| `quarentena.registro` | `etapa`, `referencia`, `motivo` |
| `rag.chunk` | `chunk_id`, `documento_id`, `secao`, `sha256`, `sha256_documento`, `versao_chunker`, `modelo_embedding` |
| `rag.embedding_cache` | `sha256`, `modelo` |
| `silver.documento` | `id`, `titulo`, `orgao`, `tipo`, `numero_ato`, `formato`, `url`, `url_arquivo`, `versao_informada`, `situacao`, `alterado_por`, `servicos`, `finalidade`, `publico_alvo`, `confiabilidade` |
| `silver.documento_pagina` | `metodo` |
| `silver.documento_versao` | `documento_id`, `url_final`, `status_extracao`, `extrator` |
| `silver.execucao_pipeline` | `pipeline`, `status`, `resumo` |
| `silver.fato` | `id`, `documento_id`, `tipo_fato`, `localizacao`, `confianca` |

## Colunas de outros tipos

O teste não confere identificadores, números, datas e vetores. Os do processamento automático e do índice da busca:

- **`app.processamento_etapa`:** `solicitacao_id` leva ao titular enquanto a conta existir. `rodada`, `execucao_id` e `concluida_em` são técnicos. A linha inteira sai na exclusão da conta, mas uma execução atrasada ainda pode gravar uma linha, sem a saída.
- **`app.solicitacao`:** `processando_ate` e `processando_execucao_id` são a trava do processamento. Não têm dado pessoal e ficam.
- **`rag.chunk`:** `embedding` e `tsv` são derivados de `texto` e podem ter os mesmos nomes de autoridades. `id`, `versao_id`, `ordem`, `pagina`, `tokens_estimados`, `ativo` e `criado_em` são técnicos.
- **`rag.embedding_cache`:** `embedding` é derivado de um trecho do acervo, nunca da pergunta de um usuário. `criado_em` é técnico.
