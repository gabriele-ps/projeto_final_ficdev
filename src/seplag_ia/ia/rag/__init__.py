"""RAG do acervo (RF05): chunking estrutural, indexação com cache, busca híbrida e resposta citada.

Uso (MVP em memória, com os lotes do Gemini)::

    from seplag_ia.ia.rag import (
        MAX_TOKENS_ACERVO_GEMINI, Indexador, RepositorioChunksMemoria, carregar_acervo_gemini,
    )

    repo = RepositorioChunksMemoria()
    indexador = Indexador(cliente_llm, repo, max_tokens=MAX_TOKENS_ACERVO_GEMINI)
    indexador.indexar(carregar_acervo_gemini(autorizar=True))
    buscador = BuscadorMemoria(repo, cliente_llm)
    resposta = responder_com_acervo(pergunta, buscador=buscador, cliente=cliente_llm)
    resposta.texto, resposta.citacoes  # ou "não encontrei" + oferecer_solicitacao

Veja ``docs/ia/rag.md``.
"""

from seplag_ia.ia.rag.busca import BuscadorMemoria, Encontrado, ResultadoBusca
from seplag_ia.ia.rag.chunking import VERSAO_CHUNKER, Chunk, DocumentoAcervo, chunk_estrutural
from seplag_ia.ia.rag.compartilhado import AcervoCompartilhado
from seplag_ia.ia.rag.fonte_gemini import MAX_TOKENS_ACERVO_GEMINI, carregar_acervo_gemini, documentos_do_lote
from seplag_ia.ia.rag.indexador import (
    CacheEmbeddingsMemoria,
    ChunkIndexado,
    Indexador,
    RepositorioChunksMemoria,
    ResumoIndexacao,
)
from seplag_ia.ia.rag.resposta import MENSAGEM_NAO_ENCONTREI, CitacaoRag, RespostaRag, responder_com_acervo

__all__ = [
    "MAX_TOKENS_ACERVO_GEMINI",
    "MENSAGEM_NAO_ENCONTREI",
    "VERSAO_CHUNKER",
    "AcervoCompartilhado",
    "BuscadorMemoria",
    "CacheEmbeddingsMemoria",
    "Chunk",
    "ChunkIndexado",
    "CitacaoRag",
    "DocumentoAcervo",
    "Encontrado",
    "Indexador",
    "RepositorioChunksMemoria",
    "RespostaRag",
    "ResultadoBusca",
    "ResumoIndexacao",
    "carregar_acervo_gemini",
    "chunk_estrutural",
    "documentos_do_lote",
    "responder_com_acervo",
]
