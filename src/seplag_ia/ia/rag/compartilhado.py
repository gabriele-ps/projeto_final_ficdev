"""Índice do acervo compartilhado pelo chat e pelo Workflow da API (#217, #282; RF05).

Com banco (:class:`~seplag_ia.core.banco.Banco`), o índice fica no Postgres (``rag.chunk``, #282):
a primeira consulta do processo confere o índice e grava só o que mudou (reindexar com a mesma
chave não grava nada nem paga embedding; o que já foi pago fica em ``rag.embedding_cache``). A
busca lê ``rag.chunk_ativo``, que só deixa passar o documento que o curador autorizou, na versão
que ele leu, e esconde o revogado (RN07). Os documentos entram **não autorizados**: quem decide é
``silver.documento.autorizado``, na hora de cada pergunta.

Sem banco (testes e modo local sem ``DATABASE_URL``), o índice é montado em memória a cada processo
com os documentos do Gemini tratados como autorizados.

Nos dois casos :class:`AcervoCompartilhado` indexa **uma vez** por processo, na primeira consulta, e
entrega um buscador a cada cliente LLM, para a API não pagar os embeddings duas vezes.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence

from seplag_ia.core.banco import Banco
from seplag_ia.ia.llm.registro import fora_da_execucao
from seplag_ia.ia.llm.tipos import ClienteLLM
from seplag_ia.ia.rag.busca import Buscador, BuscadorMemoria
from seplag_ia.ia.rag.chunking import DocumentoAcervo
from seplag_ia.ia.rag.fonte_gemini import MAX_TOKENS_ACERVO_GEMINI, carregar_acervo_gemini
from seplag_ia.ia.rag.indexador import CacheEmbeddingsMemoria, Indexador, RepositorioChunksMemoria
from seplag_ia.ia.rag.postgres import BuscadorPostgres, CacheEmbeddingsPostgres, RepositorioChunksPostgres

log = logging.getLogger("seplag_ia.ia.rag.compartilhado")


def _acervo_do_mvp() -> list[DocumentoAcervo]:
    return carregar_acervo_gemini(autorizar=True)


def _acervo_para_o_banco() -> list[DocumentoAcervo]:
    return carregar_acervo_gemini(autorizar=False)


class AcervoCompartilhado:
    """Acervo indexado uma vez por processo, sob demanda e seguro entre threads.

    Args:
        carregar: documentos a indexar (padrão: lotes do Gemini; autorizados só no modo sem banco).
        banco: com ele, índice e busca no Postgres; sem ele, em memória.
    """

    def __init__(
        self,
        carregar: Callable[[], Sequence[DocumentoAcervo]] | None = None,
        *,
        banco: Banco | None = None,
    ) -> None:
        self._banco = banco
        self._carregar = carregar or (_acervo_do_mvp if banco is None else _acervo_para_o_banco)
        self._trava = threading.Lock()
        # O que já foi pago sobrevive a uma falha no meio (no banco, sobrevive também ao reinício).
        self._cache = CacheEmbeddingsMemoria() if banco is None else CacheEmbeddingsPostgres(banco)
        self._repositorio: RepositorioChunksMemoria | None = None
        self._pronto = False

    @property
    def no_banco(self) -> bool:
        """Se o índice e a busca estão no Postgres."""
        return self._banco is not None

    def buscador(self, cliente: ClienteLLM) -> Buscador:
        """Buscador sobre o índice; a primeira chamada indexa o acervo com ``cliente``.

        Uma falha na indexação não fica guardada: a próxima chamada tenta de novo, e só
        pede os embeddings que faltaram. A indexação fica avulsa na auditoria: serve a todos, e o
        custo dela não é do pedido que chegou primeiro (#218).

        Raises:
            ErroLLM: os embeddings do acervo falharam.
            OSError, ValueError: acervo ausente ou ilegível.
            ServicoIndisponivel: banco fora do ar (só com ``banco``).
        """
        if not self._pronto:
            with self._trava:
                if not self._pronto:
                    self._indexar(cliente)
                    self._pronto = True
        if self._banco is not None:
            return BuscadorPostgres(self._banco, cliente)
        assert self._repositorio is not None
        return BuscadorMemoria(self._repositorio, cliente)

    def _indexar(self, cliente: ClienteLLM) -> None:
        documentos = self._carregar()
        if self._banco is not None:
            repo_banco = RepositorioChunksPostgres(self._banco)
            documentos = repo_banco.indexaveis(documentos)
            indexador = Indexador(cliente, repo_banco, cache=self._cache, max_tokens=MAX_TOKENS_ACERVO_GEMINI)
        else:
            repo_memoria = RepositorioChunksMemoria()
            indexador = Indexador(
                cliente, repo_memoria, cache=self._cache, max_tokens=MAX_TOKENS_ACERVO_GEMINI
            )
        with fora_da_execucao():
            resumo = indexador.indexar(documentos)
        if self._banco is None:
            self._repositorio = repo_memoria
        log.info(
            "rag_acervo_indexado",
            extra={"dados": {"no_banco": self._banco is not None, **resumo.model_dump()}},
        )
