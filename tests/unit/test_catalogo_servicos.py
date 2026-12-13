"""Testes do catálogo de serviços (config/dominio/servicos.json) e do seu schema (#12)."""

from __future__ import annotations

import copy
import importlib.util
import json
import re
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import jsonschema
import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[2]
CATALOGO = RAIZ / "config" / "dominio" / "servicos.json"
ESQUEMA = RAIZ / "contracts" / "schemas" / "servicos.v1.json"
FONTE = {"documento_id": "SEP07-DOC-001", "trecho": "trecho fictício de teste"}


@pytest.fixture
def catalogo() -> dict:
    return json.loads(CATALOGO.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def esquema() -> jsonschema.Draft202012Validator:
    conteudo = json.loads(ESQUEMA.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(conteudo)
    return jsonschema.Draft202012Validator(conteudo)


@pytest.fixture(scope="module")
def openapi() -> dict:
    return yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "validar_contratos", RAIZ / "scripts" / "validar_contratos.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_catalogo_valido(catalogo: dict, esquema: jsonschema.Draft202012Validator) -> None:
    assert [e.message for e in esquema.iter_errors(catalogo)] == []


def test_catalogo_igual_a_tabela_dos_requisitos(catalogo: dict) -> None:
    """Código, nome, tag e tipo de atendimento batem com docs/01 §2."""
    texto = (RAIZ / "docs" / "01-requisitos-e-regras.md").read_text(encoding="utf-8")
    linhas = re.findall(r"^\| (SEP\d{2}|GERAL) \| ([^|]+) \| `([^`]+)` \| ([^|]+) \|$", texto, re.M)
    esperado = [(c, n.strip(), t, a.strip().replace("**", "")) for c, n, t, a in linhas]
    assert len(esperado) == 11
    obtido = [(s["codigo"], s["nome"], s["tag"], s["tipo_atendimento"]) for s in catalogo["servicos"]]
    assert obtido == esperado


def test_solicitacao_formal_so_onde_o_tipo_de_atendimento_preve(catalogo: dict) -> None:
    for s in catalogo["servicos"]:
        assert s["aceita_solicitacao_formal"] == ("solicitação" in s["tipo_atendimento"].lower()), s["codigo"]


def test_prazos_sem_fonte_sao_simulacao(catalogo: dict) -> None:
    for s in catalogo["servicos"]:
        assert s["prazo_interno_simulacao"] is (s["fonte_prazo"] is None), s["codigo"]


def test_compativel_com_a_api(catalogo: dict, openapi: dict) -> None:
    """Todo serviço do catálogo atende ao schema ServicoAdmin do contrato OpenAPI."""
    validador = jsonschema.Draft202012Validator(
        {"$ref": "#/components/schemas/ServicoAdmin", "components": openapi["components"]}
    )
    for s in catalogo["servicos"]:
        assert [e.message for e in validador.iter_errors(s)] == [], s["codigo"]


def _duplicar_codigo(c: dict) -> None:
    c["servicos"][1]["codigo"] = "SEP01"


def _remover_servico(c: dict) -> None:
    c["servicos"].pop()


def _prazo_legal_sem_fonte(c: dict) -> None:
    c["servicos"][0]["prazo_interno_simulacao"] = False


def _simulacao_com_fonte(c: dict) -> None:
    c["servicos"][0]["fonte_prazo"] = FONTE


def _canal_sem_fonte(c: dict) -> None:
    c["servicos"][0]["canais_oficiais"] = [{"nome": "Canal fictício", "url": "https://exemplo.gov.br"}]


def _opcao_sem_opcoes(c: dict) -> None:
    c["servicos"][0]["campos_obrigatorios"] = [{"nome": "tipo", "rotulo": "Tipo", "tipo": "opcao"}]


def _prazo_zero(c: dict) -> None:
    c["servicos"][0]["prazo_complementacao_dias"] = 0


def _campo_desconhecido(c: dict) -> None:
    c["servicos"][0]["extra"] = 1


def _opcoes_em_campo_texto(c: dict) -> None:
    c["servicos"][0]["campos_obrigatorios"] = [
        {"nome": "tipo", "rotulo": "Tipo", "tipo": "texto", "opcoes": ["A"]}
    ]


def _nome_em_branco(c: dict) -> None:
    c["servicos"][0]["nome"] = "   "


def _url_com_espacos(c: dict) -> None:
    c["servicos"][0]["canais_oficiais"] = [{"nome": "Canal", "url": "https:// nao e url", "fonte": FONTE}]


@pytest.mark.parametrize(
    "estragar",
    [
        _duplicar_codigo,
        _remover_servico,
        _prazo_legal_sem_fonte,
        _simulacao_com_fonte,
        _canal_sem_fonte,
        _opcao_sem_opcoes,
        _prazo_zero,
        _campo_desconhecido,
        _opcoes_em_campo_texto,
        _nome_em_branco,
        _url_com_espacos,
    ],
)
def test_schema_rejeita(
    catalogo: dict, esquema: jsonschema.Draft202012Validator, estragar: Callable[[dict], None]
) -> None:
    alterado = copy.deepcopy(catalogo)
    estragar(alterado)
    assert not esquema.is_valid(alterado)


def test_servico_preenchido_atende_ao_schema_e_a_api(
    catalogo: dict, esquema: jsonschema.Draft202012Validator, openapi: dict
) -> None:
    catalogo["servicos"][0].update(
        prazo_interno_simulacao=False,
        fonte_prazo=FONTE,
        canais_oficiais=[{"nome": "Canal fictício", "url": "https://exemplo.gov.br", "fonte": FONTE}],
        campos_obrigatorios=[{"nome": "tipo", "rotulo": "Tipo", "tipo": "opcao", "opcoes": ["A"]}],
    )
    assert esquema.is_valid(catalogo)
    api = {"$ref": "#/components/schemas/ServicoAdmin", "components": openapi["components"]}
    assert jsonschema.Draft202012Validator(api).is_valid(catalogo["servicos"][0])


def test_script_aceita_o_catalogo_do_repositorio(script: ModuleType) -> None:
    assert script._validar_config_dominio(CATALOGO, ESQUEMA) == 0


@pytest.mark.parametrize(
    ("conteudo", "mensagem"),
    [(None, "arquivo ausente"), ("{", "ERRO"), ('{"schema_version": "1.0"}', "servicos")],
)
def test_script_acusa_catalogo_ruim(
    script: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture, conteudo: str | None, mensagem: str
) -> None:
    arquivo = tmp_path / "servicos.json"
    if conteudo is not None:
        arquivo.write_text(conteudo, encoding="utf-8")
    assert script._validar_config_dominio(arquivo, ESQUEMA) == 1
    assert mensagem in capsys.readouterr().out


@pytest.mark.parametrize("conteudo", [None, "{", '{"type": "inexistente"}'])
def test_script_acusa_schema_ruim(
    script: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture, conteudo: str | None
) -> None:
    esquema_ruim = tmp_path / "servicos.v1.json"
    if conteudo is not None:
        esquema_ruim.write_text(conteudo, encoding="utf-8")
    assert script._validar_config_dominio(CATALOGO, esquema_ruim) == 1
    assert "servicos.v1.json" in capsys.readouterr().out
