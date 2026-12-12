"""Testes das migrações base do Squad Dados (#11, #81) num banco descartável.

Cada teste roda numa transação desfeita ao final, exceto os de concorrência.
"""

from __future__ import annotations

import hashlib
import importlib.util
import os
import re
import sys
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
import yaml
from psycopg import errors, sql
from psycopg.types.json import Jsonb

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
SCHEMAS = {"app", "rag", "bronze", "silver", "gold", "audit", "quarentena", "qualidade"}
DESCRICAO = "Pedido fictício usado somente nos testes."

_spec = importlib.util.spec_from_file_location("migrate_base", RAIZ / "scripts" / "migrate.py")
migrate = importlib.util.module_from_spec(_spec)
sys.modules["migrate_base"] = migrate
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
    nome = f"seplag_base_{uuid.uuid4().hex[:10]}"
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


@pytest.fixture(scope="module")
def openapi() -> dict:
    texto = (RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
    return yaml.safe_load(texto)["components"]["schemas"]


def _usuario(c: psycopg.Connection) -> uuid.UUID:
    return c.execute("INSERT INTO app.usuario (nome_exibicao) VALUES ('Fictício') RETURNING id").fetchone()[0]


def _solicitacao(c: psycopg.Connection, usuario: uuid.UUID | None = None, **campos: object) -> tuple:
    """Cria uma solicitação e devolve (id, protocolo)."""
    dados = {
        "usuario_id": usuario or _usuario(c),
        "servico_codigo": "SEP07",
        "descricao": DESCRICAO,
        **campos,
    }
    comando = sql.SQL("INSERT INTO app.solicitacao ({}) VALUES ({}) RETURNING id, protocolo").format(
        sql.SQL(", ").join(map(sql.Identifier, dados)), sql.SQL(", ").join(sql.Placeholder() * len(dados))
    )
    return c.execute(comando, list(dados.values())).fetchone()


def _transicoes_do_documento() -> set[tuple[str, str]]:
    """Pares do diagrama de estados em docs/02 §6."""
    texto = (RAIZ / "docs" / "02-arquitetura-e-fluxogramas.md").read_text(encoding="utf-8")
    diagrama = texto.split("## 6. Estados da solicitação")[1].split("```")[1]
    return set(re.findall(r"^\s+(\w+) --> (\w+):", diagrama, re.M))


def _evento(c: psycopg.Connection, **dados: object) -> None:
    c.execute(
        "INSERT INTO audit.evento (tipo, entidade, ator_papel, dados) "
        "VALUES ('teste', 'teste', 'sistema', %s)",
        (Jsonb(dados),),
    )


# ---------------------------------------------------------------- estrutura


def test_schemas_existem(conn: psycopg.Connection) -> None:
    assert {r[0] for r in conn.execute("SELECT nspname FROM pg_namespace")} >= SCHEMAS


def test_toda_tabela_e_coluna_tem_comentario(conn: psycopg.Connection) -> None:
    consulta = """
        SELECT format('%%s.%%s.%%s', n.nspname, c.relname, coalesce(a.attname, '(tabela)'))
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        CROSS JOIN LATERAL (
            SELECT NULL::name AS attname, 0 AS attnum
            UNION ALL
            SELECT attname, attnum FROM pg_attribute
            WHERE attrelid = c.oid AND attnum > 0 AND NOT attisdropped
        ) a
        WHERE c.relkind IN ('r', 'p') AND n.nspname = ANY(%s)
          AND coalesce(CASE WHEN a.attnum = 0 THEN obj_description(c.oid, 'pg_class')
                            ELSE col_description(c.oid, a.attnum) END, '') = ''
    """
    assert conn.execute(consulta, (sorted(SCHEMAS),)).fetchall() == []


def test_tabelas_do_modelo_existem(conn: psycopg.Connection) -> None:
    """Toda entidade do diagrama ER (docs/02 §15) tem tabela em app ou audit."""
    texto = (RAIZ / "docs" / "02-arquitetura-e-fluxogramas.md").read_text(encoding="utf-8")
    er = texto.split("## 15. Modelo de dados")[1].split("```")[1]
    entidades = {n.lower() for par in re.findall(r"^\s+([A-Z_]+) \|\|--o\{ ([A-Z_]+)", er, re.M) for n in par}
    tabelas = {
        r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname IN ('app', 'audit')")
    }
    assert len(entidades) > 15
    assert entidades - tabelas == set()


@pytest.mark.parametrize(
    ("dominio", "schema"),
    [
        ("codigo_servico", "CodigoServico"),
        ("situacao_solicitacao", "SituacaoSolicitacao"),
        ("codigo_papel", "Papel"),
    ],
)
def test_dominios_iguais_ao_contrato(
    conn: psycopg.Connection, openapi: dict, dominio: str, schema: str
) -> None:
    definicao = conn.execute(
        "SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c JOIN pg_type t ON t.oid = c.contypid "
        "WHERE t.typname = %s",
        (dominio,),
    ).fetchone()[0]
    assert set(re.findall(r"'([^']+)'", definicao)) == set(openapi[schema]["enum"])


@pytest.mark.parametrize(
    ("restricao", "schema"),
    [("ck_anexo_tipo", "TipoArquivo"), ("ck_notificacao_tipo", "TipoNotificacao")],
)
def test_listas_iguais_ao_contrato(
    conn: psycopg.Connection, openapi: dict, restricao: str, schema: str
) -> None:
    definicao = conn.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s", (restricao,)
    ).fetchone()[0]
    assert set(re.findall(r"'([^']+)'", definicao)) == set(openapi[schema]["enum"])


# ---------------------------------------------------------------- protocolo


def test_protocolo_sequencial_por_ano_no_fuso_de_cuiaba(conn: psycopg.Connection) -> None:
    usuario = _usuario(conn)
    # 2031-01-01 03:00 UTC ainda é 31/12/2030 em Cuiabá.
    datas = ["2030-05-01T12:00Z", "2031-01-01T03:00Z", "2031-01-01T05:00Z"]
    protocolos = [_solicitacao(conn, usuario, criado_em=d)[1] for d in datas]
    assert protocolos == ["SEPLAG-2030-000001", "SEPLAG-2030-000002", "SEPLAG-2031-000001"]


def test_protocolo_nao_pode_ser_informado_nem_alterado(conn: psycopg.Connection) -> None:
    id_, _ = _solicitacao(conn)
    with pytest.raises(errors.CheckViolation, match="não pode ser alterado"), conn.transaction():
        conn.execute("UPDATE app.solicitacao SET protocolo = 'SEPLAG-2026-999999' WHERE id = %s", (id_,))
    with pytest.raises(errors.CheckViolation, match="gerado pelo banco"):
        _solicitacao(conn, protocolo="SEPLAG-2026-000001")


def test_protocolo_sem_colisao_com_gravacoes_simultaneas(url_banco: str) -> None:
    protocolos: list[str] = []

    def abrir() -> None:
        with psycopg.connect(url_banco, autocommit=True) as c:
            usuario = _usuario(c)
            protocolos.extend(_solicitacao(c, usuario, criado_em="2040-06-01T12:00Z")[1] for _ in range(5))

    tarefas = [threading.Thread(target=abrir) for _ in range(4)]
    for t in tarefas:
        t.start()
    for t in tarefas:
        t.join()
    assert sorted(protocolos) == [f"SEPLAG-2040-{n:06d}" for n in range(1, 21)]


# ---------------------------------------------------------------- estados


def test_transicoes_iguais_ao_diagrama(conn: psycopg.Connection) -> None:
    no_banco = set(conn.execute("SELECT de, para FROM app.transicao_permitida").fetchall())
    assert len(no_banco) == 18
    assert no_banco == _transicoes_do_documento()


def test_trigger_aceita_so_as_transicoes_da_tabela(conn: psycopg.Connection, openapi: dict) -> None:
    """Testa os 110 pares possíveis de situações diferentes."""
    permitidas = _transicoes_do_documento()
    id_, _ = _solicitacao(conn)
    situacoes = openapi["SituacaoSolicitacao"]["enum"]
    aceitas = set()
    for de in situacoes:
        # Desliga os triggers só para posicionar a solicitação na situação de origem.
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute("UPDATE app.solicitacao SET situacao = %s WHERE id = %s", (de, id_))
        conn.execute("SET LOCAL session_replication_role = origin")
        for para in situacoes:
            if para == de:
                continue
            try:
                with conn.transaction(force_rollback=True):
                    conn.execute("UPDATE app.solicitacao SET situacao = %s WHERE id = %s", (para, id_))
                    aceitas.add((de, para))
            except errors.CheckViolation as erro:
                assert "transição não permitida" in str(erro)
    assert aceitas == permitidas


def test_solicitacao_comeca_como_recebida(conn: psycopg.Connection) -> None:
    with pytest.raises(errors.CheckViolation, match="recebida"):
        _solicitacao(conn, situacao="aprovada")


def test_historico_recusa_transicao_invalida(conn: psycopg.Connection) -> None:
    id_, _ = _solicitacao(conn)
    comando = (
        "INSERT INTO app.historico_situacao (solicitacao_id, de, para, ator_papel) "
        "VALUES (%s, %s, %s, 'sistema')"
    )
    conn.execute(comando, (id_, None, "recebida"))
    conn.execute(comando, (id_, "recebida", "em_processamento"))
    with pytest.raises(errors.ForeignKeyViolation), conn.transaction():
        conn.execute(comando, (id_, "recebida", "respondida"))
    with pytest.raises(errors.CheckViolation):
        conn.execute(comando, (id_, None, "respondida"))


def test_concorrencia_otimista(conn: psycopg.Connection) -> None:
    id_, _ = _solicitacao(conn)
    comando = "UPDATE app.solicitacao SET versao = versao + 1 WHERE id = %s AND versao = 1"
    assert conn.execute(comando, (id_,)).rowcount == 1
    assert conn.execute(comando, (id_,)).rowcount == 0


def test_idempotencia_por_usuario(conn: psycopg.Connection) -> None:
    usuario = _usuario(conn)
    _solicitacao(conn, usuario, idempotency_key="k1")
    _solicitacao(conn, idempotency_key="k1")  # outro usuário pode usar a mesma chave
    with pytest.raises(errors.UniqueViolation):
        _solicitacao(conn, usuario, idempotency_key="k1")


def test_descricao_curta_recusada(conn: psycopg.Connection) -> None:
    with pytest.raises(errors.CheckViolation):
        _solicitacao(conn, descricao="curta" + " " * 30)


# ---------------------------------------------------------------- demais regras


def test_permissoes_iguais_a_matriz_dos_requisitos(conn: psycopg.Connection, openapi: dict) -> None:
    """Compara o seed com a tabela de docs/01 §5, linha a linha."""
    linhas = {
        "Usar chat": ["chat:usar", "solicitacao:propria", "conta:propria"],
        "Ver fila": ["fila:ver"],
        "Ver conteúdo da solicitação": ["solicitacao:ver_conteudo"],
        "Editar minuta": ["minuta:editar"],
        "**Aprovar ou reprovar": ["minuta:aprovar"],
        "Ver dashboard": ["dashboard:ver"],
        "Gerar minuta de relatório": ["relatorio:gerar"],
        "**Aprovar relatório": ["relatorio:aprovar"],
        "Gerenciar acervo": ["acervo:gerenciar"],
        "Ver auditoria": ["auditoria:ver"],
        "Gerenciar usuários": ["admin:gerenciar"],
        "Ver CPF completo": ["cpf:ver_completo"],
    }
    texto = (RAIZ / "docs" / "01-requisitos-e-regras.md").read_text(encoding="utf-8")
    tabela = [
        [c.strip() for c in linha.strip("|").split("|")]
        for linha in texto.split("## 5. Perfis")[1].split("## 6.")[0].splitlines()
        if linha.startswith("|")
    ]
    papeis = tabela[0][1:]
    esperado = {
        (papel, permissao)
        for linha in tabela[2:]
        for prefixo, permissoes in linhas.items()
        if linha[0].startswith(prefixo)
        for papel, marca in zip(papeis, linha[1:], strict=True)
        if "✅" in marca
        for permissao in permissoes
    }
    assert len(tabela[2:]) == len(linhas)
    obtido = set(conn.execute("SELECT papel, permissao FROM app.papel_permissao").fetchall())
    assert obtido == esperado
    assert {p for _, p in obtido} == set(openapi["Permissao"]["enum"]) - {"publico", "cron"}


def test_seeds_sao_idempotentes(conn: psycopg.Connection) -> None:
    contar = (
        "SELECT (SELECT count(*) FROM app.papel_permissao), (SELECT count(*) FROM app.transicao_permitida)"
    )
    antes = conn.execute(contar).fetchone()
    arquivo = next((RAIZ / "db" / "migrations").glob("*__dados_papeis_permissoes.sql"))
    conn.execute(arquivo.read_text(encoding="utf-8"))
    assert conn.execute(contar).fetchone() == antes


def test_decisao_negativa_exige_justificativa(conn: psycopg.Connection) -> None:
    comando = (
        "INSERT INTO app.revisao (alvo_tipo, alvo_id, versao, decisao, revisor_id, justificativa) "
        "VALUES ('dicionario_resposta', gen_random_uuid(), 1, %s, %s, %s)"
    )
    revisor = _usuario(conn)
    conn.execute(comando, ("aprovar", revisor, None))
    conn.execute(comando, ("reprovar", revisor, "Falta a fonte"))
    for decisao in ("reprovar", "corrigir"):
        with pytest.raises(errors.CheckViolation), conn.transaction():
            conn.execute(comando, (decisao, revisor, "    "))


def test_usuario_ativo_completo_e_anonimizado_vazio(conn: psycopg.Connection) -> None:
    usuario = _usuario(conn)
    with pytest.raises(errors.CheckViolation), conn.transaction():
        conn.execute("UPDATE app.usuario SET status = 'ativo' WHERE id = %s", (usuario,))
    conn.execute(
        "UPDATE app.usuario SET status = 'ativo', email_hmac = 'h', senha_hash = 's' WHERE id = %s",
        (usuario,),
    )
    with pytest.raises(errors.CheckViolation):
        conn.execute(
            "UPDATE app.usuario SET status = 'desativado', anonimizado_em = now() WHERE id = %s", (usuario,)
        )


def test_arquivo_original_e_conferido_e_imutavel(conn: psycopg.Connection) -> None:
    comando = (
        "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado) "
        "VALUES (%s, 'text/csv', %s, %s, 'anexo')"
    )
    conteudo = b"coluna\nvalor"
    conn.execute(comando, (hashlib.sha256(conteudo).hexdigest(), len(conteudo), conteudo))
    with pytest.raises(errors.CheckViolation), conn.transaction():
        conn.execute(comando, ("0" * 64, len(conteudo), conteudo))
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute("UPDATE bronze.arquivo SET mime = 'application/pdf'")


# ---------------------------------------------------------------- auditoria


@pytest.mark.parametrize(
    "comando",
    ["UPDATE audit.evento SET tipo = 'x'", "DELETE FROM audit.evento", "TRUNCATE audit.evento"],
)
def test_auditoria_so_aceita_insercao(conn: psycopg.Connection, comando: str) -> None:
    _evento(conn)
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute(comando)


def test_cadeia_de_hash_integra_em_qualquer_fuso(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL TimeZone = 'America/Cuiaba'")
    for n in range(3):
        _evento(conn, n=n)
    conn.execute("SET LOCAL TimeZone = 'Asia/Tokyo'")
    assert conn.execute("SELECT audit.verificar_cadeia()").fetchone()[0] is None
    cadeia = conn.execute("SELECT hash_anterior, hash FROM audit.evento ORDER BY sequencia").fetchall()
    assert [anterior for anterior, _ in cadeia[1:]] == [hash_ for _, hash_ in cadeia[:-1]]


@pytest.mark.parametrize(
    "adulteracao",
    [
        """UPDATE audit.evento SET dados = '{"n": 99}' WHERE sequencia = %s""",
        "DELETE FROM audit.evento WHERE sequencia = %s",
    ],
)
def test_adulteracao_e_detectada(conn: psycopg.Connection, adulteracao: str) -> None:
    for n in range(3):
        _evento(conn, n=n)
    ultima = conn.execute("SELECT max(sequencia) FROM audit.evento").fetchone()[0]
    conn.execute("SET LOCAL session_replication_role = replica")  # simula quem contorna os triggers
    conn.execute(adulteracao, (ultima - 1,))
    assert conn.execute("SELECT audit.verificar_cadeia()").fetchone()[0] in (ultima - 1, ultima)


def test_cadeia_integra_com_gravacoes_simultaneas(url_banco: str) -> None:
    def gravar() -> None:
        with psycopg.connect(url_banco, autocommit=True) as c:
            for n in range(10):
                _evento(c, n=n)

    tarefas = [threading.Thread(target=gravar) for _ in range(4)]
    for t in tarefas:
        t.start()
    for t in tarefas:
        t.join()
    with psycopg.connect(url_banco) as c:
        total, maior, quebra = c.execute(
            "SELECT count(*), max(sequencia), audit.verificar_cadeia() FROM audit.evento"
        ).fetchone()
    assert total == maior == 40
    assert quebra is None
