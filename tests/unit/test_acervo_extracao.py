"""Extração de texto do acervo, com arquivos fictícios gerados em memória."""

from __future__ import annotations

import io
import json
import time
import zipfile

import openpyxl
import pymupdf
import pytest

from seplag_ia.dados.pipelines.acervo import extracao
from seplag_ia.dados.pipelines.acervo.download import (
    MIME_CSV,
    MIME_DOCX,
    MIME_HTML,
    MIME_JSON,
    MIME_ODT,
    MIME_PDF,
    MIME_XLSX,
)
from seplag_ia.dados.pipelines.acervo.extracao import extrair
from seplag_ia.dados.pipelines.acervo.modelos import ErroAcervo

ARTIGO = "Art. 1º Fica instituída a avaliação anual do servidor fictício."
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
DOCTYPE = '<!DOCTYPE x [<!ENTITY a "aaaa">]>'


def _texto(conteudo: bytes, mime: str) -> str:
    (pagina,) = extrair(conteudo, mime).paginas
    assert pagina.numero == 1
    return pagina.texto


def _motivo(conteudo: bytes, mime: str) -> str:
    with pytest.raises(ErroAcervo) as erro:
        extrair(conteudo, mime)
    assert erro.value.etapa == "extracao"
    return erro.value.motivo


def _pdf(*paginas: str, **opcoes: object) -> bytes:
    with pymupdf.Document() as doc:
        for texto in paginas:
            pagina = doc.new_page()
            if texto:
                pagina.insert_textbox((50, 50, 550, 700), texto)
        return doc.tobytes(**opcoes)


def _zip(arquivos: dict[str, str]) -> bytes:
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote:
        for nome, texto in arquivos.items():
            pacote.writestr(nome, texto)
    return saida.getvalue()


def _docx(corpo: str, prefixo: str = "", principal: str = "word/document.xml", **extras: str) -> bytes:
    relacao = f'<Relationships><Relationship Type="x/officeDocument" Target="{principal}"/></Relationships>'
    documento = f"{prefixo}<w:document {W}><w:body>{corpo}</w:body></w:document>"
    return _zip({"_rels/.rels": relacao, principal: documento} | extras)


def _p(texto: str) -> str:
    return f"<w:p><w:pPr><w:tabs><w:tab/></w:tabs></w:pPr><w:r><w:t>{texto}</w:t></w:r></w:p>"


def _odt(corpo: str, **extras: str) -> bytes:
    ns = 'xmlns:office="urn:o" xmlns:text="urn:t" xmlns:table="urn:b"'
    texto = f"<office:body><office:text>{corpo}</office:text></office:body>"
    raiz = f"<office:document-content {ns}>{texto}</office:document-content>"
    return _zip({"content.xml": raiz} | extras)


def _xlsx(**abas: list[list[object]]) -> bytes:
    pasta = openpyxl.Workbook()
    pasta.remove(pasta.active)
    for nome, linhas in abas.items():
        aba = pasta.create_sheet(nome)
        for linha in linhas:
            aba.append(linha)
    saida = io.BytesIO()
    pasta.save(saida)
    return saida.getvalue()


# --- PDF


def test_pdf_preserva_paginas_linhas_e_acentos():
    resultado = extrair(_pdf(f"{ARTIGO}\n§ 1º A exceção é do órgão.\nI - férias;", "Art. 2º " * 10), MIME_PDF)
    assert resultado.extrator == "pdf-pymupdf@1"
    assert [p.numero for p in resultado.paginas] == [1, 2]
    assert resultado.paginas[0].texto == f"{ARTIGO}\n§ 1º A exceção é do órgão.\nI - férias;"


def test_pdf_misto_mantem_numeracao_e_pagina_curta():
    resultado = extrair(_pdf("ANEXO I", "", ARTIGO, ""), MIME_PDF)
    assert [p.numero for p in resultado.paginas] == [1, 3]


def test_pdf_nao_intercala_colunas():
    with pymupdf.Document() as doc:
        pagina = doc.new_page()
        pagina.insert_textbox((50, 50, 280, 300), "Art. 1º primeira\nesquerda dois\nesquerda três")
        pagina.insert_textbox((310, 50, 550, 300), "Art. 2º direita\ndireita dois")
        texto = _texto(doc.tobytes(), MIME_PDF)
    assert texto.index("esquerda três") < texto.index("Art. 2º")


@pytest.mark.parametrize("paginas", [("", ""), ("1", "2", "3")])
def test_pdf_digitalizado_sem_texto(paginas):
    assert _motivo(_pdf(*paginas), MIME_PDF) == "sem_texto"


def test_pdf_com_senha():
    opcoes = {"encryption": pymupdf.PDF_ENCRYPT_AES_256, "owner_pw": "dono"}
    assert _motivo(_pdf(ARTIGO, user_pw="abrir", **opcoes), MIME_PDF) == "protegido_por_senha"
    assert ARTIGO in _texto(_pdf(ARTIGO, **opcoes), MIME_PDF)  # só restringe impressão e edição


def test_pdf_com_paginas_demais(monkeypatch):
    monkeypatch.setattr(extracao, "LIMITE_PAGINAS", 1)
    assert _motivo(_pdf(ARTIGO, ARTIGO), MIME_PDF) == "muito_grande"


# --- HTML


@pytest.fixture
def html_curto(monkeypatch):
    """Aceita os exemplos de poucas palavras dos testes que conferem só a leitura das tags."""
    monkeypatch.setattr(extracao, "MINIMO_ALFANUMERICOS_HTML", 1)


@pytest.mark.parametrize(
    "corpo",
    [
        "<a href='#c'>Pular para o conteúdo principal</a> [1]<div id='root'></div>",
        "<p>Menu</p><p>Macroprocesso</p><p>Em construção</p>",
        "<form><p>CPF:</p><input><p>Nº. Protocolo:</p><input></form>",
        f"<p>{'a1 ' * 49}b</p>",  # 99
    ],
)
def test_html_com_pouco_texto(corpo):
    assert _motivo(f"<html><body>{corpo}</body></html>".encode(), MIME_HTML) == "pouco_texto"


def test_html_no_limite_de_texto():
    assert _texto(f"<p>{'a1 ' * 50}</p>".encode(), MIME_HTML)  # 100


@pytest.mark.usefixtures("html_curto")
def test_html_so_conteudo():
    html = f"""<html><head><title>Portal</title><style>p{{}}</style><script>var x="<p>js</p>";</script></head>
    <body><header>Topo</header><nav><ul><li>Menu</li></ul></nav>
    <form id="aspnetForm"><label>Busca</label><select><option>Opção</option></select>
    <article><header><h1>Férias</h1></header><p>{ARTIGO.replace("Fica ", "Fica <b>")}</b></p>
    <ul><li>I - ofício;</li><li>II - prazo &lt; 5 dias.</li></ul>linha um<br>linha dois</article></form>
    <footer>Rodapé</footer></body></html>"""
    assert _texto(html.encode(), MIME_HTML) == (
        f"Férias\n\n{ARTIGO}\n\nI - ofício;\n\nII - prazo < 5 dias.\n\nlinha um\nlinha dois"
    )


@pytest.mark.usefixtures("html_curto")
def test_html_tabela_de_dados_e_de_diagramacao():
    dados = "<table><tr><th>Classe<th>Valor<tr><td><p>A</p></td><td>R$ 1.234,50</td></table>"
    assert _texto(dados.encode(), MIME_HTML) == "Classe | Valor\n\nA | R$ 1.234,50"
    artigos = "".join(f"<p>Art. {n}º</p>" for n in range(1, 9))
    pagina = f"<table><tr><td>Menu</td><td>{artigos}{dados}</td></tr></table>"
    texto = _texto(pagina.encode(), MIME_HTML)
    assert "Art. 1º\n\nArt. 2º" in texto
    assert "A | R$ 1.234,50" in texto


@pytest.mark.parametrize(
    "html",
    [
        f"<nav>Menu<p>{ARTIGO}",
        f"<header>Topo<main><p>{ARTIGO}</main>",
        f"</div></table></td><p>{ARTIGO}</span>",
        f"<table><tr><td></div>{ARTIGO}",
        f"<table>{ARTIGO}<tr><td>x</table>",
        f"<nav/><script/>{ARTIGO}",
        f"<p>a<!-- aberto <p>{ARTIGO}</p>",
        f"<p>{ARTIGO}</p><a href=",
        f"<![foo]><p>{ARTIGO}</p>",
        f"<p>{ARTIGO}</p><![endif",
    ],
)
@pytest.mark.usefixtures("html_curto")
def test_html_malformado_nao_perde_texto(html):
    assert ARTIGO in _texto(html.encode(), MIME_HTML)


@pytest.mark.parametrize(
    ("codificacao", "meta"),
    [
        ("iso-8859-1", '<meta charset="iso-8859-1">'),
        ("iso-8859-1", ""),
        ("iso-8859-1", '<meta charset="utf-8">'),
        ("utf-8", '<meta http-equiv="Content-Type" content="text/html; charset=iso-8859-1">'),
        ("iso-8859-2", "<meta charset='iso-8859-2'>"),
        ("utf-16", ""),
    ],
)
@pytest.mark.usefixtures("html_curto")
def test_html_charset(codificacao, meta):
    texto = "Seção, órgão e situação" if codificacao != "iso-8859-2" else "Łódź"
    assert _texto(f"{meta}<p>{texto}</p>".encode(codificacao), MIME_HTML) == texto


@pytest.mark.usefixtures("html_curto")
def test_html_utf8_com_um_byte_ruim_continua_utf8():
    assert "Seção órgão" in _texto("<p>Seção órgão ação útil é ê í ó ú à</p>".encode() + b"\xff", MIME_HTML)


@pytest.mark.usefixtures("html_curto")
def test_html_exportado_do_word():
    html = (
        "<!--[if gte mso 9]><xml><w:x>lixo</w:x></xml><![endif]-->"
        "<p class=MsoNormal><![if !supportLists]>I - <![endif]>Órgão<o:p></o:p></p>"
    )
    assert _texto(html.encode("cp1252"), MIME_HTML) == "I - Órgão"


def test_html_vazio():
    assert (
        _motivo(b"<html><script>montar('app')</script><div id='root'></div></html>", MIME_HTML) == "sem_texto"
    )


# --- DOCX e ODT


def test_docx_paragrafos_tabelas_e_notas():
    tabela = (
        f"<w:tbl><w:tr><w:tc>{_p('Órgão')}</w:tc><w:tc>{_p('Vagas')}</w:tc></w:tr>"
        f"<w:tr><w:tc>{_p('SEPLAG')}</w:tc><w:tc>{_p('10')}</w:tc></w:tr></w:tbl>"
    )
    removido = "<w:p><w:moveFrom><w:r><w:t>movido</w:t></w:r></w:moveFrom></w:p>"
    quebra = "<w:p><w:r><w:t>Art. </w:t></w:r><w:r><w:t>2º</w:t><w:br/><w:t>fim</w:t></w:r></w:p>"
    conteudo = _docx(
        _p(ARTIGO) + tabela + removido + quebra,
        principal="word/document2.xml",
        **{"word/footnotes.xml": f"<w:footnotes {W}><w:footnote>{_p('Nota')}</w:footnote></w:footnotes>"},
    )
    assert _texto(conteudo, MIME_DOCX) == f"{ARTIGO}\n\nÓrgão | Vagas\n\nSEPLAG | 10\n\nArt. 2º\nfim\n\nNota"


def test_odt_titulos_listas_tabelas_e_notas():
    corpo = (
        "<text:tracked-changes><text:p>apagado</text:p></text:tracked-changes>"
        "<text:h>Capítulo<text:s text:c='2'/>I</text:h>"
        "<text:p>Art. 1º <text:span>Férias</text:span><text:note><text:note-citation>1</text:note-citation>"
        "<text:note-body><text:p>Nota</text:p></text:note-body></text:note> do servidor.</text:p>"
        "<text:list><text:list-item><text:p>I - ofício</text:p></text:list-item></text:list>"
        "<table:table><table:table-row><table:table-cell><text:p>A</text:p></table:table-cell>"
        "<table:table-cell><text:p>10</text:p></table:table-cell></table:table-row></table:table>"
    )
    assert _texto(_odt(corpo), MIME_ODT) == (
        "Capítulo I\n\nArt. 1º Férias1 do servidor.\n\nI - ofício\n\nA | 10\n\nNota"
    )


def test_protegidos_por_senha():
    ole = b"\xd0\xcf\x11\xe0" + "EncryptedPackage".encode("utf-16-le")
    assert _motivo(ole, MIME_DOCX) == _motivo(ole, MIME_XLSX) == "protegido_por_senha"
    manifesto = {"META-INF/manifest.xml": "<m><encryption-data/></m>"}
    assert _motivo(_odt("", **manifesto), MIME_ODT) == "protegido_por_senha"


# --- Segurança


def test_xml_com_doctype_ou_profundo_demais():
    assert _motivo(_docx(_p("&a;"), prefixo=DOCTYPE), MIME_DOCX) == "xml_inseguro"
    assert _motivo(_docx("<w:p>" * 5000 + "</w:p>" * 5000), MIME_DOCX) == "xml_inseguro"
    assert _motivo(_zip({"content.xml": DOCTYPE + "<x/>"}), MIME_ODT) == "xml_inseguro"
    assert _motivo(_zip({"xl/workbook.xml": DOCTYPE + "<x/>"}), MIME_XLSX) == "xml_inseguro"


def test_zip_bomb(monkeypatch):
    bomba = _docx(_p("a" * 2_000_000))
    assert len(bomba) < 10_000
    monkeypatch.setattr(extracao, "LIMITE_DESCOMPACTADO", 1_000_000)
    assert _motivo(bomba, MIME_DOCX) == "muito_grande"


@pytest.mark.usefixtures("html_curto")
@pytest.mark.parametrize("trecho", ["<!--", "<a", "</a"])
def test_html_com_marcacao_aberta_repetida_nao_trava(trecho):
    inicio = time.perf_counter()
    assert ARTIGO in _texto((f"<p>{ARTIGO}</p>" + trecho * 200_000).encode(), MIME_HTML)
    assert time.perf_counter() - inicio < 10  # sem o escape, passa de minutos


@pytest.mark.parametrize("limite", ["LIMITE_CELULAS", "LIMITE_TEXTO"])
def test_planilha_grande_demais(monkeypatch, limite):
    conteudo = _xlsx(A=[["texto", "texto"]] * 10, B=[["texto", "texto"]] * 10)
    monkeypatch.setattr(extracao, limite, 40)
    assert _motivo(conteudo, MIME_XLSX) == "muito_grande"


# --- Planilhas e dados


def test_xlsx_recusa_doctype_em_aba_com_outra_extensao():
    """O openpyxl segue as relações: uma aba em .bin é lida como XML do mesmo jeito."""
    partes = {}
    with zipfile.ZipFile(io.BytesIO(_xlsx(A=[["texto"]]))) as pacote:
        for nome in pacote.namelist():
            dados = pacote.read(nome).decode().replace("sheet1.xml", "sheet1.bin")
            if nome.endswith("sheet1.xml"):
                nome, dados = nome.replace(".xml", ".bin"), DOCTYPE + dados[dados.index("<worksheet") :]
            partes[nome] = dados
    assert _motivo(_zip(partes), MIME_XLSX) == "xml_inseguro"
    partes["xl/worksheets/sheet1.bin"] = partes["xl/worksheets/sheet1.bin"].removeprefix(DOCTYPE)
    assert extrair(_zip(partes | {"xl/media/imagem.png": "nao e xml"}), MIME_XLSX).paginas


def test_xlsx_uma_pagina_por_aba():
    conteudo = _xlsx(
        Órgãos=[["Sigla", "Nome"], ["SEPLAG", None], [None, 2.5]], Vazia=[], Vagas=[["Ação", 10]]
    )
    resultado = extrair(conteudo, MIME_XLSX)
    assert [(p.numero, p.texto) for p in resultado.paginas] == [
        (1, "Órgãos\n\nSigla | Nome\nSEPLAG\n | 2.5"),
        (3, "Vagas\n\nAção | 10"),
    ]


def test_csv_separadores_e_latin1():
    conteudo = 'Órgão;Valor\n"SEPLAG; sede";1.234,50\nOuvidoria;2,00\n'.encode("latin-1")
    assert _texto(conteudo, MIME_CSV) == "Órgão | Valor\nSEPLAG; sede | 1.234,50\nOuvidoria | 2,00"
    assert _texto(b"a,b\n1,2\n", MIME_CSV) == "a | b\n1 | 2"


def test_json_limpa_o_html_de_dentro_dos_textos():
    dados = [
        {
            "pergunta": "Como consulto o serviço fictício?",
            "resposta": '<p style="x">A solicita&ccedil;&atilde;o &eacute;<br />\nfeita em <b>7 dias</b>.</p>'
            "<ul><li>RG</li></ul>",
        }
    ]
    texto = _texto(json.dumps(dados).encode(), MIME_JSON)
    assert "A solicitação é\nfeita em 7 dias." in texto.replace("\n\n", "\n")
    assert "RG" in texto
    assert "<" not in texto and "&" not in texto


def test_json_sem_tag_conhecida_fica_como_esta():
    dados = {"regra": "a < b e c > d", "modelo": "use <protocolo> &amp; data"}
    texto = _texto(json.dumps(dados).encode(), MIME_JSON)
    assert "a < b e c > d" in texto
    assert "use <protocolo> &amp; data" in texto


def test_json_legivel_sem_alterar_valores():
    itens = '[{"valor": 1234.50, "ativo": true}, {"valor": null}]'
    dados = f'{{"órgão": "S\\u00e3o", "itens": {itens}, "n": ["a", "b"]}}'
    assert _texto(dados.encode(), MIME_JSON) == (
        "órgão: São\nitens:\n  valor: 1234.50\n  ativo: true\n\n  valor:\n\nn:\n  a\n  b"
    )


def test_remove_o_que_o_postgres_recusa():
    texto = _texto(json.dumps({"a": "x\x00y\ud800z"}).encode(), MIME_JSON)
    assert texto == "a: xyz"
    texto.encode("utf-8")


# --- Falhas comuns


@pytest.mark.parametrize("mime", [MIME_PDF, MIME_DOCX, MIME_ODT, MIME_XLSX, MIME_JSON])
@pytest.mark.parametrize("conteudo", [b"", b"lixo", b"<html><p>pagina de erro 404</p></html>", b"PK\x03\x04"])
def test_conteudo_que_nao_e_do_tipo(conteudo, mime):
    assert _motivo(conteudo, mime) == "corrompido"


@pytest.mark.parametrize("mime", ["", "image/png", "application/msword"])
def test_tipo_nao_suportado(mime):
    assert _motivo(b"x", mime) == "tipo_nao_suportado"


def test_arquivo_grande_demais(monkeypatch):
    monkeypatch.setattr(extracao, "LIMITE_ARQUIVO", 10)
    assert _motivo(b"a" * 11, MIME_CSV) == "muito_grande"
