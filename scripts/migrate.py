"""Aplica as migrações de `db/migrations` em ordem, com tabela de controle.

Uso:
    python scripts/migrate.py              # aplica as pendentes
    python scripts/migrate.py --dry-run    # lista as pendentes, sem aplicar
    python scripts/migrate.py --status     # mostra aplicadas, pendentes e problemas
    python scripts/migrate.py --pasta DIR  # usa outra pasta de migrações (testes)

Ambiente:
    DATABASE_URL  `postgresql://...` ou `postgresql+psycopg://...` (lido do ambiente ou do `.env`).
                  A URL nunca é impressa; só a versão com a senha mascarada.

Convenção dos arquivos: `V<AAAAMMDDHHMM>__<squad>_<descricao>.sql`
(ex.: `V202612121200__nucleo_extensoes.sql`).

Regras:
- Cada arquivo roda numa transação; na primeira falha o script para (exit 1) e nada daquele arquivo fica.
  Por isso as migrações não podem usar comandos que exigem fora de transação (ex.: CREATE INDEX CONCURRENTLY).
- Idempotente: versões já registradas em `public.schema_migracoes` não são reaplicadas.
- Nunca edite uma migração já aplicada: o checksum SHA-256 (com quebras de linha normalizadas) é conferido
  e a divergência é erro. Para corrigir, crie uma nova migração.
- Versão aplicada sem arquivo local (branch desatualizada) e migração pendente com versão menor que a
  última aplicada (merge fora de ordem) geram aviso, não erro.
- Lock consultivo (`pg_advisory_lock`) impede duas execuções simultâneas.

Tabela de controle: `public.schema_migracoes`. Fica em `public` porque é criada antes de qualquer schema
de domínio (app, rag, bronze...), que pertencem ao Squad Dados, e não depende deles.

Saída: uma linha JSON por evento (log estruturado). Códigos de saída: 0 ok, 1 erro de migração/validação,
2 erro de uso ou de conexão.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import psycopg

RAIZ = Path(__file__).resolve().parents[1]
PASTA_PADRAO = RAIZ / "db" / "migrations"
TABELA = "public.schema_migracoes"
CHAVE_LOCK = 7_300_000_001  # constante arbitrária do projeto para pg_advisory_lock
PADRAO_NOME = re.compile(r"^V(?P<versao>\d{12})__(?P<squad>[a-z]+)_(?P<descricao>[a-z0-9_]+)\.sql$")

DDL_CONTROLE = f"""
CREATE TABLE IF NOT EXISTS {TABELA} (
    versao      text PRIMARY KEY,
    arquivo     text NOT NULL,
    checksum    text NOT NULL,
    aplicada_em timestamptz NOT NULL DEFAULT now(),
    duracao_ms  integer NOT NULL
)
"""


class ErroMigracao(Exception):
    """Erro de validação ou de aplicação de migração (exit 1)."""


@dataclass(frozen=True)
class Migracao:
    """Um arquivo de migração válido."""

    versao: str
    arquivo: str
    sql: str
    checksum: str


def log(evento: str, **campos: object) -> None:
    """Emite uma linha JSON no stdout (log estruturado, sem PII nem segredos)."""
    registro = {"ts": datetime.now(UTC).isoformat(timespec="seconds"), "evento": evento, **campos}
    print(json.dumps(registro, ensure_ascii=False), flush=True)


def normalizar_url(url: str) -> str:
    """Converte o prefixo SQLAlchemy (`postgresql+psycopg://`) para o formato do psycopg."""
    return re.sub(r"^postgres(?:ql)?(?:\+\w+)?://", "postgresql://", url.strip())


def mascarar_url(url: str) -> str:
    """Troca a senha da URL por `***` para uso em logs."""
    return re.sub(r"(://[^:/@\s]+:)[^@\s]*@", r"\1***@", url)


def calcular_checksum(conteudo: str) -> str:
    """SHA-256 do conteúdo com quebras de linha normalizadas (CRLF/LF dão o mesmo valor)."""
    normalizado = conteudo.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalizado.encode("utf-8")).hexdigest()


def listar_migracoes(pasta: Path) -> list[Migracao]:
    """Lê e valida `V*.sql` da pasta, ordenadas por versão.

    Raises:
        ErroMigracao: nome fora do padrão, versão duplicada ou arquivo vazio.
    """
    if not pasta.is_dir():
        raise ErroMigracao(f"pasta de migrações não encontrada: {pasta}")
    encontradas: dict[str, Migracao] = {}
    for caminho in sorted(pasta.iterdir()):
        if not caminho.is_file() or caminho.suffix != ".sql":
            continue
        casou = PADRAO_NOME.match(caminho.name)
        if not casou:
            raise ErroMigracao(
                f"nome inválido: {caminho.name} (esperado V<AAAAMMDDHHMM>__<squad>_<descricao>.sql)"
            )
        versao = casou["versao"]
        if versao in encontradas:
            raise ErroMigracao(f"versão duplicada {versao}: {encontradas[versao].arquivo} e {caminho.name}")
        sql = caminho.read_text(encoding="utf-8")
        if not sql.strip():
            raise ErroMigracao(f"migração vazia: {caminho.name}")
        encontradas[versao] = Migracao(versao, caminho.name, sql, calcular_checksum(sql))
    return [encontradas[v] for v in sorted(encontradas)]


@dataclass(frozen=True)
class Plano:
    """Resultado da comparação entre arquivos e tabela de controle."""

    pendentes: list[Migracao]
    aplicadas: list[str]
    divergentes: list[str]  # aplicadas cujo checksum mudou
    sem_arquivo: list[str]  # aplicadas sem arquivo local
    fora_de_ordem: list[str]  # pendentes com versão menor que a última aplicada


def planejar(migracoes: list[Migracao], registradas: dict[str, str]) -> Plano:
    """Compara os arquivos com `{versao: checksum}` já aplicado."""
    por_versao = {m.versao: m for m in migracoes}
    ultima = max(registradas, default="")
    pendentes = [m for m in migracoes if m.versao not in registradas]
    return Plano(
        pendentes=pendentes,
        aplicadas=sorted(registradas),
        divergentes=[
            v for v, c in sorted(registradas.items()) if v in por_versao and por_versao[v].checksum != c
        ],
        sem_arquivo=[v for v in sorted(registradas) if v not in por_versao],
        fora_de_ordem=[m.versao for m in pendentes if m.versao < ultima],
    )


def conectar(url: str) -> psycopg.Connection:
    """Abre a conexão (autocommit; cada migração abre a própria transação)."""
    try:
        return psycopg.connect(normalizar_url(url), autocommit=True, connect_timeout=10)
    except psycopg.Error as erro:
        raise ConnectionError(f"não foi possível conectar a {mascarar_url(url)}: {erro}") from erro


def ler_registradas(conn: psycopg.Connection) -> dict[str, str]:
    """Lê `{versao: checksum}` da tabela de controle (cria a tabela se preciso)."""
    conn.execute(DDL_CONTROLE)
    linhas = conn.execute(f"SELECT versao, checksum FROM {TABELA}")  # noqa: S608 (constante interna).fetchall()
    return {versao: checksum for versao, checksum in linhas}


def aplicar_migracao(conn: psycopg.Connection, migracao: Migracao) -> int:
    """Aplica uma migração e registra na tabela de controle, tudo numa transação. Retorna ms."""
    inicio = time.perf_counter()
    try:
        with conn.transaction():
            conn.execute(migracao.sql)
            duracao = int((time.perf_counter() - inicio) * 1000)
            conn.execute(
                f"INSERT INTO {TABELA} (versao, arquivo, checksum, duracao_ms) VALUES (%s, %s, %s, %s)",  # noqa: S608
                (migracao.versao, migracao.arquivo, migracao.checksum, duracao),
            )
    except psycopg.Error as erro:
        raise ErroMigracao(f"falha em {migracao.arquivo}: {erro}") from erro
    return duracao


def executar(
    conn: psycopg.Connection, pasta: Path, *, dry_run: bool = False, somente_status: bool = False
) -> int:
    """Fluxo principal sob lock consultivo. Retorna o código de saída."""
    migracoes = listar_migracoes(pasta)
    conn.execute("SELECT pg_advisory_lock(%s)", (CHAVE_LOCK,))
    try:
        plano = planejar(migracoes, ler_registradas(conn))
        for versao in plano.sem_arquivo:
            log("aviso", motivo="aplicada sem arquivo local (branch desatualizada?)", versao=versao)
        for versao in plano.fora_de_ordem:
            log("aviso", motivo="pendente com versão menor que a última aplicada", versao=versao)
        if plano.divergentes:
            raise ErroMigracao(
                "checksum alterado em migração já aplicada (nunca edite migração; crie outra): "
                + ", ".join(plano.divergentes)
            )
        if somente_status:
            log("status", aplicadas=plano.aplicadas, pendentes=[m.arquivo for m in plano.pendentes])
            return 0
        if dry_run:
            for m in plano.pendentes:
                log("pendente", arquivo=m.arquivo)
            log("dry_run", pendentes=len(plano.pendentes))
            return 0
        for m in plano.pendentes:
            ms = aplicar_migracao(conn, m)
            log("aplicada", arquivo=m.arquivo, duracao_ms=ms)
        log(
            "concluido",
            aplicadas_agora=len(plano.pendentes),
            total=len(plano.aplicadas) + len(plano.pendentes),
        )
        return 0
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)", (CHAVE_LOCK,))


def carregar_ambiente() -> None:
    """Carrega `.env` se existir (sem sobrescrever o ambiente e sem imprimir valores)."""
    try:
        from dotenv import load_dotenv
    except ImportError:  # python-dotenv é dependência do projeto; tolera ambiente mínimo
        return
    load_dotenv(RAIZ / ".env", override=False)


def main(argv: list[str] | None = None) -> int:
    """Ponto de entrada da CLI."""
    ap = argparse.ArgumentParser(description="Aplica migrações SQL com tabela de controle.")
    ap.add_argument("--dry-run", action="store_true", help="lista as pendentes sem aplicar")
    ap.add_argument("--status", action="store_true", help="mostra aplicadas e pendentes")
    ap.add_argument("--pasta", type=Path, default=PASTA_PADRAO, help="pasta de migrações")
    args = ap.parse_args(argv)

    carregar_ambiente()
    url = os.environ.get("DATABASE_URL")
    if not url:
        log("erro", motivo="DATABASE_URL não definida (veja .env.example)")
        return 2
    try:
        conn = conectar(url)
    except ConnectionError as erro:
        log("erro", motivo=str(erro).replace(url, mascarar_url(url)))
        return 2
    try:
        return executar(conn, args.pasta, dry_run=args.dry_run, somente_status=args.status)
    except ErroMigracao as erro:
        log("erro", motivo=str(erro))
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
