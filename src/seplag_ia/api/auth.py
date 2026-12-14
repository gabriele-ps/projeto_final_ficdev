"""Router ``/v1/auth`` (tag ``auth`` do contrato): cadastro, código, login, refresh, logout e eu.

Status e corpos seguem ``contracts/openapi.yaml`` (schemas ``CadastroEntrada``,
``DesafioCodigo``, ``CodigoEntrada``, ``LoginEntrada``, ``LoginResposta``, ``Tokens`` e
``UsuarioSessao``). A regra fica em :mod:`seplag_ia.dominio.autenticacao`; aqui só há tradução.

Dependências para outras rotas:

* :func:`usuario_atual` — exige ``Authorization: Bearer <access>``; 401 genérico com
  ``WWW-Authenticate: Bearer`` se faltar, expirar, estiver adulterado ou a sessão foi revogada.
  É a base do ``exige('<permissao>')`` da #27.
* :func:`usuario_com_aceites_em_dia` — além do token, responde 403 ``aceite-pendente`` se
  houver termo ou política sem aceite (para rotas fora de ``auth_*``, ``titular_*`` e ``catalogo_*``).

Ainda não implementadas aqui: ``auth_verificar_2fa`` (#36), recuperação de senha (RF15) e
aceite de convite.
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator

from seplag_ia.core.banco import banco_da_configuracao
from seplag_ia.core.config import AMBIENTES_PUBLICADOS, Configuracao
from seplag_ia.core.erros import ErroValidacaoPublica, NaoAutenticado, ServicoIndisponivel
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.core.seguranca.cpf import cpf_valido
from seplag_ia.core.seguranca.tokens import (
    EmissorTokens,
    derivar_chave,
    resolver_chave_jwt,
)
from seplag_ia.dominio.autenticacao import (
    MSG_SESSAO_INVALIDA,
    DesafioEmitido,
    NotificadorConsole,
    RepositorioMemoria,
    ServicoAutenticacao,
    TokensEmitidos,
)
from seplag_ia.dominio.autenticacao_postgres import RepositorioAutenticacaoPostgres

log = logging.getLogger("seplag_ia.api.auth")

MSG_AUTH_INDISPONIVEL = "Autenticação indisponível: persistência não configurada."


router = APIRouter(prefix="/auth", tags=["auth"])

_EMAIL = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63}){1,8}$")


def _inseguro_em_ambiente_publicado(servico: ServicoAutenticacao) -> bool:
    """Memória, console ou dado pessoal com cifrador sem ``seguro_para_producao`` verdadeiro."""
    cifrador = getattr(servico.repo, "cifrador", None)
    cifrador_inseguro = cifrador is not None and getattr(cifrador, "seguro_para_producao", False) is not True
    return (
        isinstance(servico.repo, RepositorioMemoria)
        or isinstance(servico.notificador, NotificadorConsole)
        or cifrador_inseguro
    )


def preparar_autenticacao(
    config: Configuracao, servico: ServicoAutenticacao | None = None
) -> ServicoAutenticacao | None:
    """Serviço que a API vai usar, ou ``None`` se a autenticação deve ficar indisponível.

    Em ``preview``/``producao``, repositório em memória ou notificador de console seriam um
    perigo silencioso (contas sumindo entre instâncias, códigos que nunca chegam). Nesse caso a
    API **sobe normalmente** (``/health`` segue no ar), mas a autenticação fica desligada: o
    router ``/v1/auth`` e as dependências ``usuario_atual``/``usuario_com_aceites_em_dia``
    respondem 503 ``servico-indisponivel``. Um log de erro registra o motivo na inicialização.

    Raises:
        ChaveJwtAusente: ``JWT_SEGREDO`` curto em qualquer ambiente (só quando o serviço padrão
            é criado, isto é, em ``desenvolvimento``/``teste``).
    """
    publicado = config.ambiente in AMBIENTES_PUBLICADOS
    if publicado and (servico is None or _inseguro_em_ambiente_publicado(servico)):
        log.error(
            "autenticacao_indisponivel",
            extra={
                "dados": {
                    "ambiente": config.ambiente,
                    "motivo": "repositório em memória ou notificador de console em ambiente publicado; "
                    "configure o repositório Postgres e o SMTP",
                }
            },
        )
        return None
    return servico or criar_servico_padrao(config)


def criar_servico_padrao(config: Configuracao) -> ServicoAutenticacao:
    """Serviço com notificador de console (até o RF21) e repositório escolhido pela configuração.

    Com ``DATABASE_URL``, :class:`RepositorioAutenticacaoPostgres` (cifrador de teste até a #37;
    HMAC de busca derivado da chave mestra). Sem ela, :class:`RepositorioMemoria`.
    Só para ``desenvolvimento`` e ``teste`` (ver :func:`preparar_autenticacao`).

    Raises:
        ChaveJwtAusente: ``JWT_SEGREDO`` ausente ou curto num ambiente que o exige.
    """
    segredo = config.jwt_segredo.get_secret_value() if config.jwt_segredo else None
    mestra = resolver_chave_jwt(config.ambiente, segredo)
    banco = banco_da_configuracao(
        config.database_url.get_secret_value() if config.database_url else None, config.database_papel
    )
    repositorio: RepositorioMemoria | RepositorioAutenticacaoPostgres
    if banco is not None:
        if segredo is None:
            log.warning(
                "autenticacao_postgres_chave_efemera",
                extra={
                    "dados": {"aviso": "sem JWT_SEGREDO, CPF/e-mail gravados não são achados após reinício"}
                },
            )
        # TODO(#37): chave própria do HMAC e cifrador real (pgcrypto) para preview/produção.
        repositorio = RepositorioAutenticacaoPostgres(
            banco, CifradorDeTeste(), derivar_chave(mestra, "hmac-dados-pessoais")
        )
    else:
        repositorio = RepositorioMemoria()
        if config.ambiente != "teste":
            log.warning(
                "autenticacao_em_memoria",
                extra={"dados": {"aviso": "contas e sessões não persistem (repositório em memória)"}},
            )
    return ServicoAutenticacao(
        repositorio=repositorio,
        notificador=NotificadorConsole(),
        emissor=EmissorTokens(derivar_chave(mestra, "jwt-acesso")),
        chave_codigos=derivar_chave(mestra, "codigo-email"),
    )


def servico(request: Request) -> ServicoAutenticacao:
    """Serviço de autenticação guardado em ``app.state.autenticacao``.

    Raises:
        ServicoIndisponivel: autenticação desligada (ver :func:`preparar_autenticacao`) → 503.
    """
    svc = getattr(request.app.state, "autenticacao", None)
    if svc is None:
        raise ServicoIndisponivel(MSG_AUTH_INDISPONIVEL)
    return svc


Servico = Annotated[ServicoAutenticacao, Depends(servico)]


# --------------------------------------------------------------------------- schemas
class AceiteTermos(BaseModel):
    """Schema ``AceiteTermos``."""

    model_config = ConfigDict(extra="forbid")

    termo_uso_versao: str = Field(min_length=1, max_length=20)
    politica_privacidade_versao: str = Field(min_length=1, max_length=20)


class CadastroEntrada(BaseModel):
    """Schema ``CadastroEntrada``. A política de senha completa é checada no domínio."""

    nome: str = Field(min_length=3, max_length=150)
    cpf: str = Field(max_length=14)
    email: str = Field(max_length=254)
    senha: str = Field(min_length=12, max_length=128)
    aceite_termos: AceiteTermos

    @field_validator("cpf")
    @classmethod
    def _cpf(cls, valor: str) -> str:
        if not cpf_valido(valor):
            raise ErroValidacaoPublica("CPF inválido. Confira os 11 números.")
        return valor

    @field_validator("email")
    @classmethod
    def _email(cls, valor: str) -> str:
        valor = valor.strip()
        if not _EMAIL.match(valor):
            raise ErroValidacaoPublica("Informe um e-mail válido.")
        return valor.lower()


class DesafioCodigo(BaseModel):
    """Schema ``DesafioCodigo``."""

    desafio_id: UUID
    expira_em: datetime
    reenvio_disponivel_em: datetime

    @classmethod
    def de(cls, desafio: DesafioEmitido) -> DesafioCodigo:
        return cls(
            desafio_id=UUID(desafio.desafio_id),
            expira_em=desafio.expira_em,
            reenvio_disponivel_em=desafio.reenvio_disponivel_em,
        )


class CodigoEntrada(BaseModel):
    """Schema ``CodigoEntrada``."""

    desafio_id: UUID
    codigo: str = Field(pattern=r"^[0-9]{6}$")


class ReenvioEntrada(BaseModel):
    """Corpo de ``auth_reenviar_codigo``."""

    desafio_id: UUID


class LoginEntrada(BaseModel):
    """Schema ``LoginEntrada`` (``login`` é CPF ou e-mail)."""

    login: str = Field(min_length=5, max_length=254)
    senha: str = Field(min_length=1, max_length=128)


class RefreshEntrada(BaseModel):
    """Corpo de ``auth_refresh``."""

    refresh_token: str = Field(min_length=32, max_length=128)


class Tokens(BaseModel):
    """Schema ``Tokens``."""

    access_token: str
    token_type: Literal["Bearer"] = "Bearer"  # noqa: S105 (tipo do token, não é senha)
    expires_in: int
    refresh_token: str
    refresh_expires_in: int

    @classmethod
    def de(cls, tokens: TokensEmitidos) -> Tokens:
        return cls(
            access_token=tokens.access_token,
            expires_in=tokens.expires_in,
            refresh_token=tokens.refresh_token,
            refresh_expires_in=tokens.refresh_expires_in,
        )


class LoginConcluido(BaseModel):
    """Ramo ``etapa: "concluido"`` de ``LoginResposta`` (o ramo ``2fa`` entra com a #36)."""

    etapa: Literal["concluido"] = "concluido"
    tokens: Tokens


class AceitePendenteItem(BaseModel):
    """Item de ``UsuarioSessao.aceites_pendentes``."""

    tipo: Literal["termo_uso", "politica_privacidade"]
    versao_vigente: str


class UsuarioSessao(BaseModel):
    """Schema ``UsuarioSessao``."""

    id: UUID
    nome_exibicao: str
    email_mascarado: str
    papeis: list[str]
    permissoes: list[str]
    aceites_pendentes: list[AceitePendenteItem]


# --------------------------------------------------------------------------- dependências
_bearer = HTTPBearer(auto_error=False)


class UsuarioAutenticado(BaseModel):
    """Quem fez a requisição, segundo o access token validado."""

    model_config = ConfigDict(frozen=True)

    id: str
    sid: str
    papeis: tuple[str, ...]
    """Informativo (vem do token); para autorizar, use ``exige`` (lê os papéis atuais)."""


def usuario_atual(
    svc: Servico,
    credenciais: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> UsuarioAutenticado:
    """Exige um access token válido de sessão ativa (401 genérico caso contrário)."""
    if credenciais is None or credenciais.scheme.lower() != "bearer" or not credenciais.credentials:
        raise NaoAutenticado(MSG_SESSAO_INVALIDA)
    claims = svc.autenticar(credenciais.credentials)
    return UsuarioAutenticado(id=claims.usuario_id, sid=claims.sid, papeis=claims.papeis)


UsuarioAtual = Annotated[UsuarioAutenticado, Depends(usuario_atual)]


def usuario_com_aceites_em_dia(svc: Servico, usuario: UsuarioAtual) -> UsuarioAutenticado:
    """Como :func:`usuario_atual`, mas responde 403 ``aceite-pendente`` se faltar aceite."""
    svc.exigir_aceites_em_dia(usuario.id)
    return usuario


def _sem_cache(response: Response) -> None:
    # Respostas com tokens nunca podem ficar em cache (RFC 6749 §5.1).
    response.headers["Cache-Control"] = "no-store"
    response.headers["Pragma"] = "no-cache"


# --------------------------------------------------------------------------- rotas
@router.post(
    "/cadastro",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DesafioCodigo,
    operation_id="auth_cadastrar",
    summary="Cadastro de solicitante com CPF (RF13)",
)
def auth_cadastrar(entrada: CadastroEntrada, svc: Servico) -> DesafioCodigo:
    """Público. CPF/e-mail já cadastrado devolve a mesma resposta 202 (sem enumeração)."""
    desafio = svc.cadastrar(
        nome=entrada.nome,
        cpf=entrada.cpf,
        email=entrada.email,
        senha=entrada.senha,
        termo_uso_versao=entrada.aceite_termos.termo_uso_versao,
        politica_privacidade_versao=entrada.aceite_termos.politica_privacidade_versao,
    )
    return DesafioCodigo.de(desafio)


@router.post(
    "/confirmar-email",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    operation_id="auth_confirmar_email",
    summary="Confirma o e-mail com o código de 6 dígitos e ativa a conta",
)
def auth_confirmar_email(entrada: CodigoEntrada, svc: Servico) -> Response:
    """Público. Código errado, expirado ou usado → 401 genérico."""
    svc.confirmar_email(str(entrada.desafio_id), entrada.codigo)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/codigo/reenvio",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DesafioCodigo,
    operation_id="auth_reenviar_codigo",
    summary="Reenvia o código de um desafio (após 60 s)",
)
def auth_reenviar_codigo(entrada: ReenvioEntrada, svc: Servico) -> DesafioCodigo:
    """Público. Sempre 202 com o mesmo ``desafio_id``; 429 antes de 60 s."""
    return DesafioCodigo.de(svc.reenviar_codigo(str(entrada.desafio_id)))


@router.post(
    "/login",
    response_model=LoginConcluido,
    operation_id="auth_login",
    summary="Login com CPF ou e-mail + senha (1ª etapa)",
)
def auth_login(entrada: LoginEntrada, svc: Servico, response: Response) -> LoginConcluido:
    """Público. Falha → 401 genérico. Sem 2FA ainda (F1): ``etapa: "concluido"``."""
    tokens = svc.login(entrada.login, entrada.senha)
    _sem_cache(response)
    return LoginConcluido(tokens=Tokens.de(tokens))


@router.post(
    "/refresh",
    response_model=Tokens,
    operation_id="auth_refresh",
    summary="Troca o refresh token por um novo par (rotação a cada uso)",
)
def auth_refresh(entrada: RefreshEntrada, svc: Servico, response: Response) -> Tokens:
    """Público. Refresh reutilizado revoga a sessão inteira e responde 401."""
    tokens = svc.renovar(entrada.refresh_token)
    _sem_cache(response)
    return Tokens.de(tokens)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    operation_id="auth_logout",
    summary="Encerra a sessão atual (revoga o refresh)",
)
def auth_logout(usuario: UsuarioAtual, svc: Servico) -> Response:
    """``conta:propria``. Revoga a sessão do claim ``sid``; as outras sessões continuam."""
    svc.logout(usuario.sid)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/eu",
    response_model=UsuarioSessao,
    operation_id="auth_eu",
    summary="Dados da sessão atual (papéis e permissões para a navegação)",
)
def auth_eu(usuario: UsuarioAtual, svc: Servico, response: Response) -> UsuarioSessao:
    """``conta:propria``. Não exige aceite em dia (a web usa para levar à tela de aceite)."""
    perfil = svc.eu(usuario.id)
    _sem_cache(response)
    return UsuarioSessao(
        id=UUID(perfil.id),
        nome_exibicao=perfil.nome_exibicao,
        email_mascarado=perfil.email_mascarado,
        papeis=perfil.papeis,
        permissoes=perfil.permissoes,
        aceites_pendentes=[AceitePendenteItem(**item) for item in perfil.aceites_pendentes],  # type: ignore[arg-type]
    )
