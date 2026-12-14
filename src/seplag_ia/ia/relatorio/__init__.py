"""Minuta do relatório gerencial com validador de números (RF08, docs/01 §8.4).

Veja ``docs/ia/relatorio.md``.
"""

from seplag_ia.ia.relatorio.minuta import SECOES, MinutaGerencial, gerar_minuta_gerencial, secoes_ausentes
from seplag_ia.ia.relatorio.validador import numeros_do_texto, numeros_fora_do_snapshot, versao_dos_dados

__all__ = [
    "SECOES",
    "MinutaGerencial",
    "gerar_minuta_gerencial",
    "numeros_do_texto",
    "numeros_fora_do_snapshot",
    "secoes_ausentes",
    "versao_dos_dados",
]
