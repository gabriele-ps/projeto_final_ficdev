"""Regras de apresentação do dashboard (E05, RF07). Python puro, sem Streamlit.

A web NÃO calcula indicador: valores, numeradores, denominadores e definições vêm prontos da API
(`ResumoDashboard`, `Visualizacao`). Aqui só se formata o que chegou (números no padrão
brasileiro, datas em DD/MM/AAAA no fuso de Cuiabá), se monta o CSV de exportação (com proteção
contra injeção de fórmula) e se escolhe, por código, quais colunas o gráfico desenha.
"""

from __future__ import annotations

import csv
import io
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from componentes.codigo import FUSO_CUIABA, ler_instante
from componentes.graficos import formatar_numero, resumo_texto

SEM_VALOR = "—"
SEM_BASE = "Sem base de cálculo"
SEM_DADOS = "Sem dados neste período."
LIMITE_LINHAS_TABELA = 50  # AC-03: acima disso, a tabela é paginada
# OWASP "CSV Injection": célula que começa com um destes vira fórmula no Excel/LibreOffice.
_INICIO_FORMULA = ("=", "+", "-", "@", "\t", "\r")


# ------------------------------------------------------------------ formatação
def _numero(valor: Any) -> float | None:
    """Número finito, ou None (nulo, booleano, texto, NaN e infinito não são número)."""
    if valor is None or isinstance(valor, bool):
        return None
    try:
        numero = float(valor)
    except (TypeError, ValueError):
        return None
    return numero if math.isfinite(numero) else None


def _nao_finito(valor: Any) -> bool:
    """True para NaN e ±infinito (em número ou texto): tratados como "sem valor"."""
    if isinstance(valor, bool):
        return False
    try:
        return not math.isfinite(float(valor))
    except (TypeError, ValueError):
        return False


def formatar_data(valor: Any) -> str:
    """`AAAA-MM-DD` → `DD/MM/AAAA`. Texto que não é data volta como veio."""
    try:
        return date.fromisoformat(str(valor)[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return str(valor)


def formatar_data_hora(valor: Any) -> str:
    """`date-time` do contrato → `DD/MM/AAAA HH:MM` no fuso de Cuiabá."""
    try:
        return ler_instante(str(valor)).astimezone(FUSO_CUIABA).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return str(valor)


def formatar_celula(valor: Any, tipo: str) -> str:
    """Valor de uma célula conforme o `tipo` da coluna. `None` vira "—"."""
    if valor is None or (tipo in ("inteiro", "decimal", "percentual") and _nao_finito(valor)):
        return SEM_VALOR
    if tipo in ("inteiro", "decimal", "percentual"):
        numero = _numero(valor)
        if numero is None:
            return str(valor)
        texto = formatar_numero(numero)
        return f"{texto} %" if tipo == "percentual" else texto
    if tipo == "data":
        return formatar_data(valor)
    if tipo == "data_hora":
        return formatar_data_hora(valor)
    return str(valor)


def formatar_indicador(indicador: Mapping[str, Any]) -> str:
    """Valor do `Indicador` com a unidade (wireframe E05): "87,5 %", "36 h", "US$ 0,004", "0,87"."""
    numero = _numero(indicador.get("valor"))
    if numero is None:
        return SEM_VALOR
    unidade = indicador.get("unidade")
    if unidade == "dolares":
        return f"US$ {_dolares(numero)}"
    texto = formatar_numero(numero)
    if unidade == "percentual":
        return f"{texto} %"
    if unidade == "horas":
        return f"{texto} h"
    return texto


def _dolares(valor: float) -> str:
    """Até 4 casas (custos de LLM são frações de centavo), sem zeros sobrando."""
    if abs(valor) >= 1:
        return formatar_numero(round(valor, 2))
    texto = f"{valor:.4f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",") if texto not in ("", "-0") else "0"


def base_indicador(indicador: Mapping[str, Any]) -> str | None:
    """Base do cálculo: "14 de 16"; "Sem base de cálculo" quando `valor` é nulo; None sem denominador."""
    if _numero(indicador.get("valor")) is None:
        return SEM_BASE
    numerador = _numero(indicador.get("numerador"))
    denominador = _numero(indicador.get("denominador"))
    if numerador is None or denominador is None:
        return None
    if indicador.get("unidade") == "dolares":
        return f"US$ {_dolares(numerador)} em {formatar_numero(denominador)}"
    return f"{formatar_numero(numerador)} de {formatar_numero(denominador)}"


def rotulos_colunas(visualizacao: Mapping[str, Any]) -> list[str]:
    """Cabeçalho legível de cada coluna (`rotulo`, ou o `nome` se faltar)."""
    return [str(c.get("rotulo") or c["nome"]) for c in visualizacao["colunas"]]


def linhas_formatadas(visualizacao: Mapping[str, Any]) -> list[list[str]]:
    """Linhas prontas para a tabela (cada célula já formatada pelo tipo da coluna)."""
    tipos = [c["tipo"] for c in visualizacao["colunas"]]
    return [
        [formatar_celula(valor, tipo) for valor, tipo in zip(linha, tipos, strict=False)]
        for linha in visualizacao["linhas"]
    ]


def paginas(total: int, por_pagina: int = LIMITE_LINHAS_TABELA) -> int:
    """Quantidade de páginas da tabela (mínimo 1)."""
    return max(1, -(-total // por_pagina))


def periodo_texto(filtros: Mapping[str, Any]) -> str:
    """ "15/11/2026 a 14/12/2026" a partir do `FiltrosIndicadores` da resposta."""
    return f"{formatar_data(filtros['inicio'])} a {formatar_data(filtros['fim'])}"


# ------------------------------------------------------------------ CSV
def celula_segura(texto: str) -> str:
    """Prefixa com apóstrofo a célula que o Excel leria como fórmula (=, +, -, @, tab, CR)."""
    return f"'{texto}" if texto.startswith(_INICIO_FORMULA) else texto


def _celula_csv(valor: Any, tipo: str) -> str:
    """Célula do CSV. Todo texto que não é número sai por `celula_segura` (data inválida também)."""
    if valor is None:
        return ""
    if tipo in ("inteiro", "decimal", "percentual"):
        if _nao_finito(valor):
            return ""
        numero = _numero(valor)
        if numero is not None:
            texto = str(int(numero)) if numero == int(numero) else repr(numero)
            return texto.replace(".", ",")
    if tipo == "data":
        return celula_segura(formatar_data(valor))
    if tipo == "data_hora":
        return celula_segura(formatar_data_hora(valor))
    return celula_segura(str(valor))


def gerar_csv(visualizacao: Mapping[str, Any]) -> bytes:
    """CSV da visualização para o Excel em português: `;`, vírgula decimal, UTF-8 com BOM.

    Cabeçalho = rótulos das colunas (percentual ganha "(%)" se o rótulo não tiver); números sem
    separador de milhar; datas DD/MM/AAAA; vazio para nulo. Todo texto passa por `celula_segura`.
    """
    colunas = visualizacao["colunas"]
    cabecalho = []
    for coluna, rotulo in zip(colunas, rotulos_colunas(visualizacao), strict=True):
        if coluna["tipo"] == "percentual" and "%" not in rotulo:
            rotulo = f"{rotulo} (%)"
        cabecalho.append(celula_segura(rotulo))
    saida = io.StringIO()
    escritor = csv.writer(saida, delimiter=";", lineterminator="\r\n")
    escritor.writerow(cabecalho)
    for linha in visualizacao["linhas"]:
        escritor.writerow([_celula_csv(valor, c["tipo"]) for valor, c in zip(linha, colunas, strict=False)])
    return ("﻿" + saida.getvalue()).encode("utf-8")


def nome_arquivo_csv(visualizacao: Mapping[str, Any]) -> str:
    """`painel_G1_2026-11-15_a_2026-12-14.csv` (só código e datas do contrato: nada de texto livre)."""
    filtros = visualizacao.get("filtros") or {}
    inicio = str(filtros.get("inicio", ""))[:10]
    fim = str(filtros.get("fim", ""))[:10]
    sufixo = f"_{inicio}_a_{fim}" if inicio and fim else ""
    codigo = "".join(ch for ch in str(visualizacao.get("codigo", "")) if ch.isalnum())
    return f"painel_{codigo}{sufixo}.csv"


# ------------------------------------------------------------------ gráficos
@dataclass(frozen=True)
class EspecGrafico:
    """Que colunas (pelo `nome` do contrato) o gráfico usa.

    `x`: eixo de categorias ou tempo; `series`: colunas numéricas desenhadas (uma série cada);
    `serie_por`: coluna que separa as séries (formato longo, ex.: situação no G3);
    `unidade`: unidade do resumo em texto ("%" muda a variação para pontos percentuais).
    """

    x: str
    series: tuple[str, ...]
    serie_por: str | None = None
    unidade: str = ""


# O contrato não diz o papel de cada coluna; a web fixa por código (handoff ao Núcleo/Dados).
ESPEC_GRAFICOS: dict[str, EspecGrafico] = {
    # Nomes das colunas das funções gold, que a API devolve sem alias (#195).
    "G1": EspecGrafico("dia", ("quantidade",), unidade="solicitações"),
    "G2": EspecGrafico("servico_nome", ("quantidade",), unidade="solicitações"),
    "G3": EspecGrafico("semana", ("quantidade",), serie_por="situacao_nome", unidade="solicitações"),
    "G4": EspecGrafico("servico_nome", ("mediana_horas", "p90_horas"), unidade="h"),
    "G5": EspecGrafico("semana", ("aprovadas", "reprovadas"), unidade="minutas"),
    "G6": EspecGrafico("servico_nome", ("quantidade",), unidade="perguntas"),
}

ESPEC_GRAFICOS_MOCK: dict[str, EspecGrafico] = {
    # Nomes do modo de teste (`web/mock/painel.json`) e do snapshot convertido no relatório.
    "G1": EspecGrafico("data", ("recebidas",), unidade="solicitações"),
    "G2": EspecGrafico("servico", ("quantidade",), unidade="solicitações"),
    "G3": EspecGrafico("semana", ("quantidade",), serie_por="situacao", unidade="solicitações"),
    "G4": EspecGrafico("servico", ("mediana_horas", "p90_horas"), unidade="h"),
    "G5": EspecGrafico("semana", ("taxa_aprovacao", "taxa_reprovacao"), unidade="%"),
    "G6": EspecGrafico("tema", ("perguntas",), unidade="perguntas"),
}


def espec_valida(visualizacao: Mapping[str, Any]) -> EspecGrafico | None:
    """Espec do gráfico se a resposta tem as colunas esperadas; None = mostrar só a tabela."""
    codigo = str(visualizacao.get("codigo"))
    nomes = {c["nome"] for c in visualizacao["colunas"]}
    for especs in (ESPEC_GRAFICOS, ESPEC_GRAFICOS_MOCK):
        espec = especs.get(codigo)
        if espec is None:
            continue
        necessarias = {espec.x, *espec.series} | ({espec.serie_por} if espec.serie_por else set())
        if necessarias <= nomes:
            return espec
    return None


def registros(visualizacao: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Linhas como dicionários `{nome_da_coluna: valor}` (valores crus, para o gráfico)."""
    nomes = [c["nome"] for c in visualizacao["colunas"]]
    return [dict(zip(nomes, linha, strict=False)) for linha in visualizacao["linhas"]]


def _rotulo_x(valor: Any, tipo: str) -> str:
    return formatar_celula(valor, tipo) if tipo in ("data", "data_hora") else str(valor)


def resumo_grafico(visualizacao: Mapping[str, Any], espec: EspecGrafico) -> str:
    """Resumo em texto sempre visível (AC-20), por regras fixas de `resumo_texto()`.

    Uma frase por série. No formato longo (G3), o resumo usa o total de cada ponto do eixo
    (soma das partes da barra empilhada: é o que a barra mostra, não um indicador novo).
    """
    colunas = {c["nome"]: c for c in visualizacao["colunas"]}
    tipo_x = colunas[espec.x]["tipo"]
    linhas = registros(visualizacao)
    if not linhas:
        return SEM_DADOS
    if espec.serie_por:
        totais: dict[str, float] = {}
        for linha in linhas:
            chave = _rotulo_x(linha[espec.x], tipo_x)
            totais[chave] = totais.get(chave, 0) + (_numero(linha[espec.series[0]]) or 0)
        return resumo_texto(list(totais.items()), "Total de cada barra", espec.unidade)
    frases = []
    for serie in espec.series:
        rotulo = str(colunas[serie].get("rotulo") or serie)
        pontos: Sequence[tuple[str, float | None]] = [
            (_rotulo_x(linha[espec.x], tipo_x), _numero(linha[serie])) for linha in linhas
        ]
        frases.append(resumo_texto(pontos, rotulo, espec.unidade))
    return " ".join(frases)
