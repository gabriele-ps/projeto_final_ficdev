"""Índice do acervo compartilhado pelo chat e pelo Workflow da API (#217; RF05).

O índice do MVP fica em memória. Se cada consumidor montasse o seu, a API pagaria os embeddings do
acervo duas vezes. :class:`AcervoCompartilhado` indexa **uma vez**, na primeira consulta, e entrega
um :class:`BuscadorMemoria` sobre o mesmo repositório a cada cliente LLM.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence

from seplag_ia.ia.llm.registro import fora_da_execucao
from seplag_ia.ia.llm.tipos import ClienteLLM
from seplag_ia.ia.rag.busca import BuscadorMemoria
from seplag_ia.ia.rag.chunking import DocumentoAcervo
from seplag_ia.ia.rag.fonte_gemini import MAX_TOKENS_ACERVO_GEMINI, carregar_acervo_gemini
from seplag_ia.ia.rag.indexador import CacheEmbeddingsMemoria, Indexador, RepositorioChunksMemoria


def _acervo_do_mvp() -> list[DocumentoAcervo]:
    return carregar_acervo_gemini(autorizar=True)


class AcervoCompartilhado:
    """Acervo indexado uma vez por processo, sob demanda e seguro entre threads.

    Args:
        carregar: documentos a indexar (padrão: lotes do Gemini, todos autorizados no MVP).
    """

    def __init__(self, carregar: Callable[[], Sequence[DocumentoAcervo]] = _acervo_do_mvp) -> None:
        self._carregar = carregar
        self._trava = threading.Lock()
        self._cache = CacheEmbeddingsMemoria()  # o que já foi pago sobrevive a uma falha no meio
        self._repositorio: RepositorioChunksMemoria | None = None

    def buscador(self, cliente: ClienteLLM) -> BuscadorMemoria:
        """Buscador sobre o índice; a primeira chamada indexa o acervo com ``cliente``.

        Uma falha na indexação não fica guardada: a próxima chamada tenta de novo, e só
        pede os embeddings que faltaram. A indexação fica avulsa na auditoria: serve a todos, e o
        custo dela não é do pedido que chegou primeiro (#218).

        Raises:
            ErroLLM: os embeddings do acervo falharam.
            OSError, ValueError: acervo ausente ou ilegível.
        """
        if self._repositorio is None:
            with self._trava:
                if self._repositorio is None:
                    repositorio = RepositorioChunksMemoria()
                    indexador = Indexador(
                        cliente, repositorio, cache=self._cache, max_tokens=MAX_TOKENS_ACERVO_GEMINI
                    )
                    with fora_da_execucao():
                        indexador.indexar(self._carregar())
                    self._repositorio = repositorio
        return BuscadorMemoria(self._repositorio, cliente)
