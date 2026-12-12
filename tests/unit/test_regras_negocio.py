"""Testes de config/dominio/regras.json, do seu schema e da coerência com os outros contratos (#44)."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import jsonschema
import pytest
import yaml

RAIZ = Path(__file__).resolve().parents[2]
DOMINIO = RAIZ / "config" / "dominio"
ESQUEMAS = RAIZ / "contracts" / "schemas"
FONTE = {"documento_id": "GERAL-DOC-001", "trecho": "trecho fictício de teste"}


@pytest.fixture
def regras() -> dict:
    return json.loads((DOMINIO / "regras.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def servicos() -> list[dict]:
    return json.loads((DOMINIO / "servicos.json").read_text(encoding="utf-8"))["servicos"]


@pytest.fixture(scope="module")
def esquema() -> jsonschema.Draft202012Validator:
    conteudo = json.loads((ESQUEMAS / "regras.v1.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(conteudo)
    return jsonschema.Draft202012Validator(conteudo)


@pytest.fixture(scope="module")
def requisitos() -> dict[str, str]:
    """Texto de cada RN da tabela de docs/01 §7."""
    texto = (RAIZ / "docs" / "01-requisitos-e-regras.md").read_text(encoding="utf-8")
    return dict(re.findall(r"^\| (RN\d{2}) \| (.+) \|$", texto, re.M))


@pytest.fixture
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "validar_contratos", RAIZ / "scripts" / "validar_contratos.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_regras_validas(regras: dict, esquema: jsonschema.Draft202012Validator) -> None:
    assert [e.message for e in esquema.iter_errors(regras)] == []


def test_valores_iguais_aos_requisitos(regras: dict, requisitos: dict[str, str]) -> None:
    valor = {nome: p["valor"] for nome, p in regras["parametros"].items()}
    lai = regras["prazos_legais"]["lai_resposta_pedido"]
    assert f"descrição ≥ {valor['descricao_minima_caracteres']} caracteres" in requisitos["RN02"]
    assert f"Alertas em D-{valor['alerta_sla_revisao_antecedencia_dias']}" in requisitos["RN04"]
    similaridade = f"{valor['duplicidade_similaridade_minima']:.2f}".replace(".", ",")
    assert f"≥ {similaridade} em {valor['duplicidade_janela_dias']} dias" in requisitos["RN05"]
    assert (
        f"Lei 12.527/2011, {lai['dispositivo']}: {lai['prazo_dias']} dias, "
        f"prorrogáveis por mais {lai['prorrogacao_dias']}" in requisitos["RN04"]
    )


def test_valores_iguais_ao_openapi(regras: dict) -> None:
    esquemas = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))[
        "components"
    ]["schemas"]
    parametros = regras["parametros"]
    descricao = esquemas["SolicitacaoEntrada"]["properties"]["descricao"]
    assert parametros["descricao_minima_caracteres"]["valor"] == descricao["minLength"]
    minutos = parametros["retomada_solicitacao_parada_minutos"]["valor"]
    assert f"(config, padrão {minutos})" in esquemas["TarefaJob"]["description"]


def test_prazos_simulados_dos_servicos_seguem_o_padrao_dos_requisitos(
    servicos: list[dict], requisitos: dict[str, str]
) -> None:
    """Os prazos existem só em servicos.json; sem fonte, valem os padrões da RN02 e da RN04."""
    complementacao = int(re.search(r"padrão (\d+)", requisitos["RN02"])[1])
    sla = int(re.search(r"até (\d+) dias úteis", requisitos["RN04"])[1])
    for s in servicos:
        if s["prazo_interno_simulacao"]:
            prazos = (s["prazo_complementacao_dias"], s["sla_revisao_dias_uteis"])
            assert prazos == (complementacao, sla), s["codigo"]


def test_alertas_saem_antes_do_vencimento(regras: dict, servicos: list[dict]) -> None:
    p = regras["parametros"]
    for s in servicos:
        assert p["alerta_complementacao_antecedencia_dias"]["valor"] < s["prazo_complementacao_dias"]
        assert p["alerta_sla_revisao_antecedencia_dias"]["valor"] < s["sla_revisao_dias_uteis"]


def _repetir_prazo_do_servico(r: dict) -> None:
    r["parametros"]["prazo_complementacao_dias"] = r["parametros"]["duplicidade_janela_dias"]


def _desligar_aprovacao_humana(r: dict) -> None:
    r["parametros"]["exige_aprovacao_humana"] = False


def _remover_parametro(r: dict) -> None:
    del r["parametros"]["duplicidade_janela_dias"]


def _oficial_sem_fonte(r: dict) -> None:
    r["parametros"]["duplicidade_janela_dias"]["parametro_interno_simulacao"] = False


def _simulacao_com_fonte(r: dict) -> None:
    r["parametros"]["duplicidade_janela_dias"]["fonte"] = FONTE


def _sem_marcacao(r: dict) -> None:
    del r["parametros"]["duplicidade_janela_dias"]["parametro_interno_simulacao"]


def _similaridade_acima_de_um(r: dict) -> None:
    r["parametros"]["duplicidade_similaridade_minima"]["valor"] = 85


def _unidade_trocada(r: dict) -> None:
    r["parametros"]["alerta_sla_revisao_antecedencia_dias"]["unidade"] = "dias_corridos"


def _regra_trocada(r: dict) -> None:
    r["parametros"]["duplicidade_janela_dias"]["regra"] = "RN01"


def _lai_verificada_sem_fonte(r: dict) -> None:
    r["prazos_legais"]["lai_resposta_pedido"]["verificacao"] = "verificada"


def _lai_pendente_com_fonte(r: dict) -> None:
    r["prazos_legais"]["lai_resposta_pedido"]["fonte"] = FONTE


@pytest.mark.parametrize(
    "estragar",
    [
        _repetir_prazo_do_servico,
        _desligar_aprovacao_humana,
        _remover_parametro,
        _oficial_sem_fonte,
        _simulacao_com_fonte,
        _sem_marcacao,
        _similaridade_acima_de_um,
        _unidade_trocada,
        _regra_trocada,
        _lai_verificada_sem_fonte,
        _lai_pendente_com_fonte,
    ],
)
def test_schema_rejeita(
    regras: dict, esquema: jsonschema.Draft202012Validator, estragar: Callable[[dict], None]
) -> None:
    estragar(regras)
    assert not esquema.is_valid(regras)


def test_schema_aceita_itens_com_fonte(regras: dict, esquema: jsonschema.Draft202012Validator) -> None:
    regras["parametros"]["duplicidade_janela_dias"].update(parametro_interno_simulacao=False, fonte=FONTE)
    regras["prazos_legais"]["lai_resposta_pedido"].update(verificacao="verificada", fonte=FONTE)
    assert esquema.is_valid(regras)


def test_script_valida_regras_e_servicos(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas = []
    monkeypatch.setattr(
        script, "_validar_config_dominio", lambda a, e: chamadas.append((a.name, e.name)) or 0
    )
    assert script.main() == 0
    assert chamadas == [("servicos.json", "servicos.v1.json"), ("regras.json", "regras.v1.json")]


def test_script_acusa_regras_ruins(
    script: ModuleType, tmp_path: Path, regras: dict, capsys: pytest.CaptureFixture
) -> None:
    _oficial_sem_fonte(regras)
    arquivo = tmp_path / "regras.json"
    arquivo.write_text(json.dumps(regras), encoding="utf-8")
    assert script._validar_config_dominio(arquivo, ESQUEMAS / "regras.v1.json") == 1
    assert "duplicidade_janela_dias.fonte" in capsys.readouterr().out


def test_alerta_de_complementacao_igual_ao_fluxo_de_notificacoes(regras: dict) -> None:
    """docs/02 §14 (J2: "Complementação D-2") é a referência do alerta ao solicitante."""
    texto = (RAIZ / "docs" / "02-arquitetura-e-fluxogramas.md").read_text(encoding="utf-8")
    dias = int(re.search(r"Complementação D-(\d+)", texto)[1])
    assert regras["parametros"]["alerta_complementacao_antecedencia_dias"]["valor"] == dias


def _alterar(chave: str, campo: str, valor: object) -> Callable[[dict], None]:
    def alterar(r: dict) -> None:
        r["parametros"][chave][campo] = valor

    return alterar


@pytest.mark.parametrize(
    "estragar",
    [
        pytest.param(_alterar("duplicidade_janela_dias", "valor", "30"), id="valor_texto"),
        pytest.param(_alterar("duplicidade_janela_dias", "valor", True), id="valor_booleano"),
        pytest.param(_alterar("duplicidade_janela_dias", "valor", 30.5), id="inteiro_fracionado"),
        pytest.param(_alterar("duplicidade_janela_dias", "valor", 0), id="janela_zero"),
        pytest.param(_alterar("duplicidade_janela_dias", "valor", 366), id="janela_acima_do_limite"),
        pytest.param(_alterar("descricao_minima_caracteres", "valor", 0), id="descricao_zero"),
        pytest.param(_alterar("descricao_minima_caracteres", "valor", 5001), id="descricao_acima_da_api"),
        pytest.param(_alterar("duplicidade_similaridade_minima", "valor", 0), id="similaridade_zero"),
        pytest.param(
            _alterar("retomada_solicitacao_parada_minutos", "valor", 1441), id="retomada_acima_de_um_dia"
        ),
        pytest.param(
            _alterar("retomada_solicitacao_parada_minutos", "regra", "RN01"), id="retomada_com_regra"
        ),
        pytest.param(_alterar("duplicidade_janela_dias", "extra", 1), id="chave_desconhecida_no_parametro"),
        pytest.param(_alterar("duplicidade_janela_dias", "descricao", "  "), id="descricao_em_branco"),
        pytest.param(
            lambda r: r["parametros"]["duplicidade_janela_dias"].update(
                parametro_interno_simulacao=False, fonte={**FONTE, "documento_id": "X"}
            ),
            id="fonte_com_documento_invalido",
        ),
        pytest.param(
            lambda r: r["prazos_legais"]["lai_resposta_pedido"].update(
                verificacao="verificada", fonte={"documento_id": "GERAL-DOC-001", "trecho": " "}
            ),
            id="fonte_com_trecho_em_branco",
        ),
        pytest.param(
            lambda r: r["prazos_legais"]["lai_resposta_pedido"].update(prazo_dias=0), id="lai_prazo_zero"
        ),
        pytest.param(lambda r: r["prazos_legais"].update(outra_lei={}), id="prazo_legal_desconhecido"),
        pytest.param(lambda r: r.update(schema_version="2.0"), id="versao_desconhecida"),
        pytest.param(lambda r: r.pop("prazos_legais"), id="sem_prazos_legais"),
    ],
)
def test_schema_rejeita_valores_invalidos(
    regras: dict, esquema: jsonschema.Draft202012Validator, estragar: Callable[[dict], None]
) -> None:
    estragar(regras)
    assert not esquema.is_valid(regras)


@pytest.mark.parametrize(
    ("chave", "valor"),
    [
        ("duplicidade_janela_dias", 1),
        ("duplicidade_janela_dias", 365),
        ("descricao_minima_caracteres", 5000),
        ("duplicidade_similaridade_minima", 0.01),
        ("retomada_solicitacao_parada_minutos", 1440),
    ],
)
def test_schema_aceita_limites(
    regras: dict, esquema: jsonschema.Draft202012Validator, chave: str, valor: float
) -> None:
    regras["parametros"][chave]["valor"] = valor
    assert esquema.is_valid(regras)


@pytest.fixture
def raiz_falsa(script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Cópia de contracts/ e config/ numa raiz temporária, para o main() do script."""
    shutil.copytree(RAIZ / "contracts", tmp_path / "contracts")
    shutil.copytree(DOMINIO, tmp_path / "config" / "dominio")
    monkeypatch.setattr(script, "RAIZ", tmp_path)
    return tmp_path


def test_script_main_aceita_a_copia_do_repositorio(script: ModuleType, raiz_falsa: Path) -> None:
    assert script.main() == 0


@pytest.mark.parametrize(
    ("conteudo", "mensagem"),
    [
        (None, "config/dominio/regras.json: arquivo ausente"),
        ("{", "regras.json"),
        ('{"schema_version": "1.0", "parametros": {}}', "prazos_legais"),
    ],
)
def test_script_main_falha_com_regras_ruins(
    script: ModuleType,
    raiz_falsa: Path,
    capsys: pytest.CaptureFixture,
    conteudo: str | None,
    mensagem: str,
) -> None:
    arquivo = raiz_falsa / "config" / "dominio" / "regras.json"
    if conteudo is None:
        arquivo.unlink()
    else:
        arquivo.write_text(conteudo, encoding="utf-8")
    assert script.main() == 1
    saida = capsys.readouterr().out
    assert mensagem.replace("/", "\\") in saida.replace("/", "\\")
    assert saida.strip().endswith("erro(s)")
