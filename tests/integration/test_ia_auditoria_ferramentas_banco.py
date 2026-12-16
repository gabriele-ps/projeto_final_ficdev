"""RegistradorFerramentasPostgres (#280) contra o Postgres: o banco aceita o que a IA registra.

Roda com o papel ``seplag_app`` num banco descartável (pulado sem ``DATABASE_URL``). Só dados fictícios.
"""

from __future__ import annotations

from uuid import uuid4

import psycopg
from test_processamento_workflow import ANEXO_JSON, CPF_FICTICIO, DESCRICAO, SEGREDO_ANEXO, Ambiente

from seplag_ia.core.banco import Banco
from seplag_ia.dominio.solicitacoes import EntradaSolicitacao
from seplag_ia.ia.extracao import Extrator
from seplag_ia.ia.ferramentas.auditoria import (
    ChamadaFerramenta,
    RegistradorFerramentasMemoria,
    auditando_ferramentas,
    chamar_auditada,
)
from seplag_ia.ia.ferramentas.auditoria_postgres import RegistradorFerramentasPostgres
from seplag_ia.ia.llm.registro import na_execucao
from seplag_ia.ia.workflow import CheckpointPostgres, ProcessarSolicitacao


def test_grava_ok_erro_e_timeout_ligados_a_execucao(banco_app: Banco, dono: psycopg.Connection) -> None:
    execucao = dono.execute(
        "INSERT INTO audit.execucao_agente (alvo) VALUES ('chat') RETURNING id"
    ).fetchone()[0]
    reserva = RegistradorFerramentasMemoria()
    registrador = RegistradorFerramentasPostgres(banco_app, reserva=reserva)
    for status, tentativa in (("ok", 1), ("erro", 1), ("timeout", 2)):
        registrador.registrar(
            ChamadaFerramenta(
                execucao, "extrair_arquivo", status, tentativa, 12,
                entrada={"etapa": "extrair", "rodada": 1, "anexo_id": uuid4()},
                saida={"partes": 1} if status == "ok" else {"erro": "FALHA_EXTERNA"},
            )
        )  # fmt: skip
    assert reserva.chamadas == []
    linhas = dono.execute(
        "SELECT ferramenta, status, tentativa, latencia_ms, entrada->>'etapa', saida"
        " FROM audit.chamada_ferramenta WHERE execucao_id = %s ORDER BY tentativa, status DESC",
        (execucao,),
    ).fetchall()
    assert linhas == [
        ("extrair_arquivo", "ok", 1, 12, "extrair", {"partes": 1}),
        ("extrair_arquivo", "erro", 1, 12, "extrair", {"erro": "FALHA_EXTERNA"}),
        ("extrair_arquivo", "timeout", 2, 12, "extrair", {"erro": "FALHA_EXTERNA"}),
    ]


def test_execucao_sem_linha_vai_para_a_reserva_sem_derrubar(banco_app: Banco) -> None:
    reserva = RegistradorFerramentasMemoria()
    with (
        na_execucao(uuid4()),
        auditando_ferramentas(RegistradorFerramentasPostgres(banco_app, reserva=reserva)),
    ):
        assert chamar_auditada("buscar_acervo", lambda: 3) == 3  # a FK recusa: o atendimento segue
    assert [c.ferramenta for c in reserva.chamadas] == ["buscar_acervo"]


def test_workflow_grava_as_ferramentas_da_execucao_sem_conteudo(
    banco_app: Banco, dono: psycopg.Connection
) -> None:
    amb = Ambiente(banco_app, dono)
    uid, _ = amb.cidadao()
    anexo = amb.solicitacoes.enviar_anexo(uid, "dados.json", ANEXO_JSON)
    entrada = EntradaSolicitacao("SEP07", DESCRICAO, campos={"matricula": "123456"}, anexo_ids=(anexo.id,))
    criada = amb.solicitacoes.criar(uid, entrada, uuid4().hex)  # pelo domínio: a API não dispara nada
    registro = amb.persistencia.obter_por_protocolo(criada.detalhe.resumo.protocolo)
    assert registro is not None
    workflow = ProcessarSolicitacao(
        amb.porta,
        Extrator(),
        checkpoint=CheckpointPostgres(banco_app, amb.cifrador),
        cliente=amb.llm,
        ferramentas=RegistradorFerramentasPostgres(banco_app),
    )
    assert workflow.executar(registro.id, motivo="criacao").status == "concluida"
    linhas = dono.execute(
        "SELECT c.ferramenta, c.status, c.tentativa, c.latencia_ms >= 0, row_to_json(c)::text"
        " FROM audit.chamada_ferramenta c JOIN audit.execucao_agente e ON e.id = c.execucao_id"
        " WHERE e.alvo = 'processar_solicitacao' AND e.alvo_id = %s ORDER BY c.criado_em",
        (registro.id,),
    ).fetchall()
    assert [linha[:4] for linha in linhas] == [
        ("extrair_arquivo", "ok", 1, True),
        ("buscar_acervo", "ok", 1, True),
        ("gerar_dicionario", "ok", 1, True),
        ("encaminhar_revisao", "ok", 1, True),
    ]
    for segredo in (CPF_FICTICIO, SEGREDO_ANEXO, DESCRICAO, "123456"):
        assert all(segredo not in linha[4] for linha in linhas)
