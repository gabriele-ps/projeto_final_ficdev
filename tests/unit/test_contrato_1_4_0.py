"""Contrato 1.3.1 (#110): mudanças compatíveis que alinham o contrato ao banco e à API.

1. ``ExecucaoAgente`` e ``chamadas_llm`` aceitam ``null`` = desconhecido (``audit.chamada_llm``,
   ``RegistroExecucao``), sem tirar nenhum campo de ``required``.
2. ``SolicitacaoEntrada.campos`` com os mesmos limites que a API já aplica (constantes do domínio).
3. e 4. ``anexos_enviar`` e ``TipoArquivo`` documentam o reuso do anexo e as recusas da API.
5. Todas as operações ``auth_*`` documentam o 503 ``servico-indisponivel`` (convite, 2FA,
   recuperação e redefinição de senha entraram na 1.3.1).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml
from pydantic import ValidationError

from seplag_ia.api.multipart import (
    MAXIMO_CABECALHO_PARTE,
    MAXIMO_CABECALHOS,
    MAXIMO_CONTENT_TYPE,
    MAXIMO_PARTES,
)
from seplag_ia.api.solicitacoes import SolicitacaoEntrada
from seplag_ia.core.erros import ErroValidacaoPublica
from seplag_ia.dominio.anexos import EXTENSOES, TipoArquivo
from seplag_ia.dominio.solicitacoes_modelos import MAX_CAMPOS, MAX_CHAVE_CAMPO, MAX_TEXTO_CAMPO

CONTRATO = Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml"
DESCRICAO_OK = "Quero saber como pedir a revisão do meu enquadramento."


@pytest.fixture(scope="module")
def doc() -> dict[str, Any]:
    return yaml.safe_load(CONTRATO.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def schemas(doc: dict[str, Any]) -> dict[str, Any]:
    return doc["components"]["schemas"]


@pytest.fixture(scope="module")
def por_id(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        op["operationId"]: op
        for item in doc["paths"].values()
        for metodo, op in item.items()
        if metodo in {"get", "post", "put", "patch", "delete"}
    }


def _validador(doc: dict[str, Any], nome: str) -> jsonschema.Draft202012Validator:
    raiz = {"$ref": f"#/components/schemas/{nome}", "components": doc["components"]}
    return jsonschema.Draft202012Validator(raiz)


def _txt(texto: str) -> str:
    return " ".join(texto.split())


def test_versao_1_3_1(doc: dict[str, Any]) -> None:
    assert doc["info"]["version"] == "1.3.1"
    assert "# Versão do contrato: 1.3.1 " in CONTRATO.read_text(encoding="utf-8")
    assert "Valor desconhecido é `null`, não zero (1.3.1, #110" in _txt(doc["info"]["description"])


# ------------------------------------------------------------------ 1. valores desconhecidos
EXECUCAO_CONHECIDA = {
    "id": "7f1d8a4e-6c1b-4b7e-9f0a-2d3c4b5a6e7f",
    "tipo": "processar_solicitacao",
    "status": "concluida",
    "iniciada_em": "2026-12-13T12:00:00Z",
    "concluida_em": "2026-12-13T12:00:04Z",
    "passos": 3,
    "tokens_entrada": 1200,
    "tokens_saida": 300,
    "custo_usd": 0.0006,
    "latencia_ms": 4100,
}
CHAMADA_CONHECIDA = {
    "modelo": "gpt-5.6-luna",
    "prompt_versao": "minuta_individual@1.2.0",
    "tokens_entrada": 1200,
    "tokens_saida": 300,
    "custo_usd": 0.0006,
    "latencia_ms": 2100,
}
CAMPOS_ANULAVEIS_EXECUCAO = ("tokens_entrada", "tokens_saida", "custo_usd", "latencia_ms")
CAMPOS_ANULAVEIS_CHAMADA = ("prompt_versao", "tokens_entrada", "tokens_saida", "custo_usd", "latencia_ms")


def _chamadas_llm(schemas: dict[str, Any]) -> dict[str, Any]:
    return schemas["ExecucaoAgenteDetalhe"]["allOf"][1]["properties"]["chamadas_llm"]


def test_execucao_aceita_valores_conhecidos_e_desconhecidos(doc: dict[str, Any]) -> None:
    validador = _validador(doc, "ExecucaoAgente")
    assert validador.is_valid(EXECUCAO_CONHECIDA)
    desconhecida = {**EXECUCAO_CONHECIDA, **dict.fromkeys(CAMPOS_ANULAVEIS_EXECUCAO)}
    assert validador.is_valid(desconhecida)
    # Presença continua obrigatória (nada saiu de `required`) e negativo continua inválido.
    for campo in ("tokens_entrada", "tokens_saida", "custo_usd"):
        assert not validador.is_valid({k: v for k, v in EXECUCAO_CONHECIDA.items() if k != campo}), campo
        assert not validador.is_valid({**EXECUCAO_CONHECIDA, campo: -1}), campo


def test_chamada_llm_aceita_valores_conhecidos_e_desconhecidos(doc: dict[str, Any]) -> None:
    validador = _validador(doc, "ExecucaoAgenteDetalhe")
    base = {**EXECUCAO_CONHECIDA, "chamadas_ferramenta": []}
    assert validador.is_valid({**base, "chamadas_llm": [CHAMADA_CONHECIDA]})
    embedding = {**dict.fromkeys(CAMPOS_ANULAVEIS_CHAMADA), "modelo": "text-embedding-3-small"}
    assert validador.is_valid({**base, "chamadas_llm": [CHAMADA_CONHECIDA, embedding]})
    for campo in CAMPOS_ANULAVEIS_CHAMADA:
        sem = {k: v for k, v in CHAMADA_CONHECIDA.items() if k != campo}
        assert not validador.is_valid({**base, "chamadas_llm": [sem]}), campo
    assert not validador.is_valid({**base, "chamadas_llm": [{**CHAMADA_CONHECIDA, "custo_usd": -0.1}]})
    assert not validador.is_valid({**base, "chamadas_llm": [{**CHAMADA_CONHECIDA, "modelo": None}]})


def test_semantica_de_desconhecido_documentada(schemas: dict[str, Any]) -> None:
    execucao = _txt(schemas["ExecucaoAgente"]["description"])
    assert "basta uma chamada desconhecida para o total ser `null`" in execucao
    assert "`null` não é 0" in execucao
    chamadas = _txt(_chamadas_llm(schemas)["description"])
    for trecho in ("`prompt_versao`: `null` em chamada sem prompt versionado (embeddings)", "nunca é 0"):
        assert trecho in chamadas, trecho
    props = _chamadas_llm(schemas)["items"]["properties"]
    for campo in CAMPOS_ANULAVEIS_CHAMADA:
        assert "null" in props[campo]["type"] and "`null`" in props[campo]["description"], campo


# ------------------------------------------------------------------ 2. campos da solicitação
def _campos(schemas: dict[str, Any]) -> dict[str, Any]:
    return schemas["SolicitacaoEntrada"]["properties"]["campos"]


def test_limites_de_campos_iguais_as_constantes_do_dominio(schemas: dict[str, Any]) -> None:
    campos = _campos(schemas)
    assert campos["maxProperties"] == MAX_CAMPOS == 50
    assert campos["propertyNames"] == {"minLength": 1, "maxLength": MAX_CHAVE_CAMPO}
    assert MAX_CHAVE_CAMPO == 64
    assert campos["additionalProperties"]["maxLength"] == MAX_TEXTO_CAMPO == 1000
    assert campos["additionalProperties"]["type"] == ["string", "number", "boolean", "null"]


def _api_aceita(corpo: dict[str, Any]) -> bool:
    try:
        SolicitacaoEntrada.model_validate(corpo)
    except (ValidationError, ErroValidacaoPublica):
        return False
    return True


CASOS_CAMPOS = [
    pytest.param({}, True, id="vazio"),
    pytest.param({f"c{i}": i for i in range(MAX_CAMPOS)}, True, id="50-campos"),
    pytest.param({f"c{i}": i for i in range(MAX_CAMPOS + 1)}, False, id="51-campos"),
    pytest.param({"a" * MAX_CHAVE_CAMPO: "x"}, True, id="chave-64"),
    pytest.param({"a" * (MAX_CHAVE_CAMPO + 1): "x"}, False, id="chave-65"),
    pytest.param({"ç" * MAX_CHAVE_CAMPO: "x"}, True, id="chave-64-acentuada"),
    pytest.param({"": "x"}, False, id="chave-vazia"),
    pytest.param({"matricula": "x" * MAX_TEXTO_CAMPO}, True, id="texto-1000"),
    pytest.param({"matricula": "x" * (MAX_TEXTO_CAMPO + 1)}, False, id="texto-1001"),
    pytest.param({"valor": 10**12, "ativo": True, "obs": None, "taxa": 1.5}, True, id="nao-texto"),
    pytest.param({"lista": ["a"]}, False, id="aninhado-lista"),
    pytest.param({"obj": {"a": 1}}, False, id="aninhado-objeto"),
]


@pytest.mark.parametrize(("campos", "esperado"), CASOS_CAMPOS)
def test_contrato_e_api_concordam_nos_limites_de_campos(
    doc: dict[str, Any], campos: dict[str, Any], esperado: bool
) -> None:
    corpo = {"servico": "SEP07", "descricao": DESCRICAO_OK, "campos": campos}
    assert _validador(doc, "SolicitacaoEntrada").is_valid(corpo) is esperado
    assert _api_aceita(corpo) is esperado


def test_restricao_de_campos_so_na_rota_ja_protegida(doc: dict[str, Any], por_id: dict[str, Any]) -> None:
    """Justificativa do CHANGELOG: `SolicitacaoEntrada` só é usada em `solicitacoes_criar` (#28)."""
    referencia = "#/components/schemas/SolicitacaoEntrada"
    usos = [
        operation_id
        for operation_id, op in por_id.items()
        if referencia in yaml.safe_dump(op.get("requestBody", {}))
    ]
    assert usos == ["solicitacoes_criar"]
    componentes = doc["components"]
    texto = yaml.safe_dump({k: v for k, v in componentes.items() if k != "schemas"})
    texto += yaml.safe_dump({k: v for k, v in componentes["schemas"].items() if k != "SolicitacaoEntrada"})
    assert referencia not in texto


# ------------------------------------------------------------------ 3. reuso do anexo
def test_anexos_enviar_documenta_reuso_so_se_nao_vinculado(por_id: dict[str, Any]) -> None:
    descricao = _txt(por_id["anexos_enviar"]["description"])
    for trecho in (
        "mesmo dono já tem um anexo com o mesmo SHA-256 **ainda não vinculado**",
        "devolve esse anexo (mesmo `id`",
        "**já está vinculado**, a API cria um anexo novo",
        "reaproveita o original",
        "Anexo de outro dono nunca é devolvido",
    ):
        assert trecho in descricao, trecho


# ------------------------------------------------------------------ 4. recusas já aplicadas
def test_anexos_enviar_documenta_recusas_com_os_limites_do_codigo(por_id: dict[str, Any]) -> None:
    op = por_id["anexos_enviar"]
    descricao = _txt(op["description"])
    assert MAXIMO_PARTES == 5 and f"mais de {MAXIMO_PARTES} partes" in descricao
    assert MAXIMO_CABECALHO_PARTE == 4 * 1024 and "maior que 4 KiB" in descricao
    assert MAXIMO_CABECALHOS == 16 * 1024 and "16 KiB somando todas as partes" in descricao
    assert MAXIMO_CONTENT_TYPE == 1024 and "`Content-Type` da requisição maior que 1 KiB" in descricao
    for trecho in (
        "macro ou controle ActiveX",
        "CSV fora de UTF-8",
        "salvar como UTF-8",
        "`audio/mp4`) só com a extensão `.m4a`",
        "**Multipart malformado → 400 `requisicao-invalida`:**",
        "`Content-Disposition` ausente ou duplicado na mesma parte",
    ):
        assert trecho in descricao, trecho
    assert {"400", "413", "422"} <= set(op["responses"])


def test_tipo_arquivo_documenta_extensoes_do_codigo(schemas: dict[str, Any]) -> None:
    tipo = schemas["TipoArquivo"]
    assert set(tipo["enum"]) == {t.value for t in TipoArquivo}
    descricao = _txt(tipo["description"])
    assert EXTENSOES[TipoArquivo.MP4] == frozenset({".m4a"})
    assert "`audio/mp4` **só com `.m4a`**" in descricao
    assert "**sem macro nem ActiveX**" in descricao and "**só em UTF-8**" in descricao
    for extensoes in EXTENSOES.values():
        for extensao in extensoes:
            assert f"`{extensao}`" in descricao, extensao


# ------------------------------------------------------------------ 5. 503 em toda auth_*
AUTH_COM_503_NA_1_3_1 = (
    "auth_aceitar_convite",
    "auth_verificar_2fa",
    "auth_iniciar_recuperacao_senha",
    "auth_redefinir_senha",
)


def test_todas_as_operacoes_auth_documentam_503(por_id: dict[str, Any]) -> None:
    """Autenticação sem persistência → 503 em qualquer rota de auth (mesma resposta em todas)."""
    auth = {operation_id: op for operation_id, op in por_id.items() if operation_id.startswith("auth_")}
    assert len(auth) >= 11 and set(AUTH_COM_503_NA_1_3_1) <= set(auth)
    sem_503 = sorted(
        operation_id
        for operation_id, op in auth.items()
        if op["responses"].get("503") != {"$ref": "#/components/responses/ServicoIndisponivel"}
    )
    assert sem_503 == []
