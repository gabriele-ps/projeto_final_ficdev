"""Respostas de erro padronizadas em RFC 7807/9457 (``application/problem+json``).

Schema ``Problema`` do contrato: ``type``, ``title``, ``status``, ``detail``,
``instance``, ``correlation_id`` e extensões (``erros``, ``permissao``, ``situacao_atual``).

Nenhuma resposta ecoa valores do corpo, da query ou dos cabeçalhos nem detalhes internos.
**Exceção:** ``instance`` ecoa o *path* da requisição. Por isso, rotas nunca devem levar
dado pessoal no path (CPF, e-mail, telefone): use identificadores opacos (UUID, protocolo).

Validação (RequestValidationError):
    * JSON malformado → 400 ``requisicao-invalida``.
    * Erros só em query, path ou cabeçalho → 400 ``requisicao-invalida`` com ``erros``.
    * Algum erro no corpo → 422 ``validacao`` com ``erros``.
    * ``erros[].mensagem`` vem de :data:`MENSAGENS_VALIDACAO` (português simples).
    * ``value_error`` segue uma **lista de permissão**: só a mensagem de
      :class:`~seplag_ia.core.erros.ErroValidacaoPublica` (mensagem fixa, sem interpolar o
      valor) é repassada. Qualquer outra ``ValueError``/``AssertionError`` de validador,
      inclusive de ``model_validator``, vira "Valor inválido.", porque a mensagem pode
      conter o valor (até normalizado, ex.: ``valor.upper()``). Por defesa extra, uma
      mensagem pública que contenha CPF, e-mail ou telefone também vira "Valor inválido.".
"""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from seplag_ia.core.correlacao import CABECALHO, correlation_id_atual, gerar
from seplag_ia.core.erros import ErroDominio, ErroValidacaoPublica
from seplag_ia.core.privacidade import mascarar

MEDIA_TYPE = "application/problem+json"
BASE_TIPO = "https://seplag-ia.exemplo.gov.br/problemas/"

log = logging.getLogger("seplag_ia.api.erros")

# status -> (tipo, título, detalhe padrão)
_PADROES_HTTP: dict[int, tuple[str, str, str]] = {
    400: ("requisicao-invalida", "Requisição inválida", "A requisição está malformada."),
    401: ("nao-autenticado", "Não autenticado", "Entre novamente para continuar."),
    403: ("sem-permissao", "Sem permissão", "Seu perfil não permite esta ação."),
    404: ("nao-encontrado", "Não encontrado", "O recurso pedido não existe."),
    405: ("metodo-nao-permitido", "Método não permitido", "Este método não é aceito neste endereço."),
    409: ("conflito", "Conflito", "A operação conflita com o estado atual."),
    413: ("muito-grande", "Arquivo grande demais", "O envio passa do tamanho permitido."),
    422: ("validacao", "Dados inválidos", "Confira os campos destacados."),
    429: ("muitas-requisicoes", "Muitas requisições", "Aguarde um pouco e tente de novo."),
    500: (
        "erro-interno",
        "Erro interno",
        "Algo deu errado do nosso lado. Tente de novo; se persistir, informe o código de correlação.",
    ),
}


def tipo_uri(tipo: str) -> str:
    """URI estável do tipo de problema."""
    return BASE_TIPO + tipo


def _correlation_id(request: Request) -> str:
    return getattr(request.state, "correlation_id", None) or correlation_id_atual.get() or gerar()


def resposta_problema(
    request: Request,
    status: int,
    *,
    tipo: str | None = None,
    titulo: str | None = None,
    detalhe: str | None = None,
    extensoes: dict[str, Any] | None = None,
    cabecalhos: dict[str, str] | None = None,
) -> JSONResponse:
    """Monta a resposta ``problem+json`` com ``correlation_id`` no corpo e no cabeçalho."""
    corpo = corpo_problema(request, status, tipo=tipo, titulo=titulo, detalhe=detalhe, extensoes=extensoes)
    headers = {**(cabecalhos or {}), CABECALHO: corpo["correlation_id"]}
    return JSONResponse(corpo, status_code=status, media_type=MEDIA_TYPE, headers=headers)


def corpo_problema(
    request: Request,
    status: int,
    *,
    tipo: str | None = None,
    titulo: str | None = None,
    detalhe: str | None = None,
    extensoes: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Corpo ``Problema`` (também usado no evento SSE ``erro`` do chat, que não tem resposta HTTP própria)."""
    padrao = _PADROES_HTTP.get(status)
    cid = _correlation_id(request)
    corpo: dict[str, Any] = {
        "type": tipo_uri(tipo) if tipo else (tipo_uri(padrao[0]) if padrao else "about:blank"),
        "title": titulo or (padrao[1] if padrao else HTTPStatus(status).phrase),
        "status": status,
        "detail": detalhe or (padrao[2] if padrao else HTTPStatus(status).phrase),
        "instance": request.url.path,
        "correlation_id": cid,
    }
    if extensoes:
        corpo.update({k: v for k, v in extensoes.items() if k not in corpo})
    return corpo


async def _tratar_http(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    # Detalhe padrão do Starlette ("Not Found"...) vira a mensagem em português.
    detalhe = exc.detail if isinstance(exc.detail, str) else None
    if detalhe == HTTPStatus(exc.status_code).phrase:
        detalhe = None
    return resposta_problema(request, exc.status_code, detalhe=detalhe, cabecalhos=exc.headers)


MENSAGEM_PADRAO = "Valor inválido."

# tipo do erro do Pydantic -> mensagem (pode usar chaves de ``ctx``).
MENSAGENS_VALIDACAO: dict[str, str] = {
    "missing": "Campo obrigatório.",
    "int_parsing": "Informe um número inteiro.",
    "int_type": "Informe um número inteiro.",
    "float_parsing": "Informe um número.",
    "float_type": "Informe um número.",
    "bool_parsing": "Informe verdadeiro ou falso.",
    "bool_type": "Informe verdadeiro ou falso.",
    "string_type": "Informe um texto.",
    "string_too_short": "Use pelo menos {min_length} caractere(s).",
    "string_too_long": "Use no máximo {max_length} caractere(s).",
    "greater_than_equal": "Informe um valor maior ou igual a {ge}.",
    "less_than_equal": "Informe um valor menor ou igual a {le}.",
    "greater_than": "Informe um valor maior que {gt}.",
    "less_than": "Informe um valor menor que {lt}.",
    "enum": "Escolha uma das opções: {expected}.",
    "literal_error": "Escolha uma das opções: {expected}.",
    "json_invalid": "O corpo não é um JSON válido.",
}


def _formatar_ctx(valor: Any) -> Any:
    """Números em formato brasileiro (``10.0`` → ``10``; ``2.5`` → ``2,5``)."""
    if isinstance(valor, float):
        return f"{valor:g}".replace(".", ",")
    return valor


def _mensagem_validacao(erro: dict[str, Any]) -> str:
    """Traduz um erro do Pydantic sem nunca ecoar o valor recebido."""
    tipo = erro.get("type", "")
    ctx = erro.get("ctx") or {}
    if tipo in ("value_error", "assertion_error"):
        causa = ctx.get("error")
        if not isinstance(causa, ErroValidacaoPublica):
            return MENSAGEM_PADRAO
        mensagem = causa.mensagem.strip()
        if not mensagem or mascarar(mensagem) != mensagem:
            return MENSAGEM_PADRAO
        return mensagem
    modelo = MENSAGENS_VALIDACAO.get(tipo)
    if modelo is None:
        return MENSAGEM_PADRAO
    try:
        return modelo.format(**{k: _formatar_ctx(v) for k, v in ctx.items()})
    except (KeyError, IndexError, ValueError):
        return MENSAGEM_PADRAO


def _campo(erro: dict[str, Any]) -> str:
    loc = tuple(erro.get("loc", ()))
    return ".".join(str(p) for p in loc[1:]) or (str(loc[0]) if loc else "")


async def _tratar_validacao(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    erros_brutos = exc.errors()
    if any(e.get("type") == "json_invalid" for e in erros_brutos):
        return resposta_problema(request, 400, detalhe=MENSAGENS_VALIDACAO["json_invalid"])
    erros = [{"campo": _campo(e), "mensagem": _mensagem_validacao(e)} for e in erros_brutos]
    no_corpo = any(tuple(e.get("loc", ()))[:1] == ("body",) for e in erros_brutos)
    if not no_corpo:
        return resposta_problema(
            request, 400, detalhe="Confira os parâmetros da requisição.", extensoes={"erros": erros}
        )
    return resposta_problema(request, 422, extensoes={"erros": erros})


async def _tratar_dominio(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ErroDominio)
    return resposta_problema(
        request,
        exc.status,
        tipo=exc.tipo,
        titulo=exc.titulo,
        detalhe=exc.detalhe,
        extensoes=exc.extensoes,
        cabecalhos=exc.cabecalhos,
    )


def registrar_tratadores(app: FastAPI) -> None:
    """Registra os tratadores de erro no app (o 500 genérico fica no middleware)."""
    app.add_exception_handler(StarletteHTTPException, _tratar_http)
    app.add_exception_handler(RequestValidationError, _tratar_validacao)
    app.add_exception_handler(ErroDominio, _tratar_dominio)
