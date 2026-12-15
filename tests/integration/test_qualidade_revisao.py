"""Testes das correções da revisão pós-merge do #111 (#208) num banco descartável.

DQ13 refeita sobre a trava ``processando_ate``, denominador da DQ14, amostra fora do alcance da API,
PUBLIC sem privilégio, ``executado_por`` com o papel efetivo e retenção das execuções.
Todos os dados são FICTÍCIOS. Cada teste roda numa transação desfeita ao final.
"""

# ruff: noqa: F811
# (F811: o nome da fixture importada reaparece como parâmetro dos testes, como manda o pytest)
from __future__ import annotations

import uuid

import psycopg
import pytest
from psycopg import errors
from test_qualidade import (  # noqa: F401  (fixtures e helpers reutilizados)
    _execucao_pipeline,
    _medir,
    _solicitacao,
    conn,
    url_banco,
)

pytestmark = pytest.mark.integration


# ---------------------------------------------------------------- DQ13: solicitação presa em processamento


def _em_processamento(c: psycopg.Connection, *entradas: str) -> tuple[uuid.UUID, str]:
    """Solicitação em ``em_processamento`` sem trava.

    ``entradas``: há quanto tempo (intervalo SQL) ela entrou em processamento, da mais antiga para a mais
    recente. Entre uma entrada e outra, passa por ``aguardando_complementacao``.
    """
    id_, protocolo = _solicitacao(c, historico=False)
    historico = [(None, "recebida", entradas[0])]
    for i, quando in enumerate(entradas):
        anterior = "recebida" if i == 0 else "aguardando_complementacao"
        if i:
            historico.append(("em_processamento", "aguardando_complementacao", quando))
        historico.append((anterior, "em_processamento", quando))
    for de, para, quando in historico:
        c.execute(
            "INSERT INTO app.historico_situacao (solicitacao_id, de, para, ator_papel, ocorrido_em)"
            " VALUES (%s, %s, %s, 'sistema', now() - %s::interval)",
            (id_, de, para, quando),
        )
    c.execute("UPDATE app.solicitacao SET situacao = 'em_processamento' WHERE id = %s", (id_,))
    return id_, protocolo


def _travar(c: psycopg.Connection, solicitacao_id: uuid.UUID, prazo: str) -> None:
    """Põe a trava como o Workflow faz, com o prazo em ``now() + prazo``."""
    c.execute(
        "UPDATE app.solicitacao SET processando_ate = now() + %s::interval,"
        " processando_execucao_id = gen_random_uuid() WHERE id = %s",
        (prazo, solicitacao_id),
    )


def test_dq13_trava_vencida_sem_linha_de_execucao_falha(conn: psycopg.Connection) -> None:
    """A execução morreu no meio: nada em audit.execucao_agente, só a trava vencida."""
    id_, protocolo = _em_processamento(conn, "3 hours")
    _travar(conn, id_, "-2 hours")
    assert conn.execute("SELECT count(*) FROM audit.execucao_agente").fetchone()[0] == 0
    avaliados, falhas, amostra = conn.execute("SELECT * FROM qualidade.medir('DQ13')").fetchone()
    assert (avaliados, falhas, amostra) == (1, 1, [protocolo])


def test_dq13_trava_em_dia_nao_falha(conn: psycopg.Connection) -> None:
    id_, _ = _em_processamento(conn, "3 days")  # entrada antiga, mas há uma execução rodando agora
    _travar(conn, id_, "4 minutes")
    assert _medir(conn, "DQ13") == (1, 0)


def test_dq13_trava_vencida_dentro_da_tolerancia_nao_falha(conn: psycopg.Connection) -> None:
    id_, _ = _em_processamento(conn, "1 hour")
    _travar(conn, id_, "-10 minutes")  # tolerância: minutos_execucao_presa = 30
    assert _medir(conn, "DQ13") == (1, 0)


def test_dq13_espera_normal_pela_rotina_diaria_nao_falha(conn: psycopg.Connection) -> None:
    _em_processamento(conn, "23 hours 50 minutes")  # o pior caso da rotina diária: quase 24 h
    assert _medir(conn, "DQ13") == (1, 0)


def test_dq13_sem_trava_alem_do_limite_falha(conn: psycopg.Connection) -> None:
    _em_processamento(conn, "27 hours")  # horas_espera_processamento = 26
    assert _medir(conn, "DQ13") == (1, 1)


def test_dq13_conta_a_ultima_entrada_em_processamento(conn: psycopg.Connection) -> None:
    _em_processamento(conn, "5 days", "1 hour")  # voltou da complementação há 1 hora
    assert _medir(conn, "DQ13") == (1, 0)


def test_dq13_so_avalia_solicitacoes_em_processamento(conn: psycopg.Connection) -> None:
    id_, _ = _solicitacao(conn, "em_processamento", "aguardando_revisao")
    _travar(conn, id_, "-2 hours")  # a trava ficou para trás, mas a solicitação já andou
    assert _medir(conn, "DQ13") == (0, 0)


def test_dq13_texto_da_regra_atualizado(conn: psycopg.Connection) -> None:
    nome, dimensao, descricao = conn.execute(
        "SELECT nome, dimensao, descricao FROM qualidade.regra WHERE codigo = 'DQ13'"
    ).fetchone()
    assert (nome, dimensao) == ("Solicitação presa em processamento", "atualidade")
    assert "processando_ate" in descricao and "horas_espera_processamento" in descricao
    valor, simulacao = conn.execute(
        "SELECT valor, simulacao FROM qualidade.parametro WHERE codigo = 'horas_espera_processamento'"
    ).fetchone()
    assert valor >= 24 and simulacao


# ---------------------------------------------------------------- DQ14 e DQ05


def _quarentena(c: psycopg.Connection, referencia: str, dias: int, resolvido: bool = False) -> None:
    c.execute(
        "INSERT INTO quarentena.registro (etapa, referencia, motivo, id_execucao, criado_em, resolvido_em)"
        " VALUES ('download', %s, 'falha fictícia', %s, now() - make_interval(days => %s),"
        " CASE WHEN %s THEN now() END)",
        (referencia, _execucao_pipeline(c), dias, resolvido),
    )


def test_dq14_ignora_itens_resolvidos(conn: psycopg.Connection) -> None:
    _quarentena(conn, "SEP07-DOC-001", 30, resolvido=True)
    _quarentena(conn, "SEP07-DOC-002", 60, resolvido=True)
    assert _medir(conn, "DQ14") == (0, 0)
    _quarentena(conn, "SEP07-DOC-003", 2)
    _quarentena(conn, "SEP07-DOC-004", 30)
    assert _medir(conn, "DQ14") == (2, 1)


def test_dq14_item_reaberto_conta_desde_a_primeira_ocorrencia(conn: psycopg.Connection) -> None:
    _quarentena(conn, "SEP07-DOC-001", 30)
    conn.execute("UPDATE quarentena.registro SET ocorrencias = 2, atualizado_em = now()")
    assert _medir(conn, "DQ14") == (1, 1)


def test_dq05_descricao_aceita_fim_hoje(conn: psycopg.Connection) -> None:
    descricao = conn.execute("SELECT descricao FROM qualidade.regra WHERE codigo = 'DQ05'").fetchone()[0]
    assert "hoje ou depois" in descricao


# ---------------------------------------------------------------- permissões


def test_aplicacao_nao_le_a_amostra_mas_le_o_resto_e_a_t5(conn: psycopg.Connection) -> None:
    _em_processamento(conn, "27 hours")
    conn.execute("SET LOCAL ROLE seplag_app")
    execucao = conn.execute("SELECT qualidade.avaliar()").fetchone()[0]
    for comando in ("SELECT amostra FROM qualidade.resultado", "SELECT * FROM qualidade.resultado"):
        with pytest.raises(errors.InsufficientPrivilege) as erro, conn.transaction():
            conn.execute(comando)
        assert erro.value.sqlstate == "42501"
    linha = conn.execute(
        "SELECT execucao_id, regra_codigo, situacao, avaliados, falhas, conformidade, erro_sqlstate,"
        " medido_em"
        " FROM qualidade.resultado WHERE execucao_id = %s AND regra_codigo = 'DQ13'",
        (execucao,),
    ).fetchone()
    assert linha[2:5] == ("avaliada", 1, 1)
    assert conn.execute(
        "SELECT registros_avaliados, falhas, situacao FROM qualidade.vw_t5 WHERE codigo = 'DQ13'"
    ).fetchone() == (1, 1, "avaliada")


def test_public_sem_privilegio_no_schema_qualidade(conn: psycopg.Connection) -> None:
    assert conn.execute(
        "SELECT has_schema_privilege('public', 'qualidade', 'USAGE'),"
        " has_schema_privilege('public', 'qualidade', 'CREATE')"
    ).fetchone() == (False, False)
    tabelas = conn.execute(
        "SELECT c.oid::regclass::text FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace"
        " WHERE n.nspname = 'qualidade' AND c.relkind IN ('r', 'v', 'm')"
    ).fetchall()
    assert len(tabelas) >= 5
    for (tabela,) in tabelas:
        assert not conn.execute(
            "SELECT has_table_privilege('public', %s,"
            " 'SELECT, INSERT, UPDATE, DELETE, TRUNCATE, REFERENCES, TRIGGER')",
            (tabela,),
        ).fetchone()[0], tabela
    funcoes = conn.execute(
        "SELECT p.oid::regprocedure::text FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
        " WHERE n.nspname = 'qualidade'"
    ).fetchall()
    assert len(funcoes) >= 2
    for (funcao,) in funcoes:
        assert not conn.execute(
            "SELECT has_function_privilege('public', %s, 'EXECUTE')", (funcao,)
        ).fetchone()[0], funcao
    # Nenhuma ACL do schema concede algo a PUBLIC (grantee 0).
    assert (
        conn.execute(
            "SELECT count(*) FROM ("
            " SELECT (aclexplode(nspacl)).grantee FROM pg_namespace WHERE nspname = 'qualidade'"
            " UNION ALL SELECT (aclexplode(c.relacl)).grantee FROM pg_class c"
            " JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'qualidade'"
            " UNION ALL SELECT (aclexplode(p.proacl)).grantee FROM pg_proc p"
            " JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'qualidade'"
            ") a WHERE grantee = 0"
        ).fetchone()[0]
        == 0
    )


# ---------------------------------------------------------------- executado_por e retenção


def test_executado_por_e_o_papel_efetivo(conn: psycopg.Connection) -> None:
    sessao = conn.execute("SELECT session_user").fetchone()[0]
    sem_role = conn.execute("SELECT qualidade.avaliar()").fetchone()[0]
    conn.execute("SET LOCAL ROLE seplag_app")
    com_role = conn.execute("SELECT qualidade.avaliar()").fetchone()[0]
    conn.execute("RESET ROLE")
    papeis = dict(
        conn.execute(
            "SELECT id, executado_por FROM qualidade.execucao WHERE id = ANY(%s)", ([sem_role, com_role],)
        ).fetchall()
    )
    assert papeis == {sem_role: sessao, com_role: "seplag_app"}


def _execucao_antiga(c: psycopg.Connection, dias: int) -> uuid.UUID:
    """Execução concluída há ``dias`` dias, com um resultado (gravada direto, como dono)."""
    id_ = c.execute(
        "INSERT INTO qualidade.execucao (executado_por, status, iniciada_em, concluida_em)"
        " VALUES ('teste', 'concluida', now() - make_interval(days => %s),"
        " now() - make_interval(days => %s) + interval '1 minute') RETURNING id",
        (dias, dias),
    ).fetchone()[0]
    c.execute(
        "INSERT INTO qualidade.resultado (execucao_id, regra_codigo, situacao, avaliados, falhas)"
        " VALUES (%s, 'DQ14', 'sem_registros', 0, 0)",
        (id_,),
    )
    return id_


def test_retencao_apaga_execucao_velha_e_mantem_a_ultima(conn: psycopg.Connection) -> None:
    velha = _execucao_antiga(conn, 120)
    recente = _execucao_antiga(conn, 10)
    atual = conn.execute("SELECT qualidade.avaliar()").fetchone()[0]
    restantes = {r[0] for r in conn.execute("SELECT id FROM qualidade.execucao")}
    assert restantes == {recente, atual}
    assert (
        conn.execute("SELECT count(*) FROM qualidade.resultado WHERE execucao_id = %s", (velha,)).fetchone()[
            0
        ]
        == 0
    )
    assert (
        conn.execute("SELECT count(*) FROM qualidade.vw_t5 WHERE situacao <> 'nao_executada'").fetchone()[0]
        > 0
    )
    valor = conn.execute(
        "SELECT valor FROM qualidade.parametro WHERE codigo = 'dias_retencao_qualidade'"
    ).fetchone()[0]
    assert valor == 90


def test_retencao_zero_mantem_so_a_execucao_da_t5(conn: psycopg.Connection) -> None:
    """Com retenção zero, tudo o que é anterior sai, mas a execução que alimenta a T5 fica."""
    _execucao_antiga(conn, 1)
    conn.execute("UPDATE qualidade.parametro SET valor = 0 WHERE codigo = 'dias_retencao_qualidade'")
    atual = conn.execute("SELECT qualidade.avaliar()").fetchone()[0]
    assert [r[0] for r in conn.execute("SELECT id FROM qualidade.execucao")] == [atual]
    assert (
        conn.execute("SELECT count(*) FROM qualidade.vw_t5 WHERE situacao = 'nao_executada'").fetchone()[0]
        == 0
    )


def test_objetos_novos_tem_comentario(conn: psycopg.Connection) -> None:
    for tabela in ("execucao", "resultado"):
        comentario = conn.execute(
            "SELECT obj_description(%s::regclass, 'pg_class')", (f"qualidade.{tabela}",)
        ).fetchone()[0]
        assert "dias_retencao_qualidade" in comentario
    fonte = conn.execute(
        "SELECT count(*) FROM qualidade.parametro"
        " WHERE codigo IN ('horas_espera_processamento', 'dias_retencao_qualidade') AND fonte <> ''"
    ).fetchone()[0]
    assert fonte == 2
