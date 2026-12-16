# Serviço de chat do assistente (`seplag_ia.ia.agente`)

Issue #54 · RF06, RF16, RN06, RN13. É o serviço que a API da #30 (`POST /v1/conversas/{conversa_id}/mensagens`) chama. Recorte do MVP do contrato `docs/ia/ferramentas.md` §7 (PR #147).

## Uso

```python
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.ia.agente import EntradaChat, MotorRag, ServicoChat
from seplag_ia.ia.ferramentas import ConsultarAndamento

servico = ServicoChat(MotorRag(buscador, cliente_llm), cliente_llm, carregar_catalogo())
r = servico.responder(
    EntradaChat(
        conversa_id=...,
        texto=...,
        tags=["SEP07"],
        historico=[...],
        resumo=resumo_gravado,
        gerar_titulo=primeira_mensagem,
        andamento=ConsultarAndamento(solicitacoes, usuario_id_do_token, textos_do_usuario),
    )
)
r.texto, r.citacoes, r.teve_evidencia, r.oferta_solicitacao, r.servico_sugerido
r.titulo_sugerido, r.resumo_atualizado  # a API grava (o resumo já vem mascarado)
r.registros  # chamadas LLM com tokens, custo e latência, para a auditoria
```

## Comportamento

1. **Identificação (RN13):** a perguntas como "quem é você?" ou "estou falando com um robô?", responde com a apresentação fixa (assistente de IA, protótipo acadêmico, não é canal oficial), sem chamar o LLM. Sai com `resposta_do_sistema = true` (#222). A persona faz o mesmo nas respostas do modelo.
2. **T2 `consultar_servico`** nas tags: só sugere como `servico_sugerido` um serviço ativo que aceita solicitação formal. Requisitos do catálogo v1 saem como "ainda não levantados" (`requisitos_levantados=False`). O catálogo não é fonte citável.
3. **T1 `buscar_acervo`**, com as tags como filtro de serviço, e redação com citação verificada (`responder_com_acervo`, #53). Sem evidência, sem citação ou com citação inválida: "não encontrei" com oferta de solicitação (RN06). Essa decisão é do código, não do modelo.
4. **Memória:** resumo + as últimas 6 mensagens, mascarados, entram como "Contexto da conversa (não é fonte; não cite)". Na 11ª mensagem, e depois a cada 6, um novo resumo é gerado (`resumo_conversa@0.1.0`) e devolvido mascarado. Se ele falhar, a resposta segue normalmente.
5. **Andamento (#219, T3 `consultar_andamento`):** mensagem com protocolo (`SEPLAG-AAAA-NNNNNN`) ou que pergunta pelos pedidos da própria pessoa ("como está meu pedido?") é respondida com a situação pública, sem LLM e sem acervo (nas mensagens seguintes, esse texto entra mascarado no contexto e no resumo da conversa, como qualquer outra). Quem decide é uma regra de código (`andamento_chat.pede_andamento`), não o modelo. Sem protocolo, na dúvida a pergunta vai ao acervo: "como acompanho um processo pelo protocolo?" continua com fonte. O resultado tem `teve_evidencia = true` e `citacoes = []` (a fonte é o sistema). Protocolo de outra pessoa e protocolo inexistente recebem a mesma resposta. No máximo 3 protocolos por mensagem. Com protocolo, a situação sempre aparece; se a mensagem também pede orientação ("como recorro?"), o texto convida a perguntar sem o número. A resposta sai com `resposta_do_sistema = true`, e por isso a DQ02, o G6 e a T4 não a contam (#222). A minuta e a resposta nunca aparecem no chat: ele indica a página "Minhas solicitações".
6. **Título:** na 1ª mensagem (`titulo_conversa@0.1.0`): uma linha, até 60 caracteres, mascarado. Se o LLM falhar, usa o começo da pergunta.

## Motor plugável (ADR-003)

O ADR-003 decide que o chat usa um `agno.Agent`. O serviço depende só da interface `MotorAgente.responder(pergunta, servicos, contexto_conversa) -> RespostaRag`. O motor do MVP é o `MotorRag`, determinístico, sobre T1 e a redação citada. Um `MotorAgno`, com T1, T2 e T3 registradas no `Agent`, entra pela mesma interface sem mudar a API, quando o spike #17 resolver o adaptador de custo e auditoria das chamadas do Agno.

## Fora deste recorte

- Eventos SSE (`inicio`, `delta`, `citacoes`, `fim`) e streaming: ficam com a API da #30, e por enquanto a resposta é inteira.
- Limite de 8 chamadas de ferramenta e prazo de 30 s por mensagem: o `MotorRag` faz no máximo 1 busca e 1 redação, e o cliente já tem `prazo_total_s`.
