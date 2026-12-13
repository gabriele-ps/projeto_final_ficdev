"""Verificação de `contracts/openapi.yaml` (issue #8, ADR-005).

Duas camadas:
1. Validação formal da especificação OpenAPI 3.1 com `openapi-spec-validator` (ADR-005).
2. Regras do projeto sobre o documento carregado com PyYAML: permissões por operação
   (inclusive as sensíveis, fixadas aqui), estados do §10, perfis do §5, LGPD, SSE e erros.

Sem regex sobre a estrutura do YAML (elimina o risco de ReDoS da versão anterior).
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml
from openapi_spec_validator import validate as validar_openapi

RAIZ = Path(__file__).resolve().parents[2]
CONTRATO = RAIZ / "contracts" / "openapi.yaml"
METODOS = ("get", "post", "put", "patch", "delete")

TAGS_EXIGIDAS = {
    "auth",
    "conversas",
    "mensagens",
    "solicitacoes",
    "anexos",
    "revisao",
    "dashboard",
    "relatorio",
    "admin",
    "titular",
    "notificacoes",
    "jobs",
    "health",
}

CAMINHOS_EXIGIDOS = {
    "/health",
    "/internal/jobs/diario",
    "/v1/auth/cadastro",
    "/v1/auth/login",
    "/v1/auth/2fa",
    "/v1/auth/refresh",
    "/v1/auth/logout",
    "/v1/auth/senha/recuperacao",
    "/v1/auth/senha/redefinicao",
    "/v1/conversas",
    "/v1/conversas/{conversa_id}",
    "/v1/conversas/{conversa_id}/mensagens",
    "/v1/solicitacoes",
    "/v1/solicitacoes/{protocolo}",
    "/v1/solicitacoes/{protocolo}/complementacao",
    "/v1/solicitacoes/{protocolo}/resposta/exportacao",
    "/v1/anexos",
    "/v1/revisao/fila",
    "/v1/revisao/{protocolo}",
    "/v1/revisao/{protocolo}/versoes",
    "/v1/revisao/{protocolo}/diff",
    "/v1/revisao/{protocolo}/decisao",
    "/v1/revisao/{protocolo}/complementacao",
    "/v1/revisao/{protocolo}/solicitante/cpf",
    "/v1/dashboard/resumo",
    "/v1/relatorios",
    "/v1/relatorios/{relatorio_id}/decisao",
    "/v1/relatorios/{relatorio_id}/exportacao",
    "/v1/admin/convites",
    "/v1/admin/usuarios/{usuario_id}/papeis",
    "/v1/admin/servicos/{codigo}",
    "/v1/meus-dados",
    "/v1/meus-dados/exportacao",
    "/v1/meus-dados/exclusao",
    "/v1/meus-dados/consentimentos",
    "/v1/notificacoes",
}

# docs/01-requisitos-e-regras.md §10
ESTADOS_SECAO_10 = [
    "recebida",
    "em_processamento",
    "aguardando_revisao",
    "aprovada",
    "respondida",
    "aguardando_complementacao",
    "erro_processamento",
    "reprovada",
    "em_correcao",
    "cancelada_por_decurso",
    "cancelada",
]

# docs/01-requisitos-e-regras.md §5
PERFIS_SECAO_5 = ["solicitante", "atendente", "revisor", "gestor", "curador_acervo", "auditor", "admin"]

RESPOSTAS_DE_ERRO = {
    "RequisicaoInvalida",
    "NaoAutenticado",
    "Proibido",
    "NaoEncontrado",
    "Conflito",
    "TransicaoInvalida",
    "MuitoGrande",
    "ErroValidacao",
    "MuitasRequisicoes",
}

# Permissões fixadas das operações sensíveis (revisão do nucleo-revisor na #8).
PERMISSOES_SENSIVEIS = {
    "revisao_decidir": "minuta:aprovar",
    "revisao_criar_versao": "minuta:editar",
    "revisao_pedir_complementacao": "minuta:editar",
    "revisao_reprocessar": "minuta:editar",
    "revisao_baixar_anexo": "solicitacao:ver_conteudo",
    "revisao_ver_cpf_completo": "cpf:ver_completo",
    "relatorios_gerar": "relatorio:gerar",
    "relatorios_decidir": "relatorio:aprovar",
    "admin_listar_auditoria": "auditoria:ver",
}

# Únicas tags em que uma operação pode ser `publico` (sem token).
TAGS_QUE_ACEITAM_PUBLICO = {"auth", "catalogo", "health"}

NOTA_PROFESSOR = "Pendente de confirmação com o professor — ver docs/perguntas-professor.md, item 1"

Operacao = tuple[str, str, dict[str, Any]]


@pytest.fixture(scope="module")
def texto() -> str:
    return CONTRATO.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def doc(texto: str) -> dict[str, Any]:
    return yaml.safe_load(texto)


@pytest.fixture(scope="module")
def ops(doc: dict[str, Any]) -> list[Operacao]:
    return [
        (caminho, metodo, op)
        for caminho, item in doc["paths"].items()
        for metodo, op in item.items()
        if metodo in METODOS
    ]


@pytest.fixture(scope="module")
def por_id(ops: list[Operacao]) -> dict[str, Operacao]:
    return {op["operationId"]: (c, m, op) for c, m, op in ops}


@pytest.fixture(scope="module")
def schemas(doc: dict[str, Any]) -> dict[str, Any]:
    return doc["components"]["schemas"]


def _validador(doc: dict[str, Any], nome: str) -> jsonschema.Draft202012Validator:
    """Validador JSON Schema 2020-12 de um componente, resolvendo `#/components/...`."""
    raiz = {"$ref": f"#/components/schemas/{nome}", "components": doc["components"]}
    return jsonschema.Draft202012Validator(raiz)


def _schema_resposta(op: dict[str, Any], status: str) -> dict[str, Any]:
    return op["responses"][status]["content"]["application/json"]["schema"]


# ------------------------------------------------------------------ especificação


def test_especificacao_openapi_31_valida(doc: dict[str, Any]) -> None:
    validar_openapi(doc)  # levanta exceção se o documento não seguir o OpenAPI 3.1


def test_versao_openapi_31_e_contrato_v1(doc: dict[str, Any]) -> None:
    assert doc["openapi"].startswith("3.1.")
    assert doc["info"]["version"].startswith("1.")


def test_tags_exigidas_presentes(doc: dict[str, Any]) -> None:
    tags = {t["name"] for t in doc["tags"]}
    assert tags >= TAGS_EXIGIDAS, TAGS_EXIGIDAS - tags


def test_caminhos_obrigatorios_presentes(doc: dict[str, Any]) -> None:
    assert set(doc["paths"]) >= CAMINHOS_EXIGIDOS, CAMINHOS_EXIGIDOS - set(doc["paths"])


def test_caminhos_de_negocio_usam_prefixo_v1(doc: dict[str, Any]) -> None:
    for caminho in doc["paths"]:
        assert caminho.startswith("/v1/") or caminho in {"/health", "/internal/jobs/diario"}, caminho


def test_operation_ids_unicos(ops: list[Operacao]) -> None:
    ids = [op["operationId"] for _, _, op in ops]
    assert len(ids) == len(set(ids))


# ------------------------------------------------------------------ permissões


def test_catalogo_de_permissoes_igual_ao_enum(doc: dict[str, Any], schemas: dict[str, Any]) -> None:
    catalogo = doc["x-catalogo-permissoes"]
    assert catalogo == schemas["Permissao"]["enum"]
    assert {"publico", "cron", "acervo:gerenciar", "solicitacao:ver_conteudo"} <= set(catalogo)
    for permissao in catalogo:
        if permissao not in {"publico", "cron"}:
            assert f"`{permissao}`" in doc["info"]["description"], f"{permissao} fora da tabela do info"


def test_toda_operacao_tem_x_permissao_do_catalogo(doc: dict[str, Any], ops: list[Operacao]) -> None:
    catalogo = set(doc["x-catalogo-permissoes"])
    assert len(ops) >= 60
    for caminho, metodo, op in ops:
        assert op.get("x-permissao") in catalogo, f"{metodo.upper()} {caminho}: {op.get('x-permissao')}"


def test_operacoes_protegidas_documentam_401_403_e_503(ops: list[Operacao]) -> None:
    """#27: ``exige`` responde 401, 403 e herda o 503 da autenticação desligada (auth_* tem regra própria)."""
    for caminho, metodo, op in ops:
        if op["x-permissao"] in {"publico", "cron"} or op["operationId"].startswith("auth_"):
            continue
        faltam = {"401", "403", "503"} - set(op["responses"])
        assert not faltam, f"{metodo.upper()} {caminho}: faltam {sorted(faltam)}"


def test_permissoes_das_operacoes_sensiveis(por_id: dict[str, Operacao]) -> None:
    for operation_id, esperada in PERMISSOES_SENSIVEIS.items():
        assert por_id[operation_id][2]["x-permissao"] == esperada, operation_id
    for operation_id, (_, _, op) in por_id.items():
        if operation_id.startswith("admin_") and operation_id != "admin_listar_auditoria":
            assert op["x-permissao"] == "admin:gerenciar", operation_id
        if operation_id.startswith("jobs_"):
            assert op["x-permissao"] == "cron", operation_id


def test_publico_so_em_auth_catalogo_e_health(ops: list[Operacao]) -> None:
    for caminho, metodo, op in ops:
        if op["x-permissao"] == "publico":
            assert set(op["tags"]) <= TAGS_QUE_ACEITAM_PUBLICO, f"{metodo.upper()} {caminho}"
            assert op.get("security") == [], f"{metodo.upper()} {caminho} pública sem security: []"
        else:
            assert op.get("security") != [], f"{metodo.upper()} {caminho} sem autenticação"


def test_jobs_exigem_cron_secret_em_get_e_post(doc: dict[str, Any], ops: list[Operacao]) -> None:
    assert set(doc["paths"]["/internal/jobs/diario"]) >= {"get", "post"}
    for caminho, metodo, op in ops:
        if op["x-permissao"] == "cron" or caminho.startswith("/internal/"):
            assert op["security"] == [{"cronSecret": []}], f"{metodo.upper()} {caminho}"


def test_revisao_marca_pendencia_com_o_professor(doc: dict[str, Any], por_id: dict[str, Operacao]) -> None:
    assert NOTA_PROFESSOR in doc["info"]["description"]
    for operation_id in ("revisao_decidir", "revisao_pedir_complementacao"):
        assert NOTA_PROFESSOR in por_id[operation_id][2]["description"], operation_id


# ------------------------------------------------------------------ domínio


def test_estados_da_solicitacao_iguais_a_secao_10(schemas: dict[str, Any]) -> None:
    assert schemas["SituacaoSolicitacao"]["enum"] == ESTADOS_SECAO_10


def test_perfis_iguais_a_secao_5(schemas: dict[str, Any]) -> None:
    assert schemas["Papel"]["enum"] == PERFIS_SECAO_5


def test_reprovar_documenta_ida_automatica_para_em_correcao(por_id: dict[str, Operacao]) -> None:
    descricao = por_id["revisao_decidir"][2]["description"]
    assert "`reprovada → em_correcao`" in descricao
    assert "só para `aprovar`" in descricao  # segregação de funções só na aprovação


def test_job_retoma_solicitacoes_paradas(schemas: dict[str, Any]) -> None:
    assert "retomar_processamento" in schemas["TarefaJob"]["enum"]
    for situacao in ("`recebida`", "`em_processamento`", "`aprovada`"):
        assert situacao in schemas["TarefaJob"]["description"]


def test_protocolo_e_idempotencia(schemas: dict[str, Any], por_id: dict[str, Operacao]) -> None:
    assert schemas["Protocolo"]["pattern"] == r"^SEPLAG-\d{4}-\d{6}$"
    for operation_id in ("solicitacoes_criar", "relatorios_gerar"):
        op = por_id[operation_id][2]
        refs = {p.get("$ref") for p in op["parameters"]}
        assert "#/components/parameters/IdempotencyKey" in refs, operation_id
        assert "Idempotency-Replayed" in op["responses"]["200"]["headers"], operation_id
        assert "409" in op["responses"], operation_id


def test_upload_limitado_a_4_mb(schemas: dict[str, Any], por_id: dict[str, Operacao]) -> None:
    assert schemas["Anexo"]["properties"]["tamanho_bytes"]["maximum"] == 4_194_304
    assert "413" in por_id["anexos_enviar"][2]["responses"]


# ------------------------------------------------------------------ erros


def test_erros_rfc7807_com_correlation_id(doc: dict[str, Any], schemas: dict[str, Any]) -> None:
    assert "correlation_id" in schemas["Problema"]["required"]
    respostas = doc["components"]["responses"]
    assert set(respostas) >= RESPOSTAS_DE_ERRO
    for nome in RESPOSTAS_DE_ERRO:
        assert "application/problem+json" in respostas[nome]["content"], nome


def test_situacao_atual_aceita_solicitacao_e_relatorio(doc: dict[str, Any]) -> None:
    validador = _validador(doc, "Problema")
    base = {
        "type": "https://seplag-ia.exemplo.gov.br/problemas/transicao-invalida",
        "title": "Transição de estado inválida",
        "status": 409,
        "correlation_id": "0b8f3c2e-5d1a-4c6b-9e7f-112233445566",
    }
    for situacao in ("respondida", "aprovado", "aguardando_revisao", "em_correcao"):
        assert validador.is_valid({**base, "situacao_atual": situacao}), situacao
    assert not validador.is_valid({**base, "situacao_atual": "inexistente"})


# ------------------------------------------------------------------ LGPD e autenticação


def test_reenvio_de_codigo_sempre_202(por_id: dict[str, Operacao]) -> None:
    respostas = por_id["auth_reenviar_codigo"][2]["responses"]
    assert "202" in respostas
    assert "404" not in respostas


def test_email_mascarado_so_no_2fa(schemas: dict[str, Any], por_id: dict[str, Operacao]) -> None:
    assert "email_mascarado" not in schemas["DesafioCodigo"]["properties"]
    for operation_id in ("auth_cadastrar", "auth_reenviar_codigo", "auth_iniciar_recuperacao_senha"):
        ref = _schema_resposta(por_id[operation_id][2], "202")["$ref"]
        assert ref == "#/components/schemas/DesafioCodigo", operation_id
    variante_2fa = schemas["LoginResposta"]["oneOf"][0]
    assert variante_2fa["properties"]["desafio"]["$ref"] == "#/components/schemas/Desafio2fa"


def test_cpf_completo_exige_post_com_motivo_e_no_store(por_id: dict[str, Operacao]) -> None:
    caminho, metodo, op = por_id["revisao_ver_cpf_completo"]
    assert (caminho, metodo) == ("/v1/revisao/{protocolo}/solicitante/cpf", "post")
    corpo = op["requestBody"]["content"]["application/json"]["schema"]
    assert op["requestBody"]["required"] is True
    assert corpo["required"] == ["motivo"]
    assert corpo["properties"]["motivo"]["minLength"] >= 10
    assert op["responses"]["200"]["headers"]["Cache-Control"]["schema"]["const"] == "no-store"


def test_meus_dados_devolve_cpf_mascarado(doc: dict[str, Any], schemas: dict[str, Any]) -> None:
    meus_dados = schemas["MeusDados"]
    assert "cpf" not in meus_dados["properties"]
    assert "cpf_mascarado" in meus_dados["required"]
    validador = _validador(doc, "MeusDados")
    base = {
        "id": "7b1d1f3e-2c4a-4f6e-9a1b-1c2d3e4f5a6b",
        "nome": "Maria Fictícia da Silva",
        "email": "maria.ficticia@exemplo.gov.br",
        "criado_em": "2026-12-12T10:00:00Z",
        "papeis": ["solicitante"],
    }
    assert validador.is_valid({**base, "cpf_mascarado": "***.230.123-**"})
    assert not validador.is_valid({**base, "cpf_mascarado": "356.230.123-53"})


def test_aceite_de_termos_pendente(doc: dict[str, Any], schemas: dict[str, Any]) -> None:
    aceite = doc["paths"]["/v1/meus-dados/consentimentos"]["post"]
    assert aceite["x-permissao"] == "conta:propria"
    assert aceite["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/AceiteTermos"
    }
    assert "aceites_pendentes" in schemas["UsuarioSessao"]["properties"]
    exemplos = doc["components"]["responses"]["Proibido"]["content"]["application/problem+json"]["examples"]
    assert exemplos["aceite_pendente"]["value"]["type"].endswith("/aceite-pendente")


def test_resposta_publicada_so_com_campos_publicos(schemas: dict[str, Any]) -> None:
    permitidos = set(schemas["CampoPublico"]["enum"])
    assert permitidos == {"protocolo", "categoria", "minuta_resposta", "fontes", "pendencias"}
    publicada = schemas["RespostaPublicada"]
    assert publicada["additionalProperties"] is False
    assert set(publicada["properties"]) - {"versao", "publicada_em"} == permitidos
    for nome in ("DicionarioResposta", "EdicaoMinuta"):
        itens = schemas[nome]["properties"]["campos_publicos"]["items"]
        assert itens == {"$ref": "#/components/schemas/CampoPublico"}, nome


def test_conteudo_em_claro_so_com_permissao_propria(por_id: dict[str, Operacao]) -> None:
    baixar = por_id["revisao_baixar_anexo"][2]
    assert baixar["x-permissao"] == "solicitacao:ver_conteudo"
    assert "audit.evento" in baixar["description"]
    assert "mascarado" in por_id["revisao_obter"][2]["description"]


def test_pii_em_dados_extraidos_sempre_mascarada(
    doc: dict[str, Any], schemas: dict[str, Any], por_id: dict[str, Operacao]
) -> None:
    descricao = schemas["DicionarioResposta"]["properties"]["dados_extraidos"]["description"]
    assert "CPF, e-mail e telefone vêm **sempre** mascarados" in descricao
    assert "POST .../solicitante/cpf" in descricao
    assert "sempre mascarados" in doc["info"]["description"]
    assert "Risco aceito" in doc["info"]["description"]
    assert "Risco aceito (LGPD)" in por_id["revisao_baixar_anexo"][2]["description"]


def test_aceite_de_termos_fechado(doc: dict[str, Any], por_id: dict[str, Operacao]) -> None:
    validador = _validador(doc, "AceiteTermos")
    aceite = {"termo_uso_versao": "1.0", "politica_privacidade_versao": "1.0"}
    assert validador.is_valid(aceite)
    assert not validador.is_valid({**aceite, "usuario_id": "x"})
    for operation_id in ("auth_login", "auth_verificar_2fa"):
        assert "GET /v1/auth/eu" in por_id[operation_id][2]["description"], operation_id


# ------------------------------------------------------------------ chat (SSE)


def test_eventos_sse_discriminados_por_tipo(schemas: dict[str, Any]) -> None:
    evento = schemas["EventoChat"]
    assert evento["discriminator"]["propertyName"] == "tipo"
    mapeamento = evento["discriminator"]["mapping"]
    assert [v["$ref"] for v in evento["oneOf"]] == list(mapeamento.values())
    for tipo, ref in mapeamento.items():
        variante = schemas[ref.rsplit("/", 1)[1]]
        assert variante["properties"]["tipo"]["const"] == tipo
        assert "tipo" in variante["required"]
        assert variante["additionalProperties"] is False


def test_exemplo_sse_valida_contra_evento_chat(doc: dict[str, Any]) -> None:
    sse = doc["paths"]["/v1/conversas/{conversa_id}/mensagens"]["post"]["responses"]["200"]["content"]
    exemplo = sse["text/event-stream"]["example"]
    validador = _validador(doc, "EventoChat")
    eventos = re.findall(r"^event: (\w+)\ndata: (.+)$", exemplo, re.MULTILINE)
    assert [e for e, _ in eventos] == ["inicio", "delta", "citacoes", "fim"]
    for nome, dados in eventos:
        payload = json.loads(dados)
        assert payload["tipo"] == nome
        assert validador.is_valid(payload), nome
    assert not validador.is_valid({"tipo": "delta", "texto": "x", "extra": 1})
    assert not validador.is_valid({"texto": "sem tipo"})


# ------------------------------------------------------------------ dados fictícios


def test_exemplos_sem_dados_pessoais_reais(texto: str) -> None:
    emails = set(re.findall(r"[\w.+*-]+@[a-z][\w-]*(?:\.[a-z]{2,})+", texto))
    assert emails, "esperava e-mails fictícios de exemplo"
    for email in emails:
        assert email.endswith("@exemplo.gov.br"), email
    for cpf in re.findall(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b", texto):
        assert _cpf_valido(cpf), f"CPF de exemplo com dígitos inválidos: {cpf}"


def _cpf_valido(cpf: str) -> bool:
    d = [int(c) for c in cpf if c.isdigit()]
    if len(d) != 11 or len(set(d)) == 1:
        return False
    for n in (9, 10):
        soma = sum(v * p for v, p in zip(d[:n], range(n + 1, 1, -1), strict=True))
        if (soma * 10) % 11 % 10 != d[n]:
            return False
    return True
