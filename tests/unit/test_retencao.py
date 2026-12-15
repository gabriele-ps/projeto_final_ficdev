"""Regras de retenção (config/dominio/retencao.json) e o schema delas (#49)."""

from __future__ import annotations

import copy
import json
from collections.abc import Callable
from pathlib import Path

import jsonschema
import pytest
import yaml
from pydantic import ValidationError

from seplag_ia.dados.retencao import ARQUIVO_REGRAS, carregar_regras

RAIZ = Path(__file__).resolve().parents[2]
ESQUEMA = json.loads((RAIZ / "contracts" / "schemas" / "retencao.v1.json").read_text(encoding="utf-8"))
REGRAS = json.loads(ARQUIVO_REGRAS.read_text(encoding="utf-8"))


def test_prazos_sao_os_do_requisito() -> None:
    """RNF-LGPD-06: conversas 180 dias, OTP e logs técnicos 90 dias, auditoria 5 anos."""
    assert {r.categoria: r.prazo_dias for r in carregar_regras()} == {
        "conversas": 180,
        "otp": 90,
        "logs_tecnicos": 90,
        "auditoria": 5 * 365,
    }


def test_regras_seguem_o_schema_e_o_contrato_da_api() -> None:
    jsonschema.Draft202012Validator.check_schema(ESQUEMA)
    jsonschema.Draft202012Validator(ESQUEMA).validate(REGRAS)
    openapi = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
    contrato = openapi["components"]["schemas"]["RegraRetencao"]
    for regra in carregar_regras():
        jsonschema.Draft202012Validator(contrato).validate(regra.model_dump())
        assert set(regra.model_dump()) == set(contrato["properties"])


INVALIDOS: dict[str, Callable[[dict], object]] = {
    "categoria repetida": lambda d: d["regras"][0].update(categoria="otp"),
    "categoria faltando": lambda d: d["regras"].pop(),
    "categoria desconhecida": lambda d: d["regras"][0].update(categoria="solicitacoes"),
    "prazo curto demais": lambda d: d["regras"][0].update(prazo_dias=18),
    "prazo em texto": lambda d: d["regras"][0].update(prazo_dias="180"),
    "acao que o job nao faz": lambda d: d["regras"][0].update(acao="anonimizar"),
    "sem base": lambda d: d["regras"][0].pop("base"),
    "campo a mais": lambda d: d["regras"][0].update(prazo=1),
    "versao desconhecida": lambda d: d.update(schema_version="2.0"),
}


@pytest.mark.parametrize("estragar", INVALIDOS.values(), ids=INVALIDOS.keys())
def test_arquivo_invalido_e_recusado_pelo_schema_e_pelo_codigo(
    estragar: Callable[[dict], object], tmp_path: Path
) -> None:
    dados = copy.deepcopy(REGRAS)
    estragar(dados)
    assert list(jsonschema.Draft202012Validator(ESQUEMA).iter_errors(dados))
    arquivo = tmp_path / "retencao.json"
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    with pytest.raises(ValidationError):
        carregar_regras(arquivo)
