"""Persistência Postgres das conversas do chat (#30), sobre a migração ``V202612121802``.

Implementa :class:`~seplag_ia.dominio.conversas.RepositorioConversas` com o mesmo comportamento da
memória. Toda consulta filtra pelo dono no SQL (``c.usuario_id = %(usuario)s``): conversa de outro
usuário nem chega ao Python. Título, resumo e conteúdo chegam e saem **cifrados** (``*_cifrado``).

* ``registrar_troca`` roda numa transação só: ``UPDATE app.conversa`` (trava a linha e confere o
  dono; título com ``COALESCE``, então só grava se vazio), duas linhas em ``app.mensagem`` (a
  ``ordem`` por identidade garante pergunta antes da resposta), ``app.citacao`` e o vínculo
  ``app.anexo.mensagem_id`` (só anexos do próprio usuário).
* ``atualizado_em`` é mantido pelo *trigger* ``app.definir_atualizado_em``.
* Exclusão: ``ON DELETE CASCADE`` leva mensagens e citações; o anexo fica, com ``mensagem_id`` nulo.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any
from uuid import UUID

from seplag_ia.core.banco import Banco, Conexao
from seplag_ia.dominio.conversas import CitacaoRegistro, RegistroConversa, RegistroMensagem, TrocaRegistro

_SELECT_CONVERSA = """
SELECT c.id, c.usuario_id, c.titulo_cifrado, c.tags, c.resumo_cifrado, c.fixada, c.arquivada,
       c.criado_em, c.atualizado_em
FROM app.conversa c
"""

_FILTRO_CONVERSAS = "WHERE c.usuario_id = %(usuario)s AND c.arquivada = %(arquivadas)s\n"
_CONTAR_CONVERSAS = """
SELECT count(*) AS total FROM app.conversa c
WHERE c.usuario_id = %(usuario)s AND c.arquivada = %(arquivadas)s
"""
_PAGINA_CONVERSAS = (
    _SELECT_CONVERSA
    + _FILTRO_CONVERSAS
    + "ORDER BY c.fixada DESC, c.atualizado_em DESC, c.id DESC LIMIT %(limite)s OFFSET %(deslocamento)s"
)

_SELECT_MENSAGEM = """
SELECT m.id, m.conversa_id, m.papel, m.conteudo_cifrado, m.tags, m.teve_evidencia, m.oferta_solicitacao,
       m.bloqueada_por_guardrail, m.resposta_do_sistema, m.criado_em
FROM app.mensagem m
JOIN app.conversa c ON c.id = m.conversa_id
WHERE m.conversa_id = %(conversa)s AND c.usuario_id = %(usuario)s
ORDER BY m.ordem
"""


def _bytes(valor: Any) -> bytes | None:
    return bytes(valor) if valor is not None else None


def _conversa(linha: Mapping[str, Any]) -> RegistroConversa:
    return RegistroConversa(
        id=linha["id"],
        usuario_id=linha["usuario_id"],
        titulo_cifrado=_bytes(linha["titulo_cifrado"]),
        tags=tuple(linha["tags"] or ()),
        resumo_cifrado=_bytes(linha["resumo_cifrado"]),
        fixada=linha["fixada"],
        arquivada=linha["arquivada"],
        criada_em=linha["criado_em"],
        atualizada_em=linha["atualizado_em"],
    )


def _citacao(linha: Mapping[str, Any]) -> CitacaoRegistro:
    return CitacaoRegistro(
        indice=linha["indice"],
        documento_id=linha["documento_id"],
        chunk_id=linha["chunk_id"],
        titulo=linha["titulo"],
        url=linha["url"],
        trecho=linha["trecho"],
        pagina=linha["pagina"],
        data_acesso=linha["data_acesso"],
        revogado=linha["revogado"],
    )


class RepositorioConversasPostgres:
    """Implementa :class:`RepositorioConversas` sobre ``app.conversa``, ``app.mensagem`` e ``app.citacao``.

    Args:
        banco: fábrica de transações (papel ``seplag_app``).
    """

    def __init__(self, banco: Banco) -> None:
        self.banco = banco

    def criar(self, conversa: RegistroConversa) -> None:
        with self.banco.transacao() as conn:
            conn.execute(
                "INSERT INTO app.conversa (id, usuario_id, titulo_cifrado, tags, resumo_cifrado, fixada, "
                "arquivada, criado_em, atualizado_em) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    conversa.id,
                    conversa.usuario_id,
                    conversa.titulo_cifrado,
                    list(conversa.tags),
                    conversa.resumo_cifrado,
                    conversa.fixada,
                    conversa.arquivada,
                    conversa.criada_em,
                    conversa.atualizada_em,
                ),
            )

    def obter(self, usuario_id: UUID, conversa_id: UUID) -> RegistroConversa | None:
        with self.banco.transacao() as conn:
            linha = conn.execute(
                _SELECT_CONVERSA + "WHERE c.id = %s AND c.usuario_id = %s", (conversa_id, usuario_id)
            ).fetchone()
        return _conversa(linha) if linha else None

    def listar(
        self, usuario_id: UUID, arquivadas: bool, limite: int, deslocamento: int
    ) -> tuple[list[RegistroConversa], int]:
        params = {
            "usuario": usuario_id,
            "arquivadas": arquivadas,
            "limite": limite,
            "deslocamento": deslocamento,
        }
        with self.banco.transacao() as conn:
            total = conn.execute(_CONTAR_CONVERSAS, params).fetchone()
            linhas = conn.execute(
                _PAGINA_CONVERSAS,
                params,
            ).fetchall()
        return [_conversa(linha) for linha in linhas], total["total"] if total else 0

    def excluir(self, usuario_id: UUID, conversa_id: UUID) -> bool:
        with self.banco.transacao() as conn:
            apagadas = conn.execute(
                "DELETE FROM app.conversa WHERE id = %s AND usuario_id = %s", (conversa_id, usuario_id)
            ).rowcount
        return apagadas > 0

    def mensagens(
        self, usuario_id: UUID, conversa_id: UUID, limite: int | None, deslocamento: int
    ) -> tuple[list[RegistroMensagem], int]:
        params = {
            "usuario": usuario_id,
            "conversa": conversa_id,
            "limite": limite,
            "deslocamento": deslocamento,
        }
        with self.banco.transacao() as conn:
            total = conn.execute(
                "SELECT count(*) AS total FROM app.mensagem m JOIN app.conversa c ON c.id = m.conversa_id "
                "WHERE m.conversa_id = %(conversa)s AND c.usuario_id = %(usuario)s",
                params,
            ).fetchone()
            linhas = conn.execute(
                _SELECT_MENSAGEM + " LIMIT %(limite)s OFFSET %(deslocamento)s", params
            ).fetchall()
            ids = [linha["id"] for linha in linhas]
            citacoes = self._citacoes(conn, ids)
            anexos = self._anexos(conn, ids, usuario_id)
        mensagens = [
            RegistroMensagem(
                id=linha["id"],
                conversa_id=linha["conversa_id"],
                papel=linha["papel"],
                conteudo_cifrado=bytes(linha["conteudo_cifrado"]),
                tags=tuple(linha["tags"] or ()),
                criada_em=linha["criado_em"],
                teve_evidencia=linha["teve_evidencia"],
                oferta_solicitacao=linha["oferta_solicitacao"],
                bloqueada_por_guardrail=linha["bloqueada_por_guardrail"],
                citacoes=tuple(citacoes.get(linha["id"], ())),
                anexo_ids=tuple(anexos.get(linha["id"], ())),
                resposta_do_sistema=linha["resposta_do_sistema"],
            )
            for linha in linhas
        ]
        return mensagens, total["total"] if total else 0

    @staticmethod
    def _citacoes(conn: Conexao, ids: Sequence[UUID]) -> dict[UUID, list[CitacaoRegistro]]:
        por_mensagem: dict[UUID, list[CitacaoRegistro]] = {}
        if not ids:
            return por_mensagem
        linhas = conn.execute(
            "SELECT mensagem_id, indice, documento_id, chunk_id, titulo, url, trecho, pagina, data_acesso, "
            "revogado "
            "FROM app.citacao WHERE mensagem_id = ANY(%s) ORDER BY mensagem_id, indice",
            (list(ids),),
        ).fetchall()
        for linha in linhas:
            por_mensagem.setdefault(linha["mensagem_id"], []).append(_citacao(linha))
        return por_mensagem

    @staticmethod
    def _anexos(conn: Conexao, ids: Sequence[UUID], usuario_id: UUID) -> dict[UUID, list[UUID]]:
        por_mensagem: dict[UUID, list[UUID]] = {}
        if not ids:
            return por_mensagem
        linhas = conn.execute(
            "SELECT mensagem_id, id FROM app.anexo WHERE mensagem_id = ANY(%s) AND usuario_id = %s "
            "ORDER BY criado_em, id",
            (list(ids), usuario_id),
        ).fetchall()
        for linha in linhas:
            por_mensagem.setdefault(linha["mensagem_id"], []).append(linha["id"])
        return por_mensagem

    def registrar_troca(self, troca: TrocaRegistro) -> bool:
        with self.banco.transacao() as conn:
            atualizada = conn.execute(
                "UPDATE app.conversa SET titulo_cifrado = COALESCE(titulo_cifrado, %s), "
                "resumo_cifrado = COALESCE(%s, resumo_cifrado) WHERE id = %s AND usuario_id = %s",
                (troca.titulo_cifrado, troca.resumo_cifrado, troca.conversa_id, troca.usuario_id),
            ).rowcount
            if atualizada == 0:
                return False
            for mensagem in (troca.pergunta, troca.resposta):
                self._inserir_mensagem(conn, mensagem)
            if troca.pergunta.anexo_ids:
                conn.execute(
                    "UPDATE app.anexo SET mensagem_id = %s WHERE id = ANY(%s) AND usuario_id = %s",
                    (troca.pergunta.id, list(troca.pergunta.anexo_ids), troca.usuario_id),
                )
        return True

    @staticmethod
    def _inserir_mensagem(conn: Conexao, m: RegistroMensagem) -> None:
        conn.execute(
            "INSERT INTO app.mensagem (id, conversa_id, papel, conteudo_cifrado, tags, teve_evidencia, "
            "oferta_solicitacao, bloqueada_por_guardrail, resposta_do_sistema, criado_em) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (
                m.id,
                m.conversa_id,
                m.papel,
                m.conteudo_cifrado,
                list(m.tags),
                m.teve_evidencia,
                m.oferta_solicitacao,
                m.bloqueada_por_guardrail,
                m.resposta_do_sistema,
                m.criada_em,
            ),
        )
        for c in m.citacoes:
            conn.execute(
                "INSERT INTO app.citacao (mensagem_id, indice, documento_id, chunk_id, titulo, url, trecho, "
                "pagina, data_acesso, revogado) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    m.id,
                    c.indice,
                    c.documento_id,
                    c.chunk_id,
                    c.titulo,
                    c.url,
                    c.trecho,
                    c.pagina,
                    c.data_acesso,
                    c.revogado,
                ),
            )
