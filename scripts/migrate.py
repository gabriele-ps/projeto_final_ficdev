"""Aplica as migrações de `db/migrations` em ordem, com tabela de controle.

Uso:
    python scripts/migrate.py              # aplica as pendentes
    python scripts/migrate.py --dry-run    # lista as pendentes, sem aplicar
    python scripts/migrate.py --status     # mostra aplicadas, pendentes e problemas
    python scripts/migrate.py --pasta DIR  # usa outra pasta de migrações (testes)
    python scripts/migrate.py --lock-timeout 120   # espera maior pelo lock (padrão 60 s)

Ambiente:
    DATABASE_URL  `postgresql://...` ou `postgresql+psycopg://...` (lido do ambiente ou do `.env`).
                  A URL nunca é impressa: o log mostra só host, porta e banco, e a senha é
                  substituída por `***` em qualquer mensagem de erro.
    MIGRATE_CONNECT_TIMEOUT  segundos para conectar (padrão 30, tolera o cold start do Neon).
    MIGRATE_LOCK_TIMEOUT     segundos de espera pelo lock (padrão 60; `--lock-timeout` tem precedência).

Convenção dos arquivos: `V<AAAAMMDDHHMM>__<squad>_<descricao>.sql`
(ex.: `V202612121200__nucleo_extensoes.sql`). O squad é `nucleo|dados|ia|experiencia`, a versão é uma data
válida e a extensão é `.sql` em minúsculas (`.SQL` é rejeitada).

Regras:
- Cada arquivo roda numa transação; na primeira falha o script para (exit 1) e nada daquele arquivo fica.
  Por isso as migrações NÃO podem usar CREATE INDEX CONCURRENTLY nem outros comandos que exigem ficar fora de
  transação, e NÃO podem controlar a transação: arquivos com `BEGIN`, `COMMIT`, `ROLLBACK` ou
  `START TRANSACTION` como comando são rejeitados (o COMMIT antecipado quebraria o rollback e o registro na
  tabela de controle). A detecção ignora comentários, strings e corpos `$$ ... $$`; limitação: controle de
  transação escondido dentro de `$$` (ex.: `DO $$ ... COMMIT $$`) não é detectado aqui; o Postgres o recusa.
- Idempotente: versões já registradas em `public.schema_migracoes` não são reaplicadas.
- Nunca edite uma migração já aplicada: o checksum SHA-256 (com quebras de linha normalizadas) é conferido
  e a divergência é erro. Para corrigir, crie uma nova migração.
- Versão aplicada sem arquivo local (branch desatualizada) e migração pendente com versão menor que a
  última aplicada (merge fora de ordem) geram aviso, não erro.
- Lock consultivo de sessão (`pg_try_advisory_lock` em laço, com timeout) impede duas execuções simultâneas.
  Em produção (Neon) use SEMPRE a URL direta, sem `-pooler`: o lock é de sessão e o PgBouncer em modo
  transação pode deixá-lo preso. O script avisa se o host contiver `-pooler`.
- `--dry-run` e `--status` não criam a tabela de controle (sem ela, nada foi aplicado).

Tabela de controle: `public.schema_migracoes`. Fica em `public` porque é criada antes de qualquer schema
de domínio (app, rag, bronze...), que pertencem ao Squad Dados, e não depende deles.

Saída: uma linha JSON por evento (log estruturado). Códigos de saída: 0 ok, 1 erro de migração/validação,
2 erro de uso ou de conexão.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import unquote

import psycopg
from psycopg.conninfo import conninfo_to_dict

RAIZ = Path(__file__).resolve().parents[1]
PASTA_PADRAO = RAIZ / "db" / "migrations"
TABELA = "public.schema_migracoes"
CHAVE_LOCK = 7_300_000_001  # constante arbitrária do projeto para pg_advisory_lock
SQUADS = ("nucleo", "dados", "ia", "experiencia")
PADRAO_NOME = re.compile(
    rf"^V(?P<versao>\d{{12}})__(?P<squad>{'|'.join(SQUADS)})_(?P<descricao>[a-z0-9_]+)\.sql$"
)
CONNECT_TIMEOUT_PADRAO = 30
LOCK_TIMEOUT_PADRAO = 60.0
LOCK_INTERVALO = 0.5
# Tokens que o controle de transação não pode atravessar: comentários, strings, identificadores e $$...$$.
_IGNORAVEL = re.compile(
    r"--[^\n]*|/\*.*?\*/|'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|\$(\w*)\$.*?\$\1\$",
    re.DOTALL,
)
_CONTROLE_TRANSACAO = re.compile(r"(?:^|;)\s*(BEGIN|COMMIT|ROLLBACK|START\s+TRANSACTION)\b", re.IGNORECASE)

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


def descrever_destino(url: str) -> dict[str, str]:
    """Devolve só host, port e dbname (nunca usuário, senha ou a URL). URL ilegível vira `url inválida`."""
    try:
        dados = conninfo_to_dict(normalizar_url(url))
    except psycopg.Error:
        return {"destino": "url inválida"}
    if "@" in str(dados.get("host", "")):  # `@` sem codificar na senha: o host sairia contaminado
        return {"destino": "url inválida"}
    return {chave: str(dados[chave]) for chave in ("host", "port", "dbname") if dados.get(chave)}


def _segredos(url: str) -> set[str]:
    """Valores sensíveis da URL/DSN, inclusive formas que o parser não separa direito."""
    segredos: set[str] = set()
    try:
        senha = conninfo_to_dict(normalizar_url(url)).get("password")
        if senha:
            segredos.add(str(senha))
    except psycopg.Error:
        pass
    bruta = normalizar_url(url)
    for padrao in (
        r"^\w+://[^/?]*?:(.*)@[^@/?]*(?:[/?]|$)",  # userinfo até o ÚLTIMO `@` (senha com `@`)
        r"[?&]password=([^&\s]+)",
        r"\bpassword\s*=\s*'((?:[^'\\]|\\.)*)'",
        r"\bpassword\s*=\s*([^\s']+)",
    ):
        for achado in re.findall(padrao, bruta):
            segredos.add(achado)
    for valor in list(segredos):
        segredos.add(unquote(valor))
    return {v for v in segredos if v}


def mascarar_texto(texto: str, url: str) -> str:
    """Substitui por `***` a senha de `url` (e a URL inteira) em qualquer mensagem de erro."""
    resultado = texto.replace(url, "***") if url else texto
    for segredo in sorted(_segredos(url), key=len, reverse=True):
        resultado = resultado.replace(segredo, "***")
    return resultado


def calcular_checksum(conteudo: str) -> str:
    """SHA-256 do conteúdo com quebras de linha normalizadas (CRLF/LF dão o mesmo valor)."""
    normalizado = conteudo.replace("\r\n", "\n").replace("\r", "\n")
    return hashlib.sha256(normalizado.encode("utf-8")).hexdigest()


def comandos_de_transacao(sql: str) -> list[str]:
    """Comandos `BEGIN/COMMIT/ROLLBACK/START TRANSACTION` fora de comentários, strings e `$$...$$`."""
    limpo = _IGNORAVEL.sub(" ", sql)
    return [re.sub(r"\s+", " ", m.group(1)).upper() for m in _CONTROLE_TRANSACAO.finditer(limpo)]


def _validar_nome(caminho: Path) -> re.Match[str]:
    casou = PADRAO_NOME.match(caminho.name)
    if casou:
        try:
            datetime.strptime(casou["versao"], "%Y%m%d%H%M")
        except ValueError:
            casou = None
    if not casou:
        raise ErroMigracao(
            f"nome inválido: {caminho.name} "
            f"(esperado V<AAAAMMDDHHMM>__<{'|'.join(SQUADS)}>_<descricao>.sql, data válida, `.sql` minúsculo)"
        )
    return casou


def listar_migracoes(pasta: Path) -> list[Migracao]:
    """Lê e valida `V*.sql` da pasta, ordenadas por versão.

    Raises:
        ErroMigracao: nome ou data fora do padrão (inclui `.SQL` e squad desconhecido), versão duplicada,
            arquivo vazio ou arquivo com `BEGIN`/`COMMIT`/`ROLLBACK`/`START TRANSACTION`.
            `CREATE INDEX CONCURRENTLY` e afins também não funcionam (a migração roda numa transação).
    """
    if not pasta.is_dir():
        raise ErroMigracao(f"pasta de migrações não encontrada: {pasta}")
    encontradas: dict[str, Migracao] = {}
    for caminho in sorted(pasta.iterdir()):
        if not caminho.is_file() or caminho.suffix.lower() != ".sql":
            continue
        casou = _validar_nome(caminho)
        versao = casou["versao"]
        if versao in encontradas:
            raise ErroMigracao(f"versão duplicada {versao}: {encontradas[versao].arquivo} e {caminho.name}")
        sql = caminho.read_text(encoding="utf-8")
        if not sql.strip():
            raise ErroMigracao(f"migração vazia: {caminho.name}")
        proibidos = comandos_de_transacao(sql)
        if proibidos:
            raise ErroMigracao(
                f"{caminho.name} controla a transação ({', '.join(sorted(set(proibidos)))}); "
                "o script já aplica cada arquivo numa transação, remova esses comandos"
            )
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
    timeout = int(os.environ.get("MIGRATE_CONNECT_TIMEOUT", CONNECT_TIMEOUT_PADRAO))
    try:
        return psycopg.connect(normalizar_url(url), autocommit=True, connect_timeout=timeout)
    except psycopg.Error as erro:
        raise ConnectionError(
            f"não foi possível conectar ({descrever_destino(url)}): {mascarar_texto(str(erro), url)}"
        ) from erro


def ler_registradas(conn: psycopg.Connection, *, criar_tabela: bool = True) -> dict[str, str]:
    """Lê `{versao: checksum}` da tabela de controle.

    Com `criar_tabela=False` (dry-run/status) não cria nada: sem a tabela, nada foi aplicado.
    """
    if criar_tabela:
        conn.execute(DDL_CONTROLE)
    else:
        existe = conn.execute("SELECT to_regclass(%s)", (TABELA,)).fetchone()
        if existe is None or existe[0] is None:
            return {}
    linhas = conn.execute(f"SELECT versao, checksum FROM {TABELA}").fetchall()  # noqa: S608 (constante interna)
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


def adquirir_lock(conn: psycopg.Connection, timeout: float, intervalo: float = LOCK_INTERVALO) -> None:
    """Obtém o lock consultivo de sessão com `pg_try_advisory_lock` em laço.

    Raises:
        ErroMigracao: o lock não foi liberado dentro de `timeout` segundos.
    """
    limite = time.monotonic() + timeout
    avisou = False
    while True:
        linha = conn.execute("SELECT pg_try_advisory_lock(%s)", (CHAVE_LOCK,)).fetchone()
        if linha and linha[0]:
            return
        if time.monotonic() >= limite:
            raise ErroMigracao(
                f"lock de migração ocupado por mais de {timeout:g}s (outra execução em curso?)"
            )
        if not avisou:
            log("aguardando lock", timeout_s=timeout)
            avisou = True
        time.sleep(intervalo)


def executar(
    conn: psycopg.Connection,
    pasta: Path,
    *,
    dry_run: bool = False,
    somente_status: bool = False,
    lock_timeout: float = LOCK_TIMEOUT_PADRAO,
    lock_intervalo: float = LOCK_INTERVALO,
) -> int:
    """Fluxo principal sob lock consultivo. Retorna o código de saída."""
    migracoes = listar_migracoes(pasta)
    adquirir_lock(conn, lock_timeout, lock_intervalo)
    try:
        somente_leitura = dry_run or somente_status
        plano = planejar(migracoes, ler_registradas(conn, criar_tabela=not somente_leitura))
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
        # Falha ao soltar (conexão caída) não pode mascarar o erro original; o lock morre com a sessão.
        if not conn.closed:
            with contextlib.suppress(psycopg.Error):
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
    ap.add_argument(
        "--lock-timeout",
        type=float,
        default=float(os.environ.get("MIGRATE_LOCK_TIMEOUT", LOCK_TIMEOUT_PADRAO)),
        help="segundos de espera pelo lock (padrão 60)",
    )
    args = ap.parse_args(argv)

    carregar_ambiente()
    url = os.environ.get("DATABASE_URL")
    if not url:
        log("erro", motivo="DATABASE_URL não definida (veja .env.example)")
        return 2
    try:
        conn = conectar(url)
    except ConnectionError as erro:
        log("erro", motivo=mascarar_texto(str(erro), url))
        return 2
    destino = descrever_destino(url)
    if "-pooler" in destino.get("host", ""):
        log(
            "aviso",
            motivo="host com -pooler: use a URL direta (sem -pooler) para migrar, "
            "pois o lock de sessão pode ficar preso no PgBouncer",
            **destino,
        )
    try:
        return executar(
            conn, args.pasta, dry_run=args.dry_run, somente_status=args.status, lock_timeout=args.lock_timeout
        )
    except ErroMigracao as erro:
        log("erro", motivo=mascarar_texto(str(erro), url))
        return 1
    except psycopg.Error as erro:
        log("erro", motivo=mascarar_texto(str(erro), url), tipo=type(erro).__name__)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    sys.exit(main())
