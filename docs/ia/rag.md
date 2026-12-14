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

1. **Filtros antes de pontuar** (no Postgres serão o `WHERE`): só chunks ativos e autorizados, do mesmo modelo de embedding e de ao menos um dos `servicos` pedidos (tags do chat). Revogados entram só com `incluir_revogados=True` (RN07).
2. **Vetor:** cosseno com o embedding da pergunta. A pergunta vai como `str`, então o cliente mascara CPF, e-mail e telefone antes do envio.
3. **Texto:** TF-IDF sobre termos sem acento, minúsculos, sem palavras vazias e com radical de 6 letras. É uma aproximação do `to_tsvector('portuguese', unaccent(...))`.
4. **RRF:** `Σ 1/(60 + posição)` nas duas listas.
5. **Não encontrei:** há evidência se algum resultado tem similaridade ≥ 0,35 **ou** cobre ≥ 60% dos termos da pergunta. Sem evidência, a busca volta vazia. Os limiares são iniciais e serão calibrados na avaliação.

`responder_com_acervo(pergunta, buscador=..., cliente=...)`:

- Sem evidência: responde "não encontrei" com oferta de abrir solicitação, **sem chamar o modelo de chat**.
- Com evidência: `system` = persona + `rag_resposta@0.1.0`; `user` = contexto da conversa, se houver (resumo + janela, num bloco `<documento_nao_confiavel fonte="conversa">`, já sem as trocas bloqueadas pelo guardrail) + pergunta + um `TrechoAcervo` por chunk, numerado `[n]`, delimitado como não confiável e com "norma revogada: contexto histórico" quando for o caso.
- **Citações verificadas por código:** a resposta precisa citar ao menos um `[n]`, e todos precisam existir entre os trechos enviados. Se o modelo responder `NAO_ENCONTREI`, não citar nada ou citar um número inexistente, a resposta vira "não encontrei" (`motivo`: `modelo_nao_encontrou` ou `citacao_invalida`).
- `RespostaRag.citacoes` traz só as fontes usadas, com as chaves de `Citacao` do contrato (documento, chunk, título, URL, trecho, data de acesso, revogado). `registro` traz o custo e a latência da chamada de chat.

## Pendências

- `rag.chunk` no Postgres (pgvector + tsvector, HNSW e GIN): issue #152 (Squad Dados). Depois, a IA escreve `RepositorioChunksPostgres` e a busca em SQL com os mesmos filtros e a mesma fusão RRF.
- Calibração dos limiares e do `k` com o gabarito das `perguntas_exemplo` (avaliação do RAG).
- Texto integral por página (silver, PR #92) no lugar dos trechos do Gemini, quando o pipeline entrar.
