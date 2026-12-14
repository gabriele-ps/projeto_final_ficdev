"""Serviços que aceitam solicitação formal e seus prazos, lidos de ``config/dominio/servicos.json``."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from seplag_ia.dominio.catalogo import CAMINHO_PADRAO, PrazoComplementacao, catalogo_de_dados


@dataclass(frozen=True, slots=True)
class ServicoFormal:
    """O que a simulação precisa saber de um serviço."""

    codigo: str
    complementacao: PrazoComplementacao
    sla_revisao_dias_uteis: int


def carregar_servicos_formais(caminho: Path = CAMINHO_PADRAO) -> dict[str, ServicoFormal]:
    """Devolve, em ordem de código, os serviços ativos que aceitam solicitação formal."""
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    catalogo = catalogo_de_dados(dados)
    servicos = {}
    for item in sorted(dados["servicos"], key=lambda s: s["codigo"]):
        codigo = item["codigo"]
        if not catalogo.aceita_solicitacao(codigo):
            continue
        prazo = catalogo.prazo_complementacao(codigo)
        assert prazo is not None
        servicos[codigo] = ServicoFormal(codigo, prazo, int(item["sla_revisao_dias_uteis"]))
    return servicos
