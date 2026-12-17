"""Cliente LLM falso, determinístico e sem rede, para testes unitários (CONTRIBUTING.md §3).

Respostas roteirizadas por **fila** (consumida na ordem das chamadas) ou por **função**
``f(chamada) -> resposta``. Cada item pode ser:

* ``str``: texto (em ``completar``/``transmitir``) ou JSON (em ``completar_estruturado``);
* ``BaseModel`` ou ``dict``: saída estruturada (validada contra o ``formato`` pedido);
* ``Exception``: a chamada falha com :class:`ErroLLM` (``tipo`` = nome da classe).

Tokens são simulados (~1 por 4 caracteres). O custo só é calculado com tabela de preços; sem ela
é ``None`` (desconhecido, como no cliente real para modelo fora da tabela), nunca um 0 inventado.
A latência não é medida (``latencia_ms=None``).
Como no cliente real, as mensagens e os textos são **mascarados** (``mascarar()``) antes de chegar
ao roteiro e a ``chamadas``; ``TrechoAcervo`` passa sem mascarar (e delimitado, nas mensagens).
Em ``embeddings``, o roteiro só é consumido por uma ``Exception`` (falha simulada); sem ela, os vetores
são derivados do texto. Todas as chamadas ficam em ``chamadas`` para asserção.

Exemplo::

    falso = ClienteFalso(["Olá!", MinhaSaida(campo=1)])
    falso.completar([Mensagem(papel="user", conteudo="oi")]).texto   # "Olá!"
    falso.chamadas[0].operacao                                         # "completar"
"""

from __future__ import annotations

import hashlib
import math
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ValidationError

from seplag_ia.ia.llm.precos import TabelaPrecos
from seplag_ia.ia.llm.registro import (
    LOGGER,
    Operacao,
    RegistradorExecucao,
    RegistroExecucao,
    separar_prompt_versao,
)
from seplag_ia.ia.llm.tipos import (
    ErroLLM,
    FluxoTexto,
    Mensagem,
    RespostaEmbeddings,
    RespostaEstruturada,
    RespostaTexto,
    TrechoAcervo,
    preparar_conteudo,
    preparar_texto,
)

DIMENSAO_EMBEDDING_FALSO = 8


TEMPERATURA_PADRAO = 1.0


def _checar_temperatura(temperatura: float | None) -> None:
    """Imita o ``gpt-5.6-luna``, que recusa (HTTP 400) temperatura diferente da padrão (#184).

    Levanta ``ValueError``, e não ``ErroLLM``, para o teste quebrar em vez de o código degradar.
    """
    if temperatura is not None and temperatura != TEMPERATURA_PADRAO:
        raise ValueError(f"temperatura={temperatura} não é aceita pelo gpt-5.6-luna; não passe temperatura")


@dataclass(frozen=True)
class ChamadaFalsa:
    """O que o código sob teste pediu ao cliente (para asserções)."""

    operacao: Operacao
    mensagens: tuple[Mensagem, ...] = ()
    textos: tuple[str, ...] = ()
    formato: type[BaseModel] | None = None
    prompt_versao: str | None = None
    modelo: str = "falso"


Roteiro = Callable[[ChamadaFalsa], Any] | Iterable[Any]


def _tokens(texto: str) -> int:
    return math.ceil(len(texto) / 4)


class ClienteFalso:
    """Implementa :class:`~seplag_ia.ia.llm.tipos.ClienteLLM` sem rede.

    Args:
        roteiro: fila (iterável) ou função com as respostas; veja o módulo.
        padrao: resposta usada quando a fila acaba; sem ela, a fila vazia lança ``AssertionError``.
        modelo: nome do modelo simulado nos registros.
        registrador: recebe os :class:`RegistroExecucao` (opcional).
        tabela_precos: se informada, o custo é calculado; senão é ``None`` (desconhecido).
    """

    def __init__(
        self,
        roteiro: Roteiro = (),
        *,
        padrao: Any | None = None,
        modelo: str = "falso",
        registrador: RegistradorExecucao | None = None,
        tabela_precos: TabelaPrecos | None = None,
    ) -> None:
        self._funcao = roteiro if callable(roteiro) else None
        self._fila: deque[Any] = deque([] if callable(roteiro) else roteiro)
        self._padrao = padrao
        self._modelo = modelo
        self._registrador = registrador
        self._precos = tabela_precos
        self.chamadas: list[ChamadaFalsa] = []

    # ------------------------------------------------------------------ API

    def completar(
        self,
        mensagens: Sequence[Mensagem],
        *,
        prompt_versao: str | None = None,
        modelo: str | None = None,
        temperatura: float | None = None,
        max_tokens_saida: int | None = None,
    ) -> RespostaTexto:
        _checar_temperatura(temperatura)
        chamada = self._anotar("completar", mensagens, prompt_versao, modelo)
        item = self._proximo(chamada)
        entrada = self._tokens_entrada(mensagens)
        self._falhar_se_erro(item, chamada, entrada)
        texto = item if isinstance(item, str) else str(item)
        registro = self._registrar(chamada, entrada, _tokens(texto))
        return RespostaTexto(texto=texto, registro=registro)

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
        _checar_temperatura(temperatura)
        chamada = self._anotar("completar_estruturado", mensagens, prompt_versao, modelo, formato=formato)
        item = self._proximo(chamada)
        entrada = self._tokens_entrada(mensagens)
        self._falhar_se_erro(item, chamada, entrada)
        try:
            if isinstance(item, formato):
                dados = item
            elif isinstance(item, str):
                dados = formato.model_validate_json(item)
            else:
                dados = formato.model_validate(item)
        except ValidationError:
            raise ErroLLM("SaidaInvalida", self._registrar(chamada, entrada, 0, "SaidaInvalida")) from None
        saida = _tokens(dados.model_dump_json())
        return RespostaEstruturada[T](dados=dados, registro=self._registrar(chamada, entrada, saida))

    def transmitir(
        self,
        mensagens: Sequence[Mensagem],
        *,
        prompt_versao: str | None = None,
        modelo: str | None = None,
        temperatura: float | None = None,
        max_tokens_saida: int | None = None,
    ) -> FluxoTexto:
        _checar_temperatura(temperatura)
        chamada = self._anotar("transmitir", mensagens, prompt_versao, modelo)
        entrada = self._tokens_entrada(mensagens)

        def produtor(fluxo: FluxoTexto) -> Iterator[str]:
            item = self._proximo(chamada)
            if isinstance(item, Exception):
                fluxo.registro = self._registrar(chamada, entrada, 0, type(item).__name__)
                raise ErroLLM(type(item).__name__, fluxo.registro)
            texto = item if isinstance(item, str) else str(item)
            pedacos = texto.split(" ")
            try:
                for i, pedaco in enumerate(pedacos):
                    yield pedaco if i == len(pedacos) - 1 else pedaco + " "
            except GeneratorExit:
                fluxo.registro = self._registrar(chamada, entrada, 0, "StreamInterrompido")
                raise
            fluxo.registro = self._registrar(chamada, entrada, _tokens(texto), primeiro_token_ms=0)

        return FluxoTexto(produtor)

    def embeddings(
        self, textos: Sequence[str | TrechoAcervo], *, modelo: str | None = None
    ) -> RespostaEmbeddings:
        """Vetores determinísticos derivados do SHA-256 do texto (dimensão 8, valores em [0, 1]).

        Lista vazia não chama nada e, como no cliente real, não vai ao registrador.
        """
        if not textos:
            registro = RegistroExecucao(
                operacao="embeddings",
                modelo=modelo or self._modelo,
                tokens_entrada=0,
                tokens_saida=0,
                custo_usd=0.0,
                latencia_ms=0,
            )
            return RespostaEmbeddings(vetores=[], registro=registro)
        textos = [preparar_texto(t) for t in textos]
        chamada = ChamadaFalsa("embeddings", textos=tuple(textos), modelo=modelo or self._modelo)
        self.chamadas.append(chamada)
        entrada = sum(_tokens(t) for t in textos)
        item = self._proximo_erro_embeddings(chamada)
        if isinstance(item, Exception):
            tipo = type(item).__name__
            raise ErroLLM(tipo, self._registrar(chamada, entrada, 0, tipo))
        vetores = [
            [b / 255 for b in hashlib.sha256(t.encode("utf-8")).digest()[:DIMENSAO_EMBEDDING_FALSO]]
            for t in textos
        ]
        return RespostaEmbeddings(vetores=vetores, registro=self._registrar(chamada, entrada, 0))

    # ------------------------------------------------------------------ internos

    def _anotar(
        self,
        operacao: Operacao,
        mensagens: Sequence[Mensagem],
        prompt_versao: str | None,
        modelo: str | None,
        formato: type[BaseModel] | None = None,
    ) -> ChamadaFalsa:
        separar_prompt_versao(prompt_versao)  # mesma validação do cliente real
        chamada = ChamadaFalsa(
            operacao,
            mensagens=tuple(Mensagem(papel=m.papel, conteudo=preparar_conteudo(m)) for m in mensagens),
            formato=formato,
            prompt_versao=prompt_versao,
            modelo=modelo or self._modelo,
        )
        self.chamadas.append(chamada)
        return chamada

    def _proximo(self, chamada: ChamadaFalsa) -> Any:
        if self._funcao is not None:
            return self._funcao(chamada)
        if self._fila:
            return self._fila.popleft()
        if self._padrao is not None:
            return self._padrao
        raise AssertionError(f"roteiro do ClienteFalso esgotado na chamada {len(self.chamadas)}")

    def _proximo_erro_embeddings(self, chamada: ChamadaFalsa) -> Any:
        """Embeddings só consomem do roteiro uma ``Exception`` (o resto é determinístico)."""
        if self._funcao is not None:
            item = self._funcao(chamada)
        elif self._fila and isinstance(self._fila[0], Exception):
            item = self._fila.popleft()
        else:
            return None
        return item if isinstance(item, Exception) else None

    def _falhar_se_erro(self, item: Any, chamada: ChamadaFalsa, entrada: int) -> None:
        if isinstance(item, Exception):
            tipo = type(item).__name__
            raise ErroLLM(tipo, self._registrar(chamada, entrada, 0, tipo))

    @staticmethod
    def _tokens_entrada(mensagens: Sequence[Mensagem]) -> int:
        return sum(_tokens(preparar_conteudo(m)) for m in mensagens)

    def _registrar(
        self,
        chamada: ChamadaFalsa,
        entrada: int,
        saida: int,
        erro_tipo: str | None = None,
        primeiro_token_ms: int | None = None,
    ) -> RegistroExecucao:
        nome, versao = separar_prompt_versao(chamada.prompt_versao)
        custo = self._precos.custo_usd(chamada.modelo, entrada, saida) if self._precos else None
        registro = RegistroExecucao(
            operacao=chamada.operacao,
            modelo=chamada.modelo,
            prompt_nome=nome,
            prompt_versao=versao,
            tokens_entrada=entrada,
            tokens_saida=saida,
            custo_usd=custo,
            tabela_precos_versao=self._precos.versao if self._precos and custo is not None else None,
            latencia_ms=None,
            primeiro_token_ms=primeiro_token_ms,
            sucesso=erro_tipo is None,
            erro_tipo=erro_tipo,
        )
        if self._registrador is not None:
            try:
                self._registrador.registrar(registro)
            except Exception as erro:
                # Como no cliente real: a auditoria falhar não derruba a chamada.
                LOGGER.warning(
                    "falha_registrar_execucao", extra={"dados": {"erro_tipo": type(erro).__name__}}
                )
        return registro
