"""Relatório gerencial (#71) no `cliente_api`: MOCK válido contra o contrato, regras do domínio
imitadas (permissões, idempotência, versões, decisões, exportação) e o cliente HTTP.

Dados FICTÍCIOS: snapshot do gerador do dashboard (`web/painel_mock.py`) e minuta-modelo de
`web/relatorio_mock.py`. Nenhum LLM.
"""

import json
import re
from datetime import UTC, date, datetime
from pathlib import Path

import cliente_api
import httpx
import pytest
import relatorio_mock
import yaml
from cliente_api import (
    SITUACOES_RELATORIO,
    ClienteHttp,
    ClienteMock,
    ErroApi,
    corpo_relatorio,
)
from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

RAIZ = Path(__file__).resolve().parents[3]
AGORA = datetime(2026, 12, 14, 15, 30, tzinfo=UTC)
PENDENTE = relatorio_mock.SEMENTE_PENDENTE
BLOQUEADA = relatorio_mock.SEMENTE_BLOQUEADA
APROVADA = relatorio_mock.SEMENTE_APROVADA
CHAVE = "chave-ficticia-0001"
SEM_RELATORIO = ("solicitante", "atendente", "revisor", "curador_acervo", "auditor", "admin")


@pytest.fixture(autouse=True)
def _relogio(monkeypatch):
    monkeypatch.setattr(cliente_api, "_agora", lambda: AGORA)


@pytest.fixture(scope="module")
def contrato() -> Registry:
    documento = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
    return Registry().with_resource(
        "urn:openapi", Resource.from_contents(documento, default_specification=DRAFT202012)
    )


@pytest.fixture(scope="module")
def documento() -> dict:
    return yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))


def validar(contrato: Registry, instancia, nome: str) -> None:
    Draft202012Validator(
        {"$ref": f"urn:openapi#/components/schemas/{nome}"},
        registry=contrato,
        format_checker=Draft202012Validator.FORMAT_CHECKER,
    ).validate(instancia)


def cliente(perfil: str = "gestor", estado: dict | None = None) -> ClienteMock:
    return ClienteMock(ClienteMock.entrar_como(perfil), estado={} if estado is None else estado)


def erro_de(chamada) -> ErroApi:
    with pytest.raises(ErroApi) as info:
        chamada()
    return info.value


def gerar(c: ClienteMock, servicos=(), chave: str = CHAVE) -> dict:
    return c.relatorios_gerar(corpo_relatorio(date(2026, 11, 1), date(2026, 11, 30), servicos), chave)


# ------------------------------------------------------------------ contrato
def test_lista_e_detalhes_validos_contra_o_contrato(contrato):
    c = cliente()
    lista = c.relatorios_listar()
    validar(contrato, lista, "Paginacao")  # e cada item como `RelatorioResumo` (resposta 200 da lista)
    assert lista["total"] == 3
    for resumo in lista["itens"]:
        validar(contrato, resumo, "RelatorioResumo")
        validar(contrato, c.relatorios_obter(resumo["id"]), "Relatorio")
        for versao in c.relatorios_versoes(resumo["id"]):
            validar(contrato, versao, "VersaoResumo")
    validar(contrato, c.relatorios_diff(PENDENTE, 1, 2), "Diff")


def test_corpo_de_gerar_e_decisao_validos_contra_o_contrato(contrato):
    corpo = corpo_relatorio(date(2026, 11, 1), date(2026, 11, 30), ["SEP01", "SEP01"], ["respondida"])
    validar(contrato, corpo, "FiltrosIndicadores")
    assert corpo["servicos"] == ["SEP01"]  # sem repetição
    assert "servicos" not in corpo_relatorio(date(2026, 11, 1), date(2026, 11, 30))


def test_situacoes_do_cliente_batem_com_o_contrato(documento):
    assert list(SITUACOES_RELATORIO) == documento["components"]["schemas"]["SituacaoRelatorio"]["enum"]


def test_permissoes_do_contrato_para_relatorios(documento):
    caminhos = documento["paths"]
    assert caminhos["/v1/relatorios/{relatorio_id}/decisao"]["post"]["x-permissao"] == "relatorio:aprovar"
    assert caminhos["/v1/relatorios"]["post"]["x-permissao"] == "relatorio:gerar"


# ------------------------------------------------------------------ permissões
@pytest.mark.parametrize("perfil", SEM_RELATORIO)
def test_sem_relatorio_gerar_recebe_403(perfil):
    c = cliente(perfil)
    for chamada in (c.relatorios_listar, lambda: c.relatorios_obter(PENDENTE), lambda: gerar(c)):
        assert erro_de(chamada).status == 403
    assert erro_de(lambda: c.relatorios_decidir(PENDENTE, "aprovar", 2)).status == 403


def test_sem_token_recebe_401():
    assert erro_de(ClienteMock(None).relatorios_listar).status == 401


# ------------------------------------------------------------------ gerar
def test_gerar_cria_em_aguardando_revisao_com_snapshot_do_dashboard():
    c = cliente()
    relatorio = gerar(c, ["SEP01"])
    assert relatorio["situacao"] == "aguardando_revisao"
    assert relatorio["versao_atual"] == 1
    assert relatorio["filtros"] == {"inicio": "2026-11-01", "fim": "2026-11-30", "servicos": ["SEP01"]}
    assert relatorio["snapshot"]["filtros"] == relatorio["filtros"]
    assert set(relatorio["snapshot"]["visualizacoes"]) == {
        "G1",
        "G2",
        "G3",
        "G4",
        "G5",
        "G6",
        "T2",
        "T5",
        "T6",
    }
    assert relatorio["alertas"] == []  # a minuta-modelo só usa números do snapshot
    assert [
        s.removeprefix("## ") for s in relatorio["texto_markdown"].splitlines() if s.startswith("## ")
    ] == list(relatorio_mock.SECOES)
    assert c.relatorios_listar()["itens"][0]["id"] == relatorio["id"]  # mais novo primeiro


def test_resumo_do_dashboard_e_snapshot_tem_os_mesmos_numeros():
    c = cliente()
    relatorio = gerar(c)
    resumo = c.dashboard_resumo(date(2026, 11, 1), date(2026, 11, 30))
    valores = {i["codigo"]: i["valor"] for i in resumo["indicadores"]}
    assert {i["codigo"]: i["valor"] for i in relatorio["snapshot"]["indicadores"]} == valores


def test_mesma_chave_e_mesmo_corpo_devolvem_o_mesmo_relatorio():
    c = cliente()
    assert gerar(c)["id"] == gerar(c)["id"]
    assert c.relatorios_listar()["total"] == 4


def test_mesma_chave_com_outro_corpo_da_409():
    c = cliente()
    gerar(c)
    erro = erro_de(lambda: gerar(c, ["SEP07"]))
    assert (erro.status, erro.tipo_curto) == (409, "conflito")


@pytest.mark.parametrize(
    ("corpo", "chave", "campo"),
    [
        ({"inicio": "2026-11-30", "fim": "2026-11-01"}, CHAVE, "fim"),
        ({"inicio": "2026-11-01"}, CHAVE, "fim"),
        ({"inicio": "2026-11-01", "fim": "2026-11-30", "servicos": ["SEP99"]}, CHAVE, "servicos"),
        ({"inicio": "2026-11-01", "fim": "2026-11-30", "situacoes": ["x"]}, CHAVE, "situacoes"),
        ({"inicio": "2026-11-01", "fim": "2026-11-30"}, "curta", "Idempotency-Key"),
    ],
)
def test_gerar_recusa_corpo_invalido_com_422(corpo, chave, campo):
    erro = erro_de(lambda: cliente().relatorios_gerar(corpo, chave))
    assert erro.status == 422
    assert campo in [e["campo"] for e in erro.erros]


# ------------------------------------------------------------------ versões e diff
def test_editar_cria_versao_humana_e_roda_o_validador():
    c = cliente()
    texto = c.relatorios_obter(PENDENTE)["texto_markdown"] + "\nForam 98765 pedidos."
    novo = c.relatorios_editar(PENDENTE, 2, texto)
    assert novo["versao_atual"] == 3
    assert novo["alertas"] == [relatorio_mock.ALERTA_NUMERO_FORA]
    ultima = c.relatorios_versoes(PENDENTE)[-1]
    assert (ultima["origem"], ultima["editado_por"]) == ("edicao_humana", "Carla")


def test_editar_sobre_versao_velha_da_409_com_a_versao_atual():
    erro = erro_de(lambda: cliente().relatorios_editar(PENDENTE, 1, "Texto FICTÍCIO."))
    assert (erro.status, erro.tipo_curto, erro.extras["versao_atual"]) == (409, "versao-desatualizada", 2)


def test_editar_aprovado_da_409_e_texto_vazio_da_422():
    c = cliente()
    assert erro_de(lambda: c.relatorios_editar(APROVADA, 1, "Texto.")).tipo_curto == "transicao-invalida"
    assert erro_de(lambda: c.relatorios_editar(PENDENTE, 2, "   ")).status == 422


def test_diff_traz_o_texto_unificado_e_404_para_versao_que_nao_existe():
    c = cliente()
    diff = c.relatorios_diff(PENDENTE, 1, 2)
    assert diff["diff_unificado"].startswith("--- versão 1\n+++ versão 2")
    assert any(linha.startswith("+Revisar") for linha in diff["diff_unificado"].splitlines())
    assert erro_de(lambda: c.relatorios_diff(PENDENTE, 1, 9)).status == 404


def test_id_que_nao_e_uuid_da_422_e_id_desconhecido_da_404():
    c = cliente()
    assert erro_de(lambda: c.relatorios_obter("../x")).status == 422
    assert erro_de(lambda: c.relatorios_obter("00000000-0000-4000-8000-000000000999")).status == 404


# ------------------------------------------------------------------ decisões
def test_aprovar_congela_e_registra_o_revisor():
    c = cliente()
    aprovado = c.relatorios_decidir(PENDENTE, "aprovar", 2)
    assert aprovado["situacao"] == "aprovado"
    assert (aprovado["revisao"]["revisor"], aprovado["revisao"]["versao"]) == ("Carla", 2)
    assert erro_de(lambda: c.relatorios_decidir(PENDENTE, "reprovar", 2, "Outra decisão")).status == 409


@pytest.mark.parametrize(("decisao", "situacao"), [("reprovar", "reprovado"), ("corrigir", "em_correcao")])
def test_reprovar_e_corrigir_exigem_justificativa(decisao, situacao):
    c = cliente()
    erro = erro_de(lambda: c.relatorios_decidir(PENDENTE, decisao, 2, "ruim"))
    assert (erro.status, erro.erros[0]["campo"]) == (422, "justificativa")
    feito = c.relatorios_decidir(PENDENTE, decisao, 2, "Faltou explicar a queda FICTÍCIA.")
    assert feito["situacao"] == situacao
    assert feito["revisao"]["justificativa"] == "Faltou explicar a queda FICTÍCIA."


def test_decidir_versao_velha_da_409_versao_desatualizada():
    erro = erro_de(lambda: cliente().relatorios_decidir(PENDENTE, "aprovar", 1))
    assert (erro.tipo_curto, erro.extras["versao_atual"]) == ("versao-desatualizada", 2)


def test_versao_com_numero_fora_do_snapshot_nao_e_aprovada():
    c = cliente()
    assert c.relatorios_obter(BLOQUEADA)["alertas"] == [relatorio_mock.ALERTA_NUMERO_FORA]
    erro = erro_de(lambda: c.relatorios_decidir(BLOQUEADA, "aprovar", 1))
    assert (erro.status, erro.tipo_curto) == (409, "transicao-invalida")
    assert c.relatorios_obter(BLOQUEADA)["situacao"] == "aguardando_revisao"


def test_quem_editou_a_ultima_versao_nao_aprova_rn10():
    c = cliente()
    assert c.relatorios_obter(PENDENTE)["pode_aprovar"] is True
    editado = c.relatorios_editar(
        PENDENTE, 2, c.relatorios_obter(PENDENTE)["texto_markdown"] + "\nTexto FICTÍCIO."
    )
    assert editado["pode_aprovar"] is False and "Quem editou" in editado["motivo_nao_pode_aprovar"]
    erro = erro_de(lambda: c.relatorios_decidir(PENDENTE, "aprovar", 3))
    assert (erro.status, erro.tipo_curto) == (403, "segregacao-de-funcoes")
    assert c.relatorios_decidir(PENDENTE, "reprovar", 3, "Prefiro outra pessoa.")["situacao"] == "reprovado"


def test_versao_antiga_nao_decidida_fica_substituida_como_no_dominio():
    c = cliente()
    assert [v["situacao"] for v in c.relatorios_versoes(PENDENTE)] == ["substituida", "aguardando_revisao"]
    c.relatorios_decidir(PENDENTE, "corrigir", 2, "Ajustar o resumo.")
    c.relatorios_editar(PENDENTE, 2, c.relatorios_obter(PENDENTE)["texto_markdown"] + "\nTexto FICTÍCIO.")
    situacoes = [v["situacao"] for v in c.relatorios_versoes(PENDENTE)]
    assert situacoes == ["substituida", "em_correcao", "aguardando_revisao"]  # decidida mantém a decisão
    assert [v["situacao"] for v in c.relatorios_versoes(APROVADA)] == ["aprovado"]


def test_regerar_so_de_reprovado_ou_em_correcao():
    c = cliente()
    assert erro_de(lambda: c.relatorios_regerar(PENDENTE)).status == 409
    c.relatorios_decidir(PENDENTE, "reprovar", 2, "Números confusos.")
    novo = c.relatorios_regerar(PENDENTE)
    assert (novo["situacao"], novo["versao_atual"]) == ("aguardando_revisao", 3)
    assert "rodada 2" in novo["texto_markdown"]
    assert c.relatorios_versoes(PENDENTE)[-1]["origem"] == "ia"


# ------------------------------------------------------------------ exportar
def test_exportar_markdown_do_aprovado_pdf_422_e_nao_aprovado_409():
    c = cliente()
    conteudo = c.relatorios_exportar(APROVADA, "md")
    assert conteudo.decode("utf-8") == c.relatorios_obter(APROVADA)["texto_markdown"]
    pdf = erro_de(lambda: c.relatorios_exportar(APROVADA, "pdf"))
    assert (pdf.status, pdf.erros[0]["campo"]) == (422, "formato")
    assert erro_de(lambda: c.relatorios_exportar(PENDENTE, "md")).status == 409


# ------------------------------------------------------------------ dados fictícios
def test_snapshot_sem_dado_pessoal_direto():
    c = cliente()
    texto = json.dumps(
        [c.relatorios_obter(i["id"]) for i in c.relatorios_listar()["itens"]], ensure_ascii=False
    )
    assert "SEPLAG-2026-" not in texto  # nenhum protocolo
    assert not re.search(r"[\w.]+@[\w-]+\.[a-z]", texto)  # nenhum e-mail
    for codigo in ("T1", "T3", "T4"):  # tabelas com protocolo, revisor ou pergunta livre ficam de fora
        assert f'"{codigo}"' not in texto


def test_validador_aceita_numeros_do_snapshot_e_ignora_metadados():
    snapshot = {"versao_dados": "abc123", "indicadores": [{"valor": 87.5}, {"valor": 1234}]}
    assert (
        relatorio_mock.validar("Cumprimento 87,5% em 1.234 pedidos. Prompt minuta_gerencial@0.1.0.", snapshot)
        == []
    )
    assert relatorio_mock.validar("Foram 99 pedidos.", snapshot) == [relatorio_mock.ALERTA_NUMERO_FORA]


# ------------------------------------------------------------------ HTTP
def _http(pedidos: list[httpx.Request], resposta: httpx.Response | None = None) -> ClienteHttp:
    def rota(pedido: httpx.Request) -> httpx.Response:
        pedidos.append(pedido)
        return resposta or httpx.Response(200, json={})

    tokens = {"access_token": "a", "refresh_token": "r", "token_type": "bearer", "expires_in": 900}
    return ClienteHttp("http://api.teste", lambda: tokens, transporte=httpx.MockTransport(rota))


def test_http_gerar_envia_corpo_e_idempotency_key():
    pedidos: list[httpx.Request] = []
    corpo = corpo_relatorio(date(2026, 11, 1), date(2026, 11, 30), ["SEP01"])
    _http(pedidos).relatorios_gerar(corpo, CHAVE)
    assert (pedidos[0].method, pedidos[0].url.path) == ("POST", "/v1/relatorios")
    assert pedidos[0].headers["Idempotency-Key"] == CHAVE
    assert json.loads(pedidos[0].content) == corpo


def test_http_listar_editar_decidir_diff_e_regerar():
    pedidos: list[httpx.Request] = []
    c = _http(pedidos)
    c.relatorios_listar("aprovado", pagina=2, por_pagina=10)
    c.relatorios_editar(PENDENTE, 2, "Texto FICTÍCIO.")
    c.relatorios_decidir(PENDENTE, "aprovar", 2)
    c.relatorios_decidir(PENDENTE, "reprovar", 2, "Justificativa FICTÍCIA.")
    c.relatorios_diff(PENDENTE, 1, 2)
    c.relatorios_regerar(PENDENTE)
    lista, editar, aprovar, reprovar, diff, regerar = pedidos
    assert dict(lista.url.params) == {"situacao": "aprovado", "pagina": "2", "por_pagina": "10"}
    assert editar.url.path == f"/v1/relatorios/{PENDENTE}/versoes"
    assert json.loads(editar.content) == {"versao_base": 2, "texto_markdown": "Texto FICTÍCIO."}
    assert json.loads(aprovar.content) == {"decisao": "aprovar", "versao": 2}  # sem justificativa vazia
    assert json.loads(reprovar.content)["justificativa"] == "Justificativa FICTÍCIA."
    assert (diff.url.path, dict(diff.url.params)) == (
        f"/v1/relatorios/{PENDENTE}/diff",
        {"de": "1", "para": "2"},
    )
    assert (regerar.method, regerar.url.path) == ("POST", f"/v1/relatorios/{PENDENTE}/regeracao")


def test_http_exportar_devolve_bytes_e_recusa_formato_e_id_estranhos():
    pedidos: list[httpx.Request] = []
    c = _http(pedidos, httpx.Response(200, content=b"## Resumo\n", headers={"Content-Type": "text/markdown"}))
    assert c.relatorios_exportar(APROVADA, "md") == b"## Resumo\n"
    assert pedidos[0].url.params["formato"] == "md"
    with pytest.raises(ValueError):
        c.relatorios_exportar(APROVADA, "docx")
    with pytest.raises(ValueError):
        c.relatorios_obter("../admin")
    assert len(pedidos) == 1


def test_http_409_versao_desatualizada_traz_a_versao_atual():
    corpo = {
        "type": "https://seplag-ia.exemplo.gov.br/problemas/versao-desatualizada",
        "title": "Versão desatualizada",
        "status": 409,
        "detail": "Outra pessoa salvou uma versão nova.",
        "versao_atual": 3,
    }
    c = _http([], httpx.Response(409, json=corpo))
    erro = erro_de(lambda: c.relatorios_editar(PENDENTE, 2, "Texto."))
    assert (erro.tipo_curto, erro.extras["versao_atual"]) == ("versao-desatualizada", 3)
