"""Apoio dos testes da #26: CPFs fictícios e constantes (não é módulo de teste)."""


def gerar_cpf(base: str) -> str:
    """CPF fictício com dígitos verificadores válidos a partir de 9 dígitos arbitrários."""

    def dv(parcial: str) -> str:
        peso = len(parcial) + 1
        resto = sum(int(d) * (peso - i) for i, d in enumerate(parcial)) % 11
        return "0" if resto < 2 else str(11 - resto)

    d1 = dv(base)
    return base + d1 + dv(base + d1)


def formatar_cpf(cpf: str) -> str:
    return f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"


# Chaves fictícias, só para testes (≥ 32 bytes); não são segredo.
CHAVE_JWT_TESTE = b"chave-ficticia-de-teste-" + b"0" * 16
CHAVE_CODIGOS_TESTE = b"chave-codigos-ficticia-" + b"0" * 16
SENHA_FORTE = "Ipe-Amarelo#Cuiab4"
