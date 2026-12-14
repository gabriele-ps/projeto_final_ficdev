"""Portas de persistência das solicitações e dos anexos (``Protocol``), #28.

A implementação em memória fica em :mod:`seplag_ia.dominio.solicitacoes_memoria`; a de Postgres
(``app.solicitacao``, ``app.idempotencia``, ``app.anexo`` e ``bronze.arquivo``, migração
``V202612121803``) em :mod:`seplag_ia.dominio.solicitacoes_postgres`.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from seplag_ia.dominio.estados import SituacaoSolicitacao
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
    SolicitacaoCompleta,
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
        vincula os anexos, grava a chave e o evento de auditoria (com ``nova.correlation_id``).

        Postgres (:mod:`seplag_ia.dominio.solicitacoes_postgres`):

        1. ``INSERT INTO app.idempotencia ... ON CONFLICT (usuario_id, operacao, chave) DO
           NOTHING`` **antes** de pedir o protocolo (``recurso_id`` nulo = em andamento). Se não
           inseriu: mesmo ``corpo_hash`` com ``recurso_id`` → repetição; mesmo hash com
           ``recurso_id`` nulo → a primeira chamada ainda roda: 409 ``.../em-andamento`` com
           ``Retry-After``; outro hash → ``Conflito``.
        2. ``INSERT INTO app.solicitacao`` (o *trigger* gera o protocolo), vínculo dos anexos,
           histórico do recebimento e ``audit.evento``; por fim ``UPDATE app.idempotencia SET
           recurso_id``.
        3. A chave fica guardada por **pelo menos 24 h** (contrato, ``IdempotencyKey``); a
           retenção é do job diário (#33).

        A reabertura (RN03) pode citar o mesmo ``protocolo_origem`` mais de uma vez (decisão da
        líder técnica, 13/12/2026); o clique duplo é coberto pela idempotência.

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

    def listar_do_usuario(
        self,
        usuario_id: UUID,
        situacoes_internas: frozenset[SituacaoSolicitacao] | None,
        limite: int,
        deslocamento: int,
    ) -> tuple[list[SolicitacaoCompleta], int]:
        """Uma página das solicitações do usuário e o total, da mais nova para a mais antiga.

        ``situacoes_internas`` (``None`` = todas) já vem do mapa invertido da situação pública
        (:func:`~seplag_ia.dominio.situacao_publica.estados_internos_de`). Cada item traz o
        histórico, os pedidos de complementação e a resposta publicada, lidos **em lote** para a
        página (no Postgres, ``WHERE solicitacao_id = ANY(:ids)``), sem uma consulta por item.
        """
        ...

    def historico(self, solicitacao_id: UUID) -> list[RegistroHistorico]:
        """Mudanças de situação, da mais antiga para a mais nova."""
        ...

    def pedidos_complementacao(self, solicitacao_id: UUID) -> list[PedidoComplementacaoRegistrado]:
        """Pedidos de complementação, do mais antigo para o mais novo.

        Invariante de quem grava (#31): cada pedido é gravado na mesma transação da transição
        para ``aguardando_complementacao`` (ver :class:`PedidoComplementacaoRegistrado`).
        """
        ...

    def resposta_publicada(self, solicitacao_id: UUID) -> RespostaPublicadaRegistro | None:
        """Resposta publicada (só existe depois da aprovação), ou ``None``."""
        ...


class RepositorioAnexos(Protocol):
    """Persistência dos anexos (``app.anexo`` + original em ``bronze.arquivo``)."""

    def salvar(self, anexo: RegistroAnexo, conteudo: bytes) -> RegistroAnexo:
        """Grava o anexo e o original (RN05: arquivo igual não é gravado de novo).

        Regra da deduplicação:

        * existe anexo **não vinculado** do mesmo dono com o mesmo SHA-256 → devolve esse anexo
          (o usuário só reenviou o arquivo);
        * se o anexo igual já está vinculado a uma solicitação, cria um ``app.anexo`` **novo**
          (com o nome novo), para que o mesmo arquivo possa entrar em outra solicitação;
        * o original é guardado uma vez só por SHA-256: o anexo novo reaproveita o blob. No
          Postgres vale a mesma regra: ``bronze.arquivo`` é único por ``(sha256, origem_dado)``
          (``INSERT ... ON CONFLICT (sha256, origem_dado) DO NOTHING``) e cada ``app.anexo`` aponta
          para ele.
        """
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
