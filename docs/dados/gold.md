# Camada gold

Modelo dimensional que alimenta o dashboard e o relatório gerencial ([`docs/01`](../01-requisitos-e-regras.md) §8). Os indicadores leem só daqui e estão definidos em [`metricas.md`](metricas.md). Tabelas e colunas: `db/migrations/V202612130900__dados_gold.sql`.

## Como rodar

```sql
SELECT gold.carregar();
```

- A API chama a função na tarefa `refresh_gold` da rotina diária, com o papel `seplag_app`. Ele lê a gold e dispara a carga, mas não grava nas tabelas.
- A carga é tudo ou nada e pode ser repetida. Se duas rodarem juntas, a segunda espera a primeira.
- Quem consulta durante a carga vê os dados anteriores até o commit. Use uma transação só para a carga, no isolamento padrão (`READ COMMITTED`).
- O retorno traz as contagens e o `id_execucao`, também gravados em `silver.execucao_pipeline` (`pipeline = 'gold'`). Se der erro, nada é gravado, nem a execução. Quem chamou registra a falha no log e em `ExecucaoJob.tarefas[]`, com `status: erro`, e segue com as outras tarefas.

Confira no retorno:

| Campo | Se for maior que zero |
|---|---|
| `revisoes_sem_minuta` | Há decisão em `app.revisao` que aponta para uma minuta inexistente e ficou fora da gold |
| `citacoes_fora_do_acervo` | O chat citou documento que não está em `silver.documento` |
| `chamadas_sem_custo` | Há chamadas de IA com custo desconhecido. Os custos da gold somam só o que é conhecido, então o total real é maior |
| `custo_sem_atendimento_usd` | Custo de IA sem solicitação nem mensagem: relatórios, títulos, conversas apagadas |

## Grão dos fatos

| Fato | Uma linha por | Observação |
|---|---|---|
| `fato_solicitacao` | solicitação | Situação, responsável e prazos são os atuais |
| `fato_transicao` | mudança de situação | |
| `fato_revisao` | decisão sobre minuta individual | Decisão sobre relatório gerencial não entra |
| `fato_interacao_chat` | pergunta do chat com a resposta | Mensagens seguidas do usuário são uma pergunta só. Sem resposta, com resposta bloqueada por guardrail ou com resposta do sistema (andamento de protocolo ou apresentação do assistente, #222), `teve_evidencia` é nulo e a pergunta não entra no G6 |
| `fato_citacao` | citação em resposta | A mesma resposta pode citar o documento mais de uma vez |

Dimensões: `dim_tempo`, `dim_servico`, `dim_situacao`, `dim_canal`, `dim_documento` e `dim_revisor`. Para filtrar transições e revisões por serviço ou situação, junte com `fato_solicitacao` pelo protocolo; citações, com `fato_interacao_chat`.

## De onde sai cada métrica

| Métrica | Origem na gold |
|---|---|
| G1 Recebidas por dia | `fato_solicitacao.data_recebimento`, com `dim_tempo` para os dias sem movimento |
| G2 Por serviço | `fato_solicitacao.servico_codigo` |
| G3 Por situação e semana | `fato_solicitacao.situacao_codigo`, `dim_tempo.semana_inicio` |
| G4 Tempo de processamento | `fato_solicitacao.horas_ate_resposta` (só as não nulas) |
| G5 Aprovação × reprovação | `fato_revisao.decisao` e `data` |
| G6 Sem evidência por tema | `fato_interacao_chat` com `teve_evidencia = false`, aberto por `servicos` |
| T1 Pendências abertas | `fato_solicitacao` com `dim_situacao.aberta`. Prazo: `prazo_complementacao` em `aguardando_complementacao`; `prazo_sla` nas demais. Responsável: pseudônimo |
| T2 Resumo por serviço | `fato_solicitacao` e `fato_revisao` |
| T3 Fila por revisor | `fato_solicitacao.responsavel_id` e `prazo_sla` |
| T4 Perguntas sem resposta | `fato_interacao_chat`: serviço, frequência e última ocorrência. **Falta o texto da pergunta** (ver Limitações) |
| T5 Qualidade dos dados | Não sai da gold: resultados da #47, no schema `qualidade` |
| T6 Fontes mais citadas | `fato_citacao` e `dim_documento` (última atualização: `conteudo_atualizado_em`) |
| Resolução sem escalonamento | `fato_interacao_chat`, agrupado por `conversa_id`: `conversa_com_solicitacao`, `avaliacao` e `ocorrida_em` |
| Cobertura do acervo | `dim_documento`: `servicos`, `situacao`, `vigencia_fim` e `autorizado` |
| Taxa de complementação | Protocolos distintos em `fato_transicao` com `para = 'aguardando_complementacao'`, sobre `fato_solicitacao` |
| Cumprimento de SLA | `fato_revisao`: `data <= prazo_sla` |
| Satisfação | `fato_interacao_chat.avaliacao` |
| Custo médio por atendimento | `custo_usd` em `fato_solicitacao` e `fato_interacao_chat` |

Duas armadilhas:

- **Pergunta com mais de um serviço:** `servicos` é uma lista. A soma por serviço pode passar do total de interações.
- **`conversa_com_solicitacao` repete** em todas as linhas da conversa. Agrupe por `conversa_id` antes de contar.

## Regras

- **Datas** de negócio em America/Cuiaba.
- **Dado pessoal não entra.** O servidor aparece como `Revisor 01`. O vínculo com a conta fica em `silver.revisor_pseudonimo`, que `seplag_app` não lê. O número não muda nem é reaproveitado. Coluna nova em gold faz o teste falhar até alguém revisá-la.
- **Conversa apagada** (pelo usuário ou pela retenção de 180 dias) sai da gold na carga seguinte, com as citações. Escolhemos apagar, e não só desvincular, para que a exclusão pedida pelo titular valha também aqui. Em troca, os números do chat de períodos antigos diminuem; o relatório já gerado guarda o próprio snapshot. A solicitação continua, com o canal `chat`.
- **Prazo da decisão:** `fato_revisao.prazo_sla` guarda o prazo visto na primeira carga depois da decisão, porque a origem só mantém o prazo atual. Se o prazo for estendido entre a decisão e a carga, uma decisão atrasada aparece como cumprida: o erro tende a favorecer o indicador. A correção definitiva é o Núcleo gravar o prazo na própria decisão.
- **Custo:** soma de `audit.chamada_llm` das execuções com `alvo = 'processar_solicitacao'` (id da solicitação em `alvo_id`) ou `alvo = 'chat'` (id da mensagem). O custo de `relatorio_gerencial` cai em `custo_sem_atendimento_usd`. Custo desconhecido (nulo) fica fora da soma e é contado em `chamadas_sem_custo`.

## Por que não há `bronze.evento_raw`

O `docs/02` §12 prevê copiar os eventos por trigger (CDC) para bronze e depois silver. Hoje a carga lê direto de `app` e `audit`, que estão no mesmo banco. Uma cópia a mais gravaria dado pessoal em outro lugar e não melhoraria nenhuma métrica. Vale rever se a origem mudar de banco ou se o painel precisar de atualização contínua.

## Limitações

- **T4 sem o texto da pergunta.** As mensagens ficam cifradas, e a carga não tem a chave. O curador vê o texto mascarado em `GET /v1/acervo/perguntas-sem-evidencia`, que lê direto das conversas (#105).
- **"Baixa confiança" (T4)** não existe na origem: só há `teve_evidencia`.
- **"Conversa encerrada" não existe na origem.** Usamos 24 horas sem mensagem, um parâmetro da simulação ([`metricas.md`](metricas.md)).
- **Duas colunas não podem ser refeitas do zero:** o canal das solicitações cuja conversa foi apagada e o prazo da decisão. Não apague as tabelas para "recarregar". E, se a conversa for apagada ou o prazo mudar antes da carga diária, vale o que a carga encontrar.
- **Pseudônimo não é anonimato.** Quem lê `app` chega ao revisor e ao solicitante pelo protocolo, por `conversa_id` ou por `fato_revisao.id`. Dashboard e relatório devem expor só as funções de indicadores.
- **O acervo é o atual:** não há histórico de cobertura.
- **O calendário vai de 2020 a 2040.** Data fora disso interrompe a carga com erro de chave estrangeira, que informa a data. Até alguém corrigir a origem, o painel fica parado e conversa apagada continua na gold. Procure a data em `criado_em` (solicitação e mensagem), `ocorrido_em` (histórico) e `decidido_em` (revisão).
- **Conversa sem mensagem** não existe na gold.
- **Toda resposta conta como uma interação.** Se o chat gravar uma saudação do assistente, ela entra como interação sem pergunta.
