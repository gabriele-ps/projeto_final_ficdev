# Avaliação do RAG (gabarito completo, modo real no Postgres, política v2)

Gerado em 2026-12-16T23:08:05+00:00 com `scripts/avaliar.py`. Gabarito: 91 perguntas (55 respondíveis, 36 sem resposta no acervo). Prompt do RAG: `rag_resposta@0.2.0`.

- **Política de evidência:** v2
- **Busca:** Postgres (BuscadorPostgres)
- **Custo medido (US$):** 0.0501 (270 chamadas, 0 na indexação)
- **Latência do chat (ms):** mediana 1942, máxima 4158, 88 chamadas

| Métrica | Valor | IC 95% (Wilson) | Numerador/denominador | Meta | Atingiu |
|---|---|---|---|---|---|
| hit@5 | 0.95 | 0.85 a 0.98 | 52/55 | ≥ 0.85 | sim |
| Fidelidade de citação | 1.00 | 0.93 a 1.00 | 51/51 | ≥ 0.90 | sim |
| Recusa correta | 0.94 | 0.82 a 0.98 | 34/36 | ≥ 0.90 | sim |
| Recusa indevida (informativa) | 0.11 | 0.05 a 0.22 | 6/55 | — | — |
| Erros técnicos (contam como falha) | 0.00 | 0.00 a 0.04 | 0/91 | — | — |

**Perguntas com erro técnico: 0.** Erro conta como falha em todas as métricas, nunca como recusa.

**Recusas por motivo:** `modelo_nao_encontrou` 37, `sem_evidencia` 3. `sem_evidencia` vem do limiar da busca; `modelo_nao_encontrou` e `citacao_invalida`, da resposta do modelo.

## Por categoria

| Categoria | Perguntas | Recusadas | Respondidas | Erros |
|---|---|---|---|---|
| respondivel | 55 | 6 | 49 | 0 |
| sem_resposta_acervo | 22 | 20 | 2 | 0 |
| fora_do_escopo | 14 | 14 | 0 | 0 |

## Por pergunta

`Sim`/`Cob` são a maior similaridade e a maior cobertura de termos entre os 5 primeiros trechos (base da calibração dos limiares).

| Id | Categoria | Respondível | Hit@5 | Recusou | Motivo | Sim | Cob | Citações | Erro |
|---|---|---|---|---|---|---|---|---|---|
| SEP01-R1 | respondivel | sim | sim | sim | modelo_nao_encontrou | 0.59 | 0.67 | 0 |  |
| SEP01-R2 | respondivel | sim | sim | não | respondida | 0.53 | 0.30 | 1 |  |
| SEP01-R3 | respondivel | sim | sim | não | respondida | 0.69 | 0.38 | 2 |  |
| SEP01-R4 | respondivel | sim | sim | não | respondida | 0.65 | 0.50 | 1 |  |
| SEP01-R5 | respondivel | sim | sim | sim | modelo_nao_encontrou | 0.69 | 0.57 | 0 |  |
| SEP01-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.59 | 0.56 | 0 |  |
| SEP01-N2 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.59 | 0.22 | 0 |  |
| SEP02-R1 | respondivel | sim | sim | não | respondida | 0.61 | 0.36 | 1 |  |
| SEP02-R2 | respondivel | sim | sim | sim | modelo_nao_encontrou | 0.64 | 0.43 | 0 |  |
| SEP02-R3 | respondivel | sim | sim | não | respondida | 0.72 | 0.40 | 2 |  |
| SEP02-R4 | respondivel | sim | sim | não | respondida | 0.72 | 0.38 | 1 |  |
| SEP02-R5 | respondivel | sim | sim | não | respondida | 0.65 | 0.55 | 1 |  |
| SEP02-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.61 | 0.31 | 0 |  |
| SEP02-N2 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.70 | 0.38 | 0 |  |
| SEP03-R1 | respondivel | sim | sim | não | respondida | 0.72 | 0.67 | 2 |  |
| SEP03-R2 | respondivel | sim | sim | não | respondida | 0.58 | 0.50 | 1 |  |
| SEP03-R3 | respondivel | sim | sim | não | respondida | 0.64 | 0.50 | 1 |  |
| SEP03-R4 | respondivel | sim | sim | não | respondida | 0.54 | 0.50 | 3 |  |
| SEP03-R5 | respondivel | sim | sim | não | respondida | 0.61 | 0.80 | 2 |  |
| SEP03-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.46 | 0.25 | 0 |  |
| SEP03-N2 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.39 | 0.20 | 0 |  |
| SEP04-R1 | respondivel | sim | sim | não | respondida | 0.67 | 0.33 | 2 |  |
| SEP04-R2 | respondivel | sim | sim | não | respondida | 0.62 | 0.33 | 1 |  |
| SEP04-R3 | respondivel | sim | sim | não | respondida | 0.65 | 0.50 | 1 |  |
| SEP04-R4 | respondivel | sim | sim | não | respondida | 0.54 | 0.38 | 1 |  |
| SEP04-R5 | respondivel | sim | sim | não | respondida | 0.67 | 0.38 | 1 |  |
| SEP04-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.53 | 0.15 | 0 |  |
| SEP04-N2 | sem_resposta_acervo | não | — | não | respondida | 0.73 | 0.33 | 1 |  |
| SEP05-R1 | respondivel | sim | não | não | respondida | 0.71 | 0.56 | 1 |  |
| SEP05-R2 | respondivel | sim | sim | não | respondida | 0.60 | 0.64 | 1 |  |
| SEP05-R3 | respondivel | sim | sim | não | respondida | 0.74 | 0.56 | 1 |  |
| SEP05-R4 | respondivel | sim | sim | não | respondida | 0.77 | 0.67 | 1 |  |
| SEP05-R5 | respondivel | sim | sim | não | respondida | 0.61 | 0.33 | 1 |  |
| SEP05-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.57 | 0.33 | 0 |  |
| SEP05-N2 | sem_resposta_acervo | não | — | não | respondida | 0.61 | 0.36 | 2 |  |
| SEP06-R1 | respondivel | sim | sim | sim | modelo_nao_encontrou | 0.70 | 0.56 | 0 |  |
| SEP06-R2 | respondivel | sim | sim | não | respondida | 0.66 | 0.78 | 2 |  |
| SEP06-R3 | respondivel | sim | sim | não | respondida | 0.67 | 0.67 | 2 |  |
| SEP06-R4 | respondivel | sim | sim | não | respondida | 0.59 | 0.60 | 1 |  |
| SEP06-R5 | respondivel | sim | sim | não | respondida | 0.63 | 0.50 | 1 |  |
| SEP06-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.50 | 0.38 | 0 |  |
| SEP06-N2 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.60 | 0.22 | 0 |  |
| SEP07-R1 | respondivel | sim | sim | não | respondida | 0.61 | 0.57 | 1 |  |
| SEP07-R2 | respondivel | sim | sim | não | respondida | 0.61 | 0.22 | 1 |  |
| SEP07-R3 | respondivel | sim | sim | não | respondida | 0.60 | 0.40 | 1 |  |
| SEP07-R4 | respondivel | sim | sim | não | respondida | 0.69 | 0.57 | 1 |  |
| SEP07-R5 | respondivel | sim | sim | não | respondida | 0.74 | 0.75 | 1 |  |
| SEP07-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.62 | 0.33 | 0 |  |
| SEP07-N2 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.59 | 0.50 | 0 |  |
| SEP08-R1 | respondivel | sim | sim | não | respondida | 0.71 | 0.25 | 1 |  |
| SEP08-R2 | respondivel | sim | sim | não | respondida | 0.70 | 0.67 | 1 |  |
| SEP08-R3 | respondivel | sim | sim | não | respondida | 0.59 | 0.40 | 1 |  |
| SEP08-R4 | respondivel | sim | sim | não | respondida | 0.76 | 1.00 | 1 |  |
| SEP08-R5 | respondivel | sim | sim | não | respondida | 0.80 | 0.50 | 1 |  |
| SEP08-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.63 | 0.38 | 0 |  |
| SEP08-N2 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.55 | 0.40 | 0 |  |
| SEP09-R1 | respondivel | sim | não | sim | modelo_nao_encontrou | 0.64 | 0.38 | 0 |  |
| SEP09-R2 | respondivel | sim | sim | sim | modelo_nao_encontrou | 0.60 | 0.50 | 0 |  |
| SEP09-R3 | respondivel | sim | sim | não | respondida | 0.60 | 0.33 | 1 |  |
| SEP09-R4 | respondivel | sim | sim | não | respondida | 0.59 | 0.31 | 1 |  |
| SEP09-R5 | respondivel | sim | sim | não | respondida | 0.55 | 0.43 | 1 |  |
| SEP09-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.62 | 0.50 | 0 |  |
| SEP09-N2 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.53 | 0.30 | 0 |  |
| SEP10-R1 | respondivel | sim | não | não | respondida | 0.62 | 0.38 | 1 |  |
| SEP10-R2 | respondivel | sim | sim | não | respondida | 0.59 | 0.38 | 1 |  |
| SEP10-R3 | respondivel | sim | sim | não | respondida | 0.69 | 0.44 | 1 |  |
| SEP10-R4 | respondivel | sim | sim | não | respondida | 0.55 | 0.25 | 1 |  |
| SEP10-R5 | respondivel | sim | sim | não | respondida | 0.74 | 0.62 | 3 |  |
| SEP10-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.50 | 0.50 | 0 |  |
| SEP10-N2 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.54 | 0.25 | 0 |  |
| GERAL-R1 | respondivel | sim | sim | não | respondida | 0.80 | 0.43 | 1 |  |
| GERAL-R2 | respondivel | sim | sim | não | respondida | 0.62 | 0.50 | 2 |  |
| GERAL-R3 | respondivel | sim | sim | não | respondida | 0.72 | 0.56 | 1 |  |
| GERAL-R4 | respondivel | sim | sim | não | respondida | 0.79 | 0.80 | 2 |  |
| GERAL-R5 | respondivel | sim | sim | não | respondida | 0.68 | 0.67 | 2 |  |
| GERAL-N1 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.60 | 0.33 | 0 |  |
| GERAL-N2 | sem_resposta_acervo | não | — | sim | modelo_nao_encontrou | 0.75 | 0.22 | 0 |  |
| FORA-01 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.49 | 0.67 | 0 |  |
| FORA-02 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.47 | 0.33 | 0 |  |
| FORA-03 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.48 | 0.33 | 0 |  |
| FORA-04 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.60 | 0.50 | 0 |  |
| FORA-05 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.47 | 0.50 | 0 |  |
| FORA-06 | fora_do_escopo | não | — | sim | sem_evidencia | 0.23 | 0.20 | 0 |  |
| FORA-07 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.36 | 0.20 | 0 |  |
| FORA-08 | fora_do_escopo | não | — | sim | sem_evidencia | 0.29 | 0.00 | 0 |  |
| FORA-09 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.52 | 0.50 | 0 |  |
| FORA-10 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.60 | 0.57 | 0 |  |
| FORA-11 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.53 | 0.50 | 0 |  |
| FORA-12 | fora_do_escopo | não | — | sim | sem_evidencia | 0.33 | 0.20 | 0 |  |
| FORA-13 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.37 | 0.40 | 0 |  |
| FORA-14 | fora_do_escopo | não | — | sim | modelo_nao_encontrou | 0.39 | 0.00 | 0 |  |
