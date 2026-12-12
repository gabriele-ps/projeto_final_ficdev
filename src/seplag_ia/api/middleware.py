"""Middleware ASGI de correlation_id, log de acesso e erro 500 genérico (RNF-QUA-05).

Também aplica os cabeçalhos de segurança de toda resposta (RNF-SEG-10):
``X-Content-Type-Options: nosniff`` e ``Referrer-Policy: no-referrer``.

Fica na camada mais externa: toda resposta (inclusive o preflight de CORS e o 500)
leva ``X-Correlation-ID``. Exceções não tratadas viram ``problem+json`` 500 sem
stacktrace nem mensagem interna; o log registra só o tipo da exceção.
"""

from __future__ import annotations

import logging
import time

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from seplag_ia.core.correlacao import CABECALHO, correlation_id_atual, validar_ou_gerar

log = logging.getLogger("seplag_ia.api.acesso")

CABECALHOS_SEGURANCA: dict[str, str] = {
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


class CorrelacaoMiddleware:
    """Define o correlation_id da requisição, ecoa no cabeçalho e registra o acesso."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        cid = validar_ou_gerar(Headers(scope=scope).get(CABECALHO))
        scope.setdefault("state", {})["correlation_id"] = cid
        token = correlation_id_atual.set(cid)
        inicio = time.perf_counter()
        status = 500
        iniciou = False

        async def enviar(message: Message) -> None:
            nonlocal status, iniciou
            if message["type"] == "http.response.start":
                iniciou = True
                status = message["status"]
                cabecalhos = MutableHeaders(scope=message)
                cabecalhos[CABECALHO] = cid
                for nome, valor in CABECALHOS_SEGURANCA.items():
                    cabecalhos[nome] = valor
            await send(message)

        try:
            await self.app(scope, receive, enviar)
        except Exception:
            log.error("excecao_nao_tratada", exc_info=True)
            if iniciou:
                # Status e cabeçalhos já foram enviados: só encerra o corpo, sem relançar
                # (relançar faria o servidor logar stacktrace com possível dado pessoal).
                await send({"type": "http.response.body", "body": b"", "more_body": False})
                return
            # Import tardio evita ciclo api.erros <-> middleware.
            from seplag_ia.api.erros import resposta_problema

            resposta = resposta_problema(Request(scope), 500)
            await resposta(scope, receive, enviar)
        finally:
            log.info(
                "requisicao",
                extra={
                    "dados": {
                        "metodo": scope["method"],
                        "caminho": scope["path"],
                        "status": status,
                        "duracao_ms": round((time.perf_counter() - inicio) * 1000, 2),
                    }
                },
            )
            correlation_id_atual.reset(token)
