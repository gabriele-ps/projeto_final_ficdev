"""Prompts versionados (``.md`` com cabeçalho YAML) e o carregador; formato em ``docs/ia/prompts.md``."""

from seplag_ia.ia.prompts.carregador import (
    CabecalhoPrompt,
    ErroPrompt,
    PromptCarregado,
    carregar_prompt,
    listar_versoes,
)

__all__ = ["CabecalhoPrompt", "ErroPrompt", "PromptCarregado", "carregar_prompt", "listar_versoes"]
