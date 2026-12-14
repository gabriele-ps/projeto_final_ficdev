"""Modelos de saída dos extratores (T4 ``extrair_arquivo`` e T5 ``transcrever_audio``).

Contrato: ``docs/ia/ferramentas.md`` §5 (PR #147). O texto sai **cru** (sem mascarar): quem o
envia a um LLM mascara antes (regra 7 de T4). A origem de cada parte (página, linha, célula)
fica preservada para a referência de origem do RF03.
"""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

# Limites [proposta v1] de T4, regra 4.
MAX_PAGINAS_OCR = 20
MAX_CARACTERES = 200_000
PRAZO_ANEXO_S = 60.0


class TipoArquivo(StrEnum):
    """Tipos aceitos (``TipoArquivo`` do OpenAPI) mais ``text/plain`` para a descrição em texto."""

    PDF = "application/pdf"
    PNG = "image/png"
    JPEG = "image/jpeg"
    DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    CSV = "text/csv"
    JSON = "application/json"
    TEXTO = "text/plain"
    MP3 = "audio/mpeg"
    WAV = "audio/wav"
    M4A = "audio/mp4"
    WEBM = "audio/webm"
    OGG = "audio/ogg"

    @property
    def audio(self) -> bool:
        """``True`` para tipos ``audio/*`` (vão para T5, não para T4)."""
        return self.value.startswith("audio/")


class CodigoErroExtracao(StrEnum):
    """Códigos de erro de T4/T5 (tabela de erros de ``docs/ia/ferramentas.md``)."""

    ARQUIVO_INVALIDO = "ARQUIVO_INVALIDO"
    TEMPO_ESGOTADO = "TEMPO_ESGOTADO"
    FALHA_EXTERNA = "FALHA_EXTERNA"


class ErroExtracao(Exception):
    """Falha tipada de extração. **Nunca** carrega conteúdo do arquivo (pode ter dado pessoal).

    O Workflow captura este erro, marca ``situacao_extracao = erro``, cria a pendência
    ``DOC_ILEGIVEL`` e segue (RF02: erro de leitura não derruba o serviço).
    """

    def __init__(self, codigo: CodigoErroExtracao, motivo: str) -> None:
        super().__init__(f"{codigo.value}: {motivo}")
        self.codigo = codigo
        self.motivo = motivo


class ParteExtraida(BaseModel):
    """Um pedaço de texto com a sua origem no arquivo.

    ``pagina``: PDF (1..n). ``linha``: linha de CSV/XLSX (1 = cabeçalho), parágrafo de DOCX ou
    linha de texto. ``celula``: referência de planilha (``Aba!A2:D2``), de tabela de DOCX
    (``tabela 1``) ou caminho JSON (``$.campo[0]``). ``ocr``: texto lido por visão.
    """

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    texto: str
    pagina: int | None = Field(default=None, ge=1)
    linha: int | None = Field(default=None, ge=1)
    celula: str | None = None
    ocr: bool = False


class TextoExtraido(BaseModel):
    """Saída de T4 ``extrair_arquivo``."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    anexo_id: UUID
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    tipo: TipoArquivo
    extrator: str = Field(pattern=r"^[a-z0-9_]+@\d+$", description="nome@versao, ex.: pymupdf@1")
    partes: tuple[ParteExtraida, ...]
    total_caracteres: int = Field(ge=0)
    alertas: tuple[str, ...] = ()


class Transcricao(BaseModel):
    """Saída de T5 ``transcrever_audio``."""

    model_config = ConfigDict(frozen=True, extra="forbid", hide_input_in_errors=True)

    anexo_id: UUID
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    texto: str
    duracao_segundos: float | None = Field(default=None, ge=0, description="None = desconhecida")
    modelo: str
