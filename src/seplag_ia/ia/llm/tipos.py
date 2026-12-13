"""Tipos e interface (protocolo) do cliente LLM.

O resto da IA (RAG, agente, extração, minutas) depende **só** deste módulo: em produção
recebe o :class:`~seplag_ia.ia.llm.openai_cliente.ClienteOpenAI`; nos testes, o
:class:`~seplag_ia.ia.llm.falso.ClienteFalso`.

Convenções:
    * ``prompt_versao`` é sempre ``nome@semver`` (devolvido por ``carregar_prompt(...).prompt_versao``).
    * Nenhuma estrutura de auditoria guarda o texto do prompt nem da resposta (podem ter PII).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

from seplag_ia.ia.llm.registro import RegistroExecucao


class Mensagem(BaseModel):
    """Uma mensagem da conversa enviada ao modelo."""

    model_config = ConfigDict(frozen=True)

    papel: Literal["system", "user", "assistant"]
    conteudo: str


class RespostaTexto(BaseModel):
    """Resposta de uma completação de texto."""

    model_config = ConfigDict(frozen=True)

    texto: str
    registro: RegistroExecucao


class RespostaEstruturada[T: BaseModel](BaseModel):
    """Resposta validada contra um modelo Pydantic."""

    model_config = ConfigDict(frozen=True, arbitrary_types_allowed=True)

    dados: T
    registro: RegistroExecucao


class RespostaEmbeddings(BaseModel):
    """Vetores na mesma ordem dos textos de entrada."""

    model_config = ConfigDict(frozen=True)

    vetores: list[list[float]]
    registro: RegistroExecucao


class ErroLLM(Exception):
    """Falha definitiva numa chamada ao LLM (já com as retentativas esgotadas).

    A mensagem contém só o *tipo* do erro, nunca conteúdo do prompt ou da resposta.
    Atributos:
        tipo: nome da classe do erro original (ex.: ``RateLimitError``, ``SaidaInvalida``).
        registro: :class:`RegistroExecucao` da chamada (``sucesso=False``).
    """

    def __init__(self, tipo: str, registro: RegistroExecucao | None = None) -> None:
        super().__init__(f"falha na chamada ao LLM: {tipo}")
        self.tipo = tipo
        self.registro = registro


class FluxoTexto:
    """Iterável de fragmentos de texto (streaming) com o registro disponível ao final.

    Uso::

        fluxo = cliente.transmitir(mensagens, prompt_versao="persona@0.1.0")
        for pedaco in fluxo:
            enviar_sse(pedaco)
        fluxo.registro  # RegistroExecucao (tokens, custo, primeiro_token_ms) após o último pedaço

    ``registro`` é ``None`` até o iterador terminar (ou ser fechado). Itere uma vez só.
    """

    def __init__(self, produtor: Callable[[FluxoTexto], Iterator[str]]) -> None:
        self._produtor = produtor
        self.registro: RegistroExecucao | None = None

    def __iter__(self) -> Iterator[str]:
        return self._produtor(self)


@runtime_checkable
class ClienteLLM(Protocol):
    """Operações de LLM usadas pela IA. Todas são síncronas e registram a execução.

    Parâmetros comuns:
        mensagens: conversa (``system``/``user``/``assistant``), já com PII mascarada pelo chamador.
        prompt_versao: ``nome@semver`` do prompt usado (vai para ``audit.chamada_llm``) ou ``None``.
        modelo: sobrescreve o modelo padrão (ex.: ``gpt-5.6-terra`` na minuta gerencial).

    Erros: :class:`ErroLLM` após esgotar retentativas (timeout, limite de taxa, 5xx) ou em
    erro definitivo (requisição inválida, saída fora do esquema). O registro com
    ``sucesso=False`` é gravado antes de lançar.
    """

    def completar(
        self,
        mensagens: Sequence[Mensagem],
        *,
        prompt_versao: str | None = None,
        modelo: str | None = None,
        temperatura: float | None = None,
        max_tokens_saida: int | None = None,
    ) -> RespostaTexto:
        """Completação de texto. Saída: :class:`RespostaTexto` (texto + registro)."""
        ...

    def completar_estruturado[T: BaseModel](
        self,
        mensagens: Sequence[Mensagem],
        formato: type[T],
        *,
        prompt_versao: str | None = None,
        modelo: str | None = None,
        temperatura: float | None = None,
        max_tokens_saida: int | None = None,
    ) -> RespostaEstruturada[T]:
        """Completação com saída validada em ``formato`` (modelo Pydantic).

        Erros: :class:`ErroLLM` (``tipo="SaidaInvalida"`` se o modelo recusar ou violar o esquema).
        """
        ...

    def transmitir(
        self,
        mensagens: Sequence[Mensagem],
        *,
        prompt_versao: str | None = None,
        modelo: str | None = None,
        temperatura: float | None = None,
        max_tokens_saida: int | None = None,
    ) -> FluxoTexto:
        """Streaming de texto. A retentativa só vale antes do primeiro pedaço."""
        ...

    def embeddings(self, textos: Sequence[str], *, modelo: str | None = None) -> RespostaEmbeddings:
        """Embeddings em lote; ``vetores[i]`` corresponde a ``textos[i]``. Lista vazia → sem chamada."""
        ...
