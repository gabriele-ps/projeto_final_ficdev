"""Validação de anexos (RF02, RNF-SEG-07): tamanho, tipo pelo conteúdo e nome saneado.

Regras (contrato, ``anexos_enviar`` e ``TipoArquivo``):

* tamanho de 1 a :data:`LIMITE_BYTES` (4 194 304 bytes). Acima → 413 ``muito-grande``;
  arquivo vazio → 422 ``tipo-arquivo-nao-permitido``;
* o tipo é decidido pelos *magic bytes* (ou, em CSV e JSON, por um teste de integridade do
  texto) e precisa bater com a extensão do nome. Tipo fora da lista, extensão trocada ou
  conteúdo falso com extensão certa → 422 ``tipo-arquivo-nao-permitido``;
* o nome é saneado: sem caminho, sem caracteres de controle, só ASCII seguro, até
  :data:`TAMANHO_MAXIMO_NOME` caracteres, com a extensão em minúsculas.

Nada aqui executa ou descompacta o arquivo. No DOCX e no XLSX só a lista de nomes do ZIP é lida
(o diretório central), sem extrair conteúdo, o que evita *zip bomb*.
"""

from __future__ import annotations

import io
import json
import re
import unicodedata
import zipfile
from collections.abc import Callable
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from seplag_ia.core.erros import ArquivoGrandeDemais, TipoArquivoNaoPermitido

LIMITE_BYTES: Final = 4 * 1024 * 1024
"""4 MB (4 194 304 bytes): limite do contrato; a Vercel recusa corpos acima de 4,5 MB."""

TAMANHO_MAXIMO_NOME: Final = 120

MSG_GRANDE_DEMAIS: Final = "O arquivo passa de 4 MB. Envie um arquivo menor."
MSG_TIPO_NAO_PERMITIDO: Final = (
    "Tipo de arquivo não permitido ou conteúdo diferente da extensão. "
    "Envie PDF, PNG, JPG, DOCX, XLSX, CSV, JSON ou áudio (MP3, WAV, M4A, WEBM, OGG)."
)


class TipoArquivo(StrEnum):
    """Enum ``TipoArquivo`` do contrato (lista permitida do RF02)."""

    PDF = "application/pdf"
    PNG = "image/png"
    JPEG = "image/jpeg"
    DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    CSV = "text/csv"
    JSON = "application/json"
    MP3 = "audio/mpeg"
    WAV = "audio/wav"
    MP4 = "audio/mp4"
    WEBM = "audio/webm"
    OGG = "audio/ogg"


EXTENSOES: Final = MappingProxyType(
    {
        TipoArquivo.PDF: frozenset({".pdf"}),
        TipoArquivo.PNG: frozenset({".png"}),
        TipoArquivo.JPEG: frozenset({".jpg", ".jpeg"}),
        TipoArquivo.DOCX: frozenset({".docx"}),
        TipoArquivo.XLSX: frozenset({".xlsx"}),
        TipoArquivo.CSV: frozenset({".csv"}),
        TipoArquivo.JSON: frozenset({".json"}),
        TipoArquivo.MP3: frozenset({".mp3"}),
        TipoArquivo.WAV: frozenset({".wav"}),
        TipoArquivo.MP4: frozenset({".m4a", ".mp4"}),
        TipoArquivo.WEBM: frozenset({".webm"}),
        TipoArquivo.OGG: frozenset({".ogg", ".oga", ".opus"}),
    }
)
"""Extensões aceitas para cada tipo (o conteúdo precisa bater com uma delas)."""


# ------------------------------------------------------------------ detectores por conteúdo
def _zip_com(conteudo: bytes, marcador: str) -> bool:
    if not conteudo.startswith(b"PK\x03\x04"):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as arquivo:
            nomes = set(arquivo.namelist())
    except (zipfile.BadZipFile, ValueError, OSError):
        return False
    return "[Content_Types].xml" in nomes and marcador in nomes


def _texto(conteudo: bytes) -> str | None:
    """Texto UTF-8 (com ou sem BOM) sem caracteres de controle além de tab e quebras de linha."""
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    if any(unicodedata.category(c) == "Cc" and c not in "\t\r\n" for c in texto):
        return None
    return texto


def _json_valido(conteudo: bytes) -> bool:
    texto = _texto(conteudo)
    if texto is None:
        return False
    try:
        json.loads(texto)
    except (ValueError, RecursionError):  # aninhamento absurdo estoura a pilha: não é anexo válido
        return False
    return True


def _csv_valido(conteudo: bytes) -> bool:
    texto = _texto(conteudo)
    return texto is not None and bool(texto.strip())


def _mp3(conteudo: bytes) -> bool:
    if conteudo.startswith(b"ID3"):
        return True
    # Quadro MPEG sem ID3: 11 bits de sincronismo e camada III.
    return len(conteudo) >= 2 and conteudo[0] == 0xFF and (conteudo[1] & 0xE6) == 0xE2


_DETECTORES: Final[tuple[tuple[TipoArquivo, Callable[[bytes], bool]], ...]] = (
    (TipoArquivo.PDF, lambda c: c.startswith(b"%PDF-")),
    (TipoArquivo.PNG, lambda c: c.startswith(b"\x89PNG\r\n\x1a\n")),
    (TipoArquivo.JPEG, lambda c: c.startswith(b"\xff\xd8\xff")),
    (TipoArquivo.DOCX, lambda c: _zip_com(c, "word/document.xml")),
    (TipoArquivo.XLSX, lambda c: _zip_com(c, "xl/workbook.xml")),
    (TipoArquivo.WAV, lambda c: c[:4] == b"RIFF" and c[8:12] == b"WAVE"),
    (TipoArquivo.MP4, lambda c: c[4:8] == b"ftyp"),
    (TipoArquivo.WEBM, lambda c: c.startswith(b"\x1a\x45\xdf\xa3")),
    (TipoArquivo.OGG, lambda c: c.startswith(b"OggS")),
    (TipoArquivo.MP3, _mp3),
    (TipoArquivo.JSON, _json_valido),
    (TipoArquivo.CSV, _csv_valido),
)


def extensao(nome: str) -> str:
    """Extensão em minúsculas com o ponto (``""`` se não houver; ``.oculto`` não tem extensão)."""
    base = nome.replace("\\", "/").rsplit("/", 1)[-1]
    raiz, ponto, ext = base.rpartition(".")
    return "." + ext.lower() if ponto and raiz and ext else ""


def detectar_tipo(conteudo: bytes, nome: str) -> TipoArquivo:
    """Tipo do arquivo pelo conteúdo, conferido com a extensão de ``nome``.

    Para tipos de texto (CSV, JSON), em que não há *magic bytes*, a extensão escolhe qual teste
    de integridade aplicar; os binários são detectados só pelo conteúdo.

    Raises:
        TipoArquivoNaoPermitido: conteúdo fora da lista, ou que não bate com a extensão.
    """
    ext = extensao(nome)
    for tipo, detector in _DETECTORES:
        if tipo in (TipoArquivo.JSON, TipoArquivo.CSV) and ext not in EXTENSOES[tipo]:
            continue
        if detector(conteudo):
            if ext in EXTENSOES[tipo]:
                return tipo
            break
    raise TipoArquivoNaoPermitido(MSG_TIPO_NAO_PERMITIDO)


_PERMITIDOS_NOME = re.compile(r"[^A-Za-z0-9._ -]+")
_REPETIDOS = re.compile(r"[_ ]{2,}")
_EXTENSAO_SEGURA = re.compile(r"\.[a-z0-9]{1,10}")


def _ascii(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def sanear_nome(nome: str) -> str:
    """Nome de arquivo seguro para guardar e devolver (``Anexo.nome_arquivo``).

    Remove o caminho (``/`` e ``\\``), troca acentos pela letra sem acento, troca qualquer
    outro caractere fora de ``[A-Za-z0-9._ -]`` por ``_``, tira pontos e espaços das pontas
    (nada de arquivo oculto nem ``..``) e corta em :data:`TAMANHO_MAXIMO_NOME` caracteres
    preservando a extensão (só letras e dígitos). Nome vazio vira ``arquivo`` + extensão.
    """
    base = nome.replace("\\", "/").rsplit("/", 1)[-1]
    ext = _ascii(extensao(base))
    if not _EXTENSAO_SEGURA.fullmatch(ext):
        ext = ""
    raiz = base[: base.rfind(".")] if extensao(base) else base
    raiz = _REPETIDOS.sub("_", _PERMITIDOS_NOME.sub("_", _ascii(raiz))).strip(" ._-") or "arquivo"
    raiz = raiz[: TAMANHO_MAXIMO_NOME - len(ext)].rstrip(" ._-") or "arquivo"
    return raiz + ext


def validar_arquivo(nome: str, conteudo: bytes) -> tuple[str, TipoArquivo]:
    """Valida o upload e devolve ``(nome saneado, tipo)``.

    Raises:
        ArquivoGrandeDemais: mais de :data:`LIMITE_BYTES` bytes (413).
        TipoArquivoNaoPermitido: vazio, tipo fora da lista ou extensão trocada (422).
    """
    if len(conteudo) > LIMITE_BYTES:
        raise ArquivoGrandeDemais(MSG_GRANDE_DEMAIS)
    if not conteudo:
        raise TipoArquivoNaoPermitido(MSG_TIPO_NAO_PERMITIDO)
    nome_saneado = sanear_nome(nome)
    return nome_saneado, detectar_tipo(conteudo, nome_saneado)
