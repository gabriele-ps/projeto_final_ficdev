"""Fixtures dos testes dos repositórios Postgres (#26, #28).

``url_repositorios``: banco descartável com todas as migrações, criado uma vez por módulo e
apagado no fim. Sem ``DATABASE_URL`` o teste é pulado (no CI, falha), como nos testes de migração.
``backend``: parametriza a mesma bateria em ``memoria`` e ``postgres``.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from seplag_ia.core.banco import Banco, normalizar_url

RAIZ = Path(__file__).resolve().parents[2]

_spec = importlib.util.spec_from_file_location("migrate_repositorios", RAIZ / "scripts" / "migrate.py")
_migrate = importlib.util.module_from_spec(_spec)
sys.modules["migrate_repositorios"] = _migrate
_spec.loader.exec_module(_migrate)


def _sem_banco(motivo: str) -> None:
    """No CI, banco inacessível é falha; local, é skip."""
    if os.environ.get("CI"):
        pytest.fail(motivo)
    pytest.skip(motivo)


@pytest.fixture(scope="module")
def url_repositorios() -> Iterator[str]:
    """Banco descartável (dono = usuário da ``DATABASE_URL``) com as migrações aplicadas."""
    if not os.environ.get("DATABASE_URL"):
        _sem_banco("DATABASE_URL não definida")
    base = normalizar_url(os.environ["DATABASE_URL"])
    try:
        admin = psycopg.connect(base, autocommit=True, connect_timeout=5)
    except psycopg.Error as erro:
        _sem_banco(f"Postgres inacessível: {type(erro).__name__}")
    nome = f"seplag_repo_{uuid.uuid4().hex[:10]}"
    try:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
        try:
            url = psycopg.conninfo.make_conninfo(base, dbname=nome)
            with psycopg.connect(url, autocommit=True) as conn:
                assert _migrate.executar(conn, RAIZ / "db" / "migrations") == 0
            yield url
        finally:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nome)))
    finally:
        admin.close()


@pytest.fixture
def banco_app(url_repositorios: str) -> Banco:
    """Transações como o papel da aplicação (``seplag_app``), como a API faz."""
    return Banco(url_repositorios)


@pytest.fixture
def dono(url_repositorios: str) -> Iterator[psycopg.Connection]:
    """Conexão do dono do banco (autocommit), só para montar cenários e conferir o que foi gravado."""
    with psycopg.connect(url_repositorios, autocommit=True) as conn:
        yield conn


@pytest.fixture(params=["memoria", "postgres"])
def backend(request: pytest.FixtureRequest) -> str:
    """Nome da implementação; ``postgres`` puxa o banco (e é pulado sem ``DATABASE_URL``)."""
    if request.param == "postgres":
        request.getfixturevalue("url_repositorios")
    return request.param
