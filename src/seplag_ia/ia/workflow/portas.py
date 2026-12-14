"""Portas (interfaces) que o Workflow ``ProcessarSolicitacao`` usa e o Núcleo implementa.

O Workflow **não** acessa o banco nem muda estado sozinho: lê e grava pelas portas, e toda
transição passa por :meth:`PortaSolicitacao.transicionar`, que o Núcleo liga à
``dominio.maquina_estados.MaquinaEstados`` com ``Ator.sistema()`` (CLAUDE.md regra 5).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, Protocol
from uuid import UUID

from seplag_ia.dominio.contratos import Citacao, CodigoServico, DicionarioResposta, SituacaoSolicitacao


@dataclass(frozen=True)
class AnexoParaProcessar:
    """Anexo vinculado à solicitação (``app.anexo``)."""

    anexo_id: UUID
    tipo: str
    nome_arquivo: str


@dataclass(frozen=True)
class DadosSolicitacao:
    """O que o Workflow precisa da solicitação, já decifrado pelo Núcleo."""

    solicitacao_id: UUID
    protocolo: str
    servico: CodigoServico
    descricao: str
    situacao: SituacaoSolicitacao
    campos: Mapping[str, object] = field(default_factory=dict)
    anexos: Sequence[AnexoParaProcessar] = ()
    campos_obrigatorios: Sequence[str] | None = None


class PortaSolicitacao(Protocol):
    """Implementada pelo Núcleo sobre os repositórios e a máquina de estados."""

    def carregar(self, solicitacao_id: UUID) -> DadosSolicitacao:
        """Dados da solicitação. Raises: ``LookupError`` se não existir."""
        ...

    def conteudo_anexo(self, solicitacao_id: UUID, anexo_id: UUID) -> bytes | None:
        """Bytes do anexo **só se** ele pertencer à solicitação (filtro no SQL); senão ``None``."""
        ...

    def marcar_extracao(self, anexo_id: UUID, situacao: Literal["concluida", "erro"]) -> None:
        """Grava ``app.anexo.situacao_extracao``."""
        ...

    def salvar_dicionario(self, solicitacao_id: UUID, dicionario: DicionarioResposta) -> None:
        """Grava a versão do dicionário (idempotente por ``protocolo`` + ``versao``)."""
        ...

    def transicionar(
        self, solicitacao_id: UUID, de: SituacaoSolicitacao, para: SituacaoSolicitacao, motivo: str
    ) -> None:
        """Pede a transição ao domínio (``Ator.sistema()``). O domínio valida e pode recusar."""
        ...

    def registrar_execucao(self, execucao: Mapping[str, Any]) -> None:
        """Grava a linha de ``audit.execucao_agente`` (sem conteúdo, só metadados)."""
        ...


BuscarFontes = Callable[[CodigoServico, str], Sequence[Citacao]]
"""``(servico, consulta) -> fontes`` numeradas 1..n (T1 do RAG, #53)."""


def sem_fontes(servico: CodigoServico, consulta: str) -> Sequence[Citacao]:
    """Busca nula (antes do RAG estar ligado): o dicionário sai ``encaminhar_humano``."""
    return ()
