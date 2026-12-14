"""Bordas do contrato DicionarioResposta v1 (issue #82): complementa test_contrato_dicionario_resposta.py.

Cobre: `projetar_publico` com entradas estranhas e modelos sem validação, equivalência
schema <-> Pydantic em todas as combinações de `campos_publicos`, ausência de PII real nos exemplos e
regressão do gerador (`--verificar` falha quando o arquivo é editado à mão).
"""

from __future__ import annotations

import importlib.util
import itertools
import json
import re
from pathlib import Path
from types import ModuleType
from typing import Any

import jsonschema
import pytest
from pydantic import ValidationError

from seplag_ia.dominio.contratos import (
    CAMPOS_PUBLICOS_OBRIGATORIOS,
    CAMPOS_PUBLICOS_PERMITIDOS,
    DicionarioResposta,
    projetar_publico,
)

RAIZ = Path(__file__).resolve().parents[2]
SCHEMA_PATH = RAIZ / "contracts" / "schemas" / "dicionario_resposta.v1.json"
EXEMPLOS = sorted((RAIZ / "contracts" / "exemplos").glob("dicionario_resposta.v1.exemplo*.json"))
pytestmark = pytest.mark.filterwarnings("ignore:Pydantic serializer warnings")

INTERNOS = [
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
]


def _exemplo() -> dict[str, Any]:
    return json.loads(EXEMPLOS[0].read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def validador() -> jsonschema.Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
    )


def _carregar_gerador() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "gerar_schemas_bordas", RAIZ / "scripts" / "gerar_schemas.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


# ---------------------------------------------------------------- projetar_publico: bordas


@pytest.mark.parametrize("entrada", [None, [], "texto", 42, {}, {"protocolo": "SEPLAG-2026-000001"}])
def test_projetar_publico_rejeita_entrada_que_nao_e_dicionario_valido(entrada: Any) -> None:
    with pytest.raises(ValidationError):
        projetar_publico(entrada)


def test_projetar_publico_pendencias_listada_mas_vazia_devolve_lista_vazia() -> None:
    dados = _exemplo()
    dados["pendencias"] = []
    dados["campos_publicos"] = [*CAMPOS_PUBLICOS_OBRIGATORIOS, "pendencias"]
    assert projetar_publico(dados)["pendencias"] == []


def test_projetar_publico_pendencias_com_conteudo_nao_listada_fica_de_fora() -> None:
    dados = _exemplo()
    dados["pendencias"] = [{"codigo": "DOC_AUSENTE", "descricao": "Falta o documento (fictício)."}]
    dados["campos_publicos"] = list(CAMPOS_PUBLICOS_OBRIGATORIOS)
    assert "pendencias" not in projetar_publico(dados)


def _projetar_sem_vazar(construido: DicionarioResposta) -> dict[str, Any] | None:
    """Modelo não validado: ou é rejeitado (ValidationError), ou a saída respeita a lista de permissão."""
    try:
        publico = projetar_publico(construido)
    except ValidationError:
        return None
    assert set(publico) <= set(CAMPOS_PUBLICOS_PERMITIDOS)
    return publico


def test_projetar_publico_model_construct_com_campo_extra_nao_vaza() -> None:
    dados = _exemplo()
    construido = DicionarioResposta.model_construct(**dados, segredo_interno="nao-publicar")
    publico = _projetar_sem_vazar(construido)
    assert publico is None or "segredo_interno" not in publico


@pytest.mark.parametrize("campo", INTERNOS)
def test_projetar_publico_model_construct_com_campo_interno_em_campos_publicos_e_rejeitado(
    campo: str,
) -> None:
    """Modelo sem validação cujo `campos_publicos` pede um campo interno: revalidado e rejeitado."""
    dados = _exemplo()
    dados["campos_publicos"] = [*CAMPOS_PUBLICOS_OBRIGATORIOS, campo]
    construido = DicionarioResposta.model_construct(**dados)
    with pytest.raises(ValidationError):
        projetar_publico(construido)
    assert _projetar_sem_vazar(construido) is None


def test_projetar_publico_model_construct_com_campos_publicos_vazio_e_rejeitado() -> None:
    dados = _exemplo()
    dados["campos_publicos"] = []
    with pytest.raises(ValidationError):
        projetar_publico(DicionarioResposta.model_construct(**dados))


def test_projetar_publico_model_construct_incompleto_e_rejeitado_sem_keyerror() -> None:
    dados = _exemplo()
    del dados["fontes"]
    with pytest.raises(ValidationError):
        projetar_publico(DicionarioResposta.model_construct(**dados))


def test_projetar_publico_instancia_mutada_e_revalidada() -> None:
    modelo = DicionarioResposta.model_validate(_exemplo())
    modelo.protocolo = "nao-e-protocolo"
    with pytest.raises(ValidationError):
        projetar_publico(modelo)


def test_projetar_publico_e_idempotente_e_ordem_segue_lista_de_permissao() -> None:
    dados = _exemplo()
    dados["campos_publicos"] = list(reversed([*CAMPOS_PUBLICOS_OBRIGATORIOS]))
    primeira = projetar_publico(dados)
    assert list(primeira) == [c for c in CAMPOS_PUBLICOS_PERMITIDOS if c in dados["campos_publicos"]]
    assert projetar_publico(dados) == primeira


# ---------------------------------------------------------------- equivalência schema <-> Pydantic


def _subconjuntos(itens: tuple[str, ...]) -> list[list[str]]:
    return [list(c) for n in range(len(itens) + 1) for c in itertools.combinations(itens, n)]


@pytest.mark.parametrize(
    "campos", _subconjuntos(CAMPOS_PUBLICOS_PERMITIDOS), ids=lambda c: "+".join(c) or "vazio"
)
def test_campos_publicos_todas_as_combinacoes_schema_e_pydantic_concordam(
    campos: list[str], validador: jsonschema.Draft202012Validator
) -> None:
    dados = _exemplo()
    dados["campos_publicos"] = campos
    esperado_valido = set(CAMPOS_PUBLICOS_OBRIGATORIOS) <= set(campos)
    assert validador.is_valid(dados) is esperado_valido
    try:
        DicionarioResposta.model_validate(dados)
        pydantic_valido = True
    except ValidationError:
        pydantic_valido = False
    assert pydantic_valido is esperado_valido


@pytest.mark.parametrize("valor", [None, "protocolo", {"protocolo": True}, [1, 2], [["protocolo"]], [None]])
def test_campos_publicos_tipo_errado_rejeitado_pelos_dois(
    valor: Any, validador: jsonschema.Draft202012Validator
) -> None:
    dados = _exemplo()
    dados["campos_publicos"] = valor
    assert not validador.is_valid(dados)
    with pytest.raises(ValidationError):
        DicionarioResposta.model_validate(dados)


@pytest.mark.parametrize(
    "campo", ["protocolo", "categoria", "minuta_resposta", "fontes", "pendencias", "versao"]
)
def test_campo_obrigatorio_ausente_rejeitado_pelos_dois(
    campo: str, validador: jsonschema.Draft202012Validator
) -> None:
    dados = _exemplo()
    dados.pop(campo, None)
    assert not validador.is_valid(dados)
    with pytest.raises(ValidationError):
        DicionarioResposta.model_validate(dados)


def test_minuta_vazia_rejeitada_pelos_dois(validador: jsonschema.Draft202012Validator) -> None:
    dados = _exemplo()
    dados["minuta_resposta"] = ""
    assert not validador.is_valid(dados)
    with pytest.raises(ValidationError):
        DicionarioResposta.model_validate(dados)


# ---------------------------------------------------------------- exemplos sem PII real


def _cpf_valido(digitos: str) -> bool:
    if len(digitos) != 11 or len(set(digitos)) == 1:
        return False
    for tamanho in (9, 10):
        soma = sum(int(d) * p for d, p in zip(digitos[:tamanho], range(tamanho + 1, 1, -1), strict=True))
        if int(digitos[tamanho]) != (soma * 10 % 11) % 10:
            return False
    return True


@pytest.mark.parametrize("caminho", EXEMPLOS, ids=lambda p: p.name)
def test_exemplos_sem_cpf_email_ou_telefone_reais(caminho: Path) -> None:
    texto = caminho.read_text(encoding="utf-8")
    cpfs = [re.sub(r"\D", "", m) for m in re.findall(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", texto)]
    assert not [c for c in cpfs if _cpf_valido(c)], "CPF com dígitos verificadores válidos no exemplo"
    emails = re.findall(r"[\w.+-]+@[\w-]+\.[A-Za-z][\w.-]*", texto)
    assert all(
        e.endswith(("@example.com", "@example.org", "@example.net", "@exemplo.invalid")) for e in emails
    ), emails
    telefones = re.findall(r"(?<!\d)(?:\(?\d{2}\)?\s?)?9?\d{4}-?\d{4}(?!\d)", texto)
    assert not telefones, f"possível telefone no exemplo: {telefones}"


def test_detector_de_cpf_reconhece_cpf_valido_e_ignora_mascarado() -> None:
    """Sanidade do próprio detector (CPF sintético de dígitos conhecidos, só para o teste)."""
    assert _cpf_valido("52998224725")
    assert not _cpf_valido("11111111111")
    assert not _cpf_valido("52998224724")
    assert not re.findall(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", "***.230.123-**")


# ---------------------------------------------------------------- regressão do gerador


def test_verificar_falha_quando_schema_editado_a_mao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    gerador = _carregar_gerador()
    destino = tmp_path / "contracts" / "schemas"
    destino.mkdir(parents=True)
    monkeypatch.setattr(gerador, "RAIZ", tmp_path)
    assert gerador.main([]) == 0  # gera
    arquivo = destino / "dicionario_resposta.v1.json"
    assert gerador.main(["--verificar"]) == 0
    arquivo.write_text(
        arquivo.read_text(encoding="utf-8").replace('"protocolo"', '"protocolo_x"', 1), encoding="utf-8"
    )
    capsys.readouterr()
    assert gerador.main(["--verificar"]) == 1
    saida = capsys.readouterr().out
    assert "DESATUALIZADO" in saida and "dicionario_resposta.v1.json" in saida


def test_verificar_falha_quando_schema_ausente_e_nao_cria_arquivo(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gerador = _carregar_gerador()
    (tmp_path / "contracts" / "schemas").mkdir(parents=True)
    monkeypatch.setattr(gerador, "RAIZ", tmp_path)
    assert gerador.main(["--verificar"]) == 1
    assert not (tmp_path / "contracts" / "schemas" / "dicionario_resposta.v1.json").exists()


def test_gerar_sobrescreve_edicao_manual_e_e_idempotente(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gerador = _carregar_gerador()
    destino = tmp_path / "contracts" / "schemas"
    destino.mkdir(parents=True)
    monkeypatch.setattr(gerador, "RAIZ", tmp_path)
    arquivo = destino / "dicionario_resposta.v1.json"
    arquivo.write_text("{}\n", encoding="utf-8")
    assert gerador.main([]) == 0
    gerado = arquivo.read_bytes()
    assert gerado == SCHEMA_PATH.read_bytes()
    assert gerador.main([]) == 0
    assert arquivo.read_bytes() == gerado
