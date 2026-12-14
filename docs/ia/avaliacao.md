# Avaliação do RAG: gabarito reduzido (#61)

Escopo do MVP (docs/05 §3): **20 perguntas**, 2 por serviço SEP01–SEP10. Uma tem resposta no acervo; a outra não tem e precisa ser recusada.

## Gabarito

`tests/eval/gabarito_reduzido.json`, gerado deterministicamente das `perguntas_exemplo` dos lotes do Gemini (`python scripts/avaliar.py --gerar-gabarito`):
- **respondível:** a 1ª pergunta com `respondivel = true` cujos `fatos_ids` apontam para documentos. `documentos_esperados` são os documentos desses fatos;
- **sem resposta:** a 1ª com `respondivel = false`.

Um teste garante que o arquivo versionado é igual ao que o acervo gera e que os documentos esperados existem.

## Métricas (numerador / denominador)

| Métrica | Definição | Meta |
|---|---|---|
| hit@5 | respondíveis com algum documento esperado entre os 5 primeiros recuperados / respondíveis | ≥ 0,85 |
| Fidelidade de citação | respostas dadas em que **toda** citação está no texto indexado do documento citado / respostas dadas (resposta sem citação conta como infiel) | ≥ 0,90 |
| Recusa correta | sem resposta que o sistema recusou / sem resposta | ≥ 0,90 |
| Recusa indevida (informativa) | respondíveis recusadas / respondíveis | — |
| Erros técnicos (à parte) | perguntas com `erro` / todas as perguntas; também em `n_erros` no relatório | — |

Denominador zero → valor nulo, nunca 0.

**Erro técnico conta como falha, nunca como recusa.** Se a OpenAI cair, ficar sem cota ou alguma exceção acontecer, a pergunta fica com `erro` e `recusou = false`. Ela continua no denominador de hit@5, fidelidade e recusa correta, mas não soma no numerador. Assim, uma rodada `--real` com a API fora do ar não bate a meta de recusa correta sem ninguém ter recusado nada. O relatório mostra `n_erros`; com erro, refaça a rodada antes de usar os números como evidência.

## Como rodar

```bash
python scripts/avaliar.py           # modo falso (ClienteFalso, sem rede): testa o encanamento
python scripts/avaliar.py --real    # modo real: precisa de OPENAI_API_KEY; sai com 1 se alguma meta falhar
python scripts/avaliar.py --real --filtrar-servico   # busca só no serviço da pergunta
```

O relatório vai para `docs/evidencias/avaliacao/<data>-<modo>.md` e `.json`, com as métricas e o resultado por pergunta.

**O modo falso não mede qualidade:** os embeddings do `ClienteFalso` vêm de um hash, e o "modelo" sempre responde citando [1]. Os números de entrega saem do modo real, rodado pelo Adriano com a chave.

## Motivo de cada recusa e calibração (0.2.0)

O relatório grava o `motivo` de cada pergunta (coluna **Motivo** e `motivos_recusa` no JSON) e a versão do prompt usado (`prompt_rag`):

| Motivo | Onde a recusa acontece |
|---|---|
| `sem_evidencia` | Na busca: nenhum trecho passa do limiar (similaridade 0,35 ou cobertura de termos 0,6). O modelo nem é chamado. |
| `modelo_nao_encontrou` | No modelo: recebeu os trechos e respondeu `NAO_ENCONTREI`. |
| `citacao_invalida` | Na verificação por código: a resposta não citou `[n]` ou citou um número inexistente. |
| `respondida` | Não recusou. |

Na rodada real de 14/12/2026 (prompt 0.1.0), as 4 recusas indevidas (SEP01-Q1, SEP06-Q1, SEP07-Q1, SEP09-Q1) tinham documentos recuperados, então não vieram do limiar. Por isso o limiar foi mantido. O ajuste foi o `rag_resposta@0.2.0`:
- responde de forma direta quando um trecho traz o ponto central (também trecho curto, dado citado em outro ato ou regra do trecho aplicada ao caso, sem cálculo);
- responde de forma parcial quando falta parte do que foi perguntado, sempre citando e dizendo, na última frase, o que a fonte não cobre;
- continua respondendo `NAO_ENCONTREI` quando falta o dado central pedido (número, data, prazo, valor, norma, documento, contato) e não responde só com informação vizinha. Essa regra protege a recusa correta: as 10 perguntas sem resposta do gabarito pedem exatamente esse tipo de dado.

Resultado (rodadas `--real` de 14/12/2026, mesmo gabarito, mesmo limiar):

| Métrica | Meta | 0.1.0 | 0.2.0 |
|---|---|---|---|
| hit@5 | ≥ 0,85 | 0,90 (9/10) | 0,90 (9/10) |
| Fidelidade de citação | ≥ 0,90 | 1,00 (6/6) | 1,00 (8/8) |
| Recusa correta | ≥ 0,90 | 1,00 (10/10) | 1,00 (10/10) |
| Recusa indevida (informativa) | — | 0,40 (4/10) | 0,20 (2/10) |
| Erros técnicos | — | 0/20 | 0/20 |

A 0.2.0 passou a responder SEP07-Q1 e SEP09-Q1, com citação. Continuam recusadas SEP01-Q1 (procedimento de um edital de 2018 para uma pergunta geral) e SEP06-Q1 (a pergunta pede a norma que vale hoje e o acervo não confirma a vigência), as duas pelo modelo (`modelo_nao_encontrou`), não pelo limiar. Todas as 12 recusas da rodada vieram do modelo. Evidências: `docs/evidencias/avaliacao/2026-12-14-real.md` (0.1.0) e `2026-12-14-real-v0.2.0.md` (0.2.0), com os `.json`.
