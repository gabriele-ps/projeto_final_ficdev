"""Serviço de extração: T4 ``extrair_arquivo`` e T5 ``transcrever_audio`` (RF02, RF03, RF18).

Contrato (``docs/ia/ferramentas.md`` §5):
    * entrada: ``anexo_id``, bytes do arquivo e tipo (``TipoArquivo``); a conferência de dono
      (o anexo pertence à solicitação) é feita pelo Workflow no SQL, antes de chamar aqui;
    * saída: :class:`TextoExtraido` / :class:`Transcricao`, com o texto **cru** e a origem;
    * erro: **só** :class:`ErroExtracao` (``ARQUIVO_INVALIDO``, ``TEMPO_ESGOTADO``,
      ``FALHA_EXTERNA``). Nenhuma outra exceção escapa: erro de leitura não derruba o serviço;
    * idempotente por ``(sha256, extrator)`` (RN05): arquivo repetido não é reprocessado;
    * limites: 4 MiB por arquivo, 20 páginas de OCR, 200 000 caracteres e 60 s por anexo.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Callable, MutableMapping
from uuid import UUID

from seplag_ia.ia.extracao import leitores
from seplag_ia.ia.extracao.modelos import (
    MAX_CARACTERES,
    PRAZO_ANEXO_S,
    CodigoErroExtracao,
    ErroExtracao,
    ParteExtraida,
    TextoExtraido,
    TipoArquivo,
    Transcricao,
)
from seplag_ia.ia.extracao.openai_midia import LeitorVisao, Transcritor

LOGGER = logging.getLogger("seplag_ia.ia.extracao")

VERSAO_EXTRATORES = 1
MAX_BYTES = 4 * 1024 * 1024  # limite de upload da API (Vercel, docs/01 §3)

_EXTRATOR_POR_TIPO: dict[TipoArquivo, str] = {
    TipoArquivo.PDF: "pymupdf",
    TipoArquivo.PNG: "visao",
    TipoArquivo.JPEG: "visao",
    TipoArquivo.DOCX: "docx_xml",
    TipoArquivo.XLSX: "openpyxl",
    TipoArquivo.CSV: "pandas_csv",
    TipoArquivo.JSON: "json",
    TipoArquivo.TEXTO: "texto",
}

Cache = MutableMapping[tuple[str, str], tuple[tuple[ParteExtraida, ...], tuple[str, ...]]]
CacheTranscricao = MutableMapping[tuple[str, str], tuple[str, float | None, str]]


def _tipo(tipo: str) -> TipoArquivo:
    try:
        return TipoArquivo(tipo.split(";", 1)[0].strip().lower())
    except ValueError:
        raise ErroExtracao(CodigoErroExtracao.ARQUIVO_INVALIDO, "tipo sem extrator") from None


def _validar_bytes(conteudo: bytes) -> str:
    if not conteudo:
        raise ErroExtracao(CodigoErroExtracao.ARQUIVO_INVALIDO, "arquivo vazio")
    if len(conteudo) > MAX_BYTES:
        raise ErroExtracao(CodigoErroExtracao.ARQUIVO_INVALIDO, "arquivo acima de 4 MiB")
    return hashlib.sha256(conteudo).hexdigest()


def _limitar(
    partes: list[ParteExtraida], alertas: list[str]
) -> tuple[tuple[ParteExtraida, ...], tuple[str, ...]]:
    """Corta no limite de caracteres; o excedente vira o alerta ``paginas_nao_processadas``."""
    mantidas: list[ParteExtraida] = []
    total = 0
    for parte in partes:
        if total + len(parte.texto) > MAX_CARACTERES:
            alertas.append(leitores.ALERTA_PAGINAS)
            break
        mantidas.append(parte)
        total += len(parte.texto)
    if not mantidas:
        alertas.append(leitores.ALERTA_SEM_TEXTO)
    return tuple(mantidas), tuple(sorted(set(alertas)))


class Extrator:
    """Extratores dos 8 formatos do RF02 (texto, áudio, PDF textual, PDF digitalizado, DOCX,
    JSON, XLSX e CSV) e de imagem de documento.

    Args:
        visao: OCR por visão (``VisaoOpenAI``). Sem ele, imagem falha com ``FALHA_EXTERNA`` e
            página digitalizada de PDF gera o alerta ``ocr_indisponivel``.
        transcritor: STT (``TranscritorOpenAI``). Sem ele, áudio falha com ``FALHA_EXTERNA``.
        cache: memória de resultados por ``(sha256, extrator)``; padrão: dicionário em memória.
            No Workflow, o checkpoint da etapa faz esse papel entre execuções.
        prazo_s: teto de tempo por anexo (padrão 60 s).
        relogio: injetável para testar o prazo.
    """

    def __init__(
        self,
        *,
        visao: LeitorVisao | None = None,
        transcritor: Transcritor | None = None,
        cache: Cache | None = None,
        cache_transcricao: CacheTranscricao | None = None,
        prazo_s: float = PRAZO_ANEXO_S,
        relogio: Callable[[], float] = time.monotonic,
    ) -> None:
        self._visao = visao
        self._transcritor = transcritor
        self._cache: Cache = {} if cache is None else cache
        self._cache_transcricao: CacheTranscricao = {} if cache_transcricao is None else cache_transcricao
        self._prazo_s = prazo_s
        self._relogio = relogio

    # ------------------------------------------------------------------ T4

    def extrair_arquivo(self, anexo_id: UUID, conteudo: bytes, tipo: str) -> TextoExtraido:
        """Texto do anexo por página, linha ou célula (T4).

        Raises:
            ErroExtracao: ``ARQUIVO_INVALIDO`` (vazio, grande demais, tipo sem extrator, áudio,
                corrompido, protegido por senha), ``TEMPO_ESGOTADO`` ou ``FALHA_EXTERNA`` (OCR).
        """
        tipo_arquivo = _tipo(tipo)
        if tipo_arquivo.audio:
            raise ErroExtracao(CodigoErroExtracao.ARQUIVO_INVALIDO, "áudio vai para transcrever_audio")
        sha = _validar_bytes(conteudo)
        extrator = f"{_EXTRATOR_POR_TIPO[tipo_arquivo]}@{VERSAO_EXTRATORES}"
        chave = (sha, extrator)
        if chave not in self._cache:
            self._cache[chave] = self._extrair(conteudo, tipo_arquivo, sha)
        partes, alertas = self._cache[chave]
        return TextoExtraido(
            anexo_id=anexo_id,
            sha256=sha,
            tipo=tipo_arquivo,
            extrator=extrator,
            partes=partes,
            total_caracteres=sum(len(p.texto) for p in partes),
            alertas=alertas,
        )

    def _extrair(
        self, conteudo: bytes, tipo: TipoArquivo, sha: str
    ) -> tuple[tuple[ParteExtraida, ...], tuple[str, ...]]:
        verificar_prazo = self._novo_prazo()
        ler_imagem = self._visao.ler_imagem if self._visao is not None else None
        try:
            if tipo is TipoArquivo.PDF:
                partes, alertas = leitores.ler_pdf(conteudo, ler_imagem, verificar_prazo)
            elif tipo in (TipoArquivo.PNG, TipoArquivo.JPEG):
                if ler_imagem is None:
                    raise ErroExtracao(CodigoErroExtracao.FALHA_EXTERNA, "OCR indisponível")
                partes, alertas = leitores.ler_imagem_documento(
                    conteudo, tipo.value, ler_imagem, verificar_prazo
                )
            elif tipo is TipoArquivo.DOCX:
                partes, alertas = leitores.ler_docx(conteudo)
            elif tipo is TipoArquivo.XLSX:
                partes, alertas = leitores.ler_xlsx(conteudo)
            elif tipo is TipoArquivo.CSV:
                partes, alertas = leitores.ler_csv(conteudo)
            elif tipo is TipoArquivo.JSON:
                partes, alertas = leitores.ler_json(conteudo)
            else:
                partes, alertas = leitores.ler_texto(conteudo)
        except ErroExtracao as erro:
            self._log_falha(sha, tipo, erro.codigo.value, erro.motivo)
            raise
        except Exception as erro:
            # Só o tipo do erro: a mensagem de pandas/openpyxl/pymupdf pode repetir conteúdo.
            self._log_falha(sha, tipo, CodigoErroExtracao.ARQUIVO_INVALIDO.value, type(erro).__name__)
            raise ErroExtracao(
                CodigoErroExtracao.ARQUIVO_INVALIDO, f"leitura: {type(erro).__name__}"
            ) from None
        return _limitar(partes, alertas)

    # ------------------------------------------------------------------ T5

    def transcrever_audio(
        self, anexo_id: UUID, conteudo: bytes, tipo: str, nome_arquivo: str = "audio"
    ) -> Transcricao:
        """Transcrição de anexo de áudio (T5).

        Raises:
            ErroExtracao: ``ARQUIVO_INVALIDO`` (vazio, grande demais, não é áudio) ou
                ``FALHA_EXTERNA`` (STT indisponível ou com falha).
        """
        tipo_arquivo = _tipo(tipo)
        if not tipo_arquivo.audio:
            raise ErroExtracao(CodigoErroExtracao.ARQUIVO_INVALIDO, "não é áudio")
        sha = _validar_bytes(conteudo)
        if self._transcritor is None:
            raise ErroExtracao(CodigoErroExtracao.FALHA_EXTERNA, "transcrição indisponível")
        chave = (sha, f"stt@{VERSAO_EXTRATORES}")
        if chave not in self._cache_transcricao:
            try:
                self._cache_transcricao[chave] = self._transcritor.transcrever(conteudo, nome_arquivo)
            except ErroExtracao as erro:
                self._log_falha(sha, tipo_arquivo, erro.codigo.value, erro.motivo)
                raise
            except Exception as erro:
                self._log_falha(
                    sha, tipo_arquivo, CodigoErroExtracao.FALHA_EXTERNA.value, type(erro).__name__
                )
                raise ErroExtracao(
                    CodigoErroExtracao.FALHA_EXTERNA, f"transcrição: {type(erro).__name__}"
                ) from None
        texto, duracao, modelo = self._cache_transcricao[chave]
        return Transcricao(
            anexo_id=anexo_id, sha256=sha, texto=texto, duracao_segundos=duracao, modelo=modelo
        )

    # ------------------------------------------------------------------ apoio

    def _novo_prazo(self) -> Callable[[], None]:
        limite = self._relogio() + self._prazo_s

        def verificar() -> None:
            if self._relogio() > limite:
                raise ErroExtracao(CodigoErroExtracao.TEMPO_ESGOTADO, "prazo do anexo esgotado")

        return verificar

    @staticmethod
    def _log_falha(sha: str, tipo: TipoArquivo, codigo: str, motivo: str) -> None:
        LOGGER.warning(
            "falha_extracao",
            extra={"dados": {"sha256": sha[:12], "tipo": tipo.value, "codigo": codigo, "motivo": motivo}},
        )
