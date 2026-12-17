"""Situações e transições permitidas (docs/01 §10 e §10.1; docs/02 §6).

Este módulo é **só dado imutável**: os enums com os valores exatos do contrato
(``SituacaoSolicitacao`` e ``SituacaoRelatorio`` em ``contracts/openapi.yaml``) e as tabelas
de transições, cada uma com quem pode dispará-la e se é automática. Quem aplica a regra é
:mod:`seplag_ia.dominio.maquina_estados`. O banco repete a validação por *trigger*
(``app.transicao_permitida``, PR #86); as duas listas precisam continuar iguais.

Regra 5 do CONTRIBUTING.md: o LLM/agente **nunca** muda estado sozinho. O ator ``sistema`` é o
código de domínio (Workflow, job diário), e ele não pode aprovar nem reprovar.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from seplag_ia.dominio.permissoes import Permissao


class SituacaoSolicitacao(StrEnum):
    """Estados da solicitação (§10). "(complementada)" e "(retentativa)" são eventos, não estados."""

    RECEBIDA = "recebida"
    EM_PROCESSAMENTO = "em_processamento"
    AGUARDANDO_REVISAO = "aguardando_revisao"
    APROVADA = "aprovada"
    RESPONDIDA = "respondida"
    AGUARDANDO_COMPLEMENTACAO = "aguardando_complementacao"
    ERRO_PROCESSAMENTO = "erro_processamento"
    REPROVADA = "reprovada"
    EM_CORRECAO = "em_correcao"
    CANCELADA_POR_DECURSO = "cancelada_por_decurso"
    CANCELADA = "cancelada"


class SituacaoRelatorio(StrEnum):
    """Situações do relatório gerencial (§10.1). ``aprovado`` é final."""

    AGUARDANDO_REVISAO = "aguardando_revisao"
    EM_CORRECAO = "em_correcao"
    APROVADO = "aprovado"
    REPROVADO = "reprovado"


class TipoAtor(StrEnum):
    """Quem dispara uma transição.

    - ``sistema``: código de domínio (Workflow, job diário). Nunca o LLM decidindo sozinho.
    - ``solicitante``: o **dono** da solicitação (``usuario_id`` do token = dono).
    - ``equipe``: usuário interno; a autorização vem da permissão exigida pela transição.
    """

    SISTEMA = "sistema"
    SOLICITANTE = "solicitante"
    EQUIPE = "equipe"


Autorizado = TipoAtor | Permissao
"""Um item de ``Transicao.autorizados``: um tipo de ator (sistema/solicitante) ou uma permissão."""


@dataclass(frozen=True, slots=True)
class Transicao[S: StrEnum]:
    """Uma transição permitida.

    Atributos:
        de, para: situações de origem e destino.
        autorizados: quem pode disparar (qualquer um dos itens basta).
        automatica: disparada pelo domínio, na mesma transação, ao chegar em ``de``.
        exige_motivo: a justificativa é obrigatória (reprovar, pedir correção).
        descricao: o evento de negócio, para o histórico e a documentação.
    """

    de: S
    para: S
    autorizados: frozenset[Autorizado]
    automatica: bool = False
    exige_motivo: bool = False
    descricao: str = ""


_S = SituacaoSolicitacao
_SISTEMA = frozenset({TipoAtor.SISTEMA})
_SOLICITANTE = frozenset({TipoAtor.SOLICITANTE})
_EDITAR = frozenset({Permissao.MINUTA_EDITAR})
_APROVAR = frozenset({Permissao.MINUTA_APROVAR})

TRANSICOES_SOLICITACAO: Final[tuple[Transicao[SituacaoSolicitacao], ...]] = (
    Transicao(_S.RECEBIDA, _S.EM_PROCESSAMENTO, _SISTEMA, descricao="Workflow inicia"),
    Transicao(_S.RECEBIDA, _S.CANCELADA, _SOLICITANTE, descricao="solicitante cancela"),
    Transicao(_S.EM_PROCESSAMENTO, _S.AGUARDANDO_REVISAO, _SISTEMA, descricao="minuta pronta"),
    Transicao(_S.EM_PROCESSAMENTO, _S.AGUARDANDO_COMPLEMENTACAO, _SISTEMA, descricao="faltam dados (RN02)"),
    Transicao(_S.EM_PROCESSAMENTO, _S.ERRO_PROCESSAMENTO, _SISTEMA, descricao="falha técnica"),
    Transicao(
        _S.ERRO_PROCESSAMENTO,
        _S.EM_PROCESSAMENTO,
        _SISTEMA | _EDITAR,
        descricao="retentativa (job diário ou manual)",
    ),
    Transicao(
        _S.AGUARDANDO_COMPLEMENTACAO,
        _S.EM_PROCESSAMENTO,
        _SOLICITANTE,
        descricao="solicitante complementa",
    ),
    Transicao(
        _S.AGUARDANDO_COMPLEMENTACAO,
        _S.CANCELADA_POR_DECURSO,
        _SISTEMA,
        descricao="prazo de complementação vencido (RN03)",
    ),
    Transicao(_S.AGUARDANDO_COMPLEMENTACAO, _S.CANCELADA, _SOLICITANTE, descricao="solicitante cancela"),
    Transicao(_S.AGUARDANDO_REVISAO, _S.APROVADA, _APROVAR, descricao="revisor aprova (RN10)"),
    Transicao(_S.AGUARDANDO_REVISAO, _S.REPROVADA, _APROVAR, exige_motivo=True, descricao="revisor reprova"),
    Transicao(
        _S.AGUARDANDO_REVISAO,
        _S.EM_CORRECAO,
        _APROVAR,
        exige_motivo=True,
        descricao="revisor pede correção",
    ),
    Transicao(
        _S.AGUARDANDO_REVISAO,
        _S.AGUARDANDO_COMPLEMENTACAO,
        _EDITAR,
        descricao="equipe pede dados ao solicitante",
    ),
    Transicao(
        _S.REPROVADA,
        _S.EM_CORRECAO,
        _SISTEMA,
        automatica=True,
        descricao="automática após reprovar",
    ),
    Transicao(_S.EM_CORRECAO, _S.EM_PROCESSAMENTO, _EDITAR, descricao="regerar com IA"),
    Transicao(_S.EM_CORRECAO, _S.AGUARDANDO_REVISAO, _EDITAR, descricao="edição manual concluída"),
    Transicao(
        _S.APROVADA,
        _S.RESPONDIDA,
        _SISTEMA,
        automatica=True,
        descricao="sistema publica a versão aprovada (RN08)",
    ),
    Transicao(_S.APROVADA, _S.AGUARDANDO_REVISAO, _EDITAR, descricao="edição após aprovação (RN08)"),
)

_R = SituacaoRelatorio
_REL_GERAR = frozenset({Permissao.RELATORIO_GERAR})
_REL_APROVAR = frozenset({Permissao.RELATORIO_APROVAR})

TRANSICOES_RELATORIO: Final[tuple[Transicao[SituacaoRelatorio], ...]] = (
    Transicao(_R.AGUARDANDO_REVISAO, _R.APROVADO, _REL_APROVAR, descricao="gestor aprova"),
    Transicao(
        _R.AGUARDANDO_REVISAO, _R.REPROVADO, _REL_APROVAR, exige_motivo=True, descricao="gestor reprova"
    ),
    Transicao(
        _R.AGUARDANDO_REVISAO,
        _R.EM_CORRECAO,
        _REL_APROVAR,
        exige_motivo=True,
        descricao="gestor pede correção",
    ),
    Transicao(_R.AGUARDANDO_REVISAO, _R.AGUARDANDO_REVISAO, _REL_GERAR, descricao="edição (nova versão)"),
    Transicao(_R.EM_CORRECAO, _R.AGUARDANDO_REVISAO, _REL_GERAR, descricao="edição ou regeração"),
    Transicao(_R.REPROVADO, _R.AGUARDANDO_REVISAO, _REL_GERAR, descricao="regeração"),
)

SITUACOES_FINAIS_SOLICITACAO: Final[frozenset[SituacaoSolicitacao]] = frozenset(
    {_S.RESPONDIDA, _S.CANCELADA, _S.CANCELADA_POR_DECURSO}
)

_INDICE_SOLICITACAO: Final = MappingProxyType({(t.de, t.para): t for t in TRANSICOES_SOLICITACAO})
_INDICE_RELATORIO: Final = MappingProxyType({(t.de, t.para): t for t in TRANSICOES_RELATORIO})
_AUTOMATICAS: Final = MappingProxyType({t.de: t for t in TRANSICOES_SOLICITACAO if t.automatica})


def transicao_solicitacao(
    de: SituacaoSolicitacao, para: SituacaoSolicitacao
) -> Transicao[SituacaoSolicitacao] | None:
    """Devolve a transição ``de → para`` da solicitação, ou ``None`` se não for permitida."""
    return _INDICE_SOLICITACAO.get((de, para))


def transicao_relatorio(
    de: SituacaoRelatorio, para: SituacaoRelatorio
) -> Transicao[SituacaoRelatorio] | None:
    """Devolve a transição ``de → para`` do relatório gerencial, ou ``None`` se não for permitida."""
    return _INDICE_RELATORIO.get((de, para))


def transicao_automatica(de: SituacaoSolicitacao) -> Transicao[SituacaoSolicitacao] | None:
    """Devolve a transição automática que sai de ``de`` (há no máximo uma), ou ``None``."""
    return _AUTOMATICAS.get(de)
