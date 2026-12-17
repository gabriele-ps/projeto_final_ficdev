"""Testes dos extratores multiformato (#56): RF02, RF03, RF18. Sem chamada real de LLM."""

from __future__ import annotations

import io
import json
import logging
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pymupdf
import pytest
from openpyxl import Workbook

from seplag_ia.ia.extracao import (
    CodigoErroExtracao,
    ErroExtracao,
    Extrator,
    TipoArquivo,
    TranscritorOpenAI,
    VisaoOpenAI,
    leitores,
)
from seplag_ia.ia.extracao.openai_midia import duracao_wav
from seplag_ia.ia.llm.registro import RegistradorMemoria

ANEXO = uuid4()
CPF_FICTICIO = "123.456.789-09"

# ------------------------------------------------------------------ fixtures por formato


def pdf_textual() -> bytes:
    doc = pymupdf.Document()
    for i in (1, 2):
        pagina = doc.new_page()
        pagina.insert_text((72, 72), f"Requerimento de licenca-premio pagina {i}. Matricula 123456.")
    return doc.tobytes()


def pdf_digitalizado(paginas: int = 1) -> bytes:
    """Páginas só com imagem (sem camada de texto), como um PDF escaneado."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pix.clear_with(200)
    png = pix.tobytes("png")
    doc = pymupdf.Document()
    for _ in range(paginas):
        doc.new_page().insert_image(pymupdf.Rect(0, 0, 200, 200), stream=png)
    return doc.tobytes()


def png() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 10, 10), False)
    pix.clear_with(255)
    return pix.tobytes("png")


def docx() -> bytes:
    w = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    corpo = (
        f"<w:document {w}><w:body>"
        "<w:p><w:r><w:t>Solicito declaração de vínculo.</w:t></w:r></w:p>"
        "<w:p></w:p>"
        "<w:p><w:r><w:t>Matrícula</w:t></w:r><w:r><w:tab/><w:t>123456</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Mês</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>Valor</w:t></w:r></w:p></w:tc></w:tr>"
        "<w:tr><w:tc><w:p><w:r><w:t>03/2026</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>1.234,56</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        "</w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", corpo)
    return buffer.getvalue()


def xlsx() -> bytes:
    livro = Workbook()
    aba = livro.active
    aba.title = "Dados"
    aba.append(["matricula", "mes", "valor"])
    aba.append(["123456", "03/2026", 10.5])
    aba.append([None, None, None])
    aba.append(["123456", "03/2026", 10.5])
    buffer = io.BytesIO()
    livro.save(buffer)
    return buffer.getvalue()


def csv() -> bytes:
    return b"matricula;mes;banco\n123456;03/2026;Banco PAN\n654321;04/2026;\n"


def json_bytes() -> bytes:
    return json.dumps(
        {"servidor": {"matricula": "123456", "cpf": CPF_FICTICIO}, "meses": ["03/2026"], "x": None}
    ).encode()


def wav(segundos: float = 0.5) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as arquivo:
        arquivo.setnchannels(1)
        arquivo.setsampwidth(2)
        arquivo.setframerate(8000)
        arquivo.writeframes(b"\x00\x00" * int(8000 * segundos))
    return buffer.getvalue()


class VisaoFalsa:
    def __init__(self, texto: str = "TEXTO LIDO POR OCR", erro: Exception | None = None) -> None:
        self.texto, self.erro, self.chamadas = texto, erro, 0

    def ler_imagem(self, imagem: bytes, mime: str) -> str:
        self.chamadas += 1
        assert imagem and mime.startswith("image/")
        if self.erro:
            raise self.erro
        return self.texto


class TranscritorFalso:
    def __init__(self, erro: Exception | None = None) -> None:
        self.erro, self.chamadas = erro, 0

    def transcrever(self, audio: bytes, nome_arquivo: str) -> tuple[str, float | None, str]:
        self.chamadas += 1
        if self.erro:
            raise self.erro
        return "quero minha declaração", 0.5, "gpt-4o-mini-transcribe"


# ------------------------------------------------------------------ os formatos


def test_pdf_textual_preserva_pagina_sem_ocr() -> None:
    visao = VisaoFalsa()
    r = Extrator(visao=visao).extrair_arquivo(ANEXO, pdf_textual(), "application/pdf")
    assert [p.pagina for p in r.partes] == [1, 2]
    assert not any(p.ocr for p in r.partes)
    assert "Matricula 123456" in r.partes[0].texto
    assert r.extrator == "pymupdf@1" and r.tipo is TipoArquivo.PDF
    assert r.total_caracteres == sum(len(p.texto) for p in r.partes)
    assert visao.chamadas == 0


def test_pdf_digitalizado_usa_ocr_por_pagina() -> None:
    visao = VisaoFalsa()
    r = Extrator(visao=visao).extrair_arquivo(ANEXO, pdf_digitalizado(2), "application/pdf")
    assert [(p.pagina, p.ocr, p.texto) for p in r.partes] == [
        (1, True, "TEXTO LIDO POR OCR"),
        (2, True, "TEXTO LIDO POR OCR"),
    ]
    assert visao.chamadas == 2


def test_pdf_digitalizado_sem_visao_alerta_sem_derrubar() -> None:
    r = Extrator().extrair_arquivo(ANEXO, pdf_digitalizado(), "application/pdf")
    assert "ocr_indisponivel" in r.alertas and "sem_texto" in r.alertas


def test_pdf_limite_de_paginas_ocr(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leitores, "MAX_PAGINAS_OCR", 1)
    visao = VisaoFalsa()
    r = Extrator(visao=visao).extrair_arquivo(ANEXO, pdf_digitalizado(3), "application/pdf")
    assert visao.chamadas == 1 and len(r.partes) == 1
    assert "paginas_nao_processadas" in r.alertas


def test_imagem_por_visao() -> None:
    r = Extrator(visao=VisaoFalsa()).extrair_arquivo(ANEXO, png(), "image/png")
    assert r.partes[0].ocr and r.extrator == "visao@1"


def test_imagem_sem_visao_e_falha_externa() -> None:
    with pytest.raises(ErroExtracao) as erro:
        Extrator().extrair_arquivo(ANEXO, png(), "image/jpeg")
    assert erro.value.codigo is CodigoErroExtracao.FALHA_EXTERNA


def test_docx_paragrafos_e_tabelas() -> None:
    r = Extrator().extrair_arquivo(ANEXO, docx(), TipoArquivo.DOCX.value)
    textos = [(p.texto, p.linha, p.celula) for p in r.partes]
    assert textos[0] == ("Solicito declaração de vínculo.", 1, None)
    assert textos[1] == ("Matrícula\t123456", 2, None)
    assert ("03/2026 | 1.234,56", 2, "tabela 1") in textos


def test_xlsx_referencia_de_celula_e_duplicadas() -> None:
    r = Extrator().extrair_arquivo(ANEXO, xlsx(), TipoArquivo.XLSX.value)
    assert r.partes[0].texto == "matricula: 123456; mes: 03/2026; valor: 10.5"
    assert r.partes[0].celula == "Dados!A2:C2" and r.partes[0].linha == 2
    assert r.partes[1].linha == 4
    assert "linhas_duplicadas" in r.alertas
    assert "valores_ausentes" not in r.alertas  # linha toda vazia é pulada, não é valor ausente


def test_xlsx_celula_vazia_gera_alerta_sem_inventar_valor() -> None:
    livro = Workbook()
    aba = livro.active
    aba.append(["matricula", "campo", "valor"])
    aba.append(["000456-7", "endereco", "Rua Ficticia 100"])
    aba.append(["000456-7", "telefone", None])
    buffer = io.BytesIO()
    livro.save(buffer)
    r = Extrator().extrair_arquivo(ANEXO, buffer.getvalue(), TipoArquivo.XLSX.value)
    assert "valores_ausentes" in r.alertas
    assert r.partes[1].texto == "matricula: 000456-7; campo: telefone"


def test_csv_separador_detectado_e_linha_do_arquivo() -> None:
    r = Extrator().extrair_arquivo(ANEXO, csv(), "text/csv; charset=utf-8")
    assert [(p.linha, p.texto) for p in r.partes] == [
        (2, "matricula: 123456; mes: 03/2026; banco: Banco PAN"),
        (3, "matricula: 654321; mes: 04/2026"),
    ]
    assert "linhas_duplicadas" not in r.alertas
    assert "valores_ausentes" in r.alertas  # banco vazio na linha 3 (RF03: ausências)


def test_csv_completo_nao_tem_valores_ausentes() -> None:
    conteudo = b"matricula,mes\n123456,03/2026\n654321,04/2026\n"
    r = Extrator().extrair_arquivo(ANEXO, conteudo, "text/csv")
    assert r.alertas == ()


def test_exemplos_da_banca_tem_ausencia_e_duplicidade() -> None:
    """Os arquivos de ``data/exemplos/`` têm um valor ausente (e o XLSX, uma linha repetida)."""
    pasta = Path(__file__).resolve().parents[2] / "data" / "exemplos"
    csv_bytes = (pasta / "dados_cadastrais_ficticios.csv").read_bytes()
    r_csv = Extrator().extrair_arquivo(ANEXO, csv_bytes, "text/csv")
    xlsx_bytes = (pasta / "dados_cadastrais_ficticios.xlsx").read_bytes()
    r_xlsx = Extrator().extrair_arquivo(ANEXO, xlsx_bytes, TipoArquivo.XLSX.value)
    assert tuple(r_csv.alertas) == ("valores_ausentes",)
    assert set(r_xlsx.alertas) == {"linhas_duplicadas", "valores_ausentes"}


def test_json_folhas_com_caminho_e_texto_cru() -> None:
    r = Extrator().extrair_arquivo(ANEXO, json_bytes(), "application/json")
    assert ("matricula: 123456", "$.servidor.matricula") in [(p.texto, p.celula) for p in r.partes]
    assert ("$.meses[0]") in [p.celula for p in r.partes]
    # T4 regra 7: sai cru; quem manda ao LLM mascara.
    assert any(CPF_FICTICIO in p.texto for p in r.partes)
    assert all(p.celula != "$.x" for p in r.partes)


def test_texto_por_linha() -> None:
    r = Extrator().extrair_arquivo(ANEXO, b"linha 1\n\n linha 3 ", "text/plain")
    assert [(p.linha, p.texto) for p in r.partes] == [(1, "linha 1"), (3, "linha 3")]


def test_audio_transcrito() -> None:
    t = Extrator(transcritor=TranscritorFalso()).transcrever_audio(ANEXO, wav(), "audio/wav", "a.wav")
    assert t.texto == "quero minha declaração" and t.modelo == "gpt-4o-mini-transcribe"
    assert t.anexo_id == ANEXO and len(t.sha256) == 64


# ------------------------------------------------------------------ erros sem derrubar


@pytest.mark.parametrize(
    ("conteudo", "tipo"),
    [
        (b"%PDF-1.4 corrompido", "application/pdf"),
        (b"nao e zip", TipoArquivo.DOCX.value),
        (b"nao e zip", TipoArquivo.XLSX.value),
        (b"{invalido", "application/json"),
        (b"\xff\xfe\x00", "application/json"),
        (b"", "text/plain"),
        (b"x", "application/x-msdownload"),
        (b"x", "audio/mpeg"),
    ],
)
def test_arquivo_invalido_vira_erro_tipado(conteudo: bytes, tipo: str) -> None:
    with pytest.raises(ErroExtracao) as erro:
        Extrator().extrair_arquivo(ANEXO, conteudo, tipo)
    assert erro.value.codigo is CodigoErroExtracao.ARQUIVO_INVALIDO


def test_erro_nao_vaza_conteudo(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)
    with pytest.raises(ErroExtracao) as erro:
        Extrator().extrair_arquivo(ANEXO, f'{{"cpf": "{CPF_FICTICIO}"'.encode(), "application/json")
    assert CPF_FICTICIO not in str(erro.value)
    assert CPF_FICTICIO not in caplog.text


def test_pdf_com_senha_e_invalido() -> None:
    doc = pymupdf.Document()
    doc.new_page().insert_text((72, 72), "segredo")
    protegido = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x", owner_pw="y")
    with pytest.raises(ErroExtracao) as erro:
        Extrator().extrair_arquivo(ANEXO, protegido, "application/pdf")
    assert erro.value.codigo is CodigoErroExtracao.ARQUIVO_INVALIDO


def test_arquivo_grande_demais() -> None:
    with pytest.raises(ErroExtracao):
        Extrator().extrair_arquivo(ANEXO, b"a" * (4 * 1024 * 1024 + 1), "text/plain")


def test_bomba_de_zip_recusada(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(leitores, "MAX_DESCOMPACTADO_BYTES", 10)
    with pytest.raises(ErroExtracao):
        Extrator().extrair_arquivo(ANEXO, docx(), TipoArquivo.DOCX.value)


def test_docx_com_dtd_recusado() -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        z.writestr("word/document.xml", '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>')
    with pytest.raises(ErroExtracao) as erro:
        Extrator().extrair_arquivo(ANEXO, buffer.getvalue(), TipoArquivo.DOCX.value)
    assert erro.value.codigo is CodigoErroExtracao.ARQUIVO_INVALIDO


def test_falha_do_ocr_e_falha_externa() -> None:
    with pytest.raises(ErroExtracao) as erro:
        Extrator(visao=VisaoFalsa(erro=ErroExtracao(CodigoErroExtracao.FALHA_EXTERNA, "x"))).extrair_arquivo(
            ANEXO, png(), "image/png"
        )
    assert erro.value.codigo is CodigoErroExtracao.FALHA_EXTERNA


def test_prazo_esgotado() -> None:
    tempos = iter([0.0, 100.0, 100.0])
    extrator = Extrator(visao=VisaoFalsa(), prazo_s=60, relogio=lambda: next(tempos))
    with pytest.raises(ErroExtracao) as erro:
        extrator.extrair_arquivo(ANEXO, pdf_digitalizado(), "application/pdf")
    assert erro.value.codigo is CodigoErroExtracao.TEMPO_ESGOTADO


def test_limite_de_caracteres(monkeypatch: pytest.MonkeyPatch) -> None:
    from seplag_ia.ia.extracao import extrator as mod

    monkeypatch.setattr(mod, "MAX_CARACTERES", 10)
    r = Extrator().extrair_arquivo(ANEXO, b"12345678\nabcdefgh\n", "text/plain")
    assert len(r.partes) == 1 and "paginas_nao_processadas" in r.alertas


def test_audio_erros() -> None:
    with pytest.raises(ErroExtracao) as sem:
        Extrator().transcrever_audio(ANEXO, wav(), "audio/wav")
    assert sem.value.codigo is CodigoErroExtracao.FALHA_EXTERNA
    with pytest.raises(ErroExtracao) as nao_audio:
        Extrator(transcritor=TranscritorFalso()).transcrever_audio(ANEXO, b"x", "application/pdf")
    assert nao_audio.value.codigo is CodigoErroExtracao.ARQUIVO_INVALIDO
    with pytest.raises(ErroExtracao) as falha:
        Extrator(transcritor=TranscritorFalso(erro=RuntimeError("boom"))).transcrever_audio(
            ANEXO, wav(), "audio/wav"
        )
    assert falha.value.codigo is CodigoErroExtracao.FALHA_EXTERNA


# ------------------------------------------------------------------ idempotência (RN05)


def test_mesmo_arquivo_nao_e_reprocessado() -> None:
    visao, stt = VisaoFalsa(), TranscritorFalso()
    extrator = Extrator(visao=visao, transcritor=stt)
    a = extrator.extrair_arquivo(uuid4(), png(), "image/png")
    b = extrator.extrair_arquivo(uuid4(), png(), "image/png")
    assert visao.chamadas == 1 and a.partes == b.partes and a.anexo_id != b.anexo_id
    extrator.transcrever_audio(ANEXO, wav(), "audio/wav")
    extrator.transcrever_audio(ANEXO, wav(), "audio/wav")
    assert stt.chamadas == 1


# ------------------------------------------------------------------ adaptadores OpenAI (SDK falso)


class _SdkFalso:
    def __init__(
        self, *, erro_chat: Exception | None = None, erros_audio: list[Exception] | None = None
    ) -> None:
        self.pedidos: list[dict] = []
        self._erro_chat = erro_chat
        self._erros_audio = list(erros_audio or [])
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._chat))
        self.audio = SimpleNamespace(transcriptions=SimpleNamespace(create=self._audio))

    def _chat(self, **kw: object) -> object:
        self.pedidos.append(kw)
        if self._erro_chat:
            raise self._erro_chat
        msg = SimpleNamespace(content="Matrícula 123456")
        return SimpleNamespace(
            choices=[SimpleNamespace(message=msg)],
            usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=10),
        )

    def _audio(self, **kw: object) -> object:
        self.pedidos.append(kw)
        if self._erros_audio:
            raise self._erros_audio.pop(0)
        return SimpleNamespace(text=" olá ", usage=None)


def test_visao_openai_envia_imagem_e_registra_custo() -> None:
    sdk, reg = _SdkFalso(), RegistradorMemoria()
    assert VisaoOpenAI(sdk, registrador=reg).ler_imagem(b"\x89PNG", "image/png") == "Matrícula 123456"
    conteudo = sdk.pedidos[0]["messages"][1]["content"]
    assert conteudo[1]["image_url"]["url"].startswith("data:image/png;base64,")
    registro = reg.registros[0]
    assert registro.operacao == "ocr" and registro.prompt_nome == "ocr_documento"
    assert registro.tokens_entrada == 1000 and registro.custo_usd is not None and registro.sucesso


def test_visao_openai_falha_registrada() -> None:
    reg = RegistradorMemoria()
    with pytest.raises(ErroExtracao) as erro:
        VisaoOpenAI(_SdkFalso(erro_chat=TimeoutError()), registrador=reg).ler_imagem(b"x", "image/png")
    assert erro.value.codigo is CodigoErroExtracao.FALHA_EXTERNA
    assert reg.registros[0].sucesso is False and reg.registros[0].erro_tipo == "TimeoutError"


def test_transcritor_openai_usa_reserva() -> None:
    sdk, reg = _SdkFalso(erros_audio=[RuntimeError("modelo indisponível")]), RegistradorMemoria()
    texto, duracao, modelo = TranscritorOpenAI(sdk, registrador=reg).transcrever(wav(1.0), "a.wav")
    assert (texto, duracao, modelo) == ("olá", 1.0, "whisper-1")
    assert [p["model"] for p in sdk.pedidos] == ["gpt-4o-mini-transcribe", "whisper-1"]
    assert [r.sucesso for r in reg.registros] == [False, True]
    assert reg.registros[1].custo_usd is None  # desconhecido, nunca 0


def test_transcritor_openai_todos_falham() -> None:
    sdk = _SdkFalso(erros_audio=[RuntimeError(), RuntimeError()])
    with pytest.raises(ErroExtracao):
        TranscritorOpenAI(sdk, registrador=RegistradorMemoria()).transcrever(b"x", "a.mp3")
    with pytest.raises(ValueError):
        TranscritorOpenAI(sdk, modelos=())


def test_duracao_wav() -> None:
    assert duracao_wav(wav(0.25)) == 0.25
    assert duracao_wav(b"nao e wav") is None
