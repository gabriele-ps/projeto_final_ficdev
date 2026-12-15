"""Testes da camada gold (#45) num banco descartável, com dados fictícios criados aqui.

Cada teste roda numa transação desfeita ao final, exceto o de cargas simultâneas.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from psycopg import errors, sql
from psycopg.types.json import Jsonb

from seplag_ia.dados.pipelines.acervo.carga import CHAVE_LOCK

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
PESSOAL = "MARCADOR_PESSOAL"  # vai em todo texto livre da origem; nunca pode aparecer em gold

# Lista fechada: coluna nova em gold exige revisar aqui se ela pode identificar alguém (RNF-LGPD-08).
COLUNAS = {
    "dim_tempo": "data semana_inicio",
    "dim_servico": "codigo nome tag",
    "dim_situacao": "codigo nome aberta",
    "dim_canal": "codigo nome",
    "dim_documento": "id titulo servicos situacao vigencia_inicio vigencia_fim autorizado"
    " conteudo_atualizado_em",
    "dim_revisor": "id pseudonimo",
    "fato_solicitacao": "protocolo servico_codigo situacao_codigo canal_codigo responsavel_id"
    " data_recebimento prazo_sla prazo_complementacao horas_ate_resposta custo_usd",
    "fato_transicao": "id protocolo de para data",
    "fato_revisao": "id protocolo revisor_id decisao data prazo_sla",
    "fato_interacao_chat": "conversa_id numero data ocorrida_em servicos teve_evidencia avaliacao"
    " conversa_com_solicitacao custo_usd",
    "fato_citacao": "conversa_id numero indice documento_id data",
}

_spec = importlib.util.spec_from_file_location("migrate_gold", RAIZ / "scripts" / "migrate.py")
migrate = importlib.util.module_from_spec(_spec)
sys.modules["migrate_gold"] = migrate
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
    nome = f"seplag_gold_{uuid.uuid4().hex[:10]}"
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


def _inserir(c: psycopg.Connection, tabela: str, retorno: str = "id", **dados: object) -> object:
    comando = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING {}").format(
        sql.Identifier(*tabela.split(".")),
        sql.SQL(", ").join(map(sql.Identifier, dados)),
        sql.SQL(", ").join(sql.Placeholder() * len(dados)),
        sql.Identifier(retorno),
    )
    return c.execute(comando, list(dados.values())).fetchone()[0]


def _usuario(c: psycopg.Connection) -> uuid.UUID:
    return _inserir(c, "app.usuario", nome_exibicao=PESSOAL)


def _solicitacao(c: psycopg.Connection, usuario: uuid.UUID, caminho: str = "", **campos: object) -> uuid.UUID:
    """Cria a solicitação e a leva pelas situações de ``caminho`` ("situacao@horario ...")."""
    criado_em = campos.setdefault("criado_em", "2026-11-03T12:00Z")
    dados = {
        "usuario_id": usuario,
        "servico_codigo": "SEP07",
        "descricao_cifrado": PESSOAL.encode(),
        **campos,
    }
    id_ = _inserir(c, "app.solicitacao", **dados)
    anterior = None
    for passo in [f"recebida@{criado_em}", *caminho.split()]:
        situacao, horario = passo.split("@")
        if anterior:
            c.execute("UPDATE app.solicitacao SET situacao = %s WHERE id = %s", (situacao, id_))
        _inserir(
            c,
            "app.historico_situacao",
            solicitacao_id=id_,
            de=anterior,
            para=situacao,
            ator_papel="sistema",
            motivo=PESSOAL,
            ocorrido_em=horario,
        )
        anterior = situacao
    return id_


def _revisao(
    c: psycopg.Connection, solicitacao: uuid.UUID, revisor: uuid.UUID, decisao: str, em: str
) -> None:
    versao = c.execute(
        "SELECT count(*) + 1 FROM app.dicionario_resposta WHERE solicitacao_id = %s", (solicitacao,)
    ).fetchone()[0]
    minuta = _inserir(
        c,
        "app.dicionario_resposta",
        solicitacao_id=solicitacao,
        versao=versao,
        conteudo=Jsonb({"texto": PESSOAL}),
        origem="ia",
        situacao="aguardando_revisao",
    )
    _inserir(
        c,
        "app.revisao",
        alvo_tipo="dicionario_resposta",
        alvo_id=minuta,
        versao=versao,
        decisao=decisao,
        revisor_id=revisor,
        justificativa=PESSOAL,
        decidido_em=em,
    )


def _mensagem(c: psycopg.Connection, conversa: uuid.UUID, papel: str, **campos: object) -> uuid.UUID:
    dados = {"conteudo_cifrado": PESSOAL.encode(), "criado_em": "2026-11-05T15:00Z", **campos}
    return _inserir(c, "app.mensagem", conversa_id=conversa, papel=papel, **dados)


def _custo(c: psycopg.Connection, alvo: str, alvo_id: uuid.UUID | None, *valores: str | None) -> None:
    execucao = _inserir(c, "audit.execucao_agente", alvo=alvo, alvo_id=alvo_id, erro="codigo.do_erro")
    for valor in valores:
        chamada = {"operacao": "completar", "modelo": "ficticio", "custo_usd": valor}
        _inserir(c, "audit.chamada_llm", execucao_id=execucao, **chamada)


def _documento(c: psycopg.Connection, execucao: uuid.UUID, curador: uuid.UUID, numero: int) -> str:
    """Documento vigente, com uma versão baixada e autorizada."""
    id_, conteudo = f"SEP07-DOC-{numero:03d}", f"documento ficticio {numero}".encode()
    _inserir(
        c,
        "silver.documento",
        id=id_,
        titulo=f"Norma fictícia {numero}",
        orgao="Órgão fictício",
        tipo="lei",
        formato="pdf",
        url="https://exemplo.invalid/norma",
        data_acesso="2026-11-01",
        situacao="vigente",
        vigencia_inicio="2020-01-01",
        servicos=["SEP07"],
        finalidade="teste",
        confiabilidade="oficial_primaria",
        id_execucao=execucao,
    )
    _versao(c, execucao, id_, 1, conteudo)
    c.execute(
        "UPDATE silver.documento d SET autorizado = true, autorizado_por = %s, autorizado_em = now(),"
        " versao_autorizada_id = v.id FROM silver.documento_versao v"
        " WHERE v.documento_id = d.id AND d.id = %s",
        (curador, id_),
    )
    return id_


def _versao(c: psycopg.Connection, execucao: uuid.UUID, documento: str, versao: int, conteudo: bytes) -> None:
    arquivo = _inserir(
        c,
        "bronze.arquivo",
        sha256=hashlib.sha256(conteudo).hexdigest(),
        mime="application/pdf",
        tamanho_bytes=len(conteudo),
        conteudo=conteudo,
        origem_dado="acervo",
    )
    c.execute("UPDATE silver.documento_versao SET ativa = false WHERE documento_id = %s", (documento,))
    _inserir(
        c,
        "silver.documento_versao",
        documento_id=documento,
        versao=versao,
        arquivo_id=arquivo,
        url_final="https://exemplo.invalid/norma.pdf",
        status_extracao="extraido",
        id_execucao=execucao,
        baixado_em="2026-11-02T02:00Z",  # ainda 01/11 em Cuiabá
    )


def _citacao(c: psycopg.Connection, mensagem: uuid.UUID, indice: int, documento: str) -> None:
    _inserir(
        c,
        "app.citacao",
        mensagem_id=mensagem,
        indice=indice,
        documento_id=documento,
        titulo=PESSOAL,
        url=PESSOAL,
        trecho=PESSOAL,
        data_acesso="2026-11-01",
    )


@pytest.fixture
def origem(conn: psycopg.Connection) -> SimpleNamespace:
    """Cenário pequeno que passa por todas as métricas de docs/01 §8."""
    o = SimpleNamespace(cidadao=_usuario(conn), revisora=_usuario(conn), atendente=_usuario(conn))
    o.execucao = _inserir(conn, "silver.execucao_pipeline", pipeline="teste")
    o.docs = [_documento(conn, o.execucao, o.revisora, n) for n in (1, 2, 3)]

    # Conversa com duas interações, que virou solicitação.
    o.conversa = _inserir(
        conn,
        "app.conversa",
        usuario_id=o.cidadao,
        titulo_cifrado=PESSOAL.encode(),
        resumo_cifrado=PESSOAL.encode(),
    )
    o.pergunta = _mensagem(conn, o.conversa, "usuario", tags=["SEP07", "SEP06"])
    o.resposta = _mensagem(conn, o.conversa, "assistente", teve_evidencia=True)
    _citacao(conn, o.resposta, 1, o.docs[0])
    _citacao(conn, o.resposta, 2, "SEP99-DOC-999")
    _inserir(
        conn,
        "app.feedback",
        "mensagem_id",
        mensagem_id=o.resposta,
        avaliacao="positivo",
        comentario_cifrado=PESSOAL.encode(),
    )
    _mensagem(conn, o.conversa, "usuario")
    _mensagem(conn, o.conversa, "usuario")  # duas mensagens seguidas são uma pergunta só
    _mensagem(conn, o.conversa, "assistente", teve_evidencia=False, criado_em="2026-11-06T02:00Z")
    _custo(conn, "chat", o.pergunta, "0.001")
    _custo(conn, "chat", o.resposta, "0.002", "0.0005")

    # Conversa com serviço marcado só na conversa e pergunta ainda sem resposta.
    o.sem_resposta = _inserir(conn, "app.conversa", usuario_id=o.cidadao, tags=["SEP01"])
    _mensagem(conn, o.sem_resposta, "usuario")

    # Respondida em 48 horas, depois de complementação e uma reprovação.
    o.respondida = _solicitacao(
        conn,
        o.cidadao,
        "em_processamento@2026-11-03T12:05Z aguardando_complementacao@2026-11-03T12:10Z"
        " em_processamento@2026-11-04T10:00Z aguardando_revisao@2026-11-04T10:05Z"
        " reprovada@2026-11-04T12:00Z em_correcao@2026-11-04T12:00Z aguardando_revisao@2026-11-04T13:00Z"
        " aprovada@2026-11-05T12:00Z respondida@2026-11-05T12:00Z",
        conversa_id=o.conversa,
        responsavel_id=o.revisora,
        prazo_sla="2026-11-10",
        pendencias=Jsonb([PESSOAL]),
        campos=Jsonb({"campo": PESSOAL}),
    )
    _revisao(conn, o.respondida, o.revisora, "reprovar", "2026-11-04T12:00Z")
    _revisao(conn, o.respondida, o.revisora, "aprovar", "2026-11-05T12:00Z")
    _custo(conn, "processar_solicitacao", o.respondida, "0.02")

    # Aberta, recebida às 23h do dia 2 em Cuiabá.
    o.aberta = _solicitacao(
        conn,
        o.cidadao,
        "em_processamento@2026-11-03T03:05Z aguardando_revisao@2026-11-03T03:10Z",
        criado_em="2026-11-03T03:00Z",
        servico_codigo="SEP01",
        responsavel_id=o.atendente,
        prazo_sla="2026-11-09",
    )
    # O que não entra: revisão de relatório gerencial e custo sem atendimento.
    relatorio = _inserir(
        conn,
        "app.relatorio_gerencial",
        periodo_inicio="2026-11-01",
        periodo_fim="2026-11-30",
        criado_por=o.revisora,
    )
    _inserir(
        conn,
        "app.revisao",
        alvo_tipo="relatorio_gerencial",
        alvo_id=relatorio,
        versao=1,
        decisao="aprovar",
        revisor_id=_usuario(conn),
    )
    _custo(conn, "relatorio_gerencial", relatorio, "0.3")
    return o


def _carregar(c: psycopg.Connection) -> dict:
    return c.execute("SELECT gold.carregar()").fetchone()[0]


def _um(c: psycopg.Connection, consulta: str, *parametros: object) -> object:
    linha = c.execute(consulta, parametros).fetchone()
    return linha[0] if len(linha) == 1 else linha


def _retrato(c: psycopg.Connection) -> dict[str, list[str]]:
    """Conteúdo de todas as tabelas e views de gold, menos o calendário."""
    relacoes = c.execute(
        "SELECT relname FROM pg_class WHERE relnamespace = 'gold'::regnamespace"
        " AND relkind IN ('r', 'p', 'v', 'm') AND relname <> 'dim_tempo'"
    ).fetchall()
    return {
        nome: [
            json.dumps(linha, ensure_ascii=False, sort_keys=True)
            for (linha,) in c.execute(
                sql.SQL("SELECT to_jsonb(t) FROM {} t ORDER BY to_jsonb(t)::text").format(
                    sql.Identifier("gold", nome)
                )
            )
        ]
        for (nome,) in relacoes
    }


# ---------------------------------------------------------------- contagem e idempotência


def test_contagem_da_origem_igual_a_do_destino(conn: psycopg.Connection, origem: SimpleNamespace) -> None:
    resumo = _carregar(conn)
    pares = {
        "fato_solicitacao": "SELECT count(*) FROM app.solicitacao",
        "fato_transicao": "SELECT count(*) FROM app.historico_situacao",
        "fato_revisao": "SELECT count(*) FROM app.revisao WHERE alvo_tipo = 'dicionario_resposta'",
        "fato_citacao": "SELECT count(*) FROM app.citacao",
        # Respostas, mais as conversas que terminam com pergunta sem resposta.
        "fato_interacao_chat": "SELECT (SELECT count(*) FROM app.mensagem WHERE papel = 'assistente')"
        " + (SELECT count(*) FROM (SELECT DISTINCT ON (conversa_id) papel FROM app.mensagem"
        " ORDER BY conversa_id, ordem DESC) u WHERE papel = 'usuario')",
        "dim_documento": "SELECT count(*) + 1 FROM silver.documento",  # mais FORA_DO_ACERVO
    }
    esperado = {tabela: _um(conn, consulta) for tabela, consulta in pares.items()}
    assert list(esperado.values()) == [2, 13, 2, 2, 3, 4]
    assert {t: _um(conn, f"SELECT count(*) FROM gold.{t}") for t in pares} == esperado
    assert {t: resumo[t] for t in pares} == esperado


def test_custo_da_origem_igual_ao_do_destino(conn: psycopg.Connection, origem: SimpleNamespace) -> None:
    resumo = _carregar(conn)
    assert float(_um(conn, "SELECT sum(custo_usd) FROM gold.fato_interacao_chat")) == 0.0035
    assert float(_um(conn, "SELECT sum(custo_usd) FROM gold.fato_solicitacao")) == 0.02
    assert resumo["custo_sem_atendimento_usd"] == 0.3


def test_carga_repetida_nao_muda_nada_e_registra_a_execucao(
    conn: psycopg.Connection, origem: SimpleNamespace
) -> None:
    primeira = _carregar(conn)
    antes = _retrato(conn)
    segunda = _carregar(conn)
    assert _retrato(conn) == antes
    ids = [r.pop("id_execucao") for r in (primeira, segunda)]
    assert primeira == segunda
    execucoes = conn.execute(
        "SELECT status, resumo, concluido_em IS NOT NULL FROM silver.execucao_pipeline"
        " WHERE pipeline = 'gold' AND id::text = ANY(%s)",
        (ids,),
    ).fetchall()
    assert execucoes == [("concluida", primeira, True)] * 2


def test_cargas_simultaneas_esperam_a_vez(url_banco: str) -> None:
    """A segunda carga fica na fila até a primeira terminar e não duplica nada."""
    resultados: list[dict] = []

    def segunda_carga() -> None:
        with psycopg.connect(url_banco, autocommit=True, application_name="segunda_carga") as c:
            resultados.append(_carregar(c))

    with psycopg.connect(url_banco, autocommit=True) as c:
        usuario = _usuario(c)
        conversa = _inserir(c, "app.conversa", usuario_id=usuario)
        _mensagem(c, conversa, "usuario")
        solicitacao = _inserir(
            c,
            "app.solicitacao",
            usuario_id=usuario,
            servico_codigo="SEP07",
            descricao_cifrado=b"x",
            responsavel_id=usuario,
        )
        tarefa = threading.Thread(target=segunda_carga, daemon=True)
        try:
            with c.transaction():
                primeira = _carregar(c)
                tarefa.start()
                espera = None
                limite = time.monotonic() + 10
                while espera != "advisory" and time.monotonic() < limite:
                    time.sleep(0.05)
                    linha = c.execute(
                        "SELECT wait_event FROM pg_stat_activity WHERE application_name = 'segunda_carga'"
                    ).fetchone()
                    espera = linha and linha[0]
                    c.execute("SELECT pg_stat_clear_snapshot()")
                assert espera == "advisory"
            tarefa.join(timeout=20)
            assert len(resultados) == 1
            chaves = ("fato_solicitacao", "fato_interacao_chat", "dim_revisor")
            assert [resultados[0][k] for k in chaves] == [primeira[k] for k in chaves] == [1, 1, 1]
        finally:
            c.execute("DELETE FROM app.solicitacao WHERE id = %s", (solicitacao,))
            c.execute("DELETE FROM app.usuario WHERE id = %s", (usuario,))
            c.execute("DELETE FROM gold.fato_solicitacao")
            c.execute("DELETE FROM gold.dim_revisor")
            _carregar(c)


# ---------------------------------------------------------------- conteúdo dos fatos


def test_solicitacao_no_fuso_de_cuiaba_com_tempo_prazo_e_canal(
    conn: psycopg.Connection, origem: SimpleNamespace
) -> None:
    _carregar(conn)
    consulta = (
        "SELECT f.servico_codigo, f.situacao_codigo, f.canal_codigo, f.data_recebimento::text,"
        " f.prazo_sla::text, f.horas_ate_resposta::float, f.custo_usd::float"
        " FROM gold.fato_solicitacao f JOIN app.solicitacao s USING (protocolo) WHERE s.id = %s"
    )
    assert _um(conn, consulta, origem.respondida) == (
        *("SEP07", "respondida", "chat", "2026-11-03", "2026-11-10"),
        *(48.0, 0.02),
    )
    assert _um(conn, consulta, origem.aberta) == (
        *("SEP01", "aguardando_revisao", "formulario", "2026-11-02", "2026-11-09"),
        *(None, 0.0),
    )


def test_interacoes_do_chat(conn: psycopg.Connection, origem: SimpleNamespace) -> None:
    _carregar(conn)
    consulta = (
        "SELECT numero, servicos, teve_evidencia, avaliacao, conversa_com_solicitacao, data::text"
        " FROM gold.fato_interacao_chat WHERE conversa_id = %s ORDER BY numero"
    )
    assert conn.execute(consulta, (origem.conversa,)).fetchall() == [
        (1, ["SEP06", "SEP07"], True, "positivo", True, "2026-11-05"),
        (2, ["NAO_INFORMADO"], False, None, True, "2026-11-05"),
    ]
    assert conn.execute(consulta, (origem.sem_resposta,)).fetchall() == [
        (1, ["SEP01"], None, None, False, "2026-11-05")
    ]
    assert conn.execute("SELECT indice, documento_id FROM gold.fato_citacao ORDER BY 1").fetchall() == [
        (1, "SEP07-DOC-001"),
        (2, "FORA_DO_ACERVO"),
    ]


def test_custo_desconhecido_e_avisado(conn: psycopg.Connection, origem: SimpleNamespace) -> None:
    """Custo nulo não vira zero em silêncio: a soma traz o conhecido e o retorno conta o que faltou."""
    assert _carregar(conn)["chamadas_sem_custo"] == 0
    _custo(conn, "processar_solicitacao", origem.respondida, None, "0.00000001")
    assert _carregar(conn)["chamadas_sem_custo"] == 1
    assert float(_um(conn, "SELECT sum(custo_usd) FROM gold.fato_solicitacao")) == 0.02000001


def test_resposta_bloqueada_nao_conta_como_sem_evidencia(conn: psycopg.Connection) -> None:
    conversa = _inserir(conn, "app.conversa", usuario_id=_usuario(conn))
    _mensagem(conn, conversa, "usuario")
    _mensagem(conn, conversa, "assistente", teve_evidencia=False, bloqueada_por_guardrail=True)
    _mensagem(conn, conversa, "usuario")
    _mensagem(conn, conversa, "assistente", teve_evidencia=False)
    _carregar(conn)
    consulta = "SELECT teve_evidencia FROM gold.fato_interacao_chat WHERE conversa_id = %s ORDER BY numero"
    assert conn.execute(consulta, (conversa,)).fetchall() == [(None,), (False,)]


def test_resposta_do_sistema_nao_conta_como_lacuna_do_acervo(conn: psycopg.Connection) -> None:
    """Andamento de protocolo, achado ou não, fica fora do G6 e da T4 (#222). A lacuna real conta."""
    conversa = _inserir(conn, "app.conversa", usuario_id=_usuario(conn))
    for campos in (
        {"teve_evidencia": False, "resposta_do_sistema": True},
        {"teve_evidencia": True, "resposta_do_sistema": True},
        {"teve_evidencia": False},
    ):
        _mensagem(conn, conversa, "usuario", tags=["SEP10"])
        _mensagem(conn, conversa, "assistente", **campos)
    _carregar(conn)
    consulta = "SELECT teve_evidencia FROM gold.fato_interacao_chat WHERE conversa_id = %s ORDER BY numero"
    assert conn.execute(consulta, (conversa,)).fetchall() == [(None,), (None,), (False,)]
    assert conn.execute("SELECT servico, quantidade FROM gold.kpi_g6()").fetchall() == [("SEP10", 1)]
    assert conn.execute("SELECT servico, frequencia FROM gold.tab_t4()").fetchall() == [("SEP10", 1)]
    indicador = "SELECT valor FROM gold.indicadores() WHERE codigo = 'perguntas_sem_evidencia'"
    assert _um(conn, indicador) == 1


def test_carga_nao_espera_o_pipeline_do_acervo(conn: psycopg.Connection, url_banco: str) -> None:
    with psycopg.connect(url_banco, autocommit=True) as acervo:
        acervo.execute("SELECT pg_advisory_lock(%s)", (CHAVE_LOCK,))
        conn.execute("SET LOCAL lock_timeout = '2s'")
        _carregar(conn)


def test_metricas_saem_so_da_gold(conn: psycopg.Connection, origem: SimpleNamespace) -> None:
    """Calcula os indicadores de docs/01 §8.3 com o papel que só lê gold."""
    conn.execute("SET LOCAL ROLE seplag_app")
    _carregar(conn)
    complementacao = (
        "SELECT (SELECT count(DISTINCT protocolo) FROM gold.fato_transicao"
        " WHERE para = 'aguardando_complementacao')::float / count(*) FROM gold.fato_solicitacao"
    )
    sla = "SELECT count(*) FILTER (WHERE data <= prazo_sla), count(*) FROM gold.fato_revisao"
    sem_escalonamento = (
        "SELECT count(*) FILTER (WHERE NOT com_solicitacao AND NOT negativa), count(*) FROM ("
        " SELECT bool_or(conversa_com_solicitacao) AS com_solicitacao,"
        " coalesce(bool_or(avaliacao = 'negativo'), false) AS negativa"
        " FROM gold.fato_interacao_chat GROUP BY conversa_id) c"
    )
    satisfacao = (
        "SELECT count(*) FILTER (WHERE avaliacao = 'positivo'), count(avaliacao)"
        " FROM gold.fato_interacao_chat"
    )
    cobertura = (
        "SELECT count(*) FROM (SELECT s.codigo FROM gold.dim_servico s"
        " JOIN gold.dim_documento d ON s.codigo = ANY(d.servicos)"
        " WHERE s.codigo LIKE 'SEP%%' AND d.autorizado AND d.situacao = 'vigente'"
        " GROUP BY 1 HAVING count(*) >= 3) c"
    )
    assert _um(conn, complementacao) == 0.5
    assert _um(conn, sla) == (2, 2)
    assert _um(conn, sem_escalonamento) == (1, 2)
    assert _um(conn, satisfacao) == (1, 1)
    assert _um(conn, cobertura) == 1


def test_documento_com_versao_nova_deixa_de_contar_como_autorizado(
    conn: psycopg.Connection, origem: SimpleNamespace
) -> None:
    _carregar(conn)
    consulta = "SELECT autorizado, conteudo_atualizado_em::text FROM gold.dim_documento WHERE id = %s"
    assert _um(conn, consulta, origem.docs[0]) == (True, "2026-11-01")
    _versao(conn, origem.execucao, origem.docs[0], 2, b"outra versao ficticia")
    _carregar(conn)
    assert _um(conn, consulta, origem.docs[0])[0] is False


# ---------------------------------------------------------------- mudanças e exclusões na origem


def test_mudanca_de_situacao_atualiza_a_linha_e_preserva_o_prazo_da_decisao(
    conn: psycopg.Connection, origem: SimpleNamespace
) -> None:
    _revisao(conn, origem.aberta, origem.atendente, "corrigir", "2026-11-09T12:00Z")
    _carregar(conn)
    conn.execute(
        "UPDATE app.solicitacao SET situacao = 'em_correcao', prazo_sla = '2026-11-20', responsavel_id = %s"
        " WHERE id = %s",
        (origem.revisora, origem.aberta),
    )
    _carregar(conn)
    protocolo = _um(conn, "SELECT protocolo FROM app.solicitacao WHERE id = %s", origem.aberta)
    assert conn.execute(
        "SELECT f.situacao_codigo, f.prazo_sla::text, r.prazo_sla::text, f.responsavel_id <> r.revisor_id"
        " FROM gold.fato_solicitacao f JOIN gold.fato_revisao r USING (protocolo) WHERE protocolo = %s",
        (protocolo,),
    ).fetchall() == [("em_correcao", "2026-11-20", "2026-11-09", True)]


def test_conversa_apagada_sai_da_gold_e_a_solicitacao_fica(
    conn: psycopg.Connection, origem: SimpleNamespace
) -> None:
    _carregar(conn)
    conn.execute("DELETE FROM app.conversa WHERE id = %s", (origem.conversa,))
    resumo = _carregar(conn)
    assert (resumo["fato_interacao_chat"], resumo["fato_citacao"]) == (1, 0)
    assert str(origem.conversa) not in json.dumps(_retrato(conn))
    assert conn.execute(
        "SELECT canal_codigo FROM gold.fato_solicitacao f JOIN app.solicitacao s USING (protocolo)"
        " WHERE s.id = %s",
        (origem.respondida,),
    ).fetchone() == ("chat",)


# ---------------------------------------------------------------- dado pessoal e direitos


def test_gold_so_tem_as_colunas_previstas(conn: psycopg.Connection) -> None:
    colunas: dict[str, set[str]] = {}
    for tabela, coluna in conn.execute(
        "SELECT c.relname, a.attname FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid"
        " WHERE c.relnamespace = 'gold'::regnamespace AND c.relkind IN ('r', 'p')"
        " AND a.attnum > 0 AND NOT a.attisdropped"
    ):
        colunas.setdefault(tabela, set()).add(coluna)
    assert colunas == {tabela: set(nomes.split()) for tabela, nomes in COLUNAS.items()}


def test_gold_nao_tem_valor_pessoal(conn: psycopg.Connection, origem: SimpleNamespace) -> None:
    """Procura, em toda a gold, os textos livres da origem, as contas e os hashes sem sal delas."""
    _carregar(conn)
    conteudo = json.dumps(_retrato(conn), ensure_ascii=False)
    assert "Revisor " in conteudo  # o retrato não está vazio
    proibidos = {PESSOAL, PESSOAL.encode().hex()}
    for (conta,) in conn.execute("SELECT id FROM app.usuario"):
        for texto in (str(conta), conta.hex):
            proibidos |= {
                texto,
                *(hashlib.new(a, texto.encode()).hexdigest() for a in ("md5", "sha1", "sha256")),
            }
        proibidos |= {hashlib.new(a, conta.bytes).hexdigest() for a in ("md5", "sha1", "sha256")}
    assert {p for p in proibidos if p in conteudo} == set()
    assert not re.search(r"\d{3}\.\d{3}\.\d{3}-\d{2}|[\w.]+@[\w.]+", conteudo)  # CPF ou e-mail


def test_revisor_tem_pseudonimo_estavel(conn: psycopg.Connection, origem: SimpleNamespace) -> None:
    consulta = (
        "SELECT p.usuario_id, r.pseudonimo FROM silver.revisor_pseudonimo p"
        " JOIN gold.dim_revisor r ON r.id = p.numero"
    )
    _carregar(conn)
    antes = dict(conn.execute(consulta).fetchall())
    # Quem só decidiu sobre relatório gerencial não entra.
    assert set(antes) == {origem.revisora, origem.atendente}
    assert all(re.fullmatch(r"Revisor \d{2}", nome) for nome in antes.values())
    novo = _usuario(conn)
    conn.execute("ALTER TABLE silver.revisor_pseudonimo ALTER COLUMN numero RESTART WITH 100")
    _revisao(conn, origem.aberta, novo, "corrigir", "2026-11-04T12:00Z")
    _carregar(conn)
    assert dict(conn.execute(consulta).fetchall()) == antes | {novo: "Revisor 100"}


def test_aplicacao_le_e_carrega_mas_nao_grava(conn: psycopg.Connection, origem: SimpleNamespace) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    assert _carregar(conn)["fato_solicitacao"] == 2
    for tabela in COLUNAS:
        conn.execute(f"SELECT 1 FROM gold.{tabela}")
        for comando in (f"DELETE FROM gold.{tabela}", f"TRUNCATE gold.{tabela}"):
            with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
                conn.execute(comando)
    with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
        conn.execute("SELECT 1 FROM silver.revisor_pseudonimo")


def test_funcao_da_carga_e_segura(conn: psycopg.Connection) -> None:
    definer, config, acl = _um(
        conn,
        "SELECT prosecdef, proconfig, proacl::text FROM pg_proc WHERE oid = 'gold.carregar()'::regprocedure",
    )
    assert definer is True
    assert config == ["search_path=pg_catalog, pg_temp"]
    assert "seplag_app=X/" in acl
    assert not re.search(r"[{,]=X/", acl)  # PUBLIC


# ---------------------------------------------------------------- dimensões fixas


def test_dimensoes_iguais_ao_catalogo_e_aos_estados(conn: psycopg.Connection) -> None:
    catalogo = json.loads((RAIZ / "config" / "dominio" / "servicos.json").read_text(encoding="utf-8"))
    servicos = set(conn.execute("SELECT codigo, nome, tag FROM gold.dim_servico").fetchall())
    assert servicos == {(s["codigo"], s["nome"], s["tag"]) for s in catalogo["servicos"]} | {
        ("NAO_INFORMADO", "Não informado", "Não informado")
    }
    situacoes = dict(conn.execute("SELECT codigo, aberta FROM gold.dim_situacao").fetchall())
    com_saida = {r[0] for r in conn.execute("SELECT de FROM app.transicao_permitida")}
    destinos = {r[0] for r in conn.execute("SELECT para FROM app.transicao_permitida")}
    assert situacoes == {s: s in com_saida for s in com_saida | destinos}


def test_calendario_sem_buracos(conn: psycopg.Connection) -> None:
    assert _um(
        conn,
        "SELECT min(data)::text, max(data)::text, max(data) - min(data) + 1 = count(*),"
        " bool_and(extract(isodow FROM semana_inicio) = 1 AND data - semana_inicio BETWEEN 0 AND 6)"
        " FROM gold.dim_tempo",
    ) == ("2020-01-01", "2040-12-31", True, True)
