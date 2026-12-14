"""Relatório gerencial no Postgres (#34), sobre a migração ``V202612121803`` (#86).

:class:`UnidadeDeTrabalhoRelatoriosPostgres` é a
:class:`~seplag_ia.dominio.repositorios_postgres.UnidadeDeTrabalhoPostgres` (transação única e
cadeia de auditoria com *advisory lock*) com o repositório ``relatorios``, que grava pela mesma
conexão em ``app.relatorio_gerencial``, ``app.relatorio_versao``, ``app.revisao``
(``alvo_tipo = relatorio_gerencial``) e ``app.idempotencia``.

O banco repete as regras do domínio por *trigger*: relatório nasce em ``aguardando_revisao``,
transição só pela ``app.transicao_relatorio_permitida``, aprovado não aceita versão nova. Essas
recusas viram ``TransicaoInvalida`` (409); versão duplicada vira ``VersaoDesatualizada``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any, Self
from uuid import UUID

from psycopg import errors
from psycopg.types.json import Jsonb

from seplag_ia.core.banco import Conexao
from seplag_ia.core.erros import NaoEncontrado, TransicaoInvalida, VersaoDesatualizada
from seplag_ia.dominio.estados import SituacaoRelatorio
from seplag_ia.dominio.relatorios_memoria import MSG_APROVADO_CONGELADO, MSG_CONCORRENTE
from seplag_ia.dominio.relatorios_portas import (
    ChaveRelatorio,
    ChaveUsada,
    DecisaoRelatorio,
    FiltrosRelatorio,
    RelatorioRegistro,
    RepositorioRelatorios,
    Snapshot,
    VersaoRelatorio,
)
from seplag_ia.dominio.repositorios_postgres import UnidadeDeTrabalhoPostgres
from seplag_ia.dominio.revisao_portas import Decisao, OrigemVersao

ALVO_RELATORIO = "relatorio_gerencial"

_SELECT_RELATORIO = (
    "SELECT id, situacao, periodo_inicio, periodo_fim, filtros, versao_atual, versao, criado_por, criado_em "
    "FROM app.relatorio_gerencial "
)
_SELECT_VERSAO = (
    "SELECT relatorio_id, versao, origem, editado_por, texto_markdown, snapshot, versao_dados, "
    "indicadores_usados, alertas, modelo, prompt_versao, criado_em FROM app.relatorio_versao "
)


def _relatorio(linha: Mapping[str, Any]) -> RelatorioRegistro:
    filtros = linha["filtros"] or {}
    return RelatorioRegistro(
        id=linha["id"],
        situacao=SituacaoRelatorio(linha["situacao"]),
        filtros=FiltrosRelatorio(
            linha["periodo_inicio"],
            linha["periodo_fim"],
            tuple(filtros.get("servicos") or ()),
            tuple(filtros.get("situacoes") or ()),
        ),
        versao_atual=linha["versao_atual"],
        criado_por=linha["criado_por"],
        criado_em=linha["criado_em"],
        versao_linha=linha["versao"],
    )


def _versao(linha: Mapping[str, Any]) -> VersaoRelatorio:
    return VersaoRelatorio(
        relatorio_id=linha["relatorio_id"],
        versao=linha["versao"],
        origem=OrigemVersao(linha["origem"]),
        editado_por=linha["editado_por"],
        texto_markdown=linha["texto_markdown"],
        snapshot=Snapshot(linha["snapshot"], linha["versao_dados"]),
        indicadores_usados=tuple(linha["indicadores_usados"] or ()),
        alertas=tuple(linha["alertas"] or ()),
        modelo=linha["modelo"],
        prompt_versao=linha["prompt_versao"],
        criada_em=linha["criado_em"],
    )


def _filtros_json(filtros: FiltrosRelatorio) -> Jsonb:
    """Só serviços e situações: o período tem colunas próprias."""
    return Jsonb({"servicos": list(filtros.servicos), "situacoes": list(filtros.situacoes)})


class RelatoriosPostgres:
    """Implementa :class:`~seplag_ia.dominio.relatorios_portas.RepositorioRelatorios` numa conexão aberta."""

    def __init__(self, conn: Conexao) -> None:
        self._conn = conn

    def travar(self, relatorio_id: UUID) -> RelatorioRegistro:
        linha = self._conn.execute(_SELECT_RELATORIO + "WHERE id = %s FOR UPDATE", (relatorio_id,)).fetchone()
        if linha is None:
            raise NaoEncontrado("Relatório não encontrado.")
        return _relatorio(linha)

    def obter(self, relatorio_id: UUID) -> RelatorioRegistro | None:
        linha = self._conn.execute(_SELECT_RELATORIO + "WHERE id = %s", (relatorio_id,)).fetchone()
        return _relatorio(linha) if linha else None

    def listar(self, situacao: SituacaoRelatorio | None) -> list[RelatorioRegistro]:
        linhas = self._conn.execute(
            _SELECT_RELATORIO
            + "WHERE (%(s)s::text IS NULL OR situacao::text = %(s)s) ORDER BY criado_em DESC, id DESC",
            {"s": situacao.value if situacao else None},
        ).fetchall()
        return [_relatorio(linha) for linha in linhas]

    def inserir(self, relatorio: RelatorioRegistro) -> None:
        try:
            with self._conn.transaction():
                self._conn.execute(
                    "INSERT INTO app.relatorio_gerencial (id, situacao, periodo_inicio, periodo_fim, "
                    "filtros, versao_atual, criado_por, criado_em, atualizado_em) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        relatorio.id,
                        relatorio.situacao.value,
                        relatorio.filtros.inicio,
                        relatorio.filtros.fim,
                        _filtros_json(relatorio.filtros),
                        relatorio.versao_atual,
                        relatorio.criado_por,
                        relatorio.criado_em,
                        relatorio.criado_em,
                    ),
                )
        except errors.CheckViolation:
            raise TransicaoInvalida(
                "O relatório precisa começar aguardando revisão.", situacao_atual=relatorio.situacao.value
            ) from None

    def atualizar(
        self, relatorio_id: UUID, situacao: SituacaoRelatorio, versao_atual: int, versao_linha_esperada: int
    ) -> RelatorioRegistro:
        try:
            with self._conn.transaction():
                linha = self._conn.execute(
                    "UPDATE app.relatorio_gerencial SET situacao = %s, versao_atual = %s, "
                    "versao = versao + 1 "
                    "WHERE id = %s AND versao = %s RETURNING id",
                    (situacao.value, versao_atual, relatorio_id, versao_linha_esperada),
                ).fetchone()
        except errors.CheckViolation:
            atual = self.travar(relatorio_id)
            raise TransicaoInvalida(
                f'O relatório está em "{atual.situacao.value}" e não pode ir para "{situacao.value}".',
                situacao_atual=atual.situacao.value,
            ) from None
        if linha is None:
            atual = self.travar(relatorio_id)
            raise TransicaoInvalida(MSG_CONCORRENTE, situacao_atual=atual.situacao.value)
        return self.travar(relatorio_id)

    def versoes(self, relatorio_id: UUID) -> list[VersaoRelatorio]:
        linhas = self._conn.execute(
            _SELECT_VERSAO + "WHERE relatorio_id = %s ORDER BY versao", (relatorio_id,)
        ).fetchall()
        return [_versao(linha) for linha in linhas]

    def inserir_versao(self, versao: VersaoRelatorio) -> None:
        try:
            with self._conn.transaction():
                self._conn.execute(
                    "INSERT INTO app.relatorio_versao (relatorio_id, versao, origem, editado_por, "
                    "texto_markdown, snapshot, versao_dados, indicadores_usados, alertas, modelo, "
                    "prompt_versao, criado_em) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                    (
                        versao.relatorio_id,
                        versao.versao,
                        versao.origem.value,
                        versao.editado_por,
                        versao.texto_markdown,
                        Jsonb(dict(versao.snapshot.conteudo)),
                        versao.snapshot.versao_dados,
                        list(versao.indicadores_usados),
                        list(versao.alertas),
                        versao.modelo,
                        versao.prompt_versao,
                        versao.criada_em,
                    ),
                )
        except errors.UniqueViolation:
            raise VersaoDesatualizada(MSG_CONCORRENTE, versao_atual=versao.versao - 1) from None
        except errors.CheckViolation:
            raise TransicaoInvalida(
                MSG_APROVADO_CONGELADO, situacao_atual=SituacaoRelatorio.APROVADO.value
            ) from None

    def registrar_decisao(self, decisao: DecisaoRelatorio) -> None:
        self._conn.execute(
            "INSERT INTO app.revisao (alvo_tipo, alvo_id, versao, decisao, revisor_id, justificativa, "
            "decidido_em) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            (
                ALVO_RELATORIO,
                decisao.relatorio_id,
                decisao.versao,
                decisao.decisao.value,
                decisao.revisor_id,
                decisao.justificativa,
                decisao.decidida_em,
            ),
        )

    def decisoes(self, relatorio_id: UUID) -> list[DecisaoRelatorio]:
        linhas = self._conn.execute(
            "SELECT alvo_id, versao, decisao, revisor_id, justificativa, decidido_em FROM app.revisao "
            "WHERE alvo_tipo = %s AND alvo_id = %s ORDER BY decidido_em, id",
            (ALVO_RELATORIO, relatorio_id),
        ).fetchall()
        return [
            DecisaoRelatorio(
                relatorio_id=linha["alvo_id"],
                versao=linha["versao"],
                decisao=Decisao(linha["decisao"]),
                revisor_id=linha["revisor_id"],
                justificativa=linha["justificativa"],
                decidida_em=linha["decidido_em"],
            )
            for linha in linhas
        ]

    def reservar_chave(self, chave: ChaveRelatorio, agora: datetime) -> ChaveUsada | None:
        inserida = self._conn.execute(
            "INSERT INTO app.idempotencia (usuario_id, operacao, chave, corpo_hash, criado_em) "
            "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (usuario_id, operacao, chave) DO NOTHING",
            (chave.usuario_id, chave.operacao, chave.chave, chave.corpo_hash, agora),
        ).rowcount
        if inserida:
            return None
        linha = self._conn.execute(
            "SELECT corpo_hash, recurso_id FROM app.idempotencia "
            "WHERE usuario_id = %s AND operacao = %s AND chave = %s",
            (chave.usuario_id, chave.operacao, chave.chave),
        ).fetchone()
        return ChaveUsada(linha["corpo_hash"], linha["recurso_id"])

    def vincular_chave(self, chave: ChaveRelatorio, relatorio_id: UUID) -> None:
        self._conn.execute(
            "UPDATE app.idempotencia SET recurso_id = %s "
            "WHERE usuario_id = %s AND operacao = %s AND chave = %s",
            (relatorio_id, chave.usuario_id, chave.operacao, chave.chave),
        )

    def liberar_chave(self, chave: ChaveRelatorio) -> None:
        self._conn.execute(
            "DELETE FROM app.idempotencia WHERE usuario_id = %s AND operacao = %s AND chave = %s "
            "AND recurso_id IS NULL",
            (chave.usuario_id, chave.operacao, chave.chave),
        )

    def nomes(self, usuario_ids: Iterable[UUID]) -> dict[UUID, str]:
        ids = list(usuario_ids)
        if not ids:
            return {}
        linhas = self._conn.execute(
            "SELECT id, nome_exibicao FROM app.usuario WHERE id = ANY(%s)", (ids,)
        ).fetchall()
        return {linha["id"]: linha["nome_exibicao"] for linha in linhas if linha["nome_exibicao"]}


class UnidadeDeTrabalhoRelatoriosPostgres(UnidadeDeTrabalhoPostgres):
    """:class:`UnidadeDeTrabalhoPostgres` com ``relatorios`` gravando pela mesma ``conexao``."""

    def __enter__(self) -> Self:
        super().__enter__()
        self.relatorios: RepositorioRelatorios = RelatoriosPostgres(self.conexao)
        return self
