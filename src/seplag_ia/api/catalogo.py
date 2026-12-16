"""Rotas públicas de catálogo (``catalogo_*`` do contrato).

* ``GET /v1/servicos`` (#240): serviços ativos de ``config/dominio/servicos.json``, o mesmo arquivo
  que o domínio lê em :func:`~seplag_ia.dominio.catalogo.carregar_catalogo`. A web filtra os que
  aceitam solicitação formal (tela "Nova solicitação") e mostra os cartões da boas-vindas.
* ``GET /v1/termos/vigentes`` (#227): a web lê as versões dos termos antes do cadastro e as
  envia em ``CadastroEntrada.aceite_termos``. As versões vêm de ``VERSOES_VIGENTES``, a mesma fonte
  que o domínio usa para conferir o aceite, então as duas pontas nunca divergem.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field

from seplag_ia.dominio.autenticacao import VERSOES_VIGENTES
from seplag_ia.dominio.catalogo import CAMINHO_PADRAO

router = APIRouter(tags=["catalogo"])

TipoTermo = Literal["termo_uso", "politica_privacidade"]

URL_DOCUMENTOS = "https://github.com/gabriele-ps/projeto_final_ficdev/blob/main/docs/lgpd/"
"""Texto completo dos documentos (repositório público). Fonte: ``docs/lgpd/``."""

DOCUMENTOS: dict[TipoTermo, tuple[str, str]] = {
    "termo_uso": ("termo-de-uso.md", "2026-12-14"),
    "politica_privacidade": ("politica-privacidade.md", "2026-12-14"),
}
"""Arquivo e data de vigência de cada documento (versão 1.0, entregue no #118)."""


class FonteDocumento(BaseModel):
    """Schema ``FonteDocumento`` do contrato."""

    documento_id: str
    trecho: str
    url: str | None = None


class CampoObrigatorio(BaseModel):
    """Item de ``Servico.campos_obrigatorios``."""

    nome: str
    rotulo: str
    tipo: Literal["texto", "data", "numero", "opcao"]
    opcoes: list[str] | None = None
    parametro_interno_simulacao: bool | None = None
    fonte: FonteDocumento | None = None


class DocumentoServico(BaseModel):
    """Item de ``Servico.documentos``: exigência com fonte no acervo, em todo pedido ou só em um caso."""

    nome: str
    quando: str | None = None
    fonte: FonteDocumento


class CanalOficial(BaseModel):
    """Item de ``Servico.canais_oficiais``: só é publicado com ``fonte``."""

    nome: str | None = None
    url: str | None = None
    fonte: FonteDocumento


class Servico(BaseModel):
    """Schema ``Servico`` do contrato (sem os prazos, que são da rota de administração)."""

    codigo: str
    nome: str
    tag: str
    descricao: str | None = Field(default=None, max_length=160)
    perguntas_exemplo: list[str] = Field(default_factory=list, max_length=5)
    tipo_atendimento: str
    aceita_solicitacao_formal: bool
    campos_obrigatorios: list[CampoObrigatorio] = Field(default_factory=list)
    anexos_obrigatorios: list[str] = Field(default_factory=list)
    documentos: list[DocumentoServico] = Field(default_factory=list)
    canais_oficiais: list[CanalOficial] = Field(default_factory=list)


def servicos_ativos(dados: dict[str, Any]) -> list[Servico]:
    """Projeta o JSON do catálogo no schema ``Servico``: só serviços ativos e canais com fonte.

    Entrada: o conteúdo de ``servicos.json`` (formato ``servicos.v1.json``).
    Saída: os serviços com ``ativo`` verdadeiro (ausente conta como ativo), na ordem do arquivo.
    """
    return [
        Servico.model_validate(
            {
                **{campo: item[campo] for campo in Servico.model_fields if campo in item},
                "canais_oficiais": [c for c in item.get("canais_oficiais") or [] if c.get("fonte")],
            }
        )
        for item in dados["servicos"]
        if item.get("ativo", True)
    ]


@lru_cache(maxsize=1)
def _catalogo_publico(caminho: Path = CAMINHO_PADRAO) -> tuple[Servico, ...]:
    return tuple(servicos_ativos(json.loads(caminho.read_text(encoding="utf-8"))))


@router.get(
    "/servicos",
    response_model=list[Servico],
    response_model_exclude_none=True,
    operation_id="catalogo_listar_servicos",
    summary="Lista os serviços ativos (cartões da boas-vindas e tags do chat)",
)
def listar_servicos() -> list[Servico]:
    """Público (``x-permissao: publico``), sem banco: espelha ``config/dominio/servicos.json``.

    Saída: lista de ``Servico`` ativos; o arquivo é lido uma vez por processo.
    """
    return list(_catalogo_publico())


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
