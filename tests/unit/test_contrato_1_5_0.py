"""Contrato 1.5.0 (parte de #114): ``ComplementacaoEntrada`` com os limites que a API já aplica.

1. ``campos`` tem os mesmos limites de ``SolicitacaoEntrada.campos`` (constantes do domínio).
2. ``texto`` em branco é recusado pelo schema (``pattern``), como a API faz com 422.
3. A rota de complementação documenta a repetição com o detalhe atual e a espera, e o cliente
   ainda trata 409 ``em-andamento`` (em memória ele pode acontecer).

Cada corpo é conferido nos dois lados: o schema do contrato e o modelo Pydantic da API.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml
from pydantic import ValidationError

from seplag_ia.api.solicitacoes import ComplementacaoEntrada
from seplag_ia.core.erros import ErroValidacaoPublica
from seplag_ia.dominio.solicitacoes_modelos import MAX_CAMPOS, MAX_CHAVE_CAMPO, MAX_TEXTO_CAMPO

CONTRATO = Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml"


@pytest.fixture(scope="module")
def openapi() -> dict[str, Any]:
    return yaml.safe_load(CONTRATO.read_text(encoding="utf-8"))


def _schema(openapi: dict[str, Any], nome: str) -> dict[str, Any]:
    return {"components": openapi["components"], **openapi["components"]["schemas"][nome]}


def _contrato_aceita(openapi: dict[str, Any], corpo: dict[str, Any]) -> bool:
    validador = jsonschema.Draft202012Validator(_schema(openapi, "ComplementacaoEntrada"))
    return validador.is_valid(corpo)


def _api_aceita(corpo: dict[str, Any]) -> bool:
    try:
        ComplementacaoEntrada.model_validate(corpo)
    except (ValidationError, ErroValidacaoPublica):
        return False
    return True


def test_versao_1_5_0_ou_posterior(openapi: dict[str, Any]) -> None:
    assert tuple(int(x) for x in openapi["info"]["version"].split(".")) >= (1, 5, 0)


def test_campos_iguais_aos_da_criacao(openapi: dict[str, Any]) -> None:
    schemas = openapi["components"]["schemas"]
    complementacao = schemas["ComplementacaoEntrada"]["properties"]["campos"]
    criacao = schemas["SolicitacaoEntrada"]["properties"]["campos"]
    for chave in ("maxProperties", "propertyNames", "additionalProperties"):
        assert complementacao[chave] == criacao[chave]
    assert complementacao["maxProperties"] == MAX_CAMPOS
    assert complementacao["propertyNames"]["maxLength"] == MAX_CHAVE_CAMPO
    assert complementacao["additionalProperties"]["maxLength"] == MAX_TEXTO_CAMPO


@pytest.mark.parametrize(
    ("corpo", "aceito"),
    [
        ({"texto": "Segue o comprovante pedido."}, True),
        ({"campos": {"matricula": "123"}}, True),
        ({"campos": {f"c{i}": i for i in range(MAX_CAMPOS)}}, True),
        ({"campos": {f"c{i}": i for i in range(MAX_CAMPOS + 1)}}, False),
        ({"campos": {"x" * (MAX_CHAVE_CAMPO + 1): "a"}}, False),
        ({"campos": {"": "a"}}, False),
        ({"campos": {"obs": "a" * (MAX_TEXTO_CAMPO + 1)}}, False),
        ({"campos": {"obs": {"aninhado": 1}}}, False),
        ({"texto": "   "}, False),
        ({"texto": ""}, False),
        ({}, False),
    ],
)
def test_contrato_e_api_concordam(openapi: dict[str, Any], corpo: dict[str, Any], aceito: bool) -> None:
    assert _contrato_aceita(openapi, corpo) is aceito
    assert _api_aceita(corpo) is aceito


def test_corpo_sem_conteudo_so_a_api_recusa(openapi: dict[str, Any]) -> None:
    # `{"campos": {}}` passa no minProperties do schema; a descrição diz que a API devolve 422.
    corpo: dict[str, Any] = {"campos": {}}
    assert _contrato_aceita(openapi, corpo)
    assert not _api_aceita(corpo)
    assert '{"campos": {}}' in openapi["components"]["schemas"]["ComplementacaoEntrada"]["description"]


def test_rota_documenta_repeticao(openapi: dict[str, Any]) -> None:
    descricao = openapi["paths"]["/v1/solicitacoes/{protocolo}/complementacao"]["post"]["description"]
    assert "detalhe **atual**" in descricao
    assert "Idempotency-Replayed: true" in descricao
    assert "continuar tratando 409" in descricao
