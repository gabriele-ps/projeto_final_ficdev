"""Índice da busca do acervo (#152), com dados fictícios e o papel da aplicação."""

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
from psycopg import errors, sql

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
DOC, DOC2 = "SEP07-DOC-901", "SEP03-DOC-902"
CHUNKER = "estrutural@1.0.0:800:0.15"
MODELO = "text-embedding-3-small"

_spec = importlib.util.spec_from_file_location("migrate_rag", RAIZ / "scripts" / "migrate.py")
migrate = importlib.util.module_from_spec(_spec)
sys.modules["migrate_rag"] = migrate
_spec.loader.exec_module(migrate)


@pytest.fixture(scope="module")
def url_banco() -> Iterator[str]:
    """Banco descartável com as migrações. No CI, banco inacessível é falha; local, é skip."""
    base = migrate.normalizar_url(os.environ.get("DATABASE_URL", ""))
    try:
        admin = psycopg.connect(base, autocommit=True, connect_timeout=5)
    except psycopg.Error as erro:
        motivo = f"Postgres inacessível: {type(erro).__name__}"
        if os.environ.get("CI"):
            pytest.fail(motivo)
        pytest.skip(motivo)
    nome = sql.Identifier(f"seplag_rag_{uuid.uuid4().hex[:10]}")
    with admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(nome))
        try:
            url = psycopg.conninfo.make_conninfo(base, dbname=nome.as_string().strip('"'))
            with psycopg.connect(url, autocommit=True) as c:
                assert migrate.executar(c, RAIZ / "db" / "migrations") == 0
            yield url
        finally:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(nome))


@pytest.fixture
def conn(url_banco: str) -> Iterator[psycopg.Connection]:
    """Dois documentos fictícios sem autorização. O teste roda como ``seplag_app`` e é desfeito no fim."""
    with psycopg.connect(url_banco) as c:
        execucao = c.execute(
            "INSERT INTO silver.execucao_pipeline (pipeline) VALUES ('teste') RETURNING id"
        ).fetchone()[0]
        for doc in (DOC, DOC2):
            c.execute(
                "INSERT INTO silver.documento (id, titulo, orgao, tipo, formato, url, data_acesso, situacao,"
                " servicos, finalidade, confiabilidade, id_execucao) VALUES (%s, 'Norma fictícia', 'Órgão"
                " fictício', 'lei', 'pdf', 'https://ficticio.example', '2026-12-14', 'vigente', %s, 'teste',"
                " 'oficial_primaria', %s)",
                (doc, [doc[:5]], execucao),
            )
            _versao(c, doc, 1)
        c.execute("SET LOCAL ROLE seplag_app")
        yield c
        c.rollback()


def _versao(c: psycopg.Connection, doc: str, numero: int) -> uuid.UUID:
    """Grava uma versão nova e a torna a ativa."""
    conteudo = f"{doc} {numero}".encode()
    arquivo = c.execute(
        "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado)"
        " VALUES (%s, 'application/pdf', %s, %s, 'acervo') RETURNING id",
        (hashlib.sha256(conteudo).hexdigest(), len(conteudo), conteudo),
    ).fetchone()[0]
    c.execute("UPDATE silver.documento_versao SET ativa = false WHERE documento_id = %s", (doc,))
    return c.execute(
        "INSERT INTO silver.documento_versao (documento_id, versao, arquivo_id, url_final, status_extracao,"
        " id_execucao) SELECT id, %s, %s, url, 'extraido', id_execucao FROM silver.documento WHERE id = %s"
        " RETURNING id",
        (numero, arquivo, doc),
    ).fetchone()[0]


def _versao_ativa(c: psycopg.Connection, doc: str) -> uuid.UUID:
    consulta = "SELECT id FROM silver.documento_versao WHERE documento_id = %s AND ativa"
    return c.execute(consulta, (doc,)).fetchone()[0]


def _autorizar(c: psycopg.Connection, doc: str) -> None:
    c.execute(
        "WITH u AS (INSERT INTO app.usuario (nome_exibicao) VALUES ('Curador Fictício') RETURNING id)"
        " UPDATE silver.documento SET autorizado = true, autorizado_por = u.id, autorizado_em = now(),"
        " versao_autorizada_id = %s FROM u WHERE silver.documento.id = %s",
        (_versao_ativa(c, doc), doc),
    )


def _vetor(eixo: int, desvio: float = 0.0) -> str:
    """Vetor na direção ``eixo``, com um desvio pequeno para o último eixo."""
    valores = [0.0] * 1536
    valores[eixo], valores[1535] = 1.0, desvio
    return str(valores)


def _chunk(
    c: psycopg.Connection,
    doc: str = DOC,
    ordem: int = 1,
    texto: str = "Prazo fictício de férias",
    vetor: str | None = None,
    **trocas: object,
) -> None:
    dados = {
        "chunk_id": f"{doc}-c{ordem:04d}",
        "documento_id": doc,
        "versao_id": trocas.get("versao_id") or _versao_ativa(c, doc),
        "ordem": ordem,
        "texto": texto,
        "tokens_estimados": 6,
        "sha256": hashlib.sha256(texto.encode()).hexdigest(),
        "sha256_documento": "a" * 64,
        "versao_chunker": CHUNKER,
        "modelo_embedding": MODELO,
        "embedding": vetor or _vetor(0),
        **trocas,
    }
    comando = sql.SQL("INSERT INTO rag.chunk ({}) VALUES ({})").format(
        sql.SQL(", ").join(map(sql.Identifier, dados)), sql.SQL(", ").join(sql.Placeholder() * len(dados))
    )
    c.execute(comando, list(dados.values()))


def _autorizados(c: psycopg.Connection) -> list[str]:
    consulta = "SELECT chunk_id FROM rag.chunk_ativo WHERE autorizado ORDER BY chunk_id"
    return [r[0] for r in c.execute(consulta)]


def test_reindexar_desativa_e_nao_duplica(conn: psycopg.Connection) -> None:
    _chunk(conn)
    with pytest.raises(errors.UniqueViolation), conn.transaction():
        _chunk(conn)
    conn.execute("UPDATE rag.chunk SET ativo = false WHERE documento_id = %s AND ativo", (DOC,))
    _chunk(conn, texto="Prazo fictício alterado")
    assert conn.execute("SELECT count(*) FROM rag.chunk").fetchone() == (2,)
    ativos = conn.execute("SELECT chunk_id, texto, titulo, servicos FROM rag.chunk_ativo").fetchall()
    assert ativos == [(f"{DOC}-c0001", "Prazo fictício alterado", "Norma fictícia", ["SEP07"])]


def test_so_entra_na_busca_o_que_o_curador_autorizou(conn: psycopg.Connection) -> None:
    _chunk(conn)
    _chunk(conn, DOC2)
    assert _autorizados(conn) == []
    _autorizar(conn, DOC)
    assert _autorizados(conn) == [f"{DOC}-c0001"]
    conn.execute("RESET ROLE")
    _versao(conn, DOC, 2)  # chegou versão nova, que o curador ainda não leu
    assert _autorizados(conn) == []
    _autorizar(conn, DOC)
    assert _autorizados(conn) == []  # o texto indexado é o da versão antiga
    conn.execute("UPDATE rag.chunk SET ativo = false WHERE documento_id = %s", (DOC,))
    _chunk(conn)
    assert _autorizados(conn) == [f"{DOC}-c0001"]


def test_arquivo_novo_com_o_mesmo_texto_pede_reindexacao(conn: psycopg.Connection) -> None:
    """PDF republicado sem mudar o texto: só o ``versao_id`` mostra que o índice ficou para trás."""
    _chunk(conn)
    conn.execute("RESET ROLE")
    nova = _versao(conn, DOC, 2)
    _autorizar(conn, DOC)
    conn.execute("SET LOCAL ROLE seplag_app")
    assert _autorizados(conn) == []
    assert conn.execute("SELECT versao_id = %s FROM rag.chunk_ativo", (nova,)).fetchone() == (False,)
    conn.execute("UPDATE rag.chunk SET ativo = false WHERE documento_id = %s AND ativo", (DOC,))
    _chunk(conn)  # mesmo texto e mesmo sha256_documento, com a versão nova
    assert _autorizados(conn) == [f"{DOC}-c0001"]


def test_todas_as_colunas_tem_descricao(conn: psycopg.Connection) -> None:
    """O dicionário de dados (#48) é gerado dos comentários do banco, também os das views."""
    consulta = (
        "SELECT attrelid::regclass::text, attname FROM pg_attribute JOIN pg_class ON pg_class.oid = attrelid"
        " WHERE relnamespace = 'rag'::regnamespace AND relkind IN ('r', 'v') AND attnum > 0"
        " AND NOT attisdropped AND col_description(attrelid, attnum) IS NULL"
    )
    assert conn.execute(consulta).fetchall() == []


def test_trecho_sem_versao_conferida_e_recusado(conn: psycopg.Connection) -> None:
    """Trecho da pesquisa que ninguém achou no arquivo não pode ser citado como texto oficial."""
    _chunk(conn)
    copiar = (
        "INSERT INTO rag.chunk (chunk_id, documento_id, versao_id, ordem, texto, tokens_estimados, sha256,"
        " sha256_documento, versao_chunker, modelo_embedding, embedding) SELECT documento_id || '-c0002',"
        " documento_id, NULL, 2, texto, 1, sha256, sha256_documento, versao_chunker, modelo_embedding,"
        " embedding FROM rag.chunk"
    )
    with pytest.raises(errors.NotNullViolation, match="versao_id"):
        conn.execute(copiar)


def test_revogado_aparece_marcado(conn: psycopg.Connection) -> None:
    _chunk(conn)
    consulta = "SELECT vigente, revogado FROM rag.chunk_ativo"
    assert conn.execute(consulta).fetchone() == (True, False)
    conn.execute("RESET ROLE")
    conn.execute("UPDATE silver.documento SET situacao = 'revogado' WHERE id = %s", (DOC,))
    assert conn.execute(consulta).fetchone() == (False, True)


@pytest.mark.parametrize("pergunta", ["ferias", "FÉRIAS", "remuneração das férias", "servidora"])
def test_busca_por_texto_ignora_acento_e_flexao(conn: psycopg.Connection, pergunta: str) -> None:
    _chunk(conn, texto="A remuneração de férias do servidor é fictícia.")
    _chunk(conn, ordem=2, texto="Outro assunto inventado.")
    consulta = (
        "SELECT chunk_id FROM rag.chunk_ativo"
        " WHERE tsv @@ websearch_to_tsquery('portuguese', public.unaccent(%s))"
    )
    assert conn.execute(consulta, (pergunta,)).fetchall() == [(f"{DOC}-c0001",)]


def test_busca_por_vetor_usa_o_indice_e_nao_perde_resultado_com_filtro(conn: psycopg.Connection) -> None:
    """300 trechos mais próximos são de outro serviço. Sem a busca iterativa, o filtro esvaziaria a lista."""
    for ordem in range(1, 301):
        _chunk(conn, DOC2, ordem, texto=f"Trecho {ordem}", vetor=_vetor(0, ordem / 10_000))
    for ordem in range(1, 4):
        _chunk(conn, DOC, ordem, vetor=_vetor(0, 1 + ordem))
    _autorizar(conn, DOC)
    _autorizar(conn, DOC2)
    conn.execute("SET LOCAL enable_seqscan = off")
    conn.execute("SET LOCAL enable_sort = off")
    conn.execute("SET LOCAL hnsw.iterative_scan = strict_order")
    consulta = (
        "SELECT chunk_id FROM rag.chunk_ativo WHERE autorizado AND servicos @> ARRAY['SEP07']"
        f" ORDER BY embedding <=> '{_vetor(0)}' LIMIT 5"
    )
    plano = "\n".join(r[0] for r in conn.execute(f"EXPLAIN (COSTS OFF) {consulta}"))
    assert "ix_chunk_embedding" in plano
    assert [r[0] for r in conn.execute(consulta)] == [f"{DOC}-c000{n}" for n in (1, 2, 3)]


def test_consultas_da_documentacao(conn: psycopg.Connection) -> None:
    texto = (RAIZ / "docs" / "dados" / "acervo.md").read_text(encoding="utf-8")
    blocos = [b for b in re.findall(r"```sql\n(.*?)```", texto, re.S) if "rag.chunk" in b]
    gravar, buscar = (re.sub(r":(\w+)", r"%(\1)s", b).split(";\n") for b in blocos)
    dados = {
        "chunk_id": f"{DOC}-c0001",
        "documento_id": DOC,
        "versao_id": _versao_ativa(conn, DOC),
        "ordem": 1,
        "secao": "Art. 1º",
        "pagina": 2,
        "texto": "Prazo fictício de férias",
        "tokens_estimados": 6,
        "sha256": "b" * 64,
        "sha256_documento": "a" * 64,
        "versao_chunker": CHUNKER,
        "modelo": MODELO,
        "vetor": _vetor(0),
        "pergunta": "férias",
    }
    _autorizar(conn, DOC)
    for comando in gravar * 2:  # a segunda vez reindexa
        if comando.strip():
            conn.execute(comando, dados)
    assert conn.execute("SELECT count(*), count(*) FILTER (WHERE ativo) FROM rag.chunk").fetchone() == (2, 1)
    ajuste, por_vetor, por_texto = (c for c in buscar if c.strip())
    conn.execute(ajuste)
    assert conn.execute(por_vetor, dados).fetchall() == [(f"{DOC}-c0001", 1.0)]
    assert [r[0] for r in conn.execute(por_texto, dados)] == [f"{DOC}-c0001"]


@pytest.mark.parametrize(
    ("trocas", "erro"),
    [
        ({"chunk_id": "outro"}, errors.CheckViolation),
        ({"texto": " \n "}, errors.CheckViolation),
        ({"sha256": "curto"}, errors.CheckViolation),
        ({"vetor": "[1, 2, 3]"}, errors.DataException),
    ],
)
def test_trecho_invalido_e_recusado(conn: psycopg.Connection, trocas: dict, erro: type[Exception]) -> None:
    with pytest.raises(erro):
        _chunk(conn, **trocas)


def test_versao_precisa_ser_do_mesmo_documento(conn: psycopg.Connection) -> None:
    with pytest.raises(errors.ForeignKeyViolation):
        _chunk(conn, versao_id=_versao_ativa(conn, DOC2))


def test_aplicacao_so_desativa_o_trecho(conn: psycopg.Connection) -> None:
    _chunk(conn)
    for comando in (
        "UPDATE rag.chunk SET texto = 'trocado'",
        "DELETE FROM rag.chunk",
        "UPDATE rag.embedding_cache SET modelo = 'x'",
    ):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(comando)


def test_cache_de_embeddings_aceita_repeticao(conn: psycopg.Connection) -> None:
    guardar = (
        "INSERT INTO rag.embedding_cache (sha256, modelo, embedding) VALUES (repeat('a', 64), %s, %s)"
        " ON CONFLICT DO NOTHING"
    )
    assert [conn.execute(guardar, (MODELO, _vetor(0))).rowcount for _ in range(2)] == [1, 0]
