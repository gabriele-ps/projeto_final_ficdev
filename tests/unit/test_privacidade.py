"""Testes de core.privacidade.mascarar (dados fictícios)."""

import time

import pytest

from seplag_ia.core.privacidade import (
    MARCADOR_CPF,
    MARCADOR_EMAIL,
    MARCADOR_MATRICULA,
    MARCADOR_NOME,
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
    ("texto", "esperado"),
    [
        ("matrícula 123456", f"matrícula {MARCADOR_MATRICULA}"),
        ("Matricula: 123456-7.", f"Matricula: {MARCADOR_MATRICULA}."),
        ("Matrícula funcional nº 123456 ok", f"Matrícula funcional nº {MARCADOR_MATRICULA} ok"),
        ("MATRÍCULA N. 1234560010", f"MATRÍCULA N. {MARCADOR_MATRICULA}"),  # antiga, 10 dígitos
        ("matr. 12.345-6", f"matr. {MARCADOR_MATRICULA}"),
        ("mat.: 987654", f"mat.: {MARCADOR_MATRICULA}"),
    ],
)
def test_mascara_matricula_com_rotulo(texto, esperado):
    assert mascarar(texto) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "matrícula a ser informada",
        "usuário: matrícula funcional e senha",
        "sou o 1234",  # número solto sem rótulo não é matrícula (falso negativo documentado)
        "em 12/03/2026, valor R$ 1.234,56, processo 2026/000123",
        "matrícula 12",  # curto demais
    ],
)
def test_nao_mascara_numero_sem_rotulo_de_matricula(texto):
    assert mascarar(texto) == texto


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("Nome: Maria da Silva Fictícia", f"Nome: {MARCADOR_NOME}"),
        ("nome completo: JOANA DOS TESTES", f"nome completo: {MARCADOR_NOME}"),
        ("meu nome é Pedro Exemplo.", f"meu nome é {MARCADOR_NOME}."),
        ("me chamo Ana", f"me chamo {MARCADOR_NOME}"),
        ("falei com o Sr. João Teste ontem", f"falei com o Sr. {MARCADOR_NOME} ontem"),
        ("a Sra. Ana Exemplo e a Dra. Lia Teste", f"a Sra. {MARCADOR_NOME} e a Dra. {MARCADOR_NOME}"),
        ("a servidora Joana Exemplo pediu", f"a servidora {MARCADOR_NOME} pediu"),
        ("minha colega Rita de Souza Teste", f"minha colega {MARCADOR_NOME}"),
        ("meu chefe Carlos Ficticio negou", f"meu chefe {MARCADOR_NOME} negou"),
        ("minha supervisora Bia Teste", f"minha supervisora {MARCADOR_NOME}"),
        ("o senhor José Exemplo", f"o senhor {MARCADOR_NOME}"),
        ("Nome:Maria Teste", f"Nome:{MARCADOR_NOME}"),
        ("Nome:\nMaria Teste", f"Nome:\n{MARCADOR_NOME}"),
        ("Sr.João Teste", f"Sr.{MARCADOR_NOME}"),
        ("Nome do servidor: Ana Ficticia", f"Nome do servidor: {MARCADOR_NOME}"),
        ("Nome da solicitante: Bia Teste", f"Nome da solicitante: {MARCADOR_NOME}"),
    ],
)
def test_mascara_nome_depois_de_marcador(texto, esperado):
    assert mascarar(texto) == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "Secretaria de Estado de Planejamento e Gestão",
        "Portal do Servidor",
        "sou servidor público efetivo",
        "servidor Efetivo da SEPLAG",  # palavra da lista de exceções
        "o servidor SEPLAG-MT",
        "servidor Estatutário",
        "meu gestor Imediato",
        "o servidor SEAD",
        "SERVIDORA",
        "falei com Maria Exemplo",  # sem marcador: falso negativo documentado
        "O nome de cada campo deve ter de 1 a 64 caracteres.",
        "Informe a matrícula",
    ],
)
def test_nao_mascara_capitalizadas_sem_marcador(texto):
    assert mascarar(texto) == texto


def test_nome_longo_mascara_no_maximo_cinco_palavras():
    saida = mascarar("Nome: Ana Bia Cida Dora Eva Fia")
    assert saida == f"Nome: {MARCADOR_NOME} Fia"


def test_todas_as_categorias_no_mesmo_texto():
    saida = mascarar("Sr. Paulo Teste, matrícula 123456, CPF 111.222.333-44, a@b.com, (65) 3613-1234")
    assert saida == (
        f"Sr. {MARCADOR_NOME}, matrícula {MARCADOR_MATRICULA}, CPF {MARCADOR_CPF}, "
        f"{MARCADOR_EMAIL}, {MARCADOR_TELEFONE}"
    )


@pytest.mark.parametrize(
    "texto",
    [
        "Nome: " + "Ab " * 30_000,
        "colega " * 30_000,
        "matrícula " + "1." * 30_000,
        "Sr. " + "Aaaa-" * 30_000,
    ],
)
def test_nome_e_matricula_sem_backtracking(texto):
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


# --- #270: UUID não é dado pessoal -----------------------------------------


def test_uuid_sai_intacto_mesmo_com_trecho_parecido_com_telefone() -> None:
    uid = "4c516555-4305-463b-a681-69d7c4054bcb"
    assert mascarar(f"solicitacao_id={uid}") == f"solicitacao_id={uid}"


def test_uuid_maiusculo_e_varios_uuids_ficam_intactos() -> None:
    a = "4C516555-4305-463B-A681-69D7C4054BCB"
    b = "11111111-2222-3333-4444-555555555555"
    assert mascarar(f"{a} -> {b}") == f"{a} -> {b}"


def test_pii_ao_lado_de_uuid_continua_mascarada() -> None:
    uid = "4c516555-4305-463b-a681-69d7c4054bcb"
    saida = mascarar(f"id {uid} tel (65) 99999-8888 cpf 123.456.789-09")
    assert uid in saida
    assert "[TELEFONE]" in saida and "[CPF]" in saida
    assert "99999-8888" not in saida and "123.456.789-09" not in saida


def test_telefone_com_hifens_que_nao_forma_uuid_ainda_e_mascarado() -> None:
    assert mascarar("ligue 65 99999-8888") == "ligue [TELEFONE]"


@pytest.mark.parametrize(
    "texto",
    [
        "req-4c516555-4305-463b-a681-69d7c4054bcb",
        "id=4c516555-4305-463b-a681-69d7c4054bcb;",
        "(4c516555-4305-463b-a681-69d7c4054bcb)",
    ],
)
def test_uuid_com_prefixo_ou_pontuacao_fica_intacto(texto: str) -> None:
    assert mascarar(texto) == texto
