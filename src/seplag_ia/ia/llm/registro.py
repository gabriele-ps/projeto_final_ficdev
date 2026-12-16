"""Registro de execução do LLM (RF12, RNF-QUA-04) e registradores injetáveis.

O :class:`RegistroExecucao` guarda **só metadados**: nunca o texto do prompt nem da resposta
(podem conter dado pessoal). Os campos ``execucao_id``, ``modelo``, ``prompt_versao`` (``nome@semver``),
``tokens_entrada``, ``tokens_saida``, ``custo_usd`` e ``latencia_ms`` têm os mesmos nomes do ``Execucao``
do DicionarioResposta (``seplag_ia.dominio.contratos.Execucao``); veja :meth:`RegistroExecucao.como_execucao`.
Atenção: aqui ``prompt_versao`` é **só o semver** (o nome vai em ``prompt_nome``); no banco, no
contrato e no ``Execucao`` ele é ``nome@semver`` (:attr:`RegistroExecucao.prompt_versao_completa`).
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict, Field, model_validator

from seplag_ia.core.correlacao import correlation_id_atual

Operacao = Literal["completar", "completar_estruturado", "transmitir", "embeddings", "ocr", "transcricao"]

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

    chamada_id: str = Field(default_factory=lambda: str(uuid.uuid4()), description="id desta chamada ao LLM")
    operacao: Operacao
    modelo: str
    prompt_nome: str | None = None
    prompt_versao: str | None = Field(default=None, description="só o semver; nome em prompt_nome")
    tokens_entrada: int | None = Field(default=None, ge=0, description="None = desconhecido (sem usage)")
    tokens_saida: int | None = Field(default=None, ge=0, description="None = desconhecido (sem usage)")
    tokens_entrada_cache: int | None = Field(
        default=None, ge=0, description="Parte de tokens_entrada lida do cache (preço reduzido)"
    )
    custo_usd: float | None = Field(
        default=None, ge=0, description="None = desconhecido, nunca 0 por falta de dado"
    )
    tabela_precos_versao: str | None = Field(default=None, description="versão da tabela usada no custo")
    custo_conferido: bool = Field(
        default=False, description="True só se o preço foi conferido na tabela oficial"
    )
    latencia_ms: int | None = Field(default=None, ge=0, description="None = não medida (ex.: cliente falso)")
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

    def como_execucao(self, execucao_id: str) -> dict[str, Any]:
        """Campos do ``Execucao`` do DicionarioResposta (``seplag_ia.dominio.contratos.Execucao``).

        Args:
            execucao_id: id da execução do agente/Workflow (``audit.execucao_agente``); o
                ``chamada_id`` identifica só esta chamada ao LLM.

        Raises:
            ValueError: a chamada não usou prompt versionado (o contrato exige ``prompt_versao``).
        """
        return consolidar_execucao(execucao_id, [self])

    def metadados_log(self) -> dict[str, Any]:
        """Dicionário só com metadados, seguro para log JSON (sem ``nome@semver`` colado)."""
        return self.model_dump(exclude_none=True)


def consolidar_execucao(
    execucao_id: str,
    registros: Sequence[RegistroExecucao],
    *,
    prompt_versao: str | None = None,
    duracao_ms: int | None = None,
) -> dict[str, Any]:
    """Soma várias chamadas de uma mesma execução nos campos do ``Execucao`` do DicionarioResposta.

    Tokens e custo somam; se algum registro tiver valor desconhecido (``None``), o total também é
    ``None`` (nunca um número parcial). ``modelo`` junta os modelos distintos com ``+``.

    ``latencia_ms`` é a **duração da execução** (``duracao_ms``), medida por quem chama. Sem ela,
    vale a soma das latências das chamadas, que é um piso (as chamadas são sequenciais, mas a
    execução também gasta tempo fora do LLM); latência não medida (``None``) deixa o total ``None``.

    Args:
        execucao_id: id da execução do agente/Workflow.
        registros: chamadas ao LLM da execução (pelo menos uma).
        prompt_versao: ``nome@semver`` a informar; padrão: o único prompt dos registros.
        duracao_ms: duração da execução inteira, em ms (preferível à soma).

    Raises:
        ValueError: lista vazia, ou prompt ausente/ambíguo sem ``prompt_versao``.
    """
    if not registros:
        raise ValueError("consolidar_execucao exige ao menos um registro")
    if prompt_versao is None:
        prompts = {r.prompt_versao_completa for r in registros}
        if len(prompts) != 1 or None in prompts:
            raise ValueError("informe prompt_versao: registros sem prompt ou com prompts diferentes")
        prompt_versao = prompts.pop()

    def somar(valores: list[Any]) -> Any:
        return None if any(v is None for v in valores) else sum(valores)

    custo = somar([r.custo_usd for r in registros])
    return {
        "execucao_id": execucao_id,
        "modelo": "+".join(sorted({r.modelo for r in registros})),
        "prompt_versao": prompt_versao,
        "tokens_entrada": somar([r.tokens_entrada for r in registros]),
        "tokens_saida": somar([r.tokens_saida for r in registros]),
        "custo_usd": None if custo is None else round(custo, 8),
        "latencia_ms": duracao_ms if duracao_ms is not None else somar([r.latencia_ms for r in registros]),
    }


@dataclass(frozen=True)
class ExecucaoEmCurso:
    """Execução do agente ou do Workflow a que as chamadas ao LLM pertencem (#218).

    ``registros`` acumula as chamadas que o ``RegistradorPostgres`` recebeu, inclusive as que o
    resultado da IA não devolve (embedding da pergunta, OCR, transcrição, chamada com erro).
    """

    id: uuid.UUID
    registros: list[RegistroExecucao] = field(default_factory=list)

    def custo_usd(self, outros: Iterable[RegistroExecucao] = ()) -> float | None:
        """Custo de todas as chamadas, sem repetir; ``None`` se alguma tiver custo desconhecido."""
        custos = [r.custo_usd for r in {r.chamada_id: r for r in (*self.registros, *outros)}.values()]
        return None if any(c is None for c in custos) else round(sum(c or 0 for c in custos), 8)


execucao_atual: ContextVar[ExecucaoEmCurso | None] = ContextVar("execucao_llm", default=None)


@contextmanager
def na_execucao(execucao_id: uuid.UUID) -> Iterator[ExecucaoEmCurso]:
    """Liga a ``execucao_id`` as chamadas feitas dentro do bloco (nesta thread ou tarefa).

    O cliente LLM é compartilhado entre requisições, por isso o vínculo vai num ``ContextVar``,
    como o ``correlation_id``, e não no registrador.
    """
    em_curso = ExecucaoEmCurso(execucao_id)
    token = execucao_atual.set(em_curso)
    try:
        yield em_curso
    finally:
        execucao_atual.reset(token)


@contextmanager
def fora_da_execucao() -> Iterator[None]:
    """Deixa avulsas as chamadas feitas dentro do bloco, mesmo com uma execução em curso.

    Para custos que não são do atendimento, como a indexação do acervo na primeira busca.
    """
    token = execucao_atual.set(None)
    try:
        yield
    finally:
        execucao_atual.reset(token)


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
    def custo_total_usd(self) -> float | None:
        """Soma dos custos; ``None`` se algum custo for desconhecido (nunca um total parcial)."""
        if any(r.custo_usd is None for r in self.registros):
            return None
        return round(sum(r.custo_usd or 0.0 for r in self.registros), 8)

    @property
    def custos_desconhecidos(self) -> int:
        """Quantas chamadas têm custo desconhecido (``custo_usd=None``)."""
        return sum(r.custo_usd is None for r in self.registros)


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
