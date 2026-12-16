"""Leitura das perguntas sem evidência no Postgres, com o papel da aplicação (#105)."""

from __future__ import annotations

from datetime import UTC, date, datetime

import psycopg
import pytest

from seplag_ia.core.banco import Banco
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.conversas import RespostaChat, ServicoConversas
from seplag_ia.dominio.conversas_postgres import RepositorioConversasPostgres
from seplag_ia.dominio.perguntas_sem_evidencia import FontePerguntasPostgres, agrupar
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio

pytestmark = pytest.mark.integration

DIA = date(2026, 12, 14)
FILTROS = FiltrosRelatorio(DIA, DIA)


@pytest.fixture
def chat(banco_app: Banco, dono: psycopg.Connection):
    """``perguntar(texto, quando, tags, **resposta)`` grava uma troca de uma pessoa nova."""
    dono.execute("DELETE FROM app.conversa")

    def perguntar(texto, quando=datetime(2026, 12, 14, 15, tzinfo=UTC), tags=("SEP04",), **extra):
        svc = ServicoConversas(
            RepositorioConversasPostgres(banco_app), CifradorDeTeste(), relogio=lambda: quando
        )
        usuario = dono.execute(
            "INSERT INTO app.usuario (nome_exibicao) VALUES ('Fictício') RETURNING id"
        ).fetchone()[0]
        conversa = svc.criar(usuario)
        resposta = {"texto": "x", "citacoes": (), "teve_evidencia": False, "oferta_solicitacao": True} | extra
        svc.concluir_turno(svc.preparar_turno(usuario, conversa.id, texto, tags), RespostaChat(**resposta))
        return svc, usuario, conversa.id

    return perguntar


@pytest.fixture
def fonte(banco_app: Banco) -> FontePerguntasPostgres:
    return FontePerguntasPostgres(banco_app, CifradorDeTeste())


def test_so_entra_a_lacuna_real_do_acervo(chat, fonte) -> None:
    chat("lacuna")
    chat("com fonte", teve_evidencia=True)
    chat("bloqueada", bloqueada_por_guardrail=True)
    chat("andamento", resposta_do_sistema=True)
    assert [(p.texto, p.servicos, p.data) for p in fonte.ler(FILTROS)] == [("lacuna", ("SEP04",), DIA)]


def test_cada_resposta_fica_com_a_sua_pergunta(chat, fonte) -> None:
    """Várias trocas na mesma conversa, gravadas no mesmo instante: vale a ordem de gravação."""
    svc, usuario, conversa = chat("primeira", teve_evidencia=True)
    for texto, evidencia in (("do meio", False), ("terceira", True)):
        turno = svc.preparar_turno(usuario, conversa, texto)
        svc.concluir_turno(turno, RespostaChat("x", (), teve_evidencia=evidencia, oferta_solicitacao=False))
    assert [p.texto for p in fonte.ler(FILTROS)] == ["do meio"]


def test_periodo_no_fuso_de_cuiaba_e_filtro_de_servico(chat, fonte) -> None:
    """Cuiabá = UTC−4: o dia 14 vai de 04:00 UTC do dia 14 até antes de 04:00 UTC do dia 15."""
    chat("véspera", datetime(2026, 12, 14, 3, 59, 59, tzinfo=UTC))
    chat("primeira", datetime(2026, 12, 14, 4, 0, tzinfo=UTC))
    chat("última", datetime(2026, 12, 15, 3, 59, 59, tzinfo=UTC), tags=("SEP01", "SEP07"))
    chat("dia seguinte", datetime(2026, 12, 15, 4, 0, tzinfo=UTC))
    assert [p.texto for p in fonte.ler(FILTROS)] == ["primeira", "última"]
    assert [p.texto for p in fonte.ler(FiltrosRelatorio(DIA, DIA, ("SEP07",)))] == ["última"]


def test_conversa_excluida_some_na_hora(chat, fonte) -> None:
    chat("Como faço?")
    svc, usuario, conversa = chat("como faco")
    assert [x.frequencia for x in agrupar(fonte.ler(FILTROS))] == [2]
    svc.excluir(usuario, conversa)
    assert agrupar(fonte.ler(FILTROS)) == []
