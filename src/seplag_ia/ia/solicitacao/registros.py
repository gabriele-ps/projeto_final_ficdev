"""Registros do conteúdo dos anexos para o ``DicionarioResposta`` (RF03, RF09/RF10; #281).

Contrato de entrada/saída:
    entrada: os ``TextoExtraido`` dos anexos lidos com sucesso (T4/T5), na ordem dos anexos;
    saída: ``{chave: ValorExtraido}`` para somar a ``dados_extraidos``, com a chave
        ``anexo_<n>_registro_<m>`` (``n`` = posição do anexo, ``m`` = posição da parte, ambos a
        partir de 1) e a origem que o extrator devolveu: ``arquivo_id`` (id do anexo), ``pagina``
        (PDF/OCR), ``linha`` (CSV/XLSX/DOCX/texto) e ``celula`` (``Aba!A2:D2``, ``tabela 1`` ou
        caminho JSON ``$.campo``). Áudio só tem o ``arquivo_id`` (a transcrição é uma parte só).

Regras:
    * nunca inventa: só o texto que o extrator devolveu; parte vazia fica de fora;
    * ``valor`` é um trecho curto (até :data:`MAX_CARACTERES_REGISTRO`, espaços normalizados),
      **mascarado** (CPF, e-mail, telefone, matrícula e nomes) antes de entrar no dicionário;
    * até :data:`MAX_REGISTROS_POR_ANEXO` registros por anexo; o texto completo continua só no
      checkpoint cifrado da etapa ``extrair``;
    * o dicionário é interno: ``dados_extraidos`` nunca está em ``campos_publicos`` (RF10) e este
      módulo não registra nada em log.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from seplag_ia.core.privacidade import mascarar
from seplag_ia.dominio.contratos import Origem, ValorExtraido
from seplag_ia.ia.extracao.modelos import TextoExtraido

MAX_REGISTROS_POR_ANEXO = 20
MAX_CARACTERES_REGISTRO = 200
_FOLGA_MASCARA = 1_000  # mascara um pouco além do corte para não partir um CPF ou e-mail ao meio
_ESPACOS = re.compile(r"\s+")


def _trecho_curto(texto: str) -> str:
    """Texto com espaços normalizados, mascarado e cortado em :data:`MAX_CARACTERES_REGISTRO`."""
    limpo = _ESPACOS.sub(" ", texto[: MAX_CARACTERES_REGISTRO + _FOLGA_MASCARA]).strip()
    mascarado = mascarar(limpo)
    if len(mascarado) <= MAX_CARACTERES_REGISTRO:
        return mascarado
    return mascarado[: MAX_CARACTERES_REGISTRO - 1].rstrip() + "…"


def registros_de_anexos(extraidos: Sequence[TextoExtraido]) -> dict[str, ValorExtraido]:
    """Um registro por parte extraída de cada anexo, com a referência de origem (RF03)."""
    registros: dict[str, ValorExtraido] = {}
    for n, anexo in enumerate(extraidos, start=1):
        partes = [p for p in anexo.partes if p.texto.strip()][:MAX_REGISTROS_POR_ANEXO]
        for m, parte in enumerate(partes, start=1):
            registros[f"anexo_{n}_registro_{m}"] = ValorExtraido(
                valor=_trecho_curto(parte.texto),
                origem=Origem(
                    arquivo_id=str(anexo.anexo_id),
                    pagina=parte.pagina,
                    linha=parte.linha,
                    celula=parte.celula or None,
                ),
            )
    return registros
