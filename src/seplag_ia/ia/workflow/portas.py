"""Portas (interfaces) que o Workflow ``ProcessarSolicitacao`` usa e o Núcleo implementa.

O Workflow **não** acessa o banco nem muda estado sozinho: lê e grava pelas portas, e toda
transição passa por :meth:`PortaSolicitacao.transicionar`, que o Núcleo liga à
``dominio.maquina_estados.MaquinaEstados`` com ``Ator.sistema()`` (CONTRIBUTING.md regra 5).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol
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
    complementacoes: Sequence[str] = ()
    """Texto das complementações respondidas (#188), já decifrado, do pedido mais antigo para o
    mais novo. É conteúdo do solicitante: a IA o delimita como não confiável (regra 6)."""


# Os mesmos CHECKs de audit.execucao_agente (V202612121804): o banco recusaria outra coisa.
ALVOS_EXECUCAO = frozenset({"chat", "processar_solicitacao", "relatorio_gerencial"})
STATUS_EXECUCAO = frozenset({"em_andamento", "concluida", "erro", "interrompida"})
_ERRO_EXECUCAO = re.compile(r"^[a-z0-9_.]{1,60}$")


def codigo_erro_execucao(texto: str) -> str:
    """Converte ``extrair.RuntimeError`` em ``extrair.runtime_error`` (formato do CHECK, até 60)."""
    snake = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", texto).lower()
    return (re.sub(r"[^a-z0-9_.]", "_", snake) or "erro")[:60]


@dataclass(frozen=True)
class ExecucaoAgente:
    """Uma linha de ``audit.execucao_agente``: só metadados, nunca conteúdo (RF12).

    ``passos`` = etapas executadas nesta invocação (as reaproveitadas do checkpoint não contam).
    Os detalhes por etapa vão para o log estruturado, não para a tabela. ``concluido_em`` só fica
    vazio enquanto ``em_andamento``.

    Raises:
        ValueError: valor que o banco recusaria (alvo, status, passos ou erro fora do CHECK), ou fim
            incoerente com o status.
    """

    id: UUID
    alvo: str
    alvo_id: UUID
    status: str
    passos: int
    custo_usd: float | None
    erro: str | None
    iniciado_em: datetime
    concluido_em: datetime | None

    def __post_init__(self) -> None:
        if self.alvo not in ALVOS_EXECUCAO:
            raise ValueError(f"alvo inválido: {self.alvo}")
        if self.status not in STATUS_EXECUCAO:
            raise ValueError(f"status inválido: {self.status}")
        if self.passos < 0 or (self.custo_usd is not None and self.custo_usd < 0):
            raise ValueError("passos e custo não podem ser negativos")
        if self.erro is not None and not _ERRO_EXECUCAO.fullmatch(self.erro):
            raise ValueError("erro fora do formato do banco")
        if (self.status == "em_andamento") != (self.concluido_em is None):
            raise ValueError("só a execução em andamento fica sem concluido_em")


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

    def registrar_execucao(self, execucao: ExecucaoAgente) -> None:
        """Grava a linha de ``audit.execucao_agente`` coluna a coluna (sem conteúdo).

        Chamado duas vezes com o mesmo ``id``: ``em_andamento`` no início (as chamadas ao LLM
        apontam para a linha, #218) e o resultado no fim. Linha já encerrada não muda.
        """
        ...


BuscarFontes = Callable[[CodigoServico, str], Sequence[Citacao]]
"""``(servico, consulta) -> fontes`` numeradas 1..n (T1 do RAG, #53)."""


def sem_fontes(servico: CodigoServico, consulta: str) -> Sequence[Citacao]:
    """Busca nula (antes do RAG estar ligado): o dicionário sai ``encaminhar_humano``."""
    return ()
