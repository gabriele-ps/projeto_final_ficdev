"""Tipos e interface (protocolo) do cliente LLM.

O resto da IA (RAG, agente, extração, minutas) depende **só** deste módulo: em produção
recebe o :class:`~seplag_ia.ia.llm.openai_cliente.ClienteOpenAI`; nos testes, o
:class:`~seplag_ia.ia.llm.falso.ClienteFalso`.

Convenções:
    * ``prompt_versao`` é sempre ``nome@semver`` (devolvido por ``carregar_prompt(...).prompt_versao``).
    * Nenhuma estrutura de auditoria guarda o texto do prompt nem da resposta (podem ter PII).
    * **Mascaramento no cliente (RNF-LGPD-03):** todo texto ``str`` das mensagens e dos embeddings
      passa por ``core.privacidade.mascarar()`` dentro do ``ClienteLLM``, antes de sair. A única
      exceção explícita é :class:`TrechoAcervo` (acervo público institucional, onde telefones e
      e-mails oficiais precisam continuar visíveis), que entra delimitado e sem mascarar.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from typing import Literal, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict

from seplag_ia.core.privacidade import mascarar
from seplag_ia.ia.delimitador import delimitar_nao_confiavel
from seplag_ia.ia.llm.registro import RegistroExecucao


class TrechoAcervo(BaseModel):
    """Trecho do **acervo público institucional** (opt-out explícito do mascaramento).

    Só use para texto que veio do acervo curado da SEPLAG-MT (``rag.chunk``), nunca para anexo
    ou mensagem de usuário. Nas mensagens, entra delimitado por :func:`delimitar_nao_confiavel`
    (continua sendo conteúdo não confiável); nos embeddings, entra como texto puro.
    """

    model_config = ConfigDict(frozen=True)

    texto: str
    fonte: str = "acervo"


Parte = str | TrechoAcervo


class Mensagem(BaseModel):
    """Uma mensagem da conversa enviada ao modelo.

    ``conteudo`` é texto ou uma sequência de partes (``str`` e :class:`TrechoAcervo`), unidas por
    linha em branco no envio. Partes ``str`` são mascaradas pelo cliente; ``TrechoAcervo``, não.
    """

    model_config = ConfigDict(frozen=True)

    papel: Literal["system", "user", "assistant"]
    conteudo: str | tuple[Parte, ...]


def preparar_texto(parte: Parte) -> str:
    """Texto de embedding pronto para envio: ``str`` mascarada; ``TrechoAcervo`` sem mudança."""
    return parte.texto if isinstance(parte, TrechoAcervo) else mascarar(parte)


def preparar_conteudo(mensagem: Mensagem) -> str:
    """Conteúdo da mensagem pronto para envio ao LLM (mascarado; acervo delimitado e sem mascarar)."""
    partes = (mensagem.conteudo,) if isinstance(mensagem.conteudo, str) else mensagem.conteudo
    return "\n\n".join(
        delimitar_nao_confiavel(p.texto, p.fonte) if isinstance(p, TrechoAcervo) else mascarar(p)
        for p in partes
    )


class RespostaTexto(BaseModel):
    """Resposta de uma completação de texto."""

    model_config = ConfigDict(frozen=True)

    texto: str
    registro: RegistroExecucao
    truncada: bool = False  # True: o modelo parou pelo teto de tokens (finish_reason="length")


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

    ``registro`` é ``None`` até o iterador terminar (ou ser fechado). ``truncada`` fica ``True``
    se o modelo parou pelo teto de tokens (``finish_reason="length"``).

    Itere **uma vez só**: a segunda iteração lança ``RuntimeError`` (repetiria a chamada paga e
    sobrescreveria o ``registro``).
    """

    def __init__(self, produtor: Callable[[FluxoTexto], Iterator[str]]) -> None:
        self._produtor = produtor
        self._iniciado = False
        self.registro: RegistroExecucao | None = None
        self.truncada = False

    def __iter__(self) -> Iterator[str]:
        if self._iniciado:
            raise RuntimeError("FluxoTexto só pode ser iterado uma vez")
        self._iniciado = True
        return self._produtor(self)


@runtime_checkable
class ClienteLLM(Protocol):
    """Operações de LLM usadas pela IA. Todas são síncronas e registram a execução.

    Parâmetros comuns:
        mensagens: conversa (``system``/``user``/``assistant``); o cliente mascara PII antes do envio.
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

    def embeddings(self, textos: Sequence[Parte], *, modelo: str | None = None) -> RespostaEmbeddings:
        """Embeddings em lote; ``vetores[i]`` corresponde a ``textos[i]``. Lista vazia → sem chamada.

        ``str`` é mascarada antes do envio; :class:`TrechoAcervo` vai sem mascarar.
        """
        ...
