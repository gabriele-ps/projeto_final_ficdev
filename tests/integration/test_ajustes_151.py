"""Ajustes do banco apontados na revisão do #86 (#151) num banco descartável.

Desafio fictício (#143) sem uso e sem troca de marca pela aplicação, texto do comentário de
``app.validar_situacao_relatorio()`` e retenção do fictício 1 dia depois de expirar (#118).
Todos os dados são FICTÍCIOS. Cada teste roda numa transação desfeita ao final.
"""

# ruff: noqa: F811
# (F811: o nome da fixture importada reaparece como parâmetro dos testes, como manda o pytest)
from __future__ import annotations

import uuid

import psycopg
import pytest
from psycopg import errors
from test_lgpd import (  # noqa: F401  (fixtures e helpers reutilizados)
    _existe,
    _ha,
    _inserir,
    _reter,
    _usuario,
    banco,
    conn,
)

pytestmark = pytest.mark.integration

HMAC_FICTICIO = "a" * 64


def _desafio(
    c: psycopg.Connection,
    usuario: uuid.UUID | None,
    *,
    criado: str = "0 seconds",
    expira: str = "-10 minutes",
) -> uuid.UUID:
    """Desafio criado há ``criado`` e que expira em ``now() - expira``. Sem usuário, é fictício."""
    return _inserir(
        c,
        "app.otp",
        usuario_id=usuario,
        ficticio=usuario is None,
        finalidade="confirmar_email",
        codigo_hmac=HMAC_FICTICIO,
        criado_em=_ha(c, criado),
        expira_em=_ha(c, expira),
    )


# ---------------------------------------------------------------- item 2: desafio fictício


def test_desafio_ficticio_nao_pode_ser_consumido(conn: psycopg.Connection) -> None:
    """Nem na gravação nem depois, nem pelo dono do banco: é o CHECK, não o GRANT."""
    ficticio, real = _desafio(conn, None), _desafio(conn, _usuario(conn))
    with pytest.raises(errors.CheckViolation, match="ck_otp_ficticio_sem_uso"), conn.transaction():
        conn.execute("UPDATE app.otp SET usado_em = now() WHERE id = %s", (ficticio,))
    with pytest.raises(errors.CheckViolation, match="ck_otp_ficticio_sem_uso"), conn.transaction():
        conn.execute(
            "INSERT INTO app.otp (ficticio, finalidade, codigo_hmac, expira_em, usado_em)"
            " VALUES (true, '2fa', %s, now() + interval '10 minutes', now())",
            (HMAC_FICTICIO,),
        )
    assert conn.execute("UPDATE app.otp SET usado_em = now() WHERE id = %s", (real,)).rowcount == 1


@pytest.mark.parametrize(
    ("coluna", "valor"),
    [
        ("ficticio", False),
        ("usuario_id", None),
        ("finalidade", "2fa"),
        ("criado_em", None),
        ("id", None),
    ],
)
def test_aplicacao_nao_muda_marca_destinatario_nem_finalidade(
    conn: psycopg.Connection, coluna: str, valor: object
) -> None:
    """Sem UPDATE nessas colunas, um desafio fictício não vira real pela API."""
    ficticio = _desafio(conn, None)
    if coluna == "usuario_id":
        valor = _usuario(conn)
    elif coluna == "criado_em":
        valor = _ha(conn, "1 hour")
    elif coluna == "id":
        valor = uuid.uuid4()
    conn.execute("SET LOCAL ROLE seplag_app")
    with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
        conn.execute(f"UPDATE app.otp SET {coluna} = %s WHERE id = %s", (valor, ficticio))
    conn.execute("RESET ROLE")


def test_aplicacao_altera_as_colunas_que_o_repositorio_usa(conn: psycopg.Connection) -> None:
    """As mesmas atualizações de ``autenticacao_postgres`` (tentativa, reenvio e consumo)."""
    real = _desafio(conn, _usuario(conn), expira="-10 minutes")
    conn.execute("SET LOCAL ROLE seplag_app")
    comandos = (
        "UPDATE app.otp SET tentativas = tentativas + 1 WHERE id = %s",
        "UPDATE app.otp SET codigo_hmac = 'novo', expira_em = now() + interval '10 minutes',"
        " enviado_em = now(), tentativas = 0, reenvios = reenvios + 1 WHERE id = %s",
        "UPDATE app.otp SET usado_em = now() WHERE id = %s AND NOT ficticio AND usado_em IS NULL",
    )
    assert [conn.execute(c, (real,)).rowcount for c in comandos] == [1, 1, 1]
    conn.execute("RESET ROLE")


def test_aplicacao_tem_update_so_por_coluna_em_otp(conn: psycopg.Connection) -> None:
    """A aplicação não tem UPDATE na tabela inteira, só nas colunas do repositório; INSERT e DELETE seguem."""
    tabela = conn.execute(
        "SELECT has_table_privilege('seplag_app', 'app.otp', 'UPDATE'),"
        " has_table_privilege('seplag_app', 'app.otp', 'INSERT'),"
        " has_table_privilege('seplag_app', 'app.otp', 'DELETE')"
    ).fetchone()
    assert tabela == (False, True, True)


# ---------------------------------------------------------------- item 3: comentários


def test_comentarios_corrigidos(conn: psycopg.Connection) -> None:
    funcao = conn.execute(
        "SELECT obj_description('app.validar_situacao_relatorio()'::regprocedure, 'pg_proc')"
    ).fetchone()[0]
    assert "app.transicao_relatorio_permitida, mudança de conteúdo" in funcao
    restricao = conn.execute(
        "SELECT obj_description(oid, 'pg_constraint') FROM pg_constraint"
        " WHERE conname = 'ck_otp_ficticio_sem_uso'"
    ).fetchone()[0]
    assert restricao


# ---------------------------------------------------------------- item 4: retenção do fictício


def test_retencao_apaga_ficticio_um_dia_depois_de_expirar(conn: psycopg.Connection) -> None:
    """O fictício sai 1 dia depois de ``expira_em``; o real segue os 90 dias da regra ``otp``."""
    u = _usuario(conn)
    ficticio_vencido = _desafio(conn, None, criado="1 day 1 hour", expira="1 day 50 minutes")
    ficticio_no_prazo = _desafio(conn, None, criado="23 hours 10 minutes", expira="23 hours")
    real_expirado = _desafio(conn, u, criado="2 days", expira="1 day 23 hours")
    assert _reter(conn)["otp"] == {"otp": 1}
    assert [_existe(conn, "app.otp", d) for d in (ficticio_vencido, ficticio_no_prazo, real_expirado)] == [
        False,
        True,
        True,
    ]
    assert _reter(conn)["otp"] == {"otp": 0}  # repetir não apaga mais nada
