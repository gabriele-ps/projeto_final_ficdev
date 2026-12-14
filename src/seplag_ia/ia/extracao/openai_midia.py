"""OCR por visão (``gpt-5.6-luna``) e transcrição de áudio (``gpt-4o-mini-transcribe``).

Stack de docs/01 §3: visão do ``gpt-5.6-luna`` para PDF digitalizado e imagem; STT com
``gpt-4o-mini-transcribe`` e plano B ``whisper-1``. A imagem e o áudio vão ao modelo **sem
mascarar** (não há como mascarar um arquivo; risco aceito porque os dados são fictícios, D16 de
``docs/ia/ferramentas.md``). O texto devolvido é mascarado por quem o enviar a outro LLM.

Cada chamada gera um :class:`~seplag_ia.ia.llm.registro.RegistroExecucao` (RF12) com modelo,
tokens, custo e latência, sem o conteúdo. Falha vira ``ErroExtracao(FALHA_EXTERNA)``.
"""

from __future__ import annotations

import base64
import io
import time
import wave
from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable

from seplag_ia.ia.carregador_prompts import carregar_prompt
from seplag_ia.ia.extracao.modelos import CodigoErroExtracao, ErroExtracao
from seplag_ia.ia.llm.precos import TABELA_PADRAO, TabelaPrecos
from seplag_ia.ia.llm.registro import (
    LOGGER,
    RegistradorExecucao,
    RegistradorLog,
    RegistroExecucao,
    separar_prompt_versao,
)

MODELO_VISAO = "gpt-5.6-luna"
MODELO_TRANSCRICAO = "gpt-4o-mini-transcribe"
MODELO_TRANSCRICAO_RESERVA = "whisper-1"
TIMEOUT_S = 60.0


@runtime_checkable
class LeitorVisao(Protocol):
    """OCR por visão. ``ler_imagem(imagem, mime) -> texto``; levanta ``ErroExtracao``."""

    def ler_imagem(self, imagem: bytes, mime: str) -> str:
        """Texto literal da imagem (vazio se não houver texto)."""
        ...


@runtime_checkable
class Transcritor(Protocol):
    """Transcrição de áudio. Levanta ``ErroExtracao``."""

    def transcrever(self, audio: bytes, nome_arquivo: str) -> tuple[str, float | None, str]:
        """``(texto, duracao_segundos ou None, modelo usado)``."""
        ...


def duracao_wav(audio: bytes) -> float | None:
    """Duração de um WAV pela biblioteca padrão; ``None`` se não for WAV legível."""
    try:
        with wave.open(io.BytesIO(audio), "rb") as arquivo:
            taxa = arquivo.getframerate()
            return round(arquivo.getnframes() / taxa, 2) if taxa else None
    except (wave.Error, EOFError):
        return None


class _BaseOpenAI:
    def __init__(
        self,
        cliente_sdk: Any,
        *,
        registrador: RegistradorExecucao | None,
        tabela_precos: TabelaPrecos | None,
        relogio: Callable[[], float],
    ) -> None:
        self._sdk = cliente_sdk
        self._registrador = registrador or RegistradorLog()
        self._precos = tabela_precos or TABELA_PADRAO
        self._relogio = relogio

    def _registrar(self, registro: RegistroExecucao) -> None:
        try:
            self._registrador.registrar(registro)
        except Exception as erro:  # auditoria falhar não derruba a extração
            LOGGER.warning("falha_registrar_execucao", extra={"dados": {"erro_tipo": type(erro).__name__}})

    def _custo(self, modelo: str, entrada: int | None, saida: int | None) -> float | None:
        if entrada is None or saida is None:
            return None
        return self._precos.custo_usd(modelo, entrada, saida)


class VisaoOpenAI(_BaseOpenAI):
    """:class:`LeitorVisao` com a API de chat da OpenAI (imagem em ``data:`` URL).

    Args:
        cliente_sdk: instância de ``openai.OpenAI`` (injetável em testes).
        modelo: padrão ``gpt-5.6-luna``.
    """

    def __init__(
        self,
        cliente_sdk: Any,
        *,
        modelo: str = MODELO_VISAO,
        registrador: RegistradorExecucao | None = None,
        tabela_precos: TabelaPrecos | None = None,
        relogio: Callable[[], float] = time.perf_counter,
    ) -> None:
        super().__init__(cliente_sdk, registrador=registrador, tabela_precos=tabela_precos, relogio=relogio)
        self._modelo = modelo
        self._prompt = carregar_prompt("ocr_documento")

    def ler_imagem(self, imagem: bytes, mime: str) -> str:
        """Transcreve a imagem. Raises: ``ErroExtracao(FALHA_EXTERNA)``."""
        url = f"data:{mime};base64,{base64.b64encode(imagem).decode('ascii')}"
        mensagens = [
            {"role": "system", "content": self._prompt.renderizar()},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "Transcreva o texto desta imagem."},
                    {"type": "image_url", "image_url": {"url": url}},
                ],
            },
        ]
        nome, versao = separar_prompt_versao(self._prompt.prompt_versao)
        inicio = self._relogio()
        try:
            resposta = self._sdk.chat.completions.create(
                model=self._modelo, messages=mensagens, timeout=TIMEOUT_S
            )
            texto = resposta.choices[0].message.content or ""
        except Exception as erro:
            self._registrar(
                RegistroExecucao(
                    operacao="ocr",
                    modelo=self._modelo,
                    prompt_nome=nome,
                    prompt_versao=versao,
                    latencia_ms=int((self._relogio() - inicio) * 1000),
                    sucesso=False,
                    erro_tipo=type(erro).__name__,
                )
            )
            raise ErroExtracao(CodigoErroExtracao.FALHA_EXTERNA, f"OCR: {type(erro).__name__}") from None
        uso = getattr(resposta, "usage", None)
        entrada = getattr(uso, "prompt_tokens", None)
        saida = getattr(uso, "completion_tokens", None)
        self._registrar(
            RegistroExecucao(
                operacao="ocr",
                modelo=self._modelo,
                prompt_nome=nome,
                prompt_versao=versao,
                tokens_entrada=entrada,
                tokens_saida=saida,
                custo_usd=self._custo(self._modelo, entrada, saida),
                tabela_precos_versao=self._precos.versao,
                latencia_ms=int((self._relogio() - inicio) * 1000),
            )
        )
        return texto


class TranscritorOpenAI(_BaseOpenAI):
    """:class:`Transcritor` com ``gpt-4o-mini-transcribe`` e reserva ``whisper-1``.

    Se o modelo principal falhar, tenta uma vez o de reserva (plano B de T5). O custo da
    transcrição é cobrado por áudio, não por token: fica ``None`` (desconhecido) se o modelo não
    estiver na tabela, nunca 0.
    """

    def __init__(
        self,
        cliente_sdk: Any,
        *,
        modelos: tuple[str, ...] = (MODELO_TRANSCRICAO, MODELO_TRANSCRICAO_RESERVA),
        registrador: RegistradorExecucao | None = None,
        tabela_precos: TabelaPrecos | None = None,
        relogio: Callable[[], float] = time.perf_counter,
    ) -> None:
        super().__init__(cliente_sdk, registrador=registrador, tabela_precos=tabela_precos, relogio=relogio)
        if not modelos:
            raise ValueError("informe ao menos um modelo de transcrição")
        self._modelos = modelos

    def transcrever(self, audio: bytes, nome_arquivo: str) -> tuple[str, float | None, str]:
        """Raises: ``ErroExtracao(FALHA_EXTERNA)`` se todos os modelos falharem."""
        ultimo_erro = "desconhecido"
        for modelo in self._modelos:
            inicio = self._relogio()
            try:
                resposta = self._sdk.audio.transcriptions.create(
                    model=modelo, file=(nome_arquivo, audio), language="pt", timeout=TIMEOUT_S
                )
            except Exception as erro:
                ultimo_erro = type(erro).__name__
                self._registrar(
                    RegistroExecucao(
                        operacao="transcricao",
                        modelo=modelo,
                        latencia_ms=int((self._relogio() - inicio) * 1000),
                        sucesso=False,
                        erro_tipo=ultimo_erro,
                    )
                )
                continue
            uso = getattr(resposta, "usage", None)
            entrada = getattr(uso, "input_tokens", None)
            saida = getattr(uso, "output_tokens", None)
            self._registrar(
                RegistroExecucao(
                    operacao="transcricao",
                    modelo=modelo,
                    tokens_entrada=entrada,
                    tokens_saida=saida,
                    custo_usd=self._custo(modelo, entrada, saida),
                    tabela_precos_versao=self._precos.versao,
                    latencia_ms=int((self._relogio() - inicio) * 1000),
                )
            )
            duracao = (
                getattr(resposta, "duration", None) or getattr(uso, "seconds", None) or duracao_wav(audio)
            )
            return (getattr(resposta, "text", "") or "").strip(), duracao, modelo
        raise ErroExtracao(CodigoErroExtracao.FALHA_EXTERNA, f"transcrição: {ultimo_erro}")
