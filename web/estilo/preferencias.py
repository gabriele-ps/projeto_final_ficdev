"""Preferências de acessibilidade (S20, RF27): tamanho do texto, alto contraste, voz e streaming.

Python puro. A persistência no perfil depende da L12 (issue #84); até lá as escolhas vivem em
`st.session_state` e `st.query_params` (ex.: `?fonte=grande&contraste=1`). Não são dado pessoal.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from estilo.tokens import ESCALA_TEXTO

TAMANHOS_TEXTO: tuple[str, ...] = tuple(ESCALA_TEXTO)
ROTULOS_TAMANHO: dict[str, str] = {"normal": "Normal", "grande": "Grande", "muito_grande": "Muito grande"}


@dataclass(frozen=True)
class PreferenciasAcessibilidade:
    """Escolhas da pessoa. `alto_contraste=None` segue o sistema (`prefers-contrast: more`)."""

    tamanho_texto: str = "normal"
    alto_contraste: bool | None = None
    leitura_automatica: bool = False
    resposta_completa: bool = False

    def __post_init__(self) -> None:
        if self.tamanho_texto not in ESCALA_TEXTO:
            raise ValueError(f"Tamanho de texto desconhecido: {self.tamanho_texto!r}")

    def para_query_params(self) -> dict[str, str]:
        """Parâmetros de URL mínimos: só o que difere do padrão."""
        params: dict[str, str] = {}
        if self.tamanho_texto != "normal":
            params["fonte"] = self.tamanho_texto
        if self.alto_contraste is not None:
            params["contraste"] = "1" if self.alto_contraste else "0"
        if self.leitura_automatica:
            params["voz"] = "1"
        if self.resposta_completa:
            params["completa"] = "1"
        return params

    @classmethod
    def de_query_params(cls, params: Mapping[str, str]) -> PreferenciasAcessibilidade:
        """Lê os parâmetros da URL. Valor inválido vira o padrão: a URL é entrada não confiável."""
        fonte = params.get("fonte", "normal")
        contraste = params.get("contraste")
        return cls(
            tamanho_texto=fonte if fonte in ESCALA_TEXTO else "normal",
            alto_contraste={"1": True, "0": False}.get(contraste) if contraste is not None else None,
            leitura_automatica=params.get("voz") == "1",
            resposta_completa=params.get("completa") == "1",
        )
