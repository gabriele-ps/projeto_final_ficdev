# Relatório de Impacto à Proteção de Dados Pessoais (RIPD), versão simplificada

Traz o conteúdo mínimo do art. 38, parágrafo único, da [LGPD](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm): os tipos de dados coletados, a metodologia de coleta e de segurança, e a análise das medidas de redução de risco (art. 5º, XVII).

| | |
|---|---|
| Sistema | Assistente Inteligente SEPLAG-MT, **protótipo acadêmico com dados fictícios**. Não é canal oficial |
| Elaboração | Squad Dados, 13/12/2026. Revisto em 16/12/2026 com o que entrou no MVP |
| Situação | **Proposta.** Aguarda aprovação da líder técnica e, num uso real, do encarregado e do controlador |
| Encarregado | Fictício, ver [política de privacidade](politica-privacidade.md) |

## Dados tratados

A lista completa, com finalidade, base legal, prazo e acesso, está no [inventário](inventario.md). Em resumo:

- **Titulares:** quem usa os serviços da SEPLAG (na maioria servidores e cidadãos) e a equipe que atende.
- **Dados:** identificação (nome, CPF, e-mail, telefone), conteúdo das conversas e das solicitações, anexos, registros de uso, preferências de aviso e de acessibilidade, convites da equipe (nome e e-mail) e relatos de acessibilidade.
- **Dados sensíveis:** o sistema não pede, mas eles podem vir no texto livre, em relatos de acessibilidade ou em anexos, como um laudo médico. As preferências de acessibilidade podem sugerir uma deficiência, então têm o mesmo cuidado: só o titular vê, e elas não vão para painel, log nem auditoria. O mesmo vale para dados de crianças (dependentes), que exigem o cuidado do art. 14.

## Necessidade e proporcionalidade

| Princípio (art. 6º) | Como é atendido |
|---|---|
| Finalidade | Só para responder dúvidas e solicitações. Os dados não treinam modelos nem servem a outro fim |
| Necessidade | Para abrir uma solicitação, só o serviço e a descrição são obrigatórios. O que faltar para a análise é pedido depois, como complementação. O cadastro não pede telefone |
| Transparência | Política e termo em linguagem simples, com versão e aceite registrado |
| Segurança | Ver abaixo |

## Coleta e segurança

O titular digita os dados ou envia arquivos pela tela, e a API os grava no Postgres. Antes de ir ao modelo de IA, o texto passa por `core.privacidade.mascarar()`. Áudio, foto e PDF digitalizado vão como estão, porque é o modelo que os transforma em texto.

**A cifra usada hoje não dá sigilo.** CPF, nome, e-mail, mensagens e descrições passam por um embaralhamento reversível (`CifradorDeTeste`), e quem tiver acesso ao banco e ao código consegue lê-los. Isso só é aceitável porque todos os dados são fictícios. Em `preview` e `producao`, a API se recusa a usar essa cifra e responde 503.

### Medidas em funcionamento

| Medida | Como está em 16/12/2026 |
|---|---|
| Senha com scrypt e sessão curta | Pronto (#26) |
| Bloqueio progressivo do login | Pronto: a partir da 5ª falha seguida, de 1 a 60 minutos, gravado no banco |
| Permissão por perfil em cada operação | Pronto (#27), inclusive nas rotas de solicitação, revisão e chat |
| Cada pessoa só acessa o que é dela | Pronto: a API filtra pelo usuário do token, com testes de isolamento |
| Dados pessoais mascarados antes da IA e nos logs | Pronto para CPF, e-mail, telefone, matrícula e nomes (#107). Matrícula e nome só são reconhecidos depois de um rótulo, como "matrícula" ou "Sr." |
| Conteúdo de documentos e mensagens tratado como não confiável | Pronto: os trechos de documentos vão delimitados para a IA, e o chat bloqueia padrões conhecidos de injeção antes de chamá-la (#55) |
| Auditoria que não pode ser alterada | Pronto no banco (#11) |
| API sem poder de dono do banco | Pronto: cada conexão assume o papel `seplag_app` |
| Painel e relatório sem dado pessoal direto | Pronto, com teste automático (#45) |
| Decisão sempre humana | Pronto: a IA não aprova nem publica, e quem fez a última edição da minuta não a aprova |

### Fora do MVP

Decisão de 14/12/2026 ([`docs/05`](../05-plano-mvp-e-continuidade.md), seção 4). São limitações do protótipo, não tarefas em andamento.

| Medida | Como fica |
|---|---|
| Cifragem real das colunas (#37) | As colunas existem, mas guardam o embaralhamento descrito acima |
| Linhas do banco visíveis só ao dono, RLS (#37) | O isolamento depende só do filtro da API |
| Segundo fator por e-mail (#36) | O login usa só a senha |
| Limite de requisições por usuário (#38) | Só há limites pontuais: 20 mensagens por minuto no chat, bloqueio do login e intervalo entre códigos |
| Exclusão por prazo, automática (#33) | A rotina existe e tem testes (#49), mas nada a executa todo dia |
| Exclusão a pedido do titular (#39, #74) | A rotina existe e tem testes (#49), mas não há tela nem rota para pedir |
| Testes de ataque aos guardrails (#62) | Só os testes automáticos da #55 |

## Riscos

Probabilidade e impacto são estimativas da equipe, supondo as medidas da coluna "O que reduz" em funcionamento.

| # | Risco | Prob. | Impacto | O que reduz | O que sobra |
|---|---|---|---|---|---|
| R1 | Dado pessoal chega ao modelo de IA fora do país | Média | Alto | Mascaramento antes do envio | Nome ou matrícula sem rótulo, nome em minúsculas, endereço, RG e dado de saúde em texto livre ainda passam. Áudio, foto e PDF digitalizado vão inteiros, por exemplo a foto de um RG |
| R2 | Vazamento do banco | Baixa | Alto | Hash de senha, papel sem privilégios e só dados fictícios | A cifra atual não protege: CPF, nome, e-mail, mensagens e descrições podem ser lidos. Anexos, minutas, justificativas, preferências de acessibilidade e outros dados continuam em claro ([lista](../dados/modelo-operacional.md#limitações-conhecidas)). A cifragem real ficou fora do MVP (#37) |
| R3 | Alguém da equipe consulta dado sem precisar | Média | Alto | Permissão por perfil. Sem `solicitacao:ver_conteudo`, a descrição não aparece e os dados extraídos vêm mascarados | Quem tem `solicitacao:ver_conteudo` vê qualquer solicitação, e a consulta não fica registrada |
| R4 | Um usuário vê dado de outro | Baixa | Alto | A API confere o dono do recurso, com testes de isolamento | Não há segunda barreira no banco (#37, fora do MVP) |
| R5 | Dado guardado além do necessário | Média | Médio | Prazos definidos e rotina de exclusão testada | Sem agendamento, nada é excluído sozinho. Solicitações, contas inativas, avisos e relatos de acessibilidade ainda sem prazo. Auditoria não é apagada |
| R6 | A IA erra e prejudica o titular | Média | Alto | Resposta só com fonte e aprovação humana obrigatória | O chat responde dúvidas sem revisão humana, com citação e aviso |
| R7 | Documento malicioso manda a IA revelar dados | Média | Médio | Conteúdo tratado como não confiável, guardrails (#55) | Não houve teste de ataque dedicado (#62, fora do MVP) |
| R8 | Pessoa identificada pelo painel ou pela lista de perguntas sem resposta | Baixa | Médio | Só contagens e pseudônimos no painel. Na lista, texto mascarado e só o que 2 ou mais pessoas perguntaram | Com poucos casos, protocolo e datas podem indicar a pessoa a quem conhece o caso. Na lista, nome sem rótulo e CPF separado por espaços passam pela máscara, se 2 pessoas escreverem o mesmo texto |
| R9 | Sobra de dado depois da exclusão | Baixa | Alto | Teste procura o dado do titular em todas as tabelas | O contador de login guarda um hash do CPF que pode ser revertido. O prazo dele é de 90 dias, mas depende da rotina que não está agendada. O texto de um relato de acessibilidade não pode ser ligado ao titular para ser apagado. Cópias de segurança do banco seguem o prazo do fornecedor. Quando o usuário exclui uma conversa, a API apaga as mensagens, mas os anexos enviados nela não são apagados junto |

## Conclusão

Com dados fictícios, o risco é baixo e o uso acadêmico pode seguir. **Antes de qualquer uso com dados reais** é preciso, no mínimo:

1. implantar a cifragem real e o RLS (#37);
2. trocar o hash do contador de login por HMAC;
3. definir os prazos que faltam e agendar a exclusão (#33);
4. oferecer ao titular o pedido de exclusão (#39, #74) e apagar os anexos junto com a conversa;
5. fazer testes de ataque (#62) e adotar o segundo fator (#36);
6. verificar com os fornecedores a região dos dados, as cópias de segurança e as garantias do art. 33;
7. nomear o encarregado e aprovar este relatório.

Este documento deve ser revisto quando entrar um dado novo, um fornecedor novo ou uma decisão automática.
