"""Modelos e portas (``Protocol``) do relatório gerencial (#34; RF08, RF09, RN09).

O domínio do relatório (:mod:`seplag_ia.dominio.relatorios`) fala com quatro coisas, todas por porta:

* :class:`FonteSnapshot`: os números já calculados das views ``gold`` (``gold.snapshot_indicadores``,
  Squad Dados, #112). É a **única** entrada numérica da minuta (docs/01 §8.4);
* :class:`RedatorMinuta`: a minuta escrita pela IA a partir do snapshot e o validador de números
  (Squad IA, #59/#162). O redator nunca muda situação: só devolve texto e alertas;
* :class:`RepositorioRelatorios`: ``app.relatorio_gerencial``, ``app.relatorio_versao``,
  ``app.revisao`` (``alvo_tipo = relatorio_gerencial``) e ``app.idempotencia``;
* a :class:`~seplag_ia.dominio.repositorios.RepositorioAuditoria` da mesma unidade de trabalho
  (cadeia de hash única com as solicitações).

Implementações da persistência: :mod:`~seplag_ia.dominio.relatorios_memoria` e
:mod:`~seplag_ia.dominio.relatorios_postgres`. Fonte e redator reais entram quando os PRs #112 e
#162 estiverem na ``develop`` (ver ``docs/nucleo/relatorio-gerencial.md``).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Protocol
from uuid import UUID

from seplag_ia.dominio.estados import SituacaoRelatorio
from seplag_ia.dominio.repositorios import RepositorioAuditoria
from seplag_ia.dominio.revisao_portas import Decisao, OrigemVersao

ALERTA_NUMERO_FORA = "numero_fora_do_snapshot"
"""Alerta do validador (§8.4): há número no texto que não está no snapshot."""

ALERTAS_QUE_BLOQUEIAM = frozenset({ALERTA_NUMERO_FORA})
"""Alertas que impedem aprovar a versão (RF08: "a minuta é bloqueada"). Editar ou regerar libera."""


@dataclass(frozen=True, slots=True)
class FiltrosRelatorio:
    """Período (inclusive, America/Cuiaba) e filtros do relatório (``FiltrosIndicadores``)."""

    inicio: date
    fim: date
    servicos: tuple[str, ...] = ()
    situacoes: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.fim < self.inicio:
            raise ValueError("o fim do período não pode ser antes do início")
        object.__setattr__(self, "servicos", tuple(sorted(set(self.servicos))))
        object.__setattr__(self, "situacoes", tuple(sorted(set(self.situacoes))))

    def como_json(self) -> dict[str, Any]:
        """Formato de ``gold.snapshot_indicadores(filtros)`` e ``FiltrosIndicadores`` (sem listas vazias)."""
        dados: dict[str, Any] = {"inicio": self.inicio.isoformat(), "fim": self.fim.isoformat()}
        if self.servicos:
            dados["servicos"] = list(self.servicos)
        if self.situacoes:
            dados["situacoes"] = list(self.situacoes)
        return dados


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Números das views gold para os filtros, com o hash (``versao_dados``) calculado pela fonte."""

    conteudo: Mapping[str, Any]
    versao_dados: str


@dataclass(frozen=True, slots=True)
class MinutaGerada:
    """O que o redator devolve (campos de ``MinutaGerencial`` do Squad IA que o Núcleo grava).

    ``alertas`` vem do validador do próprio redator (§8.4: regera 1 vez; persistindo, alerta).
    """

    texto_markdown: str
    alertas: tuple[str, ...] = ()
    indicadores_usados: tuple[str, ...] = ()
    modelo: str | None = None
    prompt_versao: str | None = None


class FonteSnapshot(Protocol):
    """Obtém o snapshot dos indicadores (real: ``SELECT gold.snapshot_indicadores(%s::jsonb)``)."""

    def obter(self, filtros: FiltrosRelatorio) -> Snapshot:
        """Snapshot dos filtros. Erros: ``DadosInvalidos`` (filtro recusado) ou ``ServicoIndisponivel``."""
        ...


class RedatorMinuta(Protocol):
    """Minuta gerencial pela IA e validador de números (real: ``seplag_ia.ia.relatorio``, #162)."""

    def gerar(
        self, snapshot: Snapshot, filtros: FiltrosRelatorio, orientacao: str | None = None
    ) -> MinutaGerada:
        """Redige a minuta **só** com os números do snapshot. ``orientacao`` é dado não confiável."""
        ...

    def validar(self, texto: str, snapshot: Snapshot, filtros: FiltrosRelatorio) -> tuple[str, ...]:
        """Alertas do validador para um texto (usado na edição humana). Vazio = texto aceito."""
        ...


@dataclass(frozen=True, slots=True)
class RelatorioRegistro:
    """Linha de ``app.relatorio_gerencial``. ``versao_linha``: concorrência otimista (coluna ``versao``)."""

    id: UUID
    situacao: SituacaoRelatorio
    filtros: FiltrosRelatorio
    versao_atual: int
    criado_por: UUID
    criado_em: datetime
    versao_linha: int = 1


@dataclass(frozen=True, slots=True)
class VersaoRelatorio:
    """Linha de ``app.relatorio_versao``: texto, snapshot e metadados de uma versão (nunca muda)."""

    relatorio_id: UUID
    versao: int
    origem: OrigemVersao
    editado_por: UUID | None
    texto_markdown: str
    snapshot: Snapshot
    indicadores_usados: tuple[str, ...]
    alertas: tuple[str, ...]
    modelo: str | None
    prompt_versao: str | None
    criada_em: datetime


@dataclass(frozen=True, slots=True)
class DecisaoRelatorio:
    """Linha de ``app.revisao`` com ``alvo_tipo = relatorio_gerencial``."""

    relatorio_id: UUID
    versao: int
    decisao: Decisao
    revisor_id: UUID
    justificativa: str | None
    decidida_em: datetime


@dataclass(frozen=True, slots=True)
class ChaveRelatorio:
    """Chave de ``app.idempotencia`` da operação ``relatorios_gerar``."""

    usuario_id: UUID
    chave: str
    corpo_hash: str
    operacao: str = field(default="relatorios_gerar")


@dataclass(frozen=True, slots=True)
class ChaveUsada:
    """Chave já registrada: o hash do corpo e o relatório (``None`` = primeira chamada ainda rodando)."""

    corpo_hash: str
    relatorio_id: UUID | None


class RepositorioRelatorios(Protocol):
    """Relatórios, versões, decisões e chaves de idempotência, dentro da unidade de trabalho."""

    def travar(self, relatorio_id: UUID) -> RelatorioRegistro:
        """Lê com trava até o fim da transação (``FOR UPDATE``). ``NaoEncontrado`` se não existir."""
        ...

    def obter(self, relatorio_id: UUID) -> RelatorioRegistro | None:
        """Relatório sem trava, ou ``None``."""
        ...

    def listar(self, situacao: SituacaoRelatorio | None) -> list[RelatorioRegistro]:
        """Relatórios (da situação, se informada), mais recentes primeiro."""
        ...

    def inserir(self, relatorio: RelatorioRegistro) -> None:
        """Cria o relatório (sempre em ``aguardando_revisao``, *trigger* do banco)."""
        ...

    def atualizar(
        self, relatorio_id: UUID, situacao: SituacaoRelatorio, versao_atual: int, versao_linha_esperada: int
    ) -> RelatorioRegistro:
        """Muda situação e versão atual se a linha não mudou no meio tempo (senão ``TransicaoInvalida``).

        Transição fora de ``app.transicao_relatorio_permitida`` também é ``TransicaoInvalida``.
        """
        ...

    def versoes(self, relatorio_id: UUID) -> list[VersaoRelatorio]:
        """Todas as versões, em ordem crescente."""
        ...

    def inserir_versao(self, versao: VersaoRelatorio) -> None:
        """Grava uma versão. Relatório aprovado não aceita versão nova (``TransicaoInvalida``)."""
        ...

    def registrar_decisao(self, decisao: DecisaoRelatorio) -> None:
        """Grava a decisão humana."""
        ...

    def decisoes(self, relatorio_id: UUID) -> list[DecisaoRelatorio]:
        """Decisões do relatório, da mais antiga para a mais nova."""
        ...

    def reservar_chave(self, chave: ChaveRelatorio, agora: datetime) -> ChaveUsada | None:
        """Registra a chave sem relatório. ``None`` = reservada agora; senão, o que já existia."""
        ...

    def vincular_chave(self, chave: ChaveRelatorio, relatorio_id: UUID) -> None:
        """Liga a chave reservada ao relatório criado."""
        ...

    def liberar_chave(self, chave: ChaveRelatorio) -> None:
        """Apaga a reserva (a geração falhou; o cliente pode tentar de novo com a mesma chave)."""
        ...

    def nomes(self, usuario_ids: Iterable[UUID]) -> dict[UUID, str]:
        """Nome de exibição de cada usuário encontrado (sem e-mail, CPF ou telefone)."""
        ...


class UnidadeDeTrabalhoRelatorios(Protocol):
    """Transação do relatório: repositório próprio e a cadeia de auditoria."""

    relatorios: RepositorioRelatorios
    auditoria: RepositorioAuditoria

    def __enter__(self) -> UnidadeDeTrabalhoRelatorios: ...

    def __exit__(self, tipo: Any, erro: Any, tb: Any) -> None: ...

    def commit(self) -> None:
        """Torna definitivo o que foi gravado."""
        ...
