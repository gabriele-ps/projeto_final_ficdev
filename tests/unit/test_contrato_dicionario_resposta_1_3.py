"""Revisão do PR #94: alinhamento com o OpenAPI 1.3.0 e citações coerentes (regra 4, RN06, RF19)."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from pydantic import ValidationError

from seplag_ia.dominio.contratos import (
    CODIGOS_PENDENCIA_PUBLICOS,
    CodigoPendencia,
    DicionarioResposta,
    projetar_publico,
)

RAIZ = Path(__file__).resolve().parents[2]
SCHEMA = json.loads(
    (RAIZ / "contracts" / "schemas" / "dicionario_resposta.v1.json").read_text(encoding="utf-8")
)
EXEMPLO = RAIZ / "contracts" / "exemplos" / "dicionario_resposta.v1.exemplo-pendencias.json"
FONTE = {
    "documento_id": "SEP09-DOC-001",
    "trecho": "Trecho fictício.",
    "url": "https://acervo.exemplo.invalid/x",
}
pytestmark = pytest.mark.filterwarnings("ignore:Pydantic serializer warnings")


def _base() -> dict[str, Any]:
    return json.loads(EXEMPLO.read_text(encoding="utf-8"))


def _valido_nos_dois(doc: dict[str, Any]) -> bool:
    """Schema e Pydantic precisam concordar; devolve o veredito comum."""
    validador = jsonschema.Draft202012Validator(
        SCHEMA, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
    )
    pelo_schema = validador.is_valid(doc)
    try:
        DicionarioResposta.model_validate(doc)
        pelo_pydantic = True
    except ValidationError:
        pelo_pydantic = False
    assert pelo_schema == pelo_pydantic, (pelo_schema, pelo_pydantic)
    return pelo_schema


# ------------------------------------------------------------------ pendências (itens 1 a 4)


def test_codigos_publicos_sao_todos_menos_fundamentacao():
    assert set(CodigoPendencia) - CODIGOS_PENDENCIA_PUBLICOS == {CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE}


def test_codigo_fora_do_enum_e_recusado():
    doc = _base()
    doc["pendencias"][0]["codigo"] = "NAO_EXISTE"
    assert not _valido_nos_dois(doc)


@pytest.mark.parametrize(
    ("extra", "valido"),
    [
        ({"prazo_interno_simulacao": True, "fonte_prazo": None}, True),
        ({"fonte_prazo": FONTE}, True),
        ({"fonte_prazo": FONTE, "prazo_interno_simulacao": False}, True),
        ({}, False),  # prazo sem fonte nem aviso (RN02)
        ({"prazo_interno_simulacao": False}, False),
        ({"fonte_prazo": None, "prazo_interno_simulacao": None}, False),
        ({"fonte_prazo": FONTE, "prazo_interno_simulacao": True}, False),  # nunca os dois
    ],
)
def test_prazo_exige_fonte_ou_simulacao_e_nunca_os_dois(extra, valido):
    doc = _base()
    doc["pendencias"] = [{"codigo": "DOC_AUSENTE", "descricao": "x", "prazo": "2026-12-20", **extra}]
    assert _valido_nos_dois(doc) is valido


def test_pendencia_da_ia_sem_prazo_e_valida():
    doc = _base()
    doc["pendencias"] = [{"codigo": "CAMPO_AUSENTE", "descricao": "Informe a matrícula."}]
    assert _valido_nos_dois(doc)


def test_fundamentacao_insuficiente_nunca_vai_ao_solicitante():
    doc = _base()
    doc["pendencias"] = [
        {"codigo": "FUNDAMENTACAO_INSUFICIENTE", "descricao": "Sem evidência no acervo (interno)."},
        {"codigo": "DOC_AUSENTE", "descricao": "Envie o comprovante."},
    ]
    publico = projetar_publico(doc)
    assert [p["codigo"] for p in publico["pendencias"]] == ["DOC_AUSENTE"]
    assert "FUNDAMENTACAO_INSUFICIENTE" not in json.dumps(publico)
    assert "Sem evidência no acervo" not in json.dumps(publico)


@pytest.mark.parametrize("codigo", sorted(CodigoPendencia))
def test_projecao_publica_respeita_a_lista_de_permissao_de_codigos(codigo):
    doc = _base()
    doc["pendencias"] = [{"codigo": codigo, "descricao": "x"}]
    publicados = [p["codigo"] for p in projetar_publico(doc)["pendencias"]]
    assert publicados == ([codigo] if codigo in CODIGOS_PENDENCIA_PUBLICOS else [])


# ------------------------------------------------------------------ citações (item 5)


def test_indice_de_fonte_repetido_e_recusado():
    doc = _base()
    doc["fontes"].append(copy.deepcopy(doc["fontes"][0]))
    with pytest.raises(ValidationError, match="indice"):
        DicionarioResposta.model_validate(doc)


def test_minuta_citando_fonte_inexistente_e_recusada():
    doc = _base()
    doc["minuta_resposta"] = "Veja [1] e [3]. O CPF fica [CPF]."
    with pytest.raises(ValidationError, match=r"inexistentes: \[3\]"):
        DicionarioResposta.model_validate(doc)


def test_minuta_com_marcadores_validos_passa():
    doc = _base()
    doc["minuta_resposta"] = "Veja [1]. Seu CPF fica [CPF]."
    DicionarioResposta.model_validate(doc)


@pytest.mark.parametrize(
    ("fontes_revogadas", "valido"),
    [([], False), ([True], False), ([True, False], True), ([False], True)],
)
def test_orientacao_fornecida_exige_fonte_nao_revogada(fontes_revogadas, valido):
    doc = _base()
    modelo = doc["fontes"][0]
    doc["fontes"] = [dict(modelo, indice=i + 1, revogado=r) for i, r in enumerate(fontes_revogadas)]
    doc["minuta_resposta"] = "Texto sem citação."
    doc["resultado_proposto"] = "orientacao_fornecida"
    assert _valido_nos_dois(doc) is valido


def test_orientacao_com_fonte_sem_campo_revogado_conta_como_vigente():
    doc = _base()
    doc["fontes"][0].pop("revogado", None)
    doc["resultado_proposto"] = "orientacao_fornecida"
    assert _valido_nos_dois(doc)
