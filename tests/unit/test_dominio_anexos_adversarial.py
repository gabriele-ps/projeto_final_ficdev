"""Issue #28 / RF02, RNF-SEG-07: validação de anexos contra arquivos hostis (QA)."""

import io
import json
import time
import zipfile

import pytest

from seplag_ia.core.erros import ArquivoGrandeDemais, TipoArquivoNaoPermitido
from seplag_ia.dominio import anexos
from seplag_ia.dominio.anexos import (
    LIMITE_BYTES,
    MAXIMO_ENTRADAS_ZIP,
    MSG_CSV_UTF8,
    MSG_MACRO,
    MSG_TIPO_NAO_PERMITIDO,
    TAMANHO_MAXIMO_NOME,
    TipoArquivo,
    detectar_tipo,
    sanear_nome,
    validar_arquivo,
)

PDF = b"%PDF-1.7\n% ficticio\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 16


def zip_com(*entradas: str, comprimir: bool = False, extra: dict[str, bytes] | None = None) -> bytes:
    buffer = io.BytesIO()
    modo = zipfile.ZIP_DEFLATED if comprimir else zipfile.ZIP_STORED
    with zipfile.ZipFile(buffer, "w", modo) as z:
        for nome in entradas:
            z.writestr(nome, "<x/>")
        for nome, dados in (extra or {}).items():
            z.writestr(nome, dados)
    return buffer.getvalue()


# ------------------------------------------------------------------ tamanho
def test_4_194_304_bytes_passam_e_mais_um_e_413():
    no_limite = PDF + b"0" * (LIMITE_BYTES - len(PDF))
    assert len(no_limite) == 4_194_304
    assert validar_arquivo("a.pdf", no_limite)[1] is TipoArquivo.PDF
    with pytest.raises(ArquivoGrandeDemais):
        validar_arquivo("a.pdf", no_limite + b"0")


def test_um_byte_e_vazio():
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.pdf", b"")
    with pytest.raises(TipoArquivoNaoPermitido):  # 1 byte não é PDF
        validar_arquivo("a.pdf", b"%")


def test_tamanho_vence_o_tipo_acima_do_limite_mesmo_com_conteudo_invalido():
    with pytest.raises(ArquivoGrandeDemais):
        validar_arquivo("a.exe", b"MZ" + b"0" * LIMITE_BYTES)


# ------------------------------------------------------------------ ZIP: DOCX / XLSX
def test_zip_bomb_como_docx_passa_sem_descompactar(monkeypatch):
    """~200 MB expandidos em ~200 KB; só o diretório central é lido (rápido e sem ler entradas)."""
    bomba = zip_com(
        "[Content_Types].xml",
        "word/document.xml",
        comprimir=True,
        extra={"bomba.bin": b"\0" * (200 * 1024 * 1024)},
    )
    assert len(bomba) < LIMITE_BYTES

    def proibido(*args, **kwargs):
        raise AssertionError("não pode ler nem extrair entradas do ZIP")

    for metodo in ("read", "open", "extract", "extractall", "testzip"):
        monkeypatch.setattr(zipfile.ZipFile, metodo, proibido)
    inicio = time.perf_counter()
    assert validar_arquivo("bomba.docx", bomba)[1] is TipoArquivo.DOCX
    assert time.perf_counter() - inicio < 2


def test_zip_com_muitas_entradas_e_validado_rapido():
    muitas = zip_com(
        "[Content_Types].xml", "word/document.xml", extra={f"p/{i}.xml": b"x" for i in range(5000)}
    )
    inicio = time.perf_counter()
    assert validar_arquivo("muitas.docx", muitas)[1] is TipoArquivo.DOCX
    assert time.perf_counter() - inicio < 2


@pytest.mark.parametrize(
    ("nome", "conteudo"),
    [
        ("sem_ct.docx", zip_com("word/document.xml")),
        ("sem_doc.docx", zip_com("[Content_Types].xml")),
        ("sem_ct.xlsx", zip_com("xl/workbook.xml")),
        ("zip_qualquer.docx", zip_com("a.txt", "b.txt")),
        ("zip_qualquer.zip", zip_com("a.txt")),
        ("vazio.docx", zip_com()),
        ("truncado.docx", zip_com("[Content_Types].xml", "word/document.xml")[:-30]),
        ("so_cabecalho.docx", b"PK\x03\x04"),
        ("lixo.docx", b"PK\x03\x04" + b"\xff" * 200),
        ("docx_como_xlsx.xlsx", zip_com("[Content_Types].xml", "word/document.xml")),
        ("xlsx_como_docx.docx", zip_com("[Content_Types].xml", "xl/workbook.xml")),
    ],
)
def test_zip_que_nao_e_office_valido_ou_extensao_trocada_e_422(nome, conteudo):
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo(nome, conteudo)


def test_docx_com_nome_de_entrada_de_traversal_e_so_lido_nao_extraido():
    z = zip_com("[Content_Types].xml", "word/document.xml", extra={"../../evil.sh": b"rm -rf /"})
    assert validar_arquivo("a.docx", z)[1] is TipoArquivo.DOCX


# ------------------------------------------------------------------ conteúdo x extensão, poliglota
@pytest.mark.parametrize(
    ("nome", "conteudo"),
    [
        ("falso.png", PDF),
        ("falso.pdf", PNG),
        ("falso.jpg", PNG),
        ("falso.json", PDF),
        ("falso.csv", PDF),
        ("falso.mp3", PDF),
        ("falso.docx", PDF),
        ("PDF.PNG", PDF),
        ("a.pdf.png", PDF),
        ("a.png.pdf", PNG),
        ("a.pdf ", PNG),
    ],
)
def test_conteudo_de_um_tipo_com_extensao_de_outro_e_recusado(nome, conteudo):
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo(nome, conteudo)


def test_poliglota_pdf_mais_zip_vale_como_pdf_e_so_com_extensao_de_pdf():
    poliglota = PDF + zip_com("[Content_Types].xml", "word/document.xml")
    assert validar_arquivo("a.pdf", poliglota)[1] is TipoArquivo.PDF
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.docx", poliglota)


def test_poliglota_zip_mais_pdf_no_fim_e_zip_e_nao_pdf():
    poliglota = zip_com("[Content_Types].xml", "word/document.xml") + PDF
    assert validar_arquivo("a.docx", poliglota)[1] is TipoArquivo.DOCX
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.pdf", poliglota)


def test_json_com_extensao_de_csv_e_csv_com_extensao_de_json():
    assert validar_arquivo("a.csv", b'{"a": 1}')[1] is TipoArquivo.CSV  # texto UTF-8 limpo é CSV válido
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.json", b"a,b\n1,2\n")  # não é JSON


@pytest.mark.parametrize(
    "conteudo",
    [b"\xff\xfe\x00\x00", b"a,b\x00c\n", b"\x1b[31mred\n", b"\xc3\x28 invalido", b"   \r\n\t "],
)
def test_csv_com_binario_ou_so_espacos_e_recusado(conteudo):
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.csv", conteudo)


@pytest.mark.parametrize("conteudo", [b"{", b"[1,", b"nan", b"\x00{}", b"'a'", b""])
def test_json_invalido_e_recusado(conteudo):
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.json", conteudo)


def test_json_profundamente_aninhado_nao_derruba_com_500():
    """``json.loads`` estoura a recursão em ~1000 níveis; precisa virar 422, não exceção solta."""
    fundo = b"[" * 100_000 + b"]" * 100_000
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.json", fundo)


def test_json_com_bom_utf8_e_aceito():
    assert validar_arquivo("a.json", b"\xef\xbb\xbf" + json.dumps({"a": 1}).encode())[1] is TipoArquivo.JSON


def test_executavel_e_html_com_qualquer_extensao_sao_recusados():
    for nome in ("a.exe", "a.pdf", "a.png", "a.csv.exe", "a.html", "a.svg", "a.js"):
        for conteudo in (b"MZ\x90\x00", b"<html><script>alert(1)</script>", b"#!/bin/sh\n", b"\x7fELF"):
            with pytest.raises(TipoArquivoNaoPermitido):
                validar_arquivo(nome, conteudo)


def test_detectar_tipo_mp3_sem_id3_so_com_quadro_valido():
    assert detectar_tipo(b"\xff\xfb\x90\x00" + b"\0" * 8, "a.mp3") is TipoArquivo.MP3
    with pytest.raises(TipoArquivoNaoPermitido):
        detectar_tipo(b"\xff\x00", "a.mp3")
    with pytest.raises(TipoArquivoNaoPermitido):
        detectar_tipo(b"\xff", "a.mp3")


# ------------------------------------------------------------------ nomes
@pytest.mark.parametrize(
    "nome",
    [
        "." * 50,
        "." * 5000,
        "...",
        "..",
        ".",
        " ",
        "\t\r\n",
        "\x00",
        "\x00\x00.pdf",
        "-.pdf",
        "_.pdf",
        "a" * 10_000,
        "a" * 10_000 + ".pdf",
        "a." + "b" * 10_000,
        "ç" * 500 + ".pdf",
        "😀" * 500 + ".pdf",
        "‮‭.pdf",
        "a\r\nSet-Cookie: x=1.pdf",
        'a";x=".pdf',
        "a/b/c/../../d.pdf",
        "a\\b\\..\\..\\d.pdf",
        "CON",
        "nul.pdf",
        "arquivo.PdF",
        "﻿a.pdf",
        "a.pdf​",
    ],
)
def test_sanear_nome_sempre_ascii_seguro_e_dentro_do_limite(nome):
    saneado = sanear_nome(nome)
    assert 1 <= len(saneado) <= TAMANHO_MAXIMO_NOME
    assert saneado.isascii()
    assert all(c.isalnum() or c in "._ -" for c in saneado)
    assert ".." not in saneado and "/" not in saneado and "\\" not in saneado
    assert not saneado.startswith((".", " ", "-", "_")) and not saneado.endswith((" ", "."))
    assert sanear_nome(saneado) == saneado  # idempotente


def test_nome_so_com_pontos_vira_arquivo_e_nao_tem_tipo():
    assert sanear_nome("....") == "arquivo"
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("....", PDF)
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo(".pdf", PDF)  # arquivo oculto não tem extensão


def test_nome_muito_longo_mantem_a_extensao_e_o_arquivo_e_aceito():
    nome, tipo = validar_arquivo("x" * 10_000 + ".PDF", PDF)
    assert len(nome) == TAMANHO_MAXIMO_NOME and nome.endswith(".pdf") and tipo is TipoArquivo.PDF


def test_extensao_dupla_com_executavel_depois_e_recusada():
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("relatorio.pdf.exe", PDF)
    assert validar_arquivo("relatorio.exe.pdf", PDF)[0] == "relatorio.exe.pdf"


def test_nul_no_meio_da_extensao_nao_burla_a_conferencia():
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.pdf\x00.exe", PDF)
    nome, tipo = validar_arquivo("a.exe\x00.pdf", PDF)
    assert tipo is TipoArquivo.PDF and "\x00" not in nome


# ------------------------------------------------------------------ correções da revisão (#28)
def _zip_office(*nomes: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as arquivo:
        for nome in nomes:
            arquivo.writestr(nome, "<x/>")
    return buffer.getvalue()


@pytest.mark.parametrize(
    ("nome", "marcador", "macro"),
    [
        ("a.docx", "word/document.xml", "word/vbaProject.bin"),
        ("a.xlsx", "xl/workbook.xml", "xl/vbaProject.bin"),
        ("a.xlsx", "xl/workbook.xml", "xl/VBAPROJECTSIGNATURE.BIN"),
        ("a.docx", "word/document.xml", "vbaProject2.bin"),
    ],
)
def test_office_com_macro_e_recusado_com_mensagem_propria(nome, marcador, macro):
    conteudo = _zip_office("[Content_Types].xml", marcador, macro)
    with pytest.raises(TipoArquivoNaoPermitido) as erro:
        validar_arquivo(nome, conteudo)
    assert erro.value.detalhe == MSG_MACRO


def test_zip_com_mais_de_10_mil_entradas_e_recusado_sem_ler_o_diretorio(monkeypatch):
    nomes = ["[Content_Types].xml", "word/document.xml"] + [f"x/{i}" for i in range(MAXIMO_ENTRADAS_ZIP)]
    conteudo = _zip_office(*nomes)
    monkeypatch.setattr(zipfile, "ZipFile", lambda *a, **k: pytest.fail("leu o diretório central"))
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.docx", conteudo)


def test_zip_com_eocd_mentindo_tambem_e_contado_no_diretorio(monkeypatch):
    conteudo = _zip_office("[Content_Types].xml", "word/document.xml", "x/1", "x/2")
    monkeypatch.setattr(anexos, "MAXIMO_ENTRADAS_ZIP", 3)
    assert anexos._entradas_declaradas(conteudo) == 4
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.docx", conteudo)
    monkeypatch.setattr(anexos, "MAXIMO_ENTRADAS_ZIP", 4)
    assert validar_arquivo("a.docx", conteudo)[1] is TipoArquivo.DOCX


def test_zip64_ou_sem_eocd_e_recusado():
    assert anexos._entradas_declaradas(b"PK\x03\x04sem fim") is None
    eocd = b"PK\x05\x06" + b"\0" * 6 + b"\xff\xff" + b"\0" * 10
    assert anexos._entradas_declaradas(b"PK\x03\x04" + eocd) > MAXIMO_ENTRADAS_ZIP


@pytest.mark.parametrize("marca", [b"M4A ", b"M4B ", b"mp42", b"isom", b"dash"])
def test_m4a_so_com_marca_de_audio(marca):
    assert validar_arquivo("a.m4a", b"\0\0\0\x20ftyp" + marca + b"\0" * 8)[1] is TipoArquivo.MP4


@pytest.mark.parametrize(
    ("nome", "marca"),
    [("a.m4a", b"qt  "), ("a.m4a", b"mp41"), ("a.m4a", b"avc1"), ("a.mp4", b"M4A "), ("a.mp4", b"isom")],
)
def test_mp4_de_video_ou_extensao_mp4_e_recusado(nome, marca):
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo(nome, b"\0\0\0\x20ftyp" + marca + b"\0" * 8)


def test_csv_fora_de_utf8_tem_mensagem_propria():
    with pytest.raises(TipoArquivoNaoPermitido) as erro:
        validar_arquivo("planilha.csv", "nome;cidade\nJoão;Cuiabá\n".encode("latin-1"))
    assert erro.value.detalhe == MSG_CSV_UTF8
    with pytest.raises(TipoArquivoNaoPermitido) as erro:
        validar_arquivo("planilha.csv", b"a;b\x00\n")
    assert erro.value.detalhe == MSG_TIPO_NAO_PERMITIDO


@pytest.mark.parametrize("nome", ["a.PDF ", "  a.pdf\t", "pasta/ a.Pdf  "])
def test_espacos_nas_pontas_nao_derrubam_a_extensao(nome):
    assert validar_arquivo(nome, b"%PDF-1.7 ficticio") == ("a.pdf", TipoArquivo.PDF)


@pytest.mark.parametrize("controle", ["\x00", "\x08", "\x0b", "\x0c", "\x0e", "\x1f", "\x7f"])
def test_texto_com_controle_e_recusado_e_tab_e_quebras_passam(controle):
    assert validar_arquivo("a.csv", b"a;b\tc\r\nd;e\n")[1] is TipoArquivo.CSV
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.csv", f"a;b{controle}\n".encode())


def test_eocd_que_declara_menos_entradas_nao_engana_o_teto(monkeypatch):
    conteudo = bytearray(_zip_office("[Content_Types].xml", "word/document.xml", "x/1", "x/2"))
    inicio = conteudo.rfind(b"PK\x05\x06")
    conteudo[inicio + 8 : inicio + 12] = b"\x01\x00\x01\x00"  # declara 1 entrada
    monkeypatch.setattr(anexos, "MAXIMO_ENTRADAS_ZIP", 3)
    assert anexos._entradas_declaradas(bytes(conteudo)) == 1
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.docx", bytes(conteudo))


def test_zip_com_eocd_valido_e_diretorio_corrompido_e_recusado():
    conteudo = bytearray(_zip_office("[Content_Types].xml", "word/document.xml"))
    central = conteudo.find(b"PK\x01\x02")
    conteudo[central : central + 4] = b"XXXX"
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.docx", bytes(conteudo))


def test_json_fora_de_utf8_e_recusado():
    with pytest.raises(TipoArquivoNaoPermitido) as erro:
        validar_arquivo("a.json", '{"cidade": "Cuiabá"}'.encode("latin-1"))
    assert erro.value.detalhe == MSG_TIPO_NAO_PERMITIDO


@pytest.mark.parametrize(
    ("nome", "marcador", "entrada"),
    [
        ("a.docx", "word/document.xml", "word/activeX/activeX1.xml"),
        ("a.docx", "word/document.xml", "word/activeX/activeX1.bin"),
        ("a.xlsx", "xl/workbook.xml", "xl/activeX/_rels/activeX1.xml.rels"),
        ("a.xlsx", "xl/workbook.xml", "ACTIVEX/x.xml"),
        ("a.docx", "word/document.xml", "word/vbaData.xml"),
        ("a.xlsx", "xl/workbook.xml", "xl/VBADATA.XML"),
    ],
)
def test_activex_e_vbadata_sao_recusados_como_macro(nome, marcador, entrada):
    with pytest.raises(TipoArquivoNaoPermitido) as erro:
        validar_arquivo(nome, _zip_office("[Content_Types].xml", marcador, entrada))
    assert erro.value.detalhe == MSG_MACRO


@pytest.mark.parametrize(
    "entrada",
    [
        "word/embeddings/oleObject1.bin",
        "word/notactiveX.xml",
        "word/media/activeX.png",
        "word/vbaData.xml.bak",
    ],
)
def test_ole_embutido_e_nomes_parecidos_continuam_aceitos(entrada):
    conteudo = _zip_office("[Content_Types].xml", "word/document.xml", entrada)
    assert validar_arquivo("a.docx", conteudo)[1] is TipoArquivo.DOCX
