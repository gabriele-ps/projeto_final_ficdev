"""Registro de execução do LLM (RF12, RNF-QUA-04) e registradores injetáveis.

O :class:`RegistroExecucao` guarda **só metadados**: nunca o texto do prompt nem da resposta
(podem conter dado pessoal). Os campos ``execucao_id``, ``modelo``, ``prompt_versao`` (``nome@semver``),
``tokens_entrada``, ``tokens_saida``, ``custo_usd`` e ``latencia_ms`` têm os mesmos nomes do ``Execucao``
do DicionarioResposta; veja :meth:`RegistroExecucao.como_execucao`.
"""

from __future__ import annotations

import logging
import re
import uuid
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, model_validator

from seplag_ia.core.correlacao import correlation_id_atual

Operacao = Literal["completar", "completar_estruturado", "transmitir", "embeddings"]

_PROMPT_VERSAO = re.compile(r"(?P<nome>[a-z][a-z0-9_]*)@(?P<versao>\d+\.\d+\.\d+)")

LOGGER = logging.getLogger("seplag_ia.ia.llm")


def separar_prompt_versao(prompt_versao: str | None) -> tuple[str | None, str | None]:
    """Separa ``nome@semver`` em ``(nome, semver)``; ``None`` devolve ``(None, None)``.

    Raises:
        ValueError: formato diferente de ``nome@MAJOR.MINOR.PATCH``.
    """
    if prompt_versao is None:
        return None, None
    achado = _PROMPT_VERSAO.fullmatch(prompt_versao)
    if achado is None:
        raise ValueError("prompt_versao deve ter o formato nome@MAJOR.MINOR.PATCH")
    return achado["nome"], achado["versao"]


class RegistroExecucao(BaseModel):
    """Metadados de uma chamada ao LLM (uma linha de ``audit.chamada_llm``).

    Nunca contém conteúdo de prompt/resposta. ``erro_tipo`` é só o nome da classe do erro.
    ``custo_usd`` é ``None`` quando o modelo não consta na tabela de preços.
    """

    model_config = ConfigDict(frozen=True)

    execucao_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    operacao: Operacao
    modelo: str
    prompt_nome: str | None = None
    prompt_versao: str | None = Field(default=None, description="só o semver; nome em prompt_nome")
    tokens_entrada: int = Field(default=0, ge=0)
    tokens_saida: int = Field(default=0, ge=0)
    custo_usd: float | None = Field(default=None, ge=0)
    latencia_ms: int = Field(default=0, ge=0)
    primeiro_token_ms: int | None = Field(default=None, ge=0)
    tentativas: int = Field(default=1, ge=1)
    sucesso: bool = True
    erro_tipo: str | None = None
    correlation_id: str | None = Field(default_factory=correlation_id_atual.get)

    @model_validator(mode="after")
    def _coerencia(self) -> RegistroExecucao:
        if (self.prompt_nome is None) != (self.prompt_versao is None):
            raise ValueError("prompt_nome e prompt_versao andam juntos")
        if self.sucesso and self.erro_tipo is not None:
            raise ValueError("erro_tipo só com sucesso=False")
        return self

    @property
    def prompt_versao_completa(self) -> str | None:
        """``nome@semver`` (formato do contrato), ou ``None`` se não houve prompt versionado."""
        if self.prompt_nome is None:
            return None
        return f"{self.prompt_nome}@{self.prompt_versao}"

    def como_execucao(self) -> dict[str, Any]:
        """Campos do ``Execucao`` do DicionarioResposta (``dominio.contratos``).

        Raises:
            ValueError: a chamada não usou prompt versionado (o contrato exige ``prompt_versao``).
        """
        if self.prompt_nome is None:
            raise ValueError("chamada sem prompt versionado não preenche Execucao")
        return {
            "execucao_id": self.execucao_id,
            "modelo": self.modelo,
            "prompt_versao": self.prompt_versao_completa,
            "tokens_entrada": self.tokens_entrada,
            "tokens_saida": self.tokens_saida,
            "custo_usd": self.custo_usd,
            "latencia_ms": self.latencia_ms,
        }

    def metadados_log(self) -> dict[str, Any]:
        """Dicionário só com metadados, seguro para log JSON (sem ``nome@semver`` colado)."""
        return self.model_dump(exclude_none=True)


@runtime_checkable
class RegistradorExecucao(Protocol):
    """Destino dos registros. Falha do registrador nunca derruba a chamada ao LLM."""

    def registrar(self, registro: RegistroExecucao) -> None:
        """Grava ``registro``."""
        ...


class RegistradorMemoria:
    """Guarda os registros numa lista (testes e execuções curtas)."""

    def __init__(self) -> None:
        self.registros: list[RegistroExecucao] = []

    def registrar(self, registro: RegistroExecucao) -> None:
        self.registros.append(registro)

    @property
    def custo_total_usd(self) -> float:
        """Soma dos custos conhecidos (ignora ``None``)."""
        return round(sum(r.custo_usd or 0.0 for r in self.registros), 6)


class RegistradorLog:
    """Emite um log JSON por chamada (``mensagem="chamada_llm"``), só com metadados.

    O formatador do core mascara strings; ``prompt_nome`` e ``prompt_versao`` vão separados
    porque ``nome@1.2.3`` seria confundido com e-mail pelo mascaramento.
    """

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._logger = logger or LOGGER

    def registrar(self, registro: RegistroExecucao) -> None:
        nivel = logging.INFO if registro.sucesso else logging.WARNING
        self._logger.log(nivel, "chamada_llm", extra={"dados": registro.metadados_log()})


# TODO(#57): persistir em audit.chamada_llm quando as tabelas de auditoria existirem (PR #86 do Squad Dados).
