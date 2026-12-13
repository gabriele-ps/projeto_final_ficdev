"""Gera `docs/dados/dicionario.md` a partir do catálogo do Postgres (`COMMENT ON`).

Uso:
    python scripts/gerar_dicionario.py              # grava docs/dados/dicionario.md
    python scripts/gerar_dicionario.py --conferir   # só confere se o arquivo está atualizado

O script cria um banco temporário no servidor de `DATABASE_URL`, aplica as migrações do repositório, lê o
catálogo e apaga o banco. Assim, o resultado depende só das migrações, e nenhum dado é lido. Por segurança,
ele só aceita servidor local. `DATABASE_URL` vem do ambiente e nunca é impressa.

Códigos de saída: 0 ok, 1 dicionário desatualizado ou migração com erro, 2 erro de uso ou de conexão.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import re
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import migrate

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "docs" / "dados" / "dicionario.md"
# Ordem do caminho do dado: operação, entrada, tratamento, busca, análise e controle.
SCHEMAS = ("app", "bronze", "silver", "quarentena", "rag", "gold", "qualidade", "audit")
HOSTS_LOCAIS = {"localhost", "127.0.0.1", "::1"}
SEM_DESCRICAO = "(sem descrição)"

CABECALHO = """# Dicionário de dados

<!-- Arquivo gerado por scripts/gerar_dicionario.py. Não edite à mão. -->

Todas as tabelas, colunas, funções e listas de valores do banco, com a descrição que está no próprio banco \
(`COMMENT ON`). Para mudar um texto, mude o comentário em uma migração e gere o arquivo de novo:

```bash
python scripts/gerar_dicionario.py
```

Veja também o [glossário](glossario.md), com os termos do negócio, e a [linhagem](linhagem.md), com o \
caminho de cada dado até o painel.

Chaves: **PK** identifica a linha, **FK** aponta para outra tabela e **UK** não se repete (sozinha ou junto \
com outras colunas). "Pode faltar" indica as colunas que aceitam nulo.

Ficam de fora a tabela de controle das migrações (`public.schema_migracoes`) e a unicidade criada só por \
índice. Numa chave de várias colunas, cada coluna mostra a tabela de destino da chave inteira.
"""

# Nas consultas, o NOT EXISTS em pg_depend deixa de fora os objetos que pertencem a extensões.
SQL_SCHEMA = "SELECT obj_description(oid, 'pg_namespace') FROM pg_namespace WHERE nspname = %s"

SQL_TABELAS = """
SELECT c.oid, c.relname, c.relkind IN ('v', 'm'), obj_description(c.oid, 'pg_class')
FROM pg_class c
WHERE c.relnamespace = %s::regnamespace AND c.relkind IN ('r', 'p', 'v', 'm')
  AND NOT EXISTS (SELECT 1 FROM pg_depend x WHERE x.objid = c.oid AND x.deptype = 'e')
ORDER BY c.relname COLLATE "C"
"""

SQL_COLUNAS = """
SELECT a.attname, format_type(a.atttypid, a.atttypmod), NOT a.attnotnull,
       ARRAY(
           SELECT DISTINCT (CASE k.contype
               WHEN 'p' THEN 'PK' WHEN 'u' THEN 'UK'
               ELSE 'FK → ' || k.confrelid::regclass::text END) COLLATE "C"
           FROM pg_constraint k
           WHERE k.conrelid = a.attrelid AND a.attnum = ANY (k.conkey) AND k.contype IN ('p', 'u', 'f')
           ORDER BY 1
       ),
       col_description(a.attrelid, a.attnum),
       (SELECT string_agg(pg_get_constraintdef(k.oid), ' ' ORDER BY k.conname)
        FROM pg_constraint k WHERE k.conrelid = a.attrelid AND k.contype = 'c' AND k.conkey = ARRAY[a.attnum])
FROM pg_attribute a
WHERE a.attrelid = %s AND a.attnum > 0 AND NOT a.attisdropped
ORDER BY a.attnum
"""

SQL_FUNCOES = """
SELECT p.proname, pg_get_function_identity_arguments(p.oid), pg_get_function_result(p.oid),
       obj_description(p.oid, 'pg_proc')
FROM pg_proc p
WHERE p.pronamespace = %s::regnamespace
  AND NOT EXISTS (SELECT 1 FROM pg_depend x WHERE x.objid = p.oid AND x.deptype = 'e')
ORDER BY p.proname COLLATE "C", pg_get_function_identity_arguments(p.oid) COLLATE "C"
"""

SQL_TIPOS = """
SELECT t.typname, format_type(t.typbasetype, t.typtypmod),
       (SELECT string_agg(pg_get_constraintdef(k.oid), ' ' ORDER BY k.conname)
        FROM pg_constraint k WHERE k.contypid = t.oid),
       obj_description(t.oid, 'pg_type')
FROM pg_type t
WHERE t.typnamespace = %s::regnamespace AND t.typtype = 'd'
  AND NOT EXISTS (SELECT 1 FROM pg_depend x WHERE x.objid = t.oid AND x.deptype = 'e')
ORDER BY t.typname COLLATE "C"
"""


def _celula(texto: str | None) -> str:
    """Texto seguro para uma célula de tabela Markdown, numa linha só."""
    return " ".join((texto or SEM_DESCRICAO).split()).replace("|", "\\|")


def _valores(restricao: str | None) -> list[str]:
    """Valores de uma restrição do tipo "está na lista", na ordem da migração; vazio nas demais."""
    lista = re.search(r"= ANY \(+ARRAY\[(.*?)\]", restricao or "")
    return re.findall(r"'([^']*)'::", lista[1]) if lista else []


def _com_valores(descricao: str | None, restricao: str | None) -> str:
    """Descrição da coluna, seguida dos valores aceitos quando há uma lista fechada."""
    valores = _valores(restricao)
    aceitos = f". Valores: {', '.join(f'`{v}`' for v in valores)}" if valores else ""
    return _celula(descricao).rstrip("." if valores else "") + aceitos


def _tabela(titulos: tuple[str, ...], linhas: list[tuple[str, ...]]) -> list[str]:
    return [
        f"| {' | '.join(titulos)} |",
        f"|{'---|' * len(titulos)}",
        *(f"| {' | '.join(linha)} |" for linha in linhas),
        "",
    ]


def _schema(conn: psycopg.Connection, schema: str) -> list[str]:
    partes = [f"## `{schema}`", "", _celula(conn.execute(SQL_SCHEMA, (schema,)).fetchone()[0]), ""]
    tabelas = conn.execute(SQL_TABELAS, (schema,)).fetchall()
    if not tabelas:
        partes += ["Ainda não há tabelas neste schema.", ""]
    for oid, nome, visao, descricao in tabelas:
        partes += [f"### `{schema}.{nome}`{' (view)' if visao else ''}", "", _celula(descricao), ""]
        colunas = conn.execute(SQL_COLUNAS, (oid,)).fetchall()
        if visao:  # o Postgres não sabe dizer se a coluna de uma view aceita nulo
            linhas = [(f"`{c}`", f"`{tipo}`", _celula(texto)) for c, tipo, _, _, texto, _ in colunas]
            partes += _tabela(("Coluna", "Tipo", "Descrição"), linhas)
            continue
        linhas = [
            (f"`{c}`", f"`{tipo}`", "sim" if nulo else "", ", ".join(chaves), _com_valores(texto, restricao))
            for c, tipo, nulo, chaves, texto, restricao in colunas
        ]
        partes += _tabela(("Coluna", "Tipo", "Pode faltar", "Chave", "Descrição"), linhas)
    tipos = conn.execute(SQL_TIPOS, (schema,)).fetchall()
    if tipos:
        linhas = [
            (f"`{nome}`", f"`{base}`", _com_valores(texto, restricao))
            for nome, base, restricao, texto in tipos
        ]
        partes += [
            f"### Listas de valores de `{schema}`",
            "",
            *_tabela(("Tipo", "Base", "Descrição"), linhas),
        ]
    funcoes = conn.execute(SQL_FUNCOES, (schema,)).fetchall()
    if funcoes:
        linhas = [
            (f"`{nome}({_celula(args) if args else ''})`", f"`{_celula(retorno)}`", _celula(texto))
            for nome, args, retorno, texto in funcoes
        ]
        partes += [f"### Funções de `{schema}`", "", *_tabela(("Função", "Devolve", "Descrição"), linhas)]
    return partes


def gerar(conn: psycopg.Connection) -> str:
    """Devolve o dicionário em Markdown, lido do catálogo de um banco já migrado."""
    # Com o caminho de busca restrito, os nomes saem sempre com o schema.
    conn.execute("SET search_path = pg_catalog")
    partes = [CABECALHO]
    for schema in SCHEMAS:
        partes += _schema(conn, schema)
    return "\n".join(partes).rstrip("\n") + "\n"


@contextlib.contextmanager
def banco_migrado(url: str) -> Iterator[psycopg.Connection]:
    """Conexão a um banco temporário com todas as migrações; apaga o banco ao sair."""
    base = migrate.normalizar_url(url)
    nome = f"seplag_dicionario_{uuid.uuid4().hex[:10]}"
    with psycopg.connect(base, autocommit=True, connect_timeout=10) as admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
        try:
            with psycopg.connect(make_conninfo(base, dbname=nome), autocommit=True) as conn:
                with contextlib.redirect_stdout(sys.stderr):
                    if migrate.executar(conn, RAIZ / "db" / "migrations") != 0:
                        raise migrate.ErroMigracao("as migrações não foram aplicadas")
                yield conn
        finally:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nome)))


def _servidor_local(url: str) -> bool:
    """Se a conexão vai mesmo para esta máquina.

    `hostaddr`, na URL ou em `PGHOSTADDR`, tem precedência sobre `host` na hora de conectar.
    """
    dados = conninfo_to_dict(migrate.normalizar_url(url))
    destinos = {dados.get("host"), dados.get("hostaddr") or os.environ.get("PGHOSTADDR") or dados.get("host")}
    return destinos <= HOSTS_LOCAIS


def main(argumentos: list[str] | None = None) -> int:
    """Gera ou confere o dicionário; devolve o código de saída."""
    analisador = argparse.ArgumentParser(description="Gera docs/dados/dicionario.md a partir das migrações.")
    analisador.add_argument(
        "--conferir", action="store_true", help="falha se o arquivo estiver desatualizado"
    )
    opcoes = analisador.parse_args(argumentos)
    url = os.environ.get("DATABASE_URL", "")
    if not url or migrate.url_malformada(url):
        print("ERRO: defina DATABASE_URL com o endereço do banco local.", file=sys.stderr)
        return 2
    if not _servidor_local(url):
        print("ERRO: este script cria um banco temporário e só roda em servidor local.", file=sys.stderr)
        return 2
    try:
        with banco_migrado(url) as conn:
            texto = gerar(conn)
    except migrate.ErroMigracao as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 1
    except psycopg.Error as erro:
        print(f"ERRO: {migrate.mascarar_texto(str(erro), url)}", file=sys.stderr)
        return 2
    if opcoes.conferir:
        if not DESTINO.exists() or DESTINO.read_text(encoding="utf-8") != texto:
            print("ERRO: dicionário desatualizado. Rode: python scripts/gerar_dicionario.py", file=sys.stderr)
            return 1
        print("dicionário atualizado")
        return 0
    DESTINO.write_text(texto, encoding="utf-8", newline="\n")
    print(f"gravado: {DESTINO.relative_to(RAIZ).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
