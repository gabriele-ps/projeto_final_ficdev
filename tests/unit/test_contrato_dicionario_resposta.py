"""Contrato do DicionarioResposta v1 (issue #82, RF10, docs/01 §11).

Garante: schema gerado = arquivo commitado; exemplos válidos no schema e no Pydantic; lista de
permissão de `campos_publicos` imposta igualmente pelos dois; `projetar_publico` nunca vaza campo
interno; compatibilidade com os componentes de `contracts/openapi.yaml`.
"""

from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path
from types import ModuleType
from typing import Any

import jsonschema
import pytest
import yaml
from pydantic import ValidationError

from seplag_ia.dominio import contratos
from seplag_ia.dominio.contratos import (
    CAMPOS_PUBLICOS_OBRIGATORIOS,
    CAMPOS_PUBLICOS_PERMITIDOS,
    DicionarioResposta,
    projetar_publico,
)

RAIZ = Path(__file__).resolve().parents[2]
SCHEMA_PATH = RAIZ / "contracts" / "schemas" / "dicionario_resposta.v1.json"
EXEMPLOS = sorted((RAIZ / "contracts" / "exemplos").glob("dicionario_resposta.v1.exemplo*.json"))
CAMPOS_INTERNOS = {
    "schema_version",
    "dados_extraidos",
    "verificacoes",
    "alertas",
    "resultado_proposto",
    "campos_publicos",
    "versao",
    "situacao",
    "revisao",
    "execucao",
}


@pytest.fixture(scope="module")
def schema() -> dict[str, Any]:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def validador(schema: dict[str, Any]) -> jsonschema.Draft202012Validator:
    return jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
    )


@pytest.fixture(scope="module")
def openapi() -> dict[str, Any]:
    return yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))["components"][
        "schemas"
    ]


@pytest.fixture
def exemplo() -> dict[str, Any]:
    return json.loads(
        (RAIZ / "contracts" / "exemplos" / "dicionario_resposta.v1.exemplo.json").read_text(encoding="utf-8")
    )


def _rejeitado_pelos_dois(validador: jsonschema.Draft202012Validator, dados: dict[str, Any]) -> None:
    assert list(validador.iter_errors(dados)), "schema aceitou dado inválido"
    with pytest.raises(ValidationError):
        DicionarioResposta.model_validate(dados)


# ---------------------------------------------------------------- gerador e schema


def test_arquivo_commitado_igual_a_saida_do_gerador() -> None:
    spec = importlib.util.spec_from_file_location("gerar_schemas", RAIZ / "scripts" / "gerar_schemas.py")
    gerador: ModuleType = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gerador)
    esperado = gerador.serializar(gerador.schema_dicionario_resposta())
    assert SCHEMA_PATH.read_text(encoding="utf-8") == esperado, (
        "schema desatualizado: rode python scripts/gerar_schemas.py"
    )


def test_schema_valido_no_metaschema(schema: dict[str, Any]) -> None:
    jsonschema.Draft202012Validator.check_schema(schema)
    assert schema["$id"].endswith("contracts/schemas/dicionario_resposta.v1.json")
    assert schema["additionalProperties"] is False


def test_anotacoes_da_lista_de_permissao(schema: dict[str, Any]) -> None:
    assert schema["x-campos-publicos-permitidos"] == list(CAMPOS_PUBLICOS_PERMITIDOS)
    assert schema["x-campos-publicos-obrigatorios"] == list(CAMPOS_PUBLICOS_OBRIGATORIOS)
    assert schema["$defs"]["CampoPublico"]["enum"] == list(CAMPOS_PUBLICOS_PERMITIDOS)
    assert set(CAMPOS_PUBLICOS_OBRIGATORIOS) < set(CAMPOS_PUBLICOS_PERMITIDOS)
    assert not set(CAMPOS_PUBLICOS_PERMITIDOS) & CAMPOS_INTERNOS


# ---------------------------------------------------------------- exemplos


def test_ha_exemplo_com_e_sem_pendencias_publicadas() -> None:
    listas = [json.loads(p.read_text(encoding="utf-8"))["campos_publicos"] for p in EXEMPLOS]
    assert any("pendencias" in c for c in listas)
    assert any("pendencias" not in c for c in listas)


@pytest.mark.parametrize("caminho", EXEMPLOS, ids=lambda p: p.name)
def test_exemplo_valido_no_schema_e_no_pydantic(
    caminho: Path, validador: jsonschema.Draft202012Validator
) -> None:
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    assert not list(validador.iter_errors(dados))
    modelo = DicionarioResposta.model_validate(dados)
    assert validador.is_valid(modelo.model_dump(mode="json"))


# ---------------------------------------------------------------- campos_publicos


def test_campo_publico_fora_do_enum_rejeitado(
    validador: jsonschema.Draft202012Validator, exemplo: dict[str, Any]
) -> None:
    exemplo["campos_publicos"] = [*CAMPOS_PUBLICOS_OBRIGATORIOS, "dados_extraidos"]
    _rejeitado_pelos_dois(validador, exemplo)


@pytest.mark.parametrize("faltando", CAMPOS_PUBLICOS_OBRIGATORIOS)
def test_faltar_obrigatorio_em_campos_publicos_rejeitado(
    faltando: str, validador: jsonschema.Draft202012Validator, exemplo: dict[str, Any]
) -> None:
    exemplo["campos_publicos"] = [c for c in CAMPOS_PUBLICOS_OBRIGATORIOS if c != faltando]
    _rejeitado_pelos_dois(validador, exemplo)


def test_campo_publico_repetido_rejeitado(
    validador: jsonschema.Draft202012Validator, exemplo: dict[str, Any]
) -> None:
    exemplo["campos_publicos"] = [*CAMPOS_PUBLICOS_OBRIGATORIOS, "fontes"]
    _rejeitado_pelos_dois(validador, exemplo)


# ---------------------------------------------------------------- estrutura fechada


def test_campo_extra_no_topo_rejeitado(
    validador: jsonschema.Draft202012Validator, exemplo: dict[str, Any]
) -> None:
    exemplo["justificativa_interna"] = "não deveria existir"
    _rejeitado_pelos_dois(validador, exemplo)


def test_campo_extra_em_fonte_rejeitado(
    validador: jsonschema.Draft202012Validator, exemplo: dict[str, Any]
) -> None:
    exemplo["fontes"][0]["score"] = 0.93
    _rejeitado_pelos_dois(validador, exemplo)


def test_chave_de_dados_extraidos_fora_do_padrao_rejeitada(
    validador: jsonschema.Draft202012Validator, exemplo: dict[str, Any]
) -> None:
    exemplo["dados_extraidos"]["CPF Completo"] = exemplo["dados_extraidos"]["cpf"]
    _rejeitado_pelos_dois(validador, exemplo)


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("protocolo", "SEPLAG-26-123"),
        ("categoria", "SEP11"),
        ("situacao", "publicada"),
        ("schema_version", "2.0"),
        ("versao", 0),
        ("minuta_resposta", ""),
    ],
)
def test_valores_invalidos_rejeitados(
    campo: str, valor: Any, validador: jsonschema.Draft202012Validator, exemplo: dict[str, Any]
) -> None:
    exemplo[campo] = valor
    _rejeitado_pelos_dois(validador, exemplo)


@pytest.mark.parametrize(
    "revisao",
    [
        {"decisao": "aprovada", "revisor_id": "r1", "data": "2026-12-05T14:30:00-04:00"},
        {"decisao": "reprovada", "revisor_id": "r1", "data": "2026-12-05T14:30:00-04:00"},
        {
            "decisao": "correcao",
            "revisor_id": "r1",
            "data": "2026-12-05T14:30:00-04:00",
            "justificativa": "x",
        },
    ],
    ids=["aprovada_sem_versao", "reprovada_sem_justificativa", "correcao_justificativa_curta"],
)
def test_revisao_incoerente_rejeitada(
    revisao: dict[str, Any], validador: jsonschema.Draft202012Validator, exemplo: dict[str, Any]
) -> None:
    exemplo["revisao"] = revisao
    _rejeitado_pelos_dois(validador, exemplo)


@pytest.mark.parametrize(
    ("caminho", "valor"),
    [
        (
            ("revisao",),
            {"decisao": "aprovada", "revisor_id": "r1", "data": "2026-12-05T14:30:00", "versao_aprovada": 1},
        ),
        (("fontes", 0, "data_acesso"), "2026-12-01T00:00:00"),
        (("fontes", 0, "data_acesso"), 1764547200),
        (("fontes", 0, "data_acesso"), "01/12/2026"),
        (("pendencias",), [{"codigo": "DOC_AUSENTE", "descricao": "x", "prazo": "2026-12-20T00:00:00Z"}]),
        (("pendencias",), [{"codigo": "DOC_AUSENTE", "descricao": "x", "prazo": 20261220}]),
        (("fontes", 0, "url"), "http://"),
        (("fontes", 0, "url"), "https:// espaco"),
        (("dados_extraidos", "cpf", "valor"), {"aninhado": 1}),
        (("dados_extraidos", "cpf", "valor"), [[1, 2]]),
    ],
    ids=[
        "revisao_data_sem_fuso",
        "data_acesso_com_hora",
        "data_acesso_timestamp",
        "data_acesso_formato_br",
        "prazo_com_hora",
        "prazo_numero",
        "url_sem_host",
        "url_com_espaco",
        "valor_objeto",
        "valor_lista_aninhada",
    ],
)
def test_concordancia_schema_pydantic_em_formatos(
    caminho: tuple[Any, ...], valor: Any, validador: jsonschema.Draft202012Validator, exemplo: dict[str, Any]
) -> None:
    alvo = exemplo
    for chave in caminho[:-1]:
        alvo = alvo[chave]
    alvo[caminho[-1]] = valor
    _rejeitado_pelos_dois(validador, exemplo)


def test_valor_extraido_aceita_lista_de_escalares(
    validador: jsonschema.Draft202012Validator, exemplo: dict[str, Any]
) -> None:
    exemplo["dados_extraidos"]["dependentes"] = {
        "valor": ["Ana Ficticia", 7, None, True],
        "origem": {"arquivo_id": "planilha-ficticia", "linha": 2},
    }
    assert validador.is_valid(exemplo)
    modelo = DicionarioResposta.model_validate(exemplo)
    assert modelo.dados_extraidos["dependentes"].valor == ["Ana Ficticia", 7, None, True]


def test_justificativa_so_com_espacos_rejeitada_pelo_pydantic(exemplo: dict[str, Any]) -> None:
    """O schema só vê minLength sobre o texto bruto; o Pydantic conta sem espaços (btrim do banco)."""
    exemplo["revisao"] = {
        "decisao": "reprovada",
        "revisor_id": "r1",
        "data": "2026-12-05T14:30:00-04:00",
        "justificativa": "  ab      ",
    }
    with pytest.raises(ValidationError):
        DicionarioResposta.model_validate(exemplo)


def test_erro_de_validacao_nao_expoe_valor(exemplo: dict[str, Any]) -> None:
    """LGPD: ValidationError não carrega o valor recebido (pode ser PII e ir parar em log)."""
    exemplo["dados_extraidos"]["nome_solicitante"] = {
        "valor": {"nome": "Fulano Ficticio da Silva"},
        "origem": {},
    }
    exemplo["dados_extraidos"]["Nome Errado"] = {"valor": "Fulano Ficticio da Silva", "origem": {}}
    with pytest.raises(ValidationError) as erro:
        DicionarioResposta.model_validate(exemplo)
    assert "Fulano" not in str(erro.value)
    assert "Fulano" not in repr(erro.value)


# ---------------------------------------------------------------- projeção pública


@pytest.mark.parametrize("caminho", EXEMPLOS, ids=lambda p: p.name)
def test_projetar_publico_so_lista_de_permissao(caminho: Path) -> None:
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    publico = projetar_publico(dados)
    assert set(publico) <= set(CAMPOS_PUBLICOS_PERMITIDOS)
    assert not set(publico) & CAMPOS_INTERNOS
    assert set(publico) == set(dados["campos_publicos"])
    assert list(publico) == [c for c in CAMPOS_PUBLICOS_PERMITIDOS if c in dados["campos_publicos"]]
    assert publico["protocolo"] == dados["protocolo"]
    json.dumps(publico)  # serializável


def test_pendencias_so_quando_listada(exemplo: dict[str, Any]) -> None:
    exemplo["pendencias"] = [{"codigo": "DOC_AUSENTE", "descricao": "Envie o documento X (fictício)."}]
    assert "pendencias" not in projetar_publico(exemplo)
    exemplo["campos_publicos"] = [*CAMPOS_PUBLICOS_OBRIGATORIOS, "pendencias"]
    assert projetar_publico(exemplo)["pendencias"][0]["codigo"] == "DOC_AUSENTE"


def test_projetar_publico_aceita_modelo_e_nao_altera_entrada(exemplo: dict[str, Any]) -> None:
    original = copy.deepcopy(exemplo)
    modelo = DicionarioResposta.model_validate(exemplo)
    assert projetar_publico(modelo) == projetar_publico(exemplo)
    assert exemplo == original


def test_projetar_publico_revalida_modelo_burlado(exemplo: dict[str, Any]) -> None:
    """Defesa em profundidade: instância burlada (sem validação) é revalidada e rejeitada."""
    modelo = DicionarioResposta.model_validate(exemplo)
    burlado = modelo.model_copy(update={"campos_publicos": [*modelo.campos_publicos, "dados_extraidos"]})
    with pytest.raises(ValidationError):
        projetar_publico(burlado)


def test_projetar_publico_rejeita_dict_invalido(exemplo: dict[str, Any]) -> None:
    exemplo["campos_publicos"] = ["protocolo"]
    with pytest.raises(ValidationError):
        projetar_publico(exemplo)


# ---------------------------------------------------------------- compatibilidade com o OpenAPI


@pytest.mark.parametrize("nome", ["CampoPublico", "CodigoPendencia", "CodigoServico", "SituacaoSolicitacao"])
def test_enums_iguais_ao_openapi(nome: str, schema: dict[str, Any], openapi: dict[str, Any]) -> None:
    assert schema["$defs"][nome]["enum"] == openapi[nome]["enum"]
    assert [m.value for m in getattr(contratos, nome)] == openapi[nome]["enum"]


def test_protocolo_igual_ao_openapi(schema: dict[str, Any], openapi: dict[str, Any]) -> None:
    assert schema["properties"]["protocolo"]["pattern"] == openapi["Protocolo"]["pattern"]


@pytest.mark.parametrize(("nosso", "deles"), [("Citacao", "Citacao"), ("Pendencia", "Pendencia")])
def test_chaves_e_obrigatorios_compativeis_com_openapi(
    nosso: str, deles: str, schema: dict[str, Any], openapi: dict[str, Any]
) -> None:
    assert set(schema["$defs"][nosso]["properties"]) == set(openapi[deles]["properties"])
    assert set(openapi[deles]["required"]) <= set(schema["$defs"][nosso]["required"])


def test_dicionario_compativel_com_componente_provisorio(
    schema: dict[str, Any], openapi: dict[str, Any]
) -> None:
    provisorio = openapi["DicionarioResposta"]
    assert set(provisorio["properties"]) == set(schema["properties"])
    assert set(provisorio["required"]) <= set(schema["required"])
    assert (
        schema["$defs"]["ResultadoProposto"]["enum"] == provisorio["properties"]["resultado_proposto"]["enum"]
    )
    assert (
        schema["$defs"]["SituacaoVerificacao"]["enum"]
        == provisorio["properties"]["verificacoes"]["items"]["properties"]["situacao"]["enum"]
    )


def test_projecao_publica_cabe_na_resposta_publicada(openapi: dict[str, Any]) -> None:
    resposta = openapi["RespostaPublicada"]
    assert set(CAMPOS_PUBLICOS_PERMITIDOS) <= set(resposta["properties"])
    assert set(CAMPOS_PUBLICOS_OBRIGATORIOS) <= set(resposta["required"])


def test_data_aceita_date_e_recusa_datetime_em_python() -> None:
    from datetime import date, datetime

    from seplag_ia.dominio.contratos import Pendencia

    simulacao = {"prazo_interno_simulacao": True}
    assert Pendencia(
        codigo="DOC_AUSENTE", descricao="x", prazo=date(2026, 12, 20), **simulacao
    ).prazo == date(2026, 12, 20)
    with pytest.raises(ValidationError):
        Pendencia(codigo="DOC_AUSENTE", descricao="x", prazo=datetime(2026, 12, 20, 10, 0), **simulacao)
