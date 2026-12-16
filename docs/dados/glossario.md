# Glossário

Termos usados no projeto, no sentido em que aparecem no código, no banco e nas telas. Não são definições oficiais da SEPLAG. Para tabelas e colunas, veja o [dicionário de dados](dicionario.md).

## Atendimento

| Termo | Significado | Onde está |
|---|---|---|
| Solicitante | Quem pede atendimento: cidadão, candidato, servidor como interessado, aposentado, pensionista, estudante ou responsável legal | `app.usuario`, papel `solicitante` |
| Equipe | Quem atende: atendente, revisor, gestor, curador do acervo, auditor e admin. Entra por convite | `app.usuario_papel` |
| Serviço | Assunto de atendimento, de SEP01 a SEP10, mais GERAL | `config/dominio/servicos.json` |
| Conversa | Sequência de mensagens no chat. Pode virar solicitação ou não | `app.conversa` |
| Interação | Uma pergunta do chat com a resposta. Mensagens seguidas do usuário contam como uma pergunta | `gold.fato_interacao_chat` |
| Solicitação | Pedido formal, com protocolo, que só é respondido depois de aprovação humana | `app.solicitacao` |
| Protocolo | Número da solicitação, no formato `SEPLAG-AAAA-NNNNNN`, gerado pelo banco e imutável | `app.solicitacao` (RN01) |
| Situação | Etapa em que a solicitação está, vista pela equipe | [`docs/01`](../01-requisitos-e-regras.md) §10 |
| Situação pública | Versão simplificada da situação, a única que o solicitante vê | [ADR-006](../adr/ADR-006-situacao-publica.md) |
| Transição | Mudança de uma situação para outra. O banco recusa as que não estão previstas | `app.transicao_permitida` |
| Complementação | Pedido para o solicitante enviar o que falta, com prazo | RN02 |
| Pendência | Item que falta para a solicitação andar. Nos indicadores, "pendências abertas" são as solicitações ainda não encerradas | `app.solicitacao`, [`metricas.md`](metricas.md) |
| SLA de revisão | Prazo interno, em dias úteis, para a equipe revisar a minuta. É parâmetro da simulação, sem fonte oficial | RN04 |

## Resposta e aprovação

| Termo | Significado | Onde está |
|---|---|---|
| Minuta | Texto proposto pela IA ou editado pela equipe. Não vale como resposta até ser aprovado | `app.dicionario_resposta` |
| Dicionário de resposta | Formato estruturado da minuta, com o resultado proposto, os dados extraídos e as fontes. **Não é** o dicionário de dados | [`docs/01`](../01-requisitos-e-regras.md) §11 |
| Revisão | Decisão humana sobre uma versão da minuta ou do relatório: aprovar, reprovar ou pedir correção | `app.revisao` |
| Segregação de funções | Quem editou a minuta por último não pode aprová-la | RN10 |
| Relatório gerencial | Texto sobre os indicadores de um período, escrito pela IA e aprovado pelo gestor | `app.relatorio_gerencial` |
| Guardrail | Verificação automática que pode bloquear uma mensagem ou resposta | `app.mensagem` |

## Acervo

| Termo | Significado | Onde está |
|---|---|---|
| Acervo | Documentos públicos em que o assistente pode se basear | [`acervo.md`](acervo.md) |
| Lote | Arquivo JSON com a pesquisa do Gemini sobre um serviço | `data/acervo/gemini/` |
| Fato | Afirmação tirada de um documento, com o trecho que a sustenta | `silver.fato` |
| Fato verificado | Fato cujo trecho foi reconhecido no texto baixado: semelhança de 0,8 ou mais e números iguais. Não substitui a leitura do curador | `silver.fato` |
| Curadoria | Leitura humana que decide se um documento pode ser usado | RF24 |
| Autorizado | Documento liberado pelo curador. A liberação vale só para a versão que ele leu | `silver.documento` |
| Vigência | Período em que a norma vale. Data em branco quer dizer "desconhecida", e não "vigente" | `silver.documento` |
| Evidência | Fonte do acervo que sustenta a resposta do chat. Sem ela, o assistente diz que não encontrou. No andamento de protocolo e na apresentação do assistente, a fonte é o próprio sistema (`resposta_do_sistema`) | `app.mensagem` |
| Citação | Documento e trecho mostrados junto da resposta | `app.citacao` |
| Quarentena | Onde ficam os itens que falharam na entrada, com o motivo, até alguém tratar | `quarentena.registro` |

## Dados e indicadores

| Termo | Significado | Onde está |
|---|---|---|
| Bronze, silver e gold | Camadas do dado: como chegou; limpo e conferido; pronto para análise | [`linhagem.md`](linhagem.md) |
| Dimensão e fato (gold) | Dimensão descreve (serviço, dia, situação). Fato registra o que aconteceu e pode ser contado. Não confunda com o fato do acervo | [`gold.md`](gold.md) |
| Carga | Atualização da gold a partir das outras camadas | `gold.carregar()` |
| Data de referência | Dia da última carga da gold. É o "hoje" dos indicadores | `gold.data_referencia()` |
| Snapshot | Cópia dos indicadores de um período, única fonte de números do relatório | `gold.snapshot_indicadores()` |
| `versao_dados` | Código que identifica o conteúdo do snapshot. Se um número muda, ele muda | [`metricas.md`](metricas.md) |
| Conversa encerrada | Conversa há 24 horas sem mensagem. É parâmetro da simulação | `gold.prazo_conversa_encerrada()` |
| Regra DQ | Verificação da qualidade dos dados, de DQ01 a DQ14 | [`qualidade.md`](qualidade.md) |
| Conformidade | Percentual de registros sem falha numa regra DQ | `qualidade.resultado` |
| Linhagem | Caminho do dado, da fonte até o painel | [`linhagem.md`](linhagem.md) |

## Segurança e privacidade

| Termo | Significado | Onde está |
|---|---|---|
| Dado pessoal | Informação que identifica uma pessoa ou permite identificá-la, como CPF, e-mail e telefone. No projeto, só há dados fictícios | [`docs/01`](../01-requisitos-e-regras.md) §6.2 |
| Mascarar | Trocar CPF, e-mail e telefone por um marcador antes de registrar em log ou enviar à IA | `core.privacidade.mascarar()` |
| Cifrado | Guardado de forma que só quem tem a chave lê. As colunas terminam em `_cifrado` | `app.mensagem`, `app.solicitacao`, `app.usuario` |
| Pseudônimo | Código no lugar do nome, como `Revisor 01`. Não é anonimato: quem tem acesso à origem consegue ligar à pessoa | `silver.revisor_pseudonimo` |
| Anonimizar | Apagar os dados pessoais de uma conta, sem apagar as solicitações | [`modelo-operacional.md`](modelo-operacional.md) |
| Cadeia de auditoria | Registro em que cada evento guarda o código do anterior. Alterar um evento quebra a sequência | `audit.evento` |
| `seplag_app` | Papel do banco usado pela API, só com os direitos necessários | [`modelo-operacional.md`](modelo-operacional.md) |
