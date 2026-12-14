"""Conexão com o Postgres (psycopg 3) para os repositórios do domínio (#26, #28).

Cada operação de repositório abre uma conexão curta, roda **uma transação** e fecha. Combina com
a Vercel (funções sem estado) e dispensa pool (``psycopg_pool`` não está na stack, ADR-001).

Ao conectar, a sessão assume o papel da aplicação (``SET ROLE seplag_app``, criado pela migração
``V202612121806``): a API só tem os direitos mínimos, mesmo que o usuário da URL seja o dono do
banco. O usuário da ``DATABASE_URL`` precisa ser membro do papel (``GRANT seplag_app TO <usuário>``).
O fuso da sessão é UTC.

A URL nunca vai para log nem para mensagem de erro.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
from psycopg import sql
from psycopg.rows import dict_row

from seplag_ia.core.erros import ServicoIndisponivel

log = logging.getLogger("seplag_ia.core.banco")

PAPEL_APLICACAO = "seplag_app"
CONNECT_TIMEOUT_SEGUNDOS = 10
MSG_BANCO_INDISPONIVEL = "Banco de dados indisponível. Tente de novo em instantes."

Conexao = psycopg.Connection[dict[str, Any]]


def normalizar_url(url: str) -> str:
    """Aceita ``postgresql+psycopg://`` (formato do SQLAlchemy) e devolve a URL do libpq."""
    url = url.strip()
    for prefixo in ("postgresql+psycopg://", "postgres+psycopg://"):
        if url.startswith(prefixo):
            return "postgresql://" + url[len(prefixo) :]
    return url


class Banco:
    """Fábrica de transações curtas sobre a ``DATABASE_URL``.

    Args:
        url: ``DATABASE_URL`` (não é guardada em log nem em ``repr``).
        papel: papel assumido em cada conexão (``None`` = o do próprio usuário da URL).
        connect_timeout: segundos para conectar.
    """

    def __init__(
        self,
        url: str,
        papel: str | None = PAPEL_APLICACAO,
        connect_timeout: int = CONNECT_TIMEOUT_SEGUNDOS,
    ) -> None:
        self._url = normalizar_url(url)
        self.papel = papel
        self._connect_timeout = connect_timeout

    def __repr__(self) -> str:
        return f"Banco(papel={self.papel!r})"

    @contextmanager
    def transacao(self) -> Iterator[Conexao]:
        """Abre uma conexão, entrega-a numa transação e fecha.

        Sem exceção, ``COMMIT``; com exceção, ``ROLLBACK`` e a exceção segue.

        Raises:
            ServicoIndisponivel: não foi possível conectar (503; a URL não aparece na mensagem).
        """
        try:
            conexao = psycopg.connect(self._url, connect_timeout=self._connect_timeout, row_factory=dict_row)
        except psycopg.OperationalError as erro:
            log.error("banco_indisponivel", extra={"dados": {"erro": type(erro).__name__}})
            raise ServicoIndisponivel(MSG_BANCO_INDISPONIVEL) from None
        with conexao:
            conexao.execute("SET TIME ZONE 'UTC'")
            if self.papel:
                conexao.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(self.papel)))
            yield conexao


def banco_da_configuracao(url: str | None, papel: str | None = PAPEL_APLICACAO) -> Banco | None:
    """:class:`Banco` para a ``DATABASE_URL`` configurada, ou ``None`` sem ela (repositórios em memória)."""
    return Banco(url, papel) if url else None
