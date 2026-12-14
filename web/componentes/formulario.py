"""Rótulos de campo e resumo de erros de formulário (AC-05, AC-21). Python puro."""

from __future__ import annotations

from collections.abc import Sequence


def rotulo_campo(
    texto: str, erro: str | None = None, opcional: bool = False, ajuda: str | None = None
) -> str:
    """Monta o rótulo de um campo com ajuda, marca de opcional e erro dentro do próprio rótulo.

    O leitor de tela lê o rótulo ao chegar no campo; por isso o erro e a ajuda ficam nele e não só
    em `help=` ou em texto separado. Com erro, ele vem ANTES da ajuda (wireframes §1.4), porque é o
    que a pessoa precisa ouvir primeiro: texto, (opcional), — erro: mensagem, (ajuda).
    Sem erro: texto, (ajuda), (opcional) — o "(opcional)" fecha o rótulo (AC-21).
    Ex.: `rotulo_campo("CPF", erro="este CPF não é válido", ajuda="só números")`
    -> "CPF — erro: este CPF não é válido (só números)". `ValueError` se `texto` for vazio.
    """
    base = texto.strip()
    if not base:
        raise ValueError("O rótulo do campo não pode ser vazio.")
    dica = f" ({ajuda.strip()})" if ajuda and ajuda.strip() else ""
    marca = " (opcional)" if opcional else ""
    if erro and erro.strip():
        return f"{base}{marca} — erro: {erro.strip()}{dica}"
    return f"{base}{dica}{marca}"


def resumo_erros(erros: Sequence[str]) -> str:
    """Frase de resumo de erros para mostrar ANTES do formulário. Vazio se não houver erro.

    `erros` são os nomes dos campos com problema, na ordem do formulário (repetidos contam uma vez).
    Ex.: ["CPF", "Senha"] -> "Confira 2 campos: CPF, Senha."
    """
    campos = list(dict.fromkeys(e.strip() for e in erros if e and e.strip()))
    if not campos:
        return ""
    palavra = "campo" if len(campos) == 1 else "campos"
    return f"Confira {len(campos)} {palavra}: {', '.join(campos)}."
