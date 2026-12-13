"""Erros de domínio com mapeamento para HTTP (RFC 7807).

O domínio lança subclasses de :class:`ErroDominio`; a API converte em
``application/problem+json`` sem que o domínio conheça HTTP além do status.
A mensagem (``detail``) deve ser acionável e **sem dado pessoal**.
"""

from __future__ import annotations

from typing import Any, ClassVar


class ErroDominio(Exception):
    """Base dos erros de regra de negócio.

    Atributos de classe:
        status: código HTTP correspondente.
        tipo: sufixo estável da URI do problema (``.../problemas/<tipo>``).
        titulo: título curto em português.
    """

    status: ClassVar[int] = 400
    tipo: ClassVar[str] = "regra-de-negocio"
    titulo: ClassVar[str] = "Operação não permitida"

    def __init__(self, detalhe: str, **extensoes: Any) -> None:
        super().__init__(detalhe)
        self.detalhe = detalhe
        self.extensoes = extensoes


class TransicaoInvalida(ErroDominio):
    """Transição de estado não permitida (§10) ou versão desatualizada."""

    status = 409
    tipo = "transicao-invalida"
    titulo = "Transição de estado inválida"


class Conflito(ErroDominio):
    """Conflito com o estado atual (idempotência, recurso já existente)."""

    status = 409
    tipo = "conflito"
    titulo = "Conflito"


class NaoEncontrado(ErroDominio):
    """Recurso inexistente ou de outro usuário (não revela existência)."""

    status = 404
    tipo = "nao-encontrado"
    titulo = "Não encontrado"


class PermissaoNegada(ErroDominio):
    """Usuário autenticado sem a permissão exigida."""

    status = 403
    tipo = "sem-permissao"
    titulo = "Sem permissão"


class SegregacaoDeFuncoes(PermissaoNegada):
    """Quem editou a última versão da minuta não pode aprová-la (RN10, §5)."""

    tipo = "segregacao-de-funcoes"
    titulo = "Segregação de funções"


class ErroValidacaoPublica(ValueError):
    """Erro de validação cuja mensagem pode ser mostrada ao usuário.

    Única ``ValueError`` cuja mensagem a API repassa em ``erros[].mensagem``; qualquer
    outra vira "Valor inválido.". Regra: a mensagem é **fixa**, em linguagem simples, e
    **nunca** interpola o valor recebido (nada de f-string com o valor)::

        raise ErroValidacaoPublica("O código deve começar com SEP.")
    """

    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
