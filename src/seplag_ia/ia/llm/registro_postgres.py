"""Persistência dos registros de chamadas ao LLM em ``audit.chamada_llm`` (#100; RF12, RNF-QUA-04).

Grava **só metadados**: o :class:`RegistroExecucao` não tem texto de prompt nem de resposta, e
``erro`` leva só o nome da classe. Custo desconhecido vira ``NULL``, nunca 0. O id da linha é o
``chamada_id`` da chamada, e ``execucao_id`` (opcional) liga a chamada à execução do agente ou do
Workflow em ``audit.execucao_agente``: a do registrador ou, sem ela, a do bloco ``na_execucao``.

**O banco nunca derruba a chamada ao LLM:** qualquer falha ao gravar (banco fora do ar, recusa
de CHECK) loga só o tipo do erro e entrega o registro ao registrador de reserva
(:class:`RegistradorLog`, por padrão), para o custo não se perder.

Se a linha da execução ainda não existe (``execucao_id`` sem linha em ``audit.execucao_agente``),
a chamada é gravada com ``execucao_id`` nulo e um aviso no log: o custo vale mais que o vínculo.
"""

from __future__ import annotations

import logging
import re
from uuid import UUID

import psycopg

from seplag_ia.core.banco import Banco
from seplag_ia.ia.llm.registro import RegistradorExecucao, RegistradorLog, RegistroExecucao, execucao_atual

LOGGER = logging.getLogger("seplag_ia.ia.llm")

_INSERIR = (
    "INSERT INTO audit.chamada_llm (id, execucao_id, operacao, modelo, prompt_versao, tokens_entrada,"
    " tokens_entrada_cache, tokens_saida, custo_usd, tabela_precos_versao, custo_conferido, latencia_ms,"
    " primeiro_token_ms, tentativas, status, erro, correlation_id)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
)
_ERRO = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]*$")  # CHECK de audit.chamada_llm.erro
_TIMEOUTS = frozenset({"PrazoEsgotado", "APITimeoutError", "TimeoutError", "Timeout", "ReadTimeout"})


def status_da_chamada(registro: RegistroExecucao) -> str:
    """``ok``, ``timeout`` (prazo ou timeout do SDK) ou ``erro``."""
    if registro.sucesso:
        return "ok"
    return "timeout" if registro.erro_tipo in _TIMEOUTS else "erro"


def codigo_erro(registro: RegistroExecucao) -> str | None:
    """Nome da classe do erro no formato do banco (``None`` em sucesso; senão ``ErroDesconhecido``)."""
    if registro.sucesso:
        return None
    tipo = registro.erro_tipo
    # Só nome de classe: texto livre (mensagem do SDK) pode ter dado pessoal e não é aproveitado.
    return tipo if tipo and _ERRO.fullmatch(tipo) and len(tipo) <= 60 else "ErroDesconhecido"


class RegistradorPostgres:
    """:class:`RegistradorExecucao` que grava em ``audit.chamada_llm``.

    Args:
        banco: transações curtas com o papel ``seplag_app`` (tem ``INSERT`` na tabela).
        execucao_id: execução do agente/Workflow a que as chamadas pertencem. ``None`` = a do
            bloco ``na_execucao`` em curso; fora dele, a chamada é avulsa.
        reserva: recebe o registro quando o banco falha (padrão: :class:`RegistradorLog`).
    """

    def __init__(
        self,
        banco: Banco,
        *,
        execucao_id: UUID | None = None,
        reserva: RegistradorExecucao | None = None,
    ) -> None:
        self._banco = banco
        self._execucao_id = execucao_id
        self._reserva = reserva or RegistradorLog()

    def para_execucao(self, execucao_id: UUID | None) -> RegistradorPostgres:
        """Mesmo banco e reserva, com as chamadas ligadas a ``execucao_id``."""
        return RegistradorPostgres(self._banco, execucao_id=execucao_id, reserva=self._reserva)

    def _valores(self, registro: RegistroExecucao, execucao_id: UUID | None) -> tuple[object, ...]:
        return (
            UUID(registro.chamada_id),
            execucao_id,
            registro.operacao,
            registro.modelo,
            registro.prompt_versao_completa,
            registro.tokens_entrada,
            registro.tokens_entrada_cache,
            registro.tokens_saida,
            registro.custo_usd,
            registro.tabela_precos_versao,
            registro.custo_conferido,
            registro.latencia_ms,
            registro.primeiro_token_ms,
            registro.tentativas,
            status_da_chamada(registro),
            codigo_erro(registro),
            registro.correlation_id,
        )

    def registrar(self, registro: RegistroExecucao) -> None:
        """Grava a linha; nunca levanta (falha vai para o log e para a reserva)."""
        em_curso = execucao_atual.get()
        if em_curso is not None:
            em_curso.registros.append(registro)
        execucao_id = self._execucao_id or (em_curso.id if em_curso is not None else None)
        try:
            try:
                self._inserir(registro, execucao_id)
            except psycopg.errors.ForeignKeyViolation:
                LOGGER.warning(
                    "chamada_llm_sem_execucao", extra={"dados": {"chamada_id": registro.chamada_id}}
                )
                self._inserir(registro, None)
        except Exception as falha:
            LOGGER.warning(
                "falha_registrar_chamada_llm_no_banco",
                extra={"dados": {"erro_tipo": type(falha).__name__, "chamada_id": registro.chamada_id}},
            )
            try:
                self._reserva.registrar(registro)
            except Exception as falha_reserva:  # nem a reserva derruba a chamada ao LLM
                LOGGER.warning(
                    "falha_registrador_reserva", extra={"dados": {"erro_tipo": type(falha_reserva).__name__}}
                )

    def _inserir(self, registro: RegistroExecucao, execucao_id: UUID | None) -> None:
        with self._banco.transacao() as conn:
            conn.execute(_INSERIR, self._valores(registro, execucao_id))


def registrador_padrao(banco: Banco | None) -> RegistradorExecucao:
    """``RegistradorPostgres`` com banco configurado; senão ``RegistradorLog`` (dev sem banco)."""
    return RegistradorPostgres(banco) if banco is not None else RegistradorLog()
