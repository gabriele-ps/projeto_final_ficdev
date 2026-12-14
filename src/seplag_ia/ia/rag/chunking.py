"""Chunking estrutural do acervo (RF05, issue #52).

Divide o texto nas marcas da estrutura normativa (``Art.``, ``§``, incisos romanos, ``CAPÍTULO``,
``Seção``, ``Parágrafo único``) e agrupa as unidades em chunks de até ``max_tokens`` (estimativa de
~4 caracteres por token), com sobreposição de ~15% quando uma unidade sozinha passa do limite.
Cada chunk guarda a seção (ex.: ``Art. 103, § 2º``) e os metadados do documento, para a citação.

O chunker é determinístico: mesmo texto + mesma ``VERSAO_CHUNKER`` → mesmos chunks e mesmos ``id``.
Mudou a regra de corte, suba ``VERSAO_CHUNKER`` (a reindexação usa a versão na chave de idempotência).
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

VERSAO_CHUNKER = "estrutural@1.0.0"
CARACTERES_POR_TOKEN = 4
MAX_TOKENS_PADRAO = 800
SOBREPOSICAO_PADRAO = 0.15

# Início de unidade estrutural, sempre no começo da linha.
_MARCA = re.compile(
    r"^\s*(?:\[(?P<rotulo>[^\]\n]{1,80})\]\s*"  # rótulo explícito: "[Art. 103, § 2º] ..."
    r"|(?P<marca>(?i:art\.?)\s*\d+[º°o]?(?:-[A-Z])?|§\s*\d+[º°o]?|(?i:par[áa]grafo\s+[úu]nico)|"
    r"(?i:cap[íi]tulo|se[çc][ãa]o)\s+[IVXLC]+|[IVXLC]{1,6}\s*[-–—]))",
    re.MULTILINE,
)


def estimar_tokens(texto: str) -> int:
    """Estimativa barata de tokens (~4 caracteres por token), sem chamar o tokenizador."""
    return math.ceil(len(texto) / CARACTERES_POR_TOKEN)


def sha256_texto(texto: str) -> str:
    """SHA-256 hexadecimal do texto normalizado (quebras de linha ``\\n``, sem espaços nas pontas)."""
    normalizado = texto.replace("\r\n", "\n").strip()
    return hashlib.sha256(normalizado.encode("utf-8")).hexdigest()


class DocumentoAcervo(BaseModel):
    """Documento do acervo pronto para indexar (texto + metadados para citação e filtros)."""

    model_config = ConfigDict(frozen=True)

    documento_id: str
    titulo: str
    url: str
    data_acesso: date
    texto: str
    servicos: tuple[str, ...] = ()
    vigente: bool = True
    revogado: bool = False
    autorizado: bool = False

    @property
    def sha256(self) -> str:
        return sha256_texto(self.texto)


class Chunk(BaseModel):
    """Pedaço indexável de um documento (sem embedding)."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str = Field(description="<documento_id>-c<ordem com 4 dígitos>, ex.: SEP07-DOC-001-c0001")
    documento_id: str
    ordem: int = Field(ge=1)
    secao: str | None = Field(default=None, description="Rótulo estrutural da 1ª unidade, ex.: Art. 103")
    texto: str
    tokens_estimados: int
    sha256: str = Field(description="SHA-256 do texto do chunk (chave do cache de embeddings)")


class _Unidade(BaseModel):
    rotulo: str | None
    texto: str


def _unidades(texto: str) -> list[_Unidade]:
    """Separa o texto nas marcas estruturais; o que vem antes da 1ª marca vira uma unidade sem rótulo."""
    texto = texto.replace("\r\n", "\n")
    inicios = [m for m in _MARCA.finditer(texto)]
    unidades: list[_Unidade] = []
    preambulo = texto[: inicios[0].start()] if inicios else texto
    if preambulo.strip():
        unidades.append(_Unidade(rotulo=None, texto=preambulo.strip()))
    for i, marca in enumerate(inicios):
        fim = inicios[i + 1].start() if i + 1 < len(inicios) else len(texto)
        trecho = texto[marca.start() : fim].strip()
        if not trecho:
            continue
        rotulo = marca.group("rotulo") or marca.group("marca")
        unidades.append(_Unidade(rotulo=" ".join(rotulo.split()).rstrip("-–— "), texto=trecho))
    return unidades


def _fatiar(texto: str, max_chars: int, sobreposicao: float) -> list[str]:
    """Corta uma unidade grande em janelas de ``max_chars`` com sobreposição, preferindo espaços."""
    passo = max(1, int(max_chars * (1 - sobreposicao)))
    partes: list[str] = []
    inicio = 0
    while inicio < len(texto):
        fim = min(len(texto), inicio + max_chars)
        if fim < len(texto):
            espaco = texto.rfind(" ", inicio + passo // 2, fim)
            fim = espaco if espaco > inicio else fim
        partes.append(texto[inicio:fim].strip())
        if fim >= len(texto):
            break
        inicio = max(inicio + 1, fim - (max_chars - passo))
    return [p for p in partes if p]


def chunk_estrutural(
    documento_id: str,
    texto: str,
    *,
    max_tokens: int = MAX_TOKENS_PADRAO,
    sobreposicao: float = SOBREPOSICAO_PADRAO,
) -> list[Chunk]:
    """Chunks estruturais de ``texto``.

    Entrada: id do documento, texto (pode ter marcas ``Art.``, ``§``, incisos, ou rótulos ``[...]``
    no início da linha), limite de tokens por chunk e fração de sobreposição (0 a 0,5).
    Saída: lista ordenada de :class:`Chunk` (vazia se o texto for vazio). Unidades inteiras nunca
    são cortadas se couberem no limite; unidades maiores que o limite são fatiadas com sobreposição.

    Raises:
        ValueError: ``max_tokens < 16`` ou ``sobreposicao`` fora de [0, 0,5].
    """
    if max_tokens < 16:
        raise ValueError("max_tokens deve ser >= 16")
    if not 0 <= sobreposicao <= 0.5:
        raise ValueError("sobreposicao deve estar entre 0 e 0,5")
    max_chars = max_tokens * CARACTERES_POR_TOKEN

    grupos: list[tuple[str | None, list[str]]] = []
    tamanho = 0
    for unidade in _unidades(texto):
        if len(unidade.texto) > max_chars:
            for parte in _fatiar(unidade.texto, max_chars, sobreposicao):
                grupos.append((unidade.rotulo, [parte]))
            tamanho = max_chars  # força o próximo a abrir grupo novo
            continue
        if grupos and tamanho + 1 + len(unidade.texto) <= max_chars:
            grupos[-1][1].append(unidade.texto)
            tamanho += 1 + len(unidade.texto)
        else:
            grupos.append((unidade.rotulo, [unidade.texto]))
            tamanho = len(unidade.texto)

    chunks = []
    for ordem, (rotulo, partes) in enumerate(grupos, start=1):
        corpo = "\n".join(partes)
        chunks.append(
            Chunk(
                chunk_id=f"{documento_id}-c{ordem:04d}",
                documento_id=documento_id,
                ordem=ordem,
                secao=rotulo,
                texto=corpo,
                tokens_estimados=estimar_tokens(corpo),
                sha256=sha256_texto(corpo),
            )
        )
    return chunks
