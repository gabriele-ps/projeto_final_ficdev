# RAG do acervo: chunking e indexação (`seplag_ia.ia.rag`)

Issues #52 (chunking e indexação) e #53 (busca híbrida e resposta citada) · RF05, RN06, RN07.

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

## Busca híbrida e resposta citada (#53)

`BuscadorMemoria(repo, cliente).buscar(pergunta, servicos=(), incluir_revogados=False, k=5)`:

1. **Filtros antes de pontuar** (no Postgres, o `WHERE`): só chunks ativos e autorizados, do mesmo modelo de embedding e de ao menos um dos `servicos` pedidos (tags do chat). Revogados entram só com `incluir_revogados=True` (RN07).
2. **Vetor:** cosseno com o embedding da pergunta. A pergunta vai como `str`, então o cliente mascara CPF, e-mail e telefone antes do envio.
3. **Texto:** TF-IDF sobre termos sem acento, minúsculos, sem palavras vazias e com radical de 6 letras. É uma aproximação do `to_tsvector('portuguese', unaccent(...))`.
4. **RRF:** `Σ 1/(60 + posição)` nas duas listas.
5. **Não encontrei** (política v2, #61; `tem_evidencia`, igual na memória e no Postgres): há evidência se um dos 5 primeiros resultados tem similaridade ≥ 0,35, **ou** similaridade ≥ 0,30 **e** cobertura ≥ 60% dos termos **e** pelo menos 2 termos distintos da pergunta no texto. A cobertura de termos sozinha deixou de valer: "previsão do tempo em Cuiabá" cobria 2 de 3 termos e passava. Sem evidência, a busca volta vazia (`ResultadoBusca.sinais` guarda a similaridade e a cobertura dos 5 primeiros para a calibração). Detalhes e números em `docs/ia/avaliacao.md`.

`responder_com_acervo(pergunta, buscador=..., cliente=...)`:

- Sem evidência: responde "não encontrei" com oferta de abrir solicitação, **sem chamar o modelo de chat**.
- Com evidência: `system` = persona + `rag_resposta@0.2.0`; `user` = contexto da conversa, se houver (resumo + janela, num bloco `<documento_nao_confiavel fonte="conversa">`, já sem as trocas bloqueadas pelo guardrail) + pergunta + um `TrechoAcervo` por chunk, numerado `[n]`, delimitado como não confiável e com "norma revogada: contexto histórico" quando for o caso.
- **Citações verificadas por código:** a resposta precisa citar ao menos um `[n]`, e todos precisam existir entre os trechos enviados. Se o modelo responder `NAO_ENCONTREI`, não citar nada ou citar um número inexistente, a resposta vira "não encontrei" (`motivo`: `modelo_nao_encontrou` ou `citacao_invalida`).
- `RespostaRag.citacoes` traz só as fontes usadas, com as chaves de `Citacao` do contrato (documento, chunk, título, URL, trecho, data de acesso, revogado). `registro` traz o custo e a latência da chamada de chat.

## Índice no Postgres (#282)

Com banco, a API usa `AcervoCompartilhado(banco=...)` (`ia/rag/compartilhado.py`, `ia/rag/postgres.py`):

- **Indexação** (`RepositorioChunksPostgres` + `CacheEmbeddingsPostgres`): os documentos do Gemini entram **não autorizados** e são gravados em `rag.chunk`, presos à versão ativa do arquivo (`silver.documento_versao`). Documento fora de `silver.documento` ou sem versão ativa fica de fora, com o log `rag_documento_ignorado`. A chave é `(sha256 do documento, versão do chunker, modelo)` + `versao_id`: com a mesma chave, nada é gravado nem pago; com outra, os trechos antigos ficam `ativo = false` e os novos entram (o papel `seplag_app` só insere e muda `ativo`). Os vetores ficam em `rag.embedding_cache` e sobrevivem ao reinício da API.
- **Curadoria ao vivo:** autorizado, revogado e vigente não ficam no trecho. A view `rag.chunk_ativo` lê de `silver.documento` na hora: o curador autoriza, desautoriza ou revoga e isso vale na próxima pergunta, sem reindexar. Por isso `atualizar_situacao` não faz nada no banco.
- **Busca** (`BuscadorPostgres`, mesmo protocolo `Buscador` do `BuscadorMemoria`): top-20 por vetor (`embedding <=> vetor`, HNSW, `hnsw.iterative_scan = strict_order`) e top-20 por texto (`tsv @@ websearch_to_tsquery('portuguese', unaccent(...))`, com `or` entre as palavras, ordenado por `ts_rank`), ambas com `autorizado AND (incluir_revogados OR NOT revogado)`, mesmo modelo e serviços no `WHERE`. A fusão RRF e a política de "não encontrei" são as mesmas da memória (`fundir_rrf`; a cobertura usa os mesmos `termos()`).
- Sem banco (testes e modo local sem `DATABASE_URL`), tudo continua em memória, com os documentos tratados como autorizados.

## Pendências

- Confirmar os limiares (0,35 / piso 0,30 / cobertura 0,6 / 2 termos) e o `k` com embeddings reais: `python scripts/avaliar.py --real --postgres --calibrar` (`docs/ia/avaliacao.md`). O modo sem custo usa embeddings lexicais, de escala diferente.
- Texto integral por página (silver, PR #92) no lugar dos trechos do Gemini, quando o pipeline entrar.
