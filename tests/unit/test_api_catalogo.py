"""``GET /v1/termos/vigentes`` (#227) e ``GET /v1/servicos`` (#240): a web depende delas."""

from __future__ import annotations

from pathlib import Path

import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from seplag_ia.api.catalogo import DOCUMENTOS, servicos_ativos
from seplag_ia.api.main import criar_app
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.dominio.autenticacao import VERSOES_VIGENTES
from seplag_ia.dominio.catalogo import carregar_catalogo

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


# --- GET /v1/servicos (#240) ---


def _validador(caminho: str) -> Draft202012Validator:
    schema = CONTRATO["paths"][caminho]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    return Draft202012Validator(
        {**schema, "components": CONTRATO["components"]},
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    )


def test_servicos_publico_e_conforme_contrato() -> None:
    resp = _cliente().get("/v1/servicos")
    assert resp.status_code == 200
    corpo = resp.json()
    assert not [e.message for e in _validador("/v1/servicos").iter_errors(corpo)]
    assert all("prazo_complementacao_dias" not in item for item in corpo)


def test_servicos_sao_os_ativos_do_catalogo_do_dominio() -> None:
    catalogo = carregar_catalogo()
    corpo = _cliente().get("/v1/servicos").json()
    codigos = {item["codigo"] for item in corpo}
    assert codigos and all(catalogo.obter(c).ativo for c in codigos)  # type: ignore[union-attr]
    formais = {item["codigo"] for item in corpo if item["aceita_solicitacao_formal"]}
    assert formais and all(catalogo.aceita_solicitacao(c) for c in formais)


def test_servicos_trazem_a_origem_de_cada_exigencia() -> None:
    """#44: campo da simulação marcado; documento sempre com fonte e, hoje, só em certos casos."""
    sep07 = next(s for s in _cliente().get("/v1/servicos").json() if s["codigo"] == "SEP07")
    assert [c["nome"] for c in sep07["campos_obrigatorios"]] == ["matricula", "tipo_licenca"]
    assert all(c["parametro_interno_simulacao"] and "fonte" not in c for c in sep07["campos_obrigatorios"])
    assert sep07["anexos_obrigatorios"] == []
    assert len(sep07["documentos"]) == 4
    assert all(d["quando"] and d["fonte"]["trecho"] for d in sep07["documentos"])


def test_servicos_omite_inativos_e_canais_sem_fonte() -> None:
    fonte = {"documento_id": "SEP07-DOC-001", "trecho": "Portal oficial."}
    base = {
        "tag": "T",
        "tipo_atendimento": "Orientação",
        "aceita_solicitacao_formal": True,
        "prazo_complementacao_dias": 10,
    }
    dados = {
        "servicos": [
            {
                **base,
                "codigo": "SEP01",
                "nome": "Ativo",
                "canais_oficiais": [
                    {"nome": "Com fonte", "url": "https://www.mt.gov.br", "fonte": fonte},
                    {"nome": "Sem fonte", "url": "https://exemplo.invalido"},
                ],
            },
            {**base, "codigo": "SEP02", "nome": "Inativo", "ativo": False},
        ]
    }
    servicos = servicos_ativos(dados)
    assert [s.codigo for s in servicos] == ["SEP01"]
    assert [c.nome for c in servicos[0].canais_oficiais] == ["Com fonte"]
