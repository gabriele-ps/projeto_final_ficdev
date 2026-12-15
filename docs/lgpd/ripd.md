# Relatório de Impacto à Proteção de Dados Pessoais (RIPD), versão simplificada

Traz o conteúdo mínimo do art. 38, parágrafo único, da [LGPD](https://www.planalto.gov.br/ccivil_03/_ato2015-2018/2018/lei/l13709.htm): os tipos de dados coletados, a metodologia de coleta e de segurança, e a análise das medidas de redução de risco (art. 5º, XVII).

| | |
|---|---|
| Sistema | Assistente Inteligente SEPLAG-MT, **protótipo acadêmico com dados fictícios**. Não é canal oficial |
| Elaboração | Squad Dados, 13/12/2026 |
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
| Necessidade | Cada serviço pede só os campos definidos em `config/dominio/servicos.json`. Telefone é opcional |
| Transparência | Política e termo em linguagem simples, com versão e aceite registrado |
| Segurança | Ver abaixo |

## Coleta e segurança

O titular digita os dados ou envia arquivos pela tela, e a API os grava no Postgres. Antes de ir ao modelo de IA, o texto passa por `core.privacidade.mascarar()`. Áudio, foto e PDF digitalizado vão como estão, porque é o modelo que os transforma em texto.

| Medida | Situação em 13/12/2026 |
|---|---|
| CPF, nome, e-mail, telefone, mensagens e descrição só em colunas cifradas | Colunas prontas. A cifragem é da #37 |
| Senha com scrypt, sessão curta, bloqueio progressivo | Regras prontas (#26). Falta gravar no banco e concluir o bloqueio (#36) |
| Segundo fator por e-mail | Pendente (#36) |
| Permissão por perfil em cada operação | Regra pronta (#27). As rotas de solicitação e revisão ainda não existem |
| Linhas do banco visíveis só ao dono (RLS) | Pendente (#37) |
| CPF, e-mail e telefone mascarados antes da IA e nos logs | Pronto nos logs. O chat e o processamento, ainda em construção, precisam usar a mesma função. Falta matrícula e nome de terceiros (#107) |
| Auditoria que não pode ser alterada | Pronto no banco (#11, PR em revisão) |
| API sem poder de dono do banco (`seplag_app`) | Papel pronto. Falta a API usá-lo na hospedagem |
| Painel e relatório sem dado pessoal direto | Pronto, com teste automático (#45, PR em revisão) |
| Exclusão por prazo | Rotina pronta (#49). Falta o agendamento diário (#33) |
| Exclusão a pedido do titular | Rotina pronta (#49). Falta a tela e o pedido (#39, #74) |
| Decisão sempre humana | Pronto no domínio: a IA não aprova nem publica |

## Riscos

Probabilidade e impacto são estimativas da equipe, supondo as medidas da coluna "O que reduz" em funcionamento.

| # | Risco | Prob. | Impacto | O que reduz | O que sobra |
|---|---|---|---|---|---|
| R1 | Dado pessoal chega ao modelo de IA fora do país | Média | Alto | Mascaramento antes do envio | Nome, matrícula e dado de saúde em texto livre ainda passam (#107). Áudio, foto e PDF digitalizado vão inteiros, por exemplo a foto de um RG |
| R2 | Vazamento do banco | Baixa | Alto | Colunas cifradas, hash de senha, papel sem privilégios | Anexos, minutas, justificativas, preferências de acessibilidade e outros dados continuam em claro ([lista](../dados/modelo-operacional.md#limitações-conhecidas)). A decisão é do ADR de criptografia (#37) |
| R3 | Alguém da equipe consulta dado sem precisar | Média | Alto | Permissão por perfil, CPF mascarado; registro de quem vê o CPF completo ou baixa anexo (previsto no contrato da API) | Quem tem `solicitacao:ver_conteudo` vê qualquer solicitação |
| R4 | Um usuário vê dado de outro | Baixa | Alto | A API confere o dono do recurso (previsto, #28) | Falta a segunda barreira, no banco (#37) |
| R5 | Dado guardado além do necessário | Média | Médio | Prazos e exclusão automática | Solicitações, contas inativas, avisos e relatos de acessibilidade ainda sem prazo. Auditoria não é apagada |
| R6 | A IA erra e prejudica o titular | Média | Alto | Resposta só com fonte e aprovação humana obrigatória | O chat responde dúvidas sem revisão humana, com citação e aviso |
| R7 | Documento malicioso manda a IA revelar dados | Média | Médio | Conteúdo tratado como não confiável, guardrails (#55) | Testes de ataque pendentes (#62) |
| R8 | Pessoa identificada pelo painel | Baixa | Médio | Só contagens e pseudônimos | Com poucos casos, protocolo e datas podem indicar a pessoa a quem conhece o caso |
| R9 | Sobra de dado depois da exclusão | Baixa | Alto | Teste procura o dado do titular em todas as tabelas | O contador de login guarda um hash do CPF que pode ser revertido, por até 90 dias. O texto de um relato de acessibilidade não pode ser ligado ao titular para ser apagado. Cópias de segurança do banco seguem o prazo do fornecedor |

## Conclusão

Com dados fictícios, o risco é baixo e o uso acadêmico pode seguir. **Antes de qualquer uso com dados reais** é preciso, no mínimo:

1. concluir a cifragem e o RLS (#37);
2. ampliar o mascaramento (#107) e trocar o hash do contador de login por HMAC;
3. definir os prazos que faltam;
4. verificar com os fornecedores a região dos dados, as cópias de segurança e as garantias do art. 33;
5. nomear o encarregado e aprovar este relatório.

Este documento deve ser revisto quando entrar um dado novo, um fornecedor novo ou uma decisão automática.
