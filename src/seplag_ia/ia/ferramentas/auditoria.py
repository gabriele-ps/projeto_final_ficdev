"""Auditoria das ferramentas acionadas: uma linha de ``audit.chamada_ferramenta`` por chamada (#280; RF12).

Contrato (``docs/ia/ferramentas.md`` §2.8):

* **uma linha por chamada**, inclusive a que falhou, ligada à execução em curso
  (``audit.execucao_agente``, aberta por :func:`~seplag_ia.ia.llm.registro.na_execucao`);
* ``entrada`` e ``saida`` levam **só metadados**: códigos, ids, contagens, tamanhos e booleanos.
  Nunca texto do usuário, de anexo, de chunk ou de minuta. :class:`ChamadaFerramenta` recusa
  qualquer texto que não tenha cara de código ou id (``ValueError``), então um descuido no
  chamador vira teste falhando, e não dado pessoal na auditoria (LGPD);
* ``status``: ``ok``, ``erro`` ou ``timeout`` (CHECK da tabela); em erro, ``saida`` é
  ``{"erro": "<CODIGO>"}``;
* **a auditoria nunca derruba o atendimento**: como em ``audit.chamada_llm``, falha ao gravar vai
  só para o log (com o tipo do erro), e o chat ou o Workflow seguem.

O destino vem de um ``ContextVar`` (:func:`auditando_ferramentas`), como a execução em curso:
a busca do chat acontece dentro do motor de RAG, que não conhece o banco. Sem destino ou sem
execução em curso, nada é gravado.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol, runtime_checkable

from seplag_ia.ia.llm.registro import execucao_atual

LOGGER = logging.getLogger("seplag_ia.ia.ferramentas")

STATUS_FERRAMENTA = frozenset({"ok", "erro", "timeout"})  # CHECK de audit.chamada_ferramenta
CODIGOS_TIMEOUT = frozenset(
    {"TEMPO_ESGOTADO", "PrazoEsgotado", "APITimeoutError", "TimeoutError", "Timeout", "ReadTimeout"}
)
_FERRAMENTA = re.compile(r"^[a-z][a-z0-9_]{0,59}$")
# Códigos, ids (UUID, chunk, documento), tipos MIME e nomes de campo: nada com espaço ou acento.
_VALOR_SEGURO = re.compile(r"^[A-Za-z0-9_.:/+\-]{0,120}$")
_CODIGO = re.compile(r"^[A-Za-z_][A-Za-z0-9_.]{0,59}$")
MAX_ITENS_LISTA = 20


def _conferir_metadados(valor: Any, caminho: str) -> Any:
    """Devolve ``valor`` pronto para JSON, ou levanta se houver algo que não seja metadado."""
    if valor is None or isinstance(valor, bool | int | float):
        return valor
    if isinstance(valor, Enum):
        valor = valor.value
    if isinstance(valor, uuid.UUID):
        return str(valor)
    if isinstance(valor, str):
        if not _VALOR_SEGURO.fullmatch(valor):
            raise ValueError(f"{caminho}: só códigos e ids (texto livre nunca vai para a auditoria)")
        return valor
    if isinstance(valor, Mapping):
        saida = {}
        for chave, item in valor.items():
            if not isinstance(chave, str) or not _VALOR_SEGURO.fullmatch(chave):
                raise ValueError(f"{caminho}: nome de campo inválido")
            saida[chave] = _conferir_metadados(item, f"{caminho}.{chave}")
        return saida
    if isinstance(valor, list | tuple | set | frozenset):
        itens = sorted(valor, key=str) if isinstance(valor, set | frozenset) else list(valor)
        return [_conferir_metadados(i, f"{caminho}[]") for i in itens[:MAX_ITENS_LISTA]]
    raise ValueError(f"{caminho}: tipo {type(valor).__name__} não é metadado")


@dataclass(frozen=True)
class ChamadaFerramenta:
    """Uma linha de ``audit.chamada_ferramenta`` (só metadados).

    Raises:
        ValueError: nome, status, tentativa ou latência fora do CHECK, ou ``entrada``/``saida`` com
            algo que não seja metadado (texto livre, bytes, objeto).
    """

    execucao_id: uuid.UUID
    ferramenta: str
    status: str
    tentativa: int = 1
    latencia_ms: int | None = None
    entrada: Mapping[str, Any] | None = None
    saida: Mapping[str, Any] | None = None
    id: uuid.UUID = field(default_factory=uuid.uuid4)

    def __post_init__(self) -> None:
        if not _FERRAMENTA.fullmatch(self.ferramenta):
            raise ValueError(f"nome de ferramenta inválido: {self.ferramenta!r}")
        if self.status not in STATUS_FERRAMENTA:
            raise ValueError(f"status inválido: {self.status}")
        if self.tentativa < 1 or (self.latencia_ms is not None and self.latencia_ms < 0):
            raise ValueError("tentativa >= 1 e latência >= 0")
        object.__setattr__(self, "entrada", _conferir_metadados(self.entrada, "entrada"))
        object.__setattr__(self, "saida", _conferir_metadados(self.saida, "saida"))

    def metadados_log(self) -> dict[str, Any]:
        """A linha como dicionário, para o log JSON."""
        return {
            "id": str(self.id),
            "execucao_id": str(self.execucao_id),
            "ferramenta": self.ferramenta,
            "status": self.status,
            "tentativa": self.tentativa,
            "latencia_ms": self.latencia_ms,
            "entrada": self.entrada,
            "saida": self.saida,
        }


@runtime_checkable
class RegistradorFerramentas(Protocol):
    """Destino das chamadas de ferramenta. Nunca deve derrubar quem chamou."""

    def registrar(self, chamada: ChamadaFerramenta) -> None:
        """Grava ``chamada``."""
        ...


class RegistradorFerramentasMemoria:
    """Guarda as chamadas numa lista (testes)."""

    def __init__(self) -> None:
        self.chamadas: list[ChamadaFerramenta] = []

    def registrar(self, chamada: ChamadaFerramenta) -> None:
        self.chamadas.append(chamada)


class RegistradorFerramentasLog:
    """Emite um log JSON por chamada (``mensagem="chamada_ferramenta"``): o modo sem banco."""

    def __init__(self, logger: logging.Logger | None = None) -> None:
        self._logger = logger or LOGGER

    def registrar(self, chamada: ChamadaFerramenta) -> None:
        nivel = logging.INFO if chamada.status == "ok" else logging.WARNING
        self._logger.log(nivel, "chamada_ferramenta", extra={"dados": chamada.metadados_log()})


registrador_atual: ContextVar[RegistradorFerramentas | None] = ContextVar(
    "registrador_ferramentas", default=None
)


@contextmanager
def auditando_ferramentas(registrador: RegistradorFerramentas | None) -> Iterator[None]:
    """Manda para ``registrador`` as chamadas de ferramenta feitas dentro do bloco (nesta thread ou tarefa).

    Use junto com ``na_execucao``: é dela que vem o ``execucao_id`` de cada linha.
    """
    token = registrador_atual.set(registrador)
    try:
        yield
    finally:
        registrador_atual.reset(token)


def codigo_do_erro(erro: BaseException) -> str:
    """Código do erro, sem mensagem: ``codigo`` (erros tipados), ``tipo`` (``ErroLLM``) ou a classe."""
    codigo = getattr(erro, "codigo", None)
    if isinstance(codigo, Enum):
        codigo = codigo.value
    if not isinstance(codigo, str):
        codigo = getattr(erro, "tipo", None)
    if not isinstance(codigo, str) or not _CODIGO.fullmatch(codigo):
        codigo = type(erro).__name__
    return codigo if _CODIGO.fullmatch(codigo) else "ErroDesconhecido"


def status_do_erro(codigo: str) -> str:
    """``timeout`` para prazo esgotado; ``erro`` para o resto."""
    return "timeout" if codigo in CODIGOS_TIMEOUT else "erro"


def registrar_chamada(
    ferramenta: str,
    *,
    status: str,
    tentativa: int = 1,
    latencia_ms: int | None = None,
    entrada: Mapping[str, Any] | None = None,
    saida: Mapping[str, Any] | None = None,
) -> None:
    """Registra uma chamada no destino e na execução em curso. **Nunca levanta.**

    Sem destino (:func:`auditando_ferramentas`) ou sem execução (``na_execucao``), não faz nada.
    """
    registrador = registrador_atual.get()
    em_curso = execucao_atual.get()
    if registrador is None or em_curso is None:
        return
    try:
        chamada = ChamadaFerramenta(
            execucao_id=em_curso.id,
            ferramenta=ferramenta,
            status=status,
            tentativa=tentativa,
            latencia_ms=latencia_ms,
            entrada=entrada,
            saida=saida,
        )
        registrador.registrar(chamada)
    except Exception as falha:  # auditoria nunca derruba o atendimento
        LOGGER.warning(
            "falha_registrar_chamada_ferramenta",
            extra={"dados": {"ferramenta": ferramenta, "erro_tipo": type(falha).__name__}},
        )


def chamar_auditada[R](
    ferramenta: str,
    chamada: Callable[[], R],
    *,
    entrada: Mapping[str, Any] | None = None,
    resumir: Callable[[R], Mapping[str, Any]] | None = None,
    tentativa: int = 1,
    relogio: Callable[[], float] = time.monotonic,
) -> R:
    """Executa ``chamada`` e registra a linha (ok ou erro); a exceção da ferramenta sobe intacta.

    Args:
        ferramenta: nome do contrato (``buscar_acervo``, ``consultar_andamento``...).
        chamada: a ferramenta, já com os argumentos.
        entrada: metadados dos argumentos (nunca o texto).
        resumir: monta a ``saida`` (metadados) a partir do resultado.
        tentativa: número da tentativa (1 na primeira).
    """
    inicio = relogio()
    try:
        resultado = chamada()
    except Exception as erro:
        codigo = codigo_do_erro(erro)
        registrar_chamada(
            ferramenta,
            status=status_do_erro(codigo),
            tentativa=tentativa,
            latencia_ms=max(0, int((relogio() - inicio) * 1000)),
            entrada=entrada,
            saida={"erro": codigo},
        )
        raise
    try:
        saida = resumir(resultado) if resumir is not None else None
    except Exception as falha:  # resumo é auditoria: não derruba
        LOGGER.warning("falha_resumir_ferramenta", extra={"dados": {"erro_tipo": type(falha).__name__}})
        saida = None
    registrar_chamada(
        ferramenta,
        status="ok",
        tentativa=tentativa,
        latencia_ms=max(0, int((relogio() - inicio) * 1000)),
        entrada=entrada,
        saida=saida,
    )
    return resultado
