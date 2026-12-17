"""Issue #34: relatório gerencial pela API, em memória e no Postgres (RF08, RF09, RN09).

Fluxo gerar → revisar → aprovar → exportar; reprovar → regerar; pedir correção → editar; aprovado
imutável; 403 por papel; minuta com número inventado bloqueada (porta falsa que simula o
validador). As respostas são conferidas contra os schemas de ``contracts/openapi.yaml``. O Postgres
roda como ``seplag_app`` num banco descartável (pulado sem ``DATABASE_URL``). Só dados fictícios.
"""

from __future__ import annotations

import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from apoio_auth import entrar_como, servico_teste
from apoio_relatorios import NUMERO_INVENTADO, FonteFalsa, RedatorFalso

from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.erros import TransicaoInvalida
from seplag_ia.dominio.relatorios import ServicoRelatorios
from seplag_ia.dominio.relatorios_memoria import ArmazenamentoRelatoriosEmMemoria
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio, Snapshot, VersaoRelatorio
from seplag_ia.dominio.relatorios_postgres import UnidadeDeTrabalhoRelatoriosPostgres
from seplag_ia.dominio.revisao_portas import OrigemVersao

pytestmark = pytest.mark.integration

CONTRATO = yaml.safe_load(
    (Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
)
REL = PREFIXO_V1 + "/relatorios"
FILTROS = {"inicio": "2026-11-01", "fim": "2026-11-30", "servicos": ["SEP07", "SEP04"]}
CPF_FICTICIO = "999.982.247-99"
TEXTO_EDITADO = "## Resumo\n\nForam recebidas 48 solicitações; o SLA ficou em 81,25%.\n"


def validar(nome_schema: str, corpo: Any) -> None:
    schema = {"$ref": f"#/components/schemas/{nome_schema}", "components": CONTRATO["components"]}
    validador = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    erros = [e.message for e in validador.iter_errors(corpo)]
    assert not erros, erros


def problema(resp: Any, status: int, tipo: str) -> dict[str, Any]:
    assert resp.status_code == status, resp.text
    corpo = resp.json()
    validar("Problema", corpo)
    assert corpo["type"].endswith("/" + tipo), corpo
    return corpo


class Relogio:
    """Avança um minuto a cada leitura (ordem estável entre versões e decisões)."""

    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.agora += timedelta(minutes=1)
        return self.agora


class Ambiente:
    """API real (TestClient) com auth em memória e relatórios no backend pedido."""

    def __init__(self, backend: str, request: pytest.FixtureRequest) -> None:
        self.dono: psycopg.Connection | None = None
        self.arm: ArmazenamentoRelatoriosEmMemoria | None = None
        if backend == "memoria":
            self.arm = ArmazenamentoRelatoriosEmMemoria()
            self.fabrica: Any = self.arm.unidade_de_trabalho
        else:
            banco = request.getfixturevalue("banco_app")
            self.dono = request.getfixturevalue("dono")
            self.fabrica = lambda: UnidadeDeTrabalhoRelatoriosPostgres(banco)
        self.fonte = FonteFalsa()
        self.redator = RedatorFalso()
        self.servico = ServicoRelatorios(self.fabrica, self.fonte, self.redator, Relogio())
        self.auth = servico_teste()
        app = criar_app(
            carregar_configuracao({"AMBIENTE": "teste"}),
            autenticacao=self.auth,
            servico_relatorios=self.servico,
        )
        self.cli = TestClient(app)

    def pessoa(self, *papeis: str, nome: str = "Gestora Fictícia") -> tuple[UUID, dict[str, str]]:
        usuario_id, token = entrar_como(self.auth, list(papeis))
        uid = UUID(usuario_id)
        if self.dono is not None:
            self.dono.execute("INSERT INTO app.usuario (id, nome_exibicao) VALUES (%s, %s)", (uid, nome))
        else:
            assert self.arm is not None
            self.arm.nomes_exibicao[uid] = nome
        return uid, {"Authorization": f"Bearer {token}"}

    def gerar(self, h: dict[str, str], chave: str | None = None, corpo: dict[str, Any] | None = None) -> Any:
        cabecalhos = {**h, "Idempotency-Key": chave or f"chave-relatorio-{uuid4().hex}"}
        return self.cli.post(REL, headers=cabecalhos, json=corpo or FILTROS)

    def gerado(self, h: dict[str, str]) -> dict[str, Any]:
        resp = self.gerar(h)
        assert resp.status_code == 201, resp.text
        return resp.json()

    def decidir(self, h: dict[str, str], rid: str, decisao: str, versao: int, **extra: Any) -> Any:
        return self.cli.post(
            f"{REL}/{rid}/decisao", headers=h, json={"decisao": decisao, "versao": versao, **extra}
        )

    def editar(self, h: dict[str, str], rid: str, versao_base: int, texto: str = TEXTO_EDITADO) -> Any:
        return self.cli.post(
            f"{REL}/{rid}/versoes", headers=h, json={"versao_base": versao_base, "texto_markdown": texto}
        )


@pytest.fixture
def amb(backend: str, request: pytest.FixtureRequest) -> Ambiente:
    return Ambiente(backend, request)


# ------------------------------------------------------------------ fluxo completo
def test_gerar_revisar_aprovar_e_exportar(amb: Ambiente) -> None:
    gestora, h = amb.pessoa("gestor")
    outra, h2 = amb.pessoa("gestor", nome="Outra Gestora Fictícia")

    resp = amb.gerar(h, chave="chave-relatorio-0001")
    assert resp.status_code == 201, resp.text
    rel = resp.json()
    validar("Relatorio", rel)
    rid = rel["id"]
    assert resp.headers["Location"] == f"/v1/relatorios/{rid}"
    assert rel["situacao"] == "aguardando_revisao" and rel["versao_atual"] == 1
    assert rel["filtros"] == {"inicio": "2026-11-01", "fim": "2026-11-30", "servicos": ["SEP04", "SEP07"]}
    assert rel["indicadores_usados"] == ["cumprimento_sla", "solicitacoes_recebidas"]
    assert rel["alertas"] == [] and rel["revisao"] is None and rel["modelo"] == "modelo-falso"
    assert rel["snapshot"]["visualizacoes"]["T6"][0]["documento_id"] == "doc-ficticio"
    assert len(rel["versao_dados"]) == 64

    # Repetição idempotente: mesma chave e mesmo corpo → 200, sem chamar a IA de novo.
    repetido = amb.gerar(h, chave="chave-relatorio-0001")
    assert repetido.status_code == 200 and repetido.headers["Idempotency-Replayed"] == "true"
    assert repetido.json()["id"] == rid and len(amb.redator.chamadas) == 1 and amb.fonte.chamadas == 1
    outro_corpo = {**FILTROS, "fim": "2026-11-29"}
    problema(amb.gerar(h, chave="chave-relatorio-0001", corpo=outro_corpo), 409, "conflito")

    fila = amb.cli.get(REL, headers=h2, params={"situacao": "aguardando_revisao"})
    assert fila.status_code == 200, fila.text
    validar("Paginacao", fila.json())
    for item in fila.json()["itens"]:
        validar("RelatorioResumo", item)
    assert rid in [i["id"] for i in fila.json()["itens"]]
    aprovados = amb.cli.get(REL, headers=h, params={"situacao": "aprovado"}).json()["itens"]
    assert rid not in [i["id"] for i in aprovados]

    editado = amb.editar(h2, rid, 1)
    assert editado.status_code == 201, editado.text
    validar("Relatorio", editado.json())
    assert editado.json()["versao_atual"] == 2 and editado.json()["texto_markdown"] == TEXTO_EDITADO
    assert editado.json()["alertas"] == [] and "modelo" not in editado.json()

    # RN10: quem editou a versão atual não a aprova; a outra gestora pode.
    assert editado.json()["pode_aprovar"] is False
    assert "Quem editou" in editado.json()["motivo_nao_pode_aprovar"]
    problema(amb.decidir(h2, rid, "aprovar", 2), 403, "segregacao-de-funcoes")
    vista = amb.cli.get(f"{REL}/{rid}", headers=h).json()
    assert vista["pode_aprovar"] is True and vista["motivo_nao_pode_aprovar"] is None

    aprovado = amb.decidir(h, rid, "aprovar", 2)
    assert aprovado.status_code == 200, aprovado.text
    corpo = aprovado.json()
    validar("Relatorio", corpo)
    assert corpo["situacao"] == "aprovado" and corpo["pode_aprovar"] is False
    assert corpo["revisao"]["decisao"] == "aprovar" and corpo["revisao"]["revisor"] == "Gestora Fictícia"
    assert corpo["revisao"]["versao"] == 2 and "justificativa" not in corpo["revisao"]

    versoes = amb.cli.get(f"{REL}/{rid}/versoes", headers=h).json()
    for v in versoes:
        validar("VersaoResumo", v)
    assert [(v["versao"], v["origem"], v["editado_por"], v["situacao"]) for v in versoes] == [
        (1, "ia", None, "substituida"),
        (2, "edicao_humana", "Outra Gestora Fictícia", "aprovado"),
    ]
    diff = amb.cli.get(f"{REL}/{rid}/diff", headers=h, params={"de": 1, "para": 2})
    assert diff.status_code == 200, diff.text
    validar("Diff", diff.json())
    assert [a["campo"] for a in diff.json()["alteracoes"]] == ["texto_markdown", "origem"]
    assert "+Foram recebidas 48 solicitações; o SLA ficou em 81,25%." in diff.json()["diff_unificado"]
    problema(amb.cli.get(f"{REL}/{rid}/diff", headers=h, params={"de": 1, "para": 9}), 404, "nao-encontrado")

    exportado = amb.cli.get(f"{REL}/{rid}/exportacao", headers=h, params={"formato": "md"})
    assert exportado.status_code == 200, exportado.text
    assert exportado.headers["content-type"].startswith("text/markdown")
    assert exportado.text == TEXTO_EDITADO
    pdf = amb.cli.get(f"{REL}/{rid}/exportacao", headers=h, params={"formato": "pdf"})
    problema(pdf, 422, "validacao")

    if amb.dono is not None:
        linha = amb.dono.execute(
            "SELECT versao, decisao, revisor_id FROM app.revisao "
            "WHERE alvo_tipo = 'relatorio_gerencial' AND alvo_id = %s",
            (rid,),
        ).fetchone()
        assert linha == (2, "aprovar", gestora)
        tipos = [
            t
            for (t,) in amb.dono.execute(
                "SELECT tipo FROM audit.evento WHERE entidade = 'relatorio_gerencial' AND entidade_id = %s "
                "ORDER BY sequencia",
                (rid,),
            )
        ]
        assert tipos == ["relatorio.gerado", "relatorio.versao_editada", "relatorio.decisao"]
        chave = amb.dono.execute(
            "SELECT recurso_id FROM app.idempotencia WHERE operacao = 'relatorios_gerar' AND usuario_id = %s",
            (gestora,),
        ).fetchone()
        assert chave == (UUID(rid),)
        assert outra != gestora


def test_reprovar_impede_exportar_e_permite_regerar(amb: Ambiente) -> None:
    _, h = amb.pessoa("gestor")
    rid = amb.gerado(h)["id"]

    problema(amb.decidir(h, rid, "reprovar", 1), 422, "validacao")
    reprovado = amb.decidir(h, rid, "reprovar", 1, justificativa=f"Faltou contexto. CPF {CPF_FICTICIO}")
    assert reprovado.status_code == 200, reprovado.text
    validar("Relatorio", reprovado.json())
    assert reprovado.json()["situacao"] == "reprovado"
    assert reprovado.json()["revisao"]["justificativa"] == "Faltou contexto. CPF [CPF]"

    problema(amb.cli.get(f"{REL}/{rid}/exportacao", headers=h, params={"formato": "md"}), 409, "conflito")
    problema(amb.editar(h, rid, 1), 409, "transicao-invalida")
    problema(amb.decidir(h, rid, "aprovar", 1), 409, "transicao-invalida")

    regerado = amb.cli.post(f"{REL}/{rid}/regeracao", headers=h)
    assert regerado.status_code == 201, regerado.text
    validar("Relatorio", regerado.json())
    assert regerado.json()["situacao"] == "aguardando_revisao" and regerado.json()["versao_atual"] == 2
    # A orientação ao redator é a justificativa já mascarada; o snapshot é o mesmo.
    # RF08: a regeração usa o mesmo snapshot e nada da justificativa do gestor vai ao LLM.
    assert len(amb.redator.chamadas) == 2 and amb.redator.chamadas[0] == amb.redator.chamadas[1]
    assert amb.fonte.chamadas == 1
    problema(amb.cli.post(f"{REL}/{rid}/regeracao", headers=h), 409, "transicao-invalida")

    assert amb.decidir(h, rid, "aprovar", 2).json()["situacao"] == "aprovado"
    versoes = amb.cli.get(f"{REL}/{rid}/versoes", headers=h).json()
    assert [(v["origem"], v["situacao"]) for v in versoes] == [("ia", "reprovado"), ("ia", "aprovado")]


def test_pedir_correcao_e_editar(amb: Ambiente) -> None:
    _, h = amb.pessoa("gestor")
    rid = amb.gerado(h)["id"]
    corrigir = amb.decidir(h, rid, "corrigir", 1, justificativa="Detalhe as pendências.")
    assert corrigir.status_code == 200 and corrigir.json()["situacao"] == "em_correcao"
    problema(amb.decidir(h, rid, "aprovar", 1), 409, "transicao-invalida")
    desatualizada = problema(amb.editar(h, rid, 3), 409, "versao-desatualizada")
    assert desatualizada["versao_atual"] == 1
    editado = amb.editar(h, rid, 1)
    assert editado.status_code == 201 and editado.json()["situacao"] == "aguardando_revisao"
    problema(amb.decidir(h, rid, "aprovar", 1), 409, "versao-desatualizada")


# ------------------------------------------------------------------ aprovado imutável
def test_aprovado_e_imutavel(amb: Ambiente) -> None:
    _, h = amb.pessoa("gestor")
    rid = amb.gerado(h)["id"]
    assert amb.decidir(h, rid, "aprovar", 1).status_code == 200

    problema(amb.editar(h, rid, 1), 409, "transicao-invalida")
    problema(amb.decidir(h, rid, "reprovar", 1, justificativa="Mudei de ideia."), 409, "transicao-invalida")
    problema(amb.cli.post(f"{REL}/{rid}/regeracao", headers=h), 409, "transicao-invalida")

    # Nem por baixo do domínio: o repositório (e o trigger, no Postgres) recusa versão nova.
    snapshot = Snapshot({"indicadores": []}, "0" * 64)
    nova = VersaoRelatorio(
        UUID(rid), 2, OrigemVersao.IA, None, "texto", snapshot, (), (), None, None, datetime.now(UTC)
    )
    with amb.fabrica() as uow, pytest.raises(TransicaoInvalida):
        uow.relatorios.inserir_versao(nova)
    obtido = amb.cli.get(f"{REL}/{rid}", headers=h).json()
    assert obtido["situacao"] == "aprovado" and obtido["versao_atual"] == 1


# ------------------------------------------------------------------ minuta bloqueada
def test_minuta_com_numero_inventado_e_bloqueada(amb: Ambiente) -> None:
    _, h = amb.pessoa("gestor")
    _, h2 = amb.pessoa("gestor", nome="Outra Gestora Fictícia")
    amb.redator.inventar = True
    rel = amb.gerado(h)
    rid = rel["id"]
    assert rel["alertas"] == ["numero_fora_do_snapshot"] and NUMERO_INVENTADO in rel["texto_markdown"]
    assert rel["pode_aprovar"] is False and "número" in rel["motivo_nao_pode_aprovar"]

    bloqueado = problema(amb.decidir(h, rid, "aprovar", 1), 409, "transicao-invalida")
    assert bloqueado["situacao_atual"] == "aguardando_revisao"
    assert "número que não está nos dados" in bloqueado["detail"]

    # A edição roda o validador de novo: com o número inventado, continua bloqueada.
    ainda = amb.editar(h, rid, 1, texto=f"Foram {NUMERO_INVENTADO} solicitações.")
    assert ainda.status_code == 201 and ainda.json()["alertas"] == ["numero_fora_do_snapshot"]
    problema(amb.decidir(h2, rid, "aprovar", 2), 409, "transicao-invalida")

    corrigida = amb.editar(h, rid, 2)
    assert corrigida.status_code == 201 and corrigida.json()["alertas"] == []
    # RN10: quem corrigiu não aprova; outra gestora aprova.
    problema(amb.decidir(h, rid, "aprovar", 3), 403, "segregacao-de-funcoes")
    assert amb.decidir(h2, rid, "aprovar", 3).json()["situacao"] == "aprovado"


# ------------------------------------------------------------------ permissões
ROTAS = [
    ("get", "", None),
    ("post", "", FILTROS),
    ("get", "/{rid}", None),
    ("get", "/{rid}/versoes", None),
    ("post", "/{rid}/versoes", {"versao_base": 1, "texto_markdown": "x"}),
    ("get", "/{rid}/diff?de=1&para=1", None),
    ("post", "/{rid}/decisao", {"decisao": "aprovar", "versao": 1}),
    ("post", "/{rid}/regeracao", None),
    ("get", "/{rid}/exportacao?formato=md", None),
]


@pytest.mark.parametrize(
    "papel", ["solicitante", "atendente", "revisor", "curador_acervo", "auditor", "admin"]
)
def test_so_o_gestor_usa_o_relatorio(amb: Ambiente, papel: str) -> None:
    _, hg = amb.pessoa("gestor")
    rid = amb.gerado(hg)["id"]
    _, h = amb.pessoa(papel, nome="Pessoa Fictícia")
    h = {**h, "Idempotency-Key": "chave-relatorio-403-0001"}
    for metodo, caminho, corpo in ROTAS:
        resp = amb.cli.request(metodo, REL + caminho.format(rid=rid), headers=h, json=corpo)
        permissao = "relatorio:aprovar" if caminho.endswith("/decisao") else "relatorio:gerar"
        assert problema(resp, 403, "sem-permissao")["permissao"] == permissao, (metodo, caminho)
    assert amb.cli.get(REL).status_code == 401
    assert amb.cli.get(f"{REL}/{rid}", headers=hg).json()["situacao"] == "aguardando_revisao"


def test_relatorio_inexistente_e_404(amb: Ambiente) -> None:
    _, h = amb.pessoa("gestor")
    problema(amb.cli.get(f"{REL}/{uuid4()}", headers=h), 404, "nao-encontrado")
    problema(amb.decidir(h, str(uuid4()), "aprovar", 1), 404, "nao-encontrado")
    problema(amb.cli.post(f"{REL}/{uuid4()}/regeracao", headers=h), 404, "nao-encontrado")


def test_filtros_invalidos_e_falha_da_ia(amb: Ambiente) -> None:
    _, h = amb.pessoa("gestor")
    problema(amb.gerar(h, corpo={"inicio": "2026-11-30", "fim": "2026-11-01"}), 422, "validacao")
    problema(amb.gerar(h, corpo={**FILTROS, "servicos": ["XYZ99"]}), 422, "validacao")

    antes = amb.cli.get(REL, headers=h).json()["total"]
    amb.redator.falhar = True
    assert amb.gerar(h, chave="chave-relatorio-falha-01").status_code == 500
    amb.redator.falhar = False
    # A reserva da chave foi desfeita: a mesma chave gera o relatório na nova tentativa.
    assert amb.gerar(h, chave="chave-relatorio-falha-01").status_code == 201
    assert amb.cli.get(REL, headers=h).json()["total"] == antes + 1


def test_sem_fonte_nem_redator_a_geracao_fica_indisponivel() -> None:
    auth = servico_teste()
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste"}), autenticacao=auth)
    cli = TestClient(app)
    _, token = entrar_como(auth, ["gestor"])
    h = {"Authorization": f"Bearer {token}", "Idempotency-Key": "chave-relatorio-503-0001"}
    problema(cli.post(REL, headers=h, json=FILTROS), 503, "servico-indisponivel")
    assert cli.get(REL, headers=h).json() == {"itens": [], "total": 0, "pagina": 1, "por_pagina": 20}
    assert FiltrosRelatorio(date(2026, 1, 1), date(2026, 1, 1)).como_json() == {
        "inicio": "2026-01-01",
        "fim": "2026-01-01",
    }
