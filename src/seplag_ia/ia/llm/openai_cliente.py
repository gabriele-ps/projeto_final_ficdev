"""Cliente LLM real, sobre o SDK ``openai`` (Chat Completions + Embeddings).

Responsabilidades: mascaramento de PII antes do envio (RNF-LGPD-03; ``TrechoAcervo`` é o opt-out),
timeout por tentativa e **prazo total** por chamada (``prazo_total_s``, inclusive no streaming),
retentativa limitada com backoff exponencial e jitter (RF12; respeita ``Retry-After`` e não
retenta cota esgotada), medição de
latência e de tempo até o primeiro token, leitura de ``usage``, custo por tabela de preços e
registro de metadados via :class:`RegistradorExecucao`. A chave vem de :class:`ConfiguracaoLLM`.

Segurança: erros do SDK são convertidos em :class:`ErroLLM` com **só o nome da classe**
(``raise ... from None``); a mensagem original pode conter trecho do prompt.

``erro_tipo`` → ``audit.chamada_llm.status`` (``registro_postgres.status_da_chamada``, #100):

* sucesso (``erro_tipo=None``) → ``ok``;
* ``PrazoEsgotado`` (prazo total) e ``APITimeoutError`` (timeout do SDK) → ``timeout``;
* qualquer outro nome de classe → ``erro``: ``RateLimitError`` (429 depois das tentativas),
  ``CotaEsgotada`` (429 ``insufficient_quota``, sem retentativa), ``APIConnectionError``,
  ``InternalServerError``, ``BadRequestError``, ``SaidaInvalida`` e ``StreamInterrompido``.
"""

from __future__ import annotations

import logging
import random
import time
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import openai
from pydantic import BaseModel, ValidationError

from seplag_ia.ia.llm.config import ConfiguracaoLLM
from seplag_ia.ia.llm.precos import TABELA_PADRAO, TabelaPrecos
from seplag_ia.ia.llm.registro import (
    LOGGER,
    Operacao,
    RegistradorExecucao,
    RegistradorLog,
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

BACKOFF_BASE_S = 0.5
BACKOFF_MAX_S = 8.0
JITTER = 0.25  # até +25% na espera, para clientes em paralelo não retentarem juntos
RETRY_AFTER_MAX_S = 30.0  # Retry-After maior que isso é tratado como este teto (o prazo total ainda vale)

Tokens = tuple[int, int, int] | None  # (entrada, saída, entrada em cache); None = desconhecido


def _primeira_mensagem(resposta: Any) -> Any:
    """Primeira mensagem da resposta; sem ``choices`` é saída inválida (não ``IndexError``)."""
    escolhas = getattr(resposta, "choices", None)
    if not escolhas:
        raise SaidaInvalida(resposta)
    return escolhas[0].message


def _fechar(fluxo_sdk: Any) -> None:
    """Fecha o stream do SDK (se houver), ignorando falhas de fechamento."""
    fechar = getattr(fluxo_sdk, "close", None)
    if callable(fechar):
        try:
            fechar()
        except Exception as erro:
            LOGGER.warning("falha_fechar_stream", extra={"dados": {"erro_tipo": type(erro).__name__}})


_ERROS_DE_SAIDA = (openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError)
_TRANSITORIOS = (openai.APIConnectionError, openai.RateLimitError, openai.InternalServerError)


def _cota_esgotada(erro: Exception) -> bool:
    """429 por falta de crédito (``insufficient_quota``): não passa esperando, então não se retenta."""
    return isinstance(erro, openai.RateLimitError) and getattr(erro, "code", None) == "insufficient_quota"


def _transitorio(erro: Exception) -> bool:
    # APITimeoutError herda de APIConnectionError.
    return isinstance(erro, _TRANSITORIOS) and not _cota_esgotada(erro)


def _retry_after_s(erro: Exception) -> float | None:
    """Segundos pedidos pelo servidor (``retry-after-ms`` ou ``retry-after`` em segundos), se válidos."""
    resposta = getattr(erro, "response", None)
    cabecalhos = getattr(resposta, "headers", None)
    if cabecalhos is None:
        return None
    for nome, escala in (("retry-after-ms", 1000.0), ("retry-after", 1.0)):
        bruto = cabecalhos.get(nome)
        if bruto is None:
            continue
        try:
            valor = float(bruto) / escala
        except (TypeError, ValueError):
            continue  # data HTTP ou lixo: fica o backoff normal
        if valor >= 0 and valor == valor:  # descarta negativo e NaN
            return min(valor, RETRY_AFTER_MAX_S)
    return None


def _nome_do_erro(erro: Exception) -> str:
    """Só o nome da classe; esquema violado (Pydantic/SDK) é normalizado para ``SaidaInvalida``.

    429 por cota esgotada vira ``CotaEsgotada`` (não é limite de taxa: esperar não resolve).
    """
    if isinstance(erro, (SaidaInvalida, ValidationError, *_ERROS_DE_SAIDA)):
        return "SaidaInvalida"
    if _cota_esgotada(erro):
        return "CotaEsgotada"
    return type(erro).__name__


def _uso_do_erro(erro: Exception) -> Any:
    """``usage`` gasto numa chamada que falhou: ``SaidaInvalida.resposta`` ou ``completion`` do SDK
    (``LengthFinishReasonError``/``ContentFilterFinishReasonError``)."""
    for atributo in ("resposta", "completion"):
        uso = getattr(getattr(erro, atributo, None), "usage", None)
        if uso is not None:
            return uso
    return None


def _ms(inicio: float, fim: float) -> int:
    return max(0, round((fim - inicio) * 1000))


class ClienteOpenAI:
    """Implementação de :class:`~seplag_ia.ia.llm.tipos.ClienteLLM` para a OpenAI.

    Args:
        configuracao: modelos, timeout, tentativas e chave (``api_key`` obrigatória se
            ``cliente_sdk`` não for informado).
        registrador: destino dos registros (padrão: log JSON).
        tabela_precos: tabela de custo (padrão: :data:`TABELA_PADRAO`, conferida em 13/12/2026).
        cliente_sdk: instância de ``openai.OpenAI`` (injetável em testes).
        dormir / relogio: injetáveis para testar backoff e latência sem esperar.
        aleatorio: fonte de ``[0, 1)`` para o jitter do backoff (injetável; ``lambda: 0.0`` tira o jitter).

    Raises:
        ValueError: sem ``api_key`` e sem ``cliente_sdk``.
    """

    def __init__(
        self,
        configuracao: ConfiguracaoLLM,
        *,
        registrador: RegistradorExecucao | None = None,
        tabela_precos: TabelaPrecos | None = None,
        cliente_sdk: Any | None = None,
        dormir: Callable[[float], None] = time.sleep,
        relogio: Callable[[], float] = time.perf_counter,
        aleatorio: Callable[[], float] = random.random,  # jitter do backoff, não é criptografia
    ) -> None:
        self._cfg = configuracao
        self._registrador = registrador or RegistradorLog()
        self._precos = tabela_precos or TABELA_PADRAO
        self._dormir = dormir
        self._relogio = relogio
        self._aleatorio = aleatorio
        if cliente_sdk is None:
            if configuracao.api_key is None:
                raise ValueError("OPENAI_API_KEY não configurada")
            # max_retries=0: a retentativa é nossa (contada e registrada, RF12).
            cliente_sdk = openai.OpenAI(
                api_key=configuracao.api_key.get_secret_value(),
                timeout=configuracao.timeout_s,
                max_retries=0,
            )
        self._sdk = cliente_sdk

    # ------------------------------------------------------------------ API pública

    def completar(
        self,
        mensagens: Sequence[Mensagem],
        *,
        prompt_versao: str | None = None,
        modelo: str | None = None,
        temperatura: float | None = None,
        max_tokens_saida: int | None = None,
    ) -> RespostaTexto:
        separar_prompt_versao(prompt_versao)  # formato inválido = erro de programação, antes de gastar tokens
        modelo = modelo or self._cfg.modelo
        parametros = self._parametros_chat(mensagens, modelo, temperatura, max_tokens_saida)

        def chamada(timeout: float) -> Any:
            resposta = self._sdk.chat.completions.create(**parametros, timeout=timeout)
            mensagem = _primeira_mensagem(resposta)
            if getattr(mensagem, "refusal", None) or not getattr(mensagem, "content", None):
                raise SaidaInvalida(resposta)
            return resposta

        resposta, registro = self._chamar("completar", modelo, prompt_versao, chamada)
        truncada = getattr(resposta.choices[0], "finish_reason", None) == "length"
        if truncada:
            LOGGER.warning("resposta_truncada", extra={"dados": {"chamada_id": registro.chamada_id}})
        return RespostaTexto(texto=resposta.choices[0].message.content, registro=registro, truncada=truncada)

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
        separar_prompt_versao(prompt_versao)  # formato inválido = erro de programação, antes de gastar tokens
        modelo = modelo or self._cfg.modelo
        parametros = self._parametros_chat(mensagens, modelo, temperatura, max_tokens_saida)

        def chamada(timeout: float) -> Any:
            resposta = self._sdk.chat.completions.parse(
                response_format=formato, **parametros, timeout=timeout
            )
            mensagem = _primeira_mensagem(resposta)
            if getattr(mensagem, "refusal", None) or not isinstance(mensagem.parsed, formato):
                raise SaidaInvalida(resposta)
            return resposta

        resposta, registro = self._chamar("completar_estruturado", modelo, prompt_versao, chamada)
        return RespostaEstruturada[T](dados=resposta.choices[0].message.parsed, registro=registro)

    def transmitir(
        self,
        mensagens: Sequence[Mensagem],
        *,
        prompt_versao: str | None = None,
        modelo: str | None = None,
        temperatura: float | None = None,
        max_tokens_saida: int | None = None,
    ) -> FluxoTexto:
        separar_prompt_versao(prompt_versao)  # formato inválido = erro de programação, antes de gastar tokens
        modelo = modelo or self._cfg.modelo
        parametros = self._parametros_chat(mensagens, modelo, temperatura, max_tokens_saida)
        parametros["stream"] = True
        parametros["stream_options"] = {"include_usage": True}

        def produtor(fluxo: FluxoTexto) -> Iterator[str]:
            inicio = self._relogio()
            limite = inicio + self._cfg.prazo_total_s
            primeiro_token: int | None = None
            tokens: Tokens = None  # desconhecido até o chunk final de usage
            tentativas = 1
            erro_tipo: str | None = None
            fluxo_sdk: Any = None
            try:
                fluxo_sdk, tentativas = self._com_retentativas(
                    lambda timeout: self._sdk.chat.completions.create(**parametros, timeout=timeout), limite
                )
                for pedaco in fluxo_sdk:
                    if self._relogio() > limite:
                        # Teto do stream: cada leitura também tem timeout, então o pior caso é
                        # prazo_total_s + timeout_s. O ``finally`` fecha a conexão.
                        erro_tipo = "PrazoEsgotado"
                        break
                    if getattr(pedaco, "usage", None) is not None:
                        tokens = self._tokens(pedaco.usage)
                    if not pedaco.choices:
                        continue
                    if getattr(pedaco.choices[0], "finish_reason", None) == "length":
                        fluxo.truncada = True
                    texto = pedaco.choices[0].delta.content
                    if texto:
                        if primeiro_token is None:
                            primeiro_token = _ms(inicio, self._relogio())
                        yield texto
            except GeneratorExit:
                erro_tipo = "StreamInterrompido"
                raise
            except _FalhaTentativas as falha:
                erro_tipo, tentativas = falha.tipo, falha.tentativas
            except Exception as erro:
                erro_tipo = _nome_do_erro(erro)
            finally:
                _fechar(fluxo_sdk)  # libera a conexão mesmo se o consumidor parar no meio
                fluxo.registro = self._finalizar(
                    "transmitir", modelo, prompt_versao, inicio, tokens, tentativas, erro_tipo, primeiro_token
                )
            if erro_tipo is not None:
                raise ErroLLM(erro_tipo, fluxo.registro)

        return FluxoTexto(produtor)

    def embeddings(
        self, textos: Sequence[str | TrechoAcervo], *, modelo: str | None = None
    ) -> RespostaEmbeddings:
        modelo = modelo or self._cfg.modelo_embedding
        if not textos:
            # Nada foi chamado: o registro volta para quem pediu, mas não vai à auditoria
            # (seria uma linha fantasma em audit.chamada_llm).
            registro = RegistroExecucao(
                operacao="embeddings",
                modelo=modelo,
                tokens_entrada=0,
                tokens_saida=0,
                custo_usd=0.0,
                latencia_ms=0,
            )
            return RespostaEmbeddings(vetores=[], registro=registro)

        lote = self._cfg.tamanho_lote_embeddings
        preparados = [preparar_texto(t) for t in textos]  # mascara PII; acervo público passa intacto
        lotes = [preparados[i : i + lote] for i in range(0, len(preparados), lote)]
        vetores: list[list[float]] = []
        inicio = self._relogio()
        limite = inicio + self._cfg.prazo_total_s
        tokens_entrada: int | None = 0
        tentativas_total = 0
        erro_tipo: str | None = None
        try:
            for parte in lotes:
                resposta, tentativas = self._com_retentativas(
                    lambda timeout, parte=parte: self._sdk.embeddings.create(
                        model=modelo, input=parte, timeout=timeout
                    ),
                    limite,
                )
                tentativas_total += tentativas
                dados = sorted(resposta.data, key=lambda item: item.index)
                vetores.extend([list(item.embedding) for item in dados])
                uso = self._tokens(getattr(resposta, "usage", None))
                tokens_entrada = None if uso is None or tokens_entrada is None else tokens_entrada + uso[0]
        except _FalhaTentativas as falha:
            erro_tipo = falha.tipo
            tentativas_total += falha.tentativas
        except Exception as erro:
            erro_tipo = _nome_do_erro(erro)
        registro = self._finalizar(
            "embeddings",
            modelo,
            None,
            inicio,
            None if erro_tipo is not None or tokens_entrada is None else (tokens_entrada, 0, 0),
            max(tentativas_total, 1),
            erro_tipo,
            None,
        )
        if erro_tipo is not None:
            raise ErroLLM(erro_tipo, registro) from None
        return RespostaEmbeddings(vetores=vetores, registro=registro)

    # ------------------------------------------------------------------ internos

    def _parametros_chat(
        self, mensagens: Sequence[Mensagem], modelo: str, temperatura: float | None, max_tokens: int | None
    ) -> dict[str, Any]:
        """Parâmetros do Chat Completions; sem ``max_tokens``, vale ``LLM_MAX_TOKENS_SAIDA`` (se houver)."""
        if max_tokens is None:
            max_tokens = self._cfg.max_tokens_saida
        parametros: dict[str, Any] = {
            "model": modelo,
            "messages": [{"role": m.papel, "content": preparar_conteudo(m)} for m in mensagens],
        }
        if temperatura is not None:
            parametros["temperature"] = temperatura
        if max_tokens is not None:
            parametros["max_completion_tokens"] = max_tokens
        return parametros

    @staticmethod
    def _tokens(uso: Any) -> Tokens:
        """``(entrada, saída, entrada em cache)`` do ``usage``, ou ``None`` se não veio (desconhecido).

        A entrada em cache (``prompt_tokens_details.cached_tokens``) é um subconjunto da entrada.
        """
        if uso is None:
            return None
        entrada = getattr(uso, "prompt_tokens", None)
        if entrada is None:
            entrada = getattr(uso, "input_tokens", None)
        saida = getattr(uso, "completion_tokens", None)
        if saida is None:
            saida = getattr(uso, "output_tokens", None)
        if entrada is None and saida is None:
            return None
        detalhes = getattr(uso, "prompt_tokens_details", None) or getattr(uso, "input_tokens_details", None)
        cache = getattr(detalhes, "cached_tokens", None) if detalhes is not None else None
        return int(entrada or 0), int(saida or 0), int(cache or 0)

    def _com_retentativas[R](self, chamada: Callable[[float], R], limite: float) -> tuple[R, int]:
        """Executa ``chamada(timeout)`` com backoff em falhas transitórias, sem passar de ``limite``.

        ``limite`` é o instante (no ``relogio``) em que a chamada inteira precisa ter terminado.
        Cada tentativa recebe ``timeout = min(timeout_s, tempo restante)``; não há nova tentativa
        (nem espera) que estoure o limite.

        Returns: ``(resultado, tentativas_usadas)``.
        Raises: :class:`_FalhaTentativas` com o tipo do erro (``PrazoEsgotado`` se o limite acabou)
            e a contagem de tentativas.
        """
        tentativa = 0
        while True:
            restante = limite - self._relogio()
            if restante <= 0:
                raise _FalhaTentativas("PrazoEsgotado", max(tentativa, 1))
            tentativa += 1
            try:
                return chamada(min(self._cfg.timeout_s, restante)), tentativa
            except Exception as erro:
                if _transitorio(erro) and tentativa <= self._cfg.tentativas_extras:
                    espera = self._espera(tentativa, erro)
                    if self._relogio() + espera >= limite:
                        raise _FalhaTentativas("PrazoEsgotado", tentativa) from None
                    LOGGER.log(
                        logging.INFO,
                        "retentativa_llm",
                        extra={"dados": {"tentativa": tentativa, "erro_tipo": type(erro).__name__}},
                    )
                    self._dormir(espera)
                    continue
                uso = self._tokens(_uso_do_erro(erro))
                raise _FalhaTentativas(_nome_do_erro(erro), tentativa, uso) from None

    def _espera(self, tentativa: int, erro: Exception) -> float:
        """Backoff exponencial com até ``JITTER`` a mais, limitado a ``BACKOFF_MAX_S``.

        Se o servidor mandou ``Retry-After`` maior, ele vale (o prazo total continua valendo:
        espera que estoura o prazo vira ``PrazoEsgotado`` sem dormir).
        """
        base = BACKOFF_BASE_S * 2 ** (tentativa - 1)
        espera = min(base * (1 + JITTER * self._aleatorio()), BACKOFF_MAX_S)
        pedido = _retry_after_s(erro)
        return espera if pedido is None else max(espera, pedido)

    def _chamar(
        self, operacao: Operacao, modelo: str, prompt_versao: str | None, chamada: Callable[[float], Any]
    ) -> tuple[Any, RegistroExecucao]:
        inicio = self._relogio()
        tentativas = 1
        erro_tipo: str | None = None
        resposta: Any = None
        tokens: Tokens = None
        try:
            resposta, tentativas = self._com_retentativas(chamada, inicio + self._cfg.prazo_total_s)
            tokens = self._tokens(getattr(resposta, "usage", None))
        except _FalhaTentativas as falha:
            erro_tipo, tentativas, tokens = falha.tipo, falha.tentativas, falha.tokens
        registro = self._finalizar(
            operacao, modelo, prompt_versao, inicio, tokens, tentativas, erro_tipo, None
        )
        if erro_tipo is not None:
            raise ErroLLM(erro_tipo, registro) from None
        return resposta, registro

    def _finalizar(
        self,
        operacao: Operacao,
        modelo: str,
        prompt_versao: str | None,
        inicio: float,
        tokens: Tokens,
        tentativas: int,
        erro_tipo: str | None,
        primeiro_token_ms: int | None,
    ) -> RegistroExecucao:
        nome, versao = separar_prompt_versao(prompt_versao)
        preco = self._precos.modelos.get(modelo)
        custo = self._precos.custo_usd(modelo, *tokens) if tokens is not None else None
        registro = RegistroExecucao(
            operacao=operacao,
            modelo=modelo,
            prompt_nome=nome,
            prompt_versao=versao,
            tokens_entrada=None if tokens is None else tokens[0],
            tokens_saida=None if tokens is None else tokens[1],
            tokens_entrada_cache=None if tokens is None else tokens[2],
            custo_usd=custo,
            tabela_precos_versao=self._precos.versao if custo is not None else None,
            custo_conferido=bool(preco and custo is not None and preco.conferido),
            latencia_ms=_ms(inicio, self._relogio()),
            primeiro_token_ms=primeiro_token_ms,
            tentativas=tentativas,
            sucesso=erro_tipo is None,
            erro_tipo=erro_tipo,
        )
        self._registrar(registro)
        return registro

    def _registrar(self, registro: RegistroExecucao) -> None:
        try:
            self._registrador.registrar(registro)
        except Exception as erro:
            # A auditoria falhar não pode derrubar a resposta ao usuário; só o tipo vai ao log.
            LOGGER.warning("falha_registrar_execucao", extra={"dados": {"erro_tipo": type(erro).__name__}})


class _FalhaTentativas(Exception):
    """Erro interno: falha definitiva após as tentativas (carrega só o tipo)."""

    def __init__(self, tipo: str, tentativas: int, tokens: Tokens = None) -> None:
        super().__init__(tipo)
        self.tipo = tipo
        self.tentativas = tentativas
        self.tokens = tokens


class SaidaInvalida(Exception):
    """Recusa, resposta vazia/sem ``choices`` ou saída fora do esquema; vira ``ErroLLM("SaidaInvalida")``.

    Guarda a ``resposta`` só para aproveitar o ``usage`` (os tokens foram gastos); o conteúdo não é logado.
    """

    def __init__(self, resposta: Any = None) -> None:
        super().__init__("SaidaInvalida")
        self.resposta = resposta
