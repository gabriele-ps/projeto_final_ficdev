"""Tokens de sessão (RNF-SEG-04): access JWT HS256 de 15 min e refresh opaco de 7 dias.

* **Access token:** JWT HS256 (PyJWT, ADR-001) com os claims ``sub`` (usuario_id),
  ``papeis``, ``sid`` (id da sessão), ``jti``, ``iat``, ``exp``, ``iss`` e ``tipo="acesso"``.
  A validação é estrita: só HS256 (``none`` e outros algoritmos são recusados), todos os
  claims obrigatórios, ``iss`` e ``tipo`` conferidos, ``exp``/``iat`` inteiros (não ``bool``),
  ``iat`` não pode estar no futuro, sem tolerância de relógio.
* **Refresh token:** opaco (``secrets.token_urlsafe``, 256 bits), como manda a RNF-SEG-04 e o
  schema ``Tokens`` do contrato. Só o SHA-256 dele é guardado; a rotação e a detecção de
  reuso ficam no domínio (``dominio.autenticacao``).

Chave (``JWT_SEGREDO``): no mínimo 32 bytes. Sem a variável, ``desenvolvimento`` e ``teste``
usam uma chave efêmera (aviso no log; tokens não sobrevivem a reinício); ``preview`` e
``producao`` falham na inicialização.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime

import jwt

ALGORITMO = "HS256"
EMISSOR = "seplag-ia"
TIPO_ACESSO = "acesso"
TTL_ACESSO_SEGUNDOS = 15 * 60  # RNF-SEG-04
TTL_REFRESH_SEGUNDOS = 7 * 24 * 60 * 60  # RNF-SEG-04
TAMANHO_MINIMO_CHAVE = 32
AMBIENTES_COM_CHAVE_EFEMERA = frozenset({"desenvolvimento", "teste"})
_CLAIMS_OBRIGATORIOS = ["sub", "sid", "jti", "iat", "exp", "iss", "tipo", "papeis"]

log = logging.getLogger("seplag_ia.core.seguranca")


class ChaveJwtAusente(RuntimeError):
    """``JWT_SEGREDO`` ausente ou curto num ambiente publicado."""


class TokenInvalido(Exception):
    """Token ausente, expirado, adulterado, com algoritmo ou tipo errado.

    A mensagem é genérica de propósito: o motivo exato não vai para o cliente.
    """


def resolver_chave_jwt(ambiente: str, segredo: str | None) -> bytes:
    """Devolve a chave HS256 a partir de ``JWT_SEGREDO``.

    Raises:
        ChaveJwtAusente: segredo ausente ou com menos de 32 bytes fora de
            ``desenvolvimento``/``teste``, ou curto em qualquer ambiente.
    """
    if segredo:
        chave = segredo.encode("utf-8")
        if len(chave) < TAMANHO_MINIMO_CHAVE:
            raise ChaveJwtAusente("JWT_SEGREDO precisa ter ao menos 32 bytes")
        return chave
    if ambiente not in AMBIENTES_COM_CHAVE_EFEMERA:
        raise ChaveJwtAusente(f"JWT_SEGREDO é obrigatório no ambiente {ambiente}")
    log.warning(
        "jwt_chave_efemera",
        extra={"dados": {"aviso": "JWT_SEGREDO ausente: chave efêmera; tokens não sobrevivem a reinício"}},
    )
    return secrets.token_bytes(TAMANHO_MINIMO_CHAVE)


def derivar_chave(mestra: bytes, finalidade: str) -> bytes:
    """Subchave independente por finalidade (HMAC-SHA256 da mestra com um rótulo fixo).

    Evita reutilizar a mesma chave para JWT e para o HMAC dos códigos por e-mail.
    """
    return hmac.new(mestra, f"seplag-ia/{finalidade}/v1".encode(), hashlib.sha256).digest()


@dataclass(frozen=True)
class ClaimsAcesso:
    """Claims validados de um access token."""

    usuario_id: str
    sid: str
    jti: str
    papeis: tuple[str, ...]
    expira_em: int


class EmissorTokens:
    """Emite e valida access tokens com uma chave HS256 fixa."""

    def __init__(self, chave: bytes, ttl_acesso: int = TTL_ACESSO_SEGUNDOS) -> None:
        if len(chave) < TAMANHO_MINIMO_CHAVE:
            raise ChaveJwtAusente("chave HS256 precisa ter ao menos 32 bytes")
        self._chave = chave
        self.ttl_acesso = ttl_acesso

    def emitir_acesso(self, usuario_id: str, papeis: list[str], sid: str, agora: datetime) -> str:
        """Access token para ``usuario_id`` na sessão ``sid``, válido por ``ttl_acesso``."""
        iat = int(agora.timestamp())
        claims = {
            "sub": usuario_id,
            "papeis": list(papeis),
            "sid": sid,
            "jti": str(uuid.uuid4()),
            "iat": iat,
            "exp": iat + self.ttl_acesso,
            "iss": EMISSOR,
            "tipo": TIPO_ACESSO,
        }
        return jwt.encode(claims, self._chave, algorithm=ALGORITMO)

    def validar_acesso(self, token: str, agora: datetime) -> ClaimsAcesso:
        """Valida assinatura, algoritmo, claims obrigatórios, ``iss``, ``exp`` e ``tipo``.

        ``agora`` é injetado (testes); a expiração é conferida contra ele, sem tolerância.

        Raises:
            TokenInvalido: qualquer falha (mensagem genérica).
        """
        try:
            claims = jwt.decode(
                token,
                self._chave,
                algorithms=[ALGORITMO],
                issuer=EMISSOR,
                options={"require": _CLAIMS_OBRIGATORIOS, "verify_exp": False, "verify_iat": False},
            )
        except jwt.PyJWTError as exc:
            raise TokenInvalido("token inválido") from exc
        exp, iat, papeis = claims["exp"], claims["iat"], claims["papeis"]
        agora_s = int(agora.timestamp())
        # type() is int: bool é subclasse de int e não pode passar como exp/iat.
        tipos_ok = (
            type(exp) is int
            and type(iat) is int
            and iat <= agora_s
            and isinstance(papeis, list)
            and all(isinstance(p, str) for p in papeis)
            and all(isinstance(claims[c], str) for c in ("sub", "sid", "jti"))
        )
        if not tipos_ok or claims["tipo"] != TIPO_ACESSO:
            raise TokenInvalido("token inválido")
        if agora_s >= exp:
            raise TokenInvalido("token expirado")
        return ClaimsAcesso(
            usuario_id=claims["sub"],
            sid=claims["sid"],
            jti=claims["jti"],
            papeis=tuple(papeis),
            expira_em=exp,
        )


def gerar_refresh() -> tuple[str, str]:
    """Novo refresh opaco: devolve ``(token, sha256_hex)``. Só o hash é guardado."""
    token = secrets.token_urlsafe(32)
    return token, hash_refresh(token)


def hash_refresh(token: str) -> str:
    """SHA-256 hexadecimal do refresh (o token tem 256 bits de entropia; não precisa de sal)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
