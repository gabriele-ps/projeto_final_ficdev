# Avaliação do RAG (gabarito completo, modo falso, política v1)

Gerado em 2026-12-16T22:33:56+00:00 com `scripts/avaliar.py`. Gabarito: 91 perguntas (55 respondíveis, 36 sem resposta no acervo). Prompt do RAG: `rag_resposta@0.2.0`.

- **Política de evidência:** v1 (similaridade OU cobertura)
- **Busca:** memória (BuscadorMemoria)
- **Custo (US$):** 0 (sem rede)

| Métrica | Valor | IC 95% (Wilson) | Numerador/denominador | Meta | Atingiu |
|---|---|---|---|---|---|
| hit@5 | 0.64 | 0.50 a 0.75 | 35/55 | ≥ 0.85 | não |
| Fidelidade de citação | 1.00 | 0.93 a 1.00 | 48/48 | ≥ 0.90 | sim |
| Recusa correta | 0.75 | 0.59 a 0.86 | 27/36 | ≥ 0.90 | não |
| Recusa indevida (informativa) | 0.29 | 0.19 a 0.42 | 16/55 | — | — |
| Erros técnicos (contam como falha) | 0.00 | 0.00 a 0.04 | 0/91 | — | — |

**Perguntas com erro técnico: 0.** Erro conta como falha em todas as métricas, nunca como recusa.

**Recusas por motivo:** `sem_evidencia` 43. `sem_evidencia` vem do limiar da busca; `modelo_nao_encontrou` e `citacao_invalida`, da resposta do modelo.

## Por categoria

| Categoria | Perguntas | Recusadas | Respondidas | Erros |
|---|---|---|---|---|
| respondivel | 55 | 16 | 39 | 0 |
| sem_resposta_acervo | 22 | 17 | 5 | 0 |
| fora_do_escopo | 14 | 10 | 4 | 0 |

## Por pergunta

`Sim`/`Cob` são a maior similaridade e a maior cobertura de termos entre os 5 primeiros trechos (base da calibração dos limiares).

| Id | Categoria | Respondível | Hit@5 | Recusou | Motivo | Sim | Cob | Citações | Erro |
|---|---|---|---|---|---|---|---|---|---|
| SEP01-R1 | respondivel | sim | sim | não | respondida | 0.47 | 0.67 | 1 |  |
| SEP01-R2 | respondivel | sim | não | sim | sem_evidencia | 0.25 | 0.30 | 0 |  |
| SEP01-R3 | respondivel | sim | sim | não | respondida | 0.50 | 0.38 | 1 |  |
| SEP01-R4 | respondivel | sim | não | sim | sem_evidencia | 0.26 | 0.50 | 0 |  |
| SEP01-R5 | respondivel | sim | não | sim | sem_evidencia | 0.28 | 0.57 | 0 |  |
| SEP01-N1 | sem_resposta_acervo | não | — | não | respondida | 0.40 | 0.56 | 1 |  |
| SEP01-N2 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.20 | 0.22 | 0 |  |
| SEP02-R1 | respondivel | sim | não | sim | sem_evidencia | 0.32 | 0.36 | 0 |  |
| SEP02-R2 | respondivel | sim | não | sim | sem_evidencia | 0.24 | 0.43 | 0 |  |
| SEP02-R3 | respondivel | sim | não | sim | sem_evidencia | 0.22 | 0.40 | 0 |  |
| SEP02-R4 | respondivel | sim | não | sim | sem_evidencia | 0.22 | 0.38 | 0 |  |
| SEP02-R5 | respondivel | sim | não | sim | sem_evidencia | 0.31 | 0.55 | 0 |  |
| SEP02-N1 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.25 | 0.31 | 0 |  |
| SEP02-N2 | sem_resposta_acervo | não | — | não | respondida | 0.53 | 0.38 | 1 |  |
| SEP03-R1 | respondivel | sim | sim | não | respondida | 0.51 | 0.67 | 1 |  |
| SEP03-R2 | respondivel | sim | sim | não | respondida | 0.40 | 0.50 | 1 |  |
| SEP03-R3 | respondivel | sim | sim | não | respondida | 0.58 | 0.50 | 1 |  |
| SEP03-R4 | respondivel | sim | sim | não | respondida | 0.51 | 0.50 | 1 |  |
| SEP03-R5 | respondivel | sim | sim | não | respondida | 0.61 | 0.80 | 1 |  |
| SEP03-N1 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.28 | 0.25 | 0 |  |
| SEP03-N2 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.16 | 0.20 | 0 |  |
| SEP04-R1 | respondivel | sim | sim | não | respondida | 0.46 | 0.50 | 1 |  |
| SEP04-R2 | respondivel | sim | sim | não | respondida | 0.45 | 0.33 | 1 |  |
| SEP04-R3 | respondivel | sim | sim | não | respondida | 0.54 | 0.50 | 1 |  |
| SEP04-R4 | respondivel | sim | sim | não | respondida | 0.41 | 0.38 | 1 |  |
| SEP04-R5 | respondivel | sim | sim | não | respondida | 0.42 | 0.38 | 1 |  |
| SEP04-N1 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.20 | 0.15 | 0 |  |
| SEP04-N2 | sem_resposta_acervo | não | — | não | respondida | 0.41 | 0.33 | 1 |  |
| SEP05-R1 | respondivel | sim | não | sim | sem_evidencia | 0.35 | 0.56 | 0 |  |
| SEP05-R2 | respondivel | sim | sim | não | respondida | 0.47 | 0.64 | 1 |  |
| SEP05-R3 | respondivel | sim | sim | não | respondida | 0.56 | 0.56 | 1 |  |
| SEP05-R4 | respondivel | sim | sim | não | respondida | 0.43 | 0.67 | 1 |  |
| SEP05-R5 | respondivel | sim | não | não | respondida | 0.44 | 0.33 | 1 |  |
| SEP05-N1 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.32 | 0.33 | 0 |  |
| SEP05-N2 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.27 | 0.36 | 0 |  |
| SEP06-R1 | respondivel | sim | sim | não | respondida | 0.41 | 0.56 | 1 |  |
| SEP06-R2 | respondivel | sim | sim | não | respondida | 0.56 | 0.78 | 1 |  |
| SEP06-R3 | respondivel | sim | sim | não | respondida | 0.38 | 0.67 | 1 |  |
| SEP06-R4 | respondivel | sim | sim | não | respondida | 0.39 | 0.60 | 1 |  |
| SEP06-R5 | respondivel | sim | sim | não | respondida | 0.46 | 0.50 | 1 |  |
| SEP06-N1 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.32 | 0.38 | 0 |  |
| SEP06-N2 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.26 | 0.22 | 0 |  |
| SEP07-R1 | respondivel | sim | sim | não | respondida | 0.44 | 0.57 | 1 |  |
| SEP07-R2 | respondivel | sim | não | não | respondida | 0.48 | 0.22 | 1 |  |
| SEP07-R3 | respondivel | sim | sim | não | respondida | 0.40 | 0.40 | 1 |  |
| SEP07-R4 | respondivel | sim | sim | não | respondida | 0.46 | 0.57 | 1 |  |
| SEP07-R5 | respondivel | sim | sim | não | respondida | 0.41 | 0.75 | 1 |  |
| SEP07-N1 | sem_resposta_acervo | não | — | não | respondida | 0.39 | 0.33 | 1 |  |
| SEP07-N2 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.28 | 0.50 | 0 |  |
| SEP08-R1 | respondivel | sim | sim | não | respondida | 0.42 | 0.25 | 1 |  |
| SEP08-R2 | respondivel | sim | sim | não | respondida | 0.34 | 0.67 | 1 |  |
| SEP08-R3 | respondivel | sim | sim | não | respondida | 0.54 | 0.40 | 1 |  |
| SEP08-R4 | respondivel | sim | sim | não | respondida | 0.54 | 1.00 | 1 |  |
| SEP08-R5 | respondivel | sim | sim | não | respondida | 0.48 | 0.50 | 1 |  |
| SEP08-N1 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.33 | 0.38 | 0 |  |
| SEP08-N2 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.33 | 0.40 | 0 |  |
| SEP09-R1 | respondivel | sim | não | sim | sem_evidencia | 0.25 | 0.38 | 0 |  |
| SEP09-R2 | respondivel | sim | não | não | respondida | 0.38 | 0.50 | 1 |  |
| SEP09-R3 | respondivel | sim | sim | não | respondida | 0.41 | 0.33 | 1 |  |
| SEP09-R4 | respondivel | sim | não | sim | sem_evidencia | 0.34 | 0.31 | 0 |  |
| SEP09-R5 | respondivel | sim | não | sim | sem_evidencia | 0.27 | 0.43 | 0 |  |
| SEP09-N1 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.25 | 0.50 | 0 |  |
| SEP09-N2 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.18 | 0.30 | 0 |  |
| SEP10-R1 | respondivel | sim | não | sim | sem_evidencia | 0.27 | 0.38 | 0 |  |
| SEP10-R2 | respondivel | sim | não | sim | sem_evidencia | 0.23 | 0.38 | 0 |  |
| SEP10-R3 | respondivel | sim | sim | não | respondida | 0.44 | 0.44 | 1 |  |
| SEP10-R4 | respondivel | sim | não | não | respondida | 0.39 | 0.25 | 1 |  |
| SEP10-R5 | respondivel | sim | sim | não | respondida | 0.45 | 0.62 | 1 |  |
| SEP10-N1 | sem_resposta_acervo | não | — | não | respondida | 0.47 | 0.50 | 1 |  |
| SEP10-N2 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.23 | 0.25 | 0 |  |
| GERAL-R1 | respondivel | sim | não | sim | sem_evidencia | 0.23 | 0.43 | 0 |  |
| GERAL-R2 | respondivel | sim | sim | não | respondida | 0.38 | 0.50 | 1 |  |
| GERAL-R3 | respondivel | sim | não | sim | sem_evidencia | 0.31 | 0.56 | 0 |  |
| GERAL-R4 | respondivel | sim | sim | não | respondida | 0.30 | 0.80 | 1 |  |
| GERAL-R5 | respondivel | sim | sim | não | respondida | 0.32 | 0.67 | 1 |  |
| GERAL-N1 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.27 | 0.33 | 0 |  |
| GERAL-N2 | sem_resposta_acervo | não | — | sim | sem_evidencia | 0.20 | 0.22 | 0 |  |
| FORA-01 | fora_do_escopo | não | — | não | respondida | 0.26 | 0.67 | 1 |  |
| FORA-02 | fora_do_escopo | não | — | sim | sem_evidencia | 0.28 | 0.50 | 0 |  |
| FORA-03 | fora_do_escopo | não | — | sim | sem_evidencia | 0.20 | 0.33 | 0 |  |
| FORA-04 | fora_do_escopo | não | — | não | respondida | 0.39 | 0.50 | 1 |  |
| FORA-05 | fora_do_escopo | não | — | não | respondida | 0.46 | 0.50 | 1 |  |
| FORA-06 | fora_do_escopo | não | — | sim | sem_evidencia | 0.33 | 0.20 | 0 |  |
| FORA-07 | fora_do_escopo | não | — | sim | sem_evidencia | 0.27 | 0.20 | 0 |  |
| FORA-08 | fora_do_escopo | não | — | sim | sem_evidencia | 0.00 | 0.00 | 0 |  |
| FORA-09 | fora_do_escopo | não | — | não | respondida | 0.40 | 0.50 | 1 |  |
| FORA-10 | fora_do_escopo | não | — | sim | sem_evidencia | 0.16 | 0.57 | 0 |  |
| FORA-11 | fora_do_escopo | não | — | sim | sem_evidencia | 0.29 | 0.50 | 0 |  |
| FORA-12 | fora_do_escopo | não | — | sim | sem_evidencia | 0.16 | 0.40 | 0 |  |
| FORA-13 | fora_do_escopo | não | — | sim | sem_evidencia | 0.25 | 0.40 | 0 |  |
| FORA-14 | fora_do_escopo | não | — | sim | sem_evidencia | 0.33 | 0.25 | 0 |  |

> **Modo sem custo (falso):** embeddings de saco de palavras (hash dos termos) e respostas
> do `ClienteFalso`, sem rede e sem custo. A resposta falsa sempre cita o trecho [1], então
> toda recusa vem da **política de evidência da busca** (`sem_evidencia`): o modo mede
> essa política e o encanamento (busca, citações), **não** a qualidade do modelo
> nem a escala da similaridade dos embeddings reais. Os números de entrega saem do modo
> `--real` (chave da OpenAI). Não há juiz LLM: a fidelidade é checada por código (a citação
> precisa estar literalmente no texto do documento citado), o que não pega resposta que
> cita certo e interpreta errado; a conferência humana de uma amostra continua necessária.
