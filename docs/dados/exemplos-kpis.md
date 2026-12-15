# Exemplos dos indicadores

Saída real das funções de [`metricas.md`](metricas.md), calculada sobre o lote padrão de dados fictícios (#43). **Nenhum número aqui descreve a SEPLAG-MT**: pessoas, pedidos, prazos e custos são inventados.

- **Esta página é um retrato e não pode ser reproduzida.** O lote `3636cf3c-a0fb-557d-bf6c-86eb5edd4f1d` foi gerado com `--data-referencia 2026-12-12` por uma versão anterior do gerador. O gerador atual, com a mesma data, produz outro lote e outros números. Use a página para entender o formato e a leitura de cada indicador.
- **Conteúdo do lote:** 450 solicitações e 900 conversas, de 90 dias, até 11/12/2026. Carga da gold em 13/12/2026.
- **Para números que você consegue repetir:** siga as [evidências da #51](../evidencias/F4/51-documentacao-dados.md), feitas com o lote atual e conferidas com pandas.
- **Dependem do dia da carga, em qualquer lote:** dias em aberto, prazos vencendo e vencidos, e as falhas da DQ11. A numeração dos revisores (`Revisor 01`...) muda a cada banco novo.

## Indicadores

```sql
SELECT codigo, valor, numerador, denominador FROM gold.indicadores('2026-11-12', '2026-12-11');
SELECT codigo, valor, numerador, denominador FROM gold.indicadores();
```

| Indicador | 30 dias (12/11 a 11/12) | Conta | Período todo | Conta |
|---|---|---|---|---|
| Solicitações recebidas | 144 | | 450 | |
| Pendências abertas | 30 | | 30 | |
| Tempo mediano até a resposta | 73,26 h | | 92,31 h | |
| Taxa de aprovação | 85,43% | 129 / 151 | 88,60% | 373 / 421 |
| Cumprimento do SLA | 84,75% | 150 / 177 | 86,93% | 419 / 482 |
| Taxa de complementação | 25,69% | 37 / 144 | 28,00% | 126 / 450 |
| Resolução sem escalonamento | 65,36% | 217 / 332 | 61,78% | 556 / 900 |
| Satisfação | 79,31% | 161 / 203 | 79,34% | 434 / 547 |
| Perguntas sem evidência | 91 | | 296 | |
| Cobertura do acervo | 0,00% | 0 / 10 | 0,00% | 0 / 10 |
| Custo médio por atendimento | US$ 0,006121 | 2,913415 / 476 | US$ 0,006272 | 8,467103 / 1.350 |
| Chamadas sem custo | 0 | | 0 | |

Como ler:

- **O tempo mediano de 30 dias parece melhor do que é.** As 30 solicitações ainda abertas não entram na conta, e as mais demoradas tendem a estar entre elas. Compare períodos já encerrados.
- **Aprovação e SLA têm denominadores diferentes.** A aprovação ignora os pedidos de correção (373 + 48 = 421). O SLA conta as três decisões (373 + 48 + 61 = 482).
- **A cobertura é zero porque o lote fictício não traz documentos.** Não é erro de cálculo. O resultado com o acervo real está nas [evidências da #51](../evidencias/F4/51-documentacao-dados.md#acervo-real).

## Gráficos

**G1, solicitações por dia** (`gold.kpi_g1('2026-12-01', '2026-12-11')`). O dia sem movimento aparece com zero:

| 01/12 | 02/12 | 03/12 | 04/12 | 05/12 | 06/12 | 07/12 | 08/12 | 09/12 | 10/12 | 11/12 |
|---|---|---|---|---|---|---|---|---|---|---|
| 5 | 3 | 1 | 2 | 1 | 0 | 15 | 9 | 11 | 6 | 4 |

**G2 e G4, distribuição e tempo por serviço** (`gold.kpi_g2()` e `gold.kpi_g4()`):

| Serviço | Solicitações | % | Respondidas | Mediana (h) | p90 (h) |
|---|---|---|---|---|---|
| SEP07 Licenças | 150 | 33,33 | 120 | 96,21 | 239,28 |
| SEP09 Atualização cadastral | 131 | 29,11 | 111 | 68,58 | 192,97 |
| SEP06 Progressão funcional | 105 | 23,33 | 86 | 117,16 | 335,07 |
| SEP01 Concursos públicos | 64 | 14,22 | 56 | 73,67 | 237,37 |

Os percentuais somam 99,99 por arredondamento.

**G3, situação por semana** (`gold.kpi_g3('2026-11-23')`). A função devolve uma linha por semana e situação; aqui está em colunas. Traço: a combinação não vem na resposta.

| Semana de | Respondida | Aguardando complementação | Aguardando revisão | Em correção | Em processamento | Cancelada | Cancelada por decurso |
|---|---|---|---|---|---|---|---|
| 23/11 | 26 | 1 | – | – | – | 2 | 2 |
| 30/11 | 19 | 3 | 1 | – | – | 1 | – |
| 07/12 | 20 | 8 | 15 | 1 | 1 | – | – |

**G5, aprovação e reprovação por semana** (`gold.kpi_g5('2026-11-09')`):

| Semana de | Aprovadas | Reprovadas | Taxa de aprovação |
|---|---|---|---|
| 09/11 | 37 | 2 | 94,87% |
| 16/11 | 26 | 4 | 86,67% |
| 23/11 | 30 | 5 | 85,71% |
| 30/11 | 29 | 3 | 90,63% |
| 07/12 | 32 | 8 | 80,00% |

**G6, perguntas sem evidência por serviço** (`gold.kpi_g6()`): SEP06 51, SEP01 46, SEP03 40, SEP07 40, SEP09 36, SEP10 32, SEP04 24, SEP05 10, SEP08 10, GERAL 5, SEP02 2. A soma é 296, igual ao indicador. Com perguntas sobre dois serviços, ela passaria do total.

## Tabelas

**T1, pendências abertas** (`gold.tab_t1()`, 5 das 30 linhas):

| Protocolo | Serviço | Situação | Dias em aberto | Prazo | Responsável |
|---|---|---|---|---|---|
| SEPLAG-2026-000374 | SEP09 | Aguardando complementação | 17 | 18/12/2026 | Revisor 02 |
| SEPLAG-2026-000383 | SEP06 | Aguardando complementação | 13 | 20/12/2026 | Revisor 05 |
| SEPLAG-2026-000391 | SEP07 | Aguardando revisão | 13 | 11/12/2026 | Revisor 01 |
| SEPLAG-2026-000399 | SEP09 | Aguardando complementação | 11 | 12/12/2026 | sem responsável |
| SEPLAG-2026-000404 | SEP06 | Aguardando complementação | 9 | 19/12/2026 | Revisor 05 |

**T2, resumo por serviço** (`gold.tab_t2()`). Quantidade, percentual e mediana são os de G2 e G4:

| Serviço | Aprovadas | Reprovadas | Pendentes |
|---|---|---|---|
| SEP07 | 120 | 15 | 10 |
| SEP09 | 111 | 6 | 7 |
| SEP06 | 86 | 12 | 10 |
| SEP01 | 56 | 13 | 3 |

As reprovadas somam 46, e não 48: aqui se contam solicitações, e duas delas foram reprovadas duas vezes cada.

**T3, fila por revisor** (`gold.tab_t3()`):

| Revisor | Em análise | Vencendo | Vencidas |
|---|---|---|---|
| Revisor 01 | 2 | 0 | 1 |
| Revisor 02 | 1 | 0 | 0 |
| Revisor 04 | 2 | 1 | 0 |
| Revisor 05 | 4 | 2 | 0 |
| Revisor 06 | 7 | 3 | 0 |
| sem revisor | 1 | 0 | 0 |

**T4, perguntas sem resposta** (`gold.tab_t4()`): as mesmas contagens da G6, com a data da última ocorrência. Exemplo: SEP06, 51, 11/12/2026.

**T5, qualidade dos dados** (`qualidade.vw_t5`): resultado completo nas [evidências da #51](../evidencias/F4/51-documentacao-dados.md#qualidade-dos-dados), medido com o lote atual, diferente do desta página.

**T6, fontes mais citadas** (`gold.tab_t6()`): uma linha só, `FORA_DO_ACERVO`, com 2.432 citações. O lote fictício cita documentos inventados, que não estão no catálogo. Com o acervo real, aparecem o título e a vigência de cada documento.

## Snapshot do relatório

```sql
SELECT gold.snapshot_indicadores('{"inicio": "2026-11-12", "fim": "2026-12-11"}');
```

Trecho da saída (o snapshot completo traz também `data_referencia`, `versao_dados`, os 12 indicadores e as visualizações):

```json
{
  "filtros": {"fim": "2026-12-11", "inicio": "2026-11-12"},
  "gerado_em": "2026-12-13T19:34:59.769257+00:00",
  "indicadores": [
    {"nome": "Solicitações recebidas", "valor": 144, "codigo": "solicitacoes_recebidas", "unidade": "contagem",
     "definicao": "Solicitações recebidas no período.", "numerador": null, "denominador": null}
  ]
}
```
