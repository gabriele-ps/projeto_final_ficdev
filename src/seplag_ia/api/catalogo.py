"""Rotas públicas de catálogo (``catalogo_*`` do contrato).

Só ``GET /v1/termos/vigentes`` (#227): a web lê as versões dos termos antes do cadastro e as
envia em ``CadastroEntrada.aceite_termos``. As versões vêm de ``VERSOES_VIGENTES``, a mesma fonte
que o domínio usa para conferir o aceite, então as duas pontas nunca divergem.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from seplag_ia.dominio.autenticacao import VERSOES_VIGENTES

router = APIRouter(tags=["catalogo"])

TipoTermo = Literal["termo_uso", "politica_privacidade"]

URL_DOCUMENTOS = "https://github.com/gabriele-ps/projeto_final_ficdev/blob/main/docs/lgpd/"
"""Texto completo dos documentos (repositório público). Fonte: ``docs/lgpd/``."""

DOCUMENTOS: dict[TipoTermo, tuple[str, str]] = {
    "termo_uso": ("termo-de-uso.md", "2026-12-14"),
    "politica_privacidade": ("politica-privacidade.md", "2026-12-14"),
}
"""Arquivo e data de vigência de cada documento (versão 1.0, entregue no #118)."""


class TermoVigente(BaseModel):
    """Schema ``TermoVigente`` do contrato (variante com ``url``)."""

    tipo: TipoTermo
    versao: str
    vigente_desde: str
    url: str


@router.get(
    "/termos/vigentes",
    response_model=list[TermoVigente],
    operation_id="catalogo_termos_vigentes",
    summary="Versão vigente e endereço do termo de uso e da política de privacidade (RNF-LGPD-04)",
)
def termos_vigentes() -> list[TermoVigente]:
    """Público (``x-permissao: publico``), sem banco: sempre os dois documentos.

    Saída: lista com ``termo_uso`` e ``politica_privacidade``; ``versao`` é a que o cadastro aceita.
    """
    return [
        TermoVigente(
            tipo=tipo,
            versao=VERSOES_VIGENTES[tipo],
            vigente_desde=desde,
            url=URL_DOCUMENTOS + arquivo,
        )
        for tipo, (arquivo, desde) in DOCUMENTOS.items()
    ]
