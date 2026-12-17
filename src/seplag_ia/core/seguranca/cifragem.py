"""Porta de cifragem do texto livre do usuário (RNF-SEG-05; decisão do Squad Núcleo na #28).

Descrição da solicitação, campos do serviço e textos de complementação são escritos pelo
próprio usuário e podem conter dado pessoal. O domínio só guarda esses textos **cifrados**:
o repositório recebe ``bytes`` opacos de um :class:`Cifrador` e nunca o texto em claro.

* :class:`Cifrador`: a interface (``cifrar``/``decifrar``).
* :class:`CifradorDeTeste`: implementação reversível **sem sigilo nenhum**, só para
  ``desenvolvimento`` e ``teste``. Ela embaralha os bytes para que um teste perceba se o texto
  em claro chegou ao armazenamento, mas não protege nada. A API recusa usá-la em ``preview`` e
  ``producao`` (503 ``servico-indisponivel``, ver ``api.solicitacoes``).

A implementação real (``pgp_sym_encrypt`` do ``pgcrypto`` com a chave em variável de ambiente,
colunas ``*_cifrado`` do PR #86) é da issue #298.
"""

# TODO(#298): Cifrador real com pgcrypto (chave só em variável de ambiente) para preview/produção.

from __future__ import annotations

from typing import Protocol


class Cifrador(Protocol):
    """Cifra e decifra texto livre do usuário.

    Contrato:
        ``decifrar(cifrar(t)) == t`` para todo texto ``t`` (UTF-8).
        ``cifrar`` nunca devolve o texto em claro e nunca registra o texto em log.
        ``seguro_para_producao`` diz se a implementação dá sigilo de verdade; a API recusa
        (503) em ``preview``/``producao`` qualquer cifrador sem esse atributo verdadeiro.
    """

    seguro_para_producao: bool

    def cifrar(self, texto: str) -> bytes:
        """Devolve o valor cifrado de ``texto``."""
        ...

    def decifrar(self, valor: bytes) -> str:
        """Devolve o texto original de ``valor`` (gerado por :meth:`cifrar`)."""
        ...


_PREFIXO_TESTE = b"teste-sem-sigilo:v1:"
_MASCARA_TESTE = 0x5A


class CifradorDeTeste:
    """**Não é criptografia.** Embaralhamento reversível só para desenvolvimento e testes.

    Serve para provar que o repositório guarda ``bytes`` diferentes do texto em claro e que o
    domínio decifra ao montar a resposta. Nunca use com dado real nem em ambiente publicado.
    """

    seguro_para_producao: bool = False

    def cifrar(self, texto: str) -> bytes:
        return _PREFIXO_TESTE + bytes(b ^ _MASCARA_TESTE for b in texto.encode("utf-8"))

    def decifrar(self, valor: bytes) -> str:
        if not valor.startswith(_PREFIXO_TESTE):
            raise ValueError("valor não foi gerado pelo CifradorDeTeste")
        return bytes(b ^ _MASCARA_TESTE for b in valor[len(_PREFIXO_TESTE) :]).decode("utf-8")
