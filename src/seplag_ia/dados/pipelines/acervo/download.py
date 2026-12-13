"""Download dos documentos do acervo, a partir de URLs não confiáveis (#42).

Proteção contra SSRF: a cada salto (URL inicial e redirecionamentos) o nome é resolvido uma única
vez, todos os IPs devolvidos precisam ser públicos e a conexão é aberta no IP conferido, mantendo o
nome original em ``Host`` e no TLS. Assim, trocar o DNS depois da conferência não tem efeito.
Risco residual: um ``cliente`` próprio configurado com proxy delega a conexão ao proxy.
"""

from __future__ import annotations

import hashlib
import io
import ipaddress
import json
import re
import socket
import ssl
import struct
import time
import zipfile
import zlib
from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from itertools import count

import httpx

from seplag_ia.dados.pipelines.acervo.modelos import ArquivoBaixado, ErroAcervo

TAMANHO_MAXIMO = 30 * 1024 * 1024
MAX_REDIRECIONAMENTOS = 5
PRAZO_CORPO = 120.0  # segundos por corpo de resposta, para um servidor lento não prender o pipeline
ESPERA_BASE = 1.0
ESPERA_MAXIMA = 60.0
TEMPO_LIMITE = httpx.Timeout(30.0, connect=10.0)

MIME_PDF = "application/pdf"
MIME_HTML = "text/html"
MIME_DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MIME_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MIME_ODT = "application/vnd.oasis.opendocument.text"
MIME_CSV = "text/csv"
MIME_JSON = "application/json"

Resolvedor = Callable[[str], list[str]]

_CABECALHOS = {
    "User-Agent": "coletor-documentos/1.0",
    "Accept": "*/*",
    "Accept-Encoding": "gzip",
    # O pool do httpx reaproveita conexões por IP; fechar evita usar o TLS de um site em outro.
    "Connection": "close",
}
_CODIFICACOES = {"", "identity", "gzip"}
_REDIRECIONA = {301, 302, 303, 307, 308}
_MIMES_CSV = {MIME_CSV, "application/csv", "text/comma-separated-values"}
_EXTENSOES_DE_ARQUIVO = (".pdf", ".docx", ".xlsx", ".odt", ".csv", ".json")
_INICIO_HTML = re.compile(
    rb"(?:\xef\xbb\xbf)?(?:\s|(?><!--.*?-->)|(?><\?.*?\?>))*+<(?:!doctype\s+html|html|head|body)\b",
    re.IGNORECASE | re.DOTALL,
)
_CONTROLE = re.compile(rb"[\x00-\x08\x0e-\x1f]")


class _Transitorio(Exception):
    """Falha que vale repetir; ``espera`` vem do ``Retry-After``, quando houver."""

    def __init__(self, motivo: str, detalhe: str, espera: float | None = None) -> None:
        super().__init__(motivo)
        self.erro = _erro(motivo, detalhe)
        self.espera = espera


def resolver_dns(nome: str) -> list[str]:
    """Endereços IP do nome, sem repetição e na ordem preferida pelo sistema."""
    respostas = socket.getaddrinfo(nome, None, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(resposta[4][0]) for resposta in respostas))


def baixar(
    url: str,
    *,
    cliente: httpx.Client | None = None,
    tentativas: int = 3,
    esperar: Callable[[float], None] = time.sleep,
    resolver: Resolvedor = resolver_dns,
) -> ArquivoBaixado:
    """Baixa um documento público e identifica o tipo pelo conteúdo.

    Repete, com espera exponencial, falhas de rede, DNS, tempo, 429 e 5xx. ``resolver`` existe para
    os testes. Sem ``cliente``, ignora proxies e credenciais do ambiente.

    Toda falha é ``ErroAcervo`` com etapa ``download`` e um destes motivos:

    - ``url_nao_permitida``: URL inválida, esquema fora de http/https, credenciais ou IP não público;
    - ``dns_falhou``, ``erro_rede``, ``tempo_esgotado``: persistiram após todas as tentativas;
    - ``certificado_invalido``: o certificado TLS do site não pôde ser verificado;
    - ``http_<status>``: resposta final diferente de 200 (ex.: ``http_404``, ``http_503``);
    - ``redirecionamento_excessivo``: mais de ``MAX_REDIRECIONAMENTOS`` saltos;
    - ``codificacao_nao_suportada``: ``Content-Encoding`` diferente de gzip;
    - ``muito_grande``: passou de ``TAMANHO_MAXIMO`` (já descompactado);
    - ``vazio``: resposta sem conteúdo;
    - ``html_inesperado``: a URL aponta para um arquivo (ex.: ``.pdf``), mas veio uma página HTML;
    - ``tipo_nao_suportado``: não é PDF, HTML, DOCX, XLSX, ODT, CSV nem JSON.
    """
    if tentativas < 1:
        raise ValueError("tentativas deve ser pelo menos 1")
    with nullcontext(cliente) if cliente else httpx.Client(trust_env=False) as http:
        for tentativa in count():
            try:
                conteudo, tipo_http, url_final = _obter(http, url, resolver, tentativa)
                break
            except _Transitorio as falha:
                if tentativa + 1 >= tentativas:
                    raise falha.erro from falha
                padrao = min(ESPERA_BASE * 2**tentativa, ESPERA_MAXIMA)
                esperar(padrao if falha.espera is None else falha.espera)

    if not conteudo.strip():
        raise _erro("vazio", "o servidor respondeu sem conteúdo")
    caminhos = [httpx.URL(url).path.lower(), url_final.path.lower()]
    mime = _identificar_mime(conteudo, tipo_http, caminhos)
    if mime == MIME_HTML and any(caminho.endswith(_EXTENSOES_DE_ARQUIVO) for caminho in caminhos):
        raise _erro("html_inesperado", "a URL aponta para um arquivo, mas o site devolveu uma página HTML")
    return ArquivoBaixado(
        conteudo=conteudo,
        mime=mime,
        sha256=hashlib.sha256(conteudo).hexdigest(),
        url_final=str(url_final),
    )


def _erro(motivo: str, detalhe: str) -> ErroAcervo:
    return ErroAcervo("download", motivo, detalhe)


def _obter(
    http: httpx.Client, url: str, resolver: Resolvedor, tentativa: int
) -> tuple[bytes, str, httpx.URL]:
    """Segue os redirecionamentos e devolve conteúdo, tipo declarado e URL final."""
    try:
        atual = httpx.URL(url)
        for _ in range(MAX_REDIRECIONAMENTOS + 1):
            resposta = _abrir(http, atual, resolver, tentativa)
            try:
                destino = resposta.headers.get("location")
                if resposta.status_code in _REDIRECIONA and destino:
                    atual = atual.join(destino)
                    continue
                _conferir_status(resposta)
                tipo = resposta.headers.get("content-type", "").partition(";")[0].strip().lower()
                return _ler(resposta), tipo, atual
            finally:
                resposta.close()
    except httpx.InvalidURL as exc:
        raise _erro("url_nao_permitida", "URL malformada") from exc
    except httpx.TimeoutException as exc:
        raise _Transitorio("tempo_esgotado", "o servidor não respondeu a tempo") from exc
    except httpx.RequestError as exc:
        if _certificado_recusado(exc):
            raise _erro("certificado_invalido", "o certificado TLS do site não pôde ser verificado") from exc
        raise _Transitorio("erro_rede", f"falha de conexão ({type(exc).__name__})") from exc
    raise _erro("redirecionamento_excessivo", f"mais de {MAX_REDIRECIONAMENTOS} redirecionamentos")


def _abrir(http: httpx.Client, url: httpx.URL, resolver: Resolvedor, tentativa: int) -> httpx.Response:
    """Confere a URL e abre a resposta em stream, conectando no IP já conferido."""
    if url.scheme not in {"http", "https"} or not url.host:
        raise _erro("url_nao_permitida", "só são aceitas URLs http ou https com servidor")
    if url.userinfo:
        raise _erro("url_nao_permitida", "a URL contém credenciais")
    nome = url.raw_host.decode("ascii").rstrip(".")
    try:
        ips = resolver(nome)
    except (OSError, UnicodeError) as exc:
        raise _Transitorio("dns_falhou", f"não foi possível resolver {nome}") from exc
    if not ips:
        raise _Transitorio("dns_falhou", f"não foi possível resolver {nome}")
    if not all(_ip_publico(ip) for ip in ips):
        raise _erro("url_nao_permitida", f"{nome} aponta para endereço que não é público")

    # Cada tentativa usa o próximo IP: contorna, por exemplo, um IPv6 anunciado e inacessível.
    requisicao = http.build_request(
        "GET",
        url.copy_with(host=ips[tentativa % len(ips)]),
        headers={**_CABECALHOS, "Host": url.netloc.decode("ascii")},
        timeout=TEMPO_LIMITE,
        extensions={"sni_hostname": nome},
    )
    return http.send(requisicao, stream=True, follow_redirects=False)


def _ip_publico(texto: str) -> bool:
    try:
        ip = ipaddress.ip_address(texto)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        # Fora de 2000::/3 não há unicast global; 6to4 e Teredo embutem um IPv4 qualquer.
        elif int(ip) >> 125 != 1 or ip.sixtofour or ip.teredo:
            return False
    return ip.is_global and not ip.is_multicast


def _conferir_status(resposta: httpx.Response) -> None:
    status = resposta.status_code
    if status == 200:
        return
    motivo, detalhe = f"http_{status}", f"o servidor respondeu com status {status}"
    if status == 429 or status >= 500:
        raise _Transitorio(motivo, detalhe, _retry_after(resposta.headers.get("retry-after")))
    raise _erro(motivo, detalhe)


def _retry_after(valor: str | None) -> float | None:
    """Segundos pedidos pelo servidor (número ou data HTTP), limitados a ``ESPERA_MAXIMA``."""
    if not valor:
        return None
    try:
        segundos: float = int(valor)
    except ValueError:
        try:
            data = parsedate_to_datetime(valor)
        except ValueError:
            return None
        segundos = (data.replace(tzinfo=data.tzinfo or UTC) - datetime.now(UTC)).total_seconds()
    return float(max(0, min(segundos, ESPERA_MAXIMA)))


def _ler(resposta: httpx.Response) -> bytes:
    # Recusa codificações encadeadas ("gzip, gzip"), que multiplicam o efeito de bombas de compressão.
    codificacao = resposta.headers.get("content-encoding", "").strip().lower()
    if codificacao not in _CODIFICACOES:
        raise _erro("codificacao_nao_suportada", "a resposta usa uma compactação não aceita")
    limite = time.monotonic() + PRAZO_CORPO
    # Descompacta aqui porque iter_bytes() não devolve nada enquanto o gzip não produz saída, e os
    # limites abaixo precisam valer também para esses blocos.
    gzip = zlib.decompressobj(16 + zlib.MAX_WBITS) if codificacao == "gzip" else None
    recebidos = 0
    conteudo = bytearray()
    for bloco in resposta.iter_raw():
        recebidos += len(bloco)
        try:
            conteudo += gzip.decompress(bloco, TAMANHO_MAXIMO + 1 - len(conteudo)) if gzip else bloco
        except zlib.error as exc:
            raise _Transitorio("erro_rede", "a resposta compactada chegou corrompida") from exc
        if max(recebidos, len(conteudo)) > TAMANHO_MAXIMO:
            raise _erro("muito_grande", f"o arquivo passa de {TAMANHO_MAXIMO // 2**20} MB")
        if time.monotonic() > limite:
            raise _Transitorio("tempo_esgotado", f"o download passou de {PRAZO_CORPO:.0f} s")
        if gzip and gzip.eof:
            break
    if gzip and recebidos and not gzip.eof:
        raise _Transitorio("erro_rede", "a resposta compactada chegou incompleta")
    return bytes(conteudo)


def _certificado_recusado(exc: BaseException | None) -> bool:
    while exc is not None:
        if isinstance(exc, ssl.SSLCertVerificationError):
            return True
        exc = exc.__cause__ or exc.__context__
    return False


def _identificar_mime(conteudo: bytes, tipo_http: str, caminhos: list[str]) -> str:
    """MIME pelo conteúdo; cabeçalho e extensão só desempatam texto sem marca própria."""
    if conteudo.startswith(b"PK\x03\x04"):
        mime = _mime_zip(conteudo)
        if mime:
            return mime
    elif _INICIO_HTML.match(conteudo[:8192]):
        return MIME_HTML
    elif b"%PDF-" in conteudo[:1024]:  # leitores de PDF toleram lixo antes da assinatura
        return MIME_PDF
    elif not _CONTROLE.search(conteudo):
        if _eh_json(conteudo):
            return MIME_JSON
        if tipo_http == MIME_HTML:
            return MIME_HTML
        if tipo_http in _MIMES_CSV or any(caminho.endswith(".csv") for caminho in caminhos):
            return MIME_CSV
    raise _erro("tipo_nao_suportado", f"conteúdo não reconhecido (servidor declarou '{tipo_http[:80]}')")


def _mime_zip(conteudo: bytes) -> str | None:
    # O ODF exige "mimetype" como primeira entrada, sem compressão: dá para ler sem descompactar.
    if conteudo[30:].startswith(b"mimetype" + MIME_ODT.encode() + b"PK"):
        return MIME_ODT
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
            nomes = set(pacote.namelist())
    except (zipfile.BadZipFile, NotImplementedError, ValueError, EOFError, struct.error):
        return None
    if "word/document.xml" in nomes:
        return MIME_DOCX
    if "xl/workbook.xml" in nomes:
        return MIME_XLSX
    return None


def _eh_json(conteudo: bytes) -> bool:
    if not conteudo.removeprefix(b"\xef\xbb\xbf").lstrip().startswith((b"{", b"[")):
        return False
    try:
        json.loads(conteudo)
    except (ValueError, RecursionError):
        return False
    return True
