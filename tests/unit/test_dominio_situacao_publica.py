"""Issue #28 / ADR-006: situação pública, linha do tempo agrupada e 409 convertido."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import yaml

from seplag_ia.core.erros import TransicaoInvalida
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.situacao_publica import (
    DESCRICAO_COMPLEMENTACAO_RECEBIDA,
    DESCRICOES_PUBLICAS,
    MAPA_SITUACAO_PUBLICA,
    MSG_CONFLITO_SOLICITANTE,
    SituacaoPublica,
    conflito_para_solicitante,
    linha_do_tempo_publica,
    situacao_publica,
    situacoes_publicas_do_filtro,
)

RAIZ = Path(__file__).resolve().parents[2]
CONTRATO = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
S = SituacaoSolicitacao
P = SituacaoPublica
T0 = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)

INTERNOS = {S.AGUARDANDO_REVISAO, S.APROVADA, S.REPROVADA, S.EM_CORRECAO, S.ERRO_PROCESSAMENTO}


def _tabela_do_paragrafo_10_2() -> dict[str, str]:
    """Lê a tabela 'Estado interno | Situação pública' do docs/01 §10.2."""
    texto = (RAIZ / "docs" / "01-requisitos-e-regras.md").read_text(encoding="utf-8")
    secao = texto.split("### 10.2", 1)[1].split("\n## ", 1)[0]
    tabela = {}
    for linha in secao.splitlines():
        celulas = [c.strip().strip("`") for c in linha.strip().strip("|").split("|")]
        if len(celulas) == 2 and celulas[0] in set(S):
            tabela[celulas[0]] = celulas[1]
    return tabela


def test_mapa_igual_a_tabela_do_paragrafo_10_2_e_cobre_todo_o_enum():
    tabela = _tabela_do_paragrafo_10_2()
    assert set(tabela) == {s.value for s in S}
    assert {k.value: v.value for k, v in MAPA_SITUACAO_PUBLICA.items()} == tabela


def test_enums_iguais_ao_contrato():
    esquemas = CONTRATO["components"]["schemas"]
    assert [p.value for p in P] == esquemas["SituacaoPublica"]["enum"]
    assert set(esquemas["SituacaoPublica"]["enum"]) <= set(esquemas["SituacaoSolicitacao"]["enum"])


@pytest.mark.parametrize("interna", sorted(INTERNOS))
def test_estados_internos_viram_em_processamento(interna):
    assert situacao_publica(interna) is P.EM_PROCESSAMENTO


def test_toda_situacao_publica_tem_descricao_fixa():
    assert set(DESCRICOES_PUBLICAS) == set(P)


def test_filtro_converte_valores_internos():
    assert situacoes_publicas_do_filtro(["reprovada", "em_correcao"]) == {P.EM_PROCESSAMENTO}
    assert situacoes_publicas_do_filtro(["respondida"]) == {P.RESPONDIDA}
    with pytest.raises(ValueError):
        situacoes_publicas_do_filtro(["inexistente"])


def _eventos(*situacoes):
    return [(s, T0 + timedelta(hours=i)) for i, s in enumerate(situacoes)]


def test_reprovacao_nao_aparece_na_linha_do_tempo():
    com_reprovacao = linha_do_tempo_publica(
        _eventos(
            S.RECEBIDA,
            S.EM_PROCESSAMENTO,
            S.AGUARDANDO_REVISAO,
            S.REPROVADA,
            S.EM_CORRECAO,
            S.AGUARDANDO_REVISAO,
            S.APROVADA,
            S.RESPONDIDA,
        )
    )
    sem_reprovacao = linha_do_tempo_publica(
        _eventos(S.RECEBIDA, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, S.APROVADA, S.RESPONDIDA)
    )
    assert [e.situacao for e in com_reprovacao] == [P.RECEBIDA, P.EM_PROCESSAMENTO, P.RESPONDIDA]
    assert [e.situacao for e in sem_reprovacao] == [e.situacao for e in com_reprovacao]
    # Vale o primeiro horário do grupo.
    assert com_reprovacao[1].quando == T0 + timedelta(hours=1)


def test_complementacao_aparece_e_ganha_texto_proprio():
    linha = linha_do_tempo_publica(
        _eventos(S.RECEBIDA, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO, S.EM_PROCESSAMENTO)
    )
    assert [e.situacao for e in linha] == [
        P.RECEBIDA,
        P.EM_PROCESSAMENTO,
        P.AGUARDANDO_COMPLEMENTACAO,
        P.EM_PROCESSAMENTO,
    ]
    assert linha[1].descricao_publica == DESCRICOES_PUBLICAS[P.EM_PROCESSAMENTO]
    assert linha[3].descricao_publica == DESCRICAO_COMPLEMENTACAO_RECEBIDA


def test_recebimento_repetido_vira_um_so():
    linha = linha_do_tempo_publica(_eventos(S.RECEBIDA, S.RECEBIDA))
    assert len(linha) == 1


@pytest.mark.parametrize("interna", list(S))
def test_conflito_convertido_nunca_cita_estado_interno(interna):
    original = TransicaoInvalida(
        f'A solicitação está em "{interna.value}" e não pode ir para "cancelada".',
        situacao_atual=interna.value,
        versao_atual=3,
    )
    convertido = conflito_para_solicitante(original)
    assert convertido.status == 409
    assert convertido.tipo == "transicao-invalida"
    assert convertido.detalhe == MSG_CONFLITO_SOLICITANTE
    assert convertido.extensoes == {"situacao_atual": MAPA_SITUACAO_PUBLICA[interna].value}
    for estado in INTERNOS:
        assert estado.value not in convertido.detalhe


def test_conflito_sem_situacao_conhecida_nao_repassa_nada():
    assert conflito_para_solicitante(TransicaoInvalida("x")).extensoes == {}
    assert conflito_para_solicitante(TransicaoInvalida("x", situacao_atual="???")).extensoes == {}
