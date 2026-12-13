"""Leitura de um arquivo de ``multipart/form-data`` só com a biblioteca padrão.

O ``python-multipart`` (usado pelo ``UploadFile`` do FastAPI) não está nas dependências de
produção (ADR-001: biblioteca nova exige ADR). O upload aceita um único arquivo de até 4 MB, e o
corpo inteiro cabe na memória (a Vercel recusa acima de 4,5 MB). Por isso basta um leitor
pequeno e estrito (RFC 7578):

* o corpo é lido com teto (:func:`ler_corpo_limitado`); passou do teto → 413 sem ler o resto;
* o separador é ``CRLF--boundary``; cada parte tem cabeçalhos, uma linha em branco e o conteúdo;
* os cabeçalhos da parte são lidos com :mod:`email.parser` (aspas e ``filename*`` da RFC 2231).

O nome do arquivo volta como veio; quem chama saneia (``dominio.anexos.sanear_nome``).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from email.message import Message
from email.parser import HeaderParser
from typing import Final

from seplag_ia.core.erros import ArquivoGrandeDemais, DadosInvalidos, RequisicaoInvalida
from seplag_ia.dominio.anexos import LIMITE_BYTES, MSG_GRANDE_DEMAIS

FOLGA_MULTIPART: Final = 64 * 1024
"""Bytes além do arquivo aceitos no corpo (cabeçalhos das partes e separadores)."""

TETO_CORPO: Final = LIMITE_BYTES + FOLGA_MULTIPART

MSG_MULTIPART: Final = "Envie o arquivo como multipart/form-data, no campo arquivo."


async def ler_corpo_limitado(
    partes: AsyncIterator[bytes], tamanho_declarado: str | None, teto: int = TETO_CORPO
) -> bytes:
    """Lê o corpo da requisição sem passar de ``teto`` bytes.

    Raises:
        ArquivoGrandeDemais: ``Content-Length`` ou o corpo lido passam do teto (413).
    """
    declarado = (tamanho_declarado or "").strip()
    if declarado.isascii() and declarado.isdecimal() and int(declarado) > teto:
        raise ArquivoGrandeDemais(MSG_GRANDE_DEMAIS)
    corpo = bytearray()
    async for pedaco in partes:
        corpo += pedaco
        if len(corpo) > teto:
            raise ArquivoGrandeDemais(MSG_GRANDE_DEMAIS)
    return bytes(corpo)


def _boundary(content_type: str | None) -> bytes:
    cabecalho = Message()
    cabecalho["content-type"] = content_type or ""
    boundary = cabecalho.get_param("boundary")
    if cabecalho.get_content_type() != "multipart/form-data" or not isinstance(boundary, str):
        raise RequisicaoInvalida(MSG_MULTIPART)
    if not 1 <= len(boundary) <= 70:
        raise RequisicaoInvalida(MSG_MULTIPART)
    try:
        return boundary.encode("ascii")
    except UnicodeEncodeError:
        raise RequisicaoInvalida(MSG_MULTIPART) from None


def extrair_arquivo(corpo: bytes, content_type: str | None, campo: str = "arquivo") -> tuple[str, bytes]:
    """Devolve ``(nome original, conteúdo)`` da parte ``campo`` de um corpo multipart.

    Raises:
        RequisicaoInvalida: não é ``multipart/form-data``, o corpo está malformado ou a parte
            ``campo`` aparece mais de uma vez (400).
        DadosInvalidos: não há a parte ``campo`` (422, ``erros`` com ``campo``).
    """
    delimitador = b"\r\n--" + _boundary(content_type)
    blocos = (b"\r\n" + corpo).split(delimitador)
    if len(blocos) < 3 or not blocos[-1].startswith(b"--"):
        raise RequisicaoInvalida(MSG_MULTIPART)
    encontrado: tuple[str, bytes] | None = None
    for bloco in blocos[1:-1]:
        cabecalhos_brutos, separador, conteudo = bloco.partition(b"\r\n\r\n")
        if not separador or not cabecalhos_brutos.startswith(b"\r\n"):
            raise RequisicaoInvalida(MSG_MULTIPART)
        cabecalhos = HeaderParser().parsestr(cabecalhos_brutos[2:].decode("utf-8", errors="replace") + "\n\n")
        if cabecalhos.get_content_disposition() != "form-data":
            raise RequisicaoInvalida(MSG_MULTIPART)
        if cabecalhos.get_param("name", header="content-disposition") == campo:
            if encontrado is not None:  # dois arquivos: não escolhe um em silêncio
                raise RequisicaoInvalida(MSG_MULTIPART)
            encontrado = (cabecalhos.get_filename() or "", conteudo)
    if encontrado is not None:
        return encontrado
    raise DadosInvalidos(
        "Confira os campos destacados.", erros=[{"campo": campo, "mensagem": "Campo obrigatório."}]
    )
