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
    # 1.3.0 (#84)
    "/v1/termos/vigentes",
    "/v1/acessibilidade/relatos",
    "/v1/revisao/responsaveis",
    "/v1/admin/convites/{convite_id}",
    "/v1/admin/retencao",
    "/v1/admin/relatos-acessibilidade",
    "/v1/admin/auditoria/execucoes",
    "/v1/admin/auditoria/execucoes/{execucao_id}",
    "/v1/meus-dados/email/confirmacao",
    "/v1/meus-dados/preferencias-acessibilidade",
    "/v1/notificacoes/leitura",
    "/v1/acervo/perguntas-sem-evidencia",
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

# Operações `admin_*` de leitura da auditoria (auditor e admin), as únicas fora de `admin:gerenciar`.
ADMIN_COM_AUDITORIA = {"admin_listar_auditoria", "admin_listar_execucoes", "admin_obter_execucao"}

# Únicas tags em que uma operação pode ser `publico` (sem token). `acessibilidade` desde a 1.3.0
# (#84 L19): o relato de barreira precisa funcionar para quem não consegue entrar.
TAGS_QUE_ACEITAM_PUBLICO = {"auth", "catalogo", "health", "acessibilidade"}

# Operações novas da 1.3.0 (#84) e a permissão fixada de cada uma.
OPERACOES_1_3_0 = {
    "catalogo_termos_vigentes": "publico",
    "acessibilidade_registrar_relato": "publico",
    "revisao_listar_responsaveis": "minuta:editar",
    "admin_listar_convites": "admin:gerenciar",
    "admin_cancelar_convite": "admin:gerenciar",
    "admin_listar_retencao": "admin:gerenciar",
    "admin_listar_relatos_acessibilidade": "admin:gerenciar",
    "admin_listar_execucoes": "auditoria:ver",
    "admin_obter_execucao": "auditoria:ver",
    "titular_confirmar_email": "conta:propria",
    "titular_obter_preferencias_acessibilidade": "conta:propria",
    "titular_definir_preferencias_acessibilidade": "conta:propria",
    "notificacoes_marcar_todas_lidas": "conta:propria",
    "acervo_listar_perguntas_sem_evidencia": "acervo:gerenciar",
}

# docs/01 §10.2 (ADR-006): estados que o solicitante vê como `em_processamento`.
INTERNOS_AGRUPADOS = {"aguardando_revisao", "aprovada", "reprovada", "em_correcao", "erro_processamento"}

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


def _txt(texto: str) -> str:
    """Texto com espaços e quebras de linha normalizados (descrições em bloco do YAML)."""
    return " ".join(texto.split())


def _refs_alcancaveis(no: Any, schemas: dict[str, Any], vistos: set[str] | None = None) -> set[str]:
    """Nomes de todos os schemas alcançáveis por `$ref` a partir de ``no`` (recursivo)."""
    vistos = set() if vistos is None else vistos
    if isinstance(no, dict):
        ref = no.get("$ref", "")
        if ref.startswith("#/components/schemas/"):
            nome = ref.rsplit("/", 1)[1]
            if nome not in vistos:
                vistos.add(nome)
                _refs_alcancaveis(schemas[nome], schemas, vistos)
        for valor in no.values():
            _refs_alcancaveis(valor, schemas, vistos)
    elif isinstance(no, list):
        for valor in no:
            _refs_alcancaveis(valor, schemas, vistos)
    return vistos


# ------------------------------------------------------------------ especificação


def test_especificacao_openapi_31_valida(doc: dict[str, Any]) -> None:
    validar_openapi(doc)  # levanta exceção se o documento não seguir o OpenAPI 3.1


def test_versao_openapi_31_e_contrato_v1(doc: dict[str, Any]) -> None:
    assert doc["openapi"].startswith("3.1.")
    assert doc["info"]["version"].startswith("1.")


def test_versao_1_3_0_no_info_e_no_cabecalho(doc: dict[str, Any], texto: str) -> None:
    """#84: a 1.3.0 só acrescenta; o cabeçalho do arquivo acompanha o info."""
    maior, menor, _ = (int(x) for x in doc["info"]["version"].split("."))
    assert (maior, menor) >= (1, 3)
    assert f"# Versão do contrato: {doc['info']['version']} " in texto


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
        if operation_id.startswith("admin_") and operation_id not in ADMIN_COM_AUDITORIA:
            assert op["x-permissao"] == "admin:gerenciar", operation_id
        if operation_id.startswith("jobs_"):
            assert op["x-permissao"] == "cron", operation_id


def test_publico_so_nas_tags_permitidas(ops: list[Operacao]) -> None:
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


# ------------------------------------------------------------------ 1.3.0 (#84)


def test_operacoes_novas_com_permissao_e_erros(por_id: dict[str, Operacao]) -> None:
    """Toda operação nova tem a permissão fixada; as protegidas documentam 401, 403 e 503."""
    for operation_id, permissao in OPERACOES_1_3_0.items():
        _, _, op = por_id[operation_id]
        assert op["x-permissao"] == permissao, operation_id
        if permissao != "publico":
            assert {"401", "403", "503"} <= set(op["responses"]), operation_id
            assert "security" not in op, f"{operation_id} não pode desligar a autenticação"


def test_rotas_do_solicitante_nao_expoem_estado_interno(ops: list[Operacao], schemas: dict[str, Any]) -> None:
    """ADR-006 (L11): nenhuma resposta 2xx de `solicitacoes_*` alcança o estado interno."""
    proibidos = {"SituacaoSolicitacao", "EventoLinhaTempo", "DicionarioResposta", "ItemRevisao"}
    conferidas = 0
    for _, _, op in ops:
        if not op["operationId"].startswith("solicitacoes_"):
            continue
        for status, resposta in op["responses"].items():
            if status.startswith("2") and "application/json" in resposta.get("content", {}):
                alcancados = _refs_alcancaveis(_schema_resposta(op, status), schemas)
                assert not alcancados & proibidos, (op["operationId"], alcancados & proibidos)
                conferidas += 1
    assert conferidas >= 5
    detalhe = _refs_alcancaveis({"$ref": "#/components/schemas/SolicitacaoDetalhe"}, schemas)
    assert {"SituacaoPublica", "EventoLinhaTempoPublico"} <= detalhe
    assert schemas["SolicitacaoResumo"]["properties"]["situacao"] == {
        "$ref": "#/components/schemas/SituacaoPublica"
    }


def test_linha_do_tempo_publica_fechada_e_sem_situacao_anterior(schemas: dict[str, Any]) -> None:
    evento = schemas["EventoLinhaTempoPublico"]
    assert evento["additionalProperties"] is False
    assert set(evento["properties"]) == {"situacao", "quando", "descricao_publica"}
    assert "viram um só" in evento["description"]
    # A equipe continua vendo o estado interno na mesa de revisão.
    mesa = schemas["ItemRevisao"]["properties"]["solicitacao"]["allOf"][1]["properties"]["linha_do_tempo"]
    assert mesa["items"] == {"$ref": "#/components/schemas/EventoLinhaTempo"}


def test_situacao_publica_igual_a_tabela_do_paragrafo_10_2(schemas: dict[str, Any]) -> None:
    """O enum público é subconjunto do interno (compatível) e bate com docs/01 §10.2."""
    publica = schemas["SituacaoPublica"]["enum"]
    assert set(publica) < set(ESTADOS_SECAO_10)
    texto = (RAIZ / "docs" / "01-requisitos-e-regras.md").read_text(encoding="utf-8")
    secao = texto.split("### 10.2", 1)[1].split("\n## ", 1)[0]
    mapa = dict(re.findall(r"^\| `(\w+)` \| `(\w+)` \|$", secao, re.MULTILINE))
    assert sorted(mapa) == sorted(ESTADOS_SECAO_10), "todo estado interno precisa de linha na tabela"
    assert set(mapa.values()) == set(publica)
    assert {i for i, p in mapa.items() if p != i} == INTERNOS_AGRUPADOS
    assert all(mapa[i] == "em_processamento" for i in INTERNOS_AGRUPADOS)


def test_409_do_solicitante_e_filtro_usam_situacao_publica(
    doc: dict[str, Any], por_id: dict[str, Operacao]
) -> None:
    for operation_id in ("solicitacoes_complementar", "solicitacoes_cancelar"):
        assert "situação pública" in por_id[operation_id][2]["description"], operation_id
    filtro = next(
        p for p in por_id["solicitacoes_listar_minhas"][2]["parameters"] if p.get("name") == "situacao"
    )
    assert "convertido" in filtro["description"]
    assert (
        "SituacaoPublica"
        in doc["components"]["schemas"]["Problema"]["properties"]["situacao_atual"]["description"]
    )


def test_mensagem_da_complementacao_chega_ao_solicitante(schemas: dict[str, Any]) -> None:
    """L13: o texto escrito pela equipe aparece no detalhe do protocolo."""
    detalhe = schemas["SolicitacaoDetalhe"]["allOf"][1]["properties"]
    assert "mensagem_complementacao" in detalhe
    assert "mensagem_ao_solicitante" in detalhe["mensagem_complementacao"]["description"]
    assert (
        "como está" in schemas["PedidoComplementacao"]["properties"]["mensagem_ao_solicitante"]["description"]
    )


def test_pendencia_com_codigo_fechado_e_prazo_do_dominio(
    doc: dict[str, Any], schemas: dict[str, Any]
) -> None:
    """L17 / ADR-007: código é enum; prazo, fonte e marca de simulação são só de leitura."""
    codigos = schemas["CodigoPendencia"]["enum"]
    assert "DOC_AUSENTE" in codigos and "OUTRO" in codigos
    pendencia = schemas["Pendencia"]["properties"]
    assert pendencia["codigo"] == {"$ref": "#/components/schemas/CodigoPendencia"}
    for campo in ("prazo", "fonte_prazo", "prazo_interno_simulacao"):
        assert pendencia[campo]["readOnly"] is True, campo
    validador = _validador(doc, "Pendencia")
    assert validador.is_valid({"codigo": "DOC_AUSENTE", "descricao": "Falta o comprovante."})
    assert not validador.is_valid({"codigo": "QUALQUER_COISA", "descricao": "x"})


def test_prazo_fora_da_simulacao_exige_fonte(doc: dict[str, Any]) -> None:
    """PR #83 / ADR-007: cada prazo tem a própria fonte; sem simulação, a fonte é obrigatória."""
    validador = _validador(doc, "PrazoServico")
    fonte = {"documento_id": "SEP07-DOC-001", "trecho": "trecho fictício"}
    base = {"dias": 10, "unidade": "dias_corridos"}
    assert validador.is_valid({**base, "prazo_interno_simulacao": True, "fonte": None})
    assert validador.is_valid({**base, "prazo_interno_simulacao": False, "fonte": fonte})
    assert not validador.is_valid({**base, "prazo_interno_simulacao": False, "fonte": None})
    assert not validador.is_valid({**base, "prazo_interno_simulacao": False})


def test_versao_desatualizada_tem_type_proprio(doc: dict[str, Any], schemas: dict[str, Any]) -> None:
    """L20: os dois 409 da mesa têm `type` diferente."""
    exemplos = doc["components"]["responses"]["TransicaoInvalida"]["content"]["application/problem+json"][
        "examples"
    ]
    tipos = {e["value"]["type"].rsplit("/", 1)[1] for e in exemplos.values()}
    assert tipos == {"transicao-invalida", "versao-desatualizada"}
    assert "versao_atual" in schemas["Problema"]["properties"]
    validador = _validador(doc, "Problema")
    for exemplo in exemplos.values():
        assert validador.is_valid(exemplo["value"])


def test_relato_de_acessibilidade_publico_e_anonimo(
    doc: dict[str, Any], por_id: dict[str, Operacao], schemas: dict[str, Any]
) -> None:
    """L19: rota pública, corpo fechado, texto mascarado e sem identificar quem enviou."""
    _, metodo, op = por_id["acessibilidade_registrar_relato"]
    assert metodo == "post" and op["security"] == []
    assert {"202", "429"} <= set(op["responses"])
    assert "Anônima por padrão" in op["description"] and "mascarar()" in op["description"]
    assert "ignora `Authorization`" in op["description"] and "não usa nem grava IP" in op["description"]
    pagina = schemas["RelatoAcessibilidadeEntrada"]["properties"]["pagina"]
    assert pagina["pattern"] == "^[SE][0-9]{2}$"
    relato = _validador(doc, "RelatoAcessibilidadeEntrada")
    base = {"texto": "O botão Enviar não recebe foco pelo teclado."}
    assert relato.is_valid({**base, "pagina": "S08"}) and relato.is_valid({**base, "pagina": "E04"})
    assert not relato.is_valid({**base, "pagina": "Início"})
    assert "codigo_suporte" not in schemas["RelatoAcessibilidadeEntrada"]["required"]
    entrada = schemas["RelatoAcessibilidadeEntrada"]
    assert entrada["additionalProperties"] is False
    assert not {"usuario_id", "email", "cpf", "nome"} & set(entrada["properties"])
    assert entrada["properties"]["texto"]["maxLength"] == 2000


def test_perguntas_sem_evidencia_agregadas_e_mascaradas(
    schemas: dict[str, Any], por_id: dict[str, Operacao]
) -> None:
    """L01: o curador vê as perguntas sem dado de quem perguntou."""
    campos = set(schemas["PerguntaSemEvidencia"]["properties"])
    assert "pergunta_mascarada" in campos
    assert not {"usuario_id", "conversa_id", "mensagem_id", "pergunta"} & campos
    assert por_id["acervo_listar_perguntas_sem_evidencia"][2]["x-permissao"] == "acervo:gerenciar"


def test_confirmacao_do_email_novo_nao_derruba_a_sessao(por_id: dict[str, Operacao]) -> None:
    """L16: código errado → 422 (um 401 faria a web encerrar a sessão)."""
    op = por_id["titular_confirmar_email"][2]
    assert op["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/CodigoEntrada"
    }
    assert "nunca 401" in op["description"]
    assert "POST /v1/meus-dados/email/confirmacao" in por_id["titular_corrigir"][2]["description"]


def test_preferencias_de_acessibilidade_fechadas(doc: dict[str, Any]) -> None:
    """L12: só os quatro campos da tela S20."""
    validador = _validador(doc, "PreferenciasAcessibilidade")
    assert validador.is_valid({"tamanho_texto": "grande", "alto_contraste": None})
    assert not validador.is_valid({"tamanho_texto": "enorme"})
    assert not validador.is_valid({"deficiencia": "x"})


def test_servico_publico_com_descricao_perguntas_e_fonte_do_canal(
    doc: dict[str, Any], schemas: dict[str, Any]
) -> None:
    """L15/L21 e PR #83: campos novos opcionais; o catálogo real continua válido em `Servico`."""
    servico = schemas["Servico"]["properties"]
    assert {"descricao", "perguntas_exemplo"} <= set(servico)
    assert "fonte" in servico["canais_oficiais"]["items"]["properties"]
    assert not {"descricao", "perguntas_exemplo"} & set(schemas["Servico"]["required"])
    catalogo = json.loads((RAIZ / "config" / "dominio" / "servicos.json").read_text(encoding="utf-8"))
    validador = _validador(doc, "Servico")
    for item in catalogo["servicos"]:
        assert [e.message for e in validador.iter_errors(item)] == [], item["codigo"]


def test_termos_vigentes_publico_e_isento_de_aceite(por_id: dict[str, Operacao], doc: dict[str, Any]) -> None:
    """L02: `catalogo_*` (público e fora do 403 de aceite pendente) com os dois documentos."""
    caminho, _, op = por_id["catalogo_termos_vigentes"]
    assert caminho == "/v1/termos/vigentes" and op["security"] == []
    lista = _schema_resposta(op, "200")
    assert lista["minItems"] == lista["maxItems"] == 2
    assert "`catalogo_*`" in doc["info"]["description"]


def test_link_do_convite_some_da_url(por_id: dict[str, Operacao]) -> None:
    """L03: formato do link e limpeza imediata do token."""
    descricao = por_id["auth_aceitar_convite"][2]["description"]
    assert "?convite=" in descricao and "st.query_params.clear()" in descricao


def test_notificacao_aponta_para_o_relatorio(schemas: dict[str, Any]) -> None:
    """L14."""
    assert "relatorio_id" in schemas["Notificacao"]["properties"]
    assert "relatorio_id" not in schemas["Notificacao"]["required"]


def test_campos_novos_de_resposta_sao_opcionais(schemas: dict[str, Any]) -> None:
    """Compatibilidade 1.x: nenhum campo novo da 1.3.0 virou obrigatório em schema que já existia."""
    novos = {
        "Servico": {"descricao", "perguntas_exemplo"},
        "ServicoAdmin": {"prazos"},
        "Problema": {"versao_atual"},
        "SolicitacaoEntrada": {"protocolo_origem"},
        "Mensagem": {"anexos"},
        "Notificacao": {"relatorio_id"},
        "Convite": {"situacao", "criado_em"},
        "Pendencia": {"fonte_prazo", "prazo_interno_simulacao"},
    }

    def _objeto(nome: str) -> dict[str, Any]:
        schema = schemas[nome]
        return schema["allOf"][1] if "allOf" in schema else schema

    for nome, campos in novos.items():
        objeto = _objeto(nome)
        assert campos <= set(objeto["properties"]), nome
        assert not campos & set(objeto.get("required", [])), nome
    detalhe = schemas["SolicitacaoDetalhe"]["allOf"][1]
    assert {"mensagem_complementacao", "protocolo_origem"} <= set(detalhe["properties"])
    assert not {"mensagem_complementacao", "protocolo_origem"} & set(detalhe["required"])
    canal = schemas["Servico"]["properties"]["canais_oficiais"]["items"]
    assert "fonte" in canal["properties"] and "fonte" not in canal.get("required", [])


def test_pendencias_do_solicitante_so_da_equipe_e_sem_fundamentacao(
    doc: dict[str, Any], schemas: dict[str, Any]
) -> None:
    """Correção A (RF19): só o último pedido humano; `FUNDAMENTACAO_INSUFICIENTE` nunca é pública."""
    detalhe = schemas["SolicitacaoDetalhe"]["allOf"][1]["properties"]["pendencias"]
    assert detalhe["items"] == {"$ref": "#/components/schemas/PendenciaPublica"}
    descricao = _txt(detalhe["description"])
    for trecho in (
        "último `PedidoComplementacao`",
        "só em `aguardando_complementacao`",
        "lista vazia",
        "Nunca vêm de minuta não aprovada",
    ):
        assert trecho in descricao, trecho
    publicada = schemas["RespostaPublicada"]["properties"]["pendencias"]["items"]
    pedido = schemas["PedidoComplementacao"]["properties"]["pendencias"]
    assert publicada == pedido["items"] == {"$ref": "#/components/schemas/PendenciaPublica"}
    assert "422" in pedido["description"]
    validador = _validador(doc, "PendenciaPublica")
    assert validador.is_valid({"codigo": "DOC_AUSENTE", "descricao": "Falta o comprovante."})
    assert not validador.is_valid({"codigo": "FUNDAMENTACAO_INSUFICIENTE", "descricao": "Sem fonte."})
    # Na minuta interna (equipe), o código continua válido.
    assert _validador(doc, "Pendencia").is_valid({"codigo": "FUNDAMENTACAO_INSUFICIENTE", "descricao": "x"})


def test_409_do_solicitante_sem_estado_interno_no_detail(doc: dict[str, Any]) -> None:
    """Correção B: `situacao_atual` e `detail` só com a situação pública nas rotas do solicitante."""
    assert "`situacao_atual` e `detail` dos 409 usam só a situação pública" in _txt(
        doc["info"]["description"]
    )
    transicao = _txt(doc["components"]["responses"]["TransicaoInvalida"]["description"])
    assert "`situacao_atual` e `detail` usam só a situação pública" in transicao


def test_troca_de_email_exige_senha_e_nao_revela_conta(por_id: dict[str, Operacao]) -> None:
    """Correção E: senha atual com e-mail; e-mail de outra conta → mesmo 202; sem 409 na confirmação."""
    corrigir = por_id["titular_corrigir"][2]
    corpo = corrigir["requestBody"]["content"]["application/json"]["schema"]
    assert "senha_atual" in corpo["properties"]
    assert corpo["dependentRequired"] == {"email": ["senha_atual"]}
    assert "Nunca vai para log nem para auditoria" in corpo["properties"]["senha_atual"]["description"]
    validador = jsonschema.Draft202012Validator(corpo)
    assert validador.is_valid({"nome": "Maria Fictícia"})
    assert validador.is_valid({"email": "maria.ficticia@exemplo.gov.br", "senha_atual": "x"})
    assert not validador.is_valid({"email": "maria.ficticia@exemplo.gov.br"})
    assert "mesmo 202" in corrigir["description"] and "nunca 401" in corrigir["description"]
    confirmar = por_id["titular_confirmar_email"][2]
    assert "409" not in confirmar["responses"]
    assert "revoga as outras sessões" in confirmar["description"]


def test_perguntas_sem_evidencia_mascaradas_e_fora_da_gold(
    schemas: dict[str, Any], por_id: dict[str, Operacao]
) -> None:
    """Mascarada e sem cópia na camada gold (#105), até 300 caracteres, frequência ≥ 2."""
    props = schemas["PerguntaSemEvidencia"]["properties"]
    assert props["pergunta_mascarada"]["maxLength"] == 300
    assert props["frequencia"]["minimum"] == 2
    assert "pessoas distintas" in props["frequencia"]["description"]
    descricao = por_id["acervo_listar_perguntas_sem_evidencia"][2]["description"]
    assert "não é copiado para a camada gold" in descricao and "mascarar()" in descricao


def test_unidade_fixa_por_prazo_e_edicao_de_um_jeito_so(doc: dict[str, Any]) -> None:
    """Complementação em dias corridos, SLA em dias úteis; `prazos` não se mistura com os campos antigos."""
    prazos = _validador(doc, "PrazosServico")
    ok = {"dias": 10, "prazo_interno_simulacao": True, "fonte": None}
    assert prazos.is_valid(
        {"complementacao": {**ok, "unidade": "dias_corridos"}, "sla_revisao": {**ok, "unidade": "dias_uteis"}}
    )
    assert not prazos.is_valid({"complementacao": {**ok, "unidade": "dias_uteis"}})
    edicao = _validador(doc, "ServicoAdminEdicao")
    assert edicao.is_valid({"ativo": True})
    assert not edicao.is_valid({"prazos": {}, "fonte_prazo": None})
    for antigo in (
        {"prazo_interno_simulacao": True},
        {"prazo_complementacao_dias": 10},
        {"sla_revisao_dias_uteis": 5},
    ):
        assert not edicao.is_valid({"prazos": {}, **antigo}), antigo
        assert edicao.is_valid(antigo), antigo
    assert not prazos.is_valid({"sla_revisao": {**ok, "unidade": "dias_corridos"}})


def test_codigo_pendencia_tolerado_e_erro_de_execucao_so_codigo(schemas: dict[str, Any]) -> None:
    """Correções F e baixa (L10)."""
    assert "o cliente tolera código desconhecido" in _txt(schemas["CodigoPendencia"]["description"])
    assert schemas["ExecucaoAgente"]["properties"]["erro"]["pattern"] == "^[a-z0-9_.]{1,60}$"
