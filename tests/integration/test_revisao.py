"""Issue #31: revisão humana da minuta individual pela API, em memória e no Postgres.

Fluxo completo até o cidadão ver a resposta aprovada; o cidadão nunca vê minuta não aprovada;
reprovar e pedir correção voltam ao processamento; permissões (atendente não aprova, solicitante
recebe 403) e segregação de funções; versão aprovada imutável; pedido de complementação.
As respostas são conferidas contra os schemas de ``contracts/openapi.yaml``. O Postgres roda como
``seplag_app`` num banco descartável (pulado sem ``DATABASE_URL``). Só dados fictícios.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
import yaml
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from apoio_auth import entrar_como, servico_teste

from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import catalogo_de_dados
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import Ator, MaquinaEstados
from seplag_ia.dominio.revisao import ServicoRevisao
from seplag_ia.dominio.revisao_memoria import ArmazenamentoRevisaoEmMemoria
from seplag_ia.dominio.revisao_postgres import UnidadeDeTrabalhoRevisaoPostgres
from seplag_ia.dominio.solicitacoes import EntradaSolicitacao, ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres

pytestmark = pytest.mark.integration

S = SituacaoSolicitacao
CONTRATO = yaml.safe_load(
    (Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
)
REV = PREFIXO_V1 + "/revisao"
SOL = PREFIXO_V1 + "/solicitacoes"
CPF_FICTICIO = "999.982.247-99"
CATALOGO = catalogo_de_dados(
    {
        "servicos": [
            {
                "codigo": "SEP07",
                "nome": "Serviço SEP07",
                "aceita_solicitacao_formal": True,
                "ativo": True,
                "prazo_complementacao_dias": 10,
                "prazo_interno_simulacao": True,
                "fonte_prazo": None,
            }
        ]
    }
)
ENTRADA = EntradaSolicitacao(
    servico="SEP07", descricao="Quero saber quais documentos preciso para a licença para capacitação."
)
MINUTA_IA = "Para a licença para capacitação, apresente o plano de estudos [1]."
MINUTA_EDITADA = "Olá! Para a licença para capacitação, envie o plano de estudos assinado [1]."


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


def dicionario_ia(protocolo: str) -> dict[str, Any]:
    """DicionarioResposta v1 fictício, como o Workflow do Squad IA entregaria."""
    return {
        "schema_version": "1.0",
        "protocolo": protocolo,
        "categoria": "SEP07",
        "dados_extraidos": {
            "cpf_servidor": {"valor": CPF_FICTICIO, "origem": {"trecho": f"CPF {CPF_FICTICIO}"}},
            "cargo": {"valor": "Analista Fictício", "origem": {"arquivo_id": "a1", "pagina": 1}},
        },
        "verificacoes": [{"regra": "RN02", "situacao": "nao_atende", "detalhe": "falta o plano"}],
        "fontes": [
            {
                "indice": 1,
                "documento_id": "doc-ficticio",
                "chunk_id": "doc-ficticio#1",
                "titulo": "Manual fictício de licenças",
                "url": "https://exemplo.gov.br/manual",
                "trecho": "O plano de estudos é obrigatório.",
                "data_acesso": "2026-12-01",
            }
        ],
        "pendencias": [
            {"codigo": "DOC_AUSENTE", "descricao": "Plano de estudos assinado."},
            {"codigo": "FUNDAMENTACAO_INSUFICIENTE", "descricao": "Sem norma sobre prazo."},
        ],
        "alertas": ["duplicidade"],
        "resultado_proposto": "orientacao_fornecida",
        "minuta_resposta": MINUTA_IA,
        "campos_publicos": ["protocolo", "categoria", "minuta_resposta", "fontes"],
        "versao": 1,
        "situacao": "aguardando_revisao",
    }


class Relogio:
    """Avança um minuto a cada leitura (ordem estável entre histórico e pedidos)."""

    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.agora += timedelta(minutes=1)
        return self.agora


class Ambiente:
    """API real (TestClient) com auth em memória e solicitações/revisão no backend pedido."""

    def __init__(self, backend: str, request: pytest.FixtureRequest) -> None:
        self.relogio = Relogio()
        self.dono: psycopg.Connection | None = None
        cifrador = CifradorDeTeste()
        if backend == "memoria":
            self.persistencia: Any = PersistenciaSolicitacoesEmMemoria()
            self.arm_revisao: ArmazenamentoRevisaoEmMemoria | None = ArmazenamentoRevisaoEmMemoria(
                self.persistencia
            )
            fabrica: Any = self.arm_revisao.unidade_de_trabalho
        else:
            banco = request.getfixturevalue("banco_app")
            self.dono = request.getfixturevalue("dono")
            self.persistencia = PersistenciaSolicitacoesPostgres(banco, cifrador)
            self.arm_revisao = None
            fabrica = lambda: UnidadeDeTrabalhoRevisaoPostgres(banco, cifrador)  # noqa: E731
        self.fabrica = fabrica
        self.solicitacoes = ServicoSolicitacoes(
            self.persistencia, self.persistencia.anexos(), CATALOGO, cifrador, self.relogio
        )
        self.revisao = ServicoRevisao(
            fabrica, self.persistencia, self.persistencia.anexos(), cifrador, self.relogio
        )
        self.auth = servico_teste()
        app = criar_app(
            carregar_configuracao({"AMBIENTE": "teste"}),
            autenticacao=self.auth,
            servico_solicitacoes=self.solicitacoes,
            servico_revisao=self.revisao,
        )
        self.cli = TestClient(app)

    def pessoa(self, *papeis: str, nome: str = "Servidor Fictício") -> tuple[UUID, dict[str, str]]:
        usuario_id, token = entrar_como(self.auth, list(papeis))
        uid = UUID(usuario_id)
        if self.dono is not None:
            self.dono.execute("INSERT INTO app.usuario (id, nome_exibicao) VALUES (%s, %s)", (uid, nome))
        else:
            assert self.arm_revisao is not None
            self.arm_revisao.nomes_exibicao[uid] = nome
        return uid, {"Authorization": f"Bearer {token}"}

    def solicitacao_com_minuta(self, cidadao: UUID) -> str:
        """Cidadão abre a solicitação; o Workflow processa e grava a minuta v1 (aguardando_revisao)."""
        criada = self.solicitacoes.criar(cidadao, ENTRADA, f"chave-{self.relogio().timestamp()}")
        protocolo = criada.detalhe.resumo.protocolo
        registro = self.persistencia.obter_por_protocolo(protocolo)
        MaquinaEstados(self.fabrica, lambda *a: None, self.relogio).transicionar(
            registro.id, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema()
        )
        self.revisao.registrar_minuta_ia(registro.id, dicionario_ia(protocolo))
        return protocolo

    def notificacoes(self, tipo: str) -> int:
        if self.dono is not None:
            return self.dono.execute(
                "SELECT count(*) FROM app.notificacao WHERE tipo = %s", (tipo,)
            ).fetchone()[0]
        assert self.arm_revisao is not None
        return sum(1 for n in self.arm_revisao.notificacoes if n.tipo.value == tipo)


@pytest.fixture
def amb(backend: str, request: pytest.FixtureRequest) -> Ambiente:
    return Ambiente(backend, request)


def _decidir(
    amb: Ambiente, h: dict[str, str], protocolo: str, decisao: str, versao: int, **extra: Any
) -> Any:
    return amb.cli.post(
        f"{REV}/{protocolo}/decisao", headers=h, json={"decisao": decisao, "versao": versao, **extra}
    )


def _editar(amb: Ambiente, h: dict[str, str], protocolo: str, versao_base: int, **extra: Any) -> Any:
    corpo = {"versao_base": versao_base, "minuta_resposta": MINUTA_EDITADA, **extra}
    return amb.cli.post(f"{REV}/{protocolo}/versoes", headers=h, json=corpo)


def _visao_do_cidadao(amb: Ambiente, h: dict[str, str], protocolo: str) -> dict[str, Any]:
    resp = amb.cli.get(f"{SOL}/{protocolo}", headers=h)
    assert resp.status_code == 200, resp.text
    corpo = resp.json()
    validar("SolicitacaoDetalhe", corpo)
    return corpo


# ------------------------------------------------------------------ fluxo completo
def test_fluxo_completo_ate_o_cidadao_ver_a_resposta_aprovada(amb: Ambiente) -> None:
    cidadao, hc = amb.pessoa("solicitante", nome="Maria Fictícia")
    _, ha = amb.pessoa("atendente")
    revisor, hr = amb.pessoa("revisor")
    protocolo = amb.solicitacao_com_minuta(cidadao)

    fila = amb.cli.get(f"{REV}/fila", headers=hr)
    assert fila.status_code == 200, fila.text
    validar("Paginacao", fila.json())
    item = next(i for i in fila.json()["itens"] if i["protocolo"] == protocolo)
    validar("ItemFila", item)
    assert item["situacao"] == "aguardando_revisao" and item["solicitante_mascarado"] == "M*** F***"
    assert item["prazo_sla"] == "2026-12-17" and item["alertas"] == ["duplicidade"]

    mesa = amb.cli.get(f"{REV}/{protocolo}", headers=ha).json()
    validar("ItemRevisao", mesa)
    assert mesa["dicionario"]["versao"] == 1 and [v["origem"] for v in mesa["versoes"]] == ["ia"]
    assert mesa["dicionario"]["fontes"][0]["titulo"] == "Manual fictício de licenças"

    editada = _editar(amb, ha, protocolo, 1, campos_publicos=["pendencias"], comentario="linguagem simples")
    assert editada.status_code == 201, editada.text
    validar("ItemRevisao", editada.json())
    assert editada.json()["dicionario"]["versao"] == 2
    assert editada.json()["versoes"][-1]["editado_por"] == "Servidor Fictício"

    aprovada = _decidir(amb, hr, protocolo, "aprovar", 2)
    assert aprovada.status_code == 200, aprovada.text
    corpo = aprovada.json()
    validar("DecisaoResultado", corpo)
    assert corpo["situacao"] == "respondida" and corpo["publicada"] is True and corpo["versao"] == 2

    visao = _visao_do_cidadao(amb, hc, protocolo)
    assert visao["situacao"] == "respondida"
    resposta = visao["resposta"]
    validar("RespostaPublicada", resposta)
    assert resposta["versao"] == 2 and resposta["minuta_resposta"] == MINUTA_EDITADA
    assert [p["codigo"] for p in resposta["pendencias"]] == ["DOC_AUSENTE"]  # interna filtrada
    assert set(resposta) <= {
        "protocolo",
        "categoria",
        "minuta_resposta",
        "fontes",
        "pendencias",
        "versao",
        "publicada_em",
    }
    assert amb.notificacoes("resposta_aprovada") == 1

    versoes = amb.cli.get(f"{REV}/{protocolo}/versoes", headers=hr).json()
    for v in versoes:
        validar("VersaoResumo", v)
    assert [(v["versao"], v["situacao"]) for v in versoes] == [(1, "aguardando_revisao"), (2, "respondida")]
    v2 = amb.cli.get(f"{REV}/{protocolo}/versoes/2", headers=hr).json()
    validar("DicionarioResposta", v2)
    assert v2["revisao"]["decisao"] == "aprovada" and v2["revisao"]["revisor_id"] == str(revisor)
    assert v2["revisao"]["versao_aprovada"] == 2
    if amb.dono is not None:
        linha = amb.dono.execute("SELECT versao, decisao, revisor_id FROM app.revisao").fetchone()
        assert linha == (2, "aprovar", revisor)


def test_cidadao_nunca_ve_minuta_nao_aprovada(amb: Ambiente) -> None:
    cidadao, hc = amb.pessoa("solicitante")
    _, ha = amb.pessoa("atendente")
    _, hr = amb.pessoa("revisor")
    protocolo = amb.solicitacao_com_minuta(cidadao)

    def sem_minuta() -> None:
        visao = _visao_do_cidadao(amb, hc, protocolo)
        assert visao["resposta"] is None and visao["situacao"] == "em_processamento"
        texto = str(visao)
        assert MINUTA_IA not in texto and MINUTA_EDITADA not in texto and CPF_FICTICIO not in texto

    sem_minuta()
    assert _editar(amb, ha, protocolo, 1).status_code == 201
    sem_minuta()
    assert (
        _decidir(amb, hr, protocolo, "reprovar", 2, justificativa="Faltou citar a norma.").status_code == 200
    )
    sem_minuta()
    assert amb.cli.get(f"{SOL}/{protocolo}", headers=amb.pessoa("solicitante")[1]).status_code == 404


# ------------------------------------------------------------------ reprovar e corrigir
@pytest.mark.parametrize("decisao", ["reprovar", "corrigir"])
def test_reprovar_e_corrigir_voltam_ao_processamento(amb: Ambiente, decisao: str) -> None:
    cidadao, hc = amb.pessoa("solicitante")
    _, ha = amb.pessoa("atendente")
    _, hr = amb.pessoa("revisor")
    protocolo = amb.solicitacao_com_minuta(cidadao)

    sem_justificativa = _decidir(amb, hr, protocolo, decisao, 1)
    assert sem_justificativa.status_code == 422, sem_justificativa.text
    resp = _decidir(amb, hr, protocolo, decisao, 1, justificativa=f"Revise o texto, CPF {CPF_FICTICIO}.")
    assert resp.status_code == 200, resp.text
    validar("DecisaoResultado", resp.json())
    assert resp.json()["situacao"] == "em_correcao" and resp.json()["publicada"] is False

    mesa = amb.cli.get(f"{REV}/{protocolo}", headers=hr).json()
    passos = [(e["situacao_anterior"], e["situacao"]) for e in mesa["solicitacao"]["linha_do_tempo"]]
    if decisao == "reprovar":
        assert passos[-2:] == [("aguardando_revisao", "reprovada"), ("reprovada", "em_correcao")]
    else:
        assert passos[-1] == ("aguardando_revisao", "em_correcao")
    assert mesa["dicionario"]["revisao"]["justificativa"] == "Revise o texto, CPF [CPF]."
    assert _visao_do_cidadao(amb, hc, protocolo)["situacao"] == "em_processamento"
    assert _decidir(amb, hr, protocolo, "aprovar", 1).json()["type"].endswith("/transicao-invalida")

    nova = _editar(amb, ha, protocolo, 1)
    assert nova.status_code == 201, nova.text
    assert nova.json()["solicitacao"]["situacao"] == "aguardando_revisao"
    assert nova.json()["dicionario"]["versao"] == 2


# ------------------------------------------------------------------ permissões e segregação
def test_permissoes_e_segregacao_de_funcoes(amb: Ambiente) -> None:
    cidadao, hc = amb.pessoa("solicitante")
    _, ha = amb.pessoa("atendente")
    _, hr = amb.pessoa("revisor")
    _, hg = amb.pessoa("gestor")
    _, hau = amb.pessoa("auditor")
    protocolo = amb.solicitacao_com_minuta(cidadao)

    corpo = problema(_decidir(amb, ha, protocolo, "aprovar", 1), 403, "sem-permissao")
    assert corpo["permissao"] == "minuta:aprovar"
    problema(_decidir(amb, hc, protocolo, "aprovar", 1), 403, "sem-permissao")
    problema(amb.cli.get(f"{REV}/fila", headers=hc), 403, "sem-permissao")
    problema(amb.cli.get(f"{REV}/{protocolo}", headers=hc), 403, "sem-permissao")
    problema(_editar(amb, hc, protocolo, 1), 403, "sem-permissao")
    problema(_editar(amb, hau, protocolo, 1), 403, "sem-permissao")
    problema(_editar(amb, hg, protocolo, 1), 403, "sem-permissao")  # gestor aprova, não edita

    # Auditor lê a fila e a mesa, com dados mascarados e sem poder aprovar.
    mesa_auditor = amb.cli.get(f"{REV}/{protocolo}", headers=hau).json()
    validar("ItemRevisao", mesa_auditor)
    assert mesa_auditor["dicionario"]["dados_extraidos"]["cargo"]["valor"] == "***"
    assert "descricao" not in mesa_auditor["solicitacao"] or mesa_auditor["solicitacao"]["descricao"] is None
    assert mesa_auditor["pode_aprovar"] is False
    mesa_revisor = amb.cli.get(f"{REV}/{protocolo}", headers=hr).json()
    assert mesa_revisor["dicionario"]["dados_extraidos"]["cpf_servidor"]["valor"] == "[CPF]"
    assert mesa_revisor["dicionario"]["dados_extraidos"]["cargo"]["valor"] == "Analista Fictício"
    assert mesa_revisor["pode_aprovar"] is True

    # Revisor edita (v2) e não pode aprovar a própria versão; versão desatualizada vem antes.
    assert _editar(amb, hr, protocolo, 1).status_code == 201
    corpo = problema(_decidir(amb, hr, protocolo, "aprovar", 1), 409, "versao-desatualizada")
    assert corpo["versao_atual"] == 2
    problema(_decidir(amb, hr, protocolo, "aprovar", 2), 403, "segregacao-de-funcoes")
    assert amb.cli.get(f"{REV}/{protocolo}", headers=hr).json()["pode_aprovar"] is False
    problema(_editar(amb, ha, protocolo, 1), 409, "versao-desatualizada")

    assert _decidir(amb, hg, protocolo, "aprovar", 2).json()["situacao"] == "respondida"


# ------------------------------------------------------------------ imutabilidade
def test_versao_aprovada_e_imutavel(amb: Ambiente) -> None:
    cidadao, hc = amb.pessoa("solicitante")
    _, ha = amb.pessoa("atendente")
    _, hr = amb.pessoa("revisor")
    protocolo = amb.solicitacao_com_minuta(cidadao)
    assert _decidir(amb, hr, protocolo, "aprovar", 1).status_code == 200
    antes = amb.cli.get(f"{REV}/{protocolo}/versoes/1", headers=hr).json()

    problema(_editar(amb, ha, protocolo, 1), 409, "transicao-invalida")
    problema(
        _decidir(amb, hr, protocolo, "corrigir", 1, justificativa="Mudar o texto."), 409, "transicao-invalida"
    )
    assert amb.cli.get(f"{REV}/{protocolo}/versoes/1", headers=hr).json() == antes
    assert len(amb.cli.get(f"{REV}/{protocolo}/versoes", headers=hr).json()) == 1
    assert _visao_do_cidadao(amb, hc, protocolo)["resposta"]["minuta_resposta"] == MINUTA_IA

    if amb.dono is not None:
        with pytest.raises(psycopg.errors.CheckViolation):
            amb.dono.execute(
                'UPDATE app.dicionario_resposta SET conteudo = conteudo || \'{"minuta_resposta": "x"}\''
            )


def test_edicao_depois_de_aprovada_gera_versao_nova_e_exige_nova_aprovacao(amb: Ambiente) -> None:
    """RN08: ``aprovada`` não fica parada (vira ``respondida``); se ficar, editar volta à revisão."""
    cidadao, _ = amb.pessoa("solicitante")
    _, ha = amb.pessoa("atendente")
    _, hr = amb.pessoa("revisor")
    protocolo = amb.solicitacao_com_minuta(cidadao)
    registro = amb.persistencia.obter_por_protocolo(protocolo)
    # Simula uma aprovação parada antes da publicação (a máquina sempre encadeia a publicação).
    if amb.dono is not None:
        amb.dono.execute(
            "UPDATE app.solicitacao SET situacao = 'aprovada', versao = versao + 1 WHERE id = %s",
            (registro.id,),
        )
        amb.dono.execute(
            "UPDATE app.dicionario_resposta SET situacao = 'aprovada' WHERE solicitacao_id = %s",
            (registro.id,),
        )
    else:
        arm = amb.persistencia.armazenamento
        with arm.trava:
            atual = arm.solicitacoes[registro.id]
            arm.solicitacoes[registro.id] = replace(atual, situacao=S.APROVADA, versao=atual.versao + 1)
        assert amb.arm_revisao is not None
        with amb.arm_revisao.trava:
            versoes = amb.arm_revisao.versoes[registro.id]
            versoes[0] = replace(versoes[0], situacao=S.APROVADA)

    resp = _editar(amb, ha, protocolo, 1)
    assert resp.status_code == 201, resp.text
    mesa = resp.json()
    assert mesa["solicitacao"]["situacao"] == "aguardando_revisao"
    assert [(v["versao"], v["situacao"]) for v in mesa["versoes"]] == [
        (1, "aprovada"),
        (2, "aguardando_revisao"),
    ]
    assert _decidir(amb, hr, protocolo, "aprovar", 2).json()["versao"] == 2


# ------------------------------------------------------------------ complementação
def test_pedir_complementacao_chega_ao_cidadao_com_prazo(amb: Ambiente) -> None:
    cidadao, hc = amb.pessoa("solicitante")
    _, ha = amb.pessoa("atendente")
    protocolo = amb.solicitacao_com_minuta(cidadao)
    url = f"{REV}/{protocolo}/complementacao"

    interna = {"versao": 1, "pendencias": [{"codigo": "FUNDAMENTACAO_INSUFICIENTE", "descricao": "x"}]}
    assert amb.cli.post(url, headers=ha, json=interna).status_code == 422
    corpo = {
        "versao": 1,
        "pendencias": [
            {"codigo": "DOC_AUSENTE", "descricao": "Envie o plano de estudos.", "prazo": "2030-01-01"}
        ],
        "mensagem_ao_solicitante": "Precisamos do plano de estudos assinado.",
    }
    problema(amb.cli.post(url, headers=ha, json={**corpo, "versao": 9}), 409, "versao-desatualizada")
    resp = amb.cli.post(url, headers=ha, json=corpo)
    assert resp.status_code == 200, resp.text
    validar("DecisaoResultado", resp.json())
    assert resp.json()["situacao"] == "aguardando_complementacao"

    visao = _visao_do_cidadao(amb, hc, protocolo)
    assert visao["situacao"] == "aguardando_complementacao" and visao["resposta"] is None
    assert visao["mensagem_complementacao"] == "Precisamos do plano de estudos assinado."
    assert [p["codigo"] for p in visao["pendencias"]] == ["DOC_AUSENTE"]
    assert (
        visao["pendencias"][0]["prazo"] != "2030-01-01" and visao["pendencias"][0]["prazo_interno_simulacao"]
    )
    assert amb.notificacoes("complementacao_pedida") == 1
    problema(amb.cli.post(url, headers=ha, json=corpo), 409, "transicao-invalida")


def test_fila_filtrada_pelo_papel_e_ordenada_por_prazo(amb: Ambiente) -> None:
    cidadao, _ = amb.pessoa("solicitante")
    _, ha = amb.pessoa("atendente")
    _, hr = amb.pessoa("revisor")
    _, hau = amb.pessoa("auditor")
    _, hg = amb.pessoa("gestor")
    primeira = amb.solicitacao_com_minuta(cidadao)
    segunda = amb.solicitacao_com_minuta(cidadao)
    assert _decidir(amb, hr, segunda, "corrigir", 1, justificativa="Ajustar a saudação.").status_code == 200

    def protocolos(h: dict[str, str], **params: Any) -> list[str]:
        resp = amb.cli.get(f"{REV}/fila", headers=h, params=params)
        assert resp.status_code == 200, resp.text
        return [i["protocolo"] for i in resp.json()["itens"] if i["protocolo"] in (primeira, segunda)]

    assert protocolos(hg) == [primeira]  # só aprova: aguardando_revisao
    assert protocolos(ha) == [primeira, segunda]  # edita: também em_correcao, por prazo
    assert protocolos(hr) == [primeira, segunda]
    assert protocolos(hau) == [primeira, segunda]
    assert protocolos(hg, situacao="em_correcao") == [segunda]
    assert protocolos(ha, sla="vencida") == []


# ------------------------------------------------------------------ reprocessamento (#256)
class _DisparoFalso:
    """Registra o que a rota mandaria ao Workflow, sem rodá-lo."""

    def __init__(self) -> None:
        self.pedidos: list[tuple[str, str]] = []

    def agendar(self, tarefas: Any, protocolo: str, motivo: str) -> None:
        self.pedidos.append((protocolo, motivo))


def test_reprocessar_volta_ao_processamento_e_dispara_uma_vez(amb: Ambiente) -> None:
    cidadao, _ = amb.pessoa("solicitante")
    _, ha = amb.pessoa("atendente")
    _, hr = amb.pessoa("revisor")
    _, haud = amb.pessoa("auditor")
    disparo = _DisparoFalso()
    amb.cli.app.state.processamento = disparo
    protocolo = amb.solicitacao_com_minuta(cidadao)
    url = f"{REV}/{protocolo}/reprocessamento"

    fora = amb.cli.post(url, headers=ha)
    assert fora.json()["type"].endswith("/transicao-invalida"), fora.text
    assert _decidir(amb, hr, protocolo, "corrigir", 1, justificativa="Cite a norma.").status_code == 200
    assert amb.cli.post(url, headers=haud).status_code == 403
    com_orientacao = amb.cli.post(url, headers=ha, json={"orientacao": "Cite a portaria."})
    assert com_orientacao.status_code == 422, com_orientacao.text

    resp = amb.cli.post(url, headers=ha)
    assert resp.status_code == 202, resp.text
    validar("DecisaoResultado", resp.json())
    assert (resp.json()["situacao"], resp.json()["versao"]) == ("em_processamento", 1)
    repetido = amb.cli.post(url, headers=ha, json={})
    assert repetido.json()["type"].endswith("/transicao-invalida"), repetido.text
    assert disparo.pedidos == [(protocolo, "reprocessamento")]


def test_retentativa_sem_minuta_segue_o_contrato_e_exige_workflow(amb: Ambiente) -> None:
    cidadao, _ = amb.pessoa("solicitante")
    _, ha = amb.pessoa("atendente")
    criada = amb.solicitacoes.criar(cidadao, ENTRADA, f"chave-{amb.relogio().timestamp()}")
    protocolo = criada.detalhe.resumo.protocolo
    sid = amb.persistencia.obter_por_protocolo(protocolo).id
    maquina = MaquinaEstados(amb.fabrica, lambda *a: None, amb.relogio)
    maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema())
    maquina.transicionar(sid, S.EM_PROCESSAMENTO, S.ERRO_PROCESSAMENTO, Ator.sistema())
    url = f"{REV}/{protocolo}/reprocessamento"

    amb.cli.app.state.processamento = None
    assert amb.cli.post(url, headers=ha).status_code == 503  # e a situação não muda
    disparo = _DisparoFalso()
    amb.cli.app.state.processamento = disparo
    resp = amb.cli.post(url, headers=ha)
    assert resp.status_code == 202, resp.text
    validar("DecisaoResultado", resp.json())
    assert (resp.json()["situacao"], resp.json()["versao"]) == ("em_processamento", 1)
    assert disparo.pedidos == [(protocolo, "retentativa")]
