"""Rótulos de situação e SLA (fluxos §6): todo estado tem rótulo; o solicitante não vê estado interno."""

from datetime import date
from pathlib import Path

import pytest
import yaml
from componentes.situacao import FAIXAS_SLA, SITUACOES, rotulo_situacao, rotulo_sla
from estilo.tokens import NORMAL

RAIZ = Path(__file__).resolve().parents[3]

# Nomes exatos de docs/01 §10 (diagrama de estados).
ESTADOS_DOC_01 = {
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
}
INTERNOS = {
    "aguardando_revisao",
    "em_correcao",
    "reprovada",
    "erro_processamento",
    "aprovada",
    "em_processamento",
}


def _enum_contrato(nome: str) -> set[str]:
    contrato = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
    return set(contrato["components"]["schemas"][nome]["enum"])


def test_estados_do_web_batem_com_doc_e_contrato():
    assert set(SITUACOES) == ESTADOS_DOC_01
    assert set(SITUACOES) == _enum_contrato("SituacaoSolicitacao")
    assert set(FAIXAS_SLA) == _enum_contrato("FaixaSla")


@pytest.mark.parametrize("publico", ["solicitante", "equipe"])
@pytest.mark.parametrize("situacao", sorted(ESTADOS_DOC_01))
def test_todo_estado_tem_icone_texto_e_cor_semantica(situacao, publico):
    r = rotulo_situacao(situacao, publico)
    assert r.texto.strip()
    assert r.icone.startswith(":material/")
    assert r.cor in NORMAL
    assert r.como_texto == f"{r.icone} {r.texto}"


@pytest.mark.parametrize("situacao", sorted(INTERNOS))
def test_solicitante_ve_em_analise_nos_estados_internos(situacao):
    assert rotulo_situacao(situacao, "solicitante").texto == "Em análise"


def test_solicitante_nunca_ve_nome_de_estado_interno():
    textos = {rotulo_situacao(s, "solicitante").texto.lower() for s in ESTADOS_DOC_01}
    proibidos = {"aguardando revisão", "em correção", "reprovada", "erro no processamento", "aprovada"}
    assert not (textos & proibidos)
    assert textos == {
        "recebida",
        "em análise",
        "precisa da sua ação",
        "respondida",
        "cancelada por você",
        "encerrada por falta de complementação",
    }


def test_visao_da_equipe_usa_nomes_legiveis():
    assert rotulo_situacao("aguardando_revisao", "equipe").texto == "Aguardando revisão"
    assert rotulo_situacao("cancelada_por_decurso", "equipe").texto == "Cancelada por decurso"
    assert rotulo_situacao("erro_processamento", "equipe").texto == "Erro no processamento"


def test_complementacao_mostra_a_data():
    r = rotulo_situacao("aguardando_complementacao", "solicitante", date(2026, 12, 31))
    assert r.apoio.endswith("Envie até 31/12/2026.")
    assert rotulo_situacao("aguardando_complementacao", "solicitante").apoio == "Falta uma informação."


@pytest.mark.parametrize(("situacao", "publico"), [("inexistente", "solicitante"), ("recebida", "admin")])
def test_valores_desconhecidos_levantam(situacao, publico):
    with pytest.raises(ValueError):
        rotulo_situacao(situacao, publico)  # type: ignore[arg-type]


def test_rotulo_sla_fluxos_6_3():
    assert rotulo_sla("no_prazo").texto == "No prazo"
    assert rotulo_sla("vence_d2").texto == "Vence em até 2 dias"
    assert rotulo_sla("vencida").texto == "Prazo vencido"
    assert [rotulo_sla(f).cor for f in FAIXAS_SLA] == ["sucesso", "atencao", "erro"]
    assert len({rotulo_sla(f).icone for f in FAIXAS_SLA}) == 3  # ícones distintos: não só cor
    with pytest.raises(ValueError):
        rotulo_sla("atrasada")
