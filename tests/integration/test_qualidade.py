"""Testes das regras de qualidade de dados e da tabela T5 (#47) num banco descartável.

Todos os dados são FICTÍCIOS. Cada teste roda numa transação desfeita ao final, num banco que começa vazio:
os totais conferidos são exatos.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import psycopg
import pytest
from psycopg import errors, sql
from psycopg.types.json import Jsonb

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
CIFRADO = b"bytes ficticios no lugar do texto cifrado"
VERIFICADO = {"verificado": True, "similaridade": 0.95, "verificado_em": datetime.now(UTC)}
HOJE = (datetime.now(UTC) - timedelta(hours=4)).date()  # America/Cuiaba, UTC-4 sem horário de verão

_spec = importlib.util.spec_from_file_location("migrate_qualidade", RAIZ / "scripts" / "migrate.py")
migrate = importlib.util.module_from_spec(_spec)
sys.modules["migrate_qualidade"] = migrate
_spec.loader.exec_module(migrate)


def _sem_banco(motivo: str) -> None:
    """No CI, banco inacessível é falha; local, é skip."""
    if os.environ.get("CI"):
        pytest.fail(motivo)
    pytest.skip(motivo)


@pytest.fixture(scope="module")
def url_banco() -> Iterator[str]:
    """Banco descartável com todas as migrações do repositório aplicadas."""
    if not os.environ.get("DATABASE_URL"):
        _sem_banco("DATABASE_URL não definida")
    base = migrate.normalizar_url(os.environ["DATABASE_URL"])
    try:
        admin = psycopg.connect(base, autocommit=True, connect_timeout=5)
    except psycopg.Error as erro:
        _sem_banco(f"Postgres inacessível: {type(erro).__name__}")
    nome = f"seplag_dq_{uuid.uuid4().hex[:10]}"
    try:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
        try:
            url = psycopg.conninfo.make_conninfo(base, dbname=nome)
            with psycopg.connect(url, autocommit=True) as conn:
                assert migrate.executar(conn, RAIZ / "db" / "migrations") == 0
            yield url
        finally:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nome)))
    finally:
        admin.close()


@pytest.fixture
def conn(url_banco: str) -> Iterator[psycopg.Connection]:
    with psycopg.connect(url_banco) as c:
        yield c
        c.rollback()


# ---------------------------------------------------------------- dados fictícios


def _inserir(c: psycopg.Connection, tabela: str, **campos: object) -> tuple:
    comando = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING *").format(
        sql.SQL(tabela),
        sql.SQL(", ").join(map(sql.Identifier, campos)),
        sql.SQL(", ").join(sql.Placeholder() * len(campos)),
    )
    return c.execute(comando, list(campos.values())).fetchone()


def _usuario(c: psycopg.Connection) -> uuid.UUID:
    return c.execute("INSERT INTO app.usuario (nome_exibicao) VALUES ('Fictício') RETURNING id").fetchone()[0]


def _solicitacao(c: psycopg.Connection, *caminho: str, historico: bool = True, **campos: object) -> tuple:
    """Cria a solicitação, percorre as situações de ``caminho`` e devolve (id, protocolo).

    Com ``historico``, grava uma linha para cada mudança, como o domínio faz.
    """
    id_, protocolo = c.execute(
        "INSERT INTO app.solicitacao (usuario_id, servico_codigo, descricao_cifrado, prazo_sla)"
        " VALUES (%s, 'SEP07', %s, %s) RETURNING id, protocolo",
        (_usuario(c), CIFRADO, campos.get("prazo_sla")),
    ).fetchone()
    atual = None
    for destino in ("recebida", *caminho):
        if atual:
            c.execute("UPDATE app.solicitacao SET situacao = %s WHERE id = %s", (destino, id_))
        if historico:
            c.execute(
                "INSERT INTO app.historico_situacao (solicitacao_id, de, para, ator_papel)"
                " VALUES (%s, %s, %s, 'sistema')",
                (id_, atual, destino),
            )
        atual = destino
    return id_, protocolo


def _aprovar(c: psycopg.Connection, solicitacao_id: uuid.UUID) -> None:
    dicionario = c.execute(
        "INSERT INTO app.dicionario_resposta (solicitacao_id, versao, conteudo, origem, situacao)"
        " VALUES (%s, 1, '{}', 'ia', 'aguardando_revisao') RETURNING id",
        (solicitacao_id,),
    ).fetchone()[0]
    c.execute(
        "INSERT INTO app.revisao (alvo_tipo, alvo_id, versao, decisao, revisor_id)"
        " VALUES ('dicionario_resposta', %s, 1, 'aprovar', %s)",
        (dicionario, _usuario(c)),
    )


def _mensagem(c: psycopg.Connection, com_citacao: bool, do_sistema: bool = False) -> uuid.UUID:
    conversa = c.execute(
        "INSERT INTO app.conversa (usuario_id) VALUES (%s) RETURNING id", (_usuario(c),)
    ).fetchone()[0]
    mensagem = c.execute(
        "INSERT INTO app.mensagem (conversa_id, papel, conteudo_cifrado, teve_evidencia, resposta_do_sistema)"
        " VALUES (%s, 'assistente', %s, true, %s) RETURNING id",
        (conversa, CIFRADO, do_sistema),
    ).fetchone()[0]
    if com_citacao:
        c.execute(
            "INSERT INTO app.citacao (mensagem_id, indice, documento_id, titulo, url, trecho, data_acesso)"
            " VALUES (%s, 1, 'SEP07-DOC-001', 'Título fictício', 'https://ficticio.example/1',"
            " 'trecho fictício', %s)",
            (mensagem, HOJE),
        )
    return mensagem


def _execucao_pipeline(c: psycopg.Connection) -> uuid.UUID:
    return c.execute(
        "INSERT INTO silver.execucao_pipeline (pipeline) VALUES ('acervo') RETURNING id"
    ).fetchone()[0]


def _documento(c: psycopg.Connection, numero: int = 1, **campos: object) -> str:
    id_ = f"SEP07-DOC-{numero:03d}"
    dados = {
        "id": id_,
        "titulo": "Documento fictício",
        "orgao": "Órgão fictício",
        "tipo": "portaria",
        "formato": "pdf",
        "url": f"https://ficticio.example/{numero}",
        "data_acesso": HOJE,
        "situacao": "vigente",
        "servicos": ["SEP07"],
        "finalidade": "Teste",
        "confiabilidade": "oficial_primaria",
        "id_execucao": _execucao_pipeline(c),
        **campos,
    }
    _inserir(c, "silver.documento", **dados)
    return id_


def _versao(
    c: psycopg.Connection, documento_id: str, conteudo: bytes = b"arquivo ficticio 1", **campos: object
) -> uuid.UUID:
    sha = hashlib.sha256(conteudo).hexdigest()
    c.execute(
        "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado)"
        " VALUES (%s, 'application/pdf', %s, %s, 'acervo') ON CONFLICT (sha256, origem_dado) DO NOTHING",
        (sha, len(conteudo), conteudo),
    )
    arquivo = c.execute("SELECT id FROM bronze.arquivo WHERE sha256 = %s", (sha,)).fetchone()[0]
    dados = {
        "documento_id": documento_id,
        "versao": 1,
        "arquivo_id": arquivo,
        "url_final": "https://ficticio.example/arquivo",
        "status_extracao": "extraido",
        "id_execucao": _execucao_pipeline(c),
        **campos,
    }
    return _inserir(c, "silver.documento_versao", **dados)[0]


def _fato(
    c: psycopg.Connection,
    documento_id: str,
    numero: int = 1,
    afirmacao: str = "Afirmação fictícia",
    **campos: object,
) -> str:
    id_ = f"SEP07-FATO-{numero:03d}"
    _inserir(
        c,
        "silver.fato",
        id=id_,
        documento_id=documento_id,
        servico_codigo="SEP07",
        tipo_fato="prazo",
        afirmacao=afirmacao,
        trecho_literal="trecho fictício",
        confianca="alta",
        id_execucao=_execucao_pipeline(c),
        **campos,
    )
    return id_


def _evento(c: psycopg.Connection) -> None:
    """Grava o próximo evento de auditoria com a cadeia correta."""
    c.execute("SELECT pg_advisory_xact_lock(7300000002)")
    ultimo = c.execute("SELECT sequencia, hash FROM audit.evento ORDER BY sequencia DESC LIMIT 1").fetchone()
    sequencia, anterior = (ultimo[0] + 1, ultimo[1]) if ultimo else (1, "0" * 64)
    conteudo = {
        "sequencia": sequencia,
        "tipo": "solicitacao.transicao",
        "entidade": "solicitacao",
        "entidade_id": str(uuid.uuid4()),
        "ator_id": None,
        "ator_papel": "sistema",
        "dados": {"para": "em_correcao"},
        "correlation_id": None,
        "ocorrido_em": "2026-12-12T22:00:00.123456+00:00",
    }
    canonico = json.dumps(conteudo, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    linha = {
        **conteudo,
        "dados": Jsonb(conteudo["dados"]),
        "canonico": canonico,
        "hash_anterior": anterior,
        "hash": hashlib.sha256((anterior + canonico).encode()).hexdigest(),
    }
    _inserir(c, "audit.evento", **linha)


def _medir(c: psycopg.Connection, codigo: str) -> tuple[int, int]:
    avaliados, falhas, _ = c.execute("SELECT * FROM qualidade.medir(%s)", (codigo,)).fetchone()
    return avaliados, falhas


# ---------------------------------------------------------------- um caso que passa e um que falha por regra


def _dq01_ok(c: psycopg.Connection) -> None:
    _aprovar(c, _solicitacao(c, "em_processamento", "aguardando_revisao", "aprovada")[0])


def _dq01_falha(c: psycopg.Connection) -> None:
    _solicitacao(c, "em_processamento", "aguardando_revisao", "aprovada")


def _documento_autorizado(
    c: psycopg.Connection, numero: int = 1, conteudo: bytes | None = None, **campos: object
) -> str:
    doc = _documento(c, numero, **campos)
    _autorizar(c, doc, _versao(c, doc, conteudo or f"arquivo {numero}".encode()))
    return doc


def _dq03_ok(c: psycopg.Connection) -> None:
    _documento_autorizado(c, 1, b"arquivo A")
    _documento_autorizado(c, 2, b"arquivo B")


def _dq03_falha(c: psycopg.Connection) -> None:
    _documento_autorizado(c, 1, b"arquivo A")
    _documento_autorizado(c, 2, b"arquivo A")


def _dq04_ok(c: psycopg.Connection) -> None:
    doc = _documento(c)
    _fato(c, doc, 1, "Prazo de dez dias", **VERIFICADO)
    _fato(c, doc, 2, "Prazo de vinte dias", **VERIFICADO)


def _dq04_falha(c: psycopg.Connection) -> None:
    doc = _documento(c)
    _fato(c, doc, 1, "Prazo de dez dias", **VERIFICADO)
    _fato(c, doc, 2, "  prazo DE dez \t  dias ", **VERIFICADO)


def _dq09_ok(c: psycopg.Connection) -> None:
    doc = _documento(c)
    _autorizar(c, doc, _versao(c, doc))


def _dq09_falha(c: psycopg.Connection) -> None:
    doc = _documento(c)
    antiga = _versao(c, doc)
    _autorizar(c, doc, antiga)
    c.execute("UPDATE silver.documento_versao SET ativa = false WHERE id = %s", (antiga,))
    _versao(c, doc, b"arquivo ficticio 2", versao=2)


def _autorizar(c: psycopg.Connection, documento_id: str, versao_id: uuid.UUID) -> None:
    c.execute(
        "UPDATE silver.documento SET autorizado = true, autorizado_por = %s, autorizado_em = now(),"
        " versao_autorizada_id = %s WHERE id = %s",
        (_usuario(c), versao_id, documento_id),
    )


def _dq10_ok(c: psycopg.Connection) -> None:
    _evento(c)
    _evento(c)


def _dq10_falha(c: psycopg.Connection) -> None:
    _dq10_ok(c)
    c.execute("SET LOCAL session_replication_role = replica")  # simula quem contorna os triggers
    c.execute("UPDATE audit.evento SET dados = '{\"n\": 99}' WHERE sequencia = 2")
    c.execute("SET LOCAL session_replication_role = origin")


def _dq13(c: psycopg.Connection, trava: str) -> None:
    """Solicitação em processamento com a trava (``processando_ate``) em ``now() + trava``."""
    id_, _ = _solicitacao(c, "em_processamento")
    c.execute(
        "UPDATE app.solicitacao SET processando_ate = now() + %s::interval,"
        " processando_execucao_id = gen_random_uuid() WHERE id = %s",
        (trava, id_),
    )


def _dq13_ok(c: psycopg.Connection) -> None:
    _dq13(c, "5 minutes")  # trava em dia: a execução ainda está rodando


def _dq13_falha(c: psycopg.Connection) -> None:
    _dq13(c, "-2 hours")  # trava vencida há mais que minutos_execucao_presa: a execução morreu


def _dq14(c: psycopg.Connection, dias: int, resolvido: bool) -> None:
    _inserir(
        c,
        "quarentena.registro",
        etapa="download",
        referencia="SEP07-DOC-001",
        motivo="falha fictícia",
        id_execucao=_execucao_pipeline(c),
        criado_em=HOJE - timedelta(days=dias),
        **({"resolvido_em": HOJE} if resolvido else {}),
    )


CASOS: dict[
    str, tuple[Callable[[psycopg.Connection], None], Callable[[psycopg.Connection], None], tuple[int, int]]
] = {
    # codigo: (caso que passa, caso que falha, (avaliados, falhas) do caso que falha)
    "DQ01": (_dq01_ok, _dq01_falha, (1, 1)),
    "DQ02": (lambda c: _mensagem(c, True), lambda c: _mensagem(c, False), (1, 1)),
    "DQ03": (_dq03_ok, _dq03_falha, (2, 2)),
    "DQ04": (_dq04_ok, _dq04_falha, (2, 1)),
    "DQ05": (
        lambda c: _documento_autorizado(c, vigencia_fim=HOJE + timedelta(days=30)),
        lambda c: _documento_autorizado(c, vigencia_fim=HOJE - timedelta(days=1)),
        (1, 1),
    ),
    "DQ06": (
        lambda c: _fato(c, _documento(c), **VERIFICADO),
        lambda c: _fato(c, _documento(c), verificado_em=datetime.now(UTC)),
        (1, 1),
    ),
    "DQ07": (
        lambda c: _documento_autorizado(c, data_publicacao=HOJE - timedelta(days=9)),
        lambda c: _documento_autorizado(c, data_publicacao=HOJE + timedelta(days=9)),
        (1, 1),
    ),
    "DQ08": (
        lambda c: _solicitacao(c, "em_processamento"),
        lambda c: _solicitacao(c, "em_processamento", historico=False),
        (1, 1),
    ),
    "DQ09": (_dq09_ok, _dq09_falha, (1, 1)),
    "DQ10": (_dq10_ok, _dq10_falha, (2, 1)),
    "DQ11": (
        lambda c: _solicitacao(
            c, "em_processamento", "aguardando_revisao", prazo_sla=HOJE + timedelta(days=3)
        ),
        lambda c: _solicitacao(
            c, "em_processamento", "aguardando_revisao", prazo_sla=HOJE - timedelta(days=3)
        ),
        (1, 1),
    ),
    "DQ12": (
        lambda c: _documento_autorizado(c, data_acesso=HOJE - timedelta(days=10)),
        lambda c: _documento_autorizado(c, data_acesso=HOJE - timedelta(days=400)),
        (1, 1),
    ),
    "DQ13": (_dq13_ok, _dq13_falha, (1, 1)),
    "DQ14": (lambda c: _dq14(c, 2, False), lambda c: _dq14(c, 30, False), (1, 1)),
}


def test_ha_um_caso_por_regra_e_de_10_a_15_regras(conn: psycopg.Connection) -> None:
    codigos = {r[0] for r in conn.execute("SELECT codigo FROM qualidade.regra")}
    assert codigos == set(CASOS)
    assert 10 <= len(codigos) <= 15
    dimensoes = {r[0] for r in conn.execute("SELECT dimensao FROM qualidade.regra")}
    assert dimensoes == {"completude", "unicidade", "validade", "consistencia", "atualidade"}


def test_dq02_nao_avalia_resposta_do_sistema(conn: psycopg.Connection) -> None:
    """Andamento de protocolo não tem citação porque a fonte é o sistema (#222)."""
    _mensagem(conn, False, do_sistema=True)
    assert _medir(conn, "DQ02") == (0, 0)
    _mensagem(conn, False)
    assert _medir(conn, "DQ02") == (1, 1)


def test_aplicacao_grava_a_marca_e_nao_a_muda(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    mensagem = _mensagem(conn, False, do_sistema=True)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("UPDATE app.mensagem SET resposta_do_sistema = false WHERE id = %s", (mensagem,))


def test_so_o_assistente_tem_resposta_do_sistema(conn: psycopg.Connection) -> None:
    mensagem = _mensagem(conn, True)
    with pytest.raises(psycopg.errors.CheckViolation, match="ck_mensagem_resposta_do_sistema"):
        conn.execute(
            "UPDATE app.mensagem SET papel = 'usuario', resposta_do_sistema = true WHERE id = %s", (mensagem,)
        )


@pytest.mark.parametrize("codigo", sorted(CASOS))
def test_regra_passa_no_caso_correto(conn: psycopg.Connection, codigo: str) -> None:
    CASOS[codigo][0](conn)
    avaliados, falhas = _medir(conn, codigo)
    assert avaliados >= 1
    assert falhas == 0


@pytest.mark.parametrize("codigo", sorted(CASOS))
def test_regra_falha_no_caso_incorreto(conn: psycopg.Connection, codigo: str) -> None:
    CASOS[codigo][1](conn)
    assert _medir(conn, codigo) == CASOS[codigo][2]


def test_dq14_prazo_curto_nao_falha(conn: psycopg.Connection) -> None:
    _dq14(conn, 2, False)  # aberto, mas dentro do prazo de 7 dias
    assert _medir(conn, "DQ14") == (1, 0)


def test_dq08_historico_atrasado_em_relacao_a_situacao(conn: psycopg.Connection) -> None:
    id_, _ = _solicitacao(conn, "em_processamento")
    conn.execute(
        "UPDATE app.solicitacao SET situacao = 'aguardando_revisao' WHERE id = %s", (id_,)
    )  # sem histórico
    assert _medir(conn, "DQ08") == (1, 1)


# ---------------------------------------------------------------- amostra, parâmetros e fuso


def test_amostra_tem_so_identificadores_e_e_limitada(conn: psycopg.Connection) -> None:
    protocolos = {
        _solicitacao(conn, "em_processamento", "aguardando_revisao", "aprovada")[1] for _ in range(12)
    }
    avaliados, falhas, amostra = conn.execute("SELECT * FROM qualidade.medir('DQ01')").fetchone()
    assert (avaliados, falhas) == (12, 12)
    assert len(amostra) == 10
    assert set(amostra) <= protocolos


def test_amostra_de_regra_sem_falha_e_vazia(conn: psycopg.Connection) -> None:
    _dq01_ok(conn)
    assert conn.execute("SELECT amostra FROM qualidade.medir('DQ01')").fetchone()[0] == []


def test_dq10_amostra_traz_a_primeira_sequencia_adulterada(conn: psycopg.Connection) -> None:
    _dq10_falha(conn)
    assert conn.execute("SELECT amostra FROM qualidade.medir('DQ10')").fetchone()[0] == ["2"]


def test_parametros_ficam_so_na_tabela_e_sao_marcados_como_simulacao(conn: psycopg.Connection) -> None:
    linhas = conn.execute("SELECT codigo, simulacao FROM qualidade.parametro").fetchall()
    assert {c for c, _ in linhas} >= {"dias_acesso_documento", "minutos_execucao_presa", "dias_quarentena"}
    assert all(simulacao for _, simulacao in linhas)
    _documento_autorizado(conn, data_acesso=HOJE - timedelta(days=100))
    assert _medir(conn, "DQ12") == (1, 0)
    conn.execute("UPDATE qualidade.parametro SET valor = 90 WHERE codigo = 'dias_acesso_documento'")
    assert _medir(conn, "DQ12") == (1, 1)


def test_datas_de_negocio_seguem_cuiaba_e_nao_o_fuso_da_sessao(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL TimeZone = 'Pacific/Auckland'")
    _solicitacao(conn, "em_processamento", "aguardando_revisao")
    cuiaba = "(now() AT TIME ZONE 'America/Cuiaba')::date"
    conn.execute(f"UPDATE app.solicitacao SET prazo_sla = {cuiaba}")
    assert _medir(conn, "DQ11") == (1, 0)
    conn.execute(f"UPDATE app.solicitacao SET prazo_sla = {cuiaba} - 1")
    assert _medir(conn, "DQ11") == (1, 1)


# ---------------------------------------------------------------- execução, resultado e T5


def test_avaliar_sem_dados_nao_da_100_por_cento(conn: psycopg.Connection) -> None:
    execucao = conn.execute("SELECT qualidade.avaliar()").fetchone()[0]
    linhas = conn.execute(
        "SELECT regra_codigo, situacao, avaliados, falhas, conformidade"
        " FROM qualidade.resultado WHERE execucao_id = %s",
        (execucao,),
    ).fetchall()
    assert len(linhas) == len(CASOS)
    for _, situacao, avaliados, falhas, conformidade in linhas:
        assert (situacao, avaliados, falhas, conformidade) == ("sem_registros", 0, 0, None)
    assert (
        conn.execute("SELECT status FROM qualidade.execucao WHERE id = %s", (execucao,)).fetchone()[0]
        == "concluida"
    )


def test_avaliar_grava_resultado_e_t5_com_percentual(conn: psycopg.Connection) -> None:
    _documento_autorizado(conn, 1, vigencia_fim=HOJE + timedelta(days=5))
    _documento_autorizado(conn, 2, vigencia_fim=HOJE - timedelta(days=1))
    _documento_autorizado(conn, 3, vigencia_fim=HOJE - timedelta(days=1))
    _documento_autorizado(conn, 4)
    conn.execute("SELECT qualidade.avaliar()")
    t5 = {
        r[0]: r
        for r in conn.execute(
            "SELECT codigo, regra, dimensao, severidade, registros_avaliados, falhas,"
            " conformidade_pct, situacao"
            " FROM qualidade.vw_t5"
        )
    }
    assert len(t5) == len(CASOS)
    assert t5["DQ05"][4:] == (4, 2, 50, "avaliada")
    assert t5["DQ05"][2:4] == ("validade", "alta")
    assert t5["DQ06"][7] == "sem_registros" and t5["DQ06"][6] is None


def test_t5_mostra_a_ultima_execucao(conn: psycopg.Connection) -> None:
    assert conn.execute("SELECT count(*), count(DISTINCT situacao) FROM qualidade.vw_t5").fetchone() == (
        len(CASOS),
        1,
    )
    assert conn.execute("SELECT DISTINCT situacao FROM qualidade.vw_t5").fetchone()[0] == "nao_executada"
    _documento_autorizado(conn, vigencia_fim=HOJE - timedelta(days=1))
    conn.execute("SELECT qualidade.avaliar()")
    primeira = conn.execute("SELECT conformidade_pct FROM qualidade.vw_t5 WHERE codigo = 'DQ05'").fetchone()[
        0
    ]
    conn.execute("UPDATE silver.documento SET vigencia_fim = NULL")
    conn.execute("SELECT qualidade.avaliar()")
    segunda = conn.execute("SELECT conformidade_pct FROM qualidade.vw_t5 WHERE codigo = 'DQ05'").fetchone()[0]
    assert (primeira, segunda) == (0, 100)
    assert conn.execute("SELECT count(*) FROM qualidade.execucao").fetchone()[0] == 2


def test_regra_com_erro_nao_derruba_as_outras_nem_vira_100(conn: psycopg.Connection) -> None:
    conn.execute(
        "INSERT INTO qualidade.regra (codigo, nome, dimensao, descricao, severidade, como_corrigir)"
        " VALUES ('DQ99', 'Sem cálculo', 'validade', 'x', 'baixa', 'x')"
    )
    _documento_autorizado(conn, vigencia_fim=HOJE - timedelta(days=1))
    execucao = conn.execute("SELECT qualidade.avaliar()").fetchone()[0]
    status, erros = conn.execute(
        "SELECT (SELECT status FROM qualidade.execucao WHERE id = %s),"
        " count(*) FILTER (WHERE situacao = 'erro')"
        " FROM qualidade.resultado WHERE execucao_id = %s",
        (execucao, execucao),
    ).fetchone()
    assert (status, erros) == ("concluida_com_erros", 1)
    t5 = {
        r[0]: r
        for r in conn.execute(
            "SELECT codigo, situacao, registros_avaliados, conformidade_pct FROM qualidade.vw_t5"
        )
    }
    assert t5["DQ99"] == ("DQ99", "erro", None, None)
    assert t5["DQ05"] == ("DQ05", "avaliada", 1, 0)
    sqlstate = conn.execute(
        "SELECT erro_sqlstate FROM qualidade.resultado WHERE regra_codigo = 'DQ99'"
    ).fetchone()[0]
    assert sqlstate == "P0001"


def test_regra_desligada_nao_e_medida(conn: psycopg.Connection) -> None:
    conn.execute("UPDATE qualidade.regra SET ativa = false WHERE codigo = 'DQ14'")
    execucao = conn.execute("SELECT qualidade.avaliar()").fetchone()[0]
    assert conn.execute(
        "SELECT count(*) FROM qualidade.resultado WHERE execucao_id = %s", (execucao,)
    ).fetchone()[0] == (len(CASOS) - 1)
    assert conn.execute("SELECT count(*) FROM qualidade.vw_t5 WHERE codigo = 'DQ14'").fetchone()[0] == 0


def test_resultado_incoerente_e_recusado(conn: psycopg.Connection) -> None:
    execucao = conn.execute(
        "INSERT INTO qualidade.execucao (executado_por) VALUES ('teste') RETURNING id"
    ).fetchone()[0]
    invalidos = [
        ("avaliada", 0, 0, 100, None),  # sem registros não é 100%
        ("avaliada", 2, 3, 0, None),  # mais falhas que avaliados
        ("sem_registros", 0, 0, 100, None),
        ("erro", None, None, 100, "P0001"),  # erro nunca tem percentual
        ("erro", None, None, None, None),  # erro sem código
    ]
    for situacao, avaliados, falhas, conformidade, sqlstate in invalidos:
        with pytest.raises(errors.CheckViolation), conn.transaction():
            conn.execute(
                "INSERT INTO qualidade.resultado (execucao_id, regra_codigo, situacao, avaliados, falhas,"
                " conformidade, erro_sqlstate)"
                " VALUES (%s, 'DQ01', %s, %s, %s, %s, %s)",
                (execucao, situacao, avaliados, falhas, conformidade, sqlstate),
            )


# ---------------------------------------------------------------- permissões


def test_aplicacao_executa_avaliar_e_le_mas_nao_grava(conn: psycopg.Connection) -> None:
    _documento_autorizado(conn, vigencia_fim=HOJE - timedelta(days=1))
    conn.execute("SET LOCAL ROLE seplag_app")
    execucao = conn.execute("SELECT qualidade.avaliar()").fetchone()[0]
    assert conn.execute(
        "SELECT count(*) FROM qualidade.resultado WHERE execucao_id = %s", (execucao,)
    ).fetchone()[0] == len(CASOS)
    assert (
        conn.execute("SELECT conformidade_pct FROM qualidade.vw_t5 WHERE codigo = 'DQ05'").fetchone()[0] == 0
    )
    for comando in (
        "INSERT INTO qualidade.execucao (executado_por) VALUES ('x')",
        "UPDATE qualidade.resultado SET falhas = 0",
        "DELETE FROM qualidade.resultado",
        "UPDATE qualidade.regra SET ativa = false",
        "UPDATE qualidade.parametro SET valor = 0",
        "SELECT * FROM qualidade.medir('DQ01')",
    ):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(comando)


def test_so_a_aplicacao_executa_avaliar(conn: psycopg.Connection) -> None:
    conn.execute("CREATE ROLE dq_sem_direito NOLOGIN")
    conn.execute("GRANT USAGE ON SCHEMA qualidade TO dq_sem_direito")
    conn.execute("SET LOCAL ROLE dq_sem_direito")
    with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
        conn.execute("SELECT qualidade.avaliar()")
    privilegios = conn.execute(
        "SELECT has_function_privilege('public', 'qualidade.avaliar()', 'EXECUTE')"
    ).fetchone()[0]
    assert privilegios is False


def test_avaliar_e_definer_e_ambas_tem_search_path_fixo(conn: psycopg.Connection) -> None:
    for nome, esperado in (("avaliar", True), ("medir", False)):
        definer, config = conn.execute(
            "SELECT prosecdef, proconfig FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
            " WHERE n.nspname = 'qualidade' AND proname = %s",
            (nome,),
        ).fetchone()
        assert definer is esperado
        assert "search_path=pg_catalog, pg_temp" in config


def test_avaliar_resiste_a_search_path_malicioso(conn: psycopg.Connection) -> None:
    """Um schema do atacante na frente do caminho de busca não substitui a tabela usada pela regra."""
    conn.execute("CREATE SCHEMA ataque")
    conn.execute("CREATE TABLE ataque.parametro (codigo text, valor integer)")
    conn.execute("INSERT INTO ataque.parametro VALUES ('tamanho_amostra', 0)")
    conn.execute("SET LOCAL search_path = ataque, public")
    _solicitacao(conn, "em_processamento", "aguardando_revisao", "aprovada")
    execucao = conn.execute("SELECT qualidade.avaliar()").fetchone()[0]
    amostra = conn.execute(
        "SELECT amostra FROM qualidade.resultado WHERE execucao_id = %s AND regra_codigo = 'DQ01'",
        (execucao,),
    ).fetchone()[0]
    assert len(amostra) == 1


def test_toda_regra_esta_documentada(conn: psycopg.Connection) -> None:
    doc = (RAIZ / "docs" / "dados" / "qualidade.md").read_text(encoding="utf-8")
    for codigo, nome in conn.execute("SELECT codigo, nome FROM qualidade.regra"):
        assert codigo in doc, codigo
        assert nome in doc, nome


# ---------------------------------------------------------------- correções da revisão


def test_um_falho_em_20001_nao_chega_a_100_por_cento(conn: psycopg.Connection) -> None:
    execucao_pipeline = _execucao_pipeline(conn)
    conn.execute(
        "INSERT INTO quarentena.registro (etapa, referencia, motivo, id_execucao)"
        " SELECT 'download', 'SEP07-DOC-' || n, 'falha fictícia', %s FROM generate_series(1, 20000) n",
        (execucao_pipeline,),
    )
    _dq14(conn, 30, False)
    conn.execute("SELECT qualidade.avaliar()")
    assert conn.execute(
        "SELECT registros_avaliados, falhas, conformidade_pct FROM qualidade.vw_t5 WHERE codigo = 'DQ14'"
    ).fetchone() == (20001, 1, Decimal("99.99"))
    execucao = conn.execute("SELECT id FROM qualidade.execucao").fetchone()[0]
    with pytest.raises(errors.CheckViolation):
        conn.execute(
            "INSERT INTO qualidade.resultado (execucao_id, regra_codigo, situacao, avaliados, falhas,"
            " conformidade) VALUES (%s, 'DQ01', 'avaliada', 20001, 1, 100)",
            (execucao,),
        )


def test_dq01_exige_aprovacao_da_versao_mais_recente(conn: psycopg.Connection) -> None:
    id_, _ = _solicitacao(conn, "em_processamento", "aguardando_revisao", "aprovada")
    _aprovar(conn, id_)  # versão 1 aprovada
    assert _medir(conn, "DQ01") == (1, 0)
    nova = conn.execute(
        "INSERT INTO app.dicionario_resposta (solicitacao_id, versao, conteudo, origem, situacao)"
        " VALUES (%s, 2, '{}', 'ia', 'aguardando_revisao') RETURNING id",
        (id_,),
    ).fetchone()[0]
    assert _medir(conn, "DQ01") == (1, 1)  # versão 2 publicada sem revisão
    conn.execute(
        "INSERT INTO app.revisao (alvo_tipo, alvo_id, versao, decisao, revisor_id)"
        " VALUES ('dicionario_resposta', %s, 2, 'aprovar', %s)",
        (nova, _usuario(conn)),
    )
    assert _medir(conn, "DQ01") == (1, 0)


def test_item_que_saiu_do_lote_nao_mantem_a_falha(conn: psycopg.Connection) -> None:
    """Documento e fatos sem autorização ou conferência (o pipeline não os remove) ficam fora das regras."""
    a = _documento(
        conn,
        1,
        vigencia_fim=HOJE - timedelta(days=1),
        data_acesso=HOJE - timedelta(days=400),
        data_publicacao=HOJE,
    )
    b = _documento(conn, 2)
    _versao(conn, a, b"A")
    _versao(conn, b, b"A")
    _fato(conn, a, 1, "igual")
    _fato(conn, a, 2, "igual")
    for codigo in ("DQ03", "DQ05", "DQ07", "DQ12", "DQ04", "DQ06"):
        assert _medir(conn, codigo) == (0, 0), codigo


def _adulterar(
    c: psycopg.Connection, sequencia: int, canonico: str | None, refazer_hash: bool = True
) -> None:
    """Altera um evento como quem contorna os triggers. Com ``refazer_hash``, o hash segue o novo canônico."""
    anterior = c.execute(
        "SELECT hash_anterior FROM audit.evento WHERE sequencia = %s", (sequencia,)
    ).fetchone()[0]
    c.execute("SET LOCAL session_replication_role = replica")
    if canonico is None:
        c.execute("UPDATE audit.evento SET dados = '{\"n\": 9}' WHERE sequencia = %s", (sequencia,))
    elif refazer_hash:
        novo_hash = hashlib.sha256((anterior + canonico).encode()).hexdigest()
        c.execute(
            "UPDATE audit.evento SET canonico = %s, hash = %s WHERE sequencia = %s",
            (canonico, novo_hash, sequencia),
        )
    else:
        c.execute("UPDATE audit.evento SET canonico = %s WHERE sequencia = %s", (canonico, sequencia))
    c.execute("SET LOCAL session_replication_role = origin")


def _dq10(c: psycopg.Connection) -> tuple:
    execucao = c.execute("SELECT qualidade.avaliar()").fetchone()[0]
    return c.execute(
        "SELECT situacao, avaliados, falhas, amostra FROM qualidade.resultado"
        " WHERE execucao_id = %s AND regra_codigo = 'DQ10'",
        (execucao,),
    ).fetchone()


def test_dq10_json_canonico_ilegivel_e_falha_e_nao_erro(conn: psycopg.Connection) -> None:
    _dq10_ok(conn)
    _adulterar(conn, 2, "isto nao e json", refazer_hash=False)
    assert _dq10(conn) == ("avaliada", 2, 1, ["2"])


def test_dq10_json_ilegivel_com_hash_refeito_e_falha(conn: psycopg.Connection) -> None:
    _dq10_ok(conn)
    _adulterar(conn, 2, "adulterado")
    assert _dq10(conn) == ("avaliada", 2, 1, ["2"])


def test_dq10_adulteracao_anterior_a_um_evento_ilegivel_aponta_a_primeira(conn: psycopg.Connection) -> None:
    for _ in range(5):
        _evento(conn)
    _adulterar(conn, 2, None)  # dados trocados, hash antigo
    _adulterar(conn, 5, "adulterado")  # canônico ilegível com hash refeito
    assert _dq10(conn) == ("avaliada", 5, 4, ["2"])


def test_dq10_data_ilegivel_no_canonico_com_hash_refeito_e_falha(conn: psycopg.Connection) -> None:
    _dq10_ok(conn)
    canonico = conn.execute("SELECT canonico FROM audit.evento WHERE sequencia = 2").fetchone()[0]
    _adulterar(conn, 2, canonico.replace("2026-12-12T22:00:00.123456+00:00", "ontem a noite"))
    assert _dq10(conn) == ("avaliada", 2, 1, ["2"])


def test_dq11_prazo_em_branco_e_falha(conn: psycopg.Connection) -> None:
    _solicitacao(conn, "em_processamento", "aguardando_revisao")
    assert _medir(conn, "DQ11") == (1, 1)


def test_execucoes_simultaneas_terminam_sem_erro(url_banco: str) -> None:
    erros: list[BaseException] = []
    ids: list[uuid.UUID] = []

    def rodar() -> None:
        try:
            with psycopg.connect(url_banco) as c:
                ids.append(c.execute("SELECT qualidade.avaliar()").fetchone()[0])
        except BaseException as erro:
            erros.append(erro)

    threads = [threading.Thread(target=rodar) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    try:
        assert erros == []
        assert len(set(ids)) == 2
        with psycopg.connect(url_banco) as c:
            assert c.execute(
                "SELECT count(*) FROM qualidade.resultado WHERE execucao_id = ANY(%s)", (ids,)
            ).fetchone()[0] == 2 * len(CASOS)
    finally:
        with psycopg.connect(url_banco) as c:  # limpa o que foi gravado de verdade
            c.execute("DELETE FROM qualidade.execucao WHERE id = ANY(%s)", (ids,))
