"""``GET /v1/termos/vigentes`` (#227): o cadastro da web depende dela."""

from __future__ import annotations

from pathlib import Path

import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from seplag_ia.api.catalogo import DOCUMENTOS
from seplag_ia.api.main import criar_app
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.dominio.autenticacao import VERSOES_VIGENTES

RAIZ = Path(__file__).resolve().parents[2]
CONTRATO = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))


def _cliente() -> TestClient:
    return TestClient(criar_app(carregar_configuracao({"AMBIENTE": "teste"})))


def test_termos_vigentes_publico_e_conforme_contrato() -> None:
    resp = _cliente().get("/v1/termos/vigentes")
    assert resp.status_code == 200
    corpo = resp.json()
    schema = CONTRATO["paths"]["/v1/termos/vigentes"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    validador = Draft202012Validator(
        {**schema, "components": CONTRATO["components"]},
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )
    assert not [e.message for e in validador.iter_errors(corpo)]
    assert {item["tipo"] for item in corpo} == {"termo_uso", "politica_privacidade"}


def test_versoes_sao_as_que_o_cadastro_aceita() -> None:
    corpo = _cliente().get("/v1/termos/vigentes").json()
    assert {item["tipo"]: item["versao"] for item in corpo} == VERSOES_VIGENTES


def test_url_aponta_para_documento_que_existe() -> None:
    for arquivo, _ in DOCUMENTOS.values():
        assert (RAIZ / "docs" / "lgpd" / arquivo).is_file()
