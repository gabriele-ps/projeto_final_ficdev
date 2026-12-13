"""Download do acervo (#42): retentativa, SSRF, limites e identificação do tipo. Sem rede."""

from __future__ import annotations

import gzip
import hashlib
import io
import socket
import ssl
import zipfile
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime

import httpx
import pytest

from seplag_ia.dados.pipelines.acervo import download
from seplag_ia.dados.pipelines.acervo.modelos import ArquivoBaixado, ErroAcervo

IP = "93.184.215.14"
IP_2 = "8.8.8.8"
URL = "https://exemplo.gov.br/doc.pdf"
PDF = b"%PDF-1.7\nconteudo"
Tratador = Callable[[httpx.Request], httpx.Response]


def _baixar(
    tratador: Tratador,
    url: str = URL,
    *,
    ips: dict[str, list[str]] | None = None,
    esperas: list[float] | None = None,
    tentativas: int = 3,
) -> ArquivoBaixado:
    with httpx.Client(transport=httpx.MockTransport(tratador)) as cliente:
        return download.baixar(
            url,
            cliente=cliente,
            tentativas=tentativas,
            esperar=(esperas if esperas is not None else []).append,
            resolver=lambda nome: (ips or {}).get(nome, [IP]),
        )


def _motivo(tratador: Tratador, url: str = URL, **opcoes: object) -> str:
    with pytest.raises(ErroAcervo) as info:
        _baixar(tratador, url, **opcoes)  # type: ignore[arg-type]
    assert info.value.etapa == "download"
    return info.value.motivo


def _responder(conteudo: bytes = PDF, status: int = 200, **cabecalhos: str) -> Tratador:
    nomes = {nome.replace("_", "-"): valor for nome, valor in cabecalhos.items()}
    return lambda _: httpx.Response(status, content=iter([conteudo]), headers=nomes)


def _nao_chamar(_: httpx.Request) -> httpx.Response:
    raise AssertionError("não deveria abrir conexão")


def _zip(*nomes: str) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as pacote:
        for nome in nomes:
            pacote.writestr(nome, "x")
    return saida.getvalue()


def _odt() -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w") as pacote:
        pacote.writestr("mimetype", download.MIME_ODT)
        pacote.writestr("content.xml", "<x/>")
    return saida.getvalue()


def test_baixa_e_conecta_no_ip_conferido() -> None:
    pedidos: list[httpx.Request] = []

    def tratador(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return httpx.Response(200, content=iter([PDF]))

    arquivo = _baixar(tratador, "https://exemplo.gov.br:8443/doc.pdf?v=1")

    assert arquivo == ArquivoBaixado(
        PDF, "application/pdf", hashlib.sha256(PDF).hexdigest(), "https://exemplo.gov.br:8443/doc.pdf?v=1"
    )
    pedido = pedidos[0]
    assert str(pedido.url) == f"https://{IP}:8443/doc.pdf?v=1"
    assert pedido.headers["host"] == "exemplo.gov.br:8443"
    assert pedido.extensions["sni_hostname"] == "exemplo.gov.br"
    assert "@" not in pedido.headers["user-agent"]


@pytest.mark.parametrize("status", [429, 500, 503])
def test_repete_status_transitorio_com_espera_exponencial(status: int) -> None:
    respostas = iter(
        [httpx.Response(status), httpx.Response(status), httpx.Response(200, content=iter([PDF]))]
    )
    esperas: list[float] = []
    assert _baixar(lambda _: next(respostas), esperas=esperas).conteudo == PDF
    assert esperas == [1.0, 2.0]


def test_desiste_apos_o_numero_de_tentativas() -> None:
    esperas: list[float] = []
    assert _motivo(_responder(b"", 503), esperas=esperas, tentativas=3) == "http_503"
    assert len(esperas) == 2


@pytest.mark.parametrize("status", [400, 403, 404, 410])
def test_nao_repete_outros_4xx(status: int) -> None:
    esperas: list[float] = []
    assert _motivo(_responder(b"", status), esperas=esperas) == f"http_{status}"
    assert esperas == []


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [("7", 7.0), ("99999", 60.0), ("-3", 0.0), ("nan", 1.0), ("Wed, 21 Oct 2015 07:28:00 GMT", 0.0)],
)
def test_respeita_retry_after_com_teto(valor: str, esperado: float) -> None:
    esperas: list[float] = []
    assert _motivo(_responder(b"", 429, retry_after=valor), esperas=esperas, tentativas=2) == "http_429"
    assert esperas == [esperado]


def test_retry_after_com_data_futura() -> None:
    data = format_datetime(datetime.now(UTC) + timedelta(seconds=30), usegmt=True)
    esperas: list[float] = []
    _motivo(_responder(b"", 503, retry_after=data), esperas=esperas, tentativas=2)
    assert 25 < esperas[0] <= 30


@pytest.mark.parametrize(
    ("excecao", "motivo"),
    [
        (httpx.ReadTimeout("x"), "tempo_esgotado"),
        (httpx.ConnectError("x"), "erro_rede"),
        (httpx.RemoteProtocolError("x"), "erro_rede"),
    ],
)
def test_repete_falha_de_rede_alternando_o_ip(excecao: Exception, motivo: str) -> None:
    usados: list[str] = []

    def tratador(pedido: httpx.Request) -> httpx.Response:
        usados.append(pedido.url.host)
        raise excecao

    assert _motivo(tratador, ips={"exemplo.gov.br": [IP, IP_2]}) == motivo
    assert usados == [IP, IP_2, IP]


def test_certificado_invalido_nao_repete() -> None:
    def tratador(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("x") from ssl.SSLCertVerificationError("x")

    esperas: list[float] = []
    assert _motivo(tratador, esperas=esperas) == "certificado_invalido"
    assert esperas == []


def test_dns_falhou() -> None:
    def resolver(_: str) -> list[str]:
        raise socket.gaierror("x")

    esperas: list[float] = []
    with pytest.raises(ErroAcervo) as info:
        download.baixar(URL, esperar=esperas.append, resolver=resolver)
    assert info.value.motivo == "dns_falhou"
    assert len(esperas) == 2


@pytest.mark.parametrize(
    "url",
    [
        "ftp://exemplo.gov.br/a.pdf",
        "file:///etc/passwd",
        "exemplo.gov.br/a.pdf",
        "https://",
        "https://usuario:senha@exemplo.gov.br/a.pdf",
        "https://exemplo.gov.br:porta/a.pdf",
        "",
    ],
)
def test_recusa_url_fora_do_padrao(url: str) -> None:
    assert _motivo(_nao_chamar, url) == "url_nao_permitida"


def test_detalhe_do_erro_nao_expoe_credenciais() -> None:
    with pytest.raises(ErroAcervo) as info:
        _baixar(_nao_chamar, "https://usuario:senha@exemplo.gov.br/a.pdf")
    assert "senha" not in str(info.value)


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "0.0.0.0",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "224.0.0.1",
        "240.0.0.1",
        "::1",
        "::",
        "fe80::1%eth0",
        "fc00::1",
        "fec0::1",
        "ff02::1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "64:ff9b::7f00:1",
        "2002:7f00:1::",
        "2001:0:7f00:1::",
        "2001:db8::1",
        "invalido",
    ],
)
def test_bloqueia_ip_nao_publico_mesmo_entre_publicos(ip: str) -> None:
    assert _motivo(_nao_chamar, ips={"exemplo.gov.br": [IP, ip]}) == "url_nao_permitida"


@pytest.mark.parametrize("ip", [IP, "2606:4700:4700::1111", f"::ffff:{IP}"])
def test_aceita_ip_publico(ip: str) -> None:
    assert _baixar(_responder(), ips={"exemplo.gov.br": [ip]}).mime == "application/pdf"


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://[::1]/", "http://localhost/"])
def test_resolvedor_real_bloqueia_enderecos_locais(url: str) -> None:
    with (
        httpx.Client(transport=httpx.MockTransport(_nao_chamar)) as cliente,
        pytest.raises(ErroAcervo) as info,
    ):
        download.baixar(url, cliente=cliente, esperar=lambda _: None)
    assert info.value.motivo == "url_nao_permitida"


def test_segue_redirecionamento_relativo() -> None:
    def tratador(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.path == "/doc.pdf":
            return httpx.Response(302, headers={"location": "/novo/doc.pdf"})
        return httpx.Response(200, content=iter([PDF]))

    assert _baixar(tratador).url_final == "https://exemplo.gov.br/novo/doc.pdf"


@pytest.mark.parametrize(
    "destino",
    [
        "http://interno.local/",
        "//interno.local/a",
        "file:///etc/passwd",
        "https://u:s@exemplo.gov.br/",
    ],
)
def test_confere_cada_redirecionamento(destino: str) -> None:
    visitados: list[str] = []

    def tratador(pedido: httpx.Request) -> httpx.Response:
        visitados.append(pedido.url.host)
        return httpx.Response(302, headers={"location": destino})

    assert _motivo(tratador, ips={"interno.local": ["169.254.169.254"]}) == "url_nao_permitida"
    assert visitados == [IP]


def test_redirecionamento_malformado_e_resposta_invalida_do_servidor() -> None:
    assert _motivo(_responder(b"", 302, location="http://a:porta/")) == "erro_rede"


def test_limita_redirecionamentos() -> None:
    assert _motivo(_responder(b"", 302, location="/doc.pdf")) == "redirecionamento_excessivo"


def test_redirecionamento_sem_destino() -> None:
    assert _motivo(_responder(b"", 302)) == "http_302"


def test_limite_de_tamanho_interrompe_a_leitura(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(download, "TAMANHO_MAXIMO", 20)
    lidos: list[int] = []

    def corpo():  # type: ignore[no-untyped-def]
        for indice in range(100):
            lidos.append(indice)
            yield b"%PDF-12345"

    assert _motivo(lambda _: httpx.Response(200, content=corpo())) == "muito_grande"
    assert len(lidos) == 3


def test_limite_vale_para_o_conteudo_descompactado(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(download, "TAMANHO_MAXIMO", 1000)
    compactado = gzip.compress(PDF + b"0" * 5000)
    assert len(compactado) < 1000
    assert _motivo(_responder(compactado, content_encoding="gzip")) == "muito_grande"


def _gzip_em_blocos(*blocos: bytes) -> Tratador:
    return lambda _: httpx.Response(200, content=iter(blocos), headers={"content-encoding": "gzip"})


def test_descompacta_gzip_e_ignora_o_que_vem_depois() -> None:
    compactado = gzip.compress(PDF)
    assert _baixar(_gzip_em_blocos(compactado[:15], compactado[15:], b"sobra")).conteudo == PDF


def test_limites_valem_para_gzip_que_nao_produz_saida(monkeypatch: pytest.MonkeyPatch) -> None:
    # Cabeçalho gzip com um nome de arquivo que nunca termina.
    blocos = [b"\x1f\x8b\x08\x08" + b"\x00" * 6] + [b"a" * 10] * 10
    monkeypatch.setattr(download, "TAMANHO_MAXIMO", 50)
    assert _motivo(_gzip_em_blocos(*blocos)) == "muito_grande"
    monkeypatch.setattr(download, "TAMANHO_MAXIMO", 5000)
    monkeypatch.setattr(download, "PRAZO_CORPO", -1.0)
    assert _motivo(_gzip_em_blocos(*blocos)) == "tempo_esgotado"


@pytest.mark.parametrize("corpo", [gzip.compress(PDF)[:-12], b"isto nao e gzip"])
def test_gzip_incompleto_ou_corrompido(corpo: bytes) -> None:
    assert _motivo(_gzip_em_blocos(corpo)) == "erro_rede"


def test_recusa_compactacao_encadeada() -> None:
    # Conteúdo em stream: o httpx.Response(content=bytes) decodificaria já na criação.
    corpo = iter([gzip.compress(gzip.compress(PDF))])
    cabecalhos = {"content-encoding": "gzip, gzip"}
    motivo = _motivo(lambda _: httpx.Response(200, content=corpo, headers=cabecalhos))
    assert motivo == "codificacao_nao_suportada"


def test_prazo_total_do_corpo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(download, "PRAZO_CORPO", -1.0)
    assert _motivo(_responder()) == "tempo_esgotado"


@pytest.mark.parametrize("conteudo", [b"", b" \r\n "])
def test_vazio(conteudo: bytes) -> None:
    assert _motivo(_responder(conteudo)) == "vazio"


@pytest.mark.parametrize(
    ("conteudo", "tipo_http", "mime"),
    [
        (PDF, "text/html", download.MIME_PDF),
        (b"\n\n" + PDF, "", download.MIME_PDF),
        (b"<!DOCTYPE html><p>oi", "application/pdf", download.MIME_HTML),
        (b'\xef\xbb\xbf<?xml version="1.0"?>\n<!-- a --><HTML lang="pt">', "", download.MIME_HTML),
        (b"<div>fragmento</div>", "text/html; charset=utf-8", download.MIME_HTML),
        (_zip("[Content_Types].xml", "word/document.xml"), "application/zip", download.MIME_DOCX),
        (_zip("[Content_Types].xml", "xl/workbook.xml"), "", download.MIME_XLSX),
        (_odt(), "", download.MIME_ODT),
        (b"a;b\n1;2\n", "text/csv; charset=latin-1", download.MIME_CSV),
        (b' {"a": 1}', "text/plain", download.MIME_JSON),
    ],
)
def test_identifica_mime_pelo_conteudo(conteudo: bytes, tipo_http: str, mime: str) -> None:
    arquivo = _baixar(_responder(conteudo, content_type=tipo_http), "https://exemplo.gov.br/doc")
    assert arquivo.mime == mime


def test_extensao_csv_desempata_texto_puro() -> None:
    resposta = _responder(b"a;b\n1;2\n", content_type="text/plain")
    assert _baixar(resposta, "https://exemplo.gov.br/dados.csv").mime == download.MIME_CSV


@pytest.mark.parametrize(
    ("conteudo", "tipo_http"),
    [
        (b"\x89PNG\r\n\x1a\n\x00\x00", "application/pdf"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1\x00", "text/csv"),
        (b"PK\x03\x04quebrado", "application/zip"),
        (_zip("qualquer.txt"), "text/html"),
        (b"texto solto", "text/plain"),
        (b'{"a": ', "application/json"),
        (b"[" * 200_000, "application/json"),
    ],
)
def test_tipo_nao_suportado(conteudo: bytes, tipo_http: str) -> None:
    resposta = _responder(conteudo, content_type=tipo_http)
    assert _motivo(resposta, "https://exemplo.gov.br/doc") == "tipo_nao_suportado"


@pytest.mark.parametrize(
    "url", [URL, "https://exemplo.gov.br/DOC.PDF?x=1", "https://exemplo.gov.br/doc.docx"]
)
def test_acusa_pagina_html_no_lugar_do_arquivo(url: str) -> None:
    assert _motivo(_responder(b"<html>Erro</html>"), url) == "html_inesperado"


def test_acusa_pdf_que_redireciona_para_pagina() -> None:
    def tratador(pedido: httpx.Request) -> httpx.Response:
        if pedido.url.path == "/doc.pdf":
            return httpx.Response(302, headers={"location": "/inicio"})
        return httpx.Response(200, content=iter([b"<html>Inicio</html>"]))

    assert _motivo(tratador) == "html_inesperado"


def test_muitos_comentarios_html_nao_travam_a_deteccao() -> None:
    resposta = _responder(b"<!---->" * 5000 + b"x", content_type="text/plain")
    assert _motivo(resposta, "https://exemplo.gov.br/doc") == "tipo_nao_suportado"


def test_tentativas_invalidas() -> None:
    with pytest.raises(ValueError, match="tentativas"):
        _baixar(_responder(), tentativas=0)
