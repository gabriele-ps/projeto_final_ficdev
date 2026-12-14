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
