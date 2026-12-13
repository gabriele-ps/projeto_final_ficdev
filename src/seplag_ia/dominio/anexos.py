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
(o diretório central), sem extrair conteúdo, o que evita *zip bomb*; ZIP com mais de
:data:`MAXIMO_ENTRADAS_ZIP` entradas é recusado antes de montar a lista, e documento com macro
ou controle ActiveX (``vbaProject*.bin``, ``vbaData.xml``, pasta ``activeX/``) também; objeto OLE
embutido (``oleObject*.bin``) é aceito (risco residual na evidência da #28). Áudio MP4 recusa as
*major brands* exclusivas de vídeo/QuickTime e só aceita a extensão ``.m4a``.
CSV fora de UTF-8 recebe uma mensagem própria (:data:`MSG_CSV_UTF8`).

As funções são síncronas e gastam CPU: a API as chama no *threadpool*, fora do *event loop*.
"""

from __future__ import annotations

import io
import json
import re
import struct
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
MAXIMO_ENTRADAS_ZIP: Final = 10_000
MARCAS_AUDIO_MP4: Final = frozenset({b"M4A ", b"M4B ", b"mp42", b"isom", b"dash"})
"""*Major brands* (``ftyp``) aceitas: recusa marcas exclusivas de vídeo/QuickTime (``qt  ``, ``mp41``,
``avc1``...); ``mp42`` e ``isom`` são genéricas (áudio ou vídeo) e aceitas, com a extensão ``.m4a``."""

MSG_GRANDE_DEMAIS: Final = "O arquivo passa de 4 MB. Envie um arquivo menor."
MSG_TIPO_NAO_PERMITIDO: Final = (
    "Tipo de arquivo não permitido ou conteúdo diferente da extensão. "
    "Envie PDF, PNG, JPG, DOCX, XLSX, CSV, JSON ou áudio (MP3, WAV, M4A, WEBM, OGG)."
)
MSG_MACRO: Final = "Documentos com macro não são aceitos. Salve o arquivo sem macros e envie de novo."
MSG_CSV_UTF8: Final = "Salve o CSV como UTF-8 e envie de novo."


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
        TipoArquivo.MP4: frozenset({".m4a"}),
        TipoArquivo.WEBM: frozenset({".webm"}),
        TipoArquivo.OGG: frozenset({".ogg", ".oga", ".opus"}),
    }
)
"""Extensões aceitas para cada tipo (o conteúdo precisa bater com uma delas)."""


# ------------------------------------------------------------------ detectores por conteúdo
_EOCD: Final = b"PK\x05\x06"
_MACRO: Final = re.compile(r"(?:^|/)(?:vbaproject[^/]*\.bin|vbadata\.xml)$|(?:^|/)activex/", re.IGNORECASE)
"""Macro VBA e controles ActiveX (só os nomes do ZIP; nada é descompactado)."""
_CONTROLE: Final = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _entradas_declaradas(conteudo: bytes) -> int | None:
    """Total de entradas do registro EOCD (``None`` se não achar; ZIP64 conta como excesso)."""
    inicio = conteudo.rfind(_EOCD, max(0, len(conteudo) - 65_557))
    if inicio < 0 or len(conteudo) < inicio + 22:
        return None
    (total,) = struct.unpack_from("<H", conteudo, inicio + 10)
    return MAXIMO_ENTRADAS_ZIP + 1 if total == 0xFFFF else total


def _zip_com(conteudo: bytes, marcador: str) -> bool:
    """ZIP do Office com ``marcador``; recusa excesso de entradas e macro.

    Raises:
        TipoArquivoNaoPermitido: com :data:`MSG_MACRO` se houver ``vbaProject*.bin``,
            ``vbaData.xml`` ou entrada em ``activeX/``.
    """
    if not conteudo.startswith(b"PK\x03\x04"):
        return False
    declaradas = _entradas_declaradas(conteudo)
    if declaradas is None or declaradas > MAXIMO_ENTRADAS_ZIP:
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as arquivo:
            nomes = arquivo.namelist()
    except (zipfile.BadZipFile, ValueError, OSError):
        return False
    if len(nomes) > MAXIMO_ENTRADAS_ZIP:
        return False
    conjunto = set(nomes)
    if "[Content_Types].xml" not in conjunto or marcador not in conjunto:
        return False
    if any(_MACRO.search(n) for n in nomes):
        raise TipoArquivoNaoPermitido(MSG_MACRO)
    return True


def _texto(conteudo: bytes) -> str | None:
    """Texto UTF-8 (com ou sem BOM) sem caracteres de controle além de tab e quebras de linha."""
    try:
        texto = conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    return None if _CONTROLE.search(texto) else texto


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
    """CSV em UTF-8 com algum conteúdo.

    Raises:
        TipoArquivoNaoPermitido: com :data:`MSG_CSV_UTF8` se não for UTF-8 (ex.: Latin-1 do Excel).
    """
    try:
        conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise TipoArquivoNaoPermitido(MSG_CSV_UTF8) from None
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
    # Recusa marcas exclusivas de vídeo/QuickTime; mp42/isom são genéricas e aceitas.
    (TipoArquivo.MP4, lambda c: c[4:8] == b"ftyp" and c[8:12] in MARCAS_AUDIO_MP4),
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

    Remove o caminho (``/`` e ``\\``) e os espaços das pontas (``"a.PDF "`` vira ``a.pdf``),
    troca acentos pela letra sem acento, troca qualquer outro caractere fora de
    ``[A-Za-z0-9._ -]`` por ``_``, tira pontos e espaços das pontas (nada de arquivo oculto
    nem ``..``) e corta em :data:`TAMANHO_MAXIMO_NOME` caracteres
    preservando a extensão (só letras e dígitos). Nome vazio vira ``arquivo`` + extensão.
    """
    base = nome.replace("\\", "/").rsplit("/", 1)[-1].strip()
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
