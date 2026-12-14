"""Extração multiformato (RF02, RF03, RF18): T4 ``extrair_arquivo`` e T5 ``transcrever_audio``.

Uso pelo Workflow::

    import openai
    from seplag_ia.ia.extracao import Extrator, TranscritorOpenAI, VisaoOpenAI

    sdk = openai.OpenAI(max_retries=0)
    extrator = Extrator(visao=VisaoOpenAI(sdk), transcritor=TranscritorOpenAI(sdk))
    texto = extrator.extrair_arquivo(anexo_id, conteudo, "application/pdf")   # TextoExtraido
    audio = extrator.transcrever_audio(anexo_id, conteudo_audio, "audio/mpeg")  # Transcricao

Qualquer falha sai como :class:`ErroExtracao` (o Workflow cria a pendência ``DOC_ILEGIVEL`` e segue).
Veja ``docs/ia/extracao.md``.
"""

from seplag_ia.ia.extracao.extrator import Extrator
from seplag_ia.ia.extracao.modelos import (
    CodigoErroExtracao,
    ErroExtracao,
    ParteExtraida,
    TextoExtraido,
    TipoArquivo,
    Transcricao,
)
from seplag_ia.ia.extracao.openai_midia import LeitorVisao, Transcritor, TranscritorOpenAI, VisaoOpenAI

__all__ = [
    "CodigoErroExtracao",
    "ErroExtracao",
    "Extrator",
    "LeitorVisao",
    "ParteExtraida",
    "TextoExtraido",
    "TipoArquivo",
    "Transcricao",
    "Transcritor",
    "TranscritorOpenAI",
    "VisaoOpenAI",
]
