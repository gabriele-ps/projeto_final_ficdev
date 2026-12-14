"""Repositório Postgres da autenticação (#26), sobre as tabelas da migração ``V202612121801``.

Implementa :class:`~seplag_ia.dominio.autenticacao.RepositorioAutenticacao` com as mesmas regras
de atomicidade do :class:`~seplag_ia.dominio.autenticacao.RepositorioMemoria`: cada método é uma
transação, e as operações disputadas são um ``UPDATE ... WHERE <condição> RETURNING``.

Tabelas: ``app.usuario``, ``app.usuario_papel``, ``app.consentimento``, ``app.papel_permissao``,
``app.sessao``, ``app.refresh_token``, ``app.otp`` e ``app.limite_requisicao``.

Dados pessoais (RNF-SEG-05): nome, CPF e e-mail só **cifrados** (``*_cifrado``, pelo
:class:`~seplag_ia.core.seguranca.cifragem.Cifrador`). A busca por CPF e e-mail usa o HMAC-SHA256
(``cpf_hmac``/``email_hmac``) com uma chave própria, nunca o valor em claro.

Desafios fictícios (``app.otp.ficticio``, ``usuario_id`` nulo) não são lidos aqui: o domínio
atual não os grava (o cadastro repetido só reserva a janela de reenvio).

As janelas de limite (``app.limite_requisicao``) guardam só o início; o fim é ``início +
intervalo`` informado pelo domínio. Cada chave é serializada por ``pg_advisory_xact_lock``.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from psycopg import errors

from seplag_ia.core.banco import Banco, Conexao
from seplag_ia.core.seguranca.cifragem import Cifrador
from seplag_ia.dominio.autenticacao import (
    MAX_REENVIOS,
    MAX_TENTATIVAS_CODIGO,
    Desafio,
    Finalidade,
    RegistroRefresh,
    Sessao,
    Usuario,
    UsuarioDuplicado,
)

_INSERIR_OTP = """
INSERT INTO app.otp (id, usuario_id, finalidade, codigo_hmac, criado_em, enviado_em, expira_em, tentativas,
    reenvios, usado_em)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
_SELECT_OTP = """
SELECT id, usuario_id, finalidade, codigo_hmac, criado_em, enviado_em, expira_em, tentativas, reenvios,
    usado_em
FROM app.otp WHERE id = %s AND NOT ficticio
"""
_RESERVAR_TENTATIVA = """
UPDATE app.otp SET tentativas = tentativas + 1
WHERE id = %s AND NOT ficticio AND finalidade = %s AND usado_em IS NULL AND %s < expira_em
  AND tentativas < %s
RETURNING id, usuario_id, finalidade, codigo_hmac, criado_em, enviado_em, expira_em, tentativas, reenvios,
    usado_em
"""

_SELECT_USUARIO = """
SELECT u.id, u.nome_cifrado, u.cpf_cifrado, u.email_cifrado, u.senha_hash, u.status, u.falhas_login,
       u.bloqueado_ate, u.ultimo_login_em, u.criado_em,
       coalesce((SELECT array_agg(p.papel::text ORDER BY p.atribuido_em, p.papel)
                 FROM app.usuario_papel p WHERE p.usuario_id = u.id), '{}') AS papeis,
       coalesce((SELECT jsonb_object_agg(c.tipo, c.versao)
                 FROM (SELECT DISTINCT ON (tipo) tipo, versao FROM app.consentimento
                       WHERE usuario_id = u.id AND revogado_em IS NULL
                       ORDER BY tipo, aceito_em DESC) c), '{}') AS aceites
FROM app.usuario u
"""


def _uuid(valor: str) -> UUID | None:
    """Id vindo de fora (token, corpo) como UUID; ``None`` se não for um UUID válido."""
    try:
        return UUID(str(valor))
    except (ValueError, TypeError, AttributeError):
        return None


class RepositorioAutenticacaoPostgres:
    """:class:`~seplag_ia.dominio.autenticacao.RepositorioAutenticacao` no Postgres.

    Args:
        banco: fábrica de transações (papel ``seplag_app``).
        cifrador: cifra nome, CPF e e-mail antes de gravar.
        chave_hmac: chave do HMAC de busca de CPF e e-mail (32 bytes ou mais).
    """

    def __init__(self, banco: Banco, cifrador: Cifrador, chave_hmac: bytes) -> None:
        if len(chave_hmac) < 32:
            raise ValueError("a chave do HMAC precisa de ao menos 32 bytes")
        self.banco = banco
        self.cifrador = cifrador
        self._chave_hmac = chave_hmac

    # ----------------------------------------------------------------- auxiliares
    def _hmac(self, valor: str) -> str:
        return hmac.new(self._chave_hmac, valor.encode("utf-8"), hashlib.sha256).hexdigest()

    def _cifrar(self, valor: str | None) -> bytes | None:
        return self.cifrador.cifrar(valor) if valor else None

    def _decifrar(self, valor: bytes | None) -> str | None:
        return self.cifrador.decifrar(bytes(valor)) if valor is not None else None

    def _usuario(self, linha: dict[str, Any] | None) -> Usuario | None:
        if linha is None:
            return None
        return Usuario(
            id=str(linha["id"]),
            nome=self._decifrar(linha["nome_cifrado"]) or "",
            cpf=self._decifrar(linha["cpf_cifrado"]),
            email=self._decifrar(linha["email_cifrado"]) or "",
            senha_hash=linha["senha_hash"],
            criado_em=linha["criado_em"],
            status=linha["status"],
            papeis=list(linha["papeis"]),
            falhas_login=linha["falhas_login"],
            bloqueado_ate=linha["bloqueado_ate"],
            ultimo_login_em=linha["ultimo_login_em"],
            aceites=dict(linha["aceites"]),
        )

    def _buscar_usuario(self, condicao: str, valor: object) -> Usuario | None:
        with self.banco.transacao() as conn:
            linha = conn.execute(_SELECT_USUARIO + f"WHERE {condicao} = %s", (valor,)).fetchone()
        return self._usuario(linha)

    @staticmethod
    def _desafio(linha: dict[str, Any] | None) -> Desafio | None:
        if linha is None:
            return None
        return Desafio(
            id=str(linha["id"]),
            usuario_id=str(linha["usuario_id"]),
            finalidade=linha["finalidade"],
            codigo_hmac=linha["codigo_hmac"],
            criado_em=linha["criado_em"],
            enviado_em=linha["enviado_em"] or linha["criado_em"],
            expira_em=linha["expira_em"],
            tentativas=linha["tentativas"],
            reenvios=linha["reenvios"],
            usado_em=linha["usado_em"],
        )

    # ----------------------------------------------------------------- usuários
    def inserir_usuario(self, usuario: Usuario) -> None:
        """Grava conta, papéis e aceites numa transação. CPF/e-mail repetido → ``UsuarioDuplicado``."""
        try:
            with self.banco.transacao() as conn:
                conn.execute(
                    """
                    INSERT INTO app.usuario (id, nome_cifrado, cpf_cifrado, cpf_hmac, email_cifrado,
                        email_hmac, nome_exibicao, senha_hash, status, falhas_login, bloqueado_ate,
                        ultimo_login_em, criado_em)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        usuario.id,
                        self._cifrar(usuario.nome),
                        self._cifrar(usuario.cpf),
                        self._hmac(usuario.cpf) if usuario.cpf else None,
                        self._cifrar(usuario.email),
                        self._hmac(usuario.email),
                        usuario.nome_exibicao,
                        usuario.senha_hash,
                        usuario.status,
                        usuario.falhas_login,
                        usuario.bloqueado_ate,
                        usuario.ultimo_login_em,
                        usuario.criado_em,
                    ),
                )
                for papel in usuario.papeis:
                    conn.execute(
                        "INSERT INTO app.usuario_papel (usuario_id, papel, atribuido_em) VALUES (%s, %s, %s)",
                        (usuario.id, papel, usuario.criado_em),
                    )
                for tipo, versao in usuario.aceites.items():
                    conn.execute(
                        "INSERT INTO app.consentimento (usuario_id, tipo, versao, aceito_em) "
                        "VALUES (%s, %s, %s, %s)",
                        (usuario.id, tipo, versao, usuario.criado_em),
                    )
        except errors.UniqueViolation:
            raise UsuarioDuplicado from None

    def usuario_por_id(self, usuario_id: str) -> Usuario | None:
        uid = _uuid(usuario_id)
        return self._buscar_usuario("u.id", uid) if uid else None

    def usuario_por_cpf(self, cpf: str) -> Usuario | None:
        return self._buscar_usuario("u.cpf_hmac", self._hmac(cpf))

    def usuario_por_email(self, email: str) -> Usuario | None:
        return self._buscar_usuario("u.email_hmac", self._hmac(email))

    def ativar_usuario(self, usuario_id: str) -> bool:
        uid = _uuid(usuario_id)
        if uid is None:
            return False
        with self.banco.transacao() as conn:
            cur = conn.execute(
                "UPDATE app.usuario SET status = 'ativo' WHERE id = %s AND status = 'pendente'", (uid,)
            )
            return cur.rowcount == 1

    def registrar_falha_login(
        self, usuario_id: str, agora: datetime, politica: Callable[[int], timedelta | None]
    ) -> tuple[int, datetime | None]:
        with self.banco.transacao() as conn:
            # O 1º UPDATE trava a linha até o commit: o bloqueio usa a contagem desta transação.
            linha = conn.execute(
                "UPDATE app.usuario SET falhas_login = falhas_login + 1 WHERE id = %s "
                "RETURNING falhas_login, bloqueado_ate",
                (usuario_id,),
            ).fetchone()
            if linha is None:
                raise KeyError(usuario_id)
            falhas, bloqueado_ate = linha["falhas_login"], linha["bloqueado_ate"]
            duracao = politica(falhas)
            if duracao is not None:
                bloqueado_ate = agora + duracao
                conn.execute(
                    "UPDATE app.usuario SET bloqueado_ate = %s WHERE id = %s", (bloqueado_ate, usuario_id)
                )
            return falhas, bloqueado_ate

    def registrar_login_ok(self, usuario_id: str, agora: datetime, novo_hash: str | None) -> bool:
        with self.banco.transacao() as conn:
            cur = conn.execute(
                """
                UPDATE app.usuario
                SET falhas_login = 0, bloqueado_ate = NULL, ultimo_login_em = %(agora)s,
                    senha_hash = coalesce(%(hash)s, senha_hash)
                WHERE id = %(id)s AND (bloqueado_ate IS NULL OR bloqueado_ate <= %(agora)s)
                """,
                {"agora": agora, "hash": novo_hash, "id": usuario_id},
            )
            return cur.rowcount == 1

    def permissoes_dos_papeis(self, papeis: list[str]) -> list[str]:
        """Permissões de ``app.papel_permissao`` (a mesma matriz do domínio, conferida nos testes da #86)."""
        with self.banco.transacao() as conn:
            linhas = conn.execute(
                "SELECT DISTINCT permissao FROM app.papel_permissao "
                "WHERE papel::text = ANY(%s) ORDER BY permissao",
                (list(papeis),),
            ).fetchall()
        return [linha["permissao"] for linha in linhas]

    # ----------------------------------------------------------------- sessões e refresh
    def criar_sessao(self, sessao: Sessao) -> None:
        with self.banco.transacao() as conn:
            conn.execute(
                "INSERT INTO app.sessao (id, usuario_id, criado_em, revogado_em) VALUES (%s, %s, %s, %s)",
                (sessao.id, sessao.usuario_id, sessao.criado_em, sessao.revogado_em),
            )

    def obter_sessao(self, sessao_id: str) -> Sessao | None:
        sid = _uuid(sessao_id)
        if sid is None:
            return None
        with self.banco.transacao() as conn:
            linha = conn.execute(
                "SELECT id, usuario_id, criado_em, revogado_em FROM app.sessao WHERE id = %s", (sid,)
            ).fetchone()
        if linha is None:
            return None
        return Sessao(str(linha["id"]), str(linha["usuario_id"]), linha["criado_em"], linha["revogado_em"])

    def revogar_sessao(self, sessao_id: str, agora: datetime) -> None:
        sid = _uuid(sessao_id)
        if sid is None:
            return
        with self.banco.transacao() as conn:
            conn.execute(
                "UPDATE app.sessao SET revogado_em = %s WHERE id = %s AND revogado_em IS NULL", (agora, sid)
            )

    def revogar_sessoes_do_usuario(self, usuario_id: str, agora: datetime) -> int:
        uid = _uuid(usuario_id)
        if uid is None:
            return 0
        with self.banco.transacao() as conn:
            cur = conn.execute(
                "UPDATE app.sessao SET revogado_em = %s WHERE usuario_id = %s AND revogado_em IS NULL",
                (agora, uid),
            )
            return cur.rowcount

    def inserir_refresh(self, registro: RegistroRefresh) -> None:
        with self.banco.transacao() as conn:
            conn.execute(
                "INSERT INTO app.refresh_token (hash, sessao_id, criado_em, expira_em, usado_em) "
                "VALUES (%s, %s, %s, %s, %s)",
                (
                    registro.hash,
                    registro.sessao_id,
                    registro.criado_em,
                    registro.expira_em,
                    registro.usado_em,
                ),
            )

    def obter_refresh(self, hash_token: str) -> RegistroRefresh | None:
        with self.banco.transacao() as conn:
            linha = conn.execute(
                "SELECT hash, sessao_id, criado_em, expira_em, usado_em "
                "FROM app.refresh_token WHERE hash = %s",
                (hash_token,),
            ).fetchone()
        if linha is None:
            return None
        return RegistroRefresh(
            linha["hash"], str(linha["sessao_id"]), linha["criado_em"], linha["expira_em"], linha["usado_em"]
        )

    def consumir_refresh(self, hash_token: str, agora: datetime) -> bool:
        with self.banco.transacao() as conn:
            cur = conn.execute(
                "UPDATE app.refresh_token SET usado_em = %s WHERE hash = %s AND usado_em IS NULL",
                (agora, hash_token),
            )
            return cur.rowcount == 1

    # ----------------------------------------------------------------- desafios
    def inserir_desafio(self, desafio: Desafio) -> None:
        with self.banco.transacao() as conn:
            conn.execute(
                _INSERIR_OTP,
                (
                    desafio.id,
                    desafio.usuario_id,
                    desafio.finalidade,
                    desafio.codigo_hmac,
                    desafio.criado_em,
                    desafio.enviado_em,
                    desafio.expira_em,
                    desafio.tentativas,
                    desafio.reenvios,
                    desafio.usado_em,
                ),
            )

    def obter_desafio(self, desafio_id: str) -> Desafio | None:
        did = _uuid(desafio_id)
        if did is None:
            return None
        with self.banco.transacao() as conn:
            linha = conn.execute(_SELECT_OTP, (did,)).fetchone()
        return self._desafio(linha)

    def reservar_tentativa(self, desafio_id: str, finalidade: Finalidade, agora: datetime) -> Desafio | None:
        did = _uuid(desafio_id)
        if did is None:
            return None
        with self.banco.transacao() as conn:
            linha = conn.execute(
                _RESERVAR_TENTATIVA, (did, finalidade, agora, MAX_TENTATIVAS_CODIGO)
            ).fetchone()
        return self._desafio(linha)

    def consumir_desafio(self, desafio_id: str, agora: datetime) -> bool:
        did = _uuid(desafio_id)
        if did is None:
            return False
        with self.banco.transacao() as conn:
            cur = conn.execute(
                "UPDATE app.otp SET usado_em = %s WHERE id = %s AND NOT ficticio AND usado_em IS NULL",
                (agora, did),
            )
            return cur.rowcount == 1

    def rotacionar_codigo(
        self, desafio_id: str, novo_hmac: str, expira_em: datetime, agora: datetime, intervalo: timedelta
    ) -> bool:
        did = _uuid(desafio_id)
        if did is None:
            return False
        with self.banco.transacao() as conn:
            cur = conn.execute(
                """
                UPDATE app.otp
                SET codigo_hmac = %(hmac)s, expira_em = %(expira)s, enviado_em = %(agora)s,
                    tentativas = 0, reenvios = reenvios + 1
                WHERE id = %(id)s AND NOT ficticio AND usado_em IS NULL AND %(agora)s < expira_em
                  AND reenvios < %(max)s AND coalesce(enviado_em, criado_em) + %(intervalo)s <= %(agora)s
                """,
                {
                    "hmac": novo_hmac,
                    "expira": expira_em,
                    "agora": agora,
                    "id": did,
                    "max": MAX_REENVIOS,
                    "intervalo": intervalo,
                },
            )
            return cur.rowcount == 1

    # ----------------------------------------------------------------- janelas
    @staticmethod
    def _janela_atual(
        conn: Conexao, chave: str, agora: datetime, intervalo: timedelta
    ) -> dict[str, Any] | None:
        """Trava a chave e devolve a janela ainda aberta (ou ``None``, depois de apagar as vencidas)."""
        conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ("limite:" + chave,))
        linha = conn.execute(
            "SELECT janela_inicio, contagem FROM app.limite_requisicao WHERE chave = %s "
            "ORDER BY janela_inicio DESC LIMIT 1",
            (chave,),
        ).fetchone()
        if linha is not None and agora < linha["janela_inicio"] + intervalo:
            return linha
        conn.execute("DELETE FROM app.limite_requisicao WHERE chave = %s", (chave,))
        conn.execute(
            "INSERT INTO app.limite_requisicao (chave, janela_inicio, contagem) VALUES (%s, %s, 1)",
            (chave, agora),
        )
        return None

    def reservar_janela(self, chave: str, agora: datetime, intervalo: timedelta) -> datetime | None:
        with self.banco.transacao() as conn:
            aberta = self._janela_atual(conn, chave, agora, intervalo)
            return aberta["janela_inicio"] + intervalo if aberta else None

    def incrementar_contador(self, chave: str, agora: datetime, janela: timedelta) -> int:
        with self.banco.transacao() as conn:
            aberta = self._janela_atual(conn, chave, agora, janela)
            if aberta is None:
                return 1
            linha = conn.execute(
                "UPDATE app.limite_requisicao SET contagem = contagem + 1 "
                "WHERE chave = %s AND janela_inicio = %s RETURNING contagem",
                (chave, aberta["janela_inicio"]),
            ).fetchone()
            return int(linha["contagem"])
