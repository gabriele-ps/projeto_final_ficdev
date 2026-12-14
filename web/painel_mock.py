"""Gerador FICTÍCIO do dashboard para o `ClienteMock` (#70). Python puro, sem Streamlit.

Faz o papel das views `gold` enquanto a API não tem as rotas `GET /v1/dashboard/*`: cria, de forma
determinística (semente = data), solicitações e conversas fictícias dos últimos `JANELA_DIAS` dias
e calcula o `ResumoDashboard` e cada `Visualizacao` (G1–G6, T1–T6) com os filtros do contrato.
Tudo aqui é DEMONSTRAÇÃO: os números não representam a SEPLAG-MT.

Coerência garantida (testada): o total de G1 = soma de G2 = soma de T2 = indicador
`solicitacoes_recebidas`; os filtros de período, serviço e situação valem para todas as
visualizações de solicitações; nas de chat (G6, T4, T6 e parte de T5) vale período e serviço.
A página nunca chama este módulo: só o `ClienteMock` (a web não calcula KPI).
"""

from __future__ import annotations

import hashlib
import json
import math
import random
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from componentes.situacao import rotulo_situacao

ARQUIVO = Path(__file__).resolve().parent / "mock" / "painel.json"
JANELA_DIAS = 180  # dias de dados fictícios antes de hoje
PERIODO_PADRAO_DIAS = 30  # contrato FiltroInicio: sem filtros, os últimos 30 dias
PRAZO_DIAS = 5
ENCERRADAS = frozenset({"respondida", "cancelada", "cancelada_por_decurso"})
EM_ANALISE = frozenset(
    {"em_processamento", "aguardando_revisao", "aprovada", "reprovada", "em_correcao", "erro_processamento"}
)
NA_REVISAO = frozenset({"aguardando_revisao", "em_correcao"})
# Ordem fixa das situações (enum `SituacaoSolicitacao`): ordena as linhas de G3 e T1.
ORDEM_SITUACOES: tuple[str, ...] = (
    "recebida",
    "em_processamento",
    "aguardando_revisao",
    "aprovada",
    "respondida",
    "aguardando_complementacao",
    "erro_processamento",
    "reprovada",
    "em_correcao",
    "cancelada_por_decurso",
    "cancelada",
)


@lru_cache(maxsize=1)
def _dados() -> dict[str, Any]:
    return json.loads(ARQUIVO.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _nomes_servicos() -> dict[str, str]:
    caminho = ARQUIVO.parent / "servicos.json"
    return {s["codigo"]: s["nome"] for s in json.loads(caminho.read_text(encoding="utf-8"))}


@lru_cache(maxsize=1)
def _tags_servicos() -> dict[str, str]:
    caminho = ARQUIVO.parent / "servicos.json"
    return {s["codigo"]: s["tag"] for s in json.loads(caminho.read_text(encoding="utf-8"))}


def rotulo(situacao: str) -> str:
    """Rótulo da equipe para a situação (o mesmo da fila)."""
    return rotulo_situacao(situacao, "equipe").texto


@dataclass
class Solicitacao:
    """Solicitação fictícia já com o que as views gold precisariam."""

    protocolo: str
    servico: str
    recebida_em: date
    situacao: str
    prazo: date
    horas: float | None = None
    decisoes: list[tuple[date, str]] = field(default_factory=list)
    revisor: str | None = None
    complementacao: bool = False
    custo: float = 0.0


@dataclass
class Conversa:
    """Conversa fictícia do chat (agregada por dia e serviço)."""

    dia: date
    servico: str
    escalonada: bool
    avaliacao: str | None  # "positiva", "negativa" ou None
    pergunta_sem_evidencia: str | None
    hora: int


def _sorteio(rng: random.Random, pesos: dict[str, int]) -> str:
    return rng.choices(list(pesos), weights=list(pesos.values()))[0]


def _situacao(rng: random.Random, idade: int) -> str:
    if idade == 0:
        tabela = {"recebida": 30, "em_processamento": 30, "aguardando_revisao": 40}
    elif idade <= 3:
        tabela = {
            "aguardando_revisao": 45,
            "em_correcao": 10,
            "aguardando_complementacao": 15,
            "respondida": 20,
            "em_processamento": 5,
            "erro_processamento": 5,
        }
    elif idade <= 12:
        tabela = {
            "aguardando_revisao": 15,
            "em_correcao": 5,
            "aguardando_complementacao": 12,
            "respondida": 60,
            "cancelada": 3,
            "erro_processamento": 2,
            "em_processamento": 3,
        }
    else:
        tabela = {
            "respondida": 85,
            "cancelada": 4,
            "cancelada_por_decurso": 6,
            "aguardando_revisao": 3,
            "aguardando_complementacao": 2,
        }
    return _sorteio(rng, tabela)


def _gerar_dia(dia: date, hoje: date, sequencia: int) -> tuple[list[Solicitacao], list[Conversa]]:
    dados = _dados()
    rng = random.Random(f"painel|{dia.isoformat()}")  # noqa: S311 - dados fictícios, não é segurança
    idade = (hoje - dia).days
    fim_de_semana = dia.weekday() >= 5
    quantidade = rng.randint(0, 2) if fim_de_semana else rng.randint(3, 9)
    solicitacoes: list[Solicitacao] = []
    for indice in range(quantidade):
        servico = _sorteio(rng, dados["pesos_servico"])
        situacao = _situacao(rng, idade)
        item = Solicitacao(
            protocolo=f"SEPLAG-{dia.year}-{700000 + sequencia + indice:06d}",
            servico=servico,
            recebida_em=dia,
            situacao=situacao,
            prazo=dia + timedelta(days=PRAZO_DIAS),
            custo=round(rng.uniform(0.003, 0.012), 4) if situacao != "recebida" else 0.0,
        )
        if situacao == "respondida":
            horas = rng.lognormvariate(3.4, 0.55) * {"SEP01": 1.0, "SEP06": 1.4, "SEP07": 1.2}.get(
                servico, 0.8
            )
            item.horas = round(min(horas, max(idade * 24.0, 4.0)), 1)
            aprovada_em = min(dia + timedelta(days=math.ceil(item.horas / 24)), hoje)
            if rng.random() < 0.18:
                item.decisoes.append((max(dia, aprovada_em - timedelta(days=1)), "reprovar"))
            item.decisoes.append((aprovada_em, "aprovar"))
            item.complementacao = rng.random() < 0.1
        elif situacao == "em_correcao":
            item.decisoes.append((min(dia + timedelta(days=1), hoje), "reprovar"))
        if situacao in NA_REVISAO:
            item.revisor = rng.choice(dados["revisores"])
        if situacao in ("aguardando_complementacao", "cancelada_por_decurso"):
            item.complementacao = True
        solicitacoes.append(item)

    conversas: list[Conversa] = []
    for servico, peso in dados["pesos_chat"].items():
        for _ in range(rng.randint(0, peso)):
            sem_evidencia = rng.random() < 0.15
            sorteio = rng.random()
            avaliacao = "positiva" if sorteio < 0.45 else "negativa" if sorteio < 0.55 else None
            perguntas = dados["perguntas_sem_evidencia"][servico]
            conversas.append(
                Conversa(
                    dia=dia,
                    servico=servico,
                    escalonada=rng.random() < 0.18,
                    avaliacao=avaliacao,
                    pergunta_sem_evidencia=rng.choice(perguntas) if sem_evidencia else None,
                    hora=rng.randint(8, 21) if dia < hoje else 8,  # hoje: nada no futuro
                )
            )
    return solicitacoes, conversas


@lru_cache(maxsize=4)
def _base(hoje: date) -> tuple[tuple[Solicitacao, ...], tuple[Conversa, ...]]:
    solicitacoes: list[Solicitacao] = []
    conversas: list[Conversa] = []
    for atras in range(JANELA_DIAS, -1, -1):
        dia = hoje - timedelta(days=atras)
        novas, faladas = _gerar_dia(dia, hoje, len(solicitacoes))
        solicitacoes += novas
        conversas += faladas
    return tuple(solicitacoes), tuple(conversas)


# ------------------------------------------------------------------ filtros
@dataclass(frozen=True)
class Filtros:
    """Filtros efetivos (schema `FiltrosIndicadores`)."""

    inicio: date
    fim: date
    servicos: tuple[str, ...] = ()
    situacoes: tuple[str, ...] = ()

    def como_contrato(self) -> dict[str, Any]:
        corpo: dict[str, Any] = {"inicio": self.inicio.isoformat(), "fim": self.fim.isoformat()}
        if self.servicos:
            corpo["servicos"] = list(self.servicos)
        if self.situacoes:
            corpo["situacoes"] = list(self.situacoes)
        return corpo


def filtros_efetivos(
    hoje: date,
    inicio: date | None = None,
    fim: date | None = None,
    servicos: tuple[str, ...] = (),
    situacoes: tuple[str, ...] = (),
) -> Filtros:
    """Regra do contrato (`FiltroInicio`): sem datas, 30 dias até hoje; só `fim`, 30 dias até `fim`;
    só `inicio`, de `inicio` até hoje. Não valida `fim < inicio` (o cliente devolve 422 antes)."""
    if fim is None:
        fim = hoje
    if inicio is None:
        inicio = fim - timedelta(days=PERIODO_PADRAO_DIAS - 1)
    return Filtros(inicio, fim, tuple(dict.fromkeys(servicos)), tuple(dict.fromkeys(situacoes)))


def _solicitacoes(filtros: Filtros, hoje: date) -> list[Solicitacao]:
    return [
        s
        for s in _base(hoje)[0]
        if filtros.inicio <= s.recebida_em <= filtros.fim
        and (not filtros.servicos or s.servico in filtros.servicos)
        and (not filtros.situacoes or s.situacao in filtros.situacoes)
    ]


def _solicitacoes_sem_periodo(filtros: Filtros, hoje: date) -> list[Solicitacao]:
    return [
        s
        for s in _base(hoje)[0]
        if (not filtros.servicos or s.servico in filtros.servicos)
        and (not filtros.situacoes or s.situacao in filtros.situacoes)
    ]


def _conversas(filtros: Filtros, hoje: date) -> list[Conversa]:
    return [
        c
        for c in _base(hoje)[1]
        if filtros.inicio <= c.dia <= filtros.fim and (not filtros.servicos or c.servico in filtros.servicos)
    ]


# ------------------------------------------------------------------ cálculos
def _pct(numerador: float, denominador: float) -> float | None:
    return round(100 * numerador / denominador, 1) if denominador else None


def _p90(valores: list[float]) -> float:
    ordenados = sorted(valores)
    return ordenados[max(0, math.ceil(0.9 * len(ordenados)) - 1)]


def _semana(dia: date) -> date:
    return dia - timedelta(days=dia.weekday())


def versao_dados(hoje: date) -> str:
    """Hash curto do "snapshot" do dia (todas as respostas do mesmo dia têm a mesma versão)."""
    return hashlib.sha256(f"painel-mock|{hoje.isoformat()}".encode()).hexdigest()[:12]


def indicadores(filtros: Filtros, hoje: date) -> list[dict[str, Any]]:
    """Os indicadores do topo e do §8.3, com numerador e denominador."""
    textos = _dados()["indicadores"]
    lista = _solicitacoes(filtros, hoje)
    conversas = _conversas(filtros, hoje)
    aprovacoes = [s for s in lista if any(d == "aprovar" for _, d in s.decisoes)]
    no_prazo = sum(1 for s in aprovacoes if max(q for q, d in s.decisoes if d == "aprovar") <= s.prazo)
    positivas = sum(1 for c in conversas if c.avaliacao == "positiva")
    negativas = sum(1 for c in conversas if c.avaliacao == "negativa")
    resolvidas = sum(1 for c in conversas if not c.escalonada and c.avaliacao != "negativa")
    vigentes = _dados()["documentos_vigentes_por_servico"]
    cobertos = sum(1 for quantidade in vigentes.values() if quantidade >= 3)
    processadas = [s for s in lista if s.custo]

    def contagem(codigo: str, valor: int) -> dict[str, Any]:
        return {"codigo": codigo, "valor": valor, "numerador": valor, "denominador": None}

    def razao(codigo: str, numerador: float, denominador: float) -> dict[str, Any]:
        return {
            "codigo": codigo,
            "valor": _pct(numerador, denominador),
            "numerador": numerador,
            "denominador": denominador,
        }

    custo_total = round(sum(s.custo for s in processadas), 4)
    valores = [
        contagem("solicitacoes_recebidas", len(lista)),
        contagem("respondidas", sum(1 for s in lista if s.situacao == "respondida")),
        contagem("em_analise", sum(1 for s in lista if s.situacao in EM_ANALISE)),
        contagem(
            "aguardando_complementacao", sum(1 for s in lista if s.situacao == "aguardando_complementacao")
        ),
        razao("cumprimento_sla", no_prazo, len(aprovacoes)),
        razao("taxa_complementacao", sum(1 for s in lista if s.complementacao), len(lista)),
        razao("taxa_resolucao_sem_escalonamento", resolvidas, len(conversas)),
        razao("satisfacao", positivas, positivas + negativas),
        razao("cobertura_acervo", cobertos, 10),
        {
            "codigo": "custo_medio_atendimento",
            "valor": round(custo_total / len(processadas), 4) if processadas else None,
            "numerador": custo_total,
            "denominador": len(processadas),
        },
    ]
    for item in valores:
        texto = textos[item["codigo"]]
        item.update(nome=texto["nome"], unidade=texto["unidade"], definicao=texto["definicao"])
    return valores


def _linhas(codigo: str, filtros: Filtros, hoje: date) -> list[list[Any]]:
    nomes = _nomes_servicos()
    lista = _solicitacoes(filtros, hoje)
    if codigo == "G1":
        por_dia = Counter(s.recebida_em for s in lista)
        dias = (filtros.fim - filtros.inicio).days + 1
        if not lista:
            return []
        return [
            [(filtros.inicio + timedelta(days=i)).isoformat(), por_dia[filtros.inicio + timedelta(days=i)]]
            for i in range(dias)
        ]
    if codigo in ("G2", "T2"):
        total = len(lista)
        por_servico: dict[str, list[Solicitacao]] = defaultdict(list)
        for s in lista:
            por_servico[s.servico].append(s)
        ordem = sorted(por_servico, key=lambda c: (-len(por_servico[c]), c))
        if codigo == "G2":
            return [[nomes[c], len(por_servico[c]), _pct(len(por_servico[c]), total)] for c in ordem]
        linhas = []
        for c in ordem:
            grupo = por_servico[c]
            decisoes = [d for s in grupo for _, d in s.decisoes]
            horas = [s.horas for s in grupo if s.horas is not None]
            linhas.append(
                [
                    nomes[c],
                    len(grupo),
                    _pct(len(grupo), total),
                    decisoes.count("aprovar"),
                    decisoes.count("reprovar"),
                    sum(1 for s in grupo if s.situacao not in ENCERRADAS),
                    round(statistics.median(horas), 1) if horas else None,
                ]
            )
        return linhas
    if codigo == "G3":
        contagem = Counter((_semana(s.recebida_em), s.situacao) for s in lista)
        chaves = sorted(contagem, key=lambda k: (k[0], ORDEM_SITUACOES.index(k[1])))
        return [[semana.isoformat(), rotulo(sit), contagem[(semana, sit)]] for semana, sit in chaves]
    if codigo == "G4":
        horas_por_servico: dict[str, list[float]] = defaultdict(list)
        for s in lista:
            if s.horas is not None:
                horas_por_servico[s.servico].append(s.horas)
        return [
            [nomes[c], round(statistics.median(h), 1), round(_p90(h), 1), len(h)]
            for c, h in sorted(horas_por_servico.items(), key=lambda par: -statistics.median(par[1]))
        ]
    if codigo == "G5":
        semanas: dict[date, Counter[str]] = defaultdict(Counter)
        for s in _solicitacoes_sem_periodo(filtros, hoje):
            for quando, decisao in s.decisoes:
                if filtros.inicio <= quando <= filtros.fim:
                    semanas[_semana(quando)][decisao] += 1
        linhas = []
        for semana in sorted(semanas):
            aprov, reprov = semanas[semana]["aprovar"], semanas[semana]["reprovar"]
            linhas.append(
                [semana.isoformat(), aprov, reprov, _pct(aprov, aprov + reprov), _pct(reprov, aprov + reprov)]
            )
        return linhas
    if codigo in ("G6", "T4"):
        conversas = [c for c in _conversas(filtros, hoje) if c.pergunta_sem_evidencia]
        tags = _tags_servicos()
        if codigo == "G6":
            por_tema = Counter(tags[c.servico] for c in conversas)
            return [[tema, n] for tema, n in sorted(por_tema.items(), key=lambda p: (-p[1], p[0]))]
        grupos: dict[tuple[str, str], list[Conversa]] = defaultdict(list)
        for c in conversas:
            grupos[(c.pergunta_sem_evidencia or "", c.servico)].append(c)
        linhas = []
        for (pergunta, servico), itens in grupos.items():
            ultima = max(itens, key=lambda c: (c.dia, c.hora))
            local = datetime(ultima.dia.year, ultima.dia.month, ultima.dia.day, ultima.hora)
            instante = local + timedelta(hours=4)  # Cuiabá (UTC-4) → UTC
            linhas.append([pergunta, tags[servico], len(itens), instante.strftime("%Y-%m-%dT%H:%M:%SZ")])
        return sorted(linhas, key=lambda linha: (-linha[2], linha[0]))
    if codigo == "T1":
        abertas = sorted(
            (s for s in lista if s.situacao not in ENCERRADAS), key=lambda s: (s.prazo, s.protocolo)
        )
        return [
            [
                s.protocolo,
                nomes[s.servico],
                rotulo(s.situacao),
                (hoje - s.recebida_em).days,
                s.prazo.isoformat(),
                s.revisor,
            ]
            for s in abertas
        ]
    if codigo == "T3":
        por_revisor: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
        for s in lista:
            if s.situacao in NA_REVISAO and s.revisor:
                contagem_revisor = por_revisor[s.revisor]
                contagem_revisor[0] += 1
                folga = (s.prazo - hoje).days
                if 0 <= folga <= 2:
                    contagem_revisor[1] += 1
                elif folga < 0:
                    contagem_revisor[2] += 1
        return [[revisor, *valores] for revisor, valores in sorted(por_revisor.items())]
    if codigo == "T5":
        bases = {"solicitacoes": len(lista), "conversas": len(_conversas(filtros, hoje))}
        if not any(bases.values()):
            return []
        linhas = []
        for regra in _dados()["regras_qualidade"]:
            avaliados = bases[regra["base"]]
            falhas = math.floor(avaliados * regra["taxa_falha"])
            linhas.append([regra["regra"], avaliados, falhas, _pct(avaliados - falhas, avaliados)])
        return linhas
    if codigo == "T6":
        por_servico_chat = Counter(c.servico for c in _conversas(filtros, hoje))
        linhas = [
            [d["documento"], d["vigencia"], por_servico_chat[d["servico"]] * d["peso"], d["atualizado_em"]]
            for d in _dados()["documentos"]
        ]
        return sorted((linha for linha in linhas if linha[2]), key=lambda linha: (-linha[2], linha[0]))
    raise KeyError(codigo)


def visualizacao(codigo: str, filtros: Filtros, hoje: date) -> dict[str, Any]:
    """`Visualizacao` do contrato para G1–G6 e T1–T6. `KeyError` para código desconhecido."""
    texto = _dados()["visualizacoes"][codigo]
    return {
        "codigo": codigo,
        "titulo": texto["titulo"],
        "tipo": texto["tipo"],
        "colunas": [dict(coluna) for coluna in texto["colunas"]],
        "linhas": _linhas(codigo, filtros, hoje),
        "definicao": texto["definicao"],
        "filtros": filtros.como_contrato(),
        "versao_dados": versao_dados(hoje),
    }
