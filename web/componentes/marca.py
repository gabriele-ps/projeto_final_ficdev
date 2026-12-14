"""Marca e moldura da página: cabeçalho azul com a logo negativa (protótipo aprovado, #124).

Segue o protótipo visual aprovado (`docs/ux/prototipo/`) e o manual de marca do Governo de MT (#121):
- sobre o azul vai a versão **negativa** (branca) da logo, derivada da versão monocromática oficial
  por inversão, sem recolorir nem distorcer (altura fixa, largura automática);
- a altura escolhida deixa a largura bem acima do mínimo do manual (57 px);
- a imagem é embutida em base64 (sem pedido a servidor externo) e tem texto alternativo (WCAG 1.1.1).

ADR-008: a logo nunca aparece sem a faixa de protótipo. O selo vai no mesmo `<header>` da logo (topo
de toda página) e o rodapé repete o aviso (`componentes.visual.aviso_prototipo`, AC-08).
"""

from __future__ import annotations

import base64
import html
import struct
from functools import lru_cache
from pathlib import Path

from componentes.visual import TEXTO_AVISO_PROTOTIPO

_PASTA_MARCA = Path(__file__).resolve().parents[1] / "estilo" / "marca"
CAMINHO_LOGO = _PASTA_MARCA / "seplag-governo-mt.png"  # colorida, para fundo branco
CAMINHO_LOGO_NEGATIVA = _PASTA_MARCA / "seplag-governo-mt-negativa.png"  # branca, para o azul
TEXTO_ALT_LOGO = "SEPLAG — Secretaria de Estado de Planejamento e Gestão — Governo de Mato Grosso"
LARGURA_MINIMA_MANUAL_PX = 57
ALTURA_LOGO_CABECALHO_PX = 44


@lru_cache(maxsize=2)
def _base64(caminho: Path) -> str:
    return base64.b64encode(caminho.read_bytes()).decode("ascii")


def tamanho_png(caminho: Path) -> tuple[int, int]:
    """Largura e altura de um PNG, lidas do cabeçalho IHDR (sem biblioteca de imagem)."""
    return struct.unpack(">II", caminho.read_bytes()[16:24])


def largura_logo_cabecalho_px() -> int:
    """Largura em que a logo negativa aparece no cabeçalho (proporção do arquivo mantida)."""
    largura, altura = tamanho_png(CAMINHO_LOGO_NEGATIVA)
    return round(largura * ALTURA_LOGO_CABECALHO_PX / altura)


def html_cabecalho() -> str:
    """Faixa azul fixa do topo: logo negativa e, sempre junto, o selo de protótipo (ADR-008)."""
    return (
        '<header class="sx-cabecalho">'
        f'<img src="data:image/png;base64,{_base64(CAMINHO_LOGO_NEGATIVA)}" '
        f'alt="{html.escape(TEXTO_ALT_LOGO)}" height="{ALTURA_LOGO_CABECALHO_PX}" style="width:auto">'
        f'<span class="sx-selo-prototipo" role="note">{html.escape(TEXTO_AVISO_PROTOTIPO)}</span>'
        "</header>"
    )
