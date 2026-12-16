"""Funções puras da entrada (#65): CPF, medidor de senha, código, validação e escape de Markdown.

CPFs de teste: gerados aqui com `digitos_verificadores` a partir de bases fictícias, ou o exemplo
fictício do contrato (schema `Cpf`).
"""

from datetime import UTC, datetime

import pytest
from componentes.codigo import codigo_valido, hora_local, normalizar_codigo, pode_reenviar
from componentes.cpf import cpf_valido, digitos_verificadores, mascarar_cpf, normalizar_cpf
from componentes.senha import avaliar_senha, problemas_senha
from componentes.texto import escapar_markdown
from componentes.validacao import (
    MSG_ACEITE,
    MSG_CPF_INVALIDO,
    MSG_SENHAS_DIFERENTES,
    email_valido,
    validar_cadastro,
    validar_codigo,
    validar_login,
    validar_nova_senha,
)


def gerar_cpf(base: str, com_mascara: bool = False) -> str:
    digitos = base + digitos_verificadores(base)
    return f"{digitos[:3]}.{digitos[3:6]}.{digitos[6:9]}-{digitos[9:]}" if com_mascara else digitos


CPF_CONTRATO = "356.230.123-53"
SENHA_BOA = "Ficticia#Teste2026"


# ------------------------------------------------------------------ CPF
@pytest.mark.parametrize("base", ["356230123", "644837787", "856318743", "790412821"])
@pytest.mark.parametrize("com_mascara", [False, True])
def test_cpf_gerado_e_valido_com_e_sem_mascara(base, com_mascara):
    assert cpf_valido(gerar_cpf(base, com_mascara))


def test_cpf_do_exemplo_do_contrato_e_valido():
    assert digitos_verificadores("356230123") == "53"
    assert cpf_valido(CPF_CONTRATO)
    assert normalizar_cpf(f"  {CPF_CONTRATO} ") == "35623012353"


@pytest.mark.parametrize("digito", "0123456789")
def test_cpf_com_todos_os_digitos_iguais_e_invalido(digito):
    assert not cpf_valido(digito * 11)
    assert not cpf_valido(f"{digito * 3}.{digito * 3}.{digito * 3}-{digito * 2}")


@pytest.mark.parametrize(
    "texto",
    ["356.230.123-54", "35623012354", "35623012", "356230123531", "356-230-123.53", "3562301235a", "", None],
)
def test_cpf_invalido(texto):
    assert not cpf_valido(texto)


def test_digitos_verificadores_exige_nove_digitos():
    with pytest.raises(ValueError):
        digitos_verificadores("12345")


def test_mascara_do_cpf_esconde_inicio_e_verificadores():
    assert mascarar_cpf(CPF_CONTRATO) == "***.230.123-**"
    assert mascarar_cpf("35623012353") == "***.230.123-**"
    assert mascarar_cpf("lixo 123") == "***.***.***-**"
    assert "356" not in mascarar_cpf(CPF_CONTRATO) and "53" not in mascarar_cpf(CPF_CONTRATO)


# ------------------------------------------------------------------ medidor de senha (#259)
def test_senha_forte_atende_todos_os_criterios():
    avaliacao = avaliar_senha(SENHA_BOA)
    assert avaliacao.valida
    assert avaliacao.forca == "Forte"
    assert avaliacao.percentual == 100
    assert [c.como_texto for c in avaliacao.criterios] == [
        "Atendido: 8 caracteres ou mais",
        "Atendido: uma letra maiúscula",
        "Atendido: um número",
        "Atendido: um caractere especial (! @ #)",
    ]


def test_senha_vazia_nao_atende_nada():
    avaliacao = avaliar_senha("")
    assert avaliacao.forca == "Fraca"
    assert avaliacao.percentual == 0
    assert all(c.como_texto.startswith("Falta: ") for c in avaliacao.criterios)


def test_senha_media_lista_o_que_falta_na_ordem_do_wireframe():
    avaliacao = avaliar_senha("SemNumero!")
    assert avaliacao.forca == "Média"
    assert avaliacao.faltando == ["um número"]
    assert avaliacao.criterios[2].como_texto == "Falta: um número"
    assert avaliacao.criterios[0].como_texto == "Atendido: 8 caracteres ou mais"


def test_senha_fraca():
    assert avaliar_senha("abc").forca == "Fraca"


def test_regra_nova_aceita_oito_caracteres():
    assert avaliar_senha("Abcdef1!").valida
    assert validar_nova_senha("Abcdef1!", "Abcdef1!") == {}
    assert problemas_senha("Abcdef1!") == []


@pytest.mark.parametrize(
    ("senha", "mensagem"),
    [
        ("abcdefg1!", "Inclua ao menos uma letra maiúscula."),
        ("Abcdefgh!", "Inclua ao menos um número."),
        ("Abcdefg1", "Inclua ao menos um caractere especial (por exemplo: ! @ # $ %)."),
        ("Abc1!", "Use pelo menos 8 caracteres."),
    ],
)
def test_regra_nova_recusa_com_mensagem_simples(senha, mensagem):
    assert not avaliar_senha(senha).valida
    assert problemas_senha(senha) == [mensagem]
    assert validar_nova_senha(senha, senha) == {"senha": mensagem}


@pytest.mark.parametrize("senha", ["Maria#Segura2026", "Xy#35623012353", "Senha@123", "Mudar@123456"])
def test_nome_cpf_e_senha_comum_nao_reprovam_mais(senha):
    # #259: saíram a recusa de nome/CPF/e-mail e a lista de senhas comuns (a API não tem mais)
    assert avaliar_senha(senha).valida


def test_tela_e_api_aceitam_e_recusam_o_mesmo():
    from seplag_ia.core.seguranca import senhas as api

    amostras = [
        "",
        "Abcdef1!",
        "abcdefg1!",
        "Abcdefgh!",
        "Abcdefg1",
        "Abc1!",
        "A1!" * 50,
        "Ab 1 cdefg",
        "ÁBCDEFG1#",
        "abc",
        SENHA_BOA,
        "Aa1#" * 40,
    ]
    for senha in amostras:
        assert problemas_senha(senha) == api.problemas_senha(senha), senha


# ------------------------------------------------------------------ código
@pytest.mark.parametrize("texto", ["482913", " 482 913 ", "482-913", "4 8 2-9 1 3"])
def test_codigo_colado_com_espacos_e_hifens(texto):
    assert normalizar_codigo(texto) == "482913"
    assert codigo_valido(texto)
    assert validar_codigo(texto) == {}


@pytest.mark.parametrize("texto", ["48291", "4829134", "48291a", "", None])
def test_codigo_invalido(texto):
    assert not codigo_valido(texto)


def test_validar_codigo_invalido_devolve_erro_no_campo():
    assert validar_codigo("12") == {"codigo": "Digite os 6 números do código."}


def test_hora_local_em_cuiaba_e_reenvio():
    assert hora_local("2026-12-12T18:32:00Z") == "14:32"
    antes = datetime(2026, 12, 12, 18, 31, tzinfo=UTC)
    depois = datetime(2026, 12, 12, 18, 33, tzinfo=UTC)
    assert not pode_reenviar("2026-12-12T18:32:00Z", antes)
    assert pode_reenviar("2026-12-12T18:32:00+00:00", depois)


# ------------------------------------------------------------------ validação dos formulários
def test_cadastro_valido_nao_tem_erros():
    assert (
        validar_cadastro("Maria Exemplo", CPF_CONTRATO, "maria@exemplo.gov.br", SENHA_BOA, SENHA_BOA, True)
        == {}
    )


def test_cadastro_com_tudo_errado_na_ordem_do_formulario():
    erros = validar_cadastro("M", "111.111.111-11", "sem-arroba", "curta", "outra", False)
    assert list(erros) == ["nome", "cpf", "email", "senha", "senha2", "aceite"]
    assert erros["cpf"] == MSG_CPF_INVALIDO
    assert erros["senha2"] == MSG_SENHAS_DIFERENTES
    assert erros["aceite"] == MSG_ACEITE
    assert erros["senha"] == "Use pelo menos 8 caracteres. Inclua ao menos uma letra maiúscula. " + (
        "Inclua ao menos um número. Inclua ao menos um caractere especial (por exemplo: ! @ # $ %)."
    )


def test_cadastro_sem_cpf_pede_o_cpf():
    assert validar_cadastro("Maria", "", "m@exemplo.gov.br", SENHA_BOA, SENHA_BOA, True) == {
        "cpf": "Digite seu CPF."
    }


def test_nova_senha_longa_demais_e_sem_senha():
    assert "no máximo 128" in validar_nova_senha("Aa1#" * 40, "Aa1#" * 40)["senha"]
    assert validar_nova_senha("", "") == {"senha": "Crie uma senha."}


def test_login_e_email():
    assert validar_login("", "") == {"login": "Digite seu CPF ou e-mail.", "senha": "Digite sua senha."}
    assert validar_login("maria@exemplo.gov.br", "x") == {}
    assert email_valido("maria@exemplo.gov.br")
    assert not email_valido("maria@exemplo")


# ------------------------------------------------------------------ Markdown
def test_escapar_markdown_neutraliza_link_icone_e_cor():
    escapado = escapar_markdown("[clique](http://x) :material/home: :red[alerta] **forte**")
    for trecho in ("\\[", "\\(", "\\:", "\\*"):
        assert trecho in escapado
    assert escapar_markdown(None) == ""
