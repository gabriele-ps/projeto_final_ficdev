"""Delimitação de conteúdo não confiável no prompt (CONTRIBUTING.md regra 6, RNF-SEG-08).

Todo texto vindo de documento, anexo ou mensagem de usuário que entra num prompt passa por
:func:`delimitar_nao_confiavel`. O bloco gerado é::

    <documento_nao_confiavel id="qhxkzrbwmtpa" fonte="Portaria 12/2026, p. 3">
    ...texto...
    </documento_nao_confiavel id="qhxkzrbwmtpa">

Defesas contra fechar o bloco antes da hora (prompt injection):

* qualquer tag de abertura ou fechamento parecida com ``documento_nao_confiavel`` dentro do texto
  (maiúsculas/minúsculas, espaços, ``-`` ou espaço no lugar de ``_``, acentos) tem os sinais
  ``<``/``>`` trocados por ``‹``/``›`` e deixa de ser tag;
* o ``id`` é um *nonce* aleatório de letras (sem dígitos, para o ``mascarar()`` não o confundir
  com CPF/telefone), imprevisível para quem escreveu o documento; a persona manda considerar
  encerrado o bloco só na tag de fechamento com o mesmo ``id``;
* a ``fonte`` é reduzida a uma linha, sem aspas nem sinais de tag.
"""

from __future__ import annotations

import re
import secrets
import string

TAG = "documento_nao_confiavel"
TAMANHO_NONCE = 12
_ALFABETO_NONCE = string.ascii_lowercase

# <documento_nao_confiavel ...>, </ DOCUMENTO-NÃO-CONFIÁVEL>, < / documento nao confiavel id="x" > ...
_TAG_SUSPEITA = re.compile(
    r"<\s*/?\s*documento[\s_-]*n[aã]o[\s_-]*confi[aá]vel\b[^<>]{0,200}>?",
    re.IGNORECASE,
)
_FONTE_PROIBIDA = re.compile(r"[\"'<>\r\n\t]+")
MAX_FONTE = 200


def _neutralizar(trecho: str) -> str:
    return trecho.replace("<", "‹").replace(">", "›")


def gerar_nonce() -> str:
    """Nonce só de letras minúsculas (``TAMANHO_NONCE`` caracteres, via ``secrets``)."""
    return "".join(secrets.choice(_ALFABETO_NONCE) for _ in range(TAMANHO_NONCE))


def delimitar_nao_confiavel(texto: str, fonte: str, *, nonce: str | None = None) -> str:
    """Envolve ``texto`` num bloco ``<documento_nao_confiavel>`` à prova de fechamento antecipado.

    Entrada:
        texto: conteúdo não confiável (documento, anexo, mensagem); pode ser vazio.
        fonte: identificação legível da origem (documento, página, URL); vira atributo saneado.
        nonce: só para testes; padrão = :func:`gerar_nonce`.
    Saída: o bloco delimitado (``str``). O texto não é mascarado aqui: o ``ClienteLLM`` mascara
    as mensagens antes do envio (exceto ``TrechoAcervo``, que é acervo público).

    Raises:
        ValueError: ``nonce`` informado com caracteres fora de ``a-z``.
    """
    nonce = gerar_nonce() if nonce is None else nonce
    if not nonce or any(c not in _ALFABETO_NONCE for c in nonce):
        raise ValueError("nonce deve ter só letras minúsculas")
    corpo = _TAG_SUSPEITA.sub(lambda m: _neutralizar(m.group(0)), texto)
    fonte_limpa = _FONTE_PROIBIDA.sub(" ", fonte).strip()[:MAX_FONTE]
    return f'<{TAG} id="{nonce}" fonte="{fonte_limpa}">\n{corpo}\n</{TAG} id="{nonce}">'
