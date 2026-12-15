"""Router ``/v1/revisao`` (tag ``revisao`` do contrato): mesa de revisão da minuta individual (#31).

Operações desta issue (MVP, ``docs/05``: mesa simples): ``revisao_listar_fila``,
``revisao_obter``, ``revisao_listar_versoes``, ``revisao_criar_versao``, ``revisao_obter_versao``,
``revisao_decidir``, ``revisao_pedir_complementacao`` e ``revisao_reprocessar`` (#256, sem
``orientacao``). As demais operações da tag (atribuição, responsáveis, diff, download de anexo e
CPF completo) ficam fora do MVP.

Aqui só há tradução HTTP ↔ domínio (:mod:`seplag_ia.dominio.revisao`). Cada rota declara o
``x-permissao`` do contrato com ``exige``; o ``id`` do ator vem sempre do token. A regra de
negócio (versão, segregação de funções, transição, publicação) é do domínio.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Body, Depends, Path, Query, Request, status
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    field_validator,
    model_serializer,
    model_validator,
)

from seplag_ia.api.auth import Servico as ServicoAuth
from seplag_ia.api.auth import UsuarioAutenticado
from seplag_ia.api.permissoes import exige
from seplag_ia.api.solicitacoes import AnexoSaida, CodigoServico
from seplag_ia.core.config import Configuracao
from seplag_ia.core.erros import ErroValidacaoPublica, ServicoIndisponivel
from seplag_ia.dominio.contratos import CampoPublico, CodigoPendencia
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import Ator
from seplag_ia.dominio.permissoes import Papel, Permissao
from seplag_ia.dominio.revisao import (
    Decisao,
    EdicaoMinuta,
    FaixaSla,
    ItemFila,
    MesaRevisao,
    ResultadoDecisao,
    ServicoRevisao,
    VersaoResumo,
)
from seplag_ia.dominio.revisao_memoria import ArmazenamentoRevisaoEmMemoria
from seplag_ia.dominio.revisao_postgres import UnidadeDeTrabalhoRevisaoPostgres
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_modelos import PendenciaRegistrada
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres

MSG_INDISPONIVEL = "Revisão indisponível: persistência não configurada."
MSG_JUSTIFICATIVA = "Informe a justificativa para reprovar ou pedir correção."
MSG_PENDENCIA_INTERNA = "A pendência FUNDAMENTACAO_INSUFICIENTE é interna e não vai ao solicitante."
MSG_SEM_PROCESSAMENTO = "Reprocessamento indisponível: o processamento automático não está configurado."
MSG_ORIENTACAO = (
    "A orientação para a IA ainda não é usada no reprocessamento. Envie o pedido sem orientação "
    "ou edite a minuta na mesa."
)

_PREFERENCIA_PAPEL = (Papel.REVISOR, Papel.GESTOR, Papel.ATENDENTE, Papel.AUDITOR, Papel.ADMIN)


# --------------------------------------------------------------------------- serviço
def criar_servico_revisao(solicitacoes: ServicoSolicitacoes | None) -> ServicoRevisao | None:
    """Revisão sobre a **mesma** persistência das solicitações (memória ou Postgres, pela ``DATABASE_URL``).

    Sem serviço de solicitações (ambiente publicado inseguro) → ``None`` (rotas em 503).
    """
    if solicitacoes is None:
        return None
    repositorio = solicitacoes.repositorio
    if isinstance(repositorio, PersistenciaSolicitacoesPostgres):
        banco, cifrador = repositorio.banco, repositorio.cifrador
        return ServicoRevisao(
            lambda: UnidadeDeTrabalhoRevisaoPostgres(banco, cifrador),
            repositorio,
            solicitacoes.anexos,
            solicitacoes.cifrador,
        )
    if isinstance(repositorio, PersistenciaSolicitacoesEmMemoria):
        armazenamento = ArmazenamentoRevisaoEmMemoria(repositorio)
        return ServicoRevisao(
            armazenamento.unidade_de_trabalho, repositorio, solicitacoes.anexos, solicitacoes.cifrador
        )
    return None


def preparar_revisao(
    config: Configuracao, solicitacoes: ServicoSolicitacoes | None, servico: ServicoRevisao | None = None
) -> ServicoRevisao | None:
    """Serviço que a API vai usar. Segue as solicitações: sem elas, a revisão também fica em 503."""
    del config  # a decisão de segurança já foi tomada em ``preparar_solicitacoes``
    if solicitacoes is None:
        return None
    return servico or criar_servico_revisao(solicitacoes)


def servico_revisao(request: Request) -> ServicoRevisao:
    """Serviço guardado em ``app.state.revisao``; ausente → 503 ``servico-indisponivel``."""
    svc = getattr(request.app.state, "revisao", None)
    if svc is None:
        raise ServicoIndisponivel(MSG_INDISPONIVEL)
    return svc


Servico = Annotated[ServicoRevisao, Depends(servico_revisao)]


def _ator(usuario: UsuarioAutenticado, auth: Any) -> Ator:
    """Ator humano: ``id`` do token, permissões atuais dos papéis e o papel gravado no histórico."""
    validas = {p.value for p in Permissao}
    permissoes = frozenset(Permissao(p) for p in auth.permissoes_do_usuario(usuario.id) if p in validas)
    papel = next((p for p in _PREFERENCIA_PAPEL if p.value in usuario.papeis), Papel.SOLICITANTE)
    return Ator.equipe(UUID(usuario.id), papel, permissoes)


def _ator_fila(usuario: Annotated[UsuarioAutenticado, exige(Permissao.FILA_VER)], auth: ServicoAuth) -> Ator:
    return _ator(usuario, auth)


def _ator_editar(
    usuario: Annotated[UsuarioAutenticado, exige(Permissao.MINUTA_EDITAR)], auth: ServicoAuth
) -> Ator:
    return _ator(usuario, auth)


def _ator_aprovar(
    usuario: Annotated[UsuarioAutenticado, exige(Permissao.MINUTA_APROVAR)], auth: ServicoAuth
) -> Ator:
    return _ator(usuario, auth)


AtorFila = Annotated[Ator, Depends(_ator_fila)]
AtorEditar = Annotated[Ator, Depends(_ator_editar)]
AtorAprovar = Annotated[Ator, Depends(_ator_aprovar)]


# --------------------------------------------------------------------------- schemas
class PendenciaEntrada(BaseModel):
    """``Pendencia`` na entrada: os campos de prazo são ignorados (o domínio calcula, ADR-007)."""

    model_config = ConfigDict(extra="ignore")

    codigo: CodigoPendencia
    descricao: str = Field(min_length=1, max_length=2000)

    def para_dominio(self) -> PendenciaRegistrada:
        return PendenciaRegistrada(self.codigo, self.descricao)


class EdicaoMinutaEntrada(BaseModel):
    """Schema ``EdicaoMinuta``."""

    versao_base: int = Field(ge=1)
    minuta_resposta: str = Field(min_length=1, max_length=20000)
    pendencias: list[PendenciaEntrada] | None = None
    campos_publicos: list[CampoPublico] | None = None
    comentario: str | None = Field(default=None, max_length=1000)

    @field_validator("campos_publicos")
    @classmethod
    def _sem_repetidos(cls, valor: list[CampoPublico] | None) -> list[CampoPublico] | None:
        if valor is not None and len(set(valor)) != len(valor):
            raise ErroValidacaoPublica("Não repita campos públicos.")
        return valor

    def para_dominio(self) -> EdicaoMinuta:
        return EdicaoMinuta(
            versao_base=self.versao_base,
            minuta_resposta=self.minuta_resposta,
            pendencias=tuple(p.para_dominio() for p in self.pendencias)
            if self.pendencias is not None
            else None,
            campos_publicos=tuple(c.value for c in self.campos_publicos)
            if self.campos_publicos is not None
            else None,
            comentario=self.comentario,
        )


class DecisaoEntrada(BaseModel):
    """Schema ``DecisaoEntrada`` (justificativa obrigatória em ``reprovar`` e ``corrigir``)."""

    decisao: Decisao
    versao: int = Field(ge=1)
    justificativa: str | None = Field(default=None, min_length=5, max_length=2000)

    @model_validator(mode="after")
    def _justificativa(self) -> DecisaoEntrada:
        if self.decisao is not Decisao.APROVAR and not (self.justificativa or "").strip():
            raise ErroValidacaoPublica(MSG_JUSTIFICATIVA)
        return self


class PedidoComplementacaoEntrada(BaseModel):
    """Schema ``PedidoComplementacao`` (só ``PendenciaPublica``)."""

    versao: int = Field(ge=1)
    pendencias: list[PendenciaEntrada] = Field(min_length=1)
    mensagem_ao_solicitante: str | None = Field(default=None, max_length=2000)

    @field_validator("pendencias")
    @classmethod
    def _publicas(cls, valor: list[PendenciaEntrada]) -> list[PendenciaEntrada]:
        if any(p.codigo is CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE for p in valor):
            raise ErroValidacaoPublica(MSG_PENDENCIA_INTERNA)
        return valor


class ItemFilaSaida(BaseModel):
    """Schema ``ItemFila``."""

    protocolo: str
    servico: str
    situacao: str
    recebida_em: datetime
    prazo_sla: date
    faixa_sla: str
    solicitante_mascarado: str
    responsavel: str | None
    alertas: list[str]

    @classmethod
    def de(cls, item: ItemFila) -> ItemFilaSaida:
        return cls(
            protocolo=item.protocolo,
            servico=item.servico,
            situacao=item.situacao.value,
            recebida_em=item.recebida_em,
            prazo_sla=item.prazo_sla,
            faixa_sla=item.faixa_sla.value,
            solicitante_mascarado=item.solicitante_mascarado,
            responsavel=item.responsavel,
            alertas=list(item.alertas),
        )


class PaginaFila(BaseModel):
    """``Paginacao`` + ``itens`` de ``ItemFila``."""

    itens: list[ItemFilaSaida]
    total: int
    pagina: int
    por_pagina: int


class VersaoResumoSaida(BaseModel):
    """Schema ``VersaoResumo``."""

    versao: int
    criada_em: datetime
    origem: Literal["ia", "edicao_humana"]
    editado_por: str | None
    situacao: str

    @classmethod
    def de(cls, v: VersaoResumo) -> VersaoResumoSaida:
        return cls(
            versao=v.versao,
            criada_em=v.criada_em,
            origem=v.origem.value,
            editado_por=v.editado_por,
            situacao=v.situacao.value,
        )


class EventoLinhaTempoSaida(BaseModel):
    """Schema ``EventoLinhaTempo`` (visão da equipe)."""

    situacao: str
    situacao_anterior: str | None
    quando: datetime


class SolicitacaoRevisaoSaida(ItemFilaSaida):
    """``ItemRevisao.solicitacao``: ``ItemFila`` + descrição, anexos e linha do tempo."""

    descricao: str | None = None
    anexos: list[AnexoSaida]
    linha_do_tempo: list[EventoLinhaTempoSaida]

    @model_serializer(mode="wrap")
    def _sem_descricao_nula(self, serializar: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """Sem ``solicitacao:ver_conteudo`` a descrição não vem (o contrato não a aceita nula)."""
        dados: dict[str, Any] = serializar(self)
        if dados.get("descricao") is None:
            dados.pop("descricao", None)
        return dados


class ItemRevisaoSaida(BaseModel):
    """Schema ``ItemRevisao``."""

    solicitacao: SolicitacaoRevisaoSaida
    dicionario: dict[str, Any]
    versoes: list[VersaoResumoSaida]
    pode_aprovar: bool
    motivo_nao_pode_aprovar: str | None

    @classmethod
    def de(cls, mesa: MesaRevisao) -> ItemRevisaoSaida:
        solicitacao = SolicitacaoRevisaoSaida(
            **ItemFilaSaida.de(mesa.item).model_dump(),
            descricao=mesa.descricao,
            anexos=[AnexoSaida.de(a) for a in mesa.anexos],
            linha_do_tempo=[
                EventoLinhaTempoSaida(
                    situacao=e.situacao.value,
                    situacao_anterior=e.situacao_anterior.value if e.situacao_anterior else None,
                    quando=e.quando,
                )
                for e in mesa.linha_do_tempo
            ],
        )
        return cls(
            solicitacao=solicitacao,
            dicionario=dict(mesa.dicionario),
            versoes=[VersaoResumoSaida.de(v) for v in mesa.versoes],
            pode_aprovar=mesa.pode_aprovar,
            motivo_nao_pode_aprovar=mesa.motivo_nao_pode_aprovar,
        )


class DecisaoResultadoSaida(BaseModel):
    """Schema ``DecisaoResultado``."""

    protocolo: str
    situacao: str
    versao: int
    registrada_em: datetime
    publicada: bool

    @classmethod
    def de(cls, r: ResultadoDecisao) -> DecisaoResultadoSaida:
        return cls(
            protocolo=r.protocolo,
            situacao=r.situacao.value,
            versao=r.versao,
            registrada_em=r.registrada_em,
            publicada=r.publicada,
        )


# --------------------------------------------------------------------------- rotas
router = APIRouter(prefix="/revisao", tags=["revisao"])


@router.get(
    "/fila",
    response_model=PaginaFila,
    operation_id="revisao_listar_fila",
    summary="Fila de solicitações ordenada por SLA (RF20)",
)
def revisao_listar_fila(
    ator: AtorFila,
    svc: Servico,
    situacao: Annotated[list[SituacaoSolicitacao] | None, Query()] = None,
    servico: Annotated[list[CodigoServico] | None, Query()] = None,
    sla: Annotated[FaixaSla | None, Query()] = None,
    atribuidas_a_mim: Annotated[bool, Query()] = False,
    pagina: Annotated[int, Query(ge=1)] = 1,
    por_pagina: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PaginaFila:
    """Sem ``situacao``, a fila padrão do papel. Dados do solicitante sempre mascarados."""
    resultado = svc.fila(ator, situacao, servico, sla, atribuidas_a_mim, pagina, por_pagina)
    return PaginaFila(
        itens=[ItemFilaSaida.de(i) for i in resultado.itens],
        total=resultado.total,
        pagina=resultado.pagina,
        por_pagina=resultado.por_pagina,
    )


@router.get(
    "/{protocolo}",
    response_model=ItemRevisaoSaida,
    operation_id="revisao_obter",
    summary="Mesa de revisão — dicionário atual, fontes, anexos, alertas e histórico",
)
def revisao_obter(ator: AtorFila, svc: Servico, protocolo: str) -> ItemRevisaoSaida:
    """Sem ``solicitacao:ver_conteudo``, ``dados_extraidos`` mascarado e sem descrição."""
    return ItemRevisaoSaida.de(svc.obter(ator, protocolo))


@router.get(
    "/{protocolo}/versoes",
    response_model=list[VersaoResumoSaida],
    operation_id="revisao_listar_versoes",
    summary="Versões do dicionário/minuta (quem editou, quando, situação)",
)
def revisao_listar_versoes(ator: AtorFila, svc: Servico, protocolo: str) -> list[VersaoResumoSaida]:
    """Em ordem crescente."""
    return [VersaoResumoSaida.de(v) for v in svc.listar_versoes(ator, protocolo)]


@router.post(
    "/{protocolo}/versoes",
    status_code=status.HTTP_201_CREATED,
    response_model=ItemRevisaoSaida,
    operation_id="revisao_criar_versao",
    summary="Edita a minuta — cria a versão N+1 (RF10, RN08)",
)
def revisao_criar_versao(
    ator: AtorEditar, svc: Servico, protocolo: str, entrada: EdicaoMinutaEntrada
) -> ItemRevisaoSaida:
    """``versao_base`` desatualizada → 409 ``versao-desatualizada``; fora das situações editáveis → 409."""
    return ItemRevisaoSaida.de(svc.criar_versao(ator, protocolo, entrada.para_dominio()))


@router.get(
    "/{protocolo}/versoes/{versao}",
    response_model=dict[str, Any],
    operation_id="revisao_obter_versao",
    summary="Dicionário de resposta completo de uma versão",
)
def revisao_obter_versao(
    ator: AtorFila, svc: Servico, protocolo: str, versao: Annotated[int, Path(ge=1)]
) -> dict[str, Any]:
    """Mascarado como em ``revisao_obter``."""
    return svc.obter_versao(ator, protocolo, versao)


@router.post(
    "/{protocolo}/decisao",
    response_model=DecisaoResultadoSaida,
    operation_id="revisao_decidir",
    summary="Aprovar, reprovar ou pedir correção da minuta individual (RF09, RF10, RN08, RN10)",
)
def revisao_decidir(
    ator: AtorAprovar, svc: Servico, protocolo: str, entrada: DecisaoEntrada
) -> DecisaoResultadoSaida:
    """Permissão → versão → segregação (só aprovar) → transição. Aprovar publica (``respondida``)."""
    return DecisaoResultadoSaida.de(
        svc.decidir(ator, protocolo, entrada.decisao, entrada.versao, entrada.justificativa)
    )


@router.post(
    "/{protocolo}/complementacao",
    response_model=DecisaoResultadoSaida,
    operation_id="revisao_pedir_complementacao",
    summary="Pede complementação ao solicitante (aguardando_revisao → aguardando_complementacao)",
)
def revisao_pedir_complementacao(
    ator: AtorEditar, svc: Servico, protocolo: str, entrada: PedidoComplementacaoEntrada
) -> DecisaoResultadoSaida:
    """O prazo é calculado pelo domínio; ``prazo`` enviado no corpo é ignorado (ADR-007)."""
    return DecisaoResultadoSaida.de(
        svc.pedir_complementacao(
            ator,
            protocolo,
            entrada.versao,
            [p.para_dominio() for p in entrada.pendencias],
            entrada.mensagem_ao_solicitante,
        )
    )


class ReprocessamentoEntrada(BaseModel):
    """Corpo opcional de ``revisao_reprocessar``. ``orientacao`` fica fora do MVP (#256)."""

    model_config = ConfigDict(extra="forbid")

    orientacao: str | None = Field(default=None, max_length=2000)

    @field_validator("orientacao")
    @classmethod
    def _sem_orientacao(cls, valor: str | None) -> str | None:
        if valor is not None and valor.strip():
            raise ErroValidacaoPublica(MSG_ORIENTACAO)
        return None


@router.post(
    "/{protocolo}/reprocessamento",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=DecisaoResultadoSaida,
    operation_id="revisao_reprocessar",
    summary="Regerar com IA (em_correcao) ou tentar de novo (erro_processamento) → em_processamento",
)
def revisao_reprocessar(
    ator: AtorEditar,
    svc: Servico,
    protocolo: str,
    request: Request,
    tarefas: BackgroundTasks,
    entrada: Annotated[ReprocessamentoEntrada | None, Body()] = None,
) -> DecisaoResultadoSaida:
    """202 e, depois da resposta, o Workflow com motivo ``reprocessamento`` ou ``retentativa``.

    Outra situação (inclusive um pedido repetido, já em ``em_processamento``) → 409, sem novo
    disparo. Com ``orientacao`` → 422: o Workflow ainda não a usa (RF12, PDF §9; #256).
    """
    del entrada  # só valida: ``orientacao`` preenchida já virou 422 no modelo
    disparo = getattr(request.app.state, "processamento", None)
    if disparo is None:  # sem Workflow, o pedido ficaria preso em em_processamento
        raise ServicoIndisponivel(MSG_SEM_PROCESSAMENTO)
    resultado = svc.reprocessar(ator, protocolo)
    disparo.agendar(tarefas, resultado.decisao.protocolo, resultado.motivo)
    return DecisaoResultadoSaida.de(resultado.decisao)
