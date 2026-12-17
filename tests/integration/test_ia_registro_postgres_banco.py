"""RegistradorPostgres (#100) contra o Postgres: o que o cliente LLM registra o banco aceita.

Roda com o papel ``seplag_app`` num banco descartável (pulado sem ``DATABASE_URL``). Só dados fictícios.
"""

from __future__ import annotations

from typing import Any, get_args
from uuid import UUID, uuid4

import psycopg
import pytest

from seplag_ia.core.banco import Banco
from seplag_ia.ia.llm import ClienteFalso, Mensagem, RegistradorMemoria, RegistradorPostgres, RegistroExecucao
from seplag_ia.ia.llm.registro import Operacao

COLUNAS = "operacao, modelo, prompt_versao, custo_usd, status, erro, execucao_id, tentativas, correlation_id"


def _linha(dono: psycopg.Connection, chamada_id: str) -> tuple[Any, ...]:
    return dono.execute(
        f"SELECT {COLUNAS} FROM audit.chamada_llm WHERE id = %s", (UUID(chamada_id),)
    ).fetchone()


@pytest.mark.parametrize("operacao", get_args(Operacao))
def test_todas_as_operacoes_do_cliente_sao_aceitas(
    banco_app: Banco, dono: psycopg.Connection, operacao: str
) -> None:
    r = RegistroExecucao(operacao=operacao, modelo="modelo-ficticio", custo_usd=None)  # type: ignore[arg-type]
    reserva = RegistradorMemoria()
    RegistradorPostgres(banco_app, reserva=reserva).registrar(r)
    assert reserva.registros == []  # gravou no banco, sem precisar da reserva
    assert _linha(dono, r.chamada_id)[:5] == (operacao, "modelo-ficticio", None, None, "ok")


def test_erro_timeout_e_vinculo_com_a_execucao(banco_app: Banco, dono: psycopg.Connection) -> None:
    execucao = dono.execute(
        "INSERT INTO audit.execucao_agente (alvo) VALUES ('chat') RETURNING id"
    ).fetchone()[0]
    registrador = RegistradorPostgres(banco_app).para_execucao(execucao)
    erro = RegistroExecucao(
        operacao="completar", modelo="m", sucesso=False, erro_tipo="RateLimitError", tentativas=3,
        correlation_id="req-ficticia",
    )  # fmt: skip
    prazo = RegistroExecucao(operacao="transmitir", modelo="m", sucesso=False, erro_tipo="PrazoEsgotado")
    registrador.registrar(erro)
    registrador.registrar(prazo)
    assert _linha(dono, erro.chamada_id)[4:] == ("erro", "RateLimitError", execucao, 3, "req-ficticia")
    assert _linha(dono, prazo.chamada_id)[4:6] == ("timeout", "PrazoEsgotado")


def test_execucao_ainda_sem_linha_grava_sem_vinculo(banco_app: Banco, dono: psycopg.Connection) -> None:
    r = RegistroExecucao(operacao="embeddings", modelo="text-embedding-3-small", custo_usd=0.0000004)
    RegistradorPostgres(banco_app, execucao_id=uuid4()).registrar(r)
    linha = _linha(dono, r.chamada_id)
    assert linha[6] is None and float(linha[3]) == pytest.approx(0.0000004)


def test_cliente_falso_registra_no_banco_sem_conteudo(banco_app: Banco, dono: psycopg.Connection) -> None:
    cliente = ClienteFalso(["Resposta fictícia"], registrador=RegistradorPostgres(banco_app))
    resposta = cliente.completar(
        [Mensagem(papel="user", conteudo="Meu CPF é 999.444.777-70")],
        prompt_versao="persona_assistente@0.1.0",
    )
    linha = dono.execute(
        "SELECT * FROM audit.chamada_llm WHERE id = %s", (UUID(resposta.registro.chamada_id),)
    )
    gravado = linha.fetchone()
    assert gravado is not None
    texto = repr(gravado)
    assert "999.444.777-70" not in texto and "Resposta fictícia" not in texto  # só metadados


def test_banco_fora_do_ar_usa_a_reserva(url_repositorios: str) -> None:
    fora = Banco(psycopg.conninfo.make_conninfo(url_repositorios, port="1", connect_timeout="1"))
    reserva = RegistradorMemoria()
    r = RegistroExecucao(operacao="completar", modelo="m")
    RegistradorPostgres(fora, reserva=reserva).registrar(r)  # não levanta
    assert reserva.registros == [r]
