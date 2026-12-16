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

from seplag_ia.dominio import solicitacoes_modelos
from seplag_ia.ia.solicitacao import regras as regras_ia

RAIZ = Path(__file__).resolve().parents[2]
DOMINIO = RAIZ / "config" / "dominio"
ESQUEMAS = RAIZ / "contracts" / "schemas"
FONTE = {"documento_id": "GERAL-DOC-001", "trecho": "trecho fictício de teste"}
JANELA = "$.parametros.duplicidade_janela_dias"
DESCRICAO = "$.parametros.descricao_minima_caracteres"
SIMILARIDADE = "$.parametros.duplicidade_similaridade_minima"
RETOMADA = "$.parametros.retomada_solicitacao_parada_minutos"
LAI = "$.prazos_legais.lai_resposta_pedido"
PRAZO_LEGAL = {
    "regra": "RN04",
    "norma": "Lei 12.527/2011 (Lei de Acesso à Informação)",
    "dispositivo": "dispositivo fictício de teste",
    "prazo_dias": 1,
    "prorrogacao_dias": 0,
    "referencia": "referência fictícia de teste",
    "verificacao": "verificada",
    "fonte": FONTE,
}


def _conferir_trecho(trecho: str, texto: str, origem: str) -> None:
    assert trecho in texto, (
        f"{origem} não contém mais {trecho!r}: o valor ou a redação mudou. "
        "Confira config/dominio/regras.json e este teste."
    )


def _ler_numero(padrao: str, texto: str, origem: str) -> int:
    achado = re.search(padrao, texto)
    assert achado, f"{origem}: padrão {padrao!r} não encontrado, a redação mudou. Atualize este teste."
    return int(achado[1])


def _conferir_rejeicao(
    esquema: jsonschema.Draft202012Validator, regras: dict, caminho: str, palavra_chave: str
) -> None:
    """O único motivo da recusa é o esperado: caminho do erro e palavra-chave do schema."""
    assert {(e.json_path, e.validator) for e in esquema.iter_errors(regras)} == {(caminho, palavra_chave)}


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
    """Texto da RF21 (docs/01 §4) e de cada RN usada aqui (docs/01 §7)."""
    texto = (RAIZ / "docs" / "01-requisitos-e-regras.md").read_text(encoding="utf-8")
    linhas = dict(re.findall(r"^\| (RF21|RN\d{2}) \| (.+) \|$", texto, re.M))
    faltando = {"RF21", "RN02", "RN04", "RN05"} - linhas.keys()
    assert not faltando, f"docs/01: linhas {sorted(faltando)} não encontradas nas tabelas de requisitos"
    return linhas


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
    similaridade = f"{valor['duplicidade_similaridade_minima']:.2f}".replace(".", ",")
    for regra, trecho in [
        ("RN02", f"descrição ≥ {valor['descricao_minima_caracteres']} caracteres"),
        ("RN04", f"Alertas em D-{valor['alerta_sla_revisao_antecedencia_dias']} "),
        ("RN05", f"≥ {similaridade} em {valor['duplicidade_janela_dias']} dias"),
    ]:
        _conferir_trecho(trecho, requisitos[regra], f"docs/01 §7 ({regra})")


def test_valores_iguais_ao_openapi(regras: dict) -> None:
    esquemas = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))[
        "components"
    ]["schemas"]
    parametros = regras["parametros"]
    descricao = esquemas["SolicitacaoEntrada"]["properties"]["descricao"]
    assert parametros["descricao_minima_caracteres"]["valor"] == descricao["minLength"], (
        "descricao_minima_caracteres difere do minLength de SolicitacaoEntrada.descricao no OpenAPI"
    )
    valor = parametros["descricao_minima_caracteres"]["valor"]
    assert valor == solicitacoes_modelos.DESCRICAO_MINIMA_CARACTERES == regras_ia.DESCRICAO_MINIMA_CARACTERES
    minutos = parametros["retomada_solicitacao_parada_minutos"]["valor"]
    _conferir_trecho(
        f"(config, padrão {minutos})",
        esquemas["TarefaJob"]["description"],
        "contracts/openapi.yaml (TarefaJob)",
    )


def test_prazos_simulados_dos_servicos_seguem_o_padrao_dos_requisitos(
    servicos: list[dict], requisitos: dict[str, str]
) -> None:
    """Os prazos existem só em servicos.json; sem fonte, valem os padrões da RN02 e da RN04."""
    complementacao = _ler_numero(r"padrão (\d+)", requisitos["RN02"], "docs/01 §7 (RN02)")
    sla = _ler_numero(r"até (\d+) dias úteis", requisitos["RN04"], "docs/01 §7 (RN04)")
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


@pytest.mark.parametrize(
    ("estragar", "caminho", "palavra_chave"),
    [
        (_repetir_prazo_do_servico, "$.parametros", "additionalProperties"),
        (_desligar_aprovacao_humana, "$.parametros", "additionalProperties"),
        (_remover_parametro, "$.parametros", "required"),
        (_oficial_sem_fonte, f"{JANELA}.fonte", "type"),
        (_simulacao_com_fonte, f"{JANELA}.fonte", "type"),
        (_sem_marcacao, JANELA, "required"),
        (_similaridade_acima_de_um, f"{SIMILARIDADE}.valor", "maximum"),
        (_unidade_trocada, "$.parametros.alerta_sla_revisao_antecedencia_dias.unidade", "const"),
        (_regra_trocada, f"{JANELA}.regra", "const"),
    ],
)
def test_schema_rejeita(
    regras: dict,
    esquema: jsonschema.Draft202012Validator,
    estragar: Callable[[dict], None],
    caminho: str,
    palavra_chave: str,
) -> None:
    estragar(regras)
    _conferir_rejeicao(esquema, regras, caminho, palavra_chave)


def test_schema_aceita_itens_com_fonte(regras: dict, esquema: jsonschema.Draft202012Validator) -> None:
    regras["parametros"]["duplicidade_janela_dias"].update(parametro_interno_simulacao=False, fonte=FONTE)
    assert esquema.is_valid(regras)


def test_schema_aceita_prazo_legal_verificado(regras: dict, esquema: jsonschema.Draft202012Validator) -> None:
    assert "prazos_legais" not in regras  # nenhum prazo legal tem fonte no acervo ainda
    regras["prazos_legais"] = {"lai_resposta_pedido": PRAZO_LEGAL}
    assert esquema.is_valid(regras)


@pytest.mark.parametrize(
    ("mudanca", "campo", "palavra_chave"),
    [
        ({"verificacao": "pendente"}, ".verificacao", "const"),
        ({"fonte": None}, ".fonte", "type"),
        ({"fonte": {"documento_id": "GERAL-DOC-001", "trecho": " "}}, ".fonte.trecho", "pattern"),
        ({"regra": "RN01"}, ".regra", "const"),
        ({"norma": "outra"}, ".norma", "const"),
        ({"prazo_dias": 0}, ".prazo_dias", "minimum"),
    ],
)
def test_prazo_legal_sem_fonte_verificada_e_recusado(
    regras: dict, esquema: jsonschema.Draft202012Validator, mudanca: dict, campo: str, palavra_chave: str
) -> None:
    regras["prazos_legais"] = {"lai_resposta_pedido": PRAZO_LEGAL | mudanca}
    _conferir_rejeicao(esquema, regras, LAI + campo, palavra_chave)


@pytest.mark.parametrize("campo", ["verificacao", "fonte"])
def test_prazo_legal_exige_verificacao_e_fonte(
    regras: dict, esquema: jsonschema.Draft202012Validator, campo: str
) -> None:
    regras["prazos_legais"] = {"lai_resposta_pedido": {c: v for c, v in PRAZO_LEGAL.items() if c != campo}}
    _conferir_rejeicao(esquema, regras, LAI, "required")


def test_script_valida_regras_e_servicos(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    chamadas = []
    monkeypatch.setattr(
        script, "_validar_config_dominio", lambda a, e: chamadas.append((a.name, e.name)) or 0
    )
    assert script.main() == 0
    nomes = ("servicos", "regras", "retencao")
    assert chamadas == [(f"{n}.json", f"{n}.v1.json") for n in nomes]


def test_script_acusa_regras_ruins(
    script: ModuleType, tmp_path: Path, regras: dict, capsys: pytest.CaptureFixture
) -> None:
    _oficial_sem_fonte(regras)
    arquivo = tmp_path / "regras.json"
    arquivo.write_text(json.dumps(regras), encoding="utf-8")
    assert script._validar_config_dominio(arquivo, ESQUEMAS / "regras.v1.json") == 1
    assert "duplicidade_janela_dias.fonte" in capsys.readouterr().out


def test_alerta_de_complementacao_igual_a_rf21(regras: dict, requisitos: dict[str, str]) -> None:
    """A RF21 define o D-2; docs/02 §14 (J2) só o repete no fluxo do job diário."""
    valor = regras["parametros"]["alerta_complementacao_antecedencia_dias"]["valor"]
    fluxo = (RAIZ / "docs" / "02-arquitetura-e-fluxogramas.md").read_text(encoding="utf-8")
    for padrao, texto, origem in [
        (r"prazo de complementação em D-(\d+)", requisitos["RF21"], "docs/01 §4 (RF21)"),
        (r"Complementação D-(\d+)", fluxo, "docs/02 §14"),
    ]:
        dias = _ler_numero(padrao, texto, origem)
        assert valor == dias, f"regras.json usa D-{valor} e {origem} diz D-{dias}"


def _alterar(chave: str, campo: str, valor: object) -> Callable[[dict], None]:
    def alterar(r: dict) -> None:
        r["parametros"][chave][campo] = valor

    return alterar


@pytest.mark.parametrize(
    ("estragar", "caminho", "palavra_chave"),
    [
        pytest.param(
            _alterar("duplicidade_janela_dias", "valor", "30"), f"{JANELA}.valor", "type", id="valor_texto"
        ),
        pytest.param(
            _alterar("duplicidade_janela_dias", "valor", True), f"{JANELA}.valor", "type", id="valor_booleano"
        ),
        pytest.param(
            _alterar("duplicidade_janela_dias", "valor", 30.5),
            f"{JANELA}.valor",
            "type",
            id="inteiro_fracionado",
        ),
        pytest.param(
            _alterar("duplicidade_janela_dias", "valor", 0), f"{JANELA}.valor", "minimum", id="janela_zero"
        ),
        pytest.param(
            _alterar("duplicidade_janela_dias", "valor", 366),
            f"{JANELA}.valor",
            "maximum",
            id="janela_acima_do_limite",
        ),
        pytest.param(
            _alterar("descricao_minima_caracteres", "valor", 0),
            f"{DESCRICAO}.valor",
            "minimum",
            id="descricao_zero",
        ),
        pytest.param(
            _alterar("descricao_minima_caracteres", "valor", 5001),
            f"{DESCRICAO}.valor",
            "maximum",
            id="descricao_acima_da_api",
        ),
        pytest.param(
            _alterar("duplicidade_similaridade_minima", "valor", 0),
            f"{SIMILARIDADE}.valor",
            "exclusiveMinimum",
            id="similaridade_zero",
        ),
        pytest.param(
            _alterar("retomada_solicitacao_parada_minutos", "valor", 1441),
            f"{RETOMADA}.valor",
            "maximum",
            id="retomada_acima_de_um_dia",
        ),
        pytest.param(
            _alterar("retomada_solicitacao_parada_minutos", "regra", "RN01"),
            f"{RETOMADA}.regra",
            "const",
            id="retomada_com_regra",
        ),
        pytest.param(
            _alterar("duplicidade_janela_dias", "extra", 1),
            JANELA,
            "additionalProperties",
            id="chave_desconhecida_no_parametro",
        ),
        pytest.param(
            _alterar("duplicidade_janela_dias", "descricao", "  "),
            f"{JANELA}.descricao",
            "pattern",
            id="descricao_em_branco",
        ),
        pytest.param(
            lambda r: r["parametros"]["duplicidade_janela_dias"].update(
                parametro_interno_simulacao=False, fonte={**FONTE, "documento_id": "X"}
            ),
            f"{JANELA}.fonte",
            "oneOf",
            id="fonte_com_documento_invalido",
        ),
        pytest.param(
            _alterar("alerta_complementacao_antecedencia_dias", "regra", "RN03"),
            "$.parametros.alerta_complementacao_antecedencia_dias.regra",
            "const",
            id="alerta_de_complementacao_com_regra",
        ),
        pytest.param(
            lambda r: r.update(prazos_legais={"lai_resposta_pedido": PRAZO_LEGAL, "outra_lei": {}}),
            "$.prazos_legais",
            "additionalProperties",
            id="prazo_legal_desconhecido",
        ),
        pytest.param(
            lambda r: r.update(schema_version="2.0"), "$.schema_version", "const", id="versao_desconhecida"
        ),
        pytest.param(lambda r: r.pop("parametros"), "$", "required", id="sem_parametros"),
        pytest.param(
            lambda r: r.update(prazos_legais={}), "$.prazos_legais", "minProperties", id="prazos_legais_vazio"
        ),
    ],
)
def test_schema_rejeita_valores_invalidos(
    regras: dict,
    esquema: jsonschema.Draft202012Validator,
    estragar: Callable[[dict], None],
    caminho: str,
    palavra_chave: str,
) -> None:
    estragar(regras)
    _conferir_rejeicao(esquema, regras, caminho, palavra_chave)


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
    """Cópia de contracts/, config/ e data/acervo/ numa raiz temporária, para o main() do script."""
    shutil.copytree(RAIZ / "contracts", tmp_path / "contracts")
    shutil.copytree(DOMINIO, tmp_path / "config" / "dominio")
    shutil.copytree(RAIZ / "data" / "acervo", tmp_path / "data" / "acervo")
    monkeypatch.setattr(script, "RAIZ", tmp_path)
    return tmp_path


def test_script_main_aceita_a_copia_do_repositorio(script: ModuleType, raiz_falsa: Path) -> None:
    assert script.main() == 0


@pytest.mark.parametrize(
    ("conteudo", "mensagem"),
    [
        (None, "config/dominio/regras.json: arquivo ausente"),
        ("{", "regras.json"),
        ('{"schema_version": "1.0", "parametros": {}}', "duplicidade_janela_dias"),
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
