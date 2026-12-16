"""Router ``/v1/relatorios`` (tag ``relatorio`` do contrato): relatório gerencial (#34; RF08, RF09).

Operações: ``relatorios_listar``, ``relatorios_gerar``, ``relatorios_obter``,
``relatorios_listar_versoes``, ``relatorios_editar``, ``relatorios_diff``, ``relatorios_decidir``,
``relatorios_regerar`` e ``relatorios_exportar`` (só ``md`` no MVP; ``pdf`` → 422, ``docs/05``).

Aqui só há tradução HTTP ↔ domínio (:mod:`seplag_ia.dominio.relatorios`). Cada rota declara o
``x-permissao`` do contrato com ``exige``; o ``id`` do ator vem sempre do token.

Persistência: a mesma das solicitações (memória sem ``DATABASE_URL``, Postgres com ela). Portas
reais (#234): o snapshot vem de ``gold.snapshot_indicadores`` (só com Postgres) e a minuta, da IA
(só com ``OPENAI_API_KEY``). Sem a chave, gerar, regerar e editar respondem 503; sem Postgres, só
gerar responde 503 (ver ``docs/nucleo/relatorio-gerencial.md``).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, Response, status
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, model_validator

from seplag_ia.api.auth import Servico as ServicoAuth
from seplag_ia.api.auth import UsuarioAutenticado
from seplag_ia.api.permissoes import exige
from seplag_ia.api.revisao import DecisaoEntrada, VersaoResumoSaida
from seplag_ia.api.solicitacoes import CodigoServico
from seplag_ia.core.config import Configuracao
from seplag_ia.core.erros import ErroValidacaoPublica, ServicoIndisponivel
from seplag_ia.dominio.dashboard_postgres import FonteSnapshotPostgres
from seplag_ia.dominio.estados import SituacaoRelatorio, SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import Ator
from seplag_ia.dominio.permissoes import Papel, Permissao
from seplag_ia.dominio.relatorios import (
    DiffRelatorio,
    RelatorioDetalhe,
    ServicoRelatorios,
    VersaoResumoRelatorio,
)
from seplag_ia.dominio.relatorios_memoria import ArmazenamentoRelatoriosEmMemoria
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio, RedatorMinuta, RelatorioRegistro
from seplag_ia.dominio.relatorios_postgres import UnidadeDeTrabalhoRelatoriosPostgres
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres
from seplag_ia.ia.llm import ClienteLLM, carregar_configuracao_llm
from seplag_ia.ia.relatorio.redator import RedatorMinutaIA

log = logging.getLogger("seplag_ia.api.relatorios")

MSG_INDISPONIVEL = "Relatório gerencial indisponível: persistência não configurada."
MSG_PERIODO = "O fim do período não pode ser antes do início."

_PREFERENCIA_PAPEL = (Papel.GESTOR, Papel.ADMIN, Papel.AUDITOR, Papel.REVISOR, Papel.ATENDENTE)


# --------------------------------------------------------------------------- serviço
def _cliente_openai() -> ClienteLLM:  # pragma: no cover - chama a OpenAI de verdade
    from seplag_ia.ia.llm import ClienteOpenAI, RegistradorLog

    return ClienteOpenAI(carregar_configuracao_llm(), registrador=RegistradorLog())


def criar_redator(
    ambiente: Mapping[str, str] | None = None, fabrica_cliente: Callable[[], ClienteLLM] = _cliente_openai
) -> RedatorMinuta | None:
    """Redator da IA se houver ``OPENAI_API_KEY``; senão ``None`` (gerar, regerar e editar → 503).

    O cliente só é montado na primeira geração. ``LLM_*`` inválida também deixa só o relatório em 503.
    """
    try:
        api_key = carregar_configuracao_llm(ambiente).api_key
    except ValueError as erro:
        log.error("relatorio_sem_redator", extra={"dados": {"motivo": type(erro).__name__}})
        return None
    if api_key is None:
        log.warning("relatorio_sem_redator", extra={"dados": {"motivo": "OPENAI_API_KEY ausente"}})
        return None
    return RedatorMinutaIA(fabrica_cliente)


def criar_servico_relatorios(
    solicitacoes: ServicoSolicitacoes | None, redator: RedatorMinuta | None = None
) -> ServicoRelatorios | None:
    """Relatórios sobre a **mesma** persistência das solicitações (memória ou Postgres).

    Com Postgres, o snapshot vem de ``gold.snapshot_indicadores``; em memória não há gold, então
    gerar responde 503. ``redator``: a minuta da IA (:func:`criar_redator`); ``None`` → 503 também
    ao regerar e editar. Fila, consulta, decisão e exportação funcionam sempre.
    """
    if solicitacoes is None:
        return None
    repositorio = solicitacoes.repositorio
    if isinstance(repositorio, PersistenciaSolicitacoesPostgres):
        banco = repositorio.banco
        return ServicoRelatorios(
            lambda: UnidadeDeTrabalhoRelatoriosPostgres(banco), FonteSnapshotPostgres(banco), redator
        )
    if isinstance(repositorio, PersistenciaSolicitacoesEmMemoria):
        armazenamento = ArmazenamentoRelatoriosEmMemoria(repositorio.armazenamento)
        return ServicoRelatorios(armazenamento.unidade_de_trabalho, redator=redator)
    return None


def preparar_relatorios(
    config: Configuracao, solicitacoes: ServicoSolicitacoes | None, servico: ServicoRelatorios | None = None
) -> ServicoRelatorios | None:
    """Serviço que a API vai usar. Segue as solicitações: sem elas, o relatório também fica em 503."""
    del config  # a decisão de segurança já foi tomada em ``preparar_solicitacoes``
    if solicitacoes is None:
        return None
    return servico or criar_servico_relatorios(solicitacoes, criar_redator())


def servico_relatorios(request: Request) -> ServicoRelatorios:
    """Serviço guardado em ``app.state.relatorios``; ausente → 503 ``servico-indisponivel``."""
    svc = getattr(request.app.state, "relatorios", None)
    if svc is None:
        raise ServicoIndisponivel(MSG_INDISPONIVEL)
    return svc


Servico = Annotated[ServicoRelatorios, Depends(servico_relatorios)]


def _ator(usuario: UsuarioAutenticado, auth: Any) -> Ator:
    """Ator humano: ``id`` do token, permissões atuais dos papéis e o papel gravado na auditoria."""
    validas = {p.value for p in Permissao}
    permissoes = frozenset(Permissao(p) for p in auth.permissoes_do_usuario(usuario.id) if p in validas)
    papel = next((p for p in _PREFERENCIA_PAPEL if p.value in usuario.papeis), Papel.SOLICITANTE)
    return Ator.equipe(UUID(usuario.id), papel, permissoes)


def _ator_gerar(
    usuario: Annotated[UsuarioAutenticado, exige(Permissao.RELATORIO_GERAR)], auth: ServicoAuth
) -> Ator:
    return _ator(usuario, auth)


def _ator_aprovar(
    usuario: Annotated[UsuarioAutenticado, exige(Permissao.RELATORIO_APROVAR)], auth: ServicoAuth
) -> Ator:
    return _ator(usuario, auth)


AtorGerar = Annotated[Ator, Depends(_ator_gerar)]
AtorAprovar = Annotated[Ator, Depends(_ator_aprovar)]


# --------------------------------------------------------------------------- schemas
class FiltrosIndicadoresEntrada(BaseModel):
    """Schema ``FiltrosIndicadores`` (no corpo de ``relatorios_gerar``, ``inicio`` e ``fim`` obrigatórios)."""

    inicio: date
    fim: date
    servicos: list[CodigoServico] | None = None
    situacoes: list[SituacaoSolicitacao] | None = None

    @model_validator(mode="after")
    def _periodo(self) -> FiltrosIndicadoresEntrada:
        if self.fim < self.inicio:
            raise ErroValidacaoPublica(MSG_PERIODO)
        return self

    def para_dominio(self) -> FiltrosRelatorio:
        return FiltrosRelatorio(
            self.inicio,
            self.fim,
            tuple(self.servicos or ()),
            tuple(s.value for s in self.situacoes or ()),
        )


class EdicaoRelatorioEntrada(BaseModel):
    """Corpo de ``relatorios_editar``."""

    versao_base: int = Field(ge=1)
    texto_markdown: str = Field(min_length=1)


def _filtros(filtros: FiltrosRelatorio) -> dict[str, Any]:
    return filtros.como_json()


def _resumo(registro: RelatorioRegistro) -> dict[str, Any]:
    """Schema ``RelatorioResumo``."""
    return {
        "id": str(registro.id),
        "situacao": registro.situacao.value,
        "filtros": _filtros(registro.filtros),
        "versao_atual": registro.versao_atual,
        "criado_em": registro.criado_em.isoformat(),
    }


def _relatorio(detalhe: RelatorioDetalhe) -> dict[str, Any]:
    """Schema ``Relatorio``: campos opcionais não nulos no contrato saem só quando existem."""
    versao = detalhe.versao
    corpo = _resumo(detalhe.registro) | {
        "texto_markdown": versao.texto_markdown,
        "versao_dados": versao.snapshot.versao_dados,
        "snapshot": dict(versao.snapshot.conteudo),
        "indicadores_usados": list(versao.indicadores_usados),
        "alertas": list(versao.alertas),
        "revisao": None,
        "pode_aprovar": detalhe.pode_aprovar,
        "motivo_nao_pode_aprovar": detalhe.motivo_nao_pode_aprovar,
    }
    if versao.modelo:
        corpo["modelo"] = versao.modelo
    if versao.prompt_versao:
        corpo["prompt_versao"] = versao.prompt_versao
    if detalhe.revisao is not None:
        revisao = detalhe.revisao
        corpo["revisao"] = {
            "decisao": revisao.decisao.value,
            "revisor": revisao.revisor,
            "decidido_em": revisao.decidida_em.isoformat(),
            "versao": revisao.versao,
        }
        if revisao.justificativa:
            corpo["revisao"]["justificativa"] = revisao.justificativa
    return corpo


def _versao_resumo(v: VersaoResumoRelatorio) -> VersaoResumoSaida:
    return VersaoResumoSaida(
        versao=v.versao,
        criada_em=v.criada_em,
        origem=v.origem.value,
        editado_por=v.editado_por,
        situacao=v.situacao,
    )


def _diff(d: DiffRelatorio) -> dict[str, Any]:
    return {
        "de": d.de,
        "para": d.para,
        "alteracoes": [
            {"campo": a.campo, "tipo": a.tipo, "antes": a.antes, "depois": a.depois} for a in d.alteracoes
        ],
        "diff_unificado": d.diff_unificado,
    }


class PaginaRelatorios(BaseModel):
    """``Paginacao`` + ``itens`` de ``RelatorioResumo``."""

    itens: list[dict[str, Any]]
    total: int
    pagina: int
    por_pagina: int


# --------------------------------------------------------------------------- rotas
router = APIRouter(prefix="/relatorios", tags=["relatorio"])


@router.get(
    "",
    response_model=PaginaRelatorios,
    operation_id="relatorios_listar",
    summary="Fila de relatórios gerenciais do gestor (RF09)",
)
def relatorios_listar(
    ator: AtorGerar,
    svc: Servico,
    situacao: Annotated[SituacaoRelatorio | None, Query()] = None,
    pagina: Annotated[int, Query(ge=1)] = 1,
    por_pagina: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PaginaRelatorios:
    """Mais recentes primeiro."""
    resultado = svc.listar(ator, situacao, pagina, por_pagina)
    return PaginaRelatorios(
        itens=[_resumo(r) for r in resultado.itens],
        total=resultado.total,
        pagina=resultado.pagina,
        por_pagina=resultado.por_pagina,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    operation_id="relatorios_gerar",
    summary="Gera a minuta do relatório gerencial a partir do snapshot das views gold (RF08)",
)
def relatorios_gerar(
    ator: AtorGerar,
    svc: Servico,
    entrada: FiltrosIndicadoresEntrada,
    response: Response,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=16, max_length=64)],
) -> dict[str, Any]:
    """201 com ``Location``; mesma chave e mesmos filtros → 200 + ``Idempotency-Replayed`` (sem IA)."""
    resultado = svc.gerar(ator, entrada.para_dominio(), idempotency_key)
    if resultado.repetido:
        response.status_code = status.HTTP_200_OK
        response.headers["Idempotency-Replayed"] = "true"
    else:
        response.headers["Location"] = f"/v1/relatorios/{resultado.relatorio.registro.id}"
    return _relatorio(resultado.relatorio)


@router.get(
    "/{relatorio_id}",
    operation_id="relatorios_obter",
    summary="Relatório com versão atual, snapshot, filtros e alertas do validador",
)
def relatorios_obter(ator: AtorGerar, svc: Servico, relatorio_id: UUID) -> dict[str, Any]:
    """O snapshot traz os dados, gráficos e fontes que o gestor confere."""
    return _relatorio(svc.obter(ator, relatorio_id))


@router.get(
    "/{relatorio_id}/versoes",
    response_model=list[VersaoResumoSaida],
    operation_id="relatorios_listar_versoes",
    summary="Versões do relatório",
)
def relatorios_listar_versoes(ator: AtorGerar, svc: Servico, relatorio_id: UUID) -> list[VersaoResumoSaida]:
    """Em ordem crescente."""
    return [_versao_resumo(v) for v in svc.listar_versoes(ator, relatorio_id)]


@router.post(
    "/{relatorio_id}/versoes",
    status_code=status.HTTP_201_CREATED,
    operation_id="relatorios_editar",
    summary="Gestor edita o texto — cria nova versão (o validador de números roda de novo)",
)
def relatorios_editar(
    ator: AtorGerar, svc: Servico, relatorio_id: UUID, entrada: EdicaoRelatorioEntrada
) -> dict[str, Any]:
    """``aprovado`` e ``reprovado`` → 409; ``versao_base`` desatualizada → 409 ``versao-desatualizada``."""
    return _relatorio(svc.editar(ator, relatorio_id, entrada.versao_base, entrada.texto_markdown))


@router.get(
    "/{relatorio_id}/diff",
    operation_id="relatorios_diff",
    summary="Diferença entre duas versões do relatório",
)
def relatorios_diff(
    ator: AtorGerar,
    svc: Servico,
    relatorio_id: UUID,
    de: Annotated[int, Query(ge=1)],
    para: Annotated[int, Query(ge=1)],
) -> dict[str, Any]:
    """Texto (diff unificado), alertas e versão dos dados."""
    return _diff(svc.diff(ator, relatorio_id, de, para))


@router.post(
    "/{relatorio_id}/decisao",
    operation_id="relatorios_decidir",
    summary="Aprovar, reprovar ou pedir correção do relatório (RF09)",
)
def relatorios_decidir(
    ator: AtorAprovar, svc: Servico, relatorio_id: UUID, entrada: DecisaoEntrada
) -> dict[str, Any]:
    """Só de ``aguardando_revisao``. Aprovar congela; versão com número fora do snapshot não é aprovada."""
    return _relatorio(svc.decidir(ator, relatorio_id, entrada.decisao, entrada.versao, entrada.justificativa))


@router.post(
    "/{relatorio_id}/regeracao",
    status_code=status.HTTP_201_CREATED,
    operation_id="relatorios_regerar",
    summary="Regera a minuta com o mesmo snapshot (após reprovação ou pedido de correção)",
)
def relatorios_regerar(ator: AtorGerar, svc: Servico, relatorio_id: UUID) -> dict[str, Any]:
    """De ``reprovado`` ou ``em_correcao`` → nova versão em ``aguardando_revisao``."""
    return _relatorio(svc.regerar(ator, relatorio_id))


@router.get(
    "/{relatorio_id}/exportacao",
    operation_id="relatorios_exportar",
    summary="Exporta o relatório aprovado em Markdown ou PDF (RF08, RF28)",
    response_class=PlainTextResponse,
)
def relatorios_exportar(
    ator: AtorGerar,
    svc: Servico,
    relatorio_id: UUID,
    formato: Annotated[Literal["md", "pdf"], Query()],
) -> PlainTextResponse:
    """Só o aprovado (senão 409). PDF fora do MVP → 422."""
    texto = svc.exportar(ator, relatorio_id, formato)
    return PlainTextResponse(
        texto,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="relatorio-{relatorio_id}.md"'},
    )
