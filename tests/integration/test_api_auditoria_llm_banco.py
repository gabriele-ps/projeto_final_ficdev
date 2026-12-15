"""Issue #218: custo do chat e do Workflow, da chamada ao LLM até a gold, num Postgres real (LLM falso).

Roda como ``seplag_app`` num banco descartável (pulado sem ``DATABASE_URL``). Só dados fictícios.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from test_processamento_workflow import Ambiente

from seplag_ia.api.conversas import banco_das_conversas, preparar_assistente
from seplag_ia.core.banco import Banco
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.conversas import ServicoConversas
from seplag_ia.dominio.conversas_postgres import RepositorioConversasPostgres
from seplag_ia.dominio.processamento_postgres import ProcessamentoPostgres
from seplag_ia.ia.agente import ResultadoChat
from seplag_ia.ia.llm import RegistradorPostgres, RegistroExecucao, execucao_atual
from seplag_ia.ia.workflow import ExecucaoAgente

pytestmark = pytest.mark.integration

PERGUNTA = "Pergunta reservada com CPF 529.982.247-25"


class ChatFicticio:
    def __init__(self, registrador: RegistradorPostgres) -> None:
        self.registrador = registrador

    def responder(self, entrada: Any) -> ResultadoChat:
        for operacao, custo in (("embeddings", 0.001), ("completar", 0.002)):
            self.registrador.registrar(
                RegistroExecucao(operacao=operacao, modelo="modelo-ficticio", custo_usd=custo)  # type: ignore[arg-type]
            )
        em_curso = execucao_atual.get()
        assert em_curso is not None
        return ResultadoChat(
            texto="Olá", citacoes=[], teve_evidencia=False, oferta_solicitacao=False,
            servico_sugerido=None, execucao_id=em_curso.id,
        )  # fmt: skip


def _chamadas(dono: psycopg.Connection, alvo: str, alvo_id: UUID) -> list[tuple[Any, ...]]:
    return dono.execute(
        "SELECT l.operacao, l.custo_usd::float FROM audit.execucao_agente e"
        " JOIN audit.chamada_llm l ON l.execucao_id = e.id"
        " WHERE e.alvo = %s AND e.alvo_id = %s ORDER BY l.operacao",
        (alvo, alvo_id),
    ).fetchall()


def test_chat_grava_execucao_chamadas_e_custo_na_gold(banco_app: Banco, dono: psycopg.Connection) -> None:
    usuario = uuid4()
    dono.execute("INSERT INTO app.usuario (id, nome_exibicao) VALUES (%s, %s)", (usuario, "Pessoa Fictícia"))
    conversas = ServicoConversas(RepositorioConversasPostgres(banco_app), CifradorDeTeste())
    assistente = preparar_assistente(
        ChatFicticio(RegistradorPostgres(banco_app)), banco=banco_das_conversas(conversas)
    )
    assert assistente is not None
    turno = conversas.preparar_turno(usuario, conversas.criar(usuario).id, PERGUNTA)
    conversas.concluir_turno(turno, assistente.responder(turno))

    linhas = dono.execute(
        "SELECT status, custo_usd::float, concluido_em IS NOT NULL, row_to_json(e)::text"
        " FROM audit.execucao_agente e WHERE alvo = 'chat' AND alvo_id = %s",
        (turno.mensagem_id,),
    ).fetchall()
    assert len(linhas) == 1 and linhas[0][:3] == ("concluida", pytest.approx(0.003), True)
    assert "Pergunta" not in linhas[0][3]
    assert _chamadas(dono, "chat", turno.mensagem_id) == [("completar", 0.002), ("embeddings", 0.001)]
    dono.execute("SELECT gold.carregar()")
    custo = dono.execute("SELECT sum(custo_usd)::float FROM gold.fato_interacao_chat").fetchone()
    assert custo is not None and custo[0] == pytest.approx(0.003)


def test_workflow_liga_as_chamadas_a_execucao_da_solicitacao(
    banco_app: Banco, dono: psycopg.Connection
) -> None:
    amb = Ambiente(banco_app, dono)
    amb.llm._registrador = RegistradorPostgres(banco_app)
    uid, h = amb.cidadao()
    sid, _, resp = amb.criar_pela_api(uid, h)
    assert [c[0] for c in _chamadas(dono, "processar_solicitacao", sid)] == ["completar_estruturado"]
    status, cid = dono.execute(
        "SELECT e.status, l.correlation_id FROM audit.execucao_agente e"
        " JOIN audit.chamada_llm l ON l.execucao_id = e.id WHERE e.alvo_id = %s",
        (sid,),
    ).fetchone()  # type: ignore[misc]
    assert status == "concluida" and cid == resp.headers["x-correlation-id"]


def test_execucao_encerrada_nao_muda(banco_app: Banco, dono: psycopg.Connection) -> None:
    from dataclasses import replace
    from datetime import UTC, datetime

    agora = datetime.now(UTC)
    aberta = ExecucaoAgente(uuid4(), "chat", uuid4(), "em_andamento", 0, None, None, agora, None)
    gravar = ProcessamentoPostgres(banco_app).registrar_execucao
    gravar(aberta, None)
    gravar(replace(aberta, status="concluida", passos=1, custo_usd=0.5, concluido_em=agora), None)
    gravar(replace(aberta, status="erro", erro="tarde_demais", concluido_em=agora), None)
    linha = dono.execute(
        "SELECT status, passos, custo_usd::float, erro FROM audit.execucao_agente WHERE id = %s", (aberta.id,)
    ).fetchone()
    assert linha == ("concluida", 1, 0.5, None)


def test_execucao_morta_vira_interrompida_na_proxima(banco_app: Banco, dono: psycopg.Connection) -> None:
    from dataclasses import replace
    from datetime import UTC, datetime

    gravar, alvo = ProcessamentoPostgres(banco_app).registrar_execucao, uuid4()
    morta = ExecucaoAgente(
        uuid4(), "processar_solicitacao", alvo, "em_andamento", 0, None, None, datetime.now(UTC), None
    )
    nova, de_outra = replace(morta, id=uuid4()), replace(morta, id=uuid4(), alvo_id=uuid4())
    for execucao in (morta, de_outra, nova):
        gravar(execucao, None)
    status = dict(dono.execute("SELECT id, status FROM audit.execucao_agente").fetchall())
    assert status[morta.id] == "interrompida"
    assert status[nova.id] == status[de_outra.id] == "em_andamento"
