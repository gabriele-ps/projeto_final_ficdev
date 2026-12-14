"""Monta o CSS final do design system a partir dos tokens e das preferências (sem JS)."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from estilo.preferencias import PreferenciasAcessibilidade
from estilo.tokens import (
    ALTO_CONTRASTE,
    ALTURA_CABECALHO,
    ALVO_MINIMO,
    ESCALA_TEXTO,
    FOCO_DESLOCAMENTO,
    FOCO_ESPESSURA,
    FONTE,
    NORMAL,
    RAIO,
    RAIO_CARTAO,
    TIPOGRAFIA,
)

_PASTA = Path(__file__).parent


def _nome_variavel(chave: str) -> str:
    return "--sx-" + chave.replace("_", "-")


def variaveis_css(cores: dict[str, str]) -> str:
    """Declarações `--sx-*: valor;` de uma camada de cores (sem o seletor)."""
    return "".join(f"{_nome_variavel(chave)}:{valor};" for chave, valor in cores.items())


def _variaveis_fixas() -> str:
    tipos = "".join(f"--sx-tipo-{nome}:{valor};" for nome, valor in TIPOGRAFIA.items())
    return (
        f"--sx-fonte:{FONTE};--sx-raio:{RAIO};--sx-raio-cartao:{RAIO_CARTAO};--sx-cabecalho:{ALTURA_CABECALHO};--sx-foco-espessura:{FOCO_ESPESSURA};"
        f"--sx-foco-deslocamento:{FOCO_DESLOCAMENTO};--sx-alvo-minimo:{ALVO_MINIMO};{tipos}"
    )


@lru_cache(maxsize=4)
def _ler(nome: str) -> str:
    """Lê um .css da pasta sem os comentários (não precisam ir para o navegador)."""
    texto = (_PASTA / nome).read_text(encoding="utf-8")
    return re.sub(r"/\*.*?\*/", "", texto, flags=re.DOTALL).strip()


def montar_css(preferencias: PreferenciasAcessibilidade | None = None) -> str:
    """CSS completo para `preferencias`: variáveis, base, tamanho do texto e alto contraste.

    `alto_contraste=True` liga a camada sempre; `False` desliga mesmo se o sistema pedir mais
    contraste; `None` (padrão) liga só quando o sistema pede (`prefers-contrast: more`).
    """
    prefs = preferencias or PreferenciasAcessibilidade()
    partes = [f":root{{{variaveis_css(NORMAL)}{_variaveis_fixas()}}}", _ler("estilo.css"), _ler("portal.css")]
    escala = ESCALA_TEXTO[prefs.tamanho_texto]
    if escala != 100:
        partes.append(f"html{{font-size:{escala}%;}}")
    camada = f":root{{{variaveis_css(ALTO_CONTRASTE)}}}\n{_ler('alto_contraste.css')}"
    if prefs.alto_contraste is True:
        partes.append(camada)
    elif prefs.alto_contraste is None:
        partes.append(f"@media (prefers-contrast: more){{\n{camada}\n}}")
    return "\n".join(partes)
