"""Extração do texto dos arquivos do acervo, por página.

O texto alimenta o chunking (artigo, parágrafo, inciso) e a conferência dos trechos
literais. Por isso não há correção nem resumo: só se removem caracteres de controle,
espaços no fim das linhas e linhas em branco repetidas. Uma linha em branco separa
parágrafos; as células de uma linha de tabela são separadas por `` | ``.

Os arquivos vêm da internet e não são confiáveis: há limites de tamanho, de
descompactação e de células, e XML com DTD é recusado.
"""

from __future__ import annotations

import codecs
import contextlib
import csv
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, time
from html.parser import HTMLParser
from typing import Any
from xml.parsers import expat

import openpyxl
import pymupdf

from seplag_ia.dados.pipelines.acervo.download import (
    MIME_CSV,
    MIME_DOCX,
    MIME_HTML,
    MIME_JSON,
    MIME_ODT,
    MIME_PDF,
    MIME_XLSX,
)
from seplag_ia.dados.pipelines.acervo.modelos import ErroAcervo, Pagina, TextoExtraido

LIMITE_ARQUIVO = 100_000_000
LIMITE_DESCOMPACTADO = 200_000_000
LIMITE_XML = 50_000_000
LIMITE_TEXTO = 20_000_000
LIMITE_ENTRADAS_ZIP = 10_000
LIMITE_PAGINAS = 5_000
LIMITE_CELULAS = 2_000_000
PROFUNDIDADE_XML = 200
PROFUNDIDADE_JSON = 100
PROFUNDIDADE_TABELAS = 20

# Abaixo disto em todas as páginas, o PDF só tem numeração ou ruído sobre imagem.
MINIMO_ALFANUMERICOS_PDF = 30
# Abaixo disto, a página HTML só tem menu, formulário ou aviso: o conteúdo é montado por JavaScript
# ou não existe. Nos lotes reais, essas têm até 36, e a menor página útil, 226.
MINIMO_ALFANUMERICOS_HTML = 100
# Célula com mais linhas que isto é diagramação da página, não dado tabular.
MAXIMO_LINHAS_CELULA = 5

_Paginas = Iterable[tuple[int, str]]


def extrair(conteudo: bytes, mime: str) -> TextoExtraido:
    """Extrai o texto de um arquivo do acervo.

    ``mime`` é um dos ``MIME_*`` de ``download``. Só entram no resultado páginas com alguma
    letra ou número, sempre com o número original.

    PDF sem texto: é recusado quando nenhuma página chega a 30 letras ou números, o que
    cobre digitalizações que só têm a numeração como texto. Se ao menos uma página
    chega, todas as que têm algum texto são devolvidas.

    HTML com menos de 100 letras ou números também é recusado (``pouco_texto``).

    Levanta ``ErroAcervo`` com etapa ``extracao`` e um destes motivos:

    - ``tipo_nao_suportado``: não há extrator para o MIME;
    - ``sem_texto``: arquivo vazio de texto ou PDF digitalizado;
    - ``pouco_texto``: página HTML só com menu, formulário ou aviso;
    - ``corrompido``: o conteúdo não pôde ser lido como o tipo informado;
    - ``protegido_por_senha``: PDF, DOCX, XLSX ou ODT cifrado;
    - ``muito_grande``: passou de um dos limites de tamanho, páginas, células ou texto;
    - ``xml_inseguro``: XML com DOCTYPE ou aninhamento excessivo.
    """
    if mime not in _EXTRATORES:
        raise _erro("tipo_nao_suportado", f"Não há extrator para o tipo {mime or 'vazio'}.")
    extrator, funcao = _EXTRATORES[mime]
    _limitar(len(conteudo), LIMITE_ARQUIVO, "bytes no arquivo")
    paginas: list[Pagina] = []
    total = 0
    try:
        for numero, bruto in funcao(conteudo):
            total += len(bruto)
            _limitar(total, LIMITE_TEXTO, "caracteres de texto")
            texto = _limpar(bruto)
            if _alfanumericos(texto):
                paginas.append(Pagina(numero, texto))
    except ErroAcervo:
        raise
    except Exception as exc:  # as bibliotecas levantam tipos variados para arquivo malformado
        # A mensagem original pode trazer conteúdo do arquivo; registra só o tipo do erro.
        raise _erro("corrompido", f"Não foi possível ler o arquivo ({type(exc).__name__}).") from exc
    minimo = MINIMO_ALFANUMERICOS_PDF if mime == MIME_PDF else 1
    if not any(_alfanumericos(p.texto) >= minimo for p in paginas):
        raise _erro("sem_texto", "Nenhum texto útil; se for digitalizado, precisa de OCR.")
    if mime == MIME_HTML and (total := _alfanumericos(paginas[0].texto)) < MINIMO_ALFANUMERICOS_HTML:
        raise _erro("pouco_texto", f"A página só trouxe {total} letras ou números: sem conteúdo útil.")
    return TextoExtraido(tuple(paginas), extrator)


def _erro(motivo: str, detalhe: str) -> ErroAcervo:
    return ErroAcervo("extracao", motivo, detalhe)


def _limitar(valor: int, limite: int, unidade: str) -> None:
    if valor > limite:
        raise _erro("muito_grande", f"Passou do limite de {limite} {unidade}.")


def _alfanumericos(texto: str) -> int:
    return sum(c.isalnum() for c in texto)


def _limpar(texto: str) -> str:
    """Normaliza quebras e remove o que o Postgres recusa (NUL e surrogates soltos)."""
    texto = re.sub(r"\r\n?|[\x0b\x0c]", "\n", texto)
    texto = re.sub(r"[\x00-\x08\x0e-\x1f\x7f\ud800-\udfff]", "", texto)
    linhas = "\n".join(linha.rstrip() for linha in texto.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", linhas).strip("\n")


# --- PDF ---------------------------------------------------------------------------


def _pdf(conteudo: bytes) -> _Paginas:
    # A ordem é a do arquivo: em PDF gerado por editor ela é a de leitura, inclusive em
    # colunas. Ordenar por posição (sort=True) intercalaria as colunas.
    opcoes = pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP
    with pymupdf.Document(stream=conteudo, filetype="pdf") as doc:
        if not doc.is_pdf:
            raise _erro("corrompido", "O conteúdo não é um PDF.")
        if doc.needs_pass:
            raise _erro("protegido_por_senha", "O PDF exige senha para abrir.")
        _limitar(doc.page_count, LIMITE_PAGINAS, "páginas")
        for indice in range(doc.page_count):
            blocos = doc[indice].get_text("blocks", flags=opcoes)
            yield indice + 1, "\n\n".join(b[4].strip("\n") for b in blocos if b[6] == 0)


# --- Montagem de texto com parágrafos e tabelas (HTML, DOCX e ODT) -------------------


@dataclass
class _Tabela:
    celulas: list[str] = field(default_factory=list)
    externo: list[str] | None = None  # texto em volta, guardado enquanto há célula aberta


class _Montador:
    def __init__(self) -> None:
        self.partes: list[str] = []
        self.tabelas: list[_Tabela] = []

    def texto(self, texto: str) -> None:
        self.partes.append(texto)

    def paragrafo(self) -> None:
        self.partes.append("\n\n")

    def abrir_tabela(self) -> None:
        self.paragrafo()
        if len(self.tabelas) < PROFUNDIDADE_TABELAS:
            self.tabelas.append(_Tabela())

    def abrir_celula(self) -> None:
        self.fechar_celula()
        if self.tabelas:
            self.tabelas[-1].externo = self.partes
            self.partes = []

    def fechar_celula(self) -> None:
        if self.tabelas and self.tabelas[-1].externo is not None:
            tabela = self.tabelas[-1]
            tabela.celulas.append("".join(self.partes))
            self.partes, tabela.externo = tabela.externo, None

    def fechar_linha(self) -> None:
        self.fechar_celula()
        if self.tabelas and self.tabelas[-1].celulas:
            self.partes.append("\n" + _linha_de_celulas(self.tabelas[-1].celulas) + "\n")
            self.tabelas[-1].celulas = []

    def fechar_tabela(self) -> None:
        self.fechar_linha()
        if self.tabelas:
            self.tabelas.pop()
        self.paragrafo()

    def resultado(self) -> str:
        while self.tabelas:
            self.fechar_tabela()
        return "".join(self.partes)


def _linha_de_celulas(celulas: list[str]) -> str:
    """Uma linha por registro; células longas (página diagramada em tabela) viram blocos."""
    linhas = [[li.strip() for li in c.split("\n") if li.strip()] for c in celulas]
    if sum(map(bool, linhas)) <= 1 or max(map(len, linhas)) > MAXIMO_LINHAS_CELULA:
        return "\n\n".join(c.strip("\n") for c in celulas if c.strip())
    return " | ".join(" ".join(partes) for partes in linhas).rstrip(" |")


def _colapsar(texto: str) -> str:
    return re.sub(r"\s+", " ", texto)


def _aparar_linhas(texto: str) -> str:
    return re.sub(r" *\n *", "\n", re.sub(r" {2,}", " ", texto)).strip()


# --- HTML ----------------------------------------------------------------------------

_SEM_TEXTO = frozenset({"script", "style"})
# `form` fica de fora: portais em ASP.NET e JSF põem a página inteira dentro de um. Saem
# só os controles.
_IGNORADOS = frozenset({
    "nav", "header", "footer", "title", "noscript", "template", "svg", "iframe", "object", "button",
    "select", "textarea", "label", "datalist",
})  # fmt: skip
_PARAGRAFOS = frozenset({
    "p", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "dl", "blockquote", "pre", "article",
    "section", "main",
})  # fmt: skip
_LINHAS = frozenset({
    "br", "div", "li", "dt", "dd", "hr", "address", "figure", "figcaption", "caption", "form",
    "fieldset", "legend",
})  # fmt: skip
_PRINCIPAIS = frozenset({"main", "article"})


class _LeitorHtml(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.montador = _Montador()
        self.mudo = False
        self.pre = 0
        self.principais = 0
        # Região ignorada aberta: guarda a tag, o aninhamento e o texto, para devolver o
        # texto se a tag nunca fechar (HTML malformado).
        self.ignorado: str | None = None
        self.aninhamento = 0
        self.suspenso: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SEM_TEXTO:
            self.mudo = True
        if self.ignorado and tag in _PRINCIPAIS:
            self._encerrar_ignorado(devolver=True)
        if tag in _PRINCIPAIS:
            self.principais += 1
        if self.ignorado:
            self.aninhamento += tag == self.ignorado
            if tag in _PARAGRAFOS or tag in _LINHAS or tag in {"tr", "td", "th"}:
                self.suspenso.append("\n")
        elif tag in _IGNORADOS and not (tag == "header" and self.principais):
            self.ignorado, self.aninhamento = tag, 1
        elif tag == "table":
            self.montador.abrir_tabela()
        elif tag == "tr":
            self.montador.fechar_linha()
        elif tag in {"td", "th"}:
            self.montador.abrir_celula()
        else:
            self.pre += tag == "pre"
            self._quebrar(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        # <br/> quebra a linha; em outras tags HTML a barra não fecha o elemento, mas
        # quem escreve <script/> ou <nav/> quis um elemento vazio.
        if tag not in _SEM_TEXTO and tag not in _IGNORADOS:
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if tag in _SEM_TEXTO:
            self.mudo = False
        if tag in _PRINCIPAIS:
            self.principais = max(0, self.principais - 1)
        if self.ignorado:
            self.aninhamento -= tag == self.ignorado
            if self.aninhamento == 0:
                self._encerrar_ignorado(devolver=False)
        elif tag == "table":
            self.montador.fechar_tabela()
        elif tag == "tr":
            self.montador.fechar_linha()
        elif tag in {"td", "th"}:
            self.montador.fechar_celula()
        else:
            self.pre = max(0, self.pre - (tag == "pre"))
            self._quebrar(tag)

    def handle_data(self, data: str) -> None:
        if self.mudo:
            return
        texto = data if self.pre else _colapsar(data)
        if self.ignorado:
            self.suspenso.append(texto)
        else:
            self.montador.texto(texto)

    def _quebrar(self, tag: str) -> None:
        if tag in _PARAGRAFOS:
            self.montador.paragrafo()
        elif tag in _LINHAS:
            self.montador.texto("\n")

    def _encerrar_ignorado(self, *, devolver: bool) -> None:
        if devolver:
            self.montador.texto("\n" + "".join(self.suspenso) + "\n")
        self.ignorado, self.suspenso = None, []

    def resultado(self) -> str:
        self.close()
        if self.ignorado:
            self._encerrar_ignorado(devolver=True)
        return _aparar_linhas(self.montador.resultado())


def _html(conteudo: bytes) -> _Paginas:
    meta = re.search(rb"<meta[^>]{0,300}?charset\s*=\s*[\"']?\s*([\w.:-]+)", conteudo[:4096], re.I)
    declarado = meta[1].decode("ascii", "ignore") if meta else ""
    yield 1, _texto_de_html(_decodificar(conteudo, declarado))


def _texto_de_html(html: str) -> str:
    leitor = _LeitorHtml()
    leitor.feed(_escapar_inacabados(html))
    return leitor.resultado()


def _escapar_inacabados(html: str) -> str:
    """Trata como texto a marcação que o html.parser não sabe ler.

    A que nunca fecha seria relida até o fim do arquivo a cada ocorrência (tempo
    quadrático); ``<![`` fora das formas conhecidas levanta AssertionError.
    """
    html = re.sub(r"<!\[(?!(?:if|else|endif|cdata)\b)", "&lt;![", html, flags=re.I)
    for abertura, fechamento in (("<!--", "-->"), ("<", ">")):
        corte = html.rfind(fechamento) + 1
        html = html[:corte] + html[corte:].replace(abertura, "&lt;" + abertura[1:])
    return html


def _decodificar(conteudo: bytes, declarado: str = "") -> str:
    """UTF-8 quando os bytes confirmam; senão o charset declarado; senão latin-1.

    Os bytes vêm antes da declaração porque portais declaram iso-8859-1 e servem UTF-8, e
    porque texto em latin-1 com acento quase nunca é UTF-8 válido. Poucos bytes inválidos
    em meio a acentos corretos não tiram o arquivo do UTF-8.
    """
    _limitar(len(conteudo), LIMITE_TEXTO, "bytes em arquivo de texto")
    if conteudo.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return conteudo.decode("utf-16", "replace")
    texto = conteudo.decode("utf-8-sig", "replace")
    invalidos = texto.count("�")
    if not invalidos or invalidos * 10 < sum(c > "\x7f" for c in texto):
        return texto
    try:
        codec = codecs.lookup(declarado).name
    except LookupError:
        codec = ""
    # cp1252 é o latin-1 com aspas e travessões, como fazem os navegadores.
    if codec == "iso8859-1" or not codec.startswith(("iso8859", "cp125", "mac")):
        codec = "cp1252"
    return conteudo.decode(codec, "replace")


# --- DOCX e ODT ----------------------------------------------------------------------


def _abrir_zip(conteudo: bytes) -> zipfile.ZipFile:
    if conteudo.startswith(b"\xd0\xcf\x11\xe0"):  # contêiner OLE: OOXML cifrado ou Office antigo
        if "EncryptedPackage".encode("utf-16-le") in conteudo:
            raise _erro("protegido_por_senha", "O arquivo do Office exige senha para abrir.")
        raise _erro("corrompido", "Arquivo no formato antigo do Office (.doc/.xls).")
    pacote = zipfile.ZipFile(io.BytesIO(conteudo))
    entradas = pacote.infolist()
    _limitar(len(entradas), LIMITE_ENTRADAS_ZIP, "entradas no arquivo compactado")
    # O zipfile não lê além do tamanho declarado, então a soma abaixo é um teto real.
    _limitar(sum(e.file_size for e in entradas), LIMITE_DESCOMPACTADO, "bytes descompactados")
    if any(e.flag_bits & 1 for e in entradas):
        raise _erro("protegido_por_senha", "O arquivo compactado está cifrado.")
    return pacote


def _ler_xml(pacote: zipfile.ZipFile, nome: str) -> bytes:
    _limitar(pacote.getinfo(nome).file_size, LIMITE_XML, "bytes em um XML interno")
    xml = pacote.read(nome)
    _conferir_xml(xml)
    return xml


def _conferir_xml(xml: bytes) -> None:
    """Recusa DOCTYPE (entidades, XXE) e aninhamento que estouraria a recursão."""
    nivel = 0

    def doctype(*_: Any) -> None:
        raise _erro("xml_inseguro", "O XML interno declara DOCTYPE.")

    def abrir(*_: Any) -> None:
        nonlocal nivel
        nivel += 1
        if nivel > PROFUNDIDADE_XML:
            raise _erro("xml_inseguro", f"O XML interno passa de {PROFUNDIDADE_XML} níveis.")

    def fechar(_: str) -> None:
        nonlocal nivel
        nivel -= 1

    leitor = expat.ParserCreate()
    leitor.StartDoctypeDeclHandler = doctype
    leitor.StartElementHandler = abrir
    leitor.EndElementHandler = fechar
    leitor.Parse(xml, True)


def _arvore(pacote: zipfile.ZipFile, nome: str) -> ET.Element:
    return ET.fromstring(_ler_xml(pacote, nome))  # noqa: S314 - conferido em _ler_xml


def _local(elemento: ET.Element) -> str:
    return elemento.tag.rpartition("}")[2]


def _atributo(elemento: ET.Element, nome: str) -> str:
    return next((v for k, v in elemento.attrib.items() if k.rpartition("}")[2] == nome), "")


# Exclusões e origens de texto movido (controle de alterações) não fazem parte do documento.
_DOCX_IGNORADOS = frozenset(["pPr", "rPr", "sectPr", "tblPr", "trPr", "tcPr", "del", "moveFrom"])
_DOCX_FIXOS = {"tab": "\t", "br": "\n", "cr": "\n", "noBreakHyphen": "-"}


def _docx(conteudo: bytes) -> _Paginas:
    montador = _Montador()

    def visitar(elemento: ET.Element) -> None:
        tag = _local(elemento)
        if tag in _DOCX_IGNORADOS:
            return
        if tag == "t":
            montador.texto(elemento.text or "")
        elif tag in _DOCX_FIXOS:
            montador.texto(_DOCX_FIXOS[tag])
        elif tag == "AlternateContent":  # Choice e Fallback repetem o mesmo conteúdo
            for filho in elemento[:1]:
                visitar(filho)
        else:
            _visitar_bloco(montador, tag, elemento, visitar, _DOCX_BLOCOS)

    with _abrir_zip(conteudo) as pacote:
        principal = "word/document.xml"
        for relacao in _arvore(pacote, "_rels/.rels"):
            if relacao.get("Type", "").endswith("/officeDocument"):
                principal = relacao.get("Target", principal).lstrip("/")
        visitar(_arvore(pacote, principal))
        for notas in ("word/footnotes.xml", "word/endnotes.xml"):
            if notas in pacote.namelist():
                visitar(_arvore(pacote, notas))
    yield 1, montador.resultado()


_DOCX_BLOCOS = {"p": "paragrafo", "tbl": "tabela", "tr": "linha", "tc": "celula"}
_ODT_BLOCOS = {
    "p": "paragrafo",
    "h": "paragrafo",
    "table": "tabela",
    "table-row": "linha",
    "table-cell": "celula",
}


def _visitar_bloco(
    montador: _Montador,
    tag: str,
    elemento: ET.Element,
    visitar: Callable[[ET.Element], None],
    blocos: dict[str, str],
    texto: str = "",
) -> None:
    bloco = blocos.get(tag)
    if bloco == "tabela":
        montador.abrir_tabela()
    elif bloco == "celula":
        montador.abrir_celula()
    elif bloco == "paragrafo":
        montador.paragrafo()
    montador.texto(texto)
    for filho in elemento:
        visitar(filho)
    if bloco == "tabela":
        montador.fechar_tabela()
    elif bloco == "linha":
        montador.fechar_linha()
    elif bloco == "celula":
        montador.fechar_celula()
    elif bloco == "paragrafo":
        montador.paragrafo()


_ODT_IGNORADOS = frozenset({
    "tracked-changes", "annotation", "forms", "sequence-decls", "event-listeners", "title", "desc",
    "covered-table-cell",
})  # fmt: skip


def _odt(conteudo: bytes) -> _Paginas:
    montador = _Montador()
    notas: list[ET.Element] = []

    def visitar(elemento: ET.Element) -> None:
        tag = _local(elemento)
        if tag == "note-body":  # vai para o fim, para não partir o parágrafo que a cita
            notas.append(elemento)
        elif tag == "s":
            quantidade = _atributo(elemento, "c")
            montador.texto(" " * min(int(quantidade or 1), 100))
        elif tag == "tab":
            montador.texto("\t")
        elif tag == "line-break":
            montador.texto("\n")
        elif tag not in _ODT_IGNORADOS:
            _visitar_bloco(montador, tag, elemento, visitar, _ODT_BLOCOS, _colapsar(elemento.text or ""))
        montador.texto(_colapsar(elemento.tail or ""))

    with _abrir_zip(conteudo) as pacote:
        if "META-INF/manifest.xml" in pacote.namelist() and b"encryption-data" in pacote.read(
            "META-INF/manifest.xml"
        ):
            raise _erro("protegido_por_senha", "O arquivo ODT exige senha para abrir.")
        corpo = next(e for e in _arvore(pacote, "content.xml").iter() if _local(e) == "body")
    visitar(corpo)
    for nota in notas:  # a lista cresce se houver nota dentro de nota
        montador.paragrafo()
        for filho in nota:
            visitar(filho)
    yield 1, _aparar_linhas(montador.resultado())


# --- Planilhas e dados ---------------------------------------------------------------


def _celula(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime) and valor.time() == time():
        valor = valor.date()
    if isinstance(valor, (date, time)):
        return valor.isoformat()
    return " ".join(str(valor).split())


def _linhas_de_valores(linhas: Iterable[Iterable[Any]], usadas: list[int]) -> str:
    """Junta as linhas. ``usadas`` soma [células, caracteres] entre as abas do arquivo."""
    saida: list[str] = []
    for linha in linhas:
        valores = list(linha)
        usadas[0] += len(valores) + 1
        _limitar(usadas[0], LIMITE_CELULAS, "células")
        textos = [_celula(v) for v in valores]
        if any(textos):
            saida.append(" | ".join(textos).rstrip(" |"))
            usadas[1] += len(saida[-1])
            _limitar(usadas[1], LIMITE_TEXTO, "caracteres de texto")
    return "\n".join(saida)


def _xlsx(conteudo: bytes) -> _Paginas:
    with _abrir_zip(conteudo) as pacote:
        # O openpyxl lê a parte indicada nas relações, seja qual for a extensão. Confere todas.
        for nome in pacote.namelist():
            eh_xml = nome.lower().endswith((".xml", ".rels"))
            with contextlib.nullcontext() if eh_xml else contextlib.suppress(expat.ExpatError):
                _ler_xml(pacote, nome)
    pasta = openpyxl.load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True, keep_links=False)
    usadas = [0, 0]
    try:
        for numero, aba in enumerate(pasta.worksheets, start=1):
            aba.reset_dimensions()  # a dimensão declarada pode ser falsa e enorme
            if linhas := _linhas_de_valores(aba.iter_rows(values_only=True), usadas):
                yield numero, f"{aba.title}\n\n{linhas}"
    finally:
        pasta.close()


def _csv(conteudo: bytes) -> _Paginas:
    texto = _decodificar(conteudo)
    amostra = [linha for linha in texto.splitlines()[:20] if linha.strip()]
    # Separador presente em mais linhas; no empate, ";" vence a vírgula decimal.
    separador = max(";\t|,", key=lambda s: sum(s in linha for linha in amostra))
    yield 1, _linhas_de_valores(csv.reader(io.StringIO(texto, newline=""), delimiter=separador), [0, 0])


# APIs de portais guardam o texto já formatado em HTML. Só tags de texto conhecidas contam:
# "a < b" e "<protocolo>" ficam como foram escritos.
_TAG_EM_JSON = re.compile(
    r"</?(?:p|br|div|span|ul|ol|li|strong|b|em|i|u|a|h[1-6]|table|tr|td|th)(?:\s[^<>]*)?/?>", re.I
)


def _json(conteudo: bytes) -> _Paginas:
    # parse_* devolve str para manter os números como foram escritos (1234.50).
    dados = json.loads(_decodificar(conteudo), parse_float=str, parse_int=str)
    saida: list[str] = []

    def visitar(valor: Any, chave: str, nivel: int) -> None:
        _limitar(nivel, PROFUNDIDADE_JSON, "níveis no JSON")
        recuo = "  " * nivel
        rotulo = f"{recuo}{chave}:" if chave else recuo
        if isinstance(valor, (dict, list)):
            if chave:
                saida.append(rotulo)
            itens = valor.items() if isinstance(valor, dict) else (("", item) for item in valor)
            for nome, item in itens:
                visitar(item, nome, nivel + bool(chave))
            if isinstance(valor, dict):
                saida.append("")  # separa os registros de uma lista
        else:
            escalar = {None: "", True: "true", False: "false"}.get(valor, valor)
            if _TAG_EM_JSON.search(escalar):
                escalar = _texto_de_html(escalar)
            saida.append(f"{rotulo} {escalar}" if chave else f"{recuo}{escalar}")

    visitar(dados, "", 0)
    yield 1, "\n".join(saida)


_EXTRATORES: dict[str, tuple[str, Callable[[bytes], _Paginas]]] = {
    MIME_PDF: ("pdf-pymupdf@1", _pdf),
    MIME_HTML: ("html-parser@1", _html),
    MIME_DOCX: ("docx-xml@1", _docx),
    MIME_ODT: ("odt-xml@1", _odt),
    MIME_XLSX: ("xlsx-openpyxl@1", _xlsx),
    MIME_CSV: ("csv-texto@1", _csv),
    MIME_JSON: ("json-texto@2", _json),
}
