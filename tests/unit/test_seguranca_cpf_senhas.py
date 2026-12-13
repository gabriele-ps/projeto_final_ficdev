"""Issue #26: CPF, política de senha (RNF-SEG-01), scrypt (RNF-SEG-02) e códigos por e-mail.

Dados fictícios: CPFs gerados aqui a partir de bases arbitrárias (dígitos calculados).
"""

import base64

import pytest
from apoio_auth import SENHA_FORTE, gerar_cpf

from seplag_ia.core.seguranca import senhas
from seplag_ia.core.seguranca.codigos import codigo_confere, gerar_codigo, hmac_codigo
from seplag_ia.core.seguranca.cpf import cpf_valido, normalizar_cpf
from seplag_ia.core.seguranca.senhas import (
    MSG_COMUM,
    MSG_DADOS_PESSOAIS,
    MSG_DIGITO,
    MSG_MAIUSCULA,
    MSG_MINUSCULA,
    MSG_SIMBOLO,
    MSG_TAMANHO,
    MSG_TAMANHO_MAXIMO,
    ParametrosScrypt,
    gerar_hash,
    hash_ficticio,
    precisa_rehash,
    problemas_senha,
    verificar_senha,
)

CPF = gerar_cpf("529982247")
SENHA_BOA = SENHA_FORTE


# ------------------------------------------------------------------ CPF
@pytest.mark.parametrize("base", ["529982247", "111444777", "000000001", "987654321"])
def test_cpf_valido_com_e_sem_mascara(base):
    cpf = gerar_cpf(base)
    formatado = f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"
    assert cpf_valido(cpf)
    assert cpf_valido(formatado)
    assert normalizar_cpf(formatado) == cpf


@pytest.mark.parametrize("digito", "0123456789")
def test_cpf_sequencia_repetida_e_rejeitada(digito):
    assert not cpf_valido(digito * 11)


def test_cpf_digito_verificador_errado():
    errado = CPF[:10] + str((int(CPF[10]) + 1) % 10)
    assert not cpf_valido(errado)
    errado1 = CPF[:9] + str((int(CPF[9]) + 1) % 10) + CPF[10]
    assert not cpf_valido(errado1)


@pytest.mark.parametrize(
    "entrada",
    [
        "",
        "123",
        CPF + "0",
        CPF[:10],
        "529.982.247",
        "529-982-247.25",
        "abc.def.ghi-jk",
        "５２９９８２２４７２５",
        None,
        52998224725,
    ],
)
def test_cpf_formatos_invalidos(entrada):
    assert not cpf_valido(entrada)


# ------------------------------------------------------------------ política de senha
def test_senha_forte_aceita():
    assert problemas_senha(SENHA_BOA, nome="Maria Fictícia", cpf=CPF, email="maria@exemplo.gov.br") == []


@pytest.mark.parametrize(
    ("senha", "mensagem"),
    [
        ("Ab1!efghijk", MSG_TAMANHO),  # 11 caracteres
        ("abcdefgh1!xyz", MSG_MAIUSCULA),
        ("ABCDEFGH1!XYZ", MSG_MINUSCULA),
        ("Abcdefghij!xyz", MSG_DIGITO),
        ("Abcdefghij1xyz", MSG_SIMBOLO),
        ("Abcdefghij1 xyz", MSG_SIMBOLO),  # espaço não conta como símbolo
        ("A" * 60 + "b" * 60 + "1!" * 5, MSG_TAMANHO_MAXIMO),
    ],
)
def test_senha_regras_de_composicao(senha, mensagem):
    assert mensagem in problemas_senha(senha)


def test_senha_de_12_caracteres_exatos_e_aceita():
    assert problemas_senha("Xq7!mZ2#pL9k") == []


@pytest.mark.parametrize(
    "senha",
    ["Senha@1234567", "P@ssw0rd!2026", "Seplag#2026mt", "Qwerty!123456", "Flamengo#2026", "S3nh@F0rt3!!!"],
)
def test_senha_comum_e_rejeitada(senha):
    assert MSG_COMUM in problemas_senha(senha)


@pytest.mark.parametrize(
    "senha",
    [
        "Maria#2026xyzw",  # primeiro nome
        "Xyz!ficticia99",  # sobrenome com acento removido
        f"Xx!{CPF}",  # CPF só dígitos
        f"Xx!{CPF[:3]}.{CPF[3:6]}.{CPF[6:9]}-{CPF[9:]}",  # CPF formatado
        "Maria.Silva@exemplo.gov.br1",  # e-mail inteiro
        "MARIA.SILVA#2026",  # parte local do e-mail, sem diferenciar maiúsculas
    ],
)
def test_senha_com_dado_pessoal_e_rejeitada(senha):
    problemas = problemas_senha(senha, nome="Maria Fictícia", cpf=CPF, email="maria.silva@exemplo.gov.br")
    assert MSG_DADOS_PESSOAIS in problemas


def test_partes_curtas_do_nome_nao_bloqueiam():
    # "da", "de" e nomes de 2 letras não contam (falso positivo demais).
    assert problemas_senha("Xq7!mZ2#daL9k", nome="Li da Costa") == []


def test_mensagens_de_senha_nunca_repetem_a_senha():
    senha = "Maria#2026xyzw"
    for mensagem in problemas_senha(senha, nome="Maria", cpf=CPF, email="maria@exemplo.gov.br"):
        assert senha not in mensagem and "Maria" not in mensagem


# ------------------------------------------------------------------ scrypt
def test_hash_tem_formato_versionado_e_parametros_da_rnf():
    h = gerar_hash(SENHA_BOA)
    algoritmo, versao, params, salt, derivado = h.split("$")
    assert (algoritmo, versao, params) == ("scrypt", "v1", "n=16384,r=8,p=1")
    assert len(base64.b64decode(salt)) == 16
    assert len(base64.b64decode(derivado)) == 32
    assert SENHA_BOA not in h


def test_mesma_senha_gera_hashes_diferentes_e_ambos_verificam():
    h1, h2 = gerar_hash(SENHA_BOA), gerar_hash(SENHA_BOA)
    assert h1 != h2
    assert verificar_senha(SENHA_BOA, h1) and verificar_senha(SENHA_BOA, h2)


def test_senha_errada_nao_verifica():
    h = gerar_hash(SENHA_BOA)
    assert not verificar_senha(SENHA_BOA + "x", h)
    assert not verificar_senha(SENHA_BOA.lower(), h)
    assert not verificar_senha("", h)


def test_nfkc_mesma_senha_em_formas_unicode_diferentes():
    composta, decomposta = "Café-Forte#2026", "Café-Forte#2026"
    assert verificar_senha(decomposta, gerar_hash(composta))


@pytest.mark.parametrize(
    "malformado",
    [
        "",
        "texto",
        "bcrypt$v1$n=16384,r=8,p=1$AAAA$AAAA",
        "scrypt$v2$n=16384,r=8,p=1$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        "scrypt$v1$n=16384,r=8$AAAAAAAAAAAAAAAAAAAAAA==$AAAA",
        "scrypt$v1$n=abc,r=8,p=1$AAAAAAAAAAAAAAAAAAAAAA==$AAAA",
        "scrypt$v1$n=16384,r=8,p=1$%%%$AAAA",
        "scrypt$v1$n=1000,r=8,p=1$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAA==",  # n não é potência de 2
        "scrypt$v1$n=1073741824,r=8,p=1$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAA==",  # n gigante (DoS)
        "scrypt$v1$n=16384,r=8,p=99$AAAAAAAAAAAAAAAAAAAAAA==$AAAAAAAAAAAAAAAAAAAAAA==",
        "scrypt$v1$n=16384,r=8,p=1$AAAA$AAAAAAAAAAAAAAAAAAAAAA==",  # salt curto
    ],
)
def test_hash_malformado_nao_verifica_e_pede_rehash(malformado):
    assert not verificar_senha(SENHA_BOA, malformado)
    assert precisa_rehash(malformado)


def test_senha_acima_do_maximo_nao_verifica():
    assert not verificar_senha("A" * 129, gerar_hash("A" * 128))


def test_precisa_rehash_por_parametros():
    atual = gerar_hash(SENHA_BOA)
    antigo = gerar_hash(SENHA_BOA, ParametrosScrypt(n=2**12, r=8, p=1))
    assert not precisa_rehash(atual)
    assert precisa_rehash(antigo)
    assert verificar_senha(SENHA_BOA, antigo)  # parâmetros antigos ainda verificam


def test_hash_ficticio_e_estavel_e_nao_aceita_senha_qualquer():
    assert hash_ficticio() == hash_ficticio()
    assert not verificar_senha(SENHA_BOA, hash_ficticio())


def test_verificacao_usa_compare_digest(monkeypatch):
    chamadas = []
    original = senhas.hmac.compare_digest

    def espiao(a, b):
        chamadas.append(1)
        return original(a, b)

    monkeypatch.setattr(senhas.hmac, "compare_digest", espiao)
    verificar_senha(SENHA_BOA, gerar_hash(SENHA_BOA))
    assert chamadas


# ------------------------------------------------------------------ códigos
def test_codigo_tem_6_digitos_e_varia():
    codigos = {gerar_codigo() for _ in range(200)}
    assert all(len(c) == 6 and c.isdigit() for c in codigos)
    assert len(codigos) > 150


def test_hmac_do_codigo_depende_do_desafio_e_da_chave():
    chave = b"k" * 32
    assert hmac_codigo(chave, "d1", "123456") != hmac_codigo(chave, "d2", "123456")
    assert hmac_codigo(chave, "d1", "123456") != hmac_codigo(b"j" * 32, "d1", "123456")
    esperado = hmac_codigo(chave, "d1", "123456")
    assert codigo_confere(chave, "d1", "123456", esperado)
    assert not codigo_confere(chave, "d1", "123457", esperado)
    assert "123456" not in esperado


def test_scrypt_n_2_16_r_8_verifica_com_maxmem_calculado():
    params = ParametrosScrypt(n=2**16, r=8, p=1)  # ~64 MiB: acima do padrão do OpenSSL (32 MiB)
    h = gerar_hash(SENHA_BOA, params)
    assert verificar_senha(SENHA_BOA, h)
    assert not verificar_senha(SENHA_BOA + "x", h)
    assert precisa_rehash(h)


@pytest.mark.parametrize(("n", "r", "p"), [(2**17, 8, 1), (2**17, 16, 1), (2**16, 16, 1), (2**14, 8, 3)])
def test_scrypt_acima_dos_limites_de_leitura_nao_verifica_e_nao_levanta(n, r, p):
    salt = base64.b64encode(b"s" * 16).decode()
    derivado = base64.b64encode(b"h" * 32).decode()
    assert verificar_senha(SENHA_BOA, f"scrypt$v1$n={n},r={r},p={p}${salt}${derivado}") is False


def test_scrypt_que_o_openssl_recusa_vira_false(monkeypatch):
    h = gerar_hash(SENHA_BOA)

    def recusa(*args, **kwargs):
        raise ValueError("memory limit exceeded")

    monkeypatch.setattr(senhas.hashlib, "scrypt", recusa)
    assert verificar_senha(SENHA_BOA, h) is False


@pytest.mark.parametrize("hash_guardado", [None, 123, b"scrypt$v1"])
def test_hash_ausente_ou_de_tipo_errado_nao_verifica(hash_guardado):
    assert verificar_senha(SENHA_BOA, hash_guardado) is False


def test_maxmem_cobre_o_custo_do_scrypt():
    params = ParametrosScrypt(n=2**16, r=8, p=2)
    assert senhas._maxmem(params) >= 128 * 8 * (2**16 + 2 + 2)
