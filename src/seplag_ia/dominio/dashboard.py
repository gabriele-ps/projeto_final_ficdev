"""Dashboard operacional (RF07, docs/01 §8): regras que não dependem do banco nem do HTTP.

* :func:`periodo_efetivo`: o padrão de 30 dias do contrato (``FiltroInicio``), que a API aplica e o
  banco não (``docs/dados/metricas.md``, "Como consultar").
* :data:`VISUALIZACOES`: título, tipo e colunas de G1–G6 e T1–T6, com os **mesmos nomes** das
  colunas das funções ``gold.kpi_*``/``gold.tab_*`` e da view ``qualidade.vw_t5`` (decisão do #195:
  a API não renomeia).
* :func:`cartoes_da_g3`: os 3 cartões do protótipo que não estão em ``gold.indicadores``
  (``respondidas``, ``em_analise`` e ``aguardando_complementacao``), somados da G3 do **mesmo**
  snapshot, no formato ``Indicador`` (#195, correção registrada no #214).
* :class:`FonteDashboard`: porta para os números; a real é
  :class:`seplag_ia.dominio.dashboard_postgres.FonteDashboardPostgres`.

O dashboard só lê: não muda estado, não chama LLM e não mostra dado pessoal direto (RNF-LGPD-08).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal, Protocol

from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio

DIAS_PERIODO_PADRAO = 30
"""Período padrão do contrato: os últimos 30 dias, contando o próprio dia (``FiltroInicio``)."""

TipoColuna = Literal["texto", "inteiro", "decimal", "percentual", "data", "data_hora"]
TipoVisualizacao = Literal[
    "linha", "barras", "barras_horizontais", "barras_empilhadas", "linha_dupla", "tabela"
]


@dataclass(frozen=True, slots=True)
class Coluna:
    """Coluna de ``Visualizacao.colunas``: ``nome`` é o da função gold, sem alias."""

    nome: str
    rotulo: str
    tipo: TipoColuna


@dataclass(frozen=True, slots=True)
class EspecVisualizacao:
    """Como apresentar uma função gold (ou a view da T5) no formato ``Visualizacao``."""

    titulo: str
    tipo: TipoVisualizacao
    colunas: tuple[Coluna, ...]
    aceita_filtros: bool = True


def _c(nome: str, rotulo: str, tipo: TipoColuna) -> Coluna:
    return Coluna(nome, rotulo, tipo)


_SERVICO = (_c("servico", "Código do serviço", "texto"), _c("servico_nome", "Serviço", "texto"))

VISUALIZACOES: Mapping[str, EspecVisualizacao] = {
    "G1": EspecVisualizacao(
        "Solicitações recebidas por dia",
        "linha",
        (_c("dia", "Data", "data"), _c("quantidade", "Solicitações recebidas", "inteiro")),
    ),
    "G2": EspecVisualizacao(
        "Distribuição por serviço",
        "barras_horizontais",
        (
            *_SERVICO,
            _c("quantidade", "Solicitações", "inteiro"),
            _c("percentual", "% do total", "percentual"),
        ),
    ),
    "G3": EspecVisualizacao(
        "Distribuição por situação, por semana",
        "barras_empilhadas",
        (
            _c("semana", "Semana (início)", "data"),
            _c("situacao", "Código da situação", "texto"),
            _c("situacao_nome", "Situação atual", "texto"),
            _c("quantidade", "Solicitações", "inteiro"),
        ),
    ),
    "G4": EspecVisualizacao(
        "Tempo de processamento por serviço",
        "barras",
        (
            *_SERVICO,
            _c("respondidas", "Solicitações respondidas", "inteiro"),
            _c("mediana_horas", "Mediana (horas)", "decimal"),
            _c("p90_horas", "Percentil 90 (horas)", "decimal"),
        ),
    ),
    "G5": EspecVisualizacao(
        "Aprovação e reprovação de minutas por semana",
        "linha_dupla",
        (
            _c("semana", "Semana (início)", "data"),
            _c("aprovadas", "Minutas aprovadas", "inteiro"),
            _c("reprovadas", "Minutas reprovadas", "inteiro"),
            _c("taxa_aprovacao", "Taxa de aprovação", "percentual"),
        ),
    ),
    "G6": EspecVisualizacao(
        "Perguntas do chat sem evidência por serviço",
        "barras",
        (*_SERVICO, _c("quantidade", "Perguntas sem evidência", "inteiro")),
    ),
    "T1": EspecVisualizacao(
        "Pendências abertas",
        "tabela",
        (
            _c("protocolo", "Protocolo", "texto"),
            *_SERVICO,
            _c("situacao", "Código da situação", "texto"),
            _c("situacao_nome", "Situação", "texto"),
            _c("dias_em_aberto", "Dias em aberto", "inteiro"),
            _c("prazo", "Prazo", "data"),
            _c("responsavel", "Responsável (pseudônimo)", "texto"),
        ),
    ),
    "T2": EspecVisualizacao(
        "Resumo por serviço",
        "tabela",
        (
            *_SERVICO,
            _c("quantidade", "Solicitações", "inteiro"),
            _c("percentual", "% do total", "percentual"),
            _c("aprovadas", "Aprovadas", "inteiro"),
            _c("reprovadas", "Reprovadas", "inteiro"),
            _c("pendentes", "Pendentes", "inteiro"),
            _c("mediana_horas", "Tempo mediano (horas)", "decimal"),
        ),
    ),
    "T3": EspecVisualizacao(
        "Fila por revisor",
        "tabela",
        (
            _c("revisor", "Revisor (pseudônimo)", "texto"),
            _c("em_analise", "Em análise", "inteiro"),
            _c("vencendo", "Vencendo em até 2 dias úteis", "inteiro"),
            _c("vencidas", "Vencidas", "inteiro"),
        ),
    ),
    "T4": EspecVisualizacao(
        "Perguntas sem resposta por serviço",
        "tabela",
        (
            *_SERVICO,
            _c("frequencia", "Frequência", "inteiro"),
            _c("ultima_ocorrencia", "Última ocorrência", "data"),
        ),
    ),
    "T5": EspecVisualizacao(
        "Qualidade dos dados",
        "tabela",
        (
            _c("codigo", "Código", "texto"),
            _c("regra", "Regra de qualidade", "texto"),
            _c("dimensao", "Dimensão", "texto"),
            _c("severidade", "Severidade", "texto"),
            _c("registros_avaliados", "Registros avaliados", "inteiro"),
            _c("falhas", "Falhas", "inteiro"),
            _c("conformidade_pct", "% de conformidade", "percentual"),
            _c("situacao", "Situação", "texto"),
            _c("medido_em", "Medido em", "data_hora"),
        ),
        aceita_filtros=False,
    ),
    "T6": EspecVisualizacao(
        "Fontes mais citadas",
        "tabela",
        (
            _c("documento_id", "Código do documento", "texto"),
            _c("titulo", "Documento", "texto"),
            _c("vigencia", "Vigência", "texto"),
            _c("vigencia_inicio", "Vigente desde", "data"),
            _c("vigencia_fim", "Vigente até", "data"),
            _c("citacoes", "Citações", "inteiro"),
            _c("ultima_atualizacao", "Última atualização", "data_hora"),
        ),
    ),
}
"""G1–G6 e T1–T6, na ordem do contrato (``CodigoVisualizacao``)."""


@dataclass(frozen=True, slots=True)
class Cartao:
    """Cartão do topo que sai da G3: situações somadas e definição (``docs/dados/metricas.md``)."""

    codigo: str
    nome: str
    situacoes: frozenset[str]
    definicao: str


CARTOES_G3: tuple[Cartao, ...] = (
    Cartao(
        "respondidas",
        "Respondidas",
        frozenset({"respondida"}),
        "Solicitações recebidas no período que estão hoje em respondida (soma da G3).",
    ),
    Cartao(
        "em_analise",
        "Em análise",
        frozenset(
            {
                "em_processamento",
                "erro_processamento",
                "aguardando_revisao",
                "em_correcao",
                "aprovada",
                "reprovada",
            }
        ),
        "Solicitações recebidas no período que estão hoje com a equipe ou com a IA: em processamento, "
        "erro de processamento, aguardando revisão, em correção, aprovada ou reprovada (soma da G3). "
        "Diferente da coluna em_analise da T3, que conta só aguardando revisão e em correção, por revisor.",
    ),
    Cartao(
        "aguardando_complementacao",
        "Aguardando complementação",
        frozenset({"aguardando_complementacao"}),
        "Solicitações recebidas no período que estão hoje esperando complementação do solicitante "
        "(soma da G3).",
    ),
)


def periodo_efetivo(hoje: date, inicio: date | None, fim: date | None) -> tuple[date, date]:
    """Período usado no cálculo, pelas regras de ``FiltroInicio`` no contrato.

    Sem ``inicio`` e sem ``fim``: os 30 dias até ``hoje``. Só ``fim``: os 30 dias até ``fim``. Só
    ``inicio``: de ``inicio`` até ``hoje``. ``fim`` antes de ``inicio`` é recusado por
    :class:`FiltrosRelatorio` (a API devolve 422).
    """
    if fim is None:
        fim = hoje
    if inicio is None:
        inicio = fim - timedelta(days=DIAS_PERIODO_PADRAO - 1)
    return inicio, fim


def cartoes_da_g3(g3: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Os 3 cartões no formato ``Indicador``, somando a coluna ``quantidade`` da G3 por situação.

    Numerador e denominador são nulos, porque o cartão é uma contagem (``unidade: contagem``).
    """
    linhas = list(g3)
    cartoes = []
    for cartao in CARTOES_G3:
        total = sum(int(linha["quantidade"]) for linha in linhas if linha["situacao"] in cartao.situacoes)
        cartoes.append(
            {
                "codigo": cartao.codigo,
                "nome": cartao.nome,
                "valor": total,
                "unidade": "contagem",
                "numerador": None,
                "denominador": None,
                "definicao": cartao.definicao,
            }
        )
    return cartoes


def _valor(valor: Any) -> Any:
    """``numeric`` do Postgres chega como ``Decimal``; no JSON, número (o contrato não usa texto)."""
    return float(valor) if isinstance(valor, Decimal) else valor


def _linha(espec: EspecVisualizacao, registro: Mapping[str, Any]) -> list[Any]:
    """Valores na ordem de ``espec.colunas``. Coluna que faltar na origem é erro de programação."""
    return [_valor(registro[coluna.nome]) for coluna in espec.colunas]


@dataclass(frozen=True, slots=True)
class DadosVisualizacao:
    """O que a fonte lê para uma visualização, tudo da mesma transação."""

    registros: Sequence[Mapping[str, Any]]
    versao_dados: str
    definicao: str | None


@dataclass(frozen=True, slots=True)
class DadosResumo:
    """``gold.snapshot_indicadores``: indicadores, G3 (para os cartões) e ``versao_dados``."""

    indicadores: Sequence[Mapping[str, Any]]
    g3: Sequence[Mapping[str, Any]]
    versao_dados: str
    gerado_em: str


class FonteDashboard(Protocol):
    """Lê os números já calculados no banco (camada ``gold`` e ``qualidade.vw_t5``)."""

    def resumo(self, filtros: FiltrosRelatorio) -> DadosResumo:
        """Snapshot dos indicadores para os filtros."""
        ...

    def visualizacao(self, codigo: str, filtros: FiltrosRelatorio) -> DadosVisualizacao:
        """Linhas da visualização e o ``versao_dados`` do snapshot dos mesmos filtros."""
        ...


def montar_resumo(dados: DadosResumo, filtros: FiltrosRelatorio) -> dict[str, Any]:
    """Schema ``ResumoDashboard``: indicadores do banco e, depois deles, os 3 cartões da G3."""
    return {
        "filtros": filtros.como_json(),
        "versao_dados": dados.versao_dados,
        "gerado_em": dados.gerado_em,
        "indicadores": [dict(i) for i in dados.indicadores] + cartoes_da_g3(dados.g3),
    }


def montar_visualizacao(codigo: str, dados: DadosVisualizacao, filtros: FiltrosRelatorio) -> dict[str, Any]:
    """Schema ``Visualizacao``. Na T5, ``filtros`` traz só o período da requisição (#195)."""
    espec = VISUALIZACOES[codigo]
    filtros_saida = filtros.como_json()
    if not espec.aceita_filtros:
        filtros_saida = {"inicio": filtros_saida["inicio"], "fim": filtros_saida["fim"]}
    corpo: dict[str, Any] = {
        "codigo": codigo,
        "titulo": espec.titulo,
        "tipo": espec.tipo,
        "colunas": [{"nome": c.nome, "rotulo": c.rotulo, "tipo": c.tipo} for c in espec.colunas],
        "linhas": [_linha(espec, r) for r in dados.registros],
        "filtros": filtros_saida,
        "versao_dados": dados.versao_dados,
    }
    if dados.definicao:
        corpo["definicao"] = dados.definicao
    return corpo
