# RAG do acervo: chunking e indexação (`seplag_ia.ia.rag`)

Issue #52 · RF05. A busca híbrida e a resposta citada ficam na #53.

## Peças

| Arquivo | Papel |
|---|---|
| `chunking.py` | `chunk_estrutural(documento_id, texto, max_tokens=800, sobreposicao=0.15)`: corta nas marcas `Art.`, `§`, `Parágrafo único`, incisos romanos, `CAPÍTULO`, `Seção` ou rótulos `[...]` no início da linha. Agrupa unidades inteiras até o limite, e só fatia (com 15% de sobreposição) uma unidade que sozinha passa do limite. Cada chunk tem `chunk_id` (`<doc>-c0001`), `secao` e `sha256`. Tokens são estimados em ~4 caracteres. |
| `fonte_gemini.py` | `carregar_acervo_gemini()`: monta `DocumentoAcervo` a partir de `data/acervo/gemini/*.json`. Usa só o `trecho_literal` dos fatos (nunca a `afirmacao`, que é paráfrase), com o rótulo da localização. Vigência: `revogado` → `vigente=False, revogado=True` (RN07). Os documentos chegam **não autorizados**: `autorizar=True` existe só para a demonstração local. |
| `indexador.py` | `Indexador(cliente, repositorio, cache=..., modelo_embedding=..., max_tokens=...)`, `RepositorioChunksMemoria` e `CacheEmbeddingsMemoria`. |

## Regras

- **Idempotência:** cada documento ativo guarda a chave `(sha256 do texto, versão do chunker com parâmetros, modelo de embedding, autorizado, revogado, vigente)`. Com a mesma chave, nada acontece e o LLM não é chamado. Se a chave mudar, os chunks ativos do documento passam a inativos (o histórico fica guardado) e os novos entram ativos, sem duplicar `(documento_id, ordem)` entre os ativos.
- **Curadoria na reindexação:** se só `autorizado`, `revogado` ou `vigente` mudarem (texto, chunker e modelo iguais), os chunks ativos são atualizados no lugar, sem chunking e sem embedding novo (`documentos_situacao_atualizada` no resumo). Assim, uma fonte revogada ou desautorizada sai da busca na próxima reindexação, mesmo com o texto igual (PDF: "impedir o uso de fontes excluídas ou sem autorização").
- **Cache de embeddings** por `(sha256 do chunk, modelo)`: só texto novo gera chamada paga. Chunks iguais no mesmo documento geram um embedding só.
- **Falha no embedding** (`ErroLLM`): o documento não é gravado e a versão anterior continua ativa.
- **Acervo público sem mascarar:** os chunks vão ao `ClienteLLM` como `TrechoAcervo`, então telefones e e-mails oficiais continuam no vetor.
- **Tamanho para o Gemini:** `MAX_TOKENS_ACERVO_GEMINI = 200`. Os fatos são curtos, e com 800 tokens cada documento viraria 1 chunk misturando assuntos. Com 200 tokens, os 151 documentos rendem 195 chunks, com média de 93 tokens. Indexar tudo custa cerca de 18 mil tokens no `text-embedding-3-small` (~US$ 0,0004). Para o texto integral do silver (#92), vale o padrão de 800 (docs/02).

## Pendências

- `rag.chunk` no Postgres (pgvector + tsvector, HNSW e GIN): issue #152 (Squad Dados). Depois, a IA escreve `RepositorioChunksPostgres` com o mesmo protocolo.
- Texto integral por página (silver, PR #92) no lugar dos trechos do Gemini, quando o pipeline entrar.
