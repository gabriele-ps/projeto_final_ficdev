"""Testes da #281: conteúdo dos anexos no ``dados_extraidos`` do dicionário, com origem (RF03).

Sem LLM real (extratores locais e ``VisaoFalsa``). Dados fictícios.
"""

from __future__ import annotations

import io
import json
import logging
from uuid import UUID, uuid4

import pymupdf
import pytest
from openpyxl import Workbook

from seplag_ia.dominio.contratos import CodigoServico, DicionarioResposta, projetar_publico
from seplag_ia.ia.extracao import Extrator
from seplag_ia.ia.extracao.modelos import ParteExtraida, TextoExtraido, TipoArquivo
from seplag_ia.ia.solicitacao import EntradaDicionario, gerar_dicionario
from seplag_ia.ia.solicitacao.registros import (
    MAX_CARACTERES_REGISTRO,
    MAX_REGISTROS_POR_ANEXO,
    registros_de_anexos,
)

CPF = "123.456.789-09"
SHA = "b" * 64


def _csv() -> bytes:
    return b"mes;banco\n03/2026;Banco PAN\n04/2026;BMG\n"


def _xlsx() -> bytes:
    livro = Workbook()
    aba = livro.active
    aba.title = "Dados"
    aba.append(["mes", "valor"])
    aba.append(["03/2026", 10.5])
    buffer = io.BytesIO()
    livro.save(buffer)
    return buffer.getvalue()


def _pdf() -> bytes:
    doc = pymupdf.Document()
    for i in (1, 2):
        doc.new_page().insert_text((72, 72), f"Comprovante de endereco ficticio pagina {i}.")
    return doc.tobytes()


def _pdf_digitalizado() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 40, 40), False)
    pix.clear_with(200)
    doc = pymupdf.Document()
    doc.new_page().insert_image(pymupdf.Rect(0, 0, 200, 200), stream=pix.tobytes("png"))
    return doc.tobytes()


def _json() -> bytes:
    return json.dumps({"servidor": {"lotacao": "SEPLAG", "cpf": CPF}}).encode()


class VisaoFalsa:
    def ler_imagem(self, imagem: bytes, mime: str) -> str:
        return "Rua Ficticia, 100 - Cuiaba"


def _extrair(conteudo: bytes, tipo: TipoArquivo, extrator: Extrator | None = None) -> TextoExtraido:
    return (extrator or Extrator()).extrair_arquivo(uuid4(), conteudo, tipo.value)


def _anexo(*textos: str, tipo: TipoArquivo = TipoArquivo.TEXTO) -> TextoExtraido:
    partes = tuple(ParteExtraida(texto=t) for t in textos)
    return TextoExtraido(
        anexo_id=uuid4(),
        sha256=SHA,
        tipo=tipo,
        extrator="texto@1",
        partes=partes,
        total_caracteres=sum(len(t) for t in textos),
    )


def test_csv_registra_linha_do_arquivo() -> None:
    anexo = _extrair(_csv(), TipoArquivo.CSV)
    registros = registros_de_anexos([anexo])
    assert list(registros) == ["anexo_1_registro_1", "anexo_1_registro_2"]
    segundo = registros["anexo_1_registro_2"]
    assert segundo.valor == "mes: 04/2026; banco: BMG"
    assert segundo.origem.arquivo_id == str(anexo.anexo_id)
    assert segundo.origem.linha == 3 and segundo.origem.pagina is None


def test_xlsx_registra_linha_e_celulas() -> None:
    registro = registros_de_anexos([_extrair(_xlsx(), TipoArquivo.XLSX)])["anexo_1_registro_1"]
    assert registro.valor == "mes: 03/2026; valor: 10.5"
    assert registro.origem.linha == 2 and registro.origem.celula == "Dados!A2:B2"


def test_pdf_registra_pagina() -> None:
    registros = registros_de_anexos([_extrair(_pdf(), TipoArquivo.PDF)])
    assert [r.origem.pagina for r in registros.values()] == [1, 2]
    assert "pagina 2" in registros["anexo_1_registro_2"].valor


def test_pdf_digitalizado_por_ocr_registra_pagina() -> None:
    anexo = _extrair(_pdf_digitalizado(), TipoArquivo.PDF, Extrator(visao=VisaoFalsa()))
    registro = registros_de_anexos([anexo])["anexo_1_registro_1"]
    assert registro.valor == "Rua Ficticia, 100 - Cuiaba" and registro.origem.pagina == 1


def test_json_registra_caminho_e_mascara_cpf() -> None:
    registros = registros_de_anexos([_extrair(_json(), TipoArquivo.JSON)])
    por_caminho = {r.origem.celula: r.valor for r in registros.values()}
    assert por_caminho["$.servidor.lotacao"] == "lotacao: SEPLAG"
    assert CPF not in por_caminho["$.servidor.cpf"]
    assert "789" not in por_caminho["$.servidor.cpf"]


def test_audio_so_com_arquivo_e_numeracao_por_anexo() -> None:
    a1, audio = _anexo("primeiro"), _anexo("quero minha declaração", tipo=TipoArquivo.WAV)
    registros = registros_de_anexos([a1, audio])
    registro = registros["anexo_2_registro_1"]
    assert registro.valor == "quero minha declaração"
    assert registro.origem.model_dump(exclude_none=True) == {"arquivo_id": str(audio.anexo_id)}


def test_limites_de_tamanho_e_quantidade_e_parte_vazia_fora() -> None:
    longo = "palavra " * 200
    textos = ["  ", longo, *(f"linha {i}" for i in range(MAX_REGISTROS_POR_ANEXO + 5))]
    registros = registros_de_anexos([_anexo(*textos)])
    assert len(registros) == MAX_REGISTROS_POR_ANEXO
    primeiro = registros["anexo_1_registro_1"].valor
    assert isinstance(primeiro, str)
    assert len(primeiro) <= MAX_CARACTERES_REGISTRO and primeiro.endswith("…")
    assert "  " not in primeiro


def test_sem_anexos_nao_ha_registros() -> None:
    assert registros_de_anexos([]) == {}


def test_dicionario_traz_registros_e_resposta_publica_nao(caplog: pytest.LogCaptureFixture) -> None:
    csv, pdf = _extrair(_csv(), TipoArquivo.CSV), _extrair(_pdf(), TipoArquivo.PDF)
    entrada = EntradaDicionario(
        protocolo="SEPLAG-2026-000281",
        servico=CodigoServico.SEP08,
        descricao="Quero conferir minha consignação. Matrícula 123456.",
        execucao_id="exec-281",
        extraidos=[csv, pdf],
    )
    with caplog.at_level(logging.DEBUG):
        d = gerar_dicionario(entrada).dicionario
    dados = d.dados_extraidos
    assert dados["matricula"].valor  # campos continuam no mesmo lugar
    assert dados["anexo_1_registro_1"].origem.arquivo_id == str(csv.anexo_id)
    assert dados["anexo_2_registro_2"].origem.pagina == 2
    assert UUID(dados["anexo_2_registro_1"].origem.arquivo_id or "") == pdf.anexo_id
    # O contrato aceita (JSON Schema e Pydantic) e a projeção pública não leva os registros.
    DicionarioResposta.model_validate(d.model_dump(mode="json"))
    assert "dados_extraidos" not in d.campos_publicos
    publico = json.dumps(projetar_publico(d), ensure_ascii=False)
    assert "dados_extraidos" not in publico and "Banco PAN" not in publico
    assert "endereco ficticio" not in publico
    assert all("Banco PAN" not in r.getMessage() for r in caplog.records)
