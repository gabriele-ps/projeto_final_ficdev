"""Tipos trocados entre as etapas do pipeline do acervo.

Interfaces das etapas::

    download.baixar(url) -> ArquivoBaixado          # ErroAcervo com etapa "download"
    extracao.extrair(conteudo, mime) -> TextoExtraido  # ErroAcervo com etapa "extracao"
    carga.executar(conn, pasta, ...) -> Resumo      # grava em bronze, silver e quarentena
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Etapa = Literal["validacao", "download", "extracao", "verificacao"]


class ErroAcervo(Exception):
    """Falha de um item do acervo. Vai para a quarentena e não interrompe os demais.

    ``motivo`` é um código estável em snake_case (ex.: ``http_404``, ``sem_texto``);
    ``detalhe`` explica o problema a quem vai corrigir, sem dado pessoal.
    """

    def __init__(self, etapa: Etapa, motivo: str, detalhe: str) -> None:
        super().__init__(f"{etapa}/{motivo}: {detalhe}")
        self.etapa = etapa
        self.motivo = motivo
        self.detalhe = detalhe


@dataclass(frozen=True, slots=True)
class ArquivoBaixado:
    """Arquivo original. ``mime`` é conferido pelo conteúdo, não só pelo cabeçalho HTTP."""

    conteudo: bytes
    mime: str
    sha256: str
    url_final: str


@dataclass(frozen=True, slots=True)
class Pagina:
    """Texto de uma página (a partir de 1). Planilhas usam uma página por aba."""

    numero: int
    texto: str


@dataclass(frozen=True, slots=True)
class TextoExtraido:
    """Páginas em ordem e o extrator usado (ex.: ``pdf-pymupdf@1``)."""

    paginas: tuple[Pagina, ...]
    extrator: str
