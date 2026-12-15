"""Testes do RegistradorPostgres (#100) sem banco: mapeamento das colunas, status, erro e reserva."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest

from seplag_ia.core.erros import ServicoIndisponivel
from seplag_ia.ia.llm import (
    RegistradorLog,
    RegistradorMemoria,
    RegistradorPostgres,
    RegistroExecucao,
    registrador_padrao,
)
from seplag_ia.ia.llm.registro_postgres import codigo_erro, status_da_chamada


class ConexaoFalsa:
    def __init__(self, banco: BancoFalso) -> None:
        self.banco = banco

    def execute(self, comando: str, valores: tuple[Any, ...]) -> None:
        if self.banco.falhas:
            raise self.banco.falhas.pop(0)
        self.banco.inseridos.append(dict(zip(_colunas(comando), valores, strict=True)))


def _colunas(comando: str) -> list[str]:
    return [c.strip() for c in comando.split("(")[1].split(")")[0].split(",")]


class BancoFalso:
    def __init__(self, *falhas: Exception) -> None:
        self.falhas = list(falhas)
        self.inseridos: list[dict[str, Any]] = []

    @contextmanager
    def transacao(self) -> Iterator[ConexaoFalsa]:
        yield ConexaoFalsa(self)


def registro(**campos: Any) -> RegistroExecucao:
    base: dict[str, Any] = {"operacao": "completar", "modelo": "gpt-5.6-luna", "correlation_id": "req-1"}
    return RegistroExecucao(**{**base, **campos})


def test_grava_so_metadados_coluna_a_coluna() -> None:
    banco, execucao = BancoFalso(), uuid4()
    r = registro(
        prompt_nome="rag_resposta", prompt_versao="0.1.0", tokens_entrada=120, tokens_saida=40,
        tokens_entrada_cache=20, custo_usd=0.00012, tabela_precos_versao="2026-12-13", custo_conferido=True,
        latencia_ms=850, primeiro_token_ms=300, tentativas=2,
    )  # fmt: skip
    RegistradorPostgres(banco, execucao_id=execucao).registrar(r)  # type: ignore[arg-type]
    (linha,) = banco.inseridos
    assert linha["id"] == UUID(r.chamada_id) and linha["execucao_id"] == execucao  # ids separados
    assert linha["prompt_versao"] == "rag_resposta@0.1.0"
    assert (linha["custo_usd"], linha["tabela_precos_versao"], linha["custo_conferido"]) == (
        0.00012, "2026-12-13", True,
    )  # fmt: skip
    assert (linha["status"], linha["erro"], linha["tentativas"]) == ("ok", None, 2)
    assert set(linha) == {
        "id", "execucao_id", "operacao", "modelo", "prompt_versao", "tokens_entrada", "tokens_entrada_cache",
        "tokens_saida", "custo_usd", "tabela_precos_versao", "custo_conferido", "latencia_ms",
        "primeiro_token_ms", "tentativas", "status", "erro", "correlation_id",
    }  # fmt: skip


def test_custo_desconhecido_vai_nulo_nunca_zero() -> None:
    banco = BancoFalso()
    RegistradorPostgres(banco).registrar(registro(custo_usd=None, tokens_entrada=None))  # type: ignore[arg-type]
    assert banco.inseridos[0]["custo_usd"] is None and banco.inseridos[0]["tokens_entrada"] is None
    assert banco.inseridos[0]["execucao_id"] is None  # chamada avulsa


@pytest.mark.parametrize(
    ("erro_tipo", "status", "codigo"),
    [
        ("RateLimitError", "erro", "RateLimitError"),
        ("PrazoEsgotado", "timeout", "PrazoEsgotado"),
        ("APITimeoutError", "timeout", "APITimeoutError"),
        ("Erro: chave da Fulana", "erro", "ErroDesconhecido"),  # texto livre nunca vai ao banco
        ("1Erro", "erro", "ErroDesconhecido"),
        (None, "erro", "ErroDesconhecido"),
    ],
)
def test_status_e_erro_no_formato_do_banco(erro_tipo: str | None, status: str, codigo: str) -> None:
    r = registro(sucesso=False, erro_tipo=erro_tipo)
    assert (status_da_chamada(r), codigo_erro(r)) == (status, codigo)


def test_banco_fora_do_ar_entrega_a_reserva_e_nao_levanta() -> None:
    reserva = RegistradorMemoria()
    banco = BancoFalso(ServicoIndisponivel("fora"))
    r = registro()
    RegistradorPostgres(banco, reserva=reserva).registrar(r)  # type: ignore[arg-type]
    assert reserva.registros == [r] and banco.inseridos == []


def test_reserva_padrao_e_o_log(caplog: pytest.LogCaptureFixture) -> None:
    banco = BancoFalso(RuntimeError("x"))
    with caplog.at_level("INFO", logger="seplag_ia.ia.llm"):
        RegistradorPostgres(banco).registrar(registro())  # type: ignore[arg-type]
    mensagens = [rec.getMessage() for rec in caplog.records]
    assert "falha_registrar_chamada_llm_no_banco" in mensagens and "chamada_llm" in mensagens


def test_nem_a_reserva_quebrada_derruba() -> None:
    class Quebrada:
        def registrar(self, registro: RegistroExecucao) -> None:
            raise RuntimeError("log fora")

    RegistradorPostgres(BancoFalso(RuntimeError("x")), reserva=Quebrada()).registrar(registro())  # type: ignore[arg-type]


def test_execucao_sem_linha_grava_a_chamada_sem_vinculo() -> None:
    banco = BancoFalso(psycopg.errors.ForeignKeyViolation("fk"))
    RegistradorPostgres(banco, execucao_id=uuid4()).registrar(registro())  # type: ignore[arg-type]
    assert len(banco.inseridos) == 1 and banco.inseridos[0]["execucao_id"] is None


def test_para_execucao_mantem_banco_e_reserva() -> None:
    banco, reserva, execucao = BancoFalso(), RegistradorMemoria(), uuid4()
    filho = RegistradorPostgres(banco, reserva=reserva).para_execucao(execucao)  # type: ignore[arg-type]
    filho.registrar(registro())
    assert banco.inseridos[0]["execucao_id"] == execucao


def test_registrador_padrao() -> None:
    assert isinstance(registrador_padrao(None), RegistradorLog)
    assert isinstance(registrador_padrao(BancoFalso()), RegistradorPostgres)  # type: ignore[arg-type]
