"""Registros gerados. Independem do banco: o mapeamento para as tabelas fica só em ``carga.py``."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any
from uuid import UUID


@dataclass(slots=True)
class Usuario:
    """Pessoa inventada. ``cpf_ficticio`` é nulo na equipe, que entra por convite."""

    id: UUID
    nome_exibicao: str
    papel: str
    cpf_ficticio: str | None
    email: str
    telefone: str | None
    criado_em: datetime
    ficticio: bool = True


@dataclass(slots=True)
class Conversa:
    """Conversa do chat."""

    id: UUID
    usuario_id: UUID
    titulo: str
    tags: list[str]
    criado_em: datetime
    atualizado_em: datetime


@dataclass(slots=True)
class Mensagem:
    """``teve_evidencia`` é nulo nas perguntas e nas respostas bloqueadas."""

    id: UUID
    conversa_id: UUID
    papel: str
    conteudo: str
    tags: list[str]
    teve_evidencia: bool | None
    oferta_solicitacao: bool
    bloqueada_por_guardrail: bool
    criado_em: datetime


@dataclass(slots=True)
class Citacao:
    """Citação de um documento inventado."""

    id: UUID
    mensagem_id: UUID
    indice: int
    documento_id: str
    titulo: str
    url: str
    trecho: str
    data_acesso: date


@dataclass(slots=True)
class Feedback:
    """Avaliação de uma resposta do chat."""

    mensagem_id: UUID
    avaliacao: str
    motivo: str | None
    criado_em: datetime


@dataclass(slots=True)
class Solicitacao:
    """``protocolo`` vale para os arquivos. Na carga, quem numera é o banco (RN01)."""

    id: UUID
    protocolo: str
    usuario_id: UUID
    servico_codigo: str
    descricao: str
    situacao: str
    prazo: date | None
    prazo_sla: date
    responsavel_id: UUID | None
    conversa_id: UUID | None
    criado_em: datetime
    atualizado_em: datetime
    pendencias: list[dict[str, Any]] = field(default_factory=list)


@dataclass(slots=True)
class PedidoComplementacao:
    """Pedido de complementação. ``ator_id`` e ``mensagem`` são nulos quando quem pediu foi o sistema."""

    id: UUID
    solicitacao_id: UUID
    pendencias: list[dict[str, Any]]
    mensagem: str | None
    ator_id: UUID | None
    registrado_em: datetime
    resposta: str | None = None
    respondido_em: datetime | None = None


@dataclass(slots=True)
class Transicao:
    """Linha do histórico. ``de`` é nulo só no recebimento."""

    solicitacao_id: UUID
    de: str | None
    para: str
    ator_id: UUID | None
    ator_papel: str
    motivo: str | None
    automatica: bool
    ocorrido_em: datetime


@dataclass(slots=True)
class VersaoResposta:
    """Versão da minuta. ``conteudo`` segue docs/01 §11."""

    id: UUID
    solicitacao_id: UUID
    versao: int
    conteudo: dict[str, Any]
    origem: str
    editado_por: UUID | None
    situacao: str
    publicado_em: datetime | None
    criado_em: datetime


@dataclass(slots=True)
class Revisao:
    """Decisão humana sobre uma versão da minuta."""

    id: UUID
    resposta_id: UUID
    versao: int
    decisao: str
    revisor_id: UUID
    justificativa: str | None
    decidido_em: datetime


@dataclass(slots=True)
class ExecucaoIA:
    """Execução simulada do agente, com uma chamada de modelo. Nenhum LLM é chamado."""

    id: UUID
    alvo: str
    alvo_id: UUID
    status: str
    modelo: str
    prompt_versao: str
    tokens_entrada: int
    tokens_saida: int
    custo_usd: float
    latencia_ms: int
    iniciado_em: datetime
    concluido_em: datetime


@dataclass(slots=True)
class Conjunto:
    """Lote completo."""

    lote_id: UUID
    parametros: dict[str, Any]
    usuarios: list[Usuario] = field(default_factory=list)
    conversas: list[Conversa] = field(default_factory=list)
    mensagens: list[Mensagem] = field(default_factory=list)
    citacoes: list[Citacao] = field(default_factory=list)
    feedbacks: list[Feedback] = field(default_factory=list)
    solicitacoes: list[Solicitacao] = field(default_factory=list)
    pedidos_complementacao: list[PedidoComplementacao] = field(default_factory=list)
    historico: list[Transicao] = field(default_factory=list)
    respostas: list[VersaoResposta] = field(default_factory=list)
    revisoes: list[Revisao] = field(default_factory=list)
    execucoes: list[ExecucaoIA] = field(default_factory=list)
