"""Gráficos Altair do dashboard (E05, AC-19). Sem Streamlit: devolve `alt.Chart` (testável por `to_dict`).

Regras (wireframes E05 e skill de dataviz):
- uma série: azul da marca (`primaria`), rótulo de valor em cada barra;
- duas ou mais séries: paleta categórica validada (ordem fixa, nunca reciclada), e a cor nunca é o
  único jeito de distinguir: tracejado (`strokeDash`) e forma do marcador nas linhas, forma do
  marcador no p90 do G4, borda tracejada por situação no G3, legenda sempre visível;
- a cor segue a entidade (situação, série), não a posição: filtrar não repinta o que sobrou;
- um eixo só (nada de eixo duplo); grade discreta; dica (tooltip) com os valores formatados.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

import altair as alt
import pandas as pd
from cliente_api import SITUACOES_SOLICITACAO
from estilo.tokens import FONTE, NORMAL

from componentes.painel import EspecGrafico, formatar_celula, registros
from componentes.situacao import rotulo_situacao

COR_UNICA = NORMAL["primaria"]
# Paleta categórica de referência (skill dataviz, tema claro): passa CVD e visão normal nos pares
# vizinhos, nesta ordem. Os tons claros ficam abaixo de 3:1 sobre o branco: por isso há legenda,
# rótulos, tabela equivalente e resumo em texto (regra de alívio).
PALETA = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647")
CINZAS = ("#4a5563", "#8a929e", "#c3c8d0")  # situações encerradas/raras: neutros, não matizes novos
# Ordem visual da pilha do G3 (de baixo para cima): as mais comuns embaixo, encerradas em cima.
_PRIORIDADE_PILHA: tuple[str, ...] = (
    "respondida",
    "aprovada",
    "aguardando_revisao",
    "em_correcao",
    "em_processamento",
    "recebida",
    "aguardando_complementacao",
    "erro_processamento",
    "reprovada",
    "cancelada",
    "cancelada_por_decurso",
)
# A lista de situações é a do cliente (enum do contrato); situação que não estiver na prioridade vai
# para o topo, em cinza escuro, sem repintar as outras.
ORDEM_PILHA: tuple[str, ...] = tuple(s for s in _PRIORIDADE_PILHA if s in SITUACOES_SOLICITACAO) + tuple(
    s for s in SITUACOES_SOLICITACAO if s not in _PRIORIDADE_PILHA
)
_CORES_PILHA = PALETA + CINZAS
CORES_SITUACAO: dict[str, str] = {
    rotulo_situacao(s, "equipe").texto: _CORES_PILHA[i] if i < len(_CORES_PILHA) else CINZAS[0]
    for i, s in enumerate(ORDEM_PILHA)
}
# Nome de coluna que pode ir para o Vega-Lite sem ser lido como tipo (`:`) ou campo aninhado (`.`).
_NOME_SEGURO = re.compile(r"^[a-z_][a-z0-9_]*$")
TRACOS = ([1, 0], [6, 3], [2, 2], [8, 2, 2, 2])  # contínuo, tracejado, pontilhado, traço-ponto
FORMAS = ("circle", "square", "diamond", "triangle-up")
ALTURA = 300


def _tipo(visualizacao: Mapping[str, Any], nome: str) -> str:
    return next(c["tipo"] for c in visualizacao["colunas"] if c["nome"] == nome)


def _rotulo(visualizacao: Mapping[str, Any], nome: str) -> str:
    coluna = next(c for c in visualizacao["colunas"] if c["nome"] == nome)
    return str(coluna.get("rotulo") or nome)


def _quadro(visualizacao: Mapping[str, Any]) -> pd.DataFrame:
    """Dados crus + uma coluna `<nome>__txt` formatada por coluna (para dicas e rótulos)."""
    quadro = pd.DataFrame(registros(visualizacao), columns=[c["nome"] for c in visualizacao["colunas"]])
    for coluna in visualizacao["colunas"]:
        nome = coluna["nome"]
        quadro[f"{nome}__txt"] = [formatar_celula(v, coluna["tipo"]) for v in quadro[nome].tolist()]
        if coluna["tipo"] in ("inteiro", "decimal", "percentual"):
            quadro[nome] = pd.to_numeric(quadro[nome], errors="coerce")
        elif coluna["tipo"] in ("data", "data_hora"):
            quadro[nome] = pd.to_datetime(quadro[nome], errors="coerce", utc=coluna["tipo"] == "data_hora")
    return quadro


def _eixo_x(visualizacao: Mapping[str, Any], nome: str) -> alt.X:
    titulo = _rotulo(visualizacao, nome)
    if _tipo(visualizacao, nome) in ("data", "data_hora"):
        return alt.X(f"{nome}:T", title=titulo, axis=alt.Axis(format="%d/%m", labelAngle=0))
    return alt.X(f"{nome}:N", title=titulo, sort=None, axis=alt.Axis(labelAngle=0, labelLimit=140))


def _dicas(visualizacao: Mapping[str, Any], primeira: str) -> list[alt.Tooltip]:
    """Dica com a coluna `primeira` e as demais, formatadas. Colunas com nome fora de
    `_NOME_SEGURO` ficam só na tabela equivalente (o gráfico não quebra por um nome estranho)."""
    nomes = [primeira] + [c["nome"] for c in visualizacao["colunas"] if c["nome"] != primeira]
    return [
        alt.Tooltip(f"{nome}__txt:N", title=_rotulo(visualizacao, nome))
        for nome in nomes
        if _NOME_SEGURO.match(nome)
    ]


def _configurar(grafico: alt.Chart | alt.LayerChart) -> alt.Chart | alt.LayerChart:
    return (
        grafico.properties(height=ALTURA)
        .configure(font=FONTE)
        .configure_axis(
            labelColor=NORMAL["texto_suave"],
            titleColor=NORMAL["texto"],
            gridColor=NORMAL["borda_suave"],
            domainColor=NORMAL["borda"],
            labelFontSize=12,
            titleFontSize=13,
        )
        .configure_legend(
            labelColor=NORMAL["texto"], titleColor=NORMAL["texto"], labelFontSize=12, orient="top"
        )
        .configure_view(stroke=None)
    )


def _barras_uma_serie(
    visualizacao: Mapping[str, Any], espec: EspecGrafico, horizontal: bool
) -> alt.LayerChart:
    quadro = _quadro(visualizacao)
    valor, categoria = espec.series[0], espec.x
    dica = _dicas(visualizacao, categoria)
    eixo_valor = alt.Axis(title=_rotulo(visualizacao, valor), tickMinStep=1)
    if horizontal:
        enc_cat = alt.Y(f"{categoria}:N", title=None, sort=None, axis=alt.Axis(labelLimit=220))
        enc_val = alt.X(f"{valor}:Q", axis=eixo_valor)
        texto_args = {"align": "left", "dx": 4}
    else:
        enc_cat = alt.X(
            f"{categoria}:N",
            title=_rotulo(visualizacao, categoria),
            sort=None,
            axis=alt.Axis(labelAngle=-30, labelLimit=140),
        )
        enc_val = alt.Y(f"{valor}:Q", axis=eixo_valor)
        texto_args = {"baseline": "bottom", "dy": -4}
    base = alt.Chart(quadro).encode(enc_cat, enc_val)
    barras = base.mark_bar(color=COR_UNICA, cornerRadiusEnd=4).encode(tooltip=dica)
    rotulos = base.mark_text(color=NORMAL["texto"], fontSize=12, **texto_args).encode(text=f"{valor}__txt:N")
    return alt.layer(barras, rotulos)


def _linhas(visualizacao: Mapping[str, Any], espec: EspecGrafico) -> alt.Chart:
    """Uma linha por série, cada uma com cor, traço e marcador próprios (formato longo)."""
    quadro = _quadro(visualizacao)
    nomes_series = [_rotulo(visualizacao, s) for s in espec.series]
    partes = []
    for serie, nome in zip(espec.series, nomes_series, strict=True):
        parte = quadro[[espec.x, f"{espec.x}__txt"]].copy()
        parte["serie"] = nome
        parte["valor"] = quadro[serie]
        parte["valor_txt"] = quadro[f"{serie}__txt"]
        partes.append(parte)
    longo = pd.concat(partes, ignore_index=True)
    varias = len(nomes_series) > 1
    cores = [COR_UNICA] if not varias else list(PALETA[: len(nomes_series)])
    legenda = alt.Legend(title=None) if varias else None
    escala_y = alt.Scale(domain=[0, 100]) if espec.unidade == "%" else alt.Undefined
    titulo_y = "Percentual (%)" if espec.unidade == "%" else nomes_series[0]
    return (
        alt.Chart(longo)
        .mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=64, filled=True))
        .encode(
            _eixo_x(visualizacao, espec.x),
            alt.Y("valor:Q", title=titulo_y, scale=escala_y, axis=alt.Axis(tickMinStep=1)),
            alt.Color("serie:N", scale=alt.Scale(domain=nomes_series, range=cores), legend=legenda),
            alt.StrokeDash(
                "serie:N",
                scale=alt.Scale(domain=nomes_series, range=list(TRACOS[: len(nomes_series)])),
                legend=legenda,
            ),
            alt.Shape(
                "serie:N",
                scale=alt.Scale(domain=nomes_series, range=list(FORMAS[: len(nomes_series)])),
                legend=legenda,
            ),
            tooltip=[
                alt.Tooltip(f"{espec.x}__txt:N", title=_rotulo(visualizacao, espec.x)),
                alt.Tooltip("serie:N", title="Série"),
                alt.Tooltip("valor_txt:N", title="Valor"),
            ],
        )
    )


def _pilha(visualizacao: Mapping[str, Any], espec: EspecGrafico) -> alt.Chart:
    """G3: barras empilhadas por situação, ordem e cor fixas, borda tracejada por situação."""
    quadro = _quadro(visualizacao)
    por = espec.serie_por or ""
    conhecidas = list(CORES_SITUACAO)
    novas = [s for s in dict.fromkeys(quadro[por].astype(str)) if s not in CORES_SITUACAO]
    dominio = conhecidas + novas  # situação nova do contrato: cinza escuro, no topo
    cores = list(CORES_SITUACAO.values()) + [CINZAS[0]] * len(novas)
    tracos = [list(TRACOS[i % len(TRACOS)]) for i in range(len(dominio))]
    quadro["ordem"] = [dominio.index(str(s)) for s in quadro[por]]
    legenda = alt.Legend(title=_rotulo(visualizacao, por), orient="right", symbolStrokeWidth=1.5)
    return (
        alt.Chart(quadro)
        .mark_bar(stroke=NORMAL["texto"], strokeWidth=1)
        .encode(
            _eixo_x(visualizacao, espec.x),
            alt.Y(
                f"{espec.series[0]}:Q",
                title=_rotulo(visualizacao, espec.series[0]),
                stack="zero",
                axis=alt.Axis(tickMinStep=1),
            ),
            alt.Color(f"{por}:N", scale=alt.Scale(domain=dominio, range=cores), legend=legenda),
            alt.StrokeDash(f"{por}:N", scale=alt.Scale(domain=dominio, range=tracos), legend=legenda),
            alt.Order("ordem:Q"),
            tooltip=[
                alt.Tooltip(f"{espec.x}__txt:N", title=_rotulo(visualizacao, espec.x)),
                alt.Tooltip(f"{por}:N", title=_rotulo(visualizacao, por)),
                alt.Tooltip(f"{espec.series[0]}__txt:N", title=_rotulo(visualizacao, espec.series[0])),
            ],
        )
    )


def _barra_e_marcador(visualizacao: Mapping[str, Any], espec: EspecGrafico) -> alt.LayerChart:
    """G4: barra para a 1ª série (mediana) e marcador em losango para a 2ª (p90), um eixo só."""
    quadro = _quadro(visualizacao)
    barra, marcador = espec.series[0], espec.series[1]
    nomes = [_rotulo(visualizacao, barra), _rotulo(visualizacao, marcador)]
    dica = _dicas(visualizacao, espec.x)
    # Nome da série como coluna (nunca dentro de expressão Vega: o rótulo vem da API).
    quadro["serie_barra"], quadro["serie_ponto"] = nomes[0], nomes[1]
    cor = alt.Scale(domain=nomes, range=[PALETA[0], PALETA[1]])
    forma = alt.Scale(domain=nomes, range=["square", "diamond"])
    base = alt.Chart(quadro).encode(
        alt.Y(f"{espec.x}:N", title=None, sort=None, axis=alt.Axis(labelLimit=220)), tooltip=dica
    )
    barras = base.mark_bar(cornerRadiusEnd=4, height={"band": 0.6}).encode(
        alt.X(f"{barra}:Q", title="Horas"),
        alt.Color("serie_barra:N", scale=cor, legend=alt.Legend(title=None)),
        alt.Shape("serie_barra:N", scale=forma, legend=alt.Legend(title=None)),
    )
    pontos = base.mark_point(size=140, filled=True, stroke=NORMAL["texto"], strokeWidth=1).encode(
        alt.X(f"{marcador}:Q"),
        alt.Color("serie_ponto:N", scale=cor, legend=alt.Legend(title=None)),
        alt.Shape("serie_ponto:N", scale=forma, legend=alt.Legend(title=None)),
    )
    return alt.layer(barras, pontos).resolve_scale(color="shared", shape="shared")


def montar_grafico(visualizacao: Mapping[str, Any], espec: EspecGrafico) -> alt.Chart | alt.LayerChart:
    """Gráfico Altair conforme `Visualizacao.tipo`, já com fonte, cores e eixos do design system."""
    tipo = visualizacao["tipo"]
    if tipo == "barras_empilhadas":
        grafico = _pilha(visualizacao, espec)
    elif tipo in ("linha", "linha_dupla"):
        grafico = _linhas(visualizacao, espec)
    elif len(espec.series) == 2:
        grafico = _barra_e_marcador(visualizacao, espec)
    else:
        grafico = _barras_uma_serie(visualizacao, espec, horizontal=tipo == "barras_horizontais")
    return _configurar(grafico)
