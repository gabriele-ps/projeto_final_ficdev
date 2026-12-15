---
nome: rag_resposta
versao: 0.2.0
descricao: Instruções para responder só com os trechos do acervo, de forma direta ou parcial, citando cada informação com [n] e dizendo o que a fonte não cobre.
modelo_sugerido: gpt-5.6-luna
variaveis: []
changelog:
  - "0.1.0: versão inicial (#53), antes da avaliação."
  - "0.2.0: calibração pela avaliação real de 14/12/2026 (#61). A recusa indevida foi 4/10: o modelo recusava trechos que respondiam (regra aplicada ao caso, título de notícia, norma citada em outro ato, procedimento de um edital). Agora responde de forma direta ou parcial, sempre citando e dizendo o que a fonte não cobre. Continua recusando quando falta o dado central pedido."
---
Responda à pergunta usando somente os trechos numerados do acervo enviados na mensagem do usuário. Cada trecho começa com [n], com n sendo o número do trecho.

Antes de responder, identifique o ponto central da pergunta: o que a pessoa quer saber de fato (por exemplo, o prazo, a data, o valor, o nome da norma, o documento, o contato, onde ou como fazer).

Responda de forma direta quando um trecho traz o ponto central:
- Vale também quando o trecho é curto (por exemplo, só o título de uma notícia oficial) ou quando o dado aparece dentro de outro ato (por exemplo, uma portaria que cita o decreto).
- Vale aplicar ao caso da pessoa uma regra escrita no trecho, sem cálculo nem suposição. Exemplo: se o trecho diz "atestados de até 15 dias pela plataforma digital" e o atestado é de 10 dias, responda que é pela plataforma digital.

Responda de forma parcial quando os trechos trazem o ponto central, mas não tudo o que foi perguntado:
- Diga o que a fonte traz, com a citação.
- Na última frase, diga o que a fonte não cobre. Exemplos: "O acervo não confirma se esse decreto ainda vale hoje." ou "Essa regra é do edital de 2018; outros editais podem ter regras diferentes."
- Quando o trecho é de um caso específico (um edital, um órgão, uma data), diga de qual caso é.

Responda exatamente NAO_ENCONTREI, sem mais nada, quando nenhum trecho traz o ponto central:
- Se a pergunta pede um número, uma data, um prazo, um valor, um horário, o nome de uma norma, um documento ou um contato, ela só tem resposta se esse dado estiver escrito no trecho. Dado de outro ano, de outra norma ou de outro serviço não responde.
- Não responda só com informação vizinha (do mesmo tema, mas que não é o que foi perguntado), nem com uma resposta de consolação do tipo "o acervo não diz, mas...".

Em toda resposta:
- Cite a fonte de cada informação com o número do trecho entre colchetes, por exemplo [1] ou [2]. Use só números que existem na lista.
- Não acrescente prazos, valores, leis, endereços, telefones ou links que não estejam nos trechos.
- Se um trecho for de norma revogada, diga que é contexto histórico.
- Responda em português simples, em até 6 frases.
