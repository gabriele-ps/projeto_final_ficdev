"""Política de senha forte (RNF-SEG-01) e hash com scrypt (RNF-SEG-02).

Política (docs/01 §6.1, RNF-SEG-01): ao menos 12 caracteres, com maiúscula, minúscula,
dígito e símbolo; recusada se estiver na lista de senhas comuns ou se contiver o nome,
o CPF ou o e-mail. O máximo de 128 caracteres vem do schema ``Senha`` do contrato.

Hash (RNF-SEG-02): ``hashlib.scrypt`` com n=2**14, r=8, p=1, salt de 16 bytes e chave de
32 bytes. Formato com versão, autodescritivo::

    scrypt$v1$n=16384,r=8,p=1$<salt base64>$<hash base64>

A verificação usa ``hmac.compare_digest``. :func:`precisa_rehash` diz quando o hash foi
gerado com parâmetros antigos (refazer no próximo login com senha correta).
A senha passa por NFKC antes do hash (a mesma senha digitada em teclados diferentes
gera o mesmo hash).
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import secrets
import unicodedata
from dataclasses import dataclass

from seplag_ia.core.seguranca.cpf import normalizar_cpf

TAMANHO_MINIMO = 12
TAMANHO_MAXIMO = 128

ALGORITMO = "scrypt"
VERSAO = "v1"
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
TAMANHO_SALT = 16
TAMANHO_HASH = 32
# Limites ao ler um hash guardado: um valor adulterado no banco não vira DoS. No pior caso
# (n=2**16, r=8, p=2) o scrypt usa ~64 MiB; os atuais (n=2**14) usam ~16 MiB.
_N_MAXIMO = 2**16
_R_MAXIMO = 8
_P_MAXIMO = 2
_FOLGA_MAXMEM = 1024 * 1024


def _maxmem(params: ParametrosScrypt) -> int:
    """Memória exigida pelo scrypt (128·r·(n+p+2) bytes) mais uma folga de 1 MiB."""
    return 128 * params.r * (params.n + params.p + 2) + _FOLGA_MAXMEM


# Lista pequena e embutida (top de vazamentos + variações locais). Comparação sem
# acento e sem diferenciar maiúsculas, também só com as letras e com "leet" desfeito
# (ver _variantes): "Senha@123456" é o padrão mais comum de senha "forte" fraca.
SENHAS_COMUNS: frozenset[str] = frozenset(
    {
        "123456",
        "12345678",
        "123456789",
        "1234567890",
        "123123123",
        "qwerty",
        "qwertyuiop",
        "asdfgh",
        "password",
        "passw0rd",
        "senha",
        "minhasenha",
        "senhaforte",
        "mudar",
        "mudarsenha",
        "trocar",
        "admin",
        "administrador",
        "root",
        "teste",
        "abc",
        "abcdef",
        "iloveyou",
        "welcome",
        "letmein",
        "dragon",
        "monkey",
        "football",
        "futebol",
        "flamengo",
        "corinthians",
        "palmeiras",
        "brasil",
        "mato",
        "matogrosso",
        "cuiaba",
        "seplag",
        "seplagmt",
        "governo",
        "servidor",
        "deus",
        "jesus",
        "amor",
        "sol",
    }
)

MSG_TAMANHO = "Use pelo menos 12 caracteres."
MSG_TAMANHO_MAXIMO = "Use no máximo 128 caracteres."
MSG_MAIUSCULA = "Inclua ao menos uma letra maiúscula."
MSG_MINUSCULA = "Inclua ao menos uma letra minúscula."
MSG_DIGITO = "Inclua ao menos um número."
MSG_SIMBOLO = "Inclua ao menos um símbolo (por exemplo: ! @ # $ %)."
MSG_COMUM = "Esta senha é muito comum. Escolha outra."
MSG_DADOS_PESSOAIS = "A senha não pode conter seu nome, CPF ou e-mail."


def _sem_acento(texto: str) -> str:
    decomposto = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in decomposto if not unicodedata.combining(c)).casefold()


_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "@": "a", "$": "s", "5": "s", "7": "t"})


def _so_letras(texto: str) -> str:
    return "".join(c for c in texto if c.isalpha())


def _variantes(senha: str) -> set[str]:
    """Formas da senha comparadas com a lista: inteira, só letras e com "leet" desfeito.

    Ex.: ``Senha@123456`` → ``senha``; ``S3nh@F0rt3!!`` → ``senhaforte``;
    ``P@ssw0rd!2026`` (sem o sufixo de números/símbolos) → ``password``.
    """
    normalizada = _sem_acento(senha)
    sem_sufixo = normalizada.rstrip("0123456789!#%&*()-_=+.,;:?/|~^ ")
    return {
        normalizada,
        _so_letras(normalizada),
        _so_letras(normalizada.translate(_LEET)),
        _so_letras(sem_sufixo.translate(_LEET)),
    }


def _contem_dado_pessoal(senha: str, nome: str, cpf: str, email: str) -> bool:
    alvo = _sem_acento(senha)
    partes_nome = [p for p in _sem_acento(nome).split() if len(p) >= 3]
    if any(p in alvo for p in partes_nome):
        return True
    cpf_digitos = normalizar_cpf(cpf)
    if len(cpf_digitos) == 11 and cpf_digitos in normalizar_cpf(senha):
        return True
    email_norm = _sem_acento(email.strip())
    local = email_norm.split("@", 1)[0]
    return bool(email_norm) and (email_norm in alvo or (len(local) >= 3 and local in alvo))


def problemas_senha(senha: str, *, nome: str = "", cpf: str = "", email: str = "") -> list[str]:
    """Lista as regras da RNF-SEG-01 que ``senha`` não cumpre (vazia = senha aceita).

    As mensagens são fixas, em linguagem simples, e nunca repetem a senha nem os dados.
    """
    problemas: list[str] = []
    if len(senha) < TAMANHO_MINIMO:
        problemas.append(MSG_TAMANHO)
    if len(senha) > TAMANHO_MAXIMO:
        problemas.append(MSG_TAMANHO_MAXIMO)
    if not any(c.isupper() for c in senha):
        problemas.append(MSG_MAIUSCULA)
    if not any(c.islower() for c in senha):
        problemas.append(MSG_MINUSCULA)
    if not any(c.isdigit() for c in senha):
        problemas.append(MSG_DIGITO)
    if not any(not c.isalnum() and not c.isspace() for c in senha):
        problemas.append(MSG_SIMBOLO)
    if _variantes(senha) & SENHAS_COMUNS:
        problemas.append(MSG_COMUM)
    if _contem_dado_pessoal(senha, nome, cpf, email):
        problemas.append(MSG_DADOS_PESSOAIS)
    return problemas


@dataclass(frozen=True)
class ParametrosScrypt:
    """Parâmetros do scrypt gravados no hash."""

    n: int = SCRYPT_N
    r: int = SCRYPT_R
    p: int = SCRYPT_P


PARAMETROS_ATUAIS = ParametrosScrypt()


def _b64(dados: bytes) -> str:
    return base64.b64encode(dados).decode("ascii")


def _derivar(senha: str, salt: bytes, params: ParametrosScrypt, tamanho: int) -> bytes:
    return hashlib.scrypt(
        unicodedata.normalize("NFKC", senha).encode("utf-8"),
        salt=salt,
        n=params.n,
        r=params.r,
        p=params.p,
        maxmem=_maxmem(params),
        dklen=tamanho,
    )


def gerar_hash(senha: str, params: ParametrosScrypt = PARAMETROS_ATUAIS) -> str:
    """Hash scrypt com salt aleatório de 16 bytes, no formato versionado do módulo."""
    salt = secrets.token_bytes(TAMANHO_SALT)
    derivado = _derivar(senha, salt, params, TAMANHO_HASH)
    return f"{ALGORITMO}${VERSAO}$n={params.n},r={params.r},p={params.p}${_b64(salt)}${_b64(derivado)}"


@dataclass(frozen=True)
class _HashLido:
    versao: str
    params: ParametrosScrypt
    salt: bytes
    derivado: bytes


def _ler_hash(hash_guardado: str) -> _HashLido | None:
    try:
        algoritmo, versao, params_txt, salt_b64, hash_b64 = hash_guardado.split("$")
        if algoritmo != ALGORITMO or versao != VERSAO:
            return None
        valores = dict(item.split("=", 1) for item in params_txt.split(","))
        params = ParametrosScrypt(n=int(valores["n"]), r=int(valores["r"]), p=int(valores["p"]))
        salt = base64.b64decode(salt_b64, validate=True)
        derivado = base64.b64decode(hash_b64, validate=True)
    except (ValueError, KeyError, binascii.Error):
        return None
    n_potencia_de_2 = params.n > 1 and params.n & (params.n - 1) == 0
    if not (n_potencia_de_2 and params.n <= _N_MAXIMO and 1 <= params.r <= _R_MAXIMO):
        return None
    if not (1 <= params.p <= _P_MAXIMO and len(salt) >= TAMANHO_SALT and len(derivado) >= 16):
        return None
    return _HashLido(versao, params, salt, derivado)


def verificar_senha(senha: str, hash_guardado: str | None) -> bool:
    """``True`` se ``senha`` corresponde a ``hash_guardado`` (comparação em tempo constante).

    Hash ``None`` (convidado sem senha), malformado ou de formato desconhecido devolve ``False``
    (nunca levanta).
    """
    if not isinstance(hash_guardado, str) or not isinstance(senha, str):
        return False
    lido = _ler_hash(hash_guardado)
    if lido is None or len(senha) > TAMANHO_MAXIMO:
        return False
    try:
        calculado = _derivar(senha, lido.salt, lido.params, len(lido.derivado))
    except ValueError:  # parâmetros que o OpenSSL recusa (memória, combinação inválida)
        return False
    return hmac.compare_digest(calculado, lido.derivado)


def precisa_rehash(hash_guardado: str, params: ParametrosScrypt = PARAMETROS_ATUAIS) -> bool:
    """``True`` se o hash usa versão, parâmetros ou tamanhos diferentes dos atuais."""
    lido = _ler_hash(hash_guardado)
    if lido is None:
        return True
    return (
        lido.versao != VERSAO
        or lido.params != params
        or len(lido.salt) != TAMANHO_SALT
        or len(lido.derivado) != TAMANHO_HASH
    )


_hash_ficticio: str | None = None


def hash_ficticio() -> str:
    """Hash de uma senha aleatória, para verificar quando o usuário não existe.

    Faz o login gastar o mesmo tempo de scrypt com ou sem conta (evita enumeração por tempo).
    """
    global _hash_ficticio
    if _hash_ficticio is None:
        _hash_ficticio = gerar_hash(secrets.token_urlsafe(24))
    return _hash_ficticio
