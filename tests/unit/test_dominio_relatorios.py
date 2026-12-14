"""Issue #34: regras do domínio do relatório gerencial que a API não alcança (memória, sem banco)."""

from __future__ import annotations

from datetime import UTC, date, datetime
from uuid import uuid4

import pytest
from apoio_relatorios import FonteFalsa, RedatorFalso

from seplag_ia.core.erros import (
    Conflito,
    EmAndamento,
    PermissaoNegada,
    ServicoIndisponivel,
    TransicaoInvalida,
    VersaoDesatualizada,
)
from seplag_ia.dominio.estados import SituacaoRelatorio
from seplag_ia.dominio.maquina_estados import Ator
from seplag_ia.dominio.permissoes import PERMISSOES_POR_PAPEL, Papel
from seplag_ia.dominio.relatorios import ServicoRelatorios, bloqueia_aprovacao, hash_filtros
from seplag_ia.dominio.relatorios_memoria import ArmazenamentoRelatoriosEmMemoria
from seplag_ia.dominio.relatorios_portas import ChaveRelatorio, FiltrosRelatorio
from seplag_ia.dominio.revisao_portas import Decisao

FILTROS = FiltrosRelatorio(date(2026, 11, 1), date(2026, 11, 30), ("SEP07",))


def _gestor() -> Ator:
    return Ator.equipe(uuid4(), Papel.GESTOR, PERMISSOES_POR_PAPEL[Papel.GESTOR])


def _servico(arm: ArmazenamentoRelatoriosEmMemoria | None = None) -> ServicoRelatorios:
    arm = arm or ArmazenamentoRelatoriosEmMemoria()
    return ServicoRelatorios(arm.unidade_de_trabalho, FonteFalsa(), RedatorFalso())


def test_filtros_normalizam_e_recusam_periodo_invertido() -> None:
    a = FiltrosRelatorio(date(2026, 1, 1), date(2026, 1, 2), ("SEP07", "SEP04", "SEP07"))
    b = FiltrosRelatorio(date(2026, 1, 1), date(2026, 1, 2), ("SEP04", "SEP07"))
    assert a.servicos == ("SEP04", "SEP07") and hash_filtros(a) == hash_filtros(b)
    with pytest.raises(ValueError):
        FiltrosRelatorio(date(2026, 1, 2), date(2026, 1, 1))
    assert bloqueia_aprovacao(["numero_fora_do_snapshot"]) and not bloqueia_aprovacao(["secao_ausente"])


def test_dominio_confere_a_permissao_de_novo() -> None:
    svc = _servico()
    revisor = Ator.equipe(uuid4(), Papel.REVISOR, PERMISSOES_POR_PAPEL[Papel.REVISOR])
    with pytest.raises(PermissaoNegada):
        svc.gerar(revisor, FILTROS, "chave-0000000000000001")
    with pytest.raises(PermissaoNegada):
        svc.decidir(revisor, uuid4(), Decisao.APROVAR, 1, None)


def test_sem_portas_a_geracao_e_503() -> None:
    svc = ServicoRelatorios(ArmazenamentoRelatoriosEmMemoria().unidade_de_trabalho)
    with pytest.raises(ServicoIndisponivel):
        svc.gerar(_gestor(), FILTROS, "chave-0000000000000001")
    with pytest.raises(ServicoIndisponivel):
        svc.editar(_gestor(), uuid4(), 1, "texto")


def test_chave_reservada_sem_relatorio_esta_em_andamento() -> None:
    arm = ArmazenamentoRelatoriosEmMemoria()
    gestor = _gestor()
    assert gestor.id is not None
    chave = ChaveRelatorio(gestor.id, "chave-0000000000000002", hash_filtros(FILTROS))
    with arm.unidade_de_trabalho() as uow:
        assert uow.relatorios.reservar_chave(chave, datetime.now(UTC)) is None
        uow.commit()
    with pytest.raises(EmAndamento) as erro:
        _servico(arm).gerar(gestor, FILTROS, "chave-0000000000000002")
    assert erro.value.cabecalhos["Retry-After"] == "5" and erro.value.tipo == "em-andamento"


def test_reserva_simultanea_da_mesma_chave_conflita() -> None:
    arm = ArmazenamentoRelatoriosEmMemoria()
    chave = ChaveRelatorio(uuid4(), "chave-0000000000000003", "h")
    with arm.unidade_de_trabalho() as a, arm.unidade_de_trabalho() as b:
        assert a.relatorios.reservar_chave(chave, datetime.now(UTC)) is None
        assert b.relatorios.reservar_chave(chave, datetime.now(UTC)) is None
        a.commit()
        with pytest.raises(Conflito):
            b.commit()


def test_edicoes_simultaneas_a_segunda_perde() -> None:
    arm = ArmazenamentoRelatoriosEmMemoria()
    svc, gestor = _servico(arm), _gestor()
    rid = svc.gerar(gestor, FILTROS, "chave-0000000000000004").relatorio.registro.id
    with arm.unidade_de_trabalho() as a, arm.unidade_de_trabalho() as b:
        for uow in (a, b):
            registro = uow.relatorios.travar(rid)
            uow.relatorios.atualizar(rid, SituacaoRelatorio.EM_CORRECAO, 1, registro.versao_linha)
        a.commit()
        with pytest.raises(VersaoDesatualizada):
            b.commit()
    assert arm.relatorios[rid].situacao is SituacaoRelatorio.EM_CORRECAO


def test_memoria_imita_os_triggers_do_banco() -> None:
    arm = ArmazenamentoRelatoriosEmMemoria()
    svc, gestor = _servico(arm), _gestor()
    rid = svc.gerar(gestor, FILTROS, "chave-0000000000000005").relatorio.registro.id
    with arm.unidade_de_trabalho() as uow:
        registro = uow.relatorios.travar(rid)
        with pytest.raises(TransicaoInvalida):  # aprovar sem o texto da versão
            uow.relatorios.atualizar(rid, SituacaoRelatorio.APROVADO, 2, registro.versao_linha)
        with pytest.raises(TransicaoInvalida):  # versão da linha desatualizada
            uow.relatorios.atualizar(rid, SituacaoRelatorio.APROVADO, 1, registro.versao_linha + 5)
        uow.relatorios.atualizar(rid, SituacaoRelatorio.REPROVADO, 1, registro.versao_linha)
        with pytest.raises(TransicaoInvalida):  # reprovado → aprovado não existe
            uow.relatorios.atualizar(rid, SituacaoRelatorio.APROVADO, 1, registro.versao_linha + 1)


def test_relogio_sem_fuso_e_recusado() -> None:
    arm = ArmazenamentoRelatoriosEmMemoria()
    svc = ServicoRelatorios(
        arm.unidade_de_trabalho, FonteFalsa(), RedatorFalso(), lambda: datetime(2026, 1, 1)
    )
    with pytest.raises(ValueError):
        svc.gerar(_gestor(), FILTROS, "chave-0000000000000006")
