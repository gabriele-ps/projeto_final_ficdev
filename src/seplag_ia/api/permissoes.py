"""Autorização por papel (RBAC, docs/01 §5): a dependência ``exige(...)``.

Uso numa rota (a permissão é a do ``x-permissao`` da operação no contrato)::

    @router.post("/{protocolo}/decisoes", operation_id="revisao_decidir")
    def revisao_decidir(usuario: Annotated[UsuarioAutenticado, exige(Permissao.MINUTA_APROVAR)]): ...

ou, se a rota não precisa do usuário, ``dependencies=[exige(Permissao.FILA_VER)]``.

Respostas, nesta ordem:

* autenticação desligada (preview/produção sem persistência) → 503 ``servico-indisponivel``;
* sem token, token inválido ou sessão revogada → 401 ``nao-autenticado``;
* aceite de termos pendente → 403 ``aceite-pendente`` (exceto com ``exigir_aceites=False``,
  reservado às operações ``titular_*`` e ``catalogo_*``, como manda o contrato);
* papel sem a permissão → 403 ``sem-permissao`` com a extensão ``permissao`` e nada mais.

O que ``exige`` **não** faz: verificar posse. ``solicitacao:propria``, ``chat:usar`` e
``conta:propria`` só dizem que o papel pode usar a operação; o serviço de domínio filtra pelo
``usuario_id`` do token e responde 404 a quem não é dono (ver ``dominio.maquina_estados``).
Regras além da permissão (segregação de funções, RN10) também ficam no domínio.
"""

# Sem ``from __future__ import annotations``: a anotação da dependência interna usa ``base``,
# variável do fechamento, que o FastAPI só resolve se a anotação for avaliada na definição.
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends
from fastapi.params import Depends as ParamDepends

from seplag_ia.api.auth import Servico, UsuarioAutenticado, usuario_atual, usuario_com_aceites_em_dia
from seplag_ia.core.erros import PermissaoNegada
from seplag_ia.dominio.permissoes import PERMISSOES_FORA_DE_PAPEL, ModoExigencia, Permissao, faltante

MSG_SEM_PERMISSAO = "Seu perfil não permite esta ação."


@dataclass(frozen=True)
class Exigencia:
    """O que uma rota exige; fica em ``__exigencia__`` da dependência (lido pelos testes de conformidade)."""

    permissoes: tuple[Permissao, ...]
    modo: ModoExigencia
    exigir_aceites: bool


def exige(
    *permissoes: Permissao | str,
    modo: ModoExigencia = "todas",
    exigir_aceites: bool = True,
) -> Any:
    """Dependência FastAPI que só deixa passar quem tem as ``permissoes`` pelos seus papéis.

    Args:
        permissoes: permissões do catálogo (``x-permissao``). ``publico`` e ``cron`` não valem
            aqui: rota pública não usa ``exige`` e os jobs usam o ``CRON_SECRET``.
        modo: ``"todas"`` (padrão) ou ``"alguma"``.
        exigir_aceites: ``False`` só para ``titular_*``/``catalogo_*`` (o usuário precisa
            conseguir aceitar os termos novos).

    Returns:
        ``Depends(...)`` que resolve para o :class:`UsuarioAutenticado`.

    Raises:
        ValueError: na montagem da rota, se a lista for vazia, tiver permissão desconhecida,
            ``publico``/``cron`` ou ``modo`` inválido.
    """
    if not permissoes:
        raise ValueError("exige() precisa de ao menos uma permissão.")
    if modo not in ("todas", "alguma"):
        raise ValueError(f"Modo de exigência desconhecido: {modo!r}.")
    exigidas = tuple(Permissao(p) for p in permissoes)
    invalidas = [p for p in exigidas if p in PERMISSOES_FORA_DE_PAPEL]
    if invalidas:
        raise ValueError(f"exige() não aceita {', '.join(invalidas)}: não são permissões de papel.")

    base: Callable[..., UsuarioAutenticado] = usuario_com_aceites_em_dia if exigir_aceites else usuario_atual

    def _verificar_permissao(
        svc: Servico, usuario: Annotated[UsuarioAutenticado, Depends(base)]
    ) -> UsuarioAutenticado:
        falta = faltante(svc.permissoes_do_usuario(usuario.id), exigidas, modo)
        if falta is not None:
            raise PermissaoNegada(MSG_SEM_PERMISSAO, permissao=str(falta))
        return usuario

    _verificar_permissao.__exigencia__ = Exigencia(exigidas, modo, exigir_aceites)  # type: ignore[attr-defined]
    _verificar_permissao.__name__ = "exige_" + "_".join(p.replace(":", "_") for p in exigidas)
    return Depends(_verificar_permissao)


def exigencia_de(dependencia: Callable[..., Any] | ParamDepends | None) -> Exigencia | None:
    """A :class:`Exigencia` de uma dependência criada por :func:`exige`, ou ``None``."""
    if isinstance(dependencia, ParamDepends):
        dependencia = dependencia.dependency
    return getattr(dependencia, "__exigencia__", None)
