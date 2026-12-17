"""Extração estruturada de campos com referência de origem (RF03), sem LLM.

Adaptada de ``seplag-inteligente/inteligencia_artificial/ferramentas/extracao.py``: expressões
regulares determinísticas, que **não inventam** valor ausente (campo não achado fica de fora).
Ordem de prioridade: formulário > dados estruturados (JSON/CSV/XLSX) > texto livre
(descrição, PDF, DOCX, OCR, transcrição). O ``trecho`` da origem sai **mascarado**.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from seplag_ia.core.privacidade import mascarar
from seplag_ia.dominio.contratos import Origem, ValorExtraido
from seplag_ia.ia.extracao.modelos import ParteExtraida, TextoExtraido, TipoArquivo

MESES = {
    "janeiro": 1, "fevereiro": 2, "marco": 3, "abril": 4, "maio": 5, "junho": 6,
    "julho": 7, "agosto": 8, "setembro": 9, "outubro": 10, "novembro": 11, "dezembro": 12,
}  # fmt: skip
TIPOS_LICENCA = {
    "premio": "licença-prêmio",
    "saude": "tratamento da própria saúde",
    "familia": "doença em pessoa da família",
    "qualificacao": "qualificação profissional",
    "capacitacao": "qualificação profissional",  # nome comum; o acervo usa o da LC 04/1990 (#255)
    "mandato": "mandato classista/eletivo",
    "maternidade": "licença-maternidade",
    "paternidade": "licença-paternidade",
    "ferias": "férias",
}
CONSIGNATARIAS = (
    "banco pan", "bmg", "banco pine", "daycoval", "santander", "banco do brasil",
    "caixa", "bradesco", "itau", "sicredi", "sicoob",
)  # fmt: skip
SINONIMOS = {
    "matricula": "matricula", "matricula_funcional": "matricula", "mes": "mes_referencia",
    "competencia": "mes_referencia", "mes_referencia": "mes_referencia", "ano": "ano_calendario",
    "ano_calendario": "ano_calendario", "processo": "numero_processo", "protocolo": "numero_processo",
    "numero_processo": "numero_processo", "edital": "concurso", "concurso": "concurso",
    "banco": "consignataria", "consignataria": "consignataria", "tipo_licenca": "tipo_licenca",
    "licenca": "tipo_licenca",
}  # fmt: skip
TAMANHO_TRECHO = 160

Achado = tuple[str, int, int]  # (valor, início, fim) no texto normalizado


def sem_acento(texto: str) -> str:
    """Minúsculas sem acento (mesmo tamanho do original para o português comum)."""
    t = unicodedata.normalize("NFKD", texto.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def _matricula(t: str) -> Achado | None:
    m = re.search(r"\b(?:matricula|mat\.)\s*(?:funcional\s*)?(?:n[ºo°.]?\s*)?\D{0,12}?(\d[\d.\-]{3,14}\d)", t)
    return (re.sub(r"\D", "", m.group(1)), m.start(), m.end()) if m else None


def _mes_referencia(t: str) -> Achado | None:
    m = re.search(r"\b(0?[1-9]|1[0-2])\s*/\s*(20\d{2})\b", t)
    if m:
        return f"{int(m.group(1)):02d}/{m.group(2)}", m.start(), m.end()
    m = re.search(r"\b(" + "|".join(MESES) + r")\b(?:\s+de|\s*/)?\s*(20\d{2})", t)
    return (f"{MESES[m.group(1)]:02d}/{m.group(2)}", m.start(), m.end()) if m else None


def _ano_calendario(t: str) -> Achado | None:
    m = re.search(r"(?:ano[- ]calendario|exercicio|ano de|declaracao de|irpf)\D{0,10}(20\d{2})", t)
    return (m.group(1), m.start(), m.end()) if m else None


def _tipo_licenca(t: str) -> Achado | None:
    if "licenca" not in t and "ferias" not in t and "afastamento" not in t:
        return None
    for chave, nome in TIPOS_LICENCA.items():
        if (i := t.find(chave)) >= 0:
            return nome, i, i + len(chave)
    return None


def _consignataria(t: str) -> Achado | None:
    for nome in CONSIGNATARIAS:
        if m := re.search(rf"\b{nome}\b", t):
            return nome.title(), m.start(), m.end()
    return None


def _numero_processo(t: str) -> Achado | None:
    m = re.search(r"\b(seplag-\d{4}-\d{6})\b", t)
    if m:
        return m.group(1).upper(), m.start(), m.end()
    m = re.search(
        r"(?:processo|protocolo|sigadoc)\D{0,12}?\b([a-z]{2,10}-[a-z]{2,5}-\d{4}/\d+|\d[\d./\-]{4,30}\d)", t
    )
    return (m.group(1).upper(), m.start(), m.end()) if m else None


def _concurso(t: str) -> Achado | None:
    m = re.search(
        r"(?:concurso|edital|processo seletivo)\s+(?:n[ºo°.]?\s*)?(?:de |da |do |para )?"
        r"([\w./\-ºª ]{3,60}?)(?:[.,;:!?\n]|$)",
        t,
    )
    return (m.group(1).strip(), m.start(), m.end()) if m else None


EXTRATORES: dict[str, Callable[[str], Achado | None]] = {
    "matricula": _matricula,
    "mes_referencia": _mes_referencia,
    "ano_calendario": _ano_calendario,
    "tipo_licenca": _tipo_licenca,
    "consignataria": _consignataria,
    "numero_processo": _numero_processo,
    "concurso": _concurso,
}


@dataclass(frozen=True, slots=True)
class FonteTexto:
    """Um texto a examinar, com a origem dele (descrição ou parte de um anexo)."""

    texto: str
    arquivo_id: str | None = None
    pagina: int | None = None
    linha: int | None = None
    celula: str | None = None
    estruturado: bool = False  # JSON/CSV/XLSX: partes no formato "chave: valor; chave: valor"


_ESTRUTURADOS = frozenset({TipoArquivo.JSON, TipoArquivo.CSV, TipoArquivo.XLSX})


def fontes_de(descricao: str, extraidos: Sequence[TextoExtraido] = ()) -> list[FonteTexto]:
    """Descrição (origem sem ``arquivo_id``) seguida das partes de cada anexo."""
    fontes = [FonteTexto(descricao)] if descricao.strip() else []
    for anexo in extraidos:
        estruturado = anexo.tipo in _ESTRUTURADOS
        fontes.extend(_fonte_parte(str(anexo.anexo_id), p, estruturado) for p in anexo.partes)
    return fontes


def _fonte_parte(arquivo_id: str, parte: ParteExtraida, estruturado: bool) -> FonteTexto:
    return FonteTexto(parte.texto, arquivo_id, parte.pagina, parte.linha, parte.celula, estruturado)


def _trecho(original: str, inicio: int, fim: int) -> str:
    if len(sem_acento(original)) != len(original):  # normalização mudou o tamanho: sem janela exata
        return mascarar(original[:TAMANHO_TRECHO])
    folga = max(0, (TAMANHO_TRECHO - (fim - inicio)) // 2)
    return mascarar(original[max(0, inicio - folga) : fim + folga].strip())


def _origem(fonte: FonteTexto, trecho: str | None) -> Origem:
    return Origem(
        arquivo_id=fonte.arquivo_id,
        pagina=fonte.pagina,
        linha=fonte.linha,
        celula=fonte.celula,
        trecho=trecho or None,
    )


def _nome_campo(chave: str) -> str | None:
    return SINONIMOS.get(sem_acento(chave).strip().replace(" ", "_"))


def matriculas_dos_anexos(fontes: Sequence[FonteTexto]) -> set[str]:
    """Só os dígitos de cada matrícula achada nos anexos (pares "matricula: ..." e texto livre).

    Lê o texto cru, antes de mascarar; a saída serve só para comparar (RF03: inconsistências) e
    nunca vai para o dicionário.
    """
    achadas: set[str] = set()
    for fonte in fontes:
        if fonte.arquivo_id is None:
            continue
        if fonte.estruturado:
            for par in fonte.texto.split("; "):
                chave, _, valor = par.partition(": ")
                digitos = re.sub(r"\D", "", valor)
                if _nome_campo(chave) == "matricula" and digitos:
                    achadas.add(digitos)
        achado = _matricula(sem_acento(fonte.texto))
        if achado:
            achadas.add(achado[0])
    return achadas


def matricula_divergente(formulario: str, dos_anexos: set[str]) -> bool:
    """Alguma matrícula dos anexos difere da do formulário.

    Compara só os dígitos e aceita a forma sem o dígito verificador (``000456`` = ``000456-7``).
    """
    informada = re.sub(r"\D", "", formulario)
    if not informada:
        return False
    return any(not (m.startswith(informada) or informada.startswith(m)) for m in dos_anexos)


def extrair_campos(
    fontes: Sequence[FonteTexto],
    campos_formulario: Mapping[str, object] | None = None,
) -> dict[str, ValorExtraido]:
    """Campos encontrados, cada um com valor e origem. Nunca inventa: ausente fica de fora.

    Args:
        fontes: descrição e partes dos anexos (:func:`fontes_de`).
        campos_formulario: ``SolicitacaoEntrada.campos`` (prioridade máxima; origem sem arquivo).
    """
    campos: dict[str, ValorExtraido] = {}
    for chave, valor in (campos_formulario or {}).items():
        nome = _nome_campo(str(chave))
        if nome and valor not in (None, "") and nome not in campos:
            texto = mascarar(str(valor).strip())
            campos[nome] = ValorExtraido(valor=texto, origem=Origem(trecho=f"formulário: {chave}"))
    # Partes estruturadas ("chave: valor" de JSON/CSV/XLSX) antes do texto livre.
    for fonte in fontes:
        if not fonte.estruturado:
            continue
        for par in fonte.texto.split("; "):
            chave, _, valor = par.partition(": ")
            nome = _nome_campo(chave)
            if nome and valor.strip() and nome not in campos:
                campos[nome] = ValorExtraido(
                    valor=mascarar(valor.strip()), origem=_origem(fonte, mascarar(par))
                )
    for fonte in fontes:
        normalizado = sem_acento(fonte.texto)
        for nome, extrator in EXTRATORES.items():
            if nome in campos:
                continue
            achado = extrator(normalizado)
            if achado:
                valor, inicio, fim = achado
                campos[nome] = ValorExtraido(
                    valor=mascarar(valor), origem=_origem(fonte, _trecho(fonte.texto, inicio, fim))
                )
    return campos
