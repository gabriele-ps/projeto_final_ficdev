"""RAG do acervo (RF05): chunking estrutural, indexação com cache de embeddings e (na #53) busca.

Uso (MVP em memória, com os lotes do Gemini)::

    from seplag_ia.ia.rag import (
        MAX_TOKENS_ACERVO_GEMINI, Indexador, RepositorioChunksMemoria, carregar_acervo_gemini,
    )

    repo = RepositorioChunksMemoria()
    indexador = Indexador(cliente_llm, repo, max_tokens=MAX_TOKENS_ACERVO_GEMINI)
    indexador.indexar(carregar_acervo_gemini(autorizar=True))
    repo.ativos()  # ChunkIndexado com embedding e metadados para citação

Veja ``docs/ia/rag.md``.
"""

from seplag_ia.ia.rag.chunking import VERSAO_CHUNKER, Chunk, DocumentoAcervo, chunk_estrutural
from seplag_ia.ia.rag.fonte_gemini import MAX_TOKENS_ACERVO_GEMINI, carregar_acervo_gemini, documentos_do_lote
from seplag_ia.ia.rag.indexador import (
    CacheEmbeddingsMemoria,
    ChunkIndexado,
    Indexador,
    RepositorioChunksMemoria,
    ResumoIndexacao,
)

__all__ = [
    "MAX_TOKENS_ACERVO_GEMINI",
    "VERSAO_CHUNKER",
    "CacheEmbeddingsMemoria",
    "Chunk",
    "ChunkIndexado",
    "DocumentoAcervo",
    "Indexador",
    "RepositorioChunksMemoria",
    "ResumoIndexacao",
    "carregar_acervo_gemini",
    "chunk_estrutural",
    "documentos_do_lote",
]
