"""Revisão no Postgres (#31), sobre a migração ``V202612121803`` (#86).

:class:`UnidadeDeTrabalhoRevisaoPostgres` é a
:class:`~seplag_ia.dominio.repositorios_postgres.UnidadeDeTrabalhoPostgres` da máquina de estados
com o repositório ``revisao``, que grava **pela mesma conexão** (``uow.conexao``): versões em
``app.dicionario_resposta``, decisões em ``app.revisao``, pedidos em ``app.pedido_complementacao``,
publicação (``publicado_em``) e outbox (``app.notificacao``). Tudo vale só no ``commit()``.

O banco protege a versão gravada (*trigger* ``app.proteger_dicionario``): não nasce aprovada nem
publicada, não muda de conteúdo e só é aprovada a partir de ``aguardando_revisao``. Essas recusas e
a versão duplicada (``UNIQUE (solicitacao_id, versao)``) viram os erros do domínio (409).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any, Self
from uuid import UUID

from psycopg import errors
from psycopg.types.json import Jsonb

from seplag_ia.core.banco import Banco, Conexao
from seplag_ia.core.erros import NaoEncontrado, TransicaoInvalida, VersaoDesatualizada
from seplag_ia.core.seguranca.cifragem import Cifrador
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.repositorios_postgres import UnidadeDeTrabalhoPostgres
from seplag_ia.dominio.revisao_memoria import MSG_VERSAO_CONCORRENTE
from seplag_ia.dominio.revisao_portas import (
    Decisao,
    DecisaoRegistrada,
    ItemFilaRegistro,
    NotificacaoNova,
    OrigemVersao,
    RepositorioRevisao,
    VersaoDicionario,
)
from seplag_ia.dominio.solicitacoes_modelos import PedidoComplementacaoRegistrado

ALVO_DICIONARIO = "dicionario_resposta"
MSG_VERSAO_PROTEGIDA = "Esta versão da resposta não pode mais ser alterada. Crie outra versão."

_SELECT_VERSAO = (
    "SELECT id, solicitacao_id, versao, conteudo, origem, editado_por, situacao, criado_em, publicado_em "
    "FROM app.dicionario_resposta "
)

_FILA = """
SELECT s.id, s.protocolo, s.servico_codigo, s.situacao, s.criado_em,
       u.nome_exibicao AS solicitante_nome, r.nome_exibicao AS responsavel_nome,
       (SELECT d.conteudo -> 'alertas' FROM app.dicionario_resposta d
         WHERE d.solicitacao_id = s.id ORDER BY d.versao DESC LIMIT 1) AS alertas
FROM app.solicitacao s
JOIN app.usuario u ON u.id = s.usuario_id
LEFT JOIN app.usuario r ON r.id = s.responsavel_id
WHERE s.situacao::text = ANY(%(situacoes)s)
  AND (%(servicos)s::text[] IS NULL OR s.servico_codigo::text = ANY(%(servicos)s))
  AND (%(responsavel)s::uuid IS NULL OR s.responsavel_id = %(responsavel)s)
ORDER BY s.criado_em, s.protocolo
"""


def _versao(linha: Mapping[str, Any]) -> VersaoDicionario:
    return VersaoDicionario(
        id=linha["id"],
        solicitacao_id=linha["solicitacao_id"],
        versao=linha["versao"],
        conteudo=linha["conteudo"],
        origem=OrigemVersao(linha["origem"]),
        editado_por=linha["editado_por"],
        situacao=SituacaoSolicitacao(linha["situacao"]),
        criada_em=linha["criado_em"],
        publicada_em=linha["publicado_em"],
    )


class RevisaoPostgres:
    """Implementa :class:`~seplag_ia.dominio.revisao_portas.RepositorioRevisao` numa conexão aberta."""

    def __init__(self, conn: Conexao, cifrador: Cifrador) -> None:
        self._conn = conn
        self._cifrador = cifrador

    def travar(self, solicitacao_id: UUID) -> None:
        linha = self._conn.execute(
            "SELECT id FROM app.solicitacao WHERE id = %s FOR UPDATE", (solicitacao_id,)
        ).fetchone()
        if linha is None:
            raise NaoEncontrado("Solicitação não encontrada.")

    def versoes(self, solicitacao_id: UUID) -> list[VersaoDicionario]:
        linhas = self._conn.execute(
            _SELECT_VERSAO + "WHERE solicitacao_id = %s ORDER BY versao", (solicitacao_id,)
        ).fetchall()
        return [_versao(linha) for linha in linhas]

    def versao_atual(self, solicitacao_id: UUID) -> VersaoDicionario | None:
        linha = self._conn.execute(
            _SELECT_VERSAO + "WHERE solicitacao_id = %s ORDER BY versao DESC LIMIT 1", (solicitacao_id,)
        ).fetchone()
        return _versao(linha) if linha else None

    def inserir_versao(self, versao: VersaoDicionario) -> None:
        try:
            with self._conn.transaction():
                self._conn.execute(
                    "INSERT INTO app.dicionario_resposta (id, solicitacao_id, versao, conteudo, origem, "
                    "editado_por, situacao, criado_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        versao.id,
                        versao.solicitacao_id,
                        versao.versao,
                        Jsonb(dict(versao.conteudo)),
                        versao.origem.value,
                        versao.editado_por,
                        versao.situacao.value,
                        versao.criada_em,
                    ),
                )
        except errors.UniqueViolation:
            atual = self.versao_atual(versao.solicitacao_id)
            raise VersaoDesatualizada(
                MSG_VERSAO_CONCORRENTE, versao_atual=atual.versao if atual else versao.versao
            ) from None
        except errors.CheckViolation:
            raise TransicaoInvalida(MSG_VERSAO_PROTEGIDA, situacao_atual=versao.situacao.value) from None

    def marcar_versao(
        self,
        solicitacao_id: UUID,
        versao: int,
        situacao: SituacaoSolicitacao,
        publicada_em: datetime | None = None,
    ) -> None:
        try:
            with self._conn.transaction():
                linha = self._conn.execute(
                    "UPDATE app.dicionario_resposta SET situacao = %s, "
                    "publicado_em = COALESCE(publicado_em, %s) "
                    "WHERE solicitacao_id = %s AND versao = %s RETURNING id",
                    (situacao.value, publicada_em, solicitacao_id, versao),
                ).fetchone()
        except errors.CheckViolation:
            raise TransicaoInvalida(MSG_VERSAO_PROTEGIDA, situacao_atual=situacao.value) from None
        if linha is None:
            raise NaoEncontrado("Versão não encontrada.")

    def registrar_decisao(self, decisao: DecisaoRegistrada) -> None:
        self._conn.execute(
            "INSERT INTO app.revisao (alvo_tipo, alvo_id, versao, decisao, revisor_id, justificativa, "
            "decidido_em) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (
                ALVO_DICIONARIO,
                decisao.alvo_id,
                decisao.versao,
                decisao.decisao.value,
                decisao.revisor_id,
                decisao.justificativa,
                decisao.decidida_em,
            ),
        )

    def decisoes(self, solicitacao_id: UUID) -> list[DecisaoRegistrada]:
        linhas = self._conn.execute(
            "SELECT r.alvo_id, d.solicitacao_id, r.versao, r.decisao, r.revisor_id, r.justificativa, "
            "r.decidido_em "
            "FROM app.revisao r JOIN app.dicionario_resposta d ON d.id = r.alvo_id "
            "WHERE r.alvo_tipo = %s AND d.solicitacao_id = %s ORDER BY r.decidido_em, r.id",
            (ALVO_DICIONARIO, solicitacao_id),
        ).fetchall()
        return [
            DecisaoRegistrada(
                alvo_id=linha["alvo_id"],
                solicitacao_id=linha["solicitacao_id"],
                versao=linha["versao"],
                decisao=Decisao(linha["decisao"]),
                revisor_id=linha["revisor_id"],
                justificativa=linha["justificativa"],
                decidida_em=linha["decidido_em"],
            )
            for linha in linhas
        ]

    def registrar_pedido(self, pedido: PedidoComplementacaoRegistrado) -> None:
        mensagem = pedido.mensagem_ao_solicitante
        self._conn.execute(
            "INSERT INTO app.pedido_complementacao (solicitacao_id, pendencias, mensagem_cifrado, ator_id, "
            "registrado_em) VALUES (%s, %s, %s, %s, %s)",
            (
                pedido.solicitacao_id,
                Jsonb([{"codigo": p.codigo.value, "descricao": p.descricao} for p in pedido.pendencias]),
                self._cifrador.cifrar(mensagem) if mensagem else None,
                pedido.ator_id,
                pedido.registrado_em,
            ),
        )

    def notificar(self, notificacao: NotificacaoNova) -> None:
        self._conn.execute(
            "INSERT INTO app.notificacao (usuario_id, tipo, solicitacao_id, titulo, texto) "
            "VALUES (%s, %s, %s, %s, %s)",
            (
                notificacao.usuario_id,
                notificacao.tipo.value,
                notificacao.solicitacao_id,
                notificacao.titulo,
                notificacao.texto,
            ),
        )

    def fila(
        self,
        situacoes: frozenset[SituacaoSolicitacao],
        servicos: frozenset[str] | None,
        responsavel_id: UUID | None,
    ) -> list[ItemFilaRegistro]:
        linhas = self._conn.execute(
            _FILA,
            {
                "situacoes": sorted(s.value for s in situacoes),
                "servicos": sorted(servicos) if servicos is not None else None,
                "responsavel": responsavel_id,
            },
        ).fetchall()
        return [
            ItemFilaRegistro(
                solicitacao_id=linha["id"],
                protocolo=linha["protocolo"],
                servico=linha["servico_codigo"],
                situacao=SituacaoSolicitacao(linha["situacao"]),
                recebida_em=linha["criado_em"],
                solicitante_nome=linha["solicitante_nome"],
                responsavel_nome=linha["responsavel_nome"],
                alertas=tuple(linha["alertas"] or ()),
            )
            for linha in linhas
        ]

    def nomes(self, usuario_ids: Iterable[UUID]) -> dict[UUID, str]:
        ids = list(usuario_ids)
        if not ids:
            return {}
        linhas = self._conn.execute(
            "SELECT id, nome_exibicao FROM app.usuario WHERE id = ANY(%s)", (ids,)
        ).fetchall()
        return {linha["id"]: linha["nome_exibicao"] for linha in linhas}


class UnidadeDeTrabalhoRevisaoPostgres(UnidadeDeTrabalhoPostgres):
    """:class:`UnidadeDeTrabalhoPostgres` com ``revisao`` gravando pela mesma ``conexao``."""

    def __init__(self, banco: Banco, cifrador: Cifrador) -> None:
        super().__init__(banco)
        self._cifrador = cifrador

    def __enter__(self) -> Self:
        super().__enter__()
        self.revisao: RepositorioRevisao = RevisaoPostgres(self.conexao, self._cifrador)
        return self
