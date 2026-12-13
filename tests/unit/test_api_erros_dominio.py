"""Erros de domínio viram ``problem+json`` com o ``type`` do contrato."""

from __future__ import annotations

from pathlib import Path

import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from seplag_ia.api.erros import registrar_tratadores
from seplag_ia.core.erros import SegregacaoDeFuncoes


def test_segregacao_vira_problem_json_com_type_do_contrato() -> None:
    app = FastAPI()
    registrar_tratadores(app)

    @app.get("/x")
    def _x() -> None:
        raise SegregacaoDeFuncoes("Quem editou a última versão não pode aprová-la.")

    resposta = TestClient(app).get("/x")
    contrato = yaml.safe_load(
        (Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
    )
    exemplo = contrato["components"]["responses"]["Proibido"]["content"]["application/problem+json"][
        "examples"
    ]["segregacao"]["value"]
    assert resposta.status_code == 403
    assert resposta.json()["type"] == exemplo["type"]
    assert resposta.json()["title"] == exemplo["title"]
