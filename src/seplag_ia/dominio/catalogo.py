"""Catálogo de serviços (``config/dominio/servicos.json``, #12/#83), só leitura, e o prazo da pendência.

O catálogo é mantido pelo Squad Dados. Aqui ele é lido para duas regras do domínio:

* quais serviços aceitam solicitação formal (``aceita_solicitacao_formal`` e ``ativo``);
* o prazo de complementação de cada serviço, com a fonte ou a marca "prazo interno da
  simulação" (RN02, ADR-007). Se o serviço trouxer ``prazos.complementacao`` (formato da 1.3.0),
  ele vale; senão, o prazo herda os campos comuns ``prazo_complementacao_dias``,
  ``prazo_interno_simulacao`` e ``fonte_prazo`` (leitura conservadora do ADR-007).

Datas de negócio usam o fuso America/Cuiaba (contrato, "Convenções"). Cuiabá não tem horário
de verão desde 2019; se a base de fusos do sistema faltar (Windows sem ``tzdata``), usamos o
deslocamento fixo de -04:00, que é o mesmo.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from pathlib import Path
from types import MappingProxyType
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CAMINHO_PADRAO = Path(__file__).resolve().parents[3] / "config" / "dominio" / "servicos.json"


def _fuso_cuiaba() -> tzinfo:
    try:
        return ZoneInfo("America/Cuiaba")
    except ZoneInfoNotFoundError:  # pragma: no cover - depende do sistema operacional
        return timezone(timedelta(hours=-4), "America/Cuiaba")


FUSO_NEGOCIO: tzinfo = _fuso_cuiaba()
"""Fuso das datas de negócio (prazos, ano do protocolo)."""


def data_de_negocio(momento: datetime) -> date:
    """Data em America/Cuiaba de um instante com fuso.

    Raises:
        ValueError: ``momento`` sem fuso.
    """
    if momento.tzinfo is None or momento.utcoffset() is None:
        raise ValueError("o instante precisa ter fuso")
    return momento.astimezone(FUSO_NEGOCIO).date()


@dataclass(frozen=True, slots=True)
class PrazoComplementacao:
    """Prazo de complementação de um serviço (``PrazosServico.complementacao`` do contrato).

    ``fonte`` é o ``FontePrazo`` do contrato (``documento_id``, ``trecho``, ``url``) ou ``None``
    quando ``prazo_interno_simulacao`` é ``True``.
    """

    dias: int
    prazo_interno_simulacao: bool
    fonte: Mapping[str, str] | None

    def __post_init__(self) -> None:
        if not 1 <= self.dias <= 90:
            raise ValueError("prazo de complementação fora de 1..90 dias")
        if not self.prazo_interno_simulacao and not self.fonte:
            raise ValueError("prazo sem a marca de simulação precisa de fonte (RN02)")

    def vencimento(self, pedido_em: datetime) -> date:
        """Data limite: data do pedido em Cuiabá + ``dias`` corridos (ADR-007)."""
        return data_de_negocio(pedido_em) + timedelta(days=self.dias)


@dataclass(frozen=True, slots=True)
class ServicoCatalogo:
    """O recorte do serviço de que o domínio das solicitações precisa."""

    codigo: str
    nome: str
    ativo: bool
    aceita_solicitacao_formal: bool
    prazo_complementacao: PrazoComplementacao


class Catalogo:
    """Catálogo imutável, indexado pelo código do serviço (``SEP01``...``GERAL``)."""

    def __init__(self, servicos: Mapping[str, ServicoCatalogo]) -> None:
        self._servicos = MappingProxyType(dict(servicos))

    def obter(self, codigo: str) -> ServicoCatalogo | None:
        """Serviço pelo código, ou ``None``."""
        return self._servicos.get(codigo)

    def aceita_solicitacao(self, codigo: str) -> bool:
        """``True`` se o serviço existe, está ativo e aceita solicitação formal."""
        servico = self.obter(codigo)
        return servico is not None and servico.ativo and servico.aceita_solicitacao_formal

    def prazo_complementacao(self, codigo: str) -> PrazoComplementacao | None:
        """Prazo de complementação do serviço, ou ``None`` se o código não existir."""
        servico = self.obter(codigo)
        return servico.prazo_complementacao if servico else None


def _fonte(bruta: Any) -> Mapping[str, str] | None:
    if not isinstance(bruta, Mapping):
        return None
    return MappingProxyType({k: str(v) for k, v in bruta.items() if k in ("documento_id", "trecho", "url")})


def _prazo_complementacao(item: Mapping[str, Any]) -> PrazoComplementacao:
    especifico = (item.get("prazos") or {}).get("complementacao")
    if isinstance(especifico, Mapping):
        return PrazoComplementacao(
            dias=int(especifico["dias"]),
            prazo_interno_simulacao=bool(especifico["prazo_interno_simulacao"]),
            fonte=_fonte(especifico.get("fonte")),
        )
    simulacao = bool(item.get("prazo_interno_simulacao", True))
    return PrazoComplementacao(
        dias=int(item.get("prazo_complementacao_dias", 10)),
        prazo_interno_simulacao=simulacao,
        fonte=None if simulacao else _fonte(item.get("fonte_prazo")),
    )


def catalogo_de_dados(dados: Mapping[str, Any]) -> Catalogo:
    """Monta o catálogo a partir do JSON já carregado (formato de ``servicos.v1.json``).

    Raises:
        KeyError, ValueError: catálogo fora do schema (o CI valida o arquivo antes).
    """
    servicos = {}
    for item in dados["servicos"]:
        servicos[item["codigo"]] = ServicoCatalogo(
            codigo=item["codigo"],
            nome=item["nome"],
            ativo=bool(item.get("ativo", True)),
            aceita_solicitacao_formal=bool(item["aceita_solicitacao_formal"]),
            prazo_complementacao=_prazo_complementacao(item),
        )
    return Catalogo(servicos)


def carregar_catalogo(caminho: Path | None = None) -> Catalogo:
    """Lê ``config/dominio/servicos.json`` (ou ``caminho``) e monta o :class:`Catalogo`."""
    texto = (caminho or CAMINHO_PADRAO).read_text(encoding="utf-8")
    return catalogo_de_dados(json.loads(texto))
