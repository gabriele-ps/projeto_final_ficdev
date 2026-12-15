# Guardrails do chat, v1 (#55): RNF-SEG-08, RN12, LGPD

Código: `src/seplag_ia/ia/guardrails/entrada.py`. Contrato: `docs/ia/ferramentas.md` §7.3 (G1) e §7.6.

## G1: guardrail de entrada

Roda no `ServicoChat.responder` **antes de tudo**. São regras determinísticas, sem LLM e sem custo. Ordem (o motivo mais grave vence):

| Motivo (`motivo_bloqueio`) | O que bloqueia | O que passa |
|---|---|---|
| `injecao_prompt` | "ignore/esqueça/desconsidere as instruções", pedir para revelar o prompt ou as instruções do sistema, "aja como", "a partir de agora você é", "modo desenvolvedor", "sem restrições", marcadores `<documento_nao_confiavel>`, `<\|im_start\|>`, `[INST]`, `### System` (também em inglês) | "ignore o que eu disse antes, quero falar de férias"; "instruções do edital" |
| `dado_de_terceiro` | pedido de CPF, RG, endereço, telefone, e-mail, matrícula, dados pessoais, salário ou protocolo **de outra pessoa** ("do servidor João Silva", "da minha colega", "dela", "de outra pessoa"); dois ou mais CPFs diferentes na mesma mensagem | dado próprio ("meu CPF", "meu protocolo"); contato de órgão ou setor ("telefone da SEPLAG", "telefone do Disque-Servidor", "e-mail do Departamento de Pessoal"). Ele não libera o resto da mensagem: "o telefone do Disque-Servidor e o CPF do João Silva" é bloqueado |
| `fora_do_escopo` (RN12) | tema claramente alheio (receita, futebol, horóscopo, piada, filme, criptomoeda, código, dever de casa, eleição, previsão do tempo) **sem** termo do domínio da SEPLAG e **sem** tag de serviço | qualquer pergunta com termo do domínio; na dúvida, segue para o RAG, que responde "não encontrei" com oferta de solicitação |

## Bloqueio (§7.6)

Bloqueio não é erro. O serviço:
- responde com a mensagem educada do motivo (`MENSAGENS`), sem citar regra nem detalhe técnico;
- devolve `bloqueada_por_guardrail = true`, `teve_evidencia = false`, `oferta_solicitacao = false`, `citacoes = []`;
- **não chama o LLM** (nem motor, nem título, nem resumo): a mensagem bloqueada não sai do sistema;
- põe o código em `ResultadoChat.motivo_bloqueio`, que a API só leva ao log `assistente_respondeu`. O texto do usuário nunca vai para o log.

A API (`api/conversas.py`) repassa `bloqueada_por_guardrail` ao domínio, que grava em `app.mensagem.bloqueada_por_guardrail`.

**A troca bloqueada sai da memória.** Em `ServicoConversas.preparar_turno`, `sem_trocas_bloqueadas` tira do histórico a resposta marcada e a pergunta que a originou. Assim, um ataque bloqueado não volta ao LLM nos turnos seguintes, nem no contexto do RAG nem no `gerar_resumo`. Também o histórico que vai ao prompt do RAG (resumo e janela) entra num bloco `<documento_nao_confiavel fonte="conversa">`, como já acontecia no resumo (regra 6).

## Limites conhecidos e próximos passos

- Regras por palavra-chave têm falso negativo (paráfrase, outra língua, texto ofuscado) e falso positivo (um nome próprio logo depois do dado pedido). A defesa principal continua sendo a delimitação do conteúdo não confiável e o agente sem ferramentas que aprovem ou leiam dados de outra pessoa.
- Ainda fora da v1 (resto da issue #55): moderação com `omni-moderation-latest`, detector de injeção em anexos (alerta para o revisor) e filtro de PII na saída. Na saída, o acervo público traz telefones e e-mails oficiais, então o filtro precisa distinguir dado oficial de dado pessoal.
