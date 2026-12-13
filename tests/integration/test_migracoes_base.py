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

import psycopg
import pytest
import yaml
from psycopg import errors, sql
from psycopg.types.json import Jsonb

from seplag_ia.dominio.estados import TRANSICOES_RELATORIO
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


def test_descricao_campos_e_mensagens_so_existem_cifrados(conn: psycopg.Connection) -> None:
    colunas = dict(
        conn.execute(
            "SELECT table_name || '.' || column_name, data_type FROM information_schema.columns"
            " WHERE table_schema = 'app' AND table_name IN ('solicitacao', 'mensagem')"
        ).fetchall()
    )
    for coluna in ("solicitacao.descricao", "solicitacao.campos", "mensagem.conteudo"):
        assert colunas[f"{coluna}_cifrado"] == "bytea"
    assert not {"solicitacao.descricao", "mensagem.conteudo"} & set(colunas)
    with pytest.raises(errors.CheckViolation):
        _solicitacao(conn, descricao_cifrado=b"")


# ---------------------------------------------------------------- relatório gerencial


def _relatorio(c: psycopg.Connection, situacao: str = "aguardando_revisao") -> uuid.UUID:
    return c.execute(
        "INSERT INTO app.relatorio_gerencial (situacao, periodo_inicio, periodo_fim, criado_por)"
        " VALUES (%s, '2026-11-01', '2026-11-30', %s) RETURNING id",
        (situacao, _usuario(c)),
    ).fetchone()[0]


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
    execucao = conn.execute(
        "INSERT INTO audit.execucao_agente (alvo) VALUES ('mensagem') RETURNING custo_usd"
    )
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
    for catalogo in ("papel", "papel_permissao", "transicao_permitida", "transicao_relatorio_permitida"):
        assert direitos[f"app.{catalogo}"] == {"SELECT"}
    tabelas = {
        r[0] for r in conn.execute("SELECT 'app.' || tablename FROM pg_tables WHERE schemaname = 'app'")
    }
    assert tabelas <= set(direitos)  # tabela nova sem GRANT quebraria a API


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
