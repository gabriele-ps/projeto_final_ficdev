"""Portas de persistência das solicitações e dos anexos (``Protocol``), #28.

A implementação em memória fica em :mod:`seplag_ia.dominio.solicitacoes_memoria`; a de Postgres
(tabelas do PR #86) é ``TODO(#28)``.
"""

# TODO(#28): repositório Postgres sobre app.solicitacao, app.idempotencia, app.anexo e bronze.arquivo
# (tabelas do PR #86).

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from seplag_ia.dominio.repositorios import RegistroHistorico
from seplag_ia.dominio.solicitacoes_modelos import (
    ChaveIdempotencia,
    NovaSolicitacao,
    PedidoComplementacaoRegistrado,
    RegistroAnexo,
    RegistroIdempotencia,
    RegistroSolicitacao,
    RespostaPublicadaRegistro,
    ResultadoCriacao,
)


class AnexoIndisponivel(Exception):
    """O repositório recusou vincular um anexo (não existe, é de outro dono ou já foi usado)."""


class RepositorioSolicitacoes(Protocol):
    """Persistência das solicitações (``app.solicitacao``, ``app.idempotencia``, histórico)."""

    def buscar_idempotencia(self, usuario_id: UUID, operacao: str, chave: str) -> RegistroIdempotencia | None:
        """Chave já usada por este usuário nesta operação, ou ``None``."""
        ...

    def criar(self, nova: NovaSolicitacao, chave: ChaveIdempotencia) -> ResultadoCriacao:
        """Cria a solicitação numa operação atômica.

        Na mesma transação: confere a chave de idempotência (se já existir com o mesmo hash,
        devolve a solicitação dela com ``repetida=True``; com outro hash, ``Conflito``), gera o
        protocolo do ano de ``criada_em`` em America/Cuiaba, grava a solicitação em ``recebida``,
        vincula os anexos, grava a chave e o evento de auditoria.

        Erros: ``Conflito`` (chave com outro corpo); ``AnexoIndisponivel`` (anexo inexistente, de
        outro dono ou já vinculado); ``ServicoIndisponivel`` (sequência do ano esgotada).
        """
        ...

    def obter(self, solicitacao_id: UUID) -> RegistroSolicitacao | None:
        """Solicitação pelo id interno, ou ``None``."""
        ...

    def obter_por_protocolo(self, protocolo: str) -> RegistroSolicitacao | None:
        """Solicitação pelo protocolo, ou ``None`` (o chamador confere a posse)."""
        ...

    def listar_do_usuario(self, usuario_id: UUID) -> list[RegistroSolicitacao]:
        """Solicitações do usuário, da mais nova para a mais antiga (``criada_em`` desc)."""
        ...

    def historico(self, solicitacao_id: UUID) -> list[RegistroHistorico]:
        """Mudanças de situação, da mais antiga para a mais nova."""
        ...

    def pedidos_complementacao(self, solicitacao_id: UUID) -> list[PedidoComplementacaoRegistrado]:
        """Pedidos de complementação, do mais antigo para o mais novo."""
        ...

    def resposta_publicada(self, solicitacao_id: UUID) -> RespostaPublicadaRegistro | None:
        """Resposta publicada (só existe depois da aprovação), ou ``None``."""
        ...


class RepositorioAnexos(Protocol):
    """Persistência dos anexos (``app.anexo`` + original em ``bronze.arquivo``)."""

    def salvar(self, anexo: RegistroAnexo, conteudo: bytes) -> RegistroAnexo:
        """Grava o anexo e o original. Mesmo dono e mesmo SHA-256 → devolve o anexo existente (RN05)."""
        ...

    def obter(self, anexo_id: UUID) -> RegistroAnexo | None:
        """Metadados do anexo, ou ``None``."""
        ...

    def conteudo(self, anexo_id: UUID) -> bytes | None:
        """Arquivo original, ou ``None``."""
        ...

    def listar_da_solicitacao(self, solicitacao_id: UUID) -> list[RegistroAnexo]:
        """Anexos vinculados à solicitação, em ordem de envio."""
        ...

    def excluir_nao_vinculado(self, anexo_id: UUID, usuario_id: UUID) -> None:
        """Remove o anexo do usuário se ainda não estiver vinculado.

        Erros: ``NaoEncontrado`` (inexistente ou de outro dono); ``Conflito`` (já vinculado).
        """
        ...
