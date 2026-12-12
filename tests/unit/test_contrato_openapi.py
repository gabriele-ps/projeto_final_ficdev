"""Verificação estrutural mínima de `contracts/openapi.yaml` (issue #8).

Sem PyYAML nem validador OpenAPI (fora da stack, ver ADR-005 proposto): os testes leem o
YAML como texto, apoiados nas convenções de indentação do próprio contrato
(caminhos com 2 espaços, métodos com 4, campos da operação com 6).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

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
    "/v1/anexos",
    "/v1/revisao/fila",
    "/v1/revisao/{protocolo}",
    "/v1/revisao/{protocolo}/versoes",
    "/v1/revisao/{protocolo}/diff",
    "/v1/revisao/{protocolo}/decisao",
    "/v1/revisao/{protocolo}/complementacao",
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


@pytest.fixture(scope="module")
def texto() -> str:
    return CONTRATO.read_text(encoding="utf-8")


def _bloco(texto: str, cabecalho: str) -> str:
    """Devolve as linhas de um bloco de nível 0 (ex.: 'paths:') até o próximo bloco de nível 0."""
    linhas = texto.splitlines()
    inicio = linhas.index(cabecalho) + 1
    fim = next(
        (i for i in range(inicio, len(linhas)) if linhas[i] and not linhas[i][0].isspace()),
        len(linhas),
    )
    return "\n".join(linhas[inicio:fim])


def _operacoes(texto: str) -> list[tuple[str, str, str]]:
    """Lista (caminho, método, corpo da operação) do bloco `paths:`."""
    ops: list[tuple[str, str, str]] = []
    caminho = metodo = None
    corpo: list[str] = []
    for linha in _bloco(texto, "paths:").splitlines():
        m_caminho = re.match(r"^  (/\S*):\s*$", linha)
        m_metodo = re.match(rf"^    ({'|'.join(METODOS)}):\s*$", linha)
        if m_caminho or m_metodo or re.match(r"^    \S", linha):
            if metodo:
                ops.append((caminho, metodo, "\n".join(corpo)))
            metodo, corpo = None, []
        if m_caminho:
            caminho = m_caminho.group(1)
        elif m_metodo:
            metodo = m_metodo.group(1)
        elif metodo:
            corpo.append(linha)
    if metodo:
        ops.append((caminho, metodo, "\n".join(corpo)))
    return ops


def _enum_do_schema(texto: str, nome: str) -> list[str]:
    bloco = re.search(rf"^    {nome}:\n((?:      .*\n|\s*\n)+)", texto, re.MULTILINE)
    assert bloco, f"schema {nome} não encontrado"
    enum = re.search(r"^      enum:\n((?:        - .*\n)+)", bloco.group(1), re.MULTILINE)
    assert enum, f"schema {nome} sem enum em lista"
    return [v.strip()[2:] for v in enum.group(1).splitlines()]


def test_versao_openapi_31_e_prefixo_v1(texto: str) -> None:
    assert re.search(r"^openapi: 3\.1\.\d+$", texto, re.MULTILINE)
    assert re.search(r"^  version: 1\.\d+\.\d+$", texto, re.MULTILINE)


def test_tags_exigidas_presentes(texto: str) -> None:
    tags = set(re.findall(r"^  - name: (\w+)$", _bloco(texto, "tags:"), re.MULTILINE))
    assert tags >= TAGS_EXIGIDAS, TAGS_EXIGIDAS - tags


def test_caminhos_obrigatorios_presentes(texto: str) -> None:
    caminhos = {c for c, _, _ in _operacoes(texto)}
    assert caminhos >= CAMINHOS_EXIGIDOS, CAMINHOS_EXIGIDOS - caminhos


def test_caminhos_de_negocio_usam_prefixo_v1(texto: str) -> None:
    for caminho, _, _ in _operacoes(texto):
        assert caminho.startswith("/v1/") or caminho in {"/health", "/internal/jobs/diario"}, caminho


def test_toda_operacao_tem_x_permissao_do_catalogo(texto: str) -> None:
    catalogo = set(re.findall(r"^  - (\S+)$", _bloco(texto, "x-catalogo-permissoes:"), re.MULTILINE))
    assert {"publico", "cron", "minuta:aprovar", "relatorio:aprovar", "admin:gerenciar"} <= catalogo
    ops = _operacoes(texto)
    assert len(ops) >= 60
    for caminho, metodo, corpo in ops:
        achado = re.search(r"^      x-permissao: (\S+)$", corpo, re.MULTILINE)
        assert achado, f"{metodo.upper()} {caminho} sem x-permissao"
        assert achado.group(1) in catalogo, f"{metodo.upper()} {caminho}: {achado.group(1)}"


def test_operacoes_publicas_e_jobs_declaram_seguranca(texto: str) -> None:
    for caminho, metodo, corpo in _operacoes(texto):
        permissao = re.search(r"^      x-permissao: (\S+)$", corpo, re.MULTILINE).group(1)
        if permissao == "publico":
            assert "      security: []" in corpo, f"{metodo.upper()} {caminho} pública sem security: []"
        if permissao == "cron" or caminho.startswith("/internal/"):
            assert "- cronSecret: []" in corpo, f"{metodo.upper()} {caminho} sem CRON_SECRET"


def test_operation_ids_unicos(texto: str) -> None:
    ids = re.findall(r"^      operationId: (\w+)$", texto, re.MULTILINE)
    assert len(ids) == len(set(ids))
    assert len(ids) == len(_operacoes(texto))


def test_estados_da_solicitacao_iguais_a_secao_10(texto: str) -> None:
    assert _enum_do_schema(texto, "SituacaoSolicitacao") == ESTADOS_SECAO_10


def test_perfis_iguais_a_secao_5(texto: str) -> None:
    perfis = re.search(r"^    Papel:\n(?:      .*\n)*?      enum: \[(.*)\]$", texto, re.MULTILINE)
    assert perfis
    assert [p.strip() for p in perfis.group(1).split(",")] == [
        "solicitante",
        "atendente",
        "revisor",
        "gestor",
        "curador_acervo",
        "auditor",
        "admin",
    ]


def test_erros_rfc7807_com_correlation_id(texto: str) -> None:
    assert "application/problem+json" in texto
    problema = re.search(r"^    Problema:\n((?:      .*\n|\s*\n)+)", texto, re.MULTILINE)
    assert problema and "correlation_id" in problema.group(1)
    respostas = set(re.findall(r"^    (\w+):$", _bloco_componentes(texto, "responses"), re.MULTILINE))
    assert respostas >= RESPOSTAS_DE_ERRO


def _bloco_componentes(texto: str, secao: str) -> str:
    comp = _bloco(texto, "components:")
    m = re.search(rf"^  {secao}:\n((?:    .*\n|      .*\n|\s*\n)+?)(?=^  \S|\Z)", comp + "\n", re.MULTILINE)
    assert m, secao
    return m.group(1)


def test_todas_as_refs_internas_existem(texto: str) -> None:
    for secao, nome in set(re.findall(r'\$ref: "#/components/(\w+)/(\w+)"', texto)):
        assert re.search(rf"^    {nome}:$", _bloco_componentes(texto, secao), re.MULTILINE), (
            f"#/components/{secao}/{nome}"
        )


def test_protocolo_e_idempotencia(texto: str) -> None:
    assert r'pattern: "^SEPLAG-\\d{4}-\\d{6}$"' in texto
    criar = next(c for p, m, c in _operacoes(texto) if p == "/v1/solicitacoes" and m == "post")
    assert "IdempotencyKey" in criar


def test_upload_limitado_a_4_mb(texto: str) -> None:
    assert "maximum: 4194304" in texto
    upload = next(c for p, m, c in _operacoes(texto) if p == "/v1/anexos" and m == "post")
    assert '"413"' in upload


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
