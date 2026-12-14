"""Checkpoint e trava do Workflow no Postgres (#57, revisão do PR #161) e auditoria aceita pelo banco.

Roda com o papel ``seplag_app`` num banco descartável (pulado sem ``DATABASE_URL``). Só dados fictícios.
"""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import psycopg
import pytest

from seplag_ia.core.banco import Banco
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.ia.workflow import CheckpointPostgres, ExecucaoAgente

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
import test_ia_workflow_processar as unit

S = unit.S


def _solicitacao(dono: psycopg.Connection) -> UUID:
    usuario = dono.execute(
        "INSERT INTO app.usuario (nome_exibicao) VALUES ('Fictício') RETURNING id"
    ).fetchone()
    return dono.execute(
        "INSERT INTO app.solicitacao (usuario_id, servico_codigo, descricao_cifrado)"
        " VALUES (%s, 'SEP07', %s) RETURNING id",
        (usuario[0], b"descricao-ficticia-cifrada"),
    ).fetchone()[0]


@pytest.fixture
def ck(banco_app: Banco) -> CheckpointPostgres:
    return CheckpointPostgres(banco_app, CifradorDeTeste())


def test_trava_so_para_uma_execucao_e_so_a_dona_libera(
    ck: CheckpointPostgres, dono: psycopg.Connection
) -> None:
    sid = _solicitacao(dono)
    primeira, segunda = uuid.uuid4(), uuid.uuid4()
    assert ck.pegar_trava(sid, primeira, 300)
    assert not ck.pegar_trava(sid, segunda, 300)
    ck.liberar_trava(sid, segunda)  # não é a dona: nada muda
    assert not ck.pegar_trava(sid, segunda, 300)
    ck.liberar_trava(sid, primeira)
    assert ck.pegar_trava(sid, segunda, 300)
    dono.execute(
        "UPDATE app.solicitacao SET processando_ate = now() - interval '1 second' WHERE id = %s", (sid,)
    )
    assert ck.pegar_trava(sid, primeira, 300)  # a anterior morreu: a trava venceu


def test_saida_cifrada_rodadas_e_limpeza(ck: CheckpointPostgres, dono: psycopg.Connection) -> None:
    sid, exec_id, anexo = _solicitacao(dono), uuid.uuid4(), str(uuid.uuid4())
    assert ck.ultima_rodada(sid) == 0
    saida = {"texto": "Matrícula 123456 do servidor fictício"}
    ck.gravar(sid, 1, "extrair", anexo, "a" * 64, "concluida", saida, None, exec_id)
    ck.gravar(sid, 1, "gerar_dicionario", "-", "b" * 64, "concluida", {"minuta": "x"}, None, exec_id)
    ck.gravar(sid, 1, "encaminhar", "-", "c" * 64, "erro", None, "PermissionError", exec_id)
    ck.gravar(
        sid, 1, "encaminhar", "-", "c" * 64, "concluida", {"destino": "aguardando_revisao"}, None, exec_id
    )

    bruto = dono.execute(
        "SELECT saida_cifrado FROM app.processamento_etapa WHERE solicitacao_id = %s AND etapa = 'extrair'",
        (sid,),
    ).fetchone()[0]
    assert b"123456" not in bytes(bruto)  # gravado cifrado
    lida = ck.ler(sid, 1, "extrair", anexo)
    assert lida is not None and lida.saida == saida and lida.status == "concluida"
    assert ck.ler(sid, 1, "encaminhar", "-").status == "concluida"  # ON CONFLICT atualizou
    assert ck.ultima_rodada(sid) == 1

    ck.apagar_saidas(sid, 1, manter=("extrair",))
    assert ck.ler(sid, 1, "gerar_dicionario", "-").saida is None
    achada = ck.procurar_concluida(sid, "extrair", anexo, "a" * 64)  # rodada nova acha a extração
    assert achada is not None and achada.saida == saida
    assert ck.procurar_concluida(sid, "extrair", anexo, "d" * 64) is None  # outro arquivo


def test_workflow_ponta_a_ponta_com_trava_checkpoint_e_auditoria(
    ck: CheckpointPostgres, dono: psycopg.Connection, banco_app: Banco
) -> None:
    sid = _solicitacao(dono)
    porta = unit.montar()
    porta.dados = unit.replace(porta.dados, solicitacao_id=sid)
    gravadas: list[ExecucaoAgente] = []

    def registrar(execucao: ExecucaoAgente) -> None:  # como a porta do Núcleo grava, coluna a coluna
        with banco_app.transacao() as conn:
            conn.execute(
                "INSERT INTO audit.execucao_agente"
                " (id, alvo, alvo_id, status, passos, custo_usd, erro, iniciado_em, concluido_em)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (execucao.id, execucao.alvo, execucao.alvo_id, execucao.status, execucao.passos,
                 execucao.custo_usd, execucao.erro, execucao.iniciado_em, execucao.concluido_em),
            )  # fmt: skip
        gravadas.append(execucao)

    porta.registrar_execucao = registrar  # type: ignore[method-assign]
    r1 = unit.wf(porta, checkpoint=ck, buscar_fontes=unit.falhar_busca).executar(sid)
    assert r1.status == "erro" and len(gravadas) == 1  # erro "gerar_dicionario.falha_externa" aceito

    porta.voltar_para_processamento()
    r2 = unit.wf(porta, checkpoint=ck).executar(sid, motivo="retentativa")
    assert r2.status == "concluida" and r2.rodada == 2 and len(gravadas) == 2
    linhas = dono.execute(
        "SELECT alvo, status, passos FROM audit.execucao_agente WHERE alvo_id = %s ORDER BY iniciado_em",
        (sid,),
    ).fetchall()
    assert [tuple(linha) for linha in linhas] == [
        ("processar_solicitacao", "erro", 2),
        ("processar_solicitacao", "concluida", 2),  # a extração foi reaproveitada
    ]
    livre = dono.execute("SELECT processando_ate FROM app.solicitacao WHERE id = %s", (sid,)).fetchone()[0]
    assert livre is None  # trava liberada
    assert datetime.now(UTC) >= gravadas[-1].concluido_em
