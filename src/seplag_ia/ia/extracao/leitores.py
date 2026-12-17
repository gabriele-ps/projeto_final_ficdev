"""Leitores por formato (RF02, RF03), adaptados de ``seplag-inteligente/processamento/leitores.py``.

Cada leitor recebe os **bytes** do arquivo (os originais ficam no Postgres, sem disco na Vercel) e
devolve ``(partes, alertas)``. Os leitores podem levantar qualquer exceção: quem converte em
``ErroExtracao`` sem derrubar o serviço é :mod:`seplag_ia.ia.extracao.extrator`.

Diferenças em relação ao projeto antigo:
    * OCR por visão do ``gpt-5.6-luna`` (stack, docs/01 §3) no lugar do Tesseract;
    * DOCX lido com ``zipfile`` + XML da biblioteca padrão, porque ``python-docx`` não está na
      stack (CONTRIBUTING.md regra 1);
    * XLSX com ``openpyxl`` direto, para guardar a referência da célula (``Aba!A2:D2``).
"""

from __future__ import annotations

import io
import json
import zipfile
from collections.abc import Callable
from typing import Any
from xml.etree import ElementTree

from seplag_ia.ia.extracao.modelos import MAX_PAGINAS_OCR, ParteExtraida

# Uma página com menos caracteres que isso é tratada como digitalizada (vai para o OCR).
MIN_CARACTERES_PAGINA_TEXTUAL = 20
# Teto do conteúdo descompactado de DOCX/XLSX (defesa contra bomba de zip).
MAX_DESCOMPACTADO_BYTES = 50 * 1024 * 1024
DPI_OCR = 150

ALERTA_PAGINAS = "paginas_nao_processadas"
ALERTA_OCR_INDISPONIVEL = "ocr_indisponivel"
ALERTA_DUPLICADAS = "linhas_duplicadas"
ALERTA_AUSENTES = "valores_ausentes"
ALERTA_SEM_TEXTO = "sem_texto"

Resultado = tuple[list[ParteExtraida], list[str]]
LerImagem = Callable[[bytes, str], str]
"""``(imagem, mime) -> texto``: OCR por visão. Pode levantar ``ErroExtracao``."""
VerificarPrazo = Callable[[], None]
"""Levanta ``ErroExtracao(TEMPO_ESGOTADO)`` quando o prazo do anexo acabou."""


def _sem_prazo() -> None:
    return None


# ------------------------------------------------------------------ texto e JSON


def ler_texto(conteudo: bytes) -> Resultado:
    """Texto puro (UTF-8; bytes inválidos viram ``�``). Uma parte por linha não vazia."""
    texto = conteudo.decode("utf-8", errors="replace")
    partes = [
        ParteExtraida(texto=linha.strip(), linha=n)
        for n, linha in enumerate(texto.splitlines(), start=1)
        if linha.strip()
    ]
    return partes, []


def _folhas_json(valor: Any, caminho: str) -> list[tuple[str, Any]]:
    if isinstance(valor, dict):
        folhas: list[tuple[str, Any]] = []
        for chave, filho in valor.items():
            folhas.extend(_folhas_json(filho, f"{caminho}.{chave}"))
        return folhas
    if isinstance(valor, list):
        folhas = []
        for i, filho in enumerate(valor):
            folhas.extend(_folhas_json(filho, f"{caminho}[{i}]"))
        return folhas
    return [(caminho, valor)]


def ler_json(conteudo: bytes) -> Resultado:
    """JSON válido (RF02: validação). Uma parte por valor-folha, com o caminho em ``celula``.

    Raises:
        ValueError: JSON inválido ou fora de UTF-8.
    """
    dados = json.loads(conteudo.decode("utf-8"))
    partes = []
    for caminho, valor in _folhas_json(dados, "$"):
        if valor is None or valor == "":
            continue
        chave = caminho.rsplit(".", 1)[-1] if "." in caminho else caminho
        texto = valor if isinstance(valor, str) else json.dumps(valor, ensure_ascii=False)
        partes.append(ParteExtraida(texto=f"{chave}: {texto}", celula=caminho))
    return partes, []


# ------------------------------------------------------------------ planilhas


def _linha_como_texto(cabecalho: list[str], valores: list[Any]) -> str:
    pares = []
    for i, valor in enumerate(valores):
        if valor is None or str(valor).strip() == "":
            continue
        nome = cabecalho[i] if i < len(cabecalho) and cabecalho[i] else f"coluna_{i + 1}"
        pares.append(f"{nome}: {str(valor).strip()}")
    return "; ".join(pares)


def ler_csv(conteudo: bytes) -> Resultado:
    """CSV em UTF-8 (a API já rejeita outra codificação). Separador detectado automaticamente.

    Uma parte por linha de dados, com ``linha`` igual à do arquivo (1 = cabeçalho). Linhas
    repetidas geram o alerta ``linhas_duplicadas`` e células vazias numa coluna com cabeçalho, o
    alerta ``valores_ausentes`` (RF03: duplicidades e ausências). O valor ausente não é inventado.
    """
    import pandas as pd

    df = pd.read_csv(
        io.BytesIO(conteudo),
        sep=None,
        engine="python",
        encoding="utf-8",
        dtype=str,
        keep_default_na=False,
        skip_blank_lines=False,
    )
    cabecalho = [str(c).strip() for c in df.columns]
    partes = []
    ausentes = False
    for i, registro in enumerate(df.itertuples(index=False, name=None)):
        texto = _linha_como_texto(cabecalho, list(registro))
        if texto:
            partes.append(ParteExtraida(texto=texto, linha=i + 2))
            ausentes = ausentes or _tem_ausentes(cabecalho, list(registro))
    alertas = [ALERTA_DUPLICADAS] if _tem_duplicadas([p.texto for p in partes]) else []
    return partes, alertas + ([ALERTA_AUSENTES] if ausentes else [])


def _tem_duplicadas(textos: list[str]) -> bool:
    return len(set(textos)) < len(textos)


def _tem_ausentes(cabecalho: list[str], valores: list[object]) -> bool:
    """Alguma coluna com cabeçalho ficou vazia nesta linha de dados (``valores_ausentes``)."""
    for i, nome in enumerate(cabecalho):
        if not nome or nome.startswith("Unnamed:"):  # coluna sem cabeçalho (pandas) não conta
            continue
        valor = valores[i] if i < len(valores) else None
        if valor is None or str(valor).strip() == "":
            return True
    return False


def _verificar_zip(conteudo: bytes) -> zipfile.ZipFile:
    arquivo = zipfile.ZipFile(io.BytesIO(conteudo))
    if sum(info.file_size for info in arquivo.infolist()) > MAX_DESCOMPACTADO_BYTES:
        raise ValueError("conteúdo descompactado acima do limite")
    return arquivo


def ler_xlsx(conteudo: bytes) -> Resultado:
    """XLSX com ``openpyxl`` (valores calculados, sem executar nada).

    Em cada aba, a primeira linha não vazia é o cabeçalho. Uma parte por linha de dados, com
    ``linha`` e ``celula`` no formato ``Aba!A2:D2``. Alertas como no CSV: ``linhas_duplicadas``
    (por aba) e ``valores_ausentes``.
    """
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    _verificar_zip(conteudo).close()
    livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
    partes: list[ParteExtraida] = []
    duplicadas = ausentes = False
    try:
        for aba in livro.worksheets:
            cabecalho: list[str] | None = None
            textos_aba: list[str] = []
            for numero, linha in enumerate(aba.iter_rows(values_only=True), start=1):
                valores = list(linha)
                if all(v is None or str(v).strip() == "" for v in valores):
                    continue
                if cabecalho is None:
                    cabecalho = [str(v).strip() if v is not None else "" for v in valores]
                    continue
                texto = _linha_como_texto(cabecalho, valores)
                if not texto:
                    continue
                ultima = get_column_letter(max(len(valores), 1))
                partes.append(
                    ParteExtraida(texto=texto, linha=numero, celula=f"{aba.title}!A{numero}:{ultima}{numero}")
                )
                textos_aba.append(texto)
                ausentes = ausentes or _tem_ausentes(cabecalho, valores)
            duplicadas = duplicadas or _tem_duplicadas(textos_aba)
    finally:
        livro.close()
    alertas = [ALERTA_DUPLICADAS] if duplicadas else []
    return partes, alertas + ([ALERTA_AUSENTES] if ausentes else [])


# ------------------------------------------------------------------ DOCX

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _texto_paragrafo(paragrafo: ElementTree.Element) -> str:
    pedacos = []
    for no in paragrafo.iter():
        if no.tag == f"{_W}t" and no.text:
            pedacos.append(no.text)
        elif no.tag == f"{_W}tab":
            pedacos.append("\t")
        elif no.tag in (f"{_W}br", f"{_W}cr"):
            pedacos.append("\n")
    return "".join(pedacos).strip()


def ler_docx(conteudo: bytes) -> Resultado:
    """DOCX lido do ``word/document.xml`` (biblioteca padrão, sem ``python-docx``).

    Parágrafos em ordem (``linha`` = número do parágrafo não vazio) e tabelas linha a linha
    (``celula`` = ``tabela N``, ``linha`` = linha da tabela, células unidas por ``|``).
    O formato antigo ``.doc`` não é aceito pela API.
    """
    with _verificar_zip(conteudo) as arquivo:
        xml = arquivo.read("word/document.xml")
    # Sem defusedxml na stack: um DOCX legítimo não declara DTD. Recusar DOCTYPE/ENTITY fecha
    # XXE e expansão de entidades (billion laughs) antes do parse.
    if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
        raise ValueError("DOCX com declaração de DTD")
    raiz = ElementTree.fromstring(xml)  # noqa: S314 — DTD recusada acima
    corpo = raiz.find(f"{_W}body")
    if corpo is None:
        raise ValueError("DOCX sem corpo")
    partes: list[ParteExtraida] = []
    paragrafo_n = 0
    tabela_n = 0
    for bloco in corpo:
        if bloco.tag == f"{_W}p":
            texto = _texto_paragrafo(bloco)
            if texto:
                paragrafo_n += 1
                partes.append(ParteExtraida(texto=texto, linha=paragrafo_n))
        elif bloco.tag == f"{_W}tbl":
            tabela_n += 1
            for linha_n, linha in enumerate(bloco.iter(f"{_W}tr"), start=1):
                celulas = [
                    " ".join(_texto_paragrafo(p) for p in celula.iter(f"{_W}p")).strip()
                    for celula in linha.iter(f"{_W}tc")
                ]
                if any(celulas):
                    partes.append(
                        ParteExtraida(texto=" | ".join(celulas), linha=linha_n, celula=f"tabela {tabela_n}")
                    )
    return partes, []


# ------------------------------------------------------------------ PDF e imagem


def ler_pdf(
    conteudo: bytes,
    ler_imagem: LerImagem | None = None,
    verificar_prazo: VerificarPrazo = _sem_prazo,
) -> Resultado:
    """PDF textual com ``pymupdf``; página sem texto vai para o OCR por visão (PDF digitalizado).

    Até :data:`MAX_PAGINAS_OCR` páginas passam pelo OCR; as demais geram o alerta
    ``paginas_nao_processadas``. Sem leitor de visão, as páginas digitalizadas geram o alerta
    ``ocr_indisponivel``.

    Raises:
        ValueError: PDF protegido por senha.
    """
    import pymupdf

    partes: list[ParteExtraida] = []
    alertas: set[str] = set()
    paginas_ocr = 0
    with pymupdf.Document(stream=conteudo, filetype="pdf") as documento:
        if documento.needs_pass:
            raise ValueError("PDF protegido por senha")
        for numero, pagina in enumerate(documento, start=1):
            texto = pagina.get_text().strip()
            if len(texto) >= MIN_CARACTERES_PAGINA_TEXTUAL:
                partes.append(ParteExtraida(texto=texto, pagina=numero))
                continue
            if ler_imagem is None:
                alertas.add(ALERTA_OCR_INDISPONIVEL)
                if texto:
                    partes.append(ParteExtraida(texto=texto, pagina=numero))
                continue
            if paginas_ocr >= MAX_PAGINAS_OCR:
                alertas.add(ALERTA_PAGINAS)
                continue
            verificar_prazo()
            paginas_ocr += 1
            imagem = pagina.get_pixmap(dpi=DPI_OCR).tobytes("png")
            lido = ler_imagem(imagem, "image/png").strip()
            if lido:
                partes.append(ParteExtraida(texto=lido, pagina=numero, ocr=True))
    return partes, sorted(alertas)


def ler_imagem_documento(
    conteudo: bytes,
    mime: str,
    ler_imagem: LerImagem,
    verificar_prazo: VerificarPrazo = _sem_prazo,
) -> Resultado:
    """Imagem de documento (PNG/JPEG) lida por visão. Uma parte só, com ``ocr=True``."""
    verificar_prazo()
    texto = ler_imagem(conteudo, mime).strip()
    return ([ParteExtraida(texto=texto, ocr=True)] if texto else []), []
