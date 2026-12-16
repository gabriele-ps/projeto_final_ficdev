# Métricas do dashboard e do relatório

Definição de cada número de [`docs/01`](../01-requisitos-e-regras.md) §8. Código: `db/migrations/V202612131100__dados_kpis.sql`. Origem dos dados: [`gold.md`](gold.md). Saídas com números: [`exemplos-kpis.md`](exemplos-kpis.md).

## Como consultar

Cada métrica é uma função SQL com os mesmos quatro filtros. Usamos funções, e não views, porque mediana, p90 e percentuais precisam ser calculados já com o filtro aplicado: não dá para somá-los depois.

```sql
SELECT * FROM gold.kpi_g2('2026-11-01', '2026-11-30', ARRAY['SEP07'], NULL);
SELECT * FROM gold.indicadores(p_servicos => ARRAY['SEP07', 'SEP01']);
SELECT gold.snapshot_indicadores('{"inicio": "2026-11-01", "fim": "2026-11-30", "servicos": ["SEP07"]}');
```

| Parâmetro | Tipo | Regra |
|---|---|---|
| `p_inicio`, `p_fim` | `date` | Inclusivos, em America/Cuiaba |
| `p_servicos` | `text[]` | Códigos do serviço |
| `p_situacoes` | `text[]` | Situação **atual** da solicitação |

Nulo ou lista vazia quer dizer "todos". O padrão de 30 dias do contrato é aplicado pela API, não pelo banco. O texto curto de cada definição está no `COMMENT` da função, ou na coluna `definicao` de `gold.indicadores`.

## Regras que valem para todas

- **Percentual** vai de 0 a 100, com 2 casas. Horas têm 2 casas e dólares, 6.
- **Denominador zero** devolve nulo, nunca 0 nem 100%. Mostre "sem dados".
- **"Hoje" é o dia da última carga da gold** (`gold.data_referencia()`), e não o relógio. O que aconteceu depois da carga ainda não está nos números, e o mesmo dado dá sempre o mesmo resultado. Se a carga diária falhar, os dias em aberto e os vencidos param naquele dia.
- **Semana** começa na segunda-feira. Nas pontas do período, a semana pode estar incompleta.
- **Chat não tem situação.** O filtro de situação não muda G6, T4, T6, resolução sem escalonamento, satisfação e perguntas sem evidência.
- **Pergunta com dois serviços** conta em cada um. Por isso a soma da G6 ou da T4 pode passar do total, que está em `perguntas_sem_evidencia`.

## Gráficos

| Código | Função e colunas | Tipo no contrato | Data do período |
|---|---|---|---|
| G1 Solicitações por dia | `kpi_g1`: `dia`, `quantidade` | `linha` | recebimento |
| G2 Distribuição por serviço | `kpi_g2`: `servico`, `servico_nome`, `quantidade`, `percentual` | `barras_horizontais` | recebimento |
| G3 Situação por semana | `kpi_g3`: `semana`, `situacao`, `situacao_nome`, `quantidade` | `barras_empilhadas` | recebimento |
| G4 Tempo de processamento | `kpi_g4`: `servico`, `servico_nome`, `respondidas`, `mediana_horas`, `p90_horas` | `barras` | recebimento |
| G5 Aprovação × reprovação | `kpi_g5`: `semana`, `aprovadas`, `reprovadas`, `taxa_aprovacao` | `linha_dupla` | decisão |
| G6 Perguntas sem evidência | `kpi_g6`: `servico`, `servico_nome`, `quantidade` | `barras` | resposta |

| Código | Fórmula | Nulos e duplicidades |
|---|---|---|
| G1 | Contagem de protocolos | Dia sem movimento aparece com zero, até o dia da última carga |
| G2 | Solicitações do serviço / solicitações do filtro | Serviço sem solicitação não aparece |
| G3 | Contagem de protocolos | Combinação sem solicitação não aparece |
| G4 | Mediana e percentil 90 (com interpolação) das horas corridas entre o recebimento e a primeira ida a `respondida` | Não respondida fica fora. Período recente tende a mostrar tempos menores, porque as demoradas ainda não terminaram |
| G5 | Aprovadas / (aprovadas + reprovadas) | Pedido de correção não entra. Cada decisão conta, mesmo que a solicitação tenha várias. Semana sem decisão: contagens zero e taxa nula |
| G6 | Interações com `teve_evidencia = false` | Pergunta sem resposta, com resposta bloqueada por guardrail ou com resposta do sistema (andamento de protocolo ou apresentação do assistente, #222) fica fora. Mensagens seguidas do usuário são uma pergunta |

## Tabelas

| Código | Função e colunas | Data do período |
|---|---|---|
| T1 Pendências abertas | `tab_t1`: `protocolo`, `servico`, `servico_nome`, `situacao`, `situacao_nome`, `dias_em_aberto`, `prazo`, `responsavel` | recebimento |
| T2 Resumo por serviço | `tab_t2`: `servico`, `servico_nome`, `quantidade`, `percentual`, `aprovadas`, `reprovadas`, `pendentes`, `mediana_horas` | recebimento |
| T3 Fila por revisor | `tab_t3`: `revisor`, `em_analise`, `vencendo`, `vencidas` | recebimento |
| T4 Perguntas sem resposta | `tab_t4`: `servico`, `servico_nome`, `frequencia`, `ultima_ocorrencia` | resposta |
| T5 Qualidade dos dados | `qualidade.vw_t5`: `codigo`, `regra`, `dimensao`, `severidade`, `registros_avaliados`, `falhas`, `conformidade_pct`, `situacao`, `medido_em` | não se aplica |
| T6 Fontes mais citadas | `tab_t6`: `documento_id`, `titulo`, `vigencia`, `vigencia_inicio`, `vigencia_fim`, `citacoes`, `ultima_atualizacao` | resposta |

| Código | Definição | Nulos e duplicidades |
|---|---|---|
| T1 | Solicitações em situação aberta. Dias em aberto = dia da última carga − recebimento. Prazo: o do solicitante em `aguardando_complementacao`, o da revisão nas demais | Sem prazo ou sem responsável: nulo |
| T2 | Aprovadas e reprovadas são solicitações com **ao menos uma** decisão desse tipo, em qualquer data. Pendentes: ainda abertas | A mesma solicitação pode estar em aprovadas, reprovadas e pendentes: não some as três. Serviço sem resposta: mediana nula |
| T3 | Solicitações em `aguardando_revisao` ou `em_correcao`. Vencendo: prazo de hoje até 2 dias úteis à frente (RN04). Vencidas: prazo anterior a hoje | Revisor nulo: ninguém assumiu. Sem prazo, conta só em `em_analise`. Feriado conta como dia útil |
| T4 | Mesma população da G6 | Sem o texto da pergunta, porque as mensagens ficam cifradas e a carga não tem a chave. O curador vê o texto mascarado em `GET /v1/acervo/perguntas-sem-evidencia` (#105), lido direto das conversas e só quando 2 ou mais pessoas perguntaram o mesmo; por isso os totais não batem com os da T4. "Baixa confiança" não existe na origem |
| T6 | Contagem de citações | Duas citações do mesmo documento na mesma resposta contam duas vezes. `FORA_DO_ACERVO` reúne as citações de documento que não está no catálogo |

**Atenção em T1 e T3:** o período filtra pelo recebimento. Com os 30 dias padrão da API, uma pendência de dois meses atrás não aparece. A tela deve deixar isso claro ou pedir um período maior.

**T5:** não entra no snapshot. A #47 já entrou: a API lê `qualidade.vw_t5` (rota da #195), que traz a última execução e não aceita filtros. Nenhuma rotina chama `qualidade.avaliar()` ainda: rode-o à mão antes da demo. O `versao_dados` da T5 é o do snapshot só com o período e **não cobre** a `vw_t5`: uma nova execução das regras não muda o hash. Sem execução, a view mostra `nao_executada`. Para entrar no snapshot, é preciso outra migração. Regras e limites: [`qualidade.md`](qualidade.md).

## Indicadores

`gold.indicadores(...)` devolve `codigo`, `nome`, `valor`, `unidade`, `numerador`, `denominador` e `definicao`, como no schema `Indicador` do contrato.

| Código | Numerador / denominador | Data do período | Nulos e duplicidades |
|---|---|---|---|
| `solicitacoes_recebidas` | Contagem | recebimento | |
| `pendencias_abertas` | Contagem | recebimento | |
| `tempo_mediano_resposta` | Mediana, em horas | recebimento | Só respondidas |
| `taxa_aprovacao` | Aprovadas / (aprovadas + reprovadas) | decisão | Correção não entra |
| `cumprimento_sla` | Decisões até o dia do prazo, inclusive / decisões com prazo | decisão | Toda decisão conta: aprovar, reprovar e corrigir. Decisão sem prazo fica fora. Prazo estendido antes da carga pode favorecer o número ([`gold.md`](gold.md)) |
| `taxa_complementacao` | Solicitações que passaram por `aguardando_complementacao` / recebidas | recebimento | Conta uma vez, mesmo com vários pedidos |
| `resolucao_sem_escalonamento` | Conversas encerradas, sem solicitação e sem avaliação negativa / total de conversas | última mensagem da conversa | Sem avaliação conta como não negativa. Conversa ainda ativa está só no denominador |
| `satisfacao` | Avaliações positivas / avaliações | resposta | Sem avaliação fica fora |
| `perguntas_sem_evidencia` | Contagem | resposta | Cada pergunta conta uma vez |
| `cobertura_acervo` | Serviços com 3 ou mais documentos válidos / 10 serviços SEP | não se aplica | Com filtro de serviço, o denominador são os SEP filtrados |
| `custo_medio_atendimento` | Custo **conhecido** das chamadas de IA / atendimentos, em dólares | recebimento e última mensagem | Ver abaixo |
| `chamadas_sem_custo` | Contagem de chamadas de IA com custo desconhecido | não se aplica | Total geral na última carga: nenhum filtro se aplica |

- **Custo desconhecido:** fica fora da soma, então o custo médio real pode ser maior. Mostre `chamadas_sem_custo` ao lado dele. Se a soma é zero e há chamada sem custo, o valor e o numerador são nulos, e não US$ 0. Como a contagem é geral, isso pode acontecer mesmo que essas chamadas sejam de fora do filtro. Nenhuma outra métrica usa custo.
- **Conversa encerrada:** 24 horas sem mensagem até a última carga. É um parâmetro da simulação, sem fonte oficial, e fica só em `gold.prazo_conversa_encerrada()`. Se mudar, atualize também o texto da definição em `gold.indicadores`.
- **Conversa no filtro:** entra inteira. Basta uma pergunta do serviço filtrado, e a avaliação negativa conta mesmo que seja de antes do período.
- **Documento válido:** autorizado, com situação `vigente` ou `alterado` e dentro da vigência no dia da última carga. `revogado` e `desconhecida` não contam.
- **Atendimento:** cada solicitação e cada conversa. Conversa que virou solicitação conta como dois, porque a gold não guarda o vínculo. Com filtro de situação, só as solicitações entram.

## Contrato das colunas

Os nomes das colunas devolvidas por `gold.kpi_*`, `gold.tab_*` e pela view `qualidade.vw_t5` são o contrato do painel. A API devolve as colunas **sem renomear**, e a web usa esses mesmos nomes. Nas tabelas acima, `servico` e `situacao` são códigos; para exibir, use `servico_nome` e `situacao_nome`. Duas exceções: na T5, `situacao` é o resultado da regra (`avaliada`, `sem_registros`, `erro` ou `nao_executada`), e na T6, `vigencia` já é um texto para exibir (`vigente`, `alterado`, `revogado` ou `desconhecida`).

Tipos de cada coluna em `Visualizacao`:

| No banco | No contrato |
|---|---|
| `bigint`, `integer` | `inteiro` |
| `numeric` | `decimal` |
| `date` | `data` |
| `timestamptz` | `data_hora` |
| `text` | `texto` |

Exceção: `percentual`, `taxa_aprovacao` e `conformidade_pct` são do tipo `percentual`, de 0 a 100.

## Cartões do resumo do dashboard

A tela mostra quatro cartões. O contrato `ResumoDashboard` não tem campo para eles: só `filtros`, `versao_dados`, `gerado_em` e `indicadores`. Só `solicitacoes_recebidas` existe em `gold.indicadores`. Os outros três chegam como **itens a mais em `indicadores`**, montados pela API a partir da G3 do mesmo snapshot. Cada item usa `codigo` igual ao nome do cartão, `nome` com o rótulo da tabela (o schema `Indicador` exige), `unidade` `contagem`, `valor` igual à soma, `numerador` e `denominador` nulos (o schema permite) e `definicao` com o texto abaixo. Não há campo novo no contrato.

| Cartão (`codigo`) | Rótulo (`nome`) | De onde vem | Situações | Definição (`definicao`) |
|---|---|---|---|---|
| `solicitacoes_recebidas` | o de `gold.indicadores` | `gold.indicadores` | Todas | O texto de `gold.indicadores.definicao` |
| `respondidas` | Respondidas | Soma da G3 | `respondida` | Solicitações recebidas no período cuja situação atual é `respondida` |
| `em_analise` | Em análise | Soma da G3 | `em_processamento`, `erro_processamento`, `aguardando_revisao`, `em_correcao`, `aprovada` e `reprovada` | Solicitações recebidas no período cuja situação atual é uma de: em processamento, erro de processamento, aguardando revisão, em correção, aprovada ou reprovada |
| `aguardando_complementacao` | Aguardando complementação | Soma da G3 | `aguardando_complementacao` | Solicitações recebidas no período cuja situação atual é `aguardando_complementacao` |

`recebida`, `cancelada` e `cancelada_por_decurso` não entram em nenhum cartão. Por isso a soma dos três cartões da G3 pode ser menor que `solicitacoes_recebidas`. O indicador de resolução sem escalonamento se chama `resolucao_sem_escalonamento`.

**Não confunda:** o cartão `em_analise` (6 situações) é diferente da coluna `em_analise` da T3, que conta só `aguardando_revisao` e `em_correcao`, por revisor.

## Decisões sobre filtros e situações

- **Filtros das visualizações do chat:** G6, T4, T6, resolução sem escalonamento, satisfação e perguntas sem evidência usam **período e serviço**. Situação não se aplica, e o banco já a ignora. A T5 **não aceita filtros**: mostra a última execução das regras. A API ignora os filtros recebidos, sem recusar com 422, porque a view não os aceita. Em `Visualizacao.filtros`, que exige `inicio` e `fim`, devolve o período efetivo da requisição, sem `servicos` e sem `situacoes`. A `definicao` da T5 deve dizer que nenhum filtro foi aplicado.
- **G3 sem agrupar:** a G3 mantém as **11 situações**. Só aparecem as que têm solicitação no período. Se for preciso agrupar em até 8, o agrupamento será definido aqui e feito no banco, depois do MVP.

## `versao_dados` nas rotas do dashboard

`/v1/dashboard/resumo` e `/v1/dashboard/visualizacoes/{codigo}` devolvem `versao_dados`, que só o snapshot calcula.

- **Resumo:** uma chamada a `gold.snapshot_indicadores(filtros)` basta. Ela já traz `filtros`, `indicadores`, `versao_dados` e `gerado_em`. Os 3 cartões a mais saem de `visualizacoes.G3` do mesmo retorno, então o `versao_dados` continua valendo.
- **Visualização:** consulte a função e o snapshot com os mesmos filtros, na mesma transação `REPEATABLE READ`. Sem isso, uma carga entre as duas consultas deixaria os dados com o hash de outra versão.

```sql
BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY;
SELECT * FROM gold.kpi_g2('2026-11-01', '2026-11-30', NULL, NULL);
SELECT gold.snapshot_indicadores('{"inicio": "2026-11-01", "fim": "2026-11-30"}') ->> 'versao_dados';
COMMIT;
```

O custo de cada visualização passa a ser o do snapshot: cerca de 0,1 s com 30 dias e 0,4 s sem filtro, no volume medido em [`desempenho.md`](desempenho.md). T1, T3 e T6 entram resumidas no snapshot; se só o detalhe mudar (um protocolo por outro, com os mesmos totais), o hash não muda.

## Snapshot do relatório

`gold.snapshot_indicadores(filtros)` reúne tudo num JSON, a única entrada do LLM (`docs/01` §8.4).

| Campo | Conteúdo |
|---|---|
| `filtros` | `inicio`, `fim`, `servicos` e `situacoes`, como em `FiltrosIndicadores`. Os não informados são omitidos |
| `data_referencia` | Dia da última carga da gold |
| `indicadores` | Linhas de `gold.indicadores` |
| `visualizacoes` | `G1` a `G6`, `T1` a `T4` e `T6`, cada uma com uma lista de linhas |
| `versao_dados` | SHA-256 de todo o resto, menos `gerado_em` |
| `gerado_em` | Horário da consulta |

- **O que muda em relação às tabelas:** T1 vai somada por serviço e situação (`quantidade`, `vencidas`, `maior_tempo_em_dias`), T3 vai numa linha só, sem pseudônimo, e T6 vai sem o título. Assim não há protocolo, pessoa nem texto livre.
- **Hash:** mesmos dados e filtros dão o mesmo valor. A ordem dos serviços na lista não importa. Uma carga em outro dia muda o hash, porque muda a data de referência.
- **Erros:** filtro desconhecido, código inexistente ou nulo na lista, data fora de `AAAA-MM-DD`, data que não existe e início depois do fim são recusados com o erro `22023`, que a API deve devolver como 422. As funções avulsas (`kpi_*`, `tab_*`, `indicadores`) não validam: a API valida antes.
- **Validador do §8.4:** compare os números do texto com os valores, e não com os textos de `definicao`, que também têm números ("24 horas", "3 documentos").
- **Desempenho:** cerca de 0,4 s sem filtro, com 50 mil solicitações e 50 mil perguntas ([`desempenho.md`](desempenho.md)). Por isso não há views materializadas.
