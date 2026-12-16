"""Índice do RAG no Postgres: ``rag.chunk``, ``rag.embedding_cache`` e ``rag.chunk_ativo`` (RF05, #282).

* :class:`RepositorioChunksPostgres` grava os trechos em ``rag.chunk``, presos à versão **ativa** do
  arquivo do documento (``silver.documento_versao``). A chave de idempotência é
  ``(sha256 do documento, versão do chunker, modelo)`` mais o ``versao_id``: com a mesma chave,
  reindexar não grava nada nem chama o LLM; com outra, os trechos antigos ficam ``ativo = false``
  (o histórico) e os novos entram. O papel ``seplag_app`` só lê, insere e muda ``ativo``.
* Autorizado, revogado e vigente **não** são gravados no trecho: a view ``rag.chunk_ativo`` os lê
  de ``silver.documento`` na hora. A curadoria (autorizar, desautorizar, revogar) vale na próxima
  pergunta, sem reindexar. Por isso ``atualizar_situacao`` não faz nada aqui.
* Documento que não está em ``silver.documento`` ou não tem versão ativa fica de fora
  (:meth:`RepositorioChunksPostgres.indexaveis`), com log, sem derrubar a indexação.
* :class:`CacheEmbeddingsPostgres` guarda os vetores por ``(sha256 do trecho, modelo)``: só texto
  do acervo, nunca a pergunta do usuário.
* :class:`BuscadorPostgres` faz as duas listas da busca híbrida em SQL (vetor com ``<=>`` no índice
  HNSW; texto com ``websearch_to_tsquery('portuguese', unaccent(...))`` no ``tsv``), sempre com
  ``autorizado`` no ``WHERE`` (fonte sem autorização nunca chega ao prompt), e usa a mesma fusão
  RRF e a mesma política de "não encontrei" de :mod:`seplag_ia.ia.rag.busca`.

Cada operação é uma transação curta (:class:`~seplag_ia.core.banco.Banco`).
"""

from __future__ import annotations

import json
import logging
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from seplag_ia.core.banco import Banco
from seplag_ia.ia.llm.tipos import ClienteLLM
from seplag_ia.ia.rag.busca import (
    LIMIAR_COBERTURA_PADRAO,
    LIMIAR_SIMILARIDADE_MINIMA_PADRAO,
    LIMIAR_SIMILARIDADE_PADRAO,
    MIN_TERMOS_COBERTOS_PADRAO,
    PALAVRAS_VAZIAS,
    ResultadoBusca,
    cobertura,
    fundir_rrf,
    termos,
)
from seplag_ia.ia.rag.chunking import Chunk, DocumentoAcervo
from seplag_ia.ia.rag.indexador import ChaveIndexacao, ChunkIndexado

log = logging.getLogger("seplag_ia.ia.rag.postgres")

_ESTADO = (
    "SELECT d.id AS documento_id, v.id AS versao_ativa, c.versao_id, c.sha256_documento, c.versao_chunker,"
    " c.modelo_embedding"
    " FROM silver.documento d"
    " LEFT JOIN silver.documento_versao v ON v.documento_id = d.id AND v.ativa"
    " LEFT JOIN LATERAL (SELECT versao_id, sha256_documento, versao_chunker, modelo_embedding FROM rag.chunk"
    "  WHERE documento_id = d.id AND ativo LIMIT 1) c ON true"
)
_VERSAO_ATIVA = "SELECT id FROM silver.documento_versao WHERE documento_id = %s AND ativa"
_DESATIVAR = "UPDATE rag.chunk SET ativo = false WHERE documento_id = %s AND ativo"
_INSERIR = (
    "INSERT INTO rag.chunk (chunk_id, documento_id, versao_id, ordem, secao, texto, tokens_estimados, sha256,"
    " sha256_documento, versao_chunker, modelo_embedding, embedding)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::public.vector)"
)
_COLUNAS = (
    "chunk_id, documento_id, ordem, secao, texto, tokens_estimados, sha256, sha256_documento, versao_chunker,"
    " modelo_embedding, titulo, url, data_acesso, servicos, vigente, revogado, autorizado"
)
# Montadas só com as constantes acima; os valores vão sempre como parâmetro.
_ATIVOS = f"SELECT {_COLUNAS}, embedding::text AS embedding FROM rag.chunk_ativo ORDER BY documento_id, ordem"  # noqa: S608
_FILTRO = (
    "autorizado AND (%(revogados)s OR NOT revogado) AND modelo_embedding = %(modelo)s"
    " AND (cardinality(%(servicos)s::text[]) = 0 OR servicos && %(servicos)s::text[])"
)
_POR_VETOR = (
    f"SELECT {_COLUNAS}, 1 - (embedding <=> %(vetor)s::public.vector) AS similaridade"  # noqa: S608
    f" FROM rag.chunk_ativo WHERE {_FILTRO}"
    " ORDER BY embedding <=> %(vetor)s::public.vector, chunk_id LIMIT %(limite)s"
)
_POR_TEXTO = (
    f"SELECT {_COLUNAS}, 1 - (embedding <=> %(vetor)s::public.vector) AS similaridade,"  # noqa: S608
    " ts_rank(tsv, q) AS pontos"
    " FROM rag.chunk_ativo, websearch_to_tsquery('portuguese', public.unaccent(%(consulta)s)) q"
    f" WHERE tsv @@ q AND {_FILTRO}"
    " ORDER BY pontos DESC, chunk_id LIMIT %(limite)s"
)
_CACHE_DO_MODELO = "SELECT sha256, embedding::text AS embedding FROM rag.embedding_cache WHERE modelo = %s"
_GUARDAR_CACHE = (
    "INSERT INTO rag.embedding_cache (sha256, modelo, embedding) VALUES (%s, %s, %s::public.vector)"
    " ON CONFLICT DO NOTHING"
)


def vetor_sql(vetor: Sequence[float]) -> str:
    """Vetor no formato de texto do pgvector (``[0.1,0.2,...]``)."""
    return "[" + ",".join(repr(float(x)) for x in vetor) + "]"


def _vetor_python(texto: str) -> tuple[float, ...]:
    return tuple(float(x) for x in json.loads(texto))


def consulta_textual(pergunta: str) -> str:
    """Pergunta como ``websearch_to_tsquery`` com ``or`` entre as palavras (aceita parte delas).

    Sem o ``or``, o Postgres exige **todas** as palavras e a pergunta em linguagem do dia a dia
    quase nunca casa. Ficam só palavras de 3+ letras fora das palavras vazias; aspas, ``-`` e
    outros operadores da pergunta somem (o usuário não controla a consulta). Vazia se nada sobrar.
    """
    palavras = []
    for palavra in re.findall(r"\w+", pergunta):
        normal = unicodedata.normalize("NFKD", palavra).encode("ascii", "ignore").decode("ascii").lower()
        if len(normal) >= 3 and normal not in PALAVRAS_VAZIAS and normal != "or" and palavra not in palavras:
            palavras.append(palavra)
    return " or ".join(palavras)


def chunk_da_linha(linha: dict[str, Any]) -> ChunkIndexado:
    """:class:`ChunkIndexado` a partir de uma linha de ``rag.chunk_ativo`` (sem vetor se não veio)."""
    vetor = linha.get("embedding")
    return ChunkIndexado(
        chunk=Chunk(
            chunk_id=linha["chunk_id"],
            documento_id=linha["documento_id"],
            ordem=linha["ordem"],
            secao=linha["secao"],
            texto=linha["texto"],
            tokens_estimados=linha["tokens_estimados"],
            sha256=linha["sha256"],
        ),
        embedding=_vetor_python(vetor) if vetor else (),
        modelo_embedding=linha["modelo_embedding"],
        versao_chunker=linha["versao_chunker"],
        sha256_documento=linha["sha256_documento"],
        titulo=linha["titulo"],
        url=linha["url"] or "",
        data_acesso=linha["data_acesso"].isoformat() if linha["data_acesso"] else "",
        servicos=tuple(linha["servicos"] or ()),
        vigente=linha["vigente"],
        revogado=linha["revogado"],
        autorizado=bool(linha["autorizado"]),
    )


@dataclass
class _EstadoDocumento:
    versao_ativa: UUID | None
    versao_indexada: UUID | None = None
    chave: tuple[str, str, str] | None = None


class RepositorioChunksPostgres:
    """Implementa :class:`~seplag_ia.ia.rag.indexador.RepositorioChunks` em ``rag.chunk``.

    O estado (versão ativa e chave indexada de cada documento) é lido numa consulta só, na primeira
    vez que é preciso, para a reindexação sem mudança custar uma ida ao banco e não uma por documento.
    """

    situacao_ao_vivo = True

    def __init__(self, banco: Banco) -> None:
        self._banco = banco
        self._estado: dict[str, _EstadoDocumento] | None = None

    def _carregar(self) -> dict[str, _EstadoDocumento]:
        if self._estado is None:
            with self._banco.transacao() as conn:
                linhas = conn.execute(_ESTADO).fetchall()
            self._estado = {
                linha["documento_id"]: _EstadoDocumento(
                    versao_ativa=linha["versao_ativa"],
                    versao_indexada=linha["versao_id"],
                    chave=(linha["sha256_documento"], linha["versao_chunker"], linha["modelo_embedding"])
                    if linha["versao_id"]
                    else None,
                )
                for linha in linhas
            }
        return self._estado

    def indexaveis(self, documentos: Sequence[DocumentoAcervo]) -> list[DocumentoAcervo]:
        """Só os documentos que existem em ``silver.documento`` e têm versão ativa (os outros vão ao log).

        A autorização **não** é conferida aqui: o trecho de documento não autorizado é gravado, mas a
        busca não o vê até o curador liberar (``rag.chunk_ativo.autorizado``).
        """
        estado = self._carregar()
        aceitos = []
        for doc in documentos:
            atual = estado.get(doc.documento_id)
            motivo = (
                "fora_do_banco"
                if atual is None
                else "sem_versao_ativa"
                if atual.versao_ativa is None
                else None
            )
            if motivo:
                log.warning(
                    "rag_documento_ignorado",
                    extra={"dados": {"documento_id": doc.documento_id, "motivo": motivo}},
                )
                continue
            aceitos.append(doc)
        return aceitos

    def chave_ativa(self, documento_id: str) -> ChaveIndexacao | None:
        """Chave indexada, ou ``None`` se não há trecho ativo ou ele é de uma versão que já não é a ativa.

        Os três últimos itens (situação) vão sempre ``False``: no banco eles são lidos ao vivo e não
        entram na comparação (``situacao_ao_vivo``).
        """
        atual = self._carregar().get(documento_id)
        if atual is None or atual.chave is None or atual.versao_indexada != atual.versao_ativa:
            return None
        return (*atual.chave, False, False, False)

    def substituir(self, documento_id: str, chave: ChaveIndexacao, chunks: Sequence[ChunkIndexado]) -> int:
        """Desativa os trechos ativos do documento e grava ``chunks`` na versão ativa, numa transação.

        Sem versão ativa (ou documento fora do banco), não grava nada, registra no log e devolve 0.
        """
        with self._banco.transacao() as conn:
            linha = conn.execute(_VERSAO_ATIVA, (documento_id,)).fetchone()
            if linha is None:
                log.warning(
                    "rag_documento_ignorado",
                    extra={"dados": {"documento_id": documento_id, "motivo": "sem_versao_ativa"}},
                )
                return 0
            versao = linha["id"]
            inativados = conn.execute(_DESATIVAR, (documento_id,)).rowcount
            with conn.cursor() as cur:
                cur.executemany(
                    _INSERIR,
                    [
                        (
                            c.chunk.chunk_id,
                            documento_id,
                            versao,
                            c.chunk.ordem,
                            c.chunk.secao,
                            c.chunk.texto,
                            c.chunk.tokens_estimados,
                            c.chunk.sha256,
                            c.sha256_documento,
                            c.versao_chunker,
                            c.modelo_embedding,
                            vetor_sql(c.embedding),
                        )
                        for c in chunks
                    ],
                )
        self._carregar()[documento_id] = _EstadoDocumento(versao, versao, (chave[0], chave[1], chave[2]))
        return max(inativados, 0)

    def atualizar_situacao(
        self, documento_id: str, chave: ChaveIndexacao, *, autorizado: bool, revogado: bool, vigente: bool
    ) -> int:
        """Não faz nada: a view ``rag.chunk_ativo`` lê a situação da curadoria na hora (devolve 0)."""
        return 0

    def ativos(self) -> list[ChunkIndexado]:
        """Todos os trechos ativos (também os não autorizados, marcados), com o vetor."""
        with self._banco.transacao() as conn:
            return [chunk_da_linha(linha) for linha in conn.execute(_ATIVOS).fetchall()]


class CacheEmbeddingsPostgres:
    """Implementa :class:`~seplag_ia.ia.rag.indexador.CacheEmbeddings` em ``rag.embedding_cache``.

    Os vetores de um modelo são lidos de uma vez no primeiro ``obter`` daquele modelo.
    """

    def __init__(self, banco: Banco) -> None:
        self._banco = banco
        self._dados: dict[str, dict[str, tuple[float, ...]]] = {}

    def _do_modelo(self, modelo: str) -> dict[str, tuple[float, ...]]:
        if modelo not in self._dados:
            with self._banco.transacao() as conn:
                linhas = conn.execute(_CACHE_DO_MODELO, (modelo,)).fetchall()
            self._dados[modelo] = {linha["sha256"]: _vetor_python(linha["embedding"]) for linha in linhas}
        return self._dados[modelo]

    def obter(self, sha256: str, modelo: str) -> tuple[float, ...] | None:
        return self._do_modelo(modelo).get(sha256)

    def guardar(self, sha256: str, modelo: str, vetor: tuple[float, ...]) -> None:
        with self._banco.transacao() as conn:
            conn.execute(_GUARDAR_CACHE, (sha256, modelo, vetor_sql(vetor)))
        self._do_modelo(modelo)[sha256] = vetor


class BuscadorPostgres:
    """Busca híbrida em ``rag.chunk_ativo`` (implementa :class:`~seplag_ia.ia.rag.busca.Buscador`).

    Args:
        banco: onde está o índice.
        cliente: gera o embedding da pergunta (a pergunta vai como ``str`` e é mascarada no envio).
        modelo_embedding: precisa ser o mesmo do indexador (trechos de outro modelo são ignorados).
        limiar_similaridade / limiar_similaridade_minima / limiar_cobertura / min_termos_cobertos:
            política de "não encontrei" (a mesma da memória: :func:`~seplag_ia.ia.rag.busca.tem_evidencia`).
    """

    def __init__(
        self,
        banco: Banco,
        cliente: ClienteLLM,
        *,
        modelo_embedding: str = "text-embedding-3-small",
        limiar_similaridade: float = LIMIAR_SIMILARIDADE_PADRAO,
        limiar_cobertura: float = LIMIAR_COBERTURA_PADRAO,
        limiar_similaridade_minima: float = LIMIAR_SIMILARIDADE_MINIMA_PADRAO,
        min_termos_cobertos: int = MIN_TERMOS_COBERTOS_PADRAO,
    ) -> None:
        self._banco = banco
        self._cliente = cliente
        self._modelo = modelo_embedding
        self._limiar_sim = limiar_similaridade
        self._limiar_cob = limiar_cobertura
        self._limiar_sim_min = limiar_similaridade_minima
        self._min_termos = min_termos_cobertos

    @property
    def limiar_similaridade(self) -> float:
        """Limiar de similaridade em uso (vai na saída de T1)."""
        return self._limiar_sim

    def buscar(
        self,
        pergunta: str,
        *,
        servicos: Sequence[str] = (),
        incluir_revogados: bool = False,
        k: int = 5,
        candidatos: int = 20,
    ) -> ResultadoBusca:
        """Até ``k`` trechos autorizados para ``pergunta`` (vazio e ``encontrado=False`` sem evidência).

        Erros: :class:`~seplag_ia.ia.llm.tipos.ErroLLM` se o embedding da pergunta falhar;
        :class:`~seplag_ia.core.erros.ServicoIndisponivel` se o banco estiver fora.
        """
        if not pergunta.strip():
            return ResultadoBusca(encontrados=[], encontrado=False)
        vetor = self._cliente.embeddings([pergunta], modelo=self._modelo).vetores[0]
        parametros = {
            "vetor": vetor_sql(vetor),
            "modelo": self._modelo,
            "revogados": incluir_revogados,
            "servicos": list(servicos),
            "limite": candidatos,
            "consulta": consulta_textual(pergunta),
        }
        with self._banco.transacao() as conn:
            # Sem isto o HNSW olha só os vizinhos mais próximos e o filtro pode esvaziar a lista.
            conn.execute("SET LOCAL hnsw.iterative_scan = strict_order")
            linhas_vetor = conn.execute(_POR_VETOR, parametros).fetchall()
            linhas_texto = conn.execute(_POR_TEXTO, parametros).fetchall() if parametros["consulta"] else []
        termos_pergunta = set(termos(pergunta))
        similaridades = {
            linha["chunk_id"]: float(linha["similaridade"]) for linha in [*linhas_vetor, *linhas_texto]
        }
        por_vetor = [chunk_da_linha(linha) for linha in linhas_vetor]
        por_texto = [chunk_da_linha(linha) for linha in linhas_texto]
        coberturas = {
            c.chunk.chunk_id: cobertura(termos_pergunta, c.chunk.texto) for c in [*por_vetor, *por_texto]
        }
        return fundir_rrf(
            por_vetor,
            por_texto,
            similaridades,
            coberturas,
            k=k,
            limiar_similaridade=self._limiar_sim,
            limiar_cobertura=self._limiar_cob,
            n_termos=len(termos_pergunta),
            limiar_similaridade_minima=self._limiar_sim_min,
            min_termos_cobertos=self._min_termos,
        )
