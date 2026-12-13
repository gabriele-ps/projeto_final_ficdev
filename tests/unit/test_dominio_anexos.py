"""Issue #28 / RF02: validação de anexos (tamanho, magic bytes, extensão e nome saneado)."""

import io
import json
import zipfile
from pathlib import Path

import pytest
import yaml

from seplag_ia.core.erros import ArquivoGrandeDemais, TipoArquivoNaoPermitido
from seplag_ia.dominio.anexos import (
    EXTENSOES,
    LIMITE_BYTES,
    TAMANHO_MAXIMO_NOME,
    TipoArquivo,
    detectar_tipo,
    extensao,
    sanear_nome,
    validar_arquivo,
)

CONTRATO = yaml.safe_load(
    (Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
)


def _zip(*nomes: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as arquivo:
        for nome in nomes:
            arquivo.writestr(nome, "<x/>")
    return buffer.getvalue()


PDF = b"%PDF-1.7\n%fake\n"
EXEMPLOS = {
    "a.pdf": (PDF, TipoArquivo.PDF),
    "a.png": (b"\x89PNG\r\n\x1a\n" + b"\0" * 8, TipoArquivo.PNG),
    "a.jpg": (b"\xff\xd8\xff\xe0" + b"\0" * 8, TipoArquivo.JPEG),
    "a.jpeg": (b"\xff\xd8\xff\xe1" + b"\0" * 8, TipoArquivo.JPEG),
    "a.docx": (_zip("[Content_Types].xml", "word/document.xml"), TipoArquivo.DOCX),
    "a.xlsx": (_zip("[Content_Types].xml", "xl/workbook.xml"), TipoArquivo.XLSX),
    "a.csv": ("nome;cidade\nAna;Cuiabá\n".encode(), TipoArquivo.CSV),
    "a.json": (json.dumps({"a": "ç"}).encode(), TipoArquivo.JSON),
    "a.mp3": (b"ID3\x04\0\0" + b"\0" * 8, TipoArquivo.MP3),
    "b.mp3": (b"\xff\xfb\x90\x64" + b"\0" * 8, TipoArquivo.MP3),
    "a.wav": (b"RIFF\0\0\0\0WAVEfmt ", TipoArquivo.WAV),
    "a.m4a": (b"\0\0\0\x20ftypM4A ", TipoArquivo.MP4),
    "a.webm": (b"\x1a\x45\xdf\xa3" + b"\0" * 8, TipoArquivo.WEBM),
    "a.ogg": (b"OggS\0\x02" + b"\0" * 8, TipoArquivo.OGG),
}


def test_tipos_iguais_ao_contrato():
    assert [t.value for t in TipoArquivo] == CONTRATO["components"]["schemas"]["TipoArquivo"]["enum"]
    assert set(EXTENSOES) == set(TipoArquivo)


@pytest.mark.parametrize(("nome", "esperado"), [(n, e[1]) for n, e in EXEMPLOS.items()])
def test_detecta_cada_tipo_permitido(nome, esperado):
    assert detectar_tipo(EXEMPLOS[nome][0], nome) is esperado


def test_todo_tipo_do_contrato_tem_exemplo():
    assert {tipo for _, tipo in EXEMPLOS.values()} == set(TipoArquivo)


@pytest.mark.parametrize(
    ("nome", "conteudo"),
    [
        ("foto.png", b"MZ\x90\0executavel"),  # magic bytes falsos com extensão certa
        ("doc.pdf", b"<html><script>alert(1)</script>"),
        ("planilha.xlsx", _zip("[Content_Types].xml", "word/document.xml")),  # DOCX renomeado
        ("texto.docx", b"PK\x03\x04 nao e zip"),
        ("relatorio.png", PDF),  # PDF com extensão de imagem
        ("dados.json", b"{nao e json"),
        ("dados.csv", b"a,b\n\x00\x01binario"),
        ("dados.csv", b"\xff\xfe\xfa invalido"),
        ("vazio.csv", b"   \n"),
        ("script.sh", b"#!/bin/sh\nrm -rf /\n"),
        ("sem_extensao", PDF),
        ("audio.mp3", b"\xff\xd8\xff\xe0jpeg"),
    ],
)
def test_conteudo_falso_ou_extensao_trocada_e_recusado(nome, conteudo):
    with pytest.raises(TipoArquivoNaoPermitido) as exc:
        detectar_tipo(conteudo, nome)
    assert exc.value.status == 422
    assert exc.value.tipo == "tipo-arquivo-nao-permitido"


def test_limite_exato_de_4_mb():
    assert (
        LIMITE_BYTES
        == 4_194_304
        == CONTRATO["components"]["schemas"]["Anexo"]["properties"]["tamanho_bytes"]["maximum"]
    )
    no_limite = PDF + b"0" * (LIMITE_BYTES - len(PDF))
    assert validar_arquivo("a.pdf", no_limite) == ("a.pdf", TipoArquivo.PDF)
    with pytest.raises(ArquivoGrandeDemais) as exc:
        validar_arquivo("a.pdf", no_limite + b"0")
    assert exc.value.status == 413


def test_arquivo_vazio_e_recusado():
    with pytest.raises(TipoArquivoNaoPermitido):
        validar_arquivo("a.pdf", b"")


@pytest.mark.parametrize(
    ("original", "saneado"),
    [
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("..\\..\\Windows\\system32\\x.PDF", "x.pdf"),
        ("relatório final (v2).pdf", "relatorio final_v2.pdf"),
        (".bashrc", "bashrc"),
        ("nome\x00com\nnulo.pdf", "nome_com_nulo.pdf"),
        ('a"; filename="b.exe".pdf', "a_filename_b.exe.pdf"),
        ("<script>.pdf", "script.pdf"),
        ("", "arquivo"),
        ("....pdf", "arquivo.pdf"),
        ("💥.pdf", "arquivo.pdf"),
        ("arquivo.p$f", "arquivo"),
        ("x.pdf\u0301", "x.pdf"),
    ],
)
def test_nome_malicioso_e_saneado(original, saneado):
    assert sanear_nome(original) == saneado


def test_nome_longo_e_cortado_preservando_a_extensao():
    nome = sanear_nome("a" * 500 + ".pdf")
    assert len(nome) == TAMANHO_MAXIMO_NOME
    assert nome.endswith(".pdf")


def test_extensao():
    assert extensao("a/b.PDF") == ".pdf"
    assert extensao("semponto") == ""
    assert extensao(".oculto") == ""
