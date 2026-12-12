"""Garante a estrutura de subpacotes de seplag_ia prevista na arquitetura (#6)."""

import importlib

import pytest

SUBPACOTES = ["api", "core", "dominio", "notificacoes", "dados", "ia"]


@pytest.mark.parametrize("nome", SUBPACOTES)
def test_subpacote_importa_e_tem_docstring(nome):
    modulo = importlib.import_module(f"seplag_ia.{nome}")
    assert modulo.__doc__
    assert modulo.__doc__.strip()
