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

    def __init__(self, detalhe: str, *, cabecalhos: dict[str, str] | None = None, **extensoes: Any) -> None:
        super().__init__(detalhe)
        self.detalhe = detalhe
        self.extensoes = extensoes
        # Cabeçalhos HTTP extras (ex.: ``WWW-Authenticate`` no 401, ``Retry-After`` no 429).
        self.cabecalhos = dict(cabecalhos or {})


class TransicaoInvalida(ErroDominio):
    """Transição de estado não permitida (§10) ou versão desatualizada."""

    status = 409
    tipo = "transicao-invalida"
    titulo = "Transição de estado inválida"


class VersaoDesatualizada(TransicaoInvalida):
    """A versão da minuta enviada (``versao_base`` ou ``versao``) não é a atual (#84 L20) → 409.

    Leva a extensão ``versao_atual``; a web oferece "ver diferenças" e recarregar.
    """

    tipo = "versao-desatualizada"
    titulo = "Versão desatualizada"


class Conflito(ErroDominio):
    """Conflito com o estado atual (idempotência, recurso já existente)."""

    status = 409
    tipo = "conflito"
    titulo = "Conflito"


class EmAndamento(Conflito):
    """A primeira chamada com a mesma ``Idempotency-Key`` ainda está rodando → 409 com ``Retry-After``."""

    tipo = "em-andamento"
    titulo = "Pedido em andamento"

    def __init__(self, detalhe: str, retry_after: int, **extensoes: Any) -> None:
        super().__init__(detalhe, cabecalhos={"Retry-After": str(max(1, retry_after))}, **extensoes)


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


class NaoAutenticado(ErroDominio):
    """Credenciais, token ou código inválidos. Mensagem sempre genérica (não revela o motivo)."""

    status = 401
    tipo = "nao-autenticado"
    titulo = "Não autenticado"

    def __init__(self, detalhe: str = "Entre novamente para continuar.", **extensoes: Any) -> None:
        super().__init__(detalhe, cabecalhos={"WWW-Authenticate": "Bearer"}, **extensoes)


class MuitasRequisicoes(ErroDominio):
    """Limite de taxa excedido (RNF-SEG-06). ``retry_after`` em segundos vai no cabeçalho."""

    status = 429
    tipo = "muitas-requisicoes"
    titulo = "Muitas requisições"

    def __init__(self, detalhe: str, retry_after: int, **extensoes: Any) -> None:
        super().__init__(detalhe, cabecalhos={"Retry-After": str(max(1, retry_after))}, **extensoes)


class ServicoIndisponivel(ErroDominio):
    """Dependência do serviço não configurada no ambiente (ex.: auth sem persistência) → 503."""

    status = 503
    tipo = "servico-indisponivel"
    titulo = "Serviço indisponível"


class RequisicaoInvalida(ErroDominio):
    """Requisição malformada que só a rota percebe (ex.: corpo multipart sem *boundary*) → 400."""

    status = 400
    tipo = "requisicao-invalida"
    titulo = "Requisição inválida"


class DadosInvalidos(ErroDominio):
    """Regra de negócio de validação → 422 ``validacao``.

    Use a extensão ``erros=[{"campo": ..., "mensagem": ...}]`` com mensagens fixas, que nunca
    interpolam o valor recebido (mesma regra de :class:`ErroValidacaoPublica`).
    """

    status = 422
    tipo = "validacao"
    titulo = "Dados inválidos"


class TipoArquivoNaoPermitido(ErroDominio):
    """Arquivo fora da lista permitida (RF02) ou com conteúdo que não bate com a extensão → 422."""

    status = 422
    tipo = "tipo-arquivo-nao-permitido"
    titulo = "Tipo de arquivo não permitido"


class ArquivoGrandeDemais(ErroDominio):
    """Arquivo acima do limite de 4 MB (RF02, ADR-002) → 413."""

    status = 413
    tipo = "muito-grande"
    titulo = "Arquivo grande demais"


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
