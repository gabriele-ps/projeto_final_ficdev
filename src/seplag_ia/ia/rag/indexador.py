"""Indexador do acervo com cache de embeddings (RF05, issue #52).

Idempotência: cada documento ativo guarda a chave ``(sha256 do texto, versão do chunker, modelo de
embedding)``. Reindexar com a mesma chave não faz nada; com chave diferente (texto, chunker ou
modelo mudou), os chunks da versão anterior ficam **inativos** e os novos entram ativos, sem
duplicar. Embeddings são reaproveitados do cache por ``(sha256 do chunk, modelo)``, então só texto
novo gera chamada paga.

Os trechos do acervo vão ao ``ClienteLLM`` como :class:`TrechoAcervo` (acervo público: sem
mascaramento, para não apagar telefones e e-mails oficiais).

Persistência: :class:`RepositorioChunksMemoria` serve aos testes e ao modo sem banco;
:class:`~seplag_ia.ia.rag.postgres.RepositorioChunksPostgres` grava em ``rag.chunk`` (HNSW e GIN,
#282). No banco a situação do documento (autorizado, revogado, vigente) não fica no trecho: a view
``rag.chunk_ativo`` a lê da curadoria na hora. Por isso esse repositório declara
``situacao_ao_vivo = True`` e a chave de idempotência dele se resume a texto, chunker e modelo.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from seplag_ia.ia.llm.tipos import ClienteLLM, TrechoAcervo
from seplag_ia.ia.rag.chunking import (
    MAX_TOKENS_PADRAO,
    SOBREPOSICAO_PADRAO,
    VERSAO_CHUNKER,
    Chunk,
    DocumentoAcervo,
    chunk_estrutural,
)

ChaveIndexacao = tuple[str, str, str, bool, bool, bool]
"""(sha256 do documento, versão do chunker, modelo de embedding, autorizado, revogado, vigente).

Os três últimos fazem a curadoria valer na reindexação: revogar ou desautorizar um documento com
o mesmo texto muda a chave (PDF: "impedir o uso de fontes excluídas ou sem autorização").
"""


class ChunkIndexado(BaseModel):
    """Chunk com embedding e metadados do documento (o que vai para ``rag.chunk``)."""

    model_config = ConfigDict(frozen=True)

    chunk: Chunk
    embedding: tuple[float, ...]
    modelo_embedding: str
    versao_chunker: str
    sha256_documento: str
    titulo: str
    url: str
    data_acesso: str
    servicos: tuple[str, ...]
    vigente: bool
    revogado: bool
    autorizado: bool
    ativo: bool = True


class ResumoIndexacao(BaseModel):
    """Resultado de uma rodada de indexação (para log e evidência)."""

    documentos_indexados: int = 0
    documentos_sem_mudanca: int = 0
    documentos_situacao_atualizada: int = 0
    chunks_novos: int = 0
    chunks_inativados: int = 0
    embeddings_calculados: int = 0
    embeddings_do_cache: int = 0


class RepositorioChunks(Protocol):
    """Onde os chunks ficam (memória ou ``rag.chunk``).

    ``situacao_ao_vivo``: ``True`` quando o repositório lê autorizado/revogado/vigente da curadoria
    na hora da busca (Postgres). Aí só os três primeiros itens da chave decidem a reindexação.
    """

    situacao_ao_vivo: bool

    def chave_ativa(self, documento_id: str) -> ChaveIndexacao | None:
        """Chave da versão ativa do documento, ou ``None`` se nunca indexado."""
        ...

    def substituir(self, documento_id: str, chave: ChaveIndexacao, chunks: Sequence[ChunkIndexado]) -> int:
        """Inativa os chunks ativos do documento e grava ``chunks`` como ativos. Devolve quantos inativou."""
        ...

    def atualizar_situacao(
        self, documento_id: str, chave: ChaveIndexacao, *, autorizado: bool, revogado: bool, vigente: bool
    ) -> int:
        """Muda só ``autorizado``/``revogado``/``vigente`` dos chunks ativos (sem novo embedding).

        Grava ``chave`` como a ativa e devolve quantos chunks foram atualizados.
        """
        ...

    def ativos(self) -> list[ChunkIndexado]:
        """Todos os chunks ativos, na ordem (documento, ordem)."""
        ...


class CacheEmbeddings(Protocol):
    """Cache de vetores por ``(sha256 do chunk, modelo)``."""

    def obter(self, sha256: str, modelo: str) -> tuple[float, ...] | None: ...

    def guardar(self, sha256: str, modelo: str, vetor: tuple[float, ...]) -> None: ...


class CacheEmbeddingsMemoria:
    """Cache em memória (dicionário)."""

    def __init__(self) -> None:
        self._dados: dict[tuple[str, str], tuple[float, ...]] = {}

    def obter(self, sha256: str, modelo: str) -> tuple[float, ...] | None:
        return self._dados.get((sha256, modelo))

    def guardar(self, sha256: str, modelo: str, vetor: tuple[float, ...]) -> None:
        self._dados[(sha256, modelo)] = vetor

    def __len__(self) -> int:
        return len(self._dados)


class RepositorioChunksMemoria:
    """Repositório em memória; guarda também as versões inativas (histórico, como no banco)."""

    situacao_ao_vivo = False

    def __init__(self) -> None:
        self._chaves: dict[str, ChaveIndexacao] = {}
        self.todos: list[ChunkIndexado] = []

    def chave_ativa(self, documento_id: str) -> ChaveIndexacao | None:
        return self._chaves.get(documento_id)

    def substituir(self, documento_id: str, chave: ChaveIndexacao, chunks: Sequence[ChunkIndexado]) -> int:
        inativados = 0
        for i, item in enumerate(self.todos):
            if item.ativo and item.chunk.documento_id == documento_id:
                self.todos[i] = item.model_copy(update={"ativo": False})
                inativados += 1
        self.todos.extend(chunks)
        self._chaves[documento_id] = chave
        return inativados

    def atualizar_situacao(
        self, documento_id: str, chave: ChaveIndexacao, *, autorizado: bool, revogado: bool, vigente: bool
    ) -> int:
        atualizados = 0
        situacao = {"autorizado": autorizado, "revogado": revogado, "vigente": vigente}
        for i, item in enumerate(self.todos):
            if item.ativo and item.chunk.documento_id == documento_id:
                self.todos[i] = item.model_copy(update=situacao)
                atualizados += 1
        self._chaves[documento_id] = chave
        return atualizados

    def ativos(self) -> list[ChunkIndexado]:
        return sorted((c for c in self.todos if c.ativo), key=lambda c: (c.chunk.documento_id, c.chunk.ordem))


class Indexador:
    """Indexa documentos: chunking estrutural → embeddings (com cache) → repositório.

    Args:
        cliente: :class:`ClienteLLM` (``ClienteOpenAI`` em produção, ``ClienteFalso`` nos testes).
        repositorio: destino dos chunks.
        cache: cache de embeddings (padrão: em memória).
        modelo_embedding: nome do modelo (entra na chave de idempotência e no cache).
        max_tokens / sobreposicao: parâmetros do chunker.
    """

    def __init__(
        self,
        cliente: ClienteLLM,
        repositorio: RepositorioChunks,
        *,
        cache: CacheEmbeddings | None = None,
        modelo_embedding: str = "text-embedding-3-small",
        max_tokens: int = MAX_TOKENS_PADRAO,
        sobreposicao: float = SOBREPOSICAO_PADRAO,
    ) -> None:
        self._cliente = cliente
        self._repo = repositorio
        self._cache = cache if cache is not None else CacheEmbeddingsMemoria()
        self._modelo = modelo_embedding
        self._max_tokens = max_tokens
        self._sobreposicao = sobreposicao
        self.versao_chunker = f"{VERSAO_CHUNKER}:{max_tokens}:{sobreposicao}"

    def indexar(self, documentos: Sequence[DocumentoAcervo]) -> ResumoIndexacao:
        """Indexa ``documentos``; reexecutar com a mesma entrada não muda nada nem chama o LLM.

        Erros: :class:`~seplag_ia.ia.llm.tipos.ErroLLM` se os embeddings falharem; os documentos
        já gravados antes da falha continuam gravados (cada documento é uma unidade).
        """
        resumo = ResumoIndexacao()
        for doc in documentos:
            chave = (doc.sha256, self.versao_chunker, self._modelo, doc.autorizado, doc.revogado, doc.vigente)
            atual = self._repo.chave_ativa(doc.documento_id)
            ao_vivo = self._repo.situacao_ao_vivo and atual is not None and atual[:3] == chave[:3]
            if atual == chave or ao_vivo:
                resumo.documentos_sem_mudanca += 1
                continue
            if atual is not None and atual[:3] == chave[:3]:
                # Só a curadoria mudou (texto, chunker e modelo iguais): sem chunking nem embedding.
                self._repo.atualizar_situacao(
                    doc.documento_id,
                    chave,
                    autorizado=doc.autorizado,
                    revogado=doc.revogado,
                    vigente=doc.vigente,
                )
                resumo.documentos_situacao_atualizada += 1
                continue
            chunks = chunk_estrutural(
                doc.documento_id, doc.texto, max_tokens=self._max_tokens, sobreposicao=self._sobreposicao
            )
            vetores = self._vetores(chunks, doc, resumo)
            indexados = [self._indexado(c, vetores[c.sha256], doc) for c in chunks]
            resumo.chunks_inativados += self._repo.substituir(doc.documento_id, chave, indexados)
            resumo.chunks_novos += len(indexados)
            resumo.documentos_indexados += 1
        return resumo

    def _vetores(
        self, chunks: Sequence[Chunk], doc: DocumentoAcervo, resumo: ResumoIndexacao
    ) -> dict[str, tuple[float, ...]]:
        vetores: dict[str, tuple[float, ...]] = {}
        faltando: dict[str, Chunk] = {}
        for chunk in chunks:
            if chunk.sha256 in vetores or chunk.sha256 in faltando:
                continue
            em_cache = self._cache.obter(chunk.sha256, self._modelo)
            if em_cache is not None:
                vetores[chunk.sha256] = em_cache
                resumo.embeddings_do_cache += 1
            else:
                faltando[chunk.sha256] = chunk
        if faltando:
            pendentes = list(faltando.values())
            resposta = self._cliente.embeddings(
                [TrechoAcervo(texto=c.texto, fonte=doc.documento_id) for c in pendentes], modelo=self._modelo
            )
            for chunk, vetor in zip(pendentes, resposta.vetores, strict=True):
                tupla = tuple(vetor)
                self._cache.guardar(chunk.sha256, self._modelo, tupla)
                vetores[chunk.sha256] = tupla
            resumo.embeddings_calculados += len(pendentes)
        return vetores

    def _indexado(self, chunk: Chunk, vetor: tuple[float, ...], doc: DocumentoAcervo) -> ChunkIndexado:
        return ChunkIndexado(
            chunk=chunk,
            embedding=vetor,
            modelo_embedding=self._modelo,
            versao_chunker=self.versao_chunker,
            sha256_documento=doc.sha256,
            titulo=doc.titulo,
            url=doc.url,
            data_acesso=doc.data_acesso.isoformat(),
            servicos=doc.servicos,
            vigente=doc.vigente,
            revogado=doc.revogado,
            autorizado=doc.autorizado,
        )
