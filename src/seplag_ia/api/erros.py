"""Respostas de erro padronizadas em RFC 7807/9457 (``application/problem+json``).

Schema ``Problema`` do contrato: ``type``, ``title``, ``status``, ``detail``,
``instance``, ``correlation_id`` e extensões (``erros``, ``permissao``, ``situacao_atual``).
Nenhuma resposta ecoa valores enviados pelo cliente nem detalhes internos.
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
from seplag_ia.core.erros import ErroDominio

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
    headers = {**(cabecalhos or {}), CABECALHO: cid}
    return JSONResponse(corpo, status_code=status, media_type=MEDIA_TYPE, headers=headers)


async def _tratar_http(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    # Detalhe padrão do Starlette ("Not Found"...) vira a mensagem em português.
    detalhe = exc.detail if isinstance(exc.detail, str) else None
    if detalhe == HTTPStatus(exc.status_code).phrase:
        detalhe = None
    return resposta_problema(request, exc.status_code, detalhe=detalhe, cabecalhos=exc.headers)


async def _tratar_validacao(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    erros_brutos = exc.errors()
    if any(e.get("type") == "json_invalid" for e in erros_brutos):
        return resposta_problema(request, 400, detalhe="O corpo não é um JSON válido.")
    # Só local e mensagem: o valor enviado ("input") nunca volta na resposta.
    erros = [
        {
            "campo": ".".join(str(p) for p in e.get("loc", ())[1:]) or str(e.get("loc", ("",))[0]),
            "mensagem": str(e.get("msg", "valor inválido")),
        }
        for e in erros_brutos
    ]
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
    )


def registrar_tratadores(app: FastAPI) -> None:
    """Registra os tratadores de erro no app (o 500 genérico fica no middleware)."""
    app.add_exception_handler(StarletteHTTPException, _tratar_http)
    app.add_exception_handler(RequestValidationError, _tratar_validacao)
    app.add_exception_handler(ErroDominio, _tratar_dominio)
