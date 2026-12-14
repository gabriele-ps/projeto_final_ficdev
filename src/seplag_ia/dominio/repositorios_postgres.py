"""Unidade de trabalho Postgres da máquina de estados (#29), sobre as migrações ``V202612121803/04``.

Implementa :class:`~seplag_ia.dominio.repositorios.UnidadeDeTrabalho` numa transação só do
Postgres. Uma transição feita por :class:`~seplag_ia.dominio.maquina_estados.MaquinaEstados` grava,
juntas:

* a nova ``situacao`` em ``app.solicitacao`` com concorrência otimista
  (``UPDATE ... SET versao = versao + 1 WHERE id = :id AND versao = :esperada``);
* a linha de ``app.historico_situacao``;
* o elo de ``audit.evento`` na cadeia de hash, com o advisory lock :data:`CHAVE_LOCK_AUDITORIA`
  (o mesmo do *trigger* ``audit.conferir_evento`` e da criação, #28).

O banco também confere a transição: o *trigger* ``app.validar_alteracao_solicitacao`` recusa o que
não está em ``app.transicao_permitida``. Essa recusa vira o mesmo erro do domínio
(``TransicaoInvalida``, 409, com ``situacao_atual``). Evento que não continua a cadeia vira
``Conflito`` (409).

Sem ``commit()``, ou com exceção, tudo é desfeito (``ROLLBACK``).
"""

from __future__ import annotations

import json
from datetime import datetime
from types import TracebackType
from typing import Any, Self
from uuid import UUID

from psycopg import errors
from psycopg.types.json import Jsonb

from seplag_ia.core.banco import Banco, Conexao
from seplag_ia.core.erros import Conflito, NaoEncontrado, TransicaoInvalida
from seplag_ia.dominio.auditoria import EventoAuditoria, json_canonico
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.repositorios import (
    MSG_VERSAO_DESATUALIZADA,
    RegistroHistorico,
    RepositorioAuditoria,
    RepositorioHistorico,
    RepositorioSolicitacao,
    Solicitacao,
    mensagem_transicao_invalida,
)

CHAVE_LOCK_AUDITORIA = 7_300_000_002
"""Mesma chave do *trigger* ``audit.conferir_evento`` (docs/dados/modelo-operacional.md)."""

MSG_CADEIA = "A cadeia de auditoria mudou durante a operação. Tente de novo."
_PREFIXO_TRIGGER_TRANSICAO = "transição não permitida"

_SELECT_EVENTOS = "SELECT sequencia, canonico, hash_anterior, hash FROM audit.evento "


# ---------------------------------------------------------------- auditoria (funções de conexão)
def _evento(linha: dict[str, Any]) -> EventoAuditoria:
    """Reconstrói o evento a partir do JSON canônico gravado (exatamente o que entrou no hash)."""
    canonico = json.loads(linha["canonico"])
    return EventoAuditoria(
        sequencia=canonico["sequencia"],
        tipo=canonico["tipo"],
        entidade=canonico["entidade"],
        entidade_id=canonico["entidade_id"],
        ator_id=canonico["ator_id"],
        ator_papel=canonico["ator_papel"],
        dados=canonico["dados"],
        correlation_id=canonico["correlation_id"],
        ocorrido_em=canonico["ocorrido_em"],
        hash_anterior=linha["hash_anterior"],
        hash=linha["hash"],
    )


def ultimo_evento(conn: Conexao) -> EventoAuditoria | None:
    """Trava a cadeia (advisory lock até o fim da transação) e devolve o último evento."""
    conn.execute("SELECT pg_advisory_xact_lock(%s)", (CHAVE_LOCK_AUDITORIA,))
    linha = conn.execute(_SELECT_EVENTOS + "ORDER BY sequencia DESC LIMIT 1").fetchone()
    return _evento(linha) if linha else None


def inserir_evento(conn: Conexao, evento: EventoAuditoria) -> None:
    """Grava o próximo elo. ``Conflito`` se o *trigger* disser que ele não continua a cadeia."""
    try:
        with conn.transaction():
            conn.execute(
                """
                INSERT INTO audit.evento (sequencia, tipo, entidade, entidade_id, ator_id, ator_papel, dados,
                    correlation_id, ocorrido_em, canonico, hash_anterior, hash)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    evento.sequencia,
                    evento.tipo,
                    evento.entidade,
                    evento.entidade_id,
                    evento.ator_id,
                    evento.ator_papel,
                    Jsonb(dict(evento.dados)),
                    evento.correlation_id,
                    datetime.fromisoformat(evento.ocorrido_em),
                    json_canonico(evento),
                    evento.hash_anterior,
                    evento.hash,
                ),
            )
    except (errors.IntegrityConstraintViolation, errors.UniqueViolation):
        raise Conflito(MSG_CADEIA) from None


# ---------------------------------------------------------------- repositórios da unidade
class _SolicitacoesPostgres:
    def __init__(self, conn: Conexao) -> None:
        self._conn = conn

    def obter(self, solicitacao_id: UUID) -> Solicitacao | None:
        linha = self._conn.execute(
            "SELECT id, usuario_id, situacao, versao FROM app.solicitacao WHERE id = %s", (solicitacao_id,)
        ).fetchone()
        return _solicitacao(linha) if linha else None

    def atualizar_situacao(
        self, solicitacao_id: UUID, nova: SituacaoSolicitacao, versao_esperada: int
    ) -> Solicitacao:
        try:
            with self._conn.transaction():
                linha = self._conn.execute(
                    "UPDATE app.solicitacao SET situacao = %s, versao = versao + 1 "
                    "WHERE id = %s AND versao = %s RETURNING id, usuario_id, situacao, versao",
                    (nova.value, solicitacao_id, versao_esperada),
                ).fetchone()
        except errors.CheckViolation as erro:
            if not (erro.diag.message_primary or "").startswith(_PREFIXO_TRIGGER_TRANSICAO):
                raise
            atual = self._obter_existente(solicitacao_id)
            raise TransicaoInvalida(
                mensagem_transicao_invalida(atual.situacao, nova), situacao_atual=atual.situacao.value
            ) from None
        if linha is not None:
            return _solicitacao(linha)
        atual = self._obter_existente(solicitacao_id)
        raise TransicaoInvalida(MSG_VERSAO_DESATUALIZADA, situacao_atual=atual.situacao.value)

    def _obter_existente(self, solicitacao_id: UUID) -> Solicitacao:
        atual = self.obter(solicitacao_id)
        if atual is None:
            raise NaoEncontrado("Solicitação não encontrada.")
        return atual


def _solicitacao(linha: dict[str, Any]) -> Solicitacao:
    return Solicitacao(
        id=linha["id"],
        usuario_id=linha["usuario_id"],
        situacao=SituacaoSolicitacao(linha["situacao"]),
        versao=linha["versao"],
    )


class _HistoricoPostgres:
    def __init__(self, conn: Conexao) -> None:
        self._conn = conn

    def registrar(self, registro: RegistroHistorico) -> None:
        self._conn.execute(
            """
            INSERT INTO app.historico_situacao (solicitacao_id, de, para, ator_id, ator_papel, motivo,
                automatica, correlation_id, ocorrido_em)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                registro.solicitacao_id,
                registro.de.value,
                registro.para.value,
                registro.ator_id,
                registro.ator_papel,
                registro.motivo,
                registro.automatica,
                registro.correlation_id,
                registro.ocorrido_em,
            ),
        )

    def listar(self, solicitacao_id: UUID) -> list[RegistroHistorico]:
        """Só as mudanças (``de`` preenchido): o recebimento não é transição, como na memória."""
        linhas = self._conn.execute(
            "SELECT solicitacao_id, de, para, ator_id, ator_papel, motivo, automatica, correlation_id, "
            "ocorrido_em FROM app.historico_situacao WHERE solicitacao_id = %s AND de IS NOT NULL "
            "ORDER BY id",
            (solicitacao_id,),
        ).fetchall()
        return [
            RegistroHistorico(
                solicitacao_id=linha["solicitacao_id"],
                de=SituacaoSolicitacao(linha["de"]),
                para=SituacaoSolicitacao(linha["para"]),
                ator_id=linha["ator_id"],
                ator_papel=linha["ator_papel"],
                motivo=linha["motivo"],
                automatica=linha["automatica"],
                correlation_id=linha["correlation_id"],
                ocorrido_em=linha["ocorrido_em"],
            )
            for linha in linhas
        ]


class _AuditoriaPostgres:
    def __init__(self, conn: Conexao) -> None:
        self._conn = conn

    def ultimo(self) -> EventoAuditoria | None:
        return ultimo_evento(self._conn)

    def anexar(self, evento: EventoAuditoria) -> None:
        inserir_evento(self._conn, evento)

    def listar(self) -> list[EventoAuditoria]:
        linhas = self._conn.execute(_SELECT_EVENTOS + "ORDER BY sequencia").fetchall()
        return [_evento(linha) for linha in linhas]


# ---------------------------------------------------------------- unidade de trabalho
class UnidadeDeTrabalhoPostgres:
    """Uma conexão e uma transação do Postgres (papel ``seplag_app``) por unidade.

    Uso igual ao da memória::

        maquina = MaquinaEstados(lambda: UnidadeDeTrabalhoPostgres(banco), publicar)

    ``conexao`` fica exposta para quem precisa gravar na mesma transação (o ``Publicador`` da
    revisão, #31).
    """

    def __init__(self, banco: Banco) -> None:
        self._banco = banco
        self._ativa = False

    @property
    def conexao(self) -> Conexao:
        """Conexão da transação em curso (só dentro do bloco ``with``)."""
        if not self._ativa:
            raise RuntimeError("unidade de trabalho fora do bloco with ou já encerrada")
        return self._conn

    def __enter__(self) -> Self:
        self._gerenciador = self._banco.transacao()
        self._conn = self._gerenciador.__enter__()
        self.solicitacoes: RepositorioSolicitacao = _SolicitacoesPostgres(self._conn)
        self.historico: RepositorioHistorico = _HistoricoPostgres(self._conn)
        self.auditoria: RepositorioAuditoria = _AuditoriaPostgres(self._conn)
        self._ativa = True
        return self

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        erro: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._ativa:
            self.rollback()
        self._gerenciador.__exit__(tipo, erro, tb)

    def commit(self) -> None:
        if not self._ativa:
            raise RuntimeError("unidade de trabalho já encerrada")
        self._conn.commit()
        self._ativa = False

    def rollback(self) -> None:
        if self._ativa:
            self._conn.rollback()
        self._ativa = False
