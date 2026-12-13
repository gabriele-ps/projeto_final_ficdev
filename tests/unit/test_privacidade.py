"""Testes de core.privacidade.mascarar (dados fictícios)."""

import time

import pytest

from seplag_ia.core.privacidade import (
    MARCADOR_CPF,
    MARCADOR_EMAIL,
    MARCADOR_TELEFONE,
    email_parcial,
    mascarar,
)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("CPF 123.456.789-09 ok", f"CPF {MARCADOR_CPF} ok"),
        ("cpf 12345678909", f"cpf {MARCADOR_CPF}"),
        ("cpf 123456789-09", f"cpf {MARCADOR_CPF}"),
        ("mail fulano.teste@exemplo.gov.br.", f"mail {MARCADOR_EMAIL}."),
        ("tel (65) 99999-1234", f"tel {MARCADOR_TELEFONE}"),
        ("tel 65 3613-1234", f"tel {MARCADOR_TELEFONE}"),
        ("tel +55 65 99999-1234", f"tel {MARCADOR_TELEFONE}"),
        ("tel 6536131234", f"tel {MARCADOR_TELEFONE}"),
    ],
)
def test_mascara_pii(texto, esperado):
    assert mascarar(texto) == esperado


@pytest.mark.parametrize(
    "texto",
    ["", "protocolo SEPLAG-2026-000123", "versão 0.0.1", "prazo de 30 dias", "ano 2026"],
)
def test_nao_altera_texto_sem_pii(texto):
    assert mascarar(texto) == texto


def test_varios_dados_no_mesmo_texto():
    saida = mascarar("a@b.com e 111.222.333-44 e (65) 3613-1234")
    assert saida == f"{MARCADOR_EMAIL} e {MARCADOR_CPF} e {MARCADOR_TELEFONE}"


def test_entrada_longa_sem_backtracking():
    texto = "a" * 50_000 + "@" + "b." * 20_000
    inicio = time.perf_counter()
    mascarar(texto)
    assert time.perf_counter() - inicio < 1.0


@pytest.mark.parametrize(
    ("email", "esperado"),
    [
        ("maria.ficticia@exemplo.gov.br", "m***@exemplo.gov.br"),
        ("  Ana@exemplo.gov.br ", "A***@exemplo.gov.br"),
        ("sem-arroba", "***"),
        ("@exemplo.gov.br", "***"),
        ("ana@", "***"),
        ("", "***"),
    ],
)
def test_email_parcial(email, esperado):
    assert email_parcial(email) == esperado
