"""Convites, preferências e relatos de acessibilidade (#138), com dados fictícios e o papel da aplicação."""

from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
import yaml
from psycopg import errors

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
TABELAS = ("convite", "preferencia_notificacao", "preferencia_acessibilidade", "relato_acessibilidade")

_spec = importlib.util.spec_from_file_location("dicionario_138", RAIZ / "scripts" / "gerar_dicionario.py")
dicionario = importlib.util.module_from_spec(_spec)
sys.modules["dicionario_138"] = dicionario
_spec.loader.exec_module(dicionario)


@pytest.fixture(scope="module")
def banco() -> Iterator[psycopg.Connection]:
    """Banco temporário com as migrações. No CI, banco inacessível é falha; local, é skip."""
    url = os.environ.get("DATABASE_URL", "")
    try:
        psycopg.connect(dicionario.migrate.normalizar_url(url), connect_timeout=5).close()
    except psycopg.Error as erro:
        motivo = f"Postgres inacessível: {type(erro).__name__}"
        if os.environ.get("CI"):
            pytest.fail(motivo)
        pytest.skip(motivo)
    with dicionario.banco_migrado(url) as c:
        yield c


@pytest.fixture
def conn(banco: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """Cada teste roda como ``seplag_app``, numa transação desfeita ao final."""
    with psycopg.connect(banco.info.dsn, password=banco.info.password) as c:
        c.execute("SET LOCAL ROLE seplag_app")
        yield c
        c.rollback()


@pytest.fixture(scope="module")
def contrato() -> dict:
    texto = (RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(texto)["components"]["schemas"]


def _usuario(c: psycopg.Connection) -> uuid.UUID:
    return c.execute("INSERT INTO app.usuario (nome_exibicao) VALUES ('Fictício') RETURNING id").fetchone()[0]


def _token() -> str:
    return hashlib.sha256(uuid.uuid4().bytes).hexdigest()


def _convite(c: psycopg.Connection, **trocas: object) -> uuid.UUID:
    dados = {
        "nome_cifrado": b"nome cifrado",
        "email_cifrado": b"email cifrado",
        "email_hmac": uuid.uuid4().hex,
        "papeis": ["atendente", "revisor"],
        "token_hash": _token(),
        "convidado_por": trocas.get("convidado_por") or _usuario(c),
    } | trocas
    comando = "INSERT INTO app.convite ({}) VALUES ({}) RETURNING id".format(
        ", ".join(dados), ", ".join(f"%({k})s" for k in dados)
    )
    return c.execute(comando, dados).fetchone()[0]


def _vencido(c: psycopg.Connection, **trocas: object) -> uuid.UUID:
    inicio, fim = c.execute("SELECT now() - interval '73 hours', now() - interval '1 hour'").fetchone()
    return _convite(c, criado_em=inicio, enviado_em=inicio, expira_em=fim, **trocas)


def _recusa(c: psycopg.Connection, erro: type[Exception], comando: str, *parametros: object) -> None:
    with pytest.raises(erro), c.transaction():
        c.execute(comando, parametros)


# ---------------------------------------------------------------- contrato


def _colunas(c: psycopg.Connection, tabela: str) -> dict[str, tuple[bool, str | None]]:
    """Coluna -> (aceita nulo, padrão)."""
    return {
        nome: (nulo == "YES", padrao)
        for nome, nulo, padrao in c.execute(
            "SELECT column_name, is_nullable, column_default FROM information_schema.columns"
            " WHERE table_schema = 'app' AND table_name = %s",
            (tabela,),
        )
    }


def test_campos_iguais_aos_do_contrato(conn: psycopg.Connection, contrato: dict) -> None:
    """Campo novo no contrato falha aqui até existir no banco, e coluna nova, até ser explicada."""

    def campos(schema: str) -> set[str]:
        return set(contrato[schema]["properties"])

    so_do_convite = {"token_hash", "email_hmac", "convidado_por", "usuario_id", "enviado_em"}
    esperado_convite = (campos("Convite") | campos("ConviteEntrada")) - {"email_mascarado", "nome", "email"}
    assert set(_colunas(conn, "convite")) == (
        esperado_convite | {"nome_cifrado", "email_cifrado"} | so_do_convite
    )
    assert set(_colunas(conn, "preferencia_acessibilidade")) == campos("PreferenciasAcessibilidade") | {
        "usuario_id"
    }
    relato = campos("RelatoAcessibilidade")
    assert campos("RelatoAcessibilidadeEntrada") <= relato | {"texto"}
    # Anônimo: nada que leve à pessoa pode entrar na tabela.
    assert set(_colunas(conn, "relato_acessibilidade")) == relato - {"texto_mascarado"} | {"texto_cifrado"}


def test_preferencias_de_acessibilidade_seguem_valores_e_padroes_do_contrato(
    conn: psycopg.Connection, contrato: dict
) -> None:
    campos = contrato["PreferenciasAcessibilidade"]["properties"]
    conn.execute("INSERT INTO app.preferencia_acessibilidade (usuario_id) VALUES (%s)", (_usuario(conn),))
    nomes = list(campos)
    linha = conn.execute(f"SELECT {', '.join(nomes)} FROM app.preferencia_acessibilidade").fetchone()
    assert dict(zip(nomes, linha, strict=True)) == {n: c["default"] for n, c in campos.items()}
    definicao = conn.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'ck_preferencia_tamanho_texto'"
    ).fetchone()[0]
    assert set(re.findall(r"'([^']+)'", definicao)) == set(campos["tamanho_texto"]["enum"])


def test_pagina_do_relato_usa_o_padrao_do_contrato(conn: psycopg.Connection, contrato: dict) -> None:
    padrao = contrato["RelatoAcessibilidadeEntrada"]["properties"]["pagina"]["pattern"]
    definicoes = [
        d
        for (d,) in conn.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
            " WHERE conrelid = 'app.relato_acessibilidade'::regclass"
        )
    ]
    assert any(f"'{padrao}'" in d for d in definicoes)


# ---------------------------------------------------------------- convites


def test_convite_vale_72_horas_e_comeca_pendente(conn: psycopg.Connection) -> None:
    _convite(conn)
    linha = conn.execute("SELECT situacao, expira_em - enviado_em = interval '72 hours' FROM app.convite")
    assert linha.fetchone() == ("pendente", True)


@pytest.mark.parametrize(
    "trocas",
    [
        {"papeis": ["solicitante"]},
        {"papeis": ["atendente", "solicitante"]},
        {"papeis": ["atendente", "atendente"]},
        {"papeis": ["inexistente"]},
        {"papeis": []},
        {"papeis": ["atendente", None]},
        {"token_hash": "token-em-claro"},
        {"nome_cifrado": b""},
        {"email_cifrado": b""},
        {"situacao": "cancelado"},
        {"situacao": "inexistente"},
        {"expira_em": "2999-01-01T00:00Z"},
        {"expira_em": "2000-01-01T00:00Z"},
    ],
    ids=str,
)
def test_convite_invalido_e_recusado(conn: psycopg.Connection, trocas: dict) -> None:
    quem = _usuario(conn)
    # Perfil desconhecido e nulo podem parar no domínio ou no CHECK: os dois são erro de integridade.
    with pytest.raises(errors.IntegrityError), conn.transaction():
        _convite(conn, convidado_por=quem, **trocas)
    _convite(conn, convidado_por=quem)


def test_um_convite_pendente_por_email(conn: psycopg.Connection) -> None:
    primeiro = _convite(conn, email_hmac="mesmo")
    with pytest.raises(errors.UniqueViolation), conn.transaction():
        _convite(conn, email_hmac="mesmo")
    conn.execute("UPDATE app.convite SET situacao = 'cancelado' WHERE id = %s", (primeiro,))
    _convite(conn, email_hmac="mesmo")


def test_aceite_exige_conta_e_so_acontece_uma_vez(conn: psycopg.Connection) -> None:
    convite, conta = _convite(conn), _usuario(conn)
    _recusa(conn, errors.CheckViolation, "UPDATE app.convite SET situacao = 'aceito'")
    _recusa(conn, errors.CheckViolation, "UPDATE app.convite SET usuario_id = %s", conta)
    aceitar = "UPDATE app.convite SET situacao = 'aceito', usuario_id = %s WHERE id = %s"
    conn.execute(aceitar, (conta, convite))
    _recusa(conn, errors.CheckViolation, aceitar, conta, convite)


@pytest.mark.parametrize("fim", ["aceito", "cancelado", "expirado"])
def test_convite_encerrado_nao_muda(conn: psycopg.Connection, fim: str) -> None:
    _vencido(conn) if fim == "expirado" else _convite(conn)
    conta = _usuario(conn) if fim == "aceito" else None
    conn.execute("UPDATE app.convite SET situacao = %s, usuario_id = %s", (fim, conta))
    for situacao in ("pendente", "aceito", "cancelado", "expirado"):
        _recusa(conn, errors.CheckViolation, "UPDATE app.convite SET situacao = %s", situacao)
    _recusa(conn, errors.CheckViolation, "UPDATE app.convite SET token_hash = %s", _token())


def test_convite_vencido_nao_e_aceito_nem_cancelado(conn: psycopg.Connection) -> None:
    conta = _usuario(conn)
    _vencido(conn)
    aceitar = "UPDATE app.convite SET situacao = 'aceito', usuario_id = %s"
    _recusa(conn, errors.CheckViolation, aceitar, conta)
    _recusa(conn, errors.CheckViolation, "UPDATE app.convite SET situacao = 'cancelado'")
    # Nem prorrogando a validade no mesmo comando.
    prorrogar = ", token_hash = %s, enviado_em = now(), expira_em = now() + interval '1 hour'"
    _recusa(conn, errors.CheckViolation, aceitar + prorrogar, conta, _token())
    conn.execute("UPDATE app.convite SET situacao = 'expirado'")


def test_convite_valido_nao_pode_ser_marcado_como_expirado(conn: psycopg.Connection) -> None:
    _convite(conn)
    _recusa(conn, errors.CheckViolation, "UPDATE app.convite SET situacao = 'expirado'")


def test_reenvio_exige_token_novo(conn: psycopg.Connection) -> None:
    _vencido(conn)
    validade = "UPDATE app.convite SET enviado_em = now(), expira_em = now() + interval '72 hours'"
    _recusa(conn, errors.CheckViolation, validade)
    novo = _token()
    conn.execute(validade + ", token_hash = %s", (novo,))
    consulta = "SELECT token_hash, situacao, expira_em > now() FROM app.convite"
    assert conn.execute(consulta).fetchone() == (novo, "pendente", True)


@pytest.mark.parametrize("coluna", ["papeis", "email_hmac", "email_cifrado", "nome_cifrado", "convidado_por"])
def test_quem_foi_convidado_e_com_que_perfis_nao_muda(conn: psycopg.Connection, coluna: str) -> None:
    _convite(conn)
    _recusa(conn, errors.InsufficientPrivilege, f"UPDATE app.convite SET {coluna} = {coluna}")


# ---------------------------------------------------------------- preferências


def test_codigo_de_acesso_nao_pode_ser_desligado(conn: psycopg.Connection) -> None:
    gravar = (
        "INSERT INTO app.preferencia_notificacao VALUES (%s, %s, %s)"
        " ON CONFLICT (usuario_id, tipo) DO UPDATE SET enviar_email = excluded.enviar_email"
    )
    u = _usuario(conn)
    _recusa(conn, errors.CheckViolation, gravar, u, "codigo_2fa", False)
    _recusa(conn, errors.CheckViolation, gravar, u, "evento_inexistente", True)
    for enviar in (True, False):
        conn.execute(gravar, (u, "resposta_aprovada", enviar))
    consulta = "SELECT tipo, enviar_email FROM app.preferencia_notificacao"
    assert conn.execute(consulta).fetchall() == [("resposta_aprovada", False)]


def test_preferencias_de_acessibilidade_sao_substituidas(conn: psycopg.Connection) -> None:
    gravar = (
        "INSERT INTO app.preferencia_acessibilidade VALUES (%s, %s, %s, %s, %s)"
        " ON CONFLICT (usuario_id) DO UPDATE SET (tamanho_texto, alto_contraste, leitura_automatica,"
        " resposta_completa) = (excluded.tamanho_texto, excluded.alto_contraste,"
        " excluded.leitura_automatica, excluded.resposta_completa)"
    )
    u = _usuario(conn)
    for valores in (("muito_grande", True, True, True), ("grande", None, False, False)):
        conn.execute(gravar, (u, *valores))
        linha = conn.execute("SELECT * FROM app.preferencia_acessibilidade").fetchone()
        assert linha == (u, *valores)
    _recusa(conn, errors.CheckViolation, gravar, u, "gigante", None, False, False)


def test_preferencias_de_acessibilidade_nao_sao_usadas_por_outros_objetos(banco: psycopg.Connection) -> None:
    """Contrato: não entram na camada gold nem no painel. Nenhuma view ou função do banco as lê."""
    achados = banco.execute(
        "SELECT schemaname || '.' || viewname FROM pg_views WHERE definition LIKE %(t)s"
        " AND schemaname NOT IN ('pg_catalog', 'information_schema')"
        " UNION ALL SELECT p.oid::regprocedure::text FROM pg_proc p WHERE p.prosrc LIKE %(t)s",
        {"t": "%preferencia_acessibilidade%"},
    ).fetchall()
    assert achados == []


# ---------------------------------------------------------------- relatos


def test_relato_so_permite_apagar_o_codigo_de_suporte(conn: psycopg.Connection) -> None:
    gravar = (
        "INSERT INTO app.relato_acessibilidade (texto_cifrado, pagina, codigo_suporte) VALUES (%s, %s, %s)"
    )
    conn.execute(gravar, (b"cifrado", "E04", uuid.uuid4()))
    _recusa(
        conn,
        errors.InsufficientPrivilege,
        "UPDATE app.relato_acessibilidade SET codigo_suporte = %s",
        uuid.uuid4(),
    )
    _recusa(conn, errors.InsufficientPrivilege, "UPDATE app.relato_acessibilidade SET texto_cifrado = 'x'")
    _recusa(conn, errors.InsufficientPrivilege, "DELETE FROM app.relato_acessibilidade")
    conn.execute("UPDATE app.relato_acessibilidade SET codigo_suporte = NULL")


@pytest.mark.parametrize(
    ("texto", "pagina"), [(b"", "S08"), (b"x", "X08"), (b"x", "S8"), (b"x", "S08\n"), (b"x", "/inicio")]
)
def test_relato_invalido_e_recusado(conn: psycopg.Connection, texto: bytes, pagina: str) -> None:
    gravar = "INSERT INTO app.relato_acessibilidade (texto_cifrado, pagina) VALUES (%s, %s)"
    _recusa(conn, errors.CheckViolation, gravar, texto, pagina)


def test_excluir_a_conta_leva_as_preferencias_e_o_convite_aceito(conn: psycopg.Connection) -> None:
    u, quem = _usuario(conn), _usuario(conn)
    conn.execute("INSERT INTO app.preferencia_notificacao VALUES (%s, 'resposta_aprovada', false)", (u,))
    conn.execute("INSERT INTO app.preferencia_acessibilidade (usuario_id) VALUES (%s)", (u,))
    _convite(conn, convidado_por=quem)
    conn.execute("UPDATE app.convite SET situacao = 'aceito', usuario_id = %s", (u,))
    conn.execute("DELETE FROM app.usuario WHERE id = %s", (u,))
    assert [conn.execute(f"SELECT count(*) FROM app.{t}").fetchone()[0] for t in TABELAS] == [0, 0, 0, 0]
