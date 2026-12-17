"""Testes das migrações base do Squad Dados (#11, #81) num banco descartável.

Cada teste roda numa transação desfeita ao final, exceto os de concorrência.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import sys
import threading
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import get_args

import psycopg
import pytest
import yaml
from psycopg import errors, sql
from psycopg.types.json import Jsonb

from seplag_ia.dominio.autenticacao import Finalidade
from seplag_ia.dominio.estados import SITUACOES_FINAIS_SOLICITACAO, TRANSICOES_RELATORIO
from seplag_ia.dominio.permissoes import PERMISSOES_FORA_DE_PAPEL

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
SCHEMAS = {"app", "rag", "bronze", "silver", "gold", "audit", "quarentena", "qualidade"}
CIFRADO = b"bytes ficticios no lugar do texto cifrado"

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
        "descricao_cifrado": CIFRADO,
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


def _evento(c: psycopg.Connection, horario_canonico: str | None = None, **trocas: object) -> None:
    """Grava o próximo evento como o domínio fará: trava, lê o último, calcula o hash e insere.

    ``trocas`` altera colunas depois do cálculo, para simular eventos inconsistentes.
    ``horario_canonico`` é o horário só no JSON canônico.
    """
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
        "dados": {"para": "em_correcao", "motivo": "correção", "automatica": True},
        "correlation_id": None,
        "ocorrido_em": "2026-12-12T22:00:00.123456+00:00",
    }
    no_hash = conteudo | ({"ocorrido_em": horario_canonico} if horario_canonico else {})
    canonico = json.dumps(no_hash, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    linha = {
        **conteudo,
        "dados": Jsonb(conteudo["dados"]),
        "canonico": canonico,
        "hash_anterior": anterior,
        "hash": hashlib.sha256((anterior + canonico).encode()).hexdigest(),
        **trocas,
    }
    c.execute(
        sql.SQL("INSERT INTO audit.evento ({}) VALUES ({})").format(
            sql.SQL(", ").join(map(sql.Identifier, linha)), sql.SQL(", ").join(sql.Placeholder() * len(linha))
        ),
        list(linha.values()),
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
        ("situacao_relatorio", "SituacaoRelatorio"),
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
    [
        ("ck_anexo_tipo", "TipoArquivo"),
        ("ck_notificacao_tipo", "TipoNotificacao"),
        ("ck_preferencia_notificacao_tipo", "TipoNotificacao"),
        ("ck_convite_situacao", "SituacaoConvite"),
    ],
)
def test_listas_iguais_ao_contrato(
    conn: psycopg.Connection, openapi: dict, restricao: str, schema: str
) -> None:
    definicao = conn.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s", (restricao,)
    ).fetchone()[0]
    assert set(re.findall(r"'([^']+)'", definicao)) == set(openapi[schema]["enum"])


def _valores_aceitos(c: psycopg.Connection, tabela: str, coluna: str) -> set[str]:
    """Valores do ``CHECK (coluna IN (...))`` da tabela."""
    definicoes = [
        r[0]
        for r in c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint"
            " WHERE contype = 'c' AND conrelid = %s::regclass",
            (tabela,),
        )
    ]
    (definicao,) = [d for d in definicoes if d.startswith(f"CHECK (({coluna} = ANY")]
    return set(re.findall(r"'([^']+)'", definicao))


def test_execucoes_do_agente_aceitam_os_valores_do_contrato(conn: psycopg.Connection, openapi: dict) -> None:
    chamadas = openapi["ExecucaoAgenteDetalhe"]["allOf"][1]["properties"]["chamadas_ferramenta"]
    ferramenta = set(chamadas["items"]["properties"]["status"]["enum"])
    execucao = "audit.execucao_agente"
    assert _valores_aceitos(conn, execucao, "status") == set(openapi["StatusExecucaoAgente"]["enum"])
    assert _valores_aceitos(conn, execucao, "alvo") == set(openapi["TipoExecucaoAgente"]["enum"])
    assert _valores_aceitos(conn, "audit.chamada_ferramenta", "status") == ferramenta
    assert _valores_aceitos(conn, "audit.chamada_llm", "status") == ferramenta  # o contrato não lista


def test_codigo_por_email_aceita_as_finalidades_do_dominio(conn: psycopg.Connection) -> None:
    # A troca de e-mail está no contrato 1.3.0 (auth_reenviar_codigo), mas ainda não no domínio (#39).
    assert _valores_aceitos(conn, "app.otp", "finalidade") == {*get_args(Finalidade), "troca_email"}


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


@pytest.mark.parametrize(
    "coluna",
    [
        "solicitacao.descricao",
        "solicitacao.campos",
        "mensagem.conteudo",
        "conversa.titulo",
        "conversa.resumo",
        "feedback.comentario",
        "pedido_complementacao.mensagem",
        "pedido_complementacao.resposta",
    ],
)
def test_texto_livre_so_existe_cifrado(conn: psycopg.Connection, coluna: str) -> None:
    tipos = dict(
        conn.execute(
            "SELECT table_name || '.' || column_name, data_type FROM information_schema.columns"
            " WHERE table_schema = 'app'"
        ).fetchall()
    )
    assert tipos[f"{coluna}_cifrado"] == "bytea"
    # solicitacao.campos também existe em claro, só com valor controlado.
    assert coluna not in tipos or coluna == "solicitacao.campos"


def test_descricao_cifrada_vazia_e_recusada(conn: psycopg.Connection) -> None:
    with pytest.raises(errors.CheckViolation):
        _solicitacao(conn, descricao_cifrado=b"")


def test_pedidos_de_complementacao_ficam_todos_registrados(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    id_, _ = _solicitacao(conn)
    pedir = (
        "INSERT INTO app.pedido_complementacao (solicitacao_id, pendencias, mensagem_cifrado, ator_id)"
        " VALUES (%s, %s, %s, %s) RETURNING id"
    )
    pendencias = Jsonb([{"codigo": "DOC_AUSENTE"}])
    primeiro = conn.execute(pedir, (id_, pendencias, CIFRADO, _usuario(conn))).fetchone()[0]
    conn.execute(pedir, (id_, pendencias, None, None))  # pedido do sistema
    responder = "UPDATE app.pedido_complementacao SET resposta_cifrado = %s, respondido_em = {} WHERE id = %s"
    with pytest.raises(errors.CheckViolation), conn.transaction():
        conn.execute(responder.format("NULL"), (CIFRADO, primeiro))
    conn.execute(responder.format("now()"), (CIFRADO, primeiro))
    for comando in (
        "UPDATE app.pedido_complementacao SET ator_id = NULL WHERE id = %s",
        "DELETE FROM app.pedido_complementacao WHERE id = %s",
    ):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(comando, (primeiro,))


def test_reabertura_aponta_para_a_solicitacao_de_origem(conn: psycopg.Connection) -> None:
    usuario = _usuario(conn)
    origem, _ = _solicitacao(conn, usuario)
    reabertas = [_solicitacao(conn, usuario, protocolo_origem=origem)[0] for _ in range(2)]
    assert len(set(reabertas)) == 2  # a mesma origem pode ser reaberta mais de uma vez
    with pytest.raises(errors.ForeignKeyViolation):
        _solicitacao(conn, usuario, protocolo_origem=uuid.uuid4())


# ---------------------------------------------------------------- relatório gerencial


VERSAO_DO_RELATORIO = (
    "INSERT INTO app.relatorio_versao (relatorio_id, versao, origem, texto_markdown, snapshot, versao_dados)"
    " VALUES (%s, %s, 'ia', 'texto', '{}', 'h')"
)


def _relatorio(c: psycopg.Connection, situacao: str = "aguardando_revisao") -> uuid.UUID:
    id_ = c.execute(
        "INSERT INTO app.relatorio_gerencial (situacao, periodo_inicio, periodo_fim, criado_por)"
        " VALUES (%s, '2026-11-01', '2026-11-30', %s) RETURNING id",
        (situacao, _usuario(c)),
    ).fetchone()[0]
    c.execute(VERSAO_DO_RELATORIO, (id_, 1))
    return id_


def test_relatorio_segue_as_transicoes_do_dominio(conn: psycopg.Connection, openapi: dict) -> None:
    """A tabela é igual à do domínio, e o trigger decide por ela em todos os pares."""
    esperadas = {(t.de.value, t.para.value) for t in TRANSICOES_RELATORIO}
    no_banco = set(conn.execute("SELECT de, para FROM app.transicao_relatorio_permitida").fetchall())
    assert len(no_banco) == 6
    assert no_banco == esperadas

    id_ = _relatorio(conn)
    situacoes = openapi["SituacaoRelatorio"]["enum"]
    aceitas = set()
    for de in situacoes:
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute("UPDATE app.relatorio_gerencial SET situacao = %s WHERE id = %s", (de, id_))
        conn.execute("SET LOCAL session_replication_role = origin")
        for para in situacoes:
            if para == de:  # repetir a situação é um UPDATE comum, sem transição a conferir
                continue
            try:
                with conn.transaction(force_rollback=True):
                    conn.execute(
                        "UPDATE app.relatorio_gerencial SET situacao = %s WHERE id = %s", (para, id_)
                    )
                    aceitas.add((de, para))
            except errors.CheckViolation as erro:
                assert "transição não permitida" in str(erro)
    assert aceitas == {(de, para) for de, para in esperadas if de != para}


def test_relatorio_comeca_aguardando_revisao_e_tem_versao(conn: psycopg.Connection) -> None:
    id_ = _relatorio(conn)
    comando = "UPDATE app.relatorio_gerencial SET versao = versao + 1 WHERE id = %s AND versao = 1"
    assert [conn.execute(comando, (id_,)).rowcount for _ in range(2)] == [1, 0]
    with pytest.raises(errors.CheckViolation, match="aguardando_revisao"):
        _relatorio(conn, "aprovado")


def test_relatorio_so_muda_de_conteudo_com_nova_revisao(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    id_ = _relatorio(conn)
    mudancas = (
        "versao_atual = versao_atual + 1",
        'filtros = \'{"servicos": ["SEP07"]}\'',
        "periodo_inicio = '2026-10-01'",
        "periodo_fim = '2026-12-01'",
    )
    mudar = "UPDATE app.relatorio_gerencial SET {} WHERE id = %s"
    for n, mudanca in enumerate(mudancas, start=2):  # autopar: edição durante a revisão
        conn.execute(VERSAO_DO_RELATORIO, (id_, n))
        with pytest.raises(errors.CheckViolation, match="nova revisão"), conn.transaction():
            conn.execute(mudar.format(f"situacao = 'aprovado', {mudanca}"), (id_,))
        with conn.transaction(force_rollback=True):
            assert conn.execute(mudar.format(mudanca), (id_,)).rowcount == 1

    conn.execute(mudar.format("situacao = 'em_correcao'"), (id_,))
    for mudanca in mudancas:
        with pytest.raises(errors.CheckViolation, match="nova revisão"), conn.transaction():
            conn.execute(mudar.format(mudanca), (id_,))
    conn.execute(mudar.format("situacao = 'aguardando_revisao', versao_atual = versao_atual + 1"), (id_,))

    conn.execute(mudar.format("situacao = 'aprovado'"), (id_,))
    for mudanca in (*mudancas, f"situacao = 'aguardando_revisao', {mudancas[0]}"):
        with pytest.raises(errors.CheckViolation), conn.transaction():
            conn.execute(mudar.format(mudanca), (id_,))
    with pytest.raises(errors.CheckViolation, match="aprovado não aceita"):
        conn.execute(VERSAO_DO_RELATORIO, (id_, 99))


def test_relatorio_sem_texto_nao_e_aprovado(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    id_ = _relatorio(conn)
    conn.execute("UPDATE app.relatorio_gerencial SET versao_atual = 99 WHERE id = %s", (id_,))
    with pytest.raises(errors.CheckViolation, match="sem o texto da versão 99"):
        conn.execute("UPDATE app.relatorio_gerencial SET situacao = 'aprovado' WHERE id = %s", (id_,))


def test_aprovacao_espera_a_versao_que_esta_sendo_gravada(url_banco: str) -> None:
    with psycopg.connect(url_banco) as editor, psycopg.connect(url_banco) as gestor:
        id_ = _relatorio(editor)
        editor.commit()
        editor.execute(VERSAO_DO_RELATORIO, (id_, 2))
        gestor.execute("SET LOCAL lock_timeout = '200ms'")
        with pytest.raises(errors.LockNotAvailable):
            gestor.execute("UPDATE app.relatorio_gerencial SET situacao = 'aprovado' WHERE id = %s", (id_,))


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


def test_catalogo_de_permissoes_igual_ao_contrato(conn: psycopg.Connection) -> None:
    """``publico`` e ``cron`` ficam de fora: nenhum perfil os recebe."""
    definicao = conn.execute(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'ck_papel_permissao_catalogo'"
    ).fetchone()[0]
    contrato = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
    catalogo = set(contrato["x-catalogo-permissoes"]) - {p.value for p in PERMISSOES_FORA_DE_PAPEL}
    assert set(re.findall(r"'([^']+)'", definicao)) == catalogo
    with pytest.raises(errors.CheckViolation):
        conn.execute("INSERT INTO app.papel_permissao VALUES ('solicitante', 'minuta:apagar')")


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
        "UPDATE app.usuario SET status = 'ativo', email_hmac = 'h', email_cifrado = 'c', senha_hash = 's' "
        "WHERE id = %s",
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


def _arquivo(c: psycopg.Connection, conteudo: bytes, origem: str) -> uuid.UUID:
    return c.execute(
        "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado)"
        " VALUES (%s, 'text/csv', %s, %s, %s) RETURNING id",
        (hashlib.sha256(conteudo).hexdigest(), len(conteudo), conteudo, origem),
    ).fetchone()[0]


def test_aplicacao_apaga_o_anexo_mas_nao_o_mesmo_arquivo_do_acervo(conn: psycopg.Connection) -> None:
    conteudo = b"o mesmo arquivo, nas duas origens"
    acervo = _arquivo(conn, conteudo, "acervo")
    conn.execute("SET LOCAL ROLE seplag_app")
    anexo = _arquivo(conn, conteudo, "anexo")
    with pytest.raises(errors.UniqueViolation), conn.transaction():
        _arquivo(conn, conteudo, "anexo")  # RN05: repetido na mesma origem
    apagar = "DELETE FROM bronze.arquivo WHERE id = %s"
    assert conn.execute(apagar, (anexo,)).rowcount == 1
    with pytest.raises(errors.InsufficientPrivilege, match=r"não permitida em bronze\.arquivo"):
        conn.execute(apagar, (acervo,))


def test_historico_so_permite_anonimizar_o_motivo(conn: psycopg.Connection) -> None:
    id_, _ = _solicitacao(conn)
    conn.execute(
        "INSERT INTO app.historico_situacao (solicitacao_id, para, ator_papel, motivo) "
        "VALUES (%s, 'recebida', 'solicitante', 'texto')",
        (id_,),
    )
    conn.execute("UPDATE app.historico_situacao SET motivo = '[removido]' WHERE solicitacao_id = %s", (id_,))
    for comando in (
        "UPDATE app.historico_situacao SET ocorrido_em = now() WHERE solicitacao_id = %s",
        "DELETE FROM app.historico_situacao WHERE solicitacao_id = %s",
    ):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(comando, (id_,))


def test_aviso_repetido_so_e_barrado_para_o_mesmo_usuario(conn: psycopg.Connection) -> None:
    comando = (
        "INSERT INTO app.notificacao (usuario_id, tipo, titulo, chave_unica) "
        "VALUES (%s, 'minuta_sla_d2', 'Prazo', 'minuta_sla_d2:SEPLAG-2026-000001:2026-12-12')"
    )
    revisor, gestor = _usuario(conn), _usuario(conn)
    conn.execute(comando, (revisor,))
    conn.execute(comando, (gestor,))
    with pytest.raises(errors.UniqueViolation):
        conn.execute(comando, (revisor,))


def test_mensagens_da_mesma_transacao_mantem_a_ordem(conn: psycopg.Connection) -> None:
    conversa = conn.execute(
        "INSERT INTO app.conversa (usuario_id) VALUES (%s) RETURNING id", (_usuario(conn),)
    ).fetchone()[0]
    textos = [f"mensagem {n}" for n in range(5)]
    for texto in textos:
        conn.execute(
            "INSERT INTO app.mensagem (conversa_id, papel, conteudo_cifrado) VALUES (%s, 'usuario', %s)",
            (conversa, texto.encode()),
        )
    consulta = "SELECT conteudo_cifrado FROM app.mensagem WHERE conversa_id = %s ORDER BY ordem"
    assert [r[0].decode() for r in conn.execute(consulta, (conversa,))] == textos


def test_refresh_e_codigo_so_podem_ser_consumidos_uma_vez(conn: psycopg.Connection) -> None:
    usuario = _usuario(conn)
    sessao = conn.execute(
        "INSERT INTO app.sessao (usuario_id) VALUES (%s) RETURNING id", (usuario,)
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO app.refresh_token (hash, sessao_id, expira_em) "
        "VALUES ('h', %s, now() + interval '7 days')",
        (sessao,),
    )
    conn.execute(
        "INSERT INTO app.otp (usuario_id, finalidade, codigo_hmac, expira_em) "
        "VALUES (%s, 'recuperacao_senha', 'h', now() + interval '10 minutes')",
        (usuario,),
    )
    for comando in (
        "UPDATE app.refresh_token SET usado_em = now() WHERE hash = 'h' AND usado_em IS NULL",
        "UPDATE app.otp SET usado_em = now() WHERE codigo_hmac = 'h' AND usado_em IS NULL",
    ):
        assert [conn.execute(comando).rowcount for _ in range(2)] == [1, 0]


def test_desafio_ficticio_nao_tem_destinatario(conn: psycopg.Connection) -> None:
    """O fictício se comporta como o real (#143); sem destinatário, só se for declarado fictício."""
    usuario = _usuario(conn)
    conn.execute("SET LOCAL ROLE seplag_app")
    inserir = (
        "INSERT INTO app.otp (usuario_id, ficticio, finalidade, codigo_hmac, expira_em) "
        "VALUES (%s, %s, 'confirmar_email', repeat('a', 64), now() + interval '10 minutes') RETURNING id"
    )
    ficticio = conn.execute(inserir, (None, True)).fetchone()[0]
    tentativa = "UPDATE app.otp SET tentativas = tentativas + 1 WHERE id = %s RETURNING tentativas"
    assert conn.execute(tentativa, (ficticio,)).fetchone() == (1,)
    for valores in ((None, False), (usuario, True)):
        with pytest.raises(errors.CheckViolation, match="ck_otp_ficticio"), conn.transaction():
            conn.execute(inserir, valores)


# ---------------------------------------------------------------- processamento automático (#148)

PEGAR = (
    "UPDATE app.solicitacao SET processando_ate = now() + interval '5 minutes', processando_execucao_id = %s"
    " WHERE id = %s AND (processando_ate IS NULL OR processando_ate < now())"
)
ETAPA = (
    "INSERT INTO app.processamento_etapa"
    " (solicitacao_id, rodada, etapa, item, chave_entrada, status, saida_cifrado, erro_codigo, execucao_id)"
    " VALUES (%s, 1, %s, %s, repeat('a', 64), %s, %s, %s, gen_random_uuid())"
)
SAIDAS = "SELECT count(*), count(saida_cifrado) FROM app.processamento_etapa WHERE solicitacao_id = %s"


def test_so_uma_execucao_pega_a_solicitacao(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    id_, _ = _solicitacao(conn)
    primeira, segunda = uuid.uuid4(), uuid.uuid4()
    soltar = (
        "UPDATE app.solicitacao SET processando_ate = NULL WHERE id = %s AND processando_execucao_id = %s"
    )
    assert conn.execute(PEGAR, (primeira, id_)).rowcount == 1
    assert conn.execute(PEGAR, (segunda, id_)).rowcount == 0
    assert conn.execute(soltar, (id_, segunda)).rowcount == 0  # só quem pegou libera
    assert conn.execute(soltar, (id_, primeira)).rowcount == 1
    assert conn.execute(PEGAR, (segunda, id_)).rowcount == 1
    conn.execute(
        "UPDATE app.solicitacao SET processando_ate = now() - interval '1 second' WHERE id = %s", (id_,)
    )
    assert conn.execute(PEGAR, (primeira, id_)).rowcount == 1  # prazo vencido: a execução anterior morreu


def test_etapa_guarda_um_resultado_por_item(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    id_, _ = _solicitacao(conn)
    anexos = [str(uuid.uuid4()) for _ in range(2)]
    for anexo in anexos:
        conn.execute(ETAPA, (id_, "extrair", anexo, "concluida", CIFRADO, None))
    conn.execute(ETAPA, (id_, "minuta", "-", "erro", None, "TEMPO_ESGOTADO"))
    assert conn.execute(SAIDAS, (id_,)).fetchone() == (3, 2)
    with pytest.raises(errors.UniqueViolation), conn.transaction():
        conn.execute(ETAPA, (id_, "extrair", anexos[0], "concluida", CIFRADO, None))
    for item, status, saida, erro in (
        ("-", "erro", None, "falhou para o CPF 000"),  # mensagem no lugar do código
        ("-", "erro", None, None),
        ("-", "erro", CIFRADO, "FALHA_EXTERNA"),
        ("-", "concluida", None, "FALHA_EXTERNA"),
        ("laudo do joao.pdf", "concluida", None, None),
    ):
        with pytest.raises(errors.CheckViolation), conn.transaction():
            conn.execute(ETAPA, (id_, "montar", item, status, saida, erro))


def test_saidas_somem_quando_a_solicitacao_termina(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    id_, _ = _solicitacao(conn)
    conn.execute(ETAPA, (id_, "extrair", "-", "concluida", CIFRADO, None))
    conn.execute("UPDATE app.solicitacao SET situacao = 'em_processamento' WHERE id = %s", (id_,))
    assert conn.execute(SAIDAS, (id_,)).fetchone() == (1, 1)
    conn.execute("RESET ROLE")
    # Vai direto à situação final, sem passar pelo caminho inteiro.
    conn.execute("ALTER TABLE app.solicitacao DISABLE TRIGGER tg_validar_alteracao")
    conn.execute("SET LOCAL ROLE seplag_app")
    for n, final in enumerate(sorted(SITUACOES_FINAIS_SOLICITACAO)):
        conn.execute("UPDATE app.solicitacao SET situacao = 'em_processamento' WHERE id = %s", (id_,))
        conn.execute(ETAPA, (id_, f"etapa_{'abc'[n]}", "-", "concluida", CIFRADO, None))
        conn.execute("UPDATE app.solicitacao SET situacao = %s WHERE id = %s", (final.value, id_))
        assert conn.execute(SAIDAS, (id_,)).fetchone() == (n + 2, 0)
    conn.execute(ETAPA, (id_, "atrasada", "-", "concluida", CIFRADO, None))
    assert conn.execute(SAIDAS, (id_,)).fetchone()[1] == 0


def test_saida_espera_o_encerramento_em_andamento(url_banco: str) -> None:
    """Sem a espera, a saída entraria logo depois da limpeza e ficaria guardada."""
    with psycopg.connect(url_banco) as preparo:
        id_, _ = _solicitacao(preparo)
    with psycopg.connect(url_banco) as encerra, psycopg.connect(url_banco) as workflow:
        encerra.execute("UPDATE app.solicitacao SET situacao = 'cancelada' WHERE id = %s", (id_,))
        workflow.execute("SET LOCAL lock_timeout = '200ms'")
        with pytest.raises(errors.LockNotAvailable):
            workflow.execute(ETAPA, (id_, "extrair", "-", "concluida", CIFRADO, None))


# ---------------------------------------------------------------- auditoria


@pytest.mark.parametrize(
    "comando",
    ["UPDATE audit.evento SET tipo = 'x'", "DELETE FROM audit.evento", "TRUNCATE audit.evento"],
)
def test_auditoria_so_aceita_insercao(conn: psycopg.Connection, comando: str) -> None:
    _evento(conn)
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute(comando)


def test_chamada_llm_com_custo_desconhecido_fica_nula(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    linha = conn.execute(
        "INSERT INTO audit.chamada_llm (operacao, modelo, prompt_versao, status, erro)"
        " VALUES ('transmitir', 'modelo-teste', 'minuta_individual@1.0.0', 'erro', 'RateLimitError')"
        " RETURNING custo_usd, tokens_entrada, tokens_saida, custo_conferido, tentativas"
    ).fetchone()
    assert linha == (None, None, None, False, 1)
    execucao = conn.execute("INSERT INTO audit.execucao_agente (alvo) VALUES ('chat') RETURNING custo_usd")
    assert execucao.fetchone() == (None,)


@pytest.mark.parametrize(
    ("coluna", "valor"),
    [
        ("operacao", "outra"),
        ("prompt_versao", "minuta_individual"),
        ("erro", "Rate limit: chave da pessoa fulana"),  # mensagem do SDK pode ter dado pessoal
        ("erro", "RateLimitError"),  # erro com status 'ok'
    ],
)
def test_chamada_llm_recusa_valor_fora_do_combinado(
    conn: psycopg.Connection, coluna: str, valor: str
) -> None:
    dados = {"operacao": "completar", "modelo": "modelo-teste", coluna: valor}
    comando = sql.SQL("INSERT INTO audit.chamada_llm ({}) VALUES ({})").format(
        sql.SQL(", ").join(map(sql.Identifier, dados)), sql.SQL(", ").join(sql.Placeholder() * len(dados))
    )
    with pytest.raises(errors.CheckViolation):
        conn.execute(comando, list(dados.values()))


@pytest.mark.parametrize("erro", ["O CPF 999.444.777-70 de Fulana é inválido", "Erro", "", "x" * 61])
def test_erro_da_execucao_so_aceita_codigo(conn: psycopg.Connection, openapi: dict, erro: str) -> None:
    comando = "INSERT INTO audit.execucao_agente (alvo, status, erro) VALUES ('chat', 'erro', %s)"
    conn.execute(comando, ("timeout.ferramenta",))
    definicao = conn.execute(
        "SELECT string_agg(pg_get_constraintdef(oid), ' ') FROM pg_constraint"
        " WHERE conrelid = 'audit.execucao_agente'::regclass"
    ).fetchone()[0]
    assert openapi["ExecucaoAgente"]["properties"]["erro"]["pattern"] in definicao
    with pytest.raises(errors.CheckViolation):
        conn.execute(comando, (erro,))


def test_papel_da_aplicacao_so_insere_e_le_a_auditoria(conn: psycopg.Connection) -> None:
    """A recusa vem da falta de direito, não do trigger: o papel também não consegue desligá-lo."""
    conn.execute("SET LOCAL ROLE seplag_app")
    _evento(conn)
    assert conn.execute("SELECT count(*), audit.verificar_cadeia() FROM audit.evento").fetchone()[1] is None
    for comando in (
        "UPDATE audit.evento SET tipo = 'x'",
        "DELETE FROM audit.evento",
        "TRUNCATE audit.evento",
        "ALTER TABLE audit.evento DISABLE TRIGGER ALL",
        "SET LOCAL session_replication_role = replica",
    ):
        with pytest.raises(errors.InsufficientPrivilege) as erro, conn.transaction():
            conn.execute(comando)
        assert "não permitida em" not in str(erro.value), comando  # seria a mensagem do trigger


def test_direitos_do_papel_da_aplicacao(conn: psycopg.Connection) -> None:
    login, dono = conn.execute(
        "SELECT rolcanlogin, (SELECT count(*) FROM pg_class c WHERE c.relowner = r.oid)"
        " FROM pg_roles r WHERE rolname = 'seplag_app'"
    ).fetchone()
    assert (login, dono) == (False, 0)
    direitos: dict[str, set[str]] = {}
    for tabela, direito in conn.execute(
        "SELECT table_schema || '.' || table_name, privilege_type FROM information_schema.role_table_grants"
        " WHERE grantee = 'seplag_app'"
    ):
        direitos.setdefault(tabela, set()).add(direito)
    assert direitos["audit.evento"] == direitos["app.revisao"] == {"SELECT", "INSERT"}
    assert direitos["bronze.arquivo"] == {"SELECT", "INSERT", "DELETE"}
    so_leitura = (
        "papel",
        "papel_permissao",
        "transicao_permitida",
        "transicao_relatorio_permitida",
        "protocolo_sequencia",
    )
    for catalogo in so_leitura:
        assert direitos[f"app.{catalogo}"] == {"SELECT"}
    tabelas = {
        r[0] for r in conn.execute("SELECT 'app.' || tablename FROM pg_tables WHERE schemaname = 'app'")
    }
    assert tabelas <= set(direitos)  # tabela nova sem GRANT quebraria a API


def test_colunas_que_a_aplicacao_pode_alterar(conn: psycopg.Connection) -> None:
    """Nas tabelas sem UPDATE inteiro, a lista é fechada: coluna nova exige decisão."""
    colunas: dict[str, set[str]] = {}
    for tabela, coluna in conn.execute(
        "SELECT c.table_schema || '.' || c.table_name, c.column_name"
        " FROM information_schema.column_privileges c"
        " WHERE c.grantee = 'seplag_app' AND c.privilege_type = 'UPDATE' AND NOT EXISTS ("
        "  SELECT 1 FROM information_schema.role_table_grants t WHERE t.grantee = c.grantee"
        "  AND t.privilege_type = 'UPDATE' AND (t.table_schema, t.table_name)"
        " = (c.table_schema, c.table_name))"
    ):
        colunas.setdefault(tabela, set()).add(coluna)
    assert {t: " ".join(sorted(c)) for t, c in colunas.items()} == {
        "app.anexo": "mensagem_id nome_arquivo situacao_extracao solicitacao_id",
        "app.citacao": "revogado",
        "app.consentimento": "revogado_em",
        "app.conversa": "arquivada atualizado_em fixada resumo_cifrado tags titulo_cifrado",
        "app.convite": "enviado_em expira_em situacao token_hash usuario_id",
        "app.dicionario_resposta": "publicado_em situacao",
        "app.historico_situacao": "motivo",
        "app.mensagem": "bloqueada_por_guardrail conteudo_cifrado oferta_solicitacao teve_evidencia",
        "app.otp": "codigo_hmac enviado_em expira_em reenvios tentativas usado_em",  # #151
        "app.pedido_complementacao": "mensagem_cifrado pendencias respondido_em resposta_cifrado",
        "app.preferencia_acessibilidade": "alto_contraste leitura_automatica resposta_completa tamanho_texto",
        "app.preferencia_notificacao": "enviar_email",
        "app.relato_acessibilidade": "codigo_suporte",  # só para apagar (tg_so_apaga_codigo)
        "app.relatorio_gerencial": "filtros periodo_fim periodo_inicio situacao versao versao_atual",
        "app.revisao": "justificativa",
        "app.solicitacao": "campos campos_cifrado conversa_id descricao_cifrado pendencias prazo prazo_sla"
        " processando_ate processando_execucao_id responsavel_id situacao versao",
        "app.processamento_etapa": "chave_entrada concluida_em erro_codigo execucao_id saida_cifrado status",
        "audit.chamada_ferramenta": "entrada saida",  # só para apagar (tg_so_apaga_texto)
        "audit.execucao_agente": "concluido_em custo_usd erro passos status",
        "rag.chunk": "ativo",
        "silver.documento": "autorizado autorizado_em autorizado_por versao_autorizada_id",
    }


def _dicionario(c: psycopg.Connection) -> uuid.UUID:
    """Versão aprovada e publicada, gravada com o papel da aplicação."""
    id_ = c.execute(
        "INSERT INTO app.dicionario_resposta (solicitacao_id, versao, conteudo, origem, situacao)"
        " VALUES (%s, 1, '{\"minuta\": \"aprovada\"}', 'ia', 'aguardando_revisao') RETURNING id",
        (_solicitacao(c)[0],),
    ).fetchone()[0]
    comando = "UPDATE app.dicionario_resposta SET situacao = 'aprovada', publicado_em = now() WHERE id = %s"
    assert c.execute(comando, (id_,)).rowcount == 1
    return id_


MUDANCAS_NA_RESPOSTA = [
    'conteudo = \'{"minuta": "trocada"}\'',
    "origem = 'edicao_humana', editado_por = (SELECT id FROM app.usuario LIMIT 1)",
    "editado_por = (SELECT id FROM app.usuario LIMIT 1)",
    "versao = 2",
    "criado_em = '2020-01-01'",
]


@pytest.mark.parametrize("mudanca", MUDANCAS_NA_RESPOSTA)
def test_resposta_aprovada_nao_muda_sem_nova_revisao(conn: psycopg.Connection, mudanca: str) -> None:
    """RN08 e RN10: nem a aplicação (falta direito) nem o dono do banco (trigger)."""
    conn.execute("SET LOCAL ROLE seplag_app")
    id_ = _dicionario(conn)
    comando = f"UPDATE app.dicionario_resposta SET {mudanca} WHERE id = %s"
    with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
        conn.execute(comando, (id_,))
    conn.execute("RESET ROLE")
    with pytest.raises(errors.CheckViolation, match="crie outra versão"):
        conn.execute(comando, (id_,))


def test_versao_da_resposta_so_e_aprovada_depois_da_revisao(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    solicitacao, _ = _solicitacao(conn)
    gravar = (
        "INSERT INTO app.dicionario_resposta"
        " (solicitacao_id, versao, conteudo, origem, situacao, publicado_em)"
        " VALUES (%s, %s, '{}', 'ia', %s, %s) RETURNING id"
    )
    for situacao, publicado in (("aprovada", None), ("respondida", None), ("aprovada", "2026-12-01")):
        with pytest.raises(errors.CheckViolation, match="não pode nascer"), conn.transaction():
            conn.execute(gravar, (solicitacao, 1, situacao, publicado))
    id_ = conn.execute(gravar, (solicitacao, 1, "aguardando_revisao", None)).fetchone()[0]
    mudar = "UPDATE app.dicionario_resposta SET {} WHERE id = %s"
    for situacao in ("reprovada", "em_correcao"):
        with conn.transaction(force_rollback=True):
            conn.execute(mudar.format(f"situacao = '{situacao}'"), (id_,))
            with pytest.raises(errors.CheckViolation, match="transição não permitida"):
                conn.execute(mudar.format("situacao = 'aprovada'"), (id_,))
    with pytest.raises(errors.CheckViolation, match="transição não permitida"), conn.transaction():
        conn.execute(mudar.format("situacao = 'respondida'"), (id_,))
    conn.execute(mudar.format("situacao = 'aprovada'"), (id_,))
    conn.execute(mudar.format("situacao = 'respondida', publicado_em = now()"), (id_,))
    for valor in ("NULL", "'2020-01-01'"):
        with pytest.raises(errors.CheckViolation, match="data de publicação"), conn.transaction():
            conn.execute(mudar.format(f"publicado_em = {valor}"), (id_,))


def test_aviso_so_guarda_o_codigo_do_erro_de_email(conn: psycopg.Connection) -> None:
    comando = (
        "INSERT INTO app.notificacao (usuario_id, tipo, titulo, email_erro) VALUES (%s, %s, 'Aviso', %s)"
    )
    usuario = _usuario(conn)
    conn.execute(comando, (usuario, "resposta_aprovada", "smtp.recusado"))
    with pytest.raises(errors.CheckViolation):
        conn.execute(comando, (usuario, "resposta_aprovada", "fulana@exemplo.invalid recusou"))


def test_anonimizacao_da_resposta_e_so_do_dono(conn: psycopg.Connection) -> None:
    comando = """UPDATE app.dicionario_resposta SET conteudo = '{"removido": true}' WHERE id = %s"""
    conn.execute("SET LOCAL ROLE seplag_app")
    id_ = _dicionario(conn)
    with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
        conn.execute(comando, (id_,))
    conn.execute("RESET ROLE")
    assert conn.execute(comando, (id_,)).rowcount == 1


@pytest.mark.parametrize(
    "mudanca",
    [
        "usuario_id = (SELECT id FROM app.usuario WHERE nome_exibicao = 'Outro')",
        "servico_codigo = 'SEP01'",
        "criado_em = '2020-01-01'",
        "idempotency_key = 'outra'",
        "protocolo_origem = (SELECT s.id FROM app.solicitacao s WHERE s.servico_codigo = 'SEP09')",
    ],
)
def test_identificacao_da_solicitacao_nao_muda(conn: psycopg.Connection, mudanca: str) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    conn.execute("INSERT INTO app.usuario (nome_exibicao) VALUES ('Outro')")
    _solicitacao(conn, servico_codigo="SEP09")
    id_, _ = _solicitacao(conn)
    comando = f"UPDATE app.solicitacao SET {mudanca} WHERE id = %s"
    with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
        conn.execute(comando, (id_,))
    conn.execute("RESET ROLE")
    with pytest.raises(errors.CheckViolation, match="não podem ser alterados"):
        conn.execute(comando, (id_,))


def test_aplicacao_nao_mexe_na_sequencia_de_protocolos(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    primeiro = _solicitacao(conn, criado_em="2050-06-01T12:00Z")[1]
    for comando in (
        "UPDATE app.protocolo_sequencia SET ultimo = 1",
        "INSERT INTO app.protocolo_sequencia VALUES (2051, 5)",
        "DELETE FROM app.protocolo_sequencia",
        "SELECT app.proximo_protocolo(2050)",
    ):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(comando)
    # Uma tabela temporária de mesmo nome não desvia a função, que roda com os direitos do dono.
    conn.execute("CREATE TEMP TABLE protocolo_sequencia (ano integer PRIMARY KEY, ultimo integer)")
    conn.execute("SET LOCAL search_path = pg_temp, app")
    segundo = _solicitacao(conn, criado_em="2050-06-01T12:00Z")[1]
    assert [primeiro, segundo] == ["SEPLAG-2050-000001", "SEPLAG-2050-000002"]
    publico = conn.execute(
        "SELECT count(*) FROM pg_proc p, aclexplode(p.proacl) a"
        " WHERE p.oid = 'app.proximo_protocolo(integer)'::regprocedure AND a.grantee = 0"
    )
    assert publico.fetchone() == (0,)


def test_mensagem_e_citacao_so_mudam_nas_colunas_previstas(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    conversa = conn.execute(
        "INSERT INTO app.conversa (usuario_id) VALUES (%s) RETURNING id", (_usuario(conn),)
    ).fetchone()[0]
    mensagem = conn.execute(
        "INSERT INTO app.mensagem (conversa_id, papel, conteudo_cifrado) VALUES (%s, 'assistente', %s)"
        " RETURNING id",
        (conversa, CIFRADO),
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO app.citacao (mensagem_id, indice, documento_id, titulo, url, trecho, data_acesso)"
        " VALUES (%s, 1, 'SEP07-DOC-001', 'Norma', 'https://exemplo.invalid', 'trecho', '2026-12-01')",
        (mensagem,),
    )
    conn.execute("UPDATE app.mensagem SET teve_evidencia = true WHERE id = %s", (mensagem,))
    conn.execute("UPDATE app.citacao SET revogado = true WHERE mensagem_id = %s", (mensagem,))
    for comando in (
        "UPDATE app.mensagem SET papel = 'usuario' WHERE id = %s",
        "UPDATE app.citacao SET trecho = 'outro' WHERE mensagem_id = %s",
        "UPDATE app.citacao SET url = 'https://outro.invalid' WHERE mensagem_id = %s",
    ):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(comando, (mensagem,))


def test_fluxo_da_solicitacao_com_o_papel_da_aplicacao(conn: psycopg.Connection) -> None:
    """Os direitos bastam para abrir a solicitação, com protocolo e histórico, e para anonimizar o motivo."""
    conn.execute("SET LOCAL ROLE seplag_app")
    id_, protocolo = _solicitacao(conn)
    assert protocolo.startswith("SEPLAG-")
    conn.execute("UPDATE app.solicitacao SET situacao = 'em_processamento' WHERE id = %s", (id_,))
    conn.execute(
        "INSERT INTO app.historico_situacao (solicitacao_id, para, ator_papel, motivo)"
        " VALUES (%s, 'recebida', 'solicitante', 'texto')",
        (id_,),
    )
    conn.execute("UPDATE app.historico_situacao SET motivo = '[removido]' WHERE solicitacao_id = %s", (id_,))
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute("DELETE FROM app.solicitacao WHERE id = %s", (id_,))


def test_exclusao_de_conversa_e_anexo_com_o_papel_da_aplicacao(conn: psycopg.Connection) -> None:
    """LGPD: apagar o anexo tem de permitir apagar o original, que pode ter dado pessoal."""
    conn.execute("SET LOCAL ROLE seplag_app")
    usuario, conteudo = _usuario(conn), b"anexo ficticio"
    conversa = conn.execute(
        "INSERT INTO app.conversa (usuario_id) VALUES (%s) RETURNING id", (usuario,)
    ).fetchone()[0]
    mensagem = conn.execute(
        "INSERT INTO app.mensagem (conversa_id, papel, conteudo_cifrado) VALUES (%s, 'usuario', %s)"
        " RETURNING id",
        (conversa, CIFRADO),
    ).fetchone()[0]
    arquivo = conn.execute(
        "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado)"
        " VALUES (%s, 'text/csv', %s, %s, 'anexo') RETURNING id",
        (hashlib.sha256(conteudo).hexdigest(), len(conteudo), conteudo),
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO app.anexo (usuario_id, mensagem_id, arquivo_id, nome_arquivo, tipo, tamanho_bytes)"
        " VALUES (%s, %s, %s, 'a.csv', 'text/csv', %s)",
        (usuario, mensagem, arquivo, len(conteudo)),
    )
    conn.execute("DELETE FROM app.conversa WHERE id = %s", (conversa,))
    assert conn.execute("SELECT count(*) FROM app.mensagem WHERE id = %s", (mensagem,)).fetchone() == (0,)
    with pytest.raises(errors.ForeignKeyViolation), conn.transaction():
        conn.execute("DELETE FROM bronze.arquivo WHERE id = %s", (arquivo,))  # ainda em uso
    conn.execute("DELETE FROM app.anexo WHERE arquivo_id = %s", (arquivo,))
    assert conn.execute("DELETE FROM bronze.arquivo WHERE id = %s", (arquivo,)).rowcount == 1


def test_aprovacao_do_relatorio_com_o_papel_da_aplicacao(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL ROLE seplag_app")
    id_ = _relatorio(conn)
    conn.execute(
        "INSERT INTO app.revisao (alvo_tipo, alvo_id, versao, decisao, revisor_id)"
        " VALUES ('relatorio_gerencial', %s, 1, 'aprovar', %s)",
        (id_, _usuario(conn)),
    )
    comando = "UPDATE app.relatorio_gerencial SET situacao = 'aprovado' WHERE id = %s"
    assert conn.execute(comando, (id_,)).rowcount == 1
    conn.execute("UPDATE app.revisao SET justificativa = '[removido]' WHERE alvo_id = %s", (id_,))
    with pytest.raises(errors.InsufficientPrivilege):
        conn.execute("UPDATE app.revisao SET decisao = 'reprovar' WHERE alvo_id = %s", (id_,))


@pytest.mark.parametrize("fuso", ["UTC", "America/Cuiaba", "Asia/Tokyo"])
def test_horario_sem_fuso_no_canonico_e_lido_em_utc(conn: psycopg.Connection, fuso: str) -> None:
    conn.execute(sql.SQL("SET LOCAL TimeZone = {}").format(sql.Literal(fuso)))
    _evento(conn, horario_canonico="2026-12-12T22:00:00.123456")
    conn.execute("SET LOCAL TimeZone = 'Pacific/Auckland'")
    assert conn.execute("SELECT audit.verificar_cadeia()").fetchone()[0] is None


def test_cadeia_de_hash_integra_em_qualquer_fuso(conn: psycopg.Connection) -> None:
    conn.execute("SET LOCAL TimeZone = 'America/Cuiaba'")
    for _ in range(3):
        _evento(conn)
    conn.execute("SET LOCAL TimeZone = 'Asia/Tokyo'")
    assert conn.execute("SELECT audit.verificar_cadeia()").fetchone()[0] is None
    cadeia = conn.execute("SELECT hash_anterior, hash FROM audit.evento ORDER BY sequencia").fetchall()
    assert [anterior for anterior, _ in cadeia[1:]] == [hash_ for _, hash_ in cadeia[:-1]]


@pytest.mark.parametrize(
    "adulteracao",
    [
        """UPDATE audit.evento SET dados = '{"n": 99}' WHERE sequencia = %s""",
        "UPDATE audit.evento SET ocorrido_em = now() WHERE sequencia = %s",
        "UPDATE audit.evento SET canonico = replace(canonico, 'sistema', 'revisor') WHERE sequencia = %s",
        "DELETE FROM audit.evento WHERE sequencia = %s",
    ],
)
def test_adulteracao_e_detectada(conn: psycopg.Connection, adulteracao: str) -> None:
    for _ in range(3):
        _evento(conn)
    ultima = conn.execute("SELECT max(sequencia) FROM audit.evento").fetchone()[0]
    conn.execute("SET LOCAL session_replication_role = replica")  # simula quem contorna os triggers
    conn.execute(adulteracao, (ultima - 1,))
    assert conn.execute("SELECT audit.verificar_cadeia()").fetchone()[0] in (ultima - 1, ultima)


@pytest.mark.parametrize(
    ("trocas", "mensagem"),
    [
        ({"sequencia": 999}, "não continua"),
        ({"hash_anterior": "f" * 64}, "não continua"),
        ({"hash": "f" * 64}, "não confere"),
        ({"tipo": "outro"}, "não confere"),
        ({"dados": Jsonb({})}, "não confere"),
        ({"ocorrido_em": "2020-01-01T00:00Z"}, "não confere"),
    ],
)
def test_evento_inconsistente_e_recusado(conn: psycopg.Connection, trocas: dict, mensagem: str) -> None:
    _evento(conn)
    with pytest.raises(errors.IntegrityConstraintViolation, match=mensagem):
        _evento(conn, **trocas)


def test_cadeia_integra_com_gravacoes_simultaneas(url_banco: str) -> None:
    def gravar() -> None:
        with psycopg.connect(url_banco, autocommit=True) as c:
            for _ in range(10):
                with c.transaction():
                    _evento(c)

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
