"""Tabela de transições (§10/§10.1) e aderência dos enums ao contrato OpenAPI."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from seplag_ia.dominio.estados import (
    SITUACOES_FINAIS_SOLICITACAO,
    TRANSICOES_RELATORIO,
    TRANSICOES_SOLICITACAO,
    SituacaoRelatorio,
    SituacaoSolicitacao,
    TipoAtor,
    transicao_automatica,
    transicao_relatorio,
    transicao_solicitacao,
)
from seplag_ia.dominio.permissoes import PAPEIS_DE_ATOR, Papel, Permissao

CONTRATO = Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml"
S = SituacaoSolicitacao
R = SituacaoRelatorio

# Cópia literal do §10 (docs/01) e do stateDiagram (docs/02 §6): se a tabela mudar, este teste
# obriga a atualizar os documentos (e a trigger da #11) junto.
ESPERADAS_SOLICITACAO = {
    (S.RECEBIDA, S.EM_PROCESSAMENTO),
    (S.RECEBIDA, S.CANCELADA),
    (S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO),
    (S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO),
    (S.EM_PROCESSAMENTO, S.ERRO_PROCESSAMENTO),
    (S.ERRO_PROCESSAMENTO, S.EM_PROCESSAMENTO),
    (S.AGUARDANDO_COMPLEMENTACAO, S.EM_PROCESSAMENTO),
    (S.AGUARDANDO_COMPLEMENTACAO, S.CANCELADA_POR_DECURSO),
    (S.AGUARDANDO_COMPLEMENTACAO, S.CANCELADA),
    (S.AGUARDANDO_REVISAO, S.APROVADA),
    (S.AGUARDANDO_REVISAO, S.REPROVADA),
    (S.AGUARDANDO_REVISAO, S.EM_CORRECAO),
    (S.AGUARDANDO_REVISAO, S.AGUARDANDO_COMPLEMENTACAO),
    (S.REPROVADA, S.EM_CORRECAO),
    (S.EM_CORRECAO, S.EM_PROCESSAMENTO),
    (S.EM_CORRECAO, S.AGUARDANDO_REVISAO),
    (S.APROVADA, S.RESPONDIDA),
    (S.APROVADA, S.AGUARDANDO_REVISAO),
}
ESPERADAS_RELATORIO = {
    (R.AGUARDANDO_REVISAO, R.APROVADO),
    (R.AGUARDANDO_REVISAO, R.REPROVADO),
    (R.AGUARDANDO_REVISAO, R.EM_CORRECAO),
    (R.AGUARDANDO_REVISAO, R.AGUARDANDO_REVISAO),
    (R.EM_CORRECAO, R.AGUARDANDO_REVISAO),
    (R.REPROVADO, R.AGUARDANDO_REVISAO),
}


@pytest.fixture(scope="module")
def schemas() -> dict:
    return yaml.safe_load(CONTRATO.read_text(encoding="utf-8"))["components"]["schemas"]


@pytest.mark.parametrize(
    ("nome", "enum"),
    [
        ("SituacaoSolicitacao", SituacaoSolicitacao),
        ("SituacaoRelatorio", SituacaoRelatorio),
        ("Permissao", Permissao),
        ("Papel", Papel),
    ],
)
def test_enum_igual_ao_contrato(schemas: dict, nome: str, enum: type) -> None:
    assert [m.value for m in enum] == schemas[nome]["enum"]


def test_tabela_da_solicitacao_igual_ao_paragrafo_10() -> None:
    pares = [(t.de, t.para) for t in TRANSICOES_SOLICITACAO]
    assert len(pares) == len(set(pares)), "transição duplicada"
    assert set(pares) == ESPERADAS_SOLICITACAO


def test_tabela_do_relatorio_igual_ao_paragrafo_10_1() -> None:
    pares = [(t.de, t.para) for t in TRANSICOES_RELATORIO]
    assert len(pares) == len(set(pares))
    assert set(pares) == ESPERADAS_RELATORIO
    assert all(t.de is not R.APROVADO for t in TRANSICOES_RELATORIO), "aprovado é final"


def test_situacoes_finais_nao_tem_saida() -> None:
    assert {t.de for t in TRANSICOES_SOLICITACAO}.isdisjoint(SITUACOES_FINAIS_SOLICITACAO)


def test_automaticas_sao_exatamente_as_do_contrato_e_so_do_sistema() -> None:
    automaticas = {(t.de, t.para) for t in TRANSICOES_SOLICITACAO if t.automatica}
    assert automaticas == {(S.REPROVADA, S.EM_CORRECAO), (S.APROVADA, S.RESPONDIDA)}
    for t in TRANSICOES_SOLICITACAO:
        if t.automatica:
            assert t.autorizados == {TipoAtor.SISTEMA}
            assert transicao_automatica(t.de) is t
    assert transicao_automatica(S.AGUARDANDO_REVISAO) is None


def test_sistema_nunca_aprova_nem_reprova() -> None:
    """Regra 5 do CONTRIBUTING.md: decisão de revisão é sempre de um humano com permissão."""
    for para in (S.APROVADA, S.REPROVADA, S.EM_CORRECAO):
        t = transicao_solicitacao(S.AGUARDANDO_REVISAO, para)
        assert t is not None
        assert t.autorizados == {Permissao.MINUTA_APROVAR}
        assert t.exige_motivo is (para is not S.APROVADA)


def test_toda_situacao_e_alcancavel_a_partir_de_recebida() -> None:
    alcancadas, fronteira = {S.RECEBIDA}, [S.RECEBIDA]
    while fronteira:
        atual = fronteira.pop()
        for t in TRANSICOES_SOLICITACAO:
            if t.de is atual and t.para not in alcancadas:
                alcancadas.add(t.para)
                fronteira.append(t.para)
    assert alcancadas == set(SituacaoSolicitacao)


def test_consulta_ao_indice() -> None:
    assert transicao_solicitacao(S.RECEBIDA, S.RESPONDIDA) is None
    assert transicao_relatorio(R.APROVADO, R.AGUARDANDO_REVISAO) is None
    t = transicao_relatorio(R.AGUARDANDO_REVISAO, R.REPROVADO)
    assert t is not None and t.exige_motivo and t.autorizados == {Permissao.RELATORIO_APROVAR}


def test_tabelas_sao_imutaveis() -> None:
    t = TRANSICOES_SOLICITACAO[0]
    with pytest.raises(AttributeError):
        t.para = S.RESPONDIDA  # type: ignore[misc]
    assert isinstance(TRANSICOES_SOLICITACAO, tuple)
    assert isinstance(t.autorizados, frozenset)


def test_papeis_de_ator_iguais_ao_check_do_historico() -> None:
    """CHECK de ``app.historico_situacao.ator_papel`` na migração: sistema + os 7 papéis do contrato."""
    sql = (CONTRATO.parents[1] / "db" / "migrations" / "V202612121803__dados_solicitacoes.sql").read_text(
        encoding="utf-8"
    )
    check = re.search(r"ator_papel\s+text NOT NULL CHECK \(ator_papel IN \(([^)]*)\)\)", sql)
    assert check is not None
    assert set(re.findall(r"'([a-z_]+)'", check.group(1))) == PAPEIS_DE_ATOR
    assert {"sistema", *(str(p) for p in Papel)} == PAPEIS_DE_ATOR
