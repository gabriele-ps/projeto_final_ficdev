"""Testes dos indicadores da gold (#46): o SQL é comparado com um recálculo em pandas a partir de ``app``.

Dados fictícios e reprodutíveis. Cada teste roda numa transação desfeita ao final.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from itertools import zip_longest
from types import SimpleNamespace

import numpy as np
import pandas as pd
import psycopg
import pytest
import test_gold as base
from psycopg import errors

pytestmark = pytest.mark.integration

url_banco = base.url_banco
conn = base.conn
url_cenario = base.url_banco  # um segundo banco, com o cenário gravado uma vez só

AGORA = datetime(2026, 11, 20, 15, 0, tzinfo=UTC)  # sexta-feira, 11h em Cuiabá
HOJE = date(2026, 11, 20)
VISOES = {
    "G1": "kpi_g1",
    "G2": "kpi_g2",
    "G3": "kpi_g3",
    "G4": "kpi_g4",
    "G5": "kpi_g5",
    "G6": "kpi_g6",
    "T1": "tab_t1",
    "T2": "tab_t2",
    "T3": "tab_t3",
    "T4": "tab_t4",
    "T6": "tab_t6",
}
SERVICOS = ["SEP01", "SEP06", "SEP07", "SEP10", "GERAL"]
ABERTAS = {
    *("recebida", "em_processamento", "aguardando_complementacao", "erro_processamento"),
    *("aguardando_revisao", "em_correcao", "reprovada", "aprovada"),
}
PROC, COMPL, REV = "em_processamento", "aguardando_complementacao", "aguardando_revisao"
CAMINHOS = [
    [],
    [PROC],
    [PROC, "erro_processamento"],
    [PROC, COMPL],
    [PROC, COMPL, "cancelada_por_decurso"],
    [PROC, REV],
    [PROC, COMPL, PROC, REV],
    [PROC, REV, "em_correcao"],
    [PROC, REV, "reprovada", "em_correcao", REV],
    [PROC, REV, "aprovada"],
    [PROC, REV, "aprovada", "respondida"],
    [PROC, COMPL, PROC, REV, "aprovada", "respondida"],
    [PROC, REV, "reprovada", "em_correcao", REV, "aprovada", "respondida"],
    [PROC, REV, "em_correcao", REV, "aprovada", REV, "aprovada", "respondida"],
]
DECISOES = {"aprovada": "aprovar", "reprovada": "reprovar", "em_correcao": "corrigir"}

FILTROS = [
    {},
    {"inicio": "2026-11-02", "fim": "2026-11-15"},
    {"inicio": "2026-11-04"},
    {"fim": "2026-11-10"},
    {"servicos": ["SEP07", "SEP06"]},
    {"servicos": ["GERAL"]},
    {"situacoes": ["respondida", "aguardando_revisao"]},
    {
        "inicio": "2026-11-03",
        "fim": "2026-11-18",
        "servicos": ["SEP01", "SEP07"],
        "situacoes": ["respondida"],
    },
    {"inicio": "2026-11-10", "fim": "2026-11-10"},
    {"inicio": "2025-01-01", "fim": "2025-01-10"},
    {"inicio": "2026-11-18", "fim": "2026-12-31"},
]


# ---------------------------------------------------------------- cenário


def _carregar(c: psycopg.Connection, agora: datetime = AGORA) -> None:
    """Carrega a gold e fixa o horário da carga, que é o "agora" dos indicadores."""
    ultima = base._carregar(c)["id_execucao"]
    c.execute(
        "UPDATE silver.execucao_pipeline SET concluido_em ="
        " CASE WHEN id = %s THEN %s ELSE %s::timestamptz - interval '1 day' END WHERE pipeline = 'gold'",
        (ultima, agora, agora),
    )


def _acervo(c: psycopg.Connection, curador: object) -> None:
    """SEP07 e SEP06 cobertos (SEP06 com norma alterada); os outros têm 2 válidos e 1 que não conta."""
    execucao = base._inserir(c, "silver.execucao_pipeline", pipeline="teste")
    terceiro = {
        "SEP07": "situacao = 'vigente'",
        "SEP06": "situacao = 'alterado', vigencia_fim = '2026-11-20'",  # vence hoje: ainda vale
        "SEP05": "situacao = 'revogado'",
        "SEP04": "situacao = 'desconhecida'",
        "SEP03": "vigencia_fim = '2026-11-19'",
        "SEP02": "autorizado = false, autorizado_por = NULL, autorizado_em = NULL,"
        " versao_autorizada_id = NULL",
        "SEP01": "vigencia_inicio = '2026-11-21'",
    }
    numero = 0
    for servico, mudanca in terceiro.items():
        for ultimo in (False, False, True):
            numero += 1
            id_ = base._documento(c, execucao, curador, numero)
            c.execute("UPDATE silver.documento SET servicos = %s WHERE id = %s", ([servico], id_))
            if ultimo:
                c.execute(f"UPDATE silver.documento SET {mudanca} WHERE id = %s", (id_,))


def _criar_cenario(conn: psycopg.Connection) -> None:
    sorteio = random.Random(46)
    inicio = datetime(2026, 11, 1, 4, 0, tzinfo=UTC)  # meia-noite de 01/11 em Cuiabá
    cidadao, *equipe = (base._usuario(conn) for _ in range(4))
    _acervo(conn, equipe[0])

    conversas = []
    for _ in range(40):
        tags = sorteio.sample(SERVICOS, sorteio.choice([0, 1, 2]))
        conversa = base._inserir(conn, "app.conversa", usuario_id=cidadao, tags=tags[:1])
        conversas.append(conversa)
        momento = inicio + timedelta(minutes=sorteio.randrange(19 * 24 * 60))
        for _ in range(sorteio.randint(1, 3)):
            momento = min(momento + timedelta(minutes=5), AGORA)
            pergunta = base._mensagem(conn, conversa, "usuario", tags=tags, criado_em=momento)
            base._custo(conn, "chat", pergunta, "0.0013")
            if sorteio.random() < 0.1:
                continue  # sem resposta
            evidencia = sorteio.random() < 0.6
            resposta = base._mensagem(
                conn,
                conversa,
                "assistente",
                teve_evidencia=evidencia,
                criado_em=momento,
                bloqueada_por_guardrail=not evidencia and sorteio.random() < 0.3,
            )
            for indice in range(1, sorteio.randint(1, 3) + 1 if evidencia else 1):
                base._citacao(conn, resposta, indice, f"SEP07-DOC-{sorteio.randint(1, 5):03d}")
            if sorteio.random() < 0.5:
                base._inserir(
                    conn,
                    "app.feedback",
                    "mensagem_id",
                    mensagem_id=resposta,
                    avaliacao=sorteio.choice(["positivo", "positivo", "negativo"]),
                )

    for n in range(70):
        momento = inicio + timedelta(minutes=sorteio.randrange(15 * 24 * 60))
        criado_em, passos, decisoes = momento, [], []
        for passo in CAMINHOS[n % len(CAMINHOS)]:
            momento += timedelta(minutes=sorteio.randrange(1, 900))
            passos.append(f"{passo}@{momento.isoformat()}")
            # A correção automática depois da reprovação não é uma decisão.
            if passo in DECISOES and not (len(passos) > 1 and passos[-2].startswith("reprovada")):
                decisoes.append((DECISOES[passo], momento))
        prazo_sla = (criado_em + timedelta(days=sorteio.choice([0, 1, 2, 5, 8, 12]))).date()
        solicitacao = base._solicitacao(
            conn,
            cidadao,
            " ".join(passos),
            criado_em=criado_em.isoformat(),
            servico_codigo=sorteio.choice(SERVICOS),
            responsavel_id=sorteio.choice([None, *equipe]),
            prazo_sla=prazo_sla if n % 10 else None,
            prazo=prazo_sla + timedelta(days=3),
            conversa_id=conversas[n // 5] if n % 5 == 0 else None,
        )
        base._custo(conn, "processar_solicitacao", solicitacao, "0.02", None if n % 7 == 0 else "0.005")
        for decisao, em in decisoes:
            base._revisao(conn, solicitacao, sorteio.choice(equipe), decisao, em.isoformat())
    _carregar(conn)


@pytest.fixture(scope="module")
def banco_com_cenario(url_cenario: str) -> str:
    with psycopg.connect(url_cenario) as c:
        _criar_cenario(c)
    return url_cenario


@pytest.fixture
def cenario(banco_com_cenario: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(banco_com_cenario) as c:
        yield c
        c.rollback()


# ---------------------------------------------------------------- recálculo em pandas


def _ler(c: psycopg.Connection, consulta: str) -> pd.DataFrame:
    cursor = c.execute(consulta)
    return pd.DataFrame(cursor.fetchall(), columns=[d.name for d in cursor.description])


def _dia(serie: pd.Series) -> pd.Series:
    return pd.to_datetime(serie, utc=True).dt.tz_convert("America/Cuiaba").dt.date


def _semana(dia: date) -> date:
    return dia - timedelta(days=dia.weekday())


def _pct(parte: float, total: float) -> float | None:
    return 100 * parte / total if total else None


def _mediana(serie: pd.Series) -> float | None:
    return float(serie.median()) if serie.notna().any() else None


def _recalcular(c: psycopg.Connection, filtro: dict) -> dict[str, list[tuple]]:
    """Refaz todos os indicadores sem usar nada da gold, a não ser os nomes das dimensões."""
    inicio = date.fromisoformat(filtro.get("inicio", "2000-01-01"))
    fim = date.fromisoformat(filtro.get("fim", "2100-01-01"))
    servicos, situacoes = filtro.get("servicos"), filtro.get("situacoes")
    nome_servico = dict(c.execute("SELECT codigo, nome FROM gold.dim_servico").fetchall())
    nome_situacao = dict(c.execute("SELECT codigo, nome FROM gold.dim_situacao").fetchall())
    pseudonimo = {
        u: f"Revisor {n:02d}"
        for u, n in c.execute("SELECT usuario_id, numero FROM silver.revisor_pseudonimo")
    }

    # Solicitações e decisões
    sol = _ler(
        c,
        "SELECT s.id, protocolo, servico_codigo AS servico, situacao::text, prazo, prazo_sla, responsavel_id,"
        " conversa_id, criado_em, (SELECT coalesce(sum(l.custo_usd), 0)::float FROM audit.chamada_llm l"
        "  JOIN audit.execucao_agente e ON e.id = l.execucao_id WHERE e.alvo_id = s.id) AS custo"
        " FROM app.solicitacao s",
    )
    hist = _ler(c, "SELECT solicitacao_id, para::text, ocorrido_em FROM app.historico_situacao")
    sol["dia"] = _dia(sol.criado_em)
    respondida = hist[hist.para == "respondida"].groupby("solicitacao_id").ocorrido_em.min()
    sol["horas"] = [
        (respondida[i] - criado).total_seconds() / 3600 if i in respondida.index else np.nan
        for i, criado in zip(sol.id, sol.criado_em, strict=True)
    ]
    rev = _ler(
        c,
        "SELECT d.solicitacao_id AS id, r.decisao, r.decidido_em FROM app.revisao r"
        " JOIN app.dicionario_resposta d ON d.id = r.alvo_id",
    )
    rev["dia_decisao"] = _dia(rev.decidido_em)
    sol["aprovada"] = sol.id.isin(rev[rev.decisao == "aprovar"].id)
    sol["reprovada"] = sol.id.isin(rev[rev.decisao == "reprovar"].id)
    sol["complementada"] = sol.id.isin(hist[hist.para == COMPL].solicitacao_id)
    sol["aberta"] = sol.situacao.isin(ABERTAS)
    com_solicitacao = set(sol.conversa_id.dropna())
    if servicos:
        sol = sol[sol.servico.isin(servicos)]
    if situacoes:
        sol = sol[sol.situacao.isin(situacoes)]
    rev = rev.merge(sol[["id", "prazo_sla"]], on="id")
    rev = rev[(rev.dia_decisao >= inicio) & (rev.dia_decisao <= fim)]
    sol = sol[(sol.dia >= inicio) & (sol.dia <= fim)]

    # Chat: cada resposta fecha uma interação
    msg = _ler(
        c,
        "SELECT m.id, m.conversa_id, m.papel, m.ordem, m.tags, v.tags AS tags_conversa, m.teve_evidencia,"
        " m.bloqueada_por_guardrail AS bloqueada,"
        " m.criado_em, f.avaliacao, (SELECT coalesce(sum(l.custo_usd), 0)::float FROM audit.chamada_llm l"
        "  JOIN audit.execucao_agente e ON e.id = l.execucao_id WHERE e.alvo_id = m.id) AS custo,"
        " (SELECT array_agg(documento_id) FROM app.citacao c WHERE c.mensagem_id = m.id) AS docs"
        " FROM app.mensagem m JOIN app.conversa v ON v.id = m.conversa_id"
        " LEFT JOIN app.feedback f ON f.mensagem_id = m.id ORDER BY m.conversa_id, m.ordem",
    )
    interacoes, conversas = [], []
    for conversa, mensagens in msg.groupby("conversa_id"):
        grupos, atual = [], []
        for m in mensagens.itertuples():
            atual.append(m)
            if m.papel == "assistente":
                grupos.append(atual)
                atual = []
        grupos += [atual] if atual else []
        desta = []
        for grupo in grupos:
            final = grupo[-1]
            respondida_ = final.papel == "assistente"
            tags = {t for m in grupo for t in m.tags} or set(final.tags_conversa) or {"NAO_INFORMADO"}
            desta.append(
                SimpleNamespace(
                    dia=_dia(pd.Series([final.criado_em]))[0],
                    servicos=tags,
                    sem_evidencia=respondida_ and not final.bloqueada and not final.teve_evidencia,
                    avaliacao=final.avaliacao if respondida_ else None,
                    docs=final.docs or [],
                )
            )
        interacoes += desta
        ultima = mensagens.criado_em.max()
        conversas.append(
            SimpleNamespace(
                dia=_dia(pd.Series([ultima]))[0],
                servicos=set().union(*(i.servicos for i in desta)),
                resolvida=AGORA - ultima >= timedelta(hours=24)
                and conversa not in com_solicitacao
                and not (mensagens.avaliacao == "negativo").any(),
                custo=mensagens.custo.sum(),
            )
        )

    def no_filtro(x: SimpleNamespace) -> bool:
        return inicio <= x.dia <= fim and (not servicos or bool(x.servicos & set(servicos)))

    interacoes = [i for i in interacoes if no_filtro(i)]
    conversas = [v for v in conversas if no_filtro(v)]

    def dias(existentes: pd.Series) -> list[date]:
        primeiro = inicio if "inicio" in filtro else min(existentes, default=None)
        if primeiro is None:
            return []
        ultimo = min(fim, HOJE)
        return [primeiro + timedelta(days=n) for n in range((ultimo - primeiro).days + 1)]

    r: dict[str, list[tuple]] = {}
    r["G1"] = [(d, int((sol.dia == d).sum())) for d in dias(sol.dia)]
    ordenados = sorted(sol.servico.unique(), key=lambda s: (-(sol.servico == s).sum(), s))
    grupo = {s: sol[sol.servico == s] for s in ordenados}
    r["G2"] = [(s, nome_servico[s], len(g), _pct(len(g), len(sol))) for s, g in grupo.items()]
    semanas = sol.assign(semana=[_semana(d) for d in sol.dia])
    r["G3"] = [
        (semana, situacao, nome_situacao[situacao], len(g))
        for (semana, situacao), g in semanas.groupby(["semana", "situacao"])
    ]
    r["G4"] = [
        (s, nome_servico[s], int(g.horas.count()), g.horas.median(), g.horas.quantile(0.9))
        for s, g in sorted(grupo.items())
        if g.horas.notna().any()
    ]
    julgadas = rev[rev.decisao.isin(["aprovar", "reprovar"])]
    semana_rev = julgadas.dia_decisao.map(_semana)
    r["G5"] = []
    for semana in sorted({_semana(d) for d in dias(julgadas.dia_decisao)}):
        da_semana = julgadas[semana_rev == semana] if len(julgadas) else julgadas
        aprovadas = int((da_semana.decisao == "aprovar").sum())
        r["G5"].append((semana, aprovadas, len(da_semana) - aprovadas, _pct(aprovadas, len(da_semana))))
    temas: dict[str, list[date]] = {}
    for i in interacoes:
        if i.sem_evidencia:
            for s in i.servicos & set(servicos or i.servicos):
                temas.setdefault(s, []).append(i.dia)
    temas = dict(sorted(temas.items(), key=lambda t: (-len(t[1]), t[0])))
    r["G6"] = [(s, nome_servico[s], len(d)) for s, d in temas.items()]
    r["T4"] = [(s, nome_servico[s], len(d), max(d)) for s, d in temas.items()]

    abertas = sol[sol.aberta].sort_values(["dia", "protocolo"])
    r["T1"] = [
        (
            *(s.protocolo, s.servico, nome_servico[s.servico], s.situacao, nome_situacao[s.situacao]),
            (HOJE - s.dia).days,
            s.prazo if s.situacao == COMPL else s.prazo_sla,
            pseudonimo.get(s.responsavel_id),
        )
        for s in abertas.itertuples()
    ]
    r["T2"] = [
        (
            *(s, nome_servico[s], len(g), _pct(len(g), len(sol)), int(g.aprovada.sum())),
            *(int(g.reprovada.sum()), int(g.aberta.sum()), _mediana(g.horas)),
        )
        for s, g in grupo.items()
    ]
    em_analise = sol[sol.situacao.isin([REV, "em_correcao"])]
    d2 = np.busday_offset(HOJE, 2, roll="backward").astype(object)
    filas: dict[str | None, list] = {}
    for s in em_analise.itertuples():
        linha = filas.setdefault(pseudonimo.get(s.responsavel_id), [0, 0, 0])
        linha[0] += 1
        if s.prazo_sla is not None:
            linha[1] += HOJE <= s.prazo_sla <= d2
            linha[2] += s.prazo_sla < HOJE
    r["T3"] = [(n, *v) for n, v in sorted(filas.items(), key=lambda f: (f[0] is None, f[0]))]
    docs = pd.Series([d for i in interacoes for d in i.docs], dtype=object).value_counts()
    catalogo = _ler(
        c,
        "SELECT d.id, titulo, situacao, vigencia_inicio, vigencia_fim, baixado_em FROM silver.documento d"
        " JOIN silver.documento_versao v ON v.documento_id = d.id AND v.ativa",
    )
    catalogo["baixado"] = _dia(catalogo.baixado_em)
    catalogo = catalogo.drop(columns="baixado_em").astype(object).set_index("id")
    r["T6"] = [
        (d, *catalogo.loc[d].iloc[:4], int(docs[d]), catalogo.loc[d].baixado)
        for d in sorted(docs.index, key=lambda d: (-docs[d], d))
    ]

    # Indicadores: (código, valor, numerador, denominador)
    no_prazo = [d <= p for d, p in zip(rev.dia_decisao, rev.prazo_sla, strict=True) if p is not None]
    avaliadas = [i.avaliacao for i in interacoes if isinstance(i.avaliacao, str)]
    cobertos = {"SEP06", "SEP07"}
    do_filtro = {f"SEP{n:02d}" for n in range(1, 11)} & set(servicos or nome_servico)
    custo, atendimentos = sol.custo.sum(), len(sol)
    if not situacoes:
        custo, atendimentos = custo + sum(v.custo for v in conversas), atendimentos + len(conversas)
    sem_custo = c.execute("SELECT count(*) FROM audit.chamada_llm WHERE custo_usd IS NULL").fetchone()[0]
    if custo == 0 and sem_custo:
        custo = None
    fracoes = {
        "taxa_aprovacao": (int((julgadas.decisao == "aprovar").sum()), len(julgadas)),
        "cumprimento_sla": (sum(no_prazo), len(no_prazo)),
        "taxa_complementacao": (int(sol.complementada.sum()), len(sol)),
        "resolucao_sem_escalonamento": (sum(v.resolvida for v in conversas), len(conversas)),
        "satisfacao": (avaliadas.count("positivo"), len(avaliadas)),
        "cobertura_acervo": (len(cobertos & do_filtro), len(do_filtro)),
    }
    r["indicadores"] = [
        ("solicitacoes_recebidas", len(sol), None, None),
        ("pendencias_abertas", len(abertas), None, None),
        ("tempo_mediano_resposta", _mediana(sol.horas), None, None),
        *((codigo, _pct(n, d), n, d) for codigo, (n, d) in fracoes.items()),
        ("perguntas_sem_evidencia", sum(i.sem_evidencia for i in interacoes), None, None),
        ("custo_medio_atendimento", custo / atendimentos if custo else None, custo, atendimentos),
        ("chamadas_sem_custo", sem_custo, None, None),
    ]
    return r


def _consultar(c: psycopg.Connection, funcao: str, filtro: dict, colunas: str = "*") -> list[tuple]:
    parametros = [filtro.get(k) for k in ("inicio", "fim", "servicos", "situacoes")]
    return c.execute(
        f"SELECT {colunas} FROM gold.{funcao}(%s::date, %s::date, %s::text[], %s::text[])", parametros
    ).fetchall()


def _conferir(obtido: list[tuple], esperado: list[tuple], rotulo: str) -> None:
    for linha, (a, b) in enumerate(zip_longest(obtido, esperado)):
        assert a is not None and b is not None, f"{rotulo} linha {linha}: {a} != {b}"
        for x, y in zip(a, b, strict=True):
            if isinstance(y, (int, float)) and x is not None:
                assert float(x) == pytest.approx(float(y), abs=0.0051), f"{rotulo} linha {linha}: {a} != {b}"
            else:
                assert x == y, f"{rotulo} linha {linha}: {a} != {b}"


def _indicadores(c: psycopg.Connection, filtro: dict) -> dict[str, tuple]:
    linhas = _consultar(c, "indicadores", filtro, "codigo, valor, numerador, denominador")
    return {codigo: (valor, n, d) for codigo, valor, n, d in linhas}


def _snapshot(c: psycopg.Connection, filtro: dict | None = None) -> dict:
    return c.execute("SELECT gold.snapshot_indicadores(%s::jsonb)", (json.dumps(filtro or {}),)).fetchone()[0]


# ---------------------------------------------------------------- SQL × pandas


def test_sql_bate_com_o_recalculo_em_pandas(cenario: psycopg.Connection) -> None:
    for filtro in FILTROS:
        esperado = _recalcular(cenario, filtro)
        for codigo, funcao in VISOES.items():
            _conferir(_consultar(cenario, funcao, filtro), esperado[codigo], f"{codigo} {filtro}")
        obtido = _consultar(cenario, "indicadores", filtro, "codigo, valor, numerador, denominador")
        _conferir(sorted(obtido), sorted(esperado["indicadores"]), f"indicadores {filtro}")
        # O custo é de centésimos de dólar: precisa de uma comparação mais fina.
        assert [float(v) if v is not None else None for v in obtido[-2][1:]] == pytest.approx(
            esperado["indicadores"][-2][1:], abs=1e-6
        )
    # O cenário exercita tudo: sem filtro, nenhuma visão é vazia e nenhum percentual é 0, 100 ou nulo.
    tudo = _recalcular(cenario, {})
    assert all(tudo.values())
    assert all(linha[1] for linha in tudo["indicadores"])
    assert all(0 < linha[2] < linha[3] for linha in tudo["indicadores"][3:9])


def test_totais_batem_entre_si_e_com_a_origem(cenario: psycopg.Connection) -> None:
    total = cenario.execute("SELECT count(*) FROM app.solicitacao").fetchone()[0]
    posicao = {"kpi_g1": 1, "kpi_g2": 2, "kpi_g3": 3, "tab_t2": 2}
    somas = {f: sum(linha[i] for linha in _consultar(cenario, f, {})) for f, i in posicao.items()}
    assert set(somas.values()) == {total}
    assert len(_consultar(cenario, "tab_t1", {})) == _indicadores(cenario, {})["pendencias_abertas"][0]


# ---------------------------------------------------------------- bordas


def test_periodo_inclui_as_duas_pontas_no_fuso_de_cuiaba(conn: psycopg.Connection) -> None:
    usuario = base._usuario(conn)
    for horario in ("2026-11-05T03:59:59Z", "2026-11-05T04:00Z", "2026-11-07T03:59:59Z", "2026-11-07T04:00Z"):
        base._solicitacao(conn, usuario, criado_em=horario)  # 04, 05, 06 e 07/11 em Cuiabá
    _carregar(conn)
    filtro = {"inicio": "2026-11-05", "fim": "2026-11-06"}
    assert _consultar(conn, "kpi_g1", filtro) == [(date(2026, 11, 5), 1), (date(2026, 11, 6), 1)]


def test_conversa_encerra_com_24_horas_sem_mensagem(conn: psycopg.Connection) -> None:
    usuario = base._usuario(conn)
    for atraso in (timedelta(hours=24), timedelta(hours=23, minutes=59)):
        conversa = base._inserir(conn, "app.conversa", usuario_id=usuario)
        base._mensagem(conn, conversa, "usuario", criado_em=AGORA - atraso)
    _carregar(conn)
    assert _indicadores(conn, {})["resolucao_sem_escalonamento"] == (50, 1, 2)


def test_conversa_vale_pela_ultima_mensagem_e_entra_inteira(conn: psycopg.Connection) -> None:
    """A avaliação negativa de antes do período ainda conta contra a conversa."""
    conversa = base._inserir(conn, "app.conversa", usuario_id=base._usuario(conn))
    base._mensagem(conn, conversa, "usuario", criado_em="2026-11-05T15:00Z", tags=["SEP01"])
    resposta = base._mensagem(
        conn, conversa, "assistente", criado_em="2026-11-05T15:00Z", teve_evidencia=True
    )
    base._inserir(conn, "app.feedback", "mensagem_id", mensagem_id=resposta, avaliacao="negativo")
    base._mensagem(conn, conversa, "usuario", criado_em="2026-11-10T15:00Z", tags=["SEP07"])
    _carregar(conn)

    def resolucao(filtro: dict) -> tuple:
        return _indicadores(conn, filtro)["resolucao_sem_escalonamento"]

    assert resolucao({"inicio": "2026-11-06", "servicos": ["SEP01"]}) == (0, 0, 1)
    assert resolucao({"fim": "2026-11-09"}) == (None, 0, 0)


def test_sla_vence_no_fim_do_dia_e_conta_toda_decisao(conn: psycopg.Connection) -> None:
    revisor = base._usuario(conn)
    for prazo, decisao in (
        ("2026-11-04", "corrigir"),  # decidida no próprio dia do prazo
        ("2026-11-03", "aprovar"),  # um dia depois
        (None, "reprovar"),  # sem prazo: fora da conta
    ):
        solicitacao = base._solicitacao(conn, revisor, prazo_sla=prazo)
        base._revisao(conn, solicitacao, revisor, decisao, "2026-11-05T03:59Z")  # 04/11 em Cuiabá
    _carregar(conn)
    indicadores = _indicadores(conn, {})
    assert indicadores["cumprimento_sla"] == (50, 1, 2)
    assert indicadores["taxa_aprovacao"] == (50, 1, 2)  # corrigir não entra


def test_custo_desconhecido_nao_aparece_como_zero(conn: psycopg.Connection) -> None:
    usuario = base._usuario(conn)
    solicitacao = base._solicitacao(conn, usuario)
    base._custo(conn, "processar_solicitacao", solicitacao, "0")
    _carregar(conn)
    assert _indicadores(conn, {})["custo_medio_atendimento"] == (0, 0, 1)  # zero conhecido
    base._custo(conn, "processar_solicitacao", solicitacao, None, None)
    _carregar(conn)
    indicadores = _indicadores(conn, {})
    assert indicadores["custo_medio_atendimento"] == (None, None, 1)
    assert indicadores["chamadas_sem_custo"] == (2, None, None)
    base._custo(conn, "processar_solicitacao", solicitacao, "0.03")
    _carregar(conn)
    assert [float(v) for v in _indicadores(conn, {})["custo_medio_atendimento"]] == [0.03, 0.03, 1]
    # A contagem é geral: não muda com filtro que exclui a solicitação.
    assert _indicadores(conn, {"servicos": ["SEP01"]})["chamadas_sem_custo"] == (2, None, None)


def test_vencendo_conta_dias_uteis(conn: psycopg.Connection) -> None:
    """Hoje é sexta: dois dias úteis à frente é terça."""
    usuario = base._usuario(conn)
    caminho = f"{PROC}@2026-11-03T13:00Z {REV}@2026-11-03T14:00Z"
    for prazo in ("2026-11-19", "2026-11-20", "2026-11-24", "2026-11-25"):
        base._solicitacao(conn, usuario, caminho, prazo_sla=prazo)
    _carregar(conn)
    assert _consultar(conn, "tab_t3", {}) == [(None, 4, 2, 1)]


def test_sem_dados_devolve_nulo_e_nunca_zero_ou_cem(conn: psycopg.Connection) -> None:
    _carregar(conn)
    filtro = {"inicio": "2026-11-02", "fim": "2026-11-03"}
    assert _consultar(conn, "kpi_g1", filtro) == [(date(2026, 11, 2), 0), (date(2026, 11, 3), 0)]
    assert _consultar(conn, "kpi_g5", filtro) == [(date(2026, 11, 2), 0, 0, None)]
    for funcao in VISOES.values():
        assert _consultar(conn, funcao, {}) == []
    contagens = {
        *("solicitacoes_recebidas", "pendencias_abertas", "perguntas_sem_evidencia", "chamadas_sem_custo")
    }
    valores = {codigo: linha[0] for codigo, linha in _indicadores(conn, {}).items()}
    assert valores.pop("cobertura_acervo") == 0  # o denominador são os 10 serviços
    assert valores == {codigo: 0 if codigo in contagens else None for codigo in valores}
    assert _indicadores(conn, {"servicos": ["GERAL"]})["cobertura_acervo"] == (None, 0, 0)
    assert _snapshot(conn)["visualizacoes"]["G2"] == []


def test_lista_vazia_e_o_mesmo_que_sem_filtro(cenario: psycopg.Connection) -> None:
    for funcao in (*VISOES.values(), "indicadores"):
        assert _consultar(cenario, funcao, {"servicos": [], "situacoes": []}) == _consultar(
            cenario, funcao, {}
        )


# ---------------------------------------------------------------- snapshot


def test_snapshot_traz_os_mesmos_numeros_das_funcoes(cenario: psycopg.Connection) -> None:
    filtro = {"inicio": "2026-11-02", "fim": "2026-11-18", "servicos": ["SEP07", "SEP01"]}
    s = _snapshot(cenario, filtro)
    assert set(s) == {
        *("filtros", "data_referencia", "indicadores", "visualizacoes", "versao_dados", "gerado_em")
    }
    assert s["filtros"] == filtro | {"servicos": ["SEP01", "SEP07"]}
    assert s["data_referencia"] == HOJE.isoformat()
    for codigo, funcao in (VISOES | {"indicadores": "indicadores"}).items():
        if codigo not in ("T1", "T3", "T6"):
            linhas = [linha for (linha,) in _consultar(cenario, funcao, filtro, f"to_jsonb({funcao}.*)")]
            assert (s["visualizacoes"] | {"indicadores": s["indicadores"]})[codigo] == linhas
    visoes = s["visualizacoes"]
    assert set(visoes) == set(VISOES)
    t1, t3 = _consultar(cenario, "tab_t1", filtro), _consultar(cenario, "tab_t3", filtro)
    assert sum(linha["quantidade"] for linha in visoes["T1"]) == len(t1) > 0
    assert sum(linha["vencidas"] for linha in visoes["T1"]) == sum(
        linha[6] is not None and linha[6] < HOJE for linha in t1
    )
    (resumo,) = visoes["T3"]
    assert [resumo[k] for k in ("em_analise", "vencendo", "vencidas")] == [
        sum(linha[i] for linha in t3) for i in (1, 2, 3)
    ]
    assert [linha["citacoes"] for linha in visoes["T6"]] == [
        linha[5] for linha in _consultar(cenario, "tab_t6", filtro)
    ]


def test_versao_dados_depende_so_dos_dados_e_dos_filtros(cenario: psycopg.Connection) -> None:
    original = _snapshot(cenario, {"servicos": ["SEP01", "SEP07"]})
    versao = original["versao_dados"]
    assert re.fullmatch(r"[0-9a-f]{64}", versao)
    cenario.execute("SET LOCAL TimeZone = 'Asia/Tokyo'")
    cenario.execute("SET LOCAL DateStyle = 'SQL, DMY'")
    equivalente = {"servicos": ["SEP07", "SEP01", "SEP07"], "situacoes": [], "inicio": None}
    assert _snapshot(cenario, equivalente)["versao_dados"] == versao
    _carregar(cenario)  # nova carga sem mudança na origem
    assert _snapshot(cenario, {"servicos": ["SEP01", "SEP07"]})["versao_dados"] == versao
    assert _snapshot(cenario)["versao_dados"] != versao
    base._solicitacao(cenario, base._usuario(cenario))
    _carregar(cenario)
    assert _snapshot(cenario, {"servicos": ["SEP01", "SEP07"]})["versao_dados"] != versao


def test_versao_dados_e_o_sha256_do_conteudo(cenario: psycopg.Connection) -> None:
    texto, versao = cenario.execute(
        "SELECT (s - 'versao_dados' - 'gerado_em')::text, s ->> 'versao_dados'"
        " FROM gold.snapshot_indicadores('{}') s"
    ).fetchone()
    assert hashlib.sha256(texto.encode()).hexdigest() == versao


def test_snapshot_nao_leva_protocolo_pessoa_nem_texto_livre(cenario: psycopg.Connection) -> None:
    texto = json.dumps(_snapshot(cenario), ensure_ascii=False)
    contas = [
        str(i) for (i,) in cenario.execute("SELECT id FROM app.usuario UNION SELECT id FROM app.conversa")
    ]
    for proibido in ("SEPLAG-2026", "Revisor ", "Norma fictícia", base.PESSOAL, *contas):
        assert proibido not in texto


@pytest.mark.parametrize(
    "filtro",
    [
        {"servico": ["SEP01"]},
        {"servicos": ["SEP99"]},
        {"situacoes": ["inexistente"]},
        {"servicos": [None]},
        {"situacoes": [None]},
        {"servicos": ["SEP01", None]},
        {"servicos": "SEP01"},
        {"inicio": "2026-11-02", "fim": "2026-11-01"},
        {"inicio": "today"},
        {"fim": "infinity"},
        {"inicio": "05/11/2026"},
        {"fim": "x"},
        {"inicio": ""},
        {"inicio": "2026-02-30"},
    ],
)
def test_snapshot_recusa_filtro_invalido(conn: psycopg.Connection, filtro: dict) -> None:
    with pytest.raises(errors.InvalidParameterValue):
        _snapshot(conn, filtro)


# ---------------------------------------------------------------- contrato e direitos


def test_indicadores_no_formato_do_contrato(cenario: psycopg.Connection) -> None:
    for linha in _snapshot(cenario)["indicadores"]:
        assert set(linha) == {
            *("codigo", "nome", "valor", "unidade", "numerador", "denominador", "definicao")
        }
        assert linha["unidade"] in {"contagem", "percentual", "horas", "dolares"}
        assert linha["definicao"]


def test_aplicacao_executa_e_public_nao(cenario: psycopg.Connection) -> None:
    funcoes = cenario.execute(
        "SELECT proname, proacl::text, prosecdef FROM pg_proc WHERE pronamespace = 'gold'::regnamespace"
    ).fetchall()
    assert {nome for nome, _, _ in funcoes} >= {*VISOES.values(), "indicadores", "snapshot_indicadores"}
    for nome, acl, _ in funcoes:
        assert "seplag_app=X/" in acl, nome
        assert not re.search(r"[{,]=X/", acl), nome  # PUBLIC
    assert {nome for nome, _, definer in funcoes if definer} == {"carregar"}
    cenario.execute("SET LOCAL ROLE seplag_app")
    assert _snapshot(cenario)["data_referencia"] == HOJE.isoformat()
    for funcao in (*VISOES.values(), "indicadores"):
        assert _consultar(cenario, funcao, {})
