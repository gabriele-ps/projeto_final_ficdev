"""Routers ``/v1/solicitacoes`` e ``/v1/anexos`` (tags ``solicitacoes`` e ``anexos`` do contrato).

Operações: ``solicitacoes_criar``, ``solicitacoes_listar_minhas``, ``solicitacoes_obter``,
``anexos_enviar``, ``anexos_obter``, ``anexos_baixar`` e ``anexos_excluir`` (#28) e
``solicitacoes_complementar`` (#114). Todas exigem ``solicitacao:propria`` (``exige``); a posse é conferida no
domínio (:mod:`seplag_ia.dominio.solicitacoes`), com 404 para quem não é dono.

Criar uma solicitação dispara o Workflow ``ProcessarSolicitacao`` em segundo plano
(:mod:`seplag_ia.api.processamento`, #179); complementar também, com ``motivo="complementacao"``.

Fora do MVP (docs/05 §3): ``solicitacoes_cancelar`` e ``solicitacoes_exportar_resposta`` (RF28).

Aqui só há tradução HTTP ↔ domínio. As respostas seguem os schemas ``SolicitacaoDetalhe``,
``SolicitacaoResumo``, ``EventoLinhaTempoPublico``, ``PendenciaPublica``, ``RespostaPublicada`` e
``Anexo``: nunca trazem o estado interno.

Em ``preview``/``producao``, persistência em memória ou cifrador sem ``seguro_para_producao``
deixam estas rotas em 503 ``servico-indisponivel`` (mesmo padrão da autenticação, #26).
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictFloat,
    StrictInt,
    field_validator,
    model_validator,
)

from seplag_ia.api.auth import UsuarioAutenticado
from seplag_ia.api.multipart import extrair_arquivo, ler_corpo_limitado
from seplag_ia.api.permissoes import exige
from seplag_ia.core.banco import banco_da_configuracao
from seplag_ia.core.config import AMBIENTES_PUBLICADOS, Configuracao
from seplag_ia.core.erros import ErroValidacaoPublica, ServicoIndisponivel
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.permissoes import Permissao
from seplag_ia.dominio.situacao_publica import EventoPublico, situacoes_publicas_do_filtro
from seplag_ia.dominio.solicitacoes import (
    DESCRICAO_MINIMA_CARACTERES,
    MAX_CAMPOS,
    MAX_CHAVE_CAMPO,
    MAX_TEXTO_CAMPO,
    MSG_DESCRICAO_CURTA,
    DetalhePublico,
    EntradaComplementacao,
    EntradaSolicitacao,
    PendenciaPublica,
    RegistroAnexo,
    ResumoPublico,
    ServicoSolicitacoes,
)
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres

log = logging.getLogger("seplag_ia.api.solicitacoes")

MSG_INDISPONIVEL = "Solicitações indisponíveis: persistência não configurada."
PADRAO_PROTOCOLO = r"^SEPLAG-\d{4}-\d{6}$"

CodigoServico = Literal[
    "GERAL", "SEP01", "SEP02", "SEP03", "SEP04", "SEP05", "SEP06", "SEP07", "SEP08", "SEP09", "SEP10"
]


# --------------------------------------------------------------------------- serviço
def _inseguro_em_ambiente_publicado(servico: ServicoSolicitacoes) -> bool:
    """Memória ou cifrador sem ``seguro_para_producao`` verdadeiro (ausente conta como falso)."""
    cifrador_seguro = getattr(servico.cifrador, "seguro_para_producao", False) is True
    return isinstance(servico.repositorio, PersistenciaSolicitacoesEmMemoria) or not cifrador_seguro


def preparar_solicitacoes(
    config: Configuracao, servico: ServicoSolicitacoes | None = None
) -> ServicoSolicitacoes | None:
    """Serviço que a API vai usar, ou ``None`` (rotas em 503) se não for seguro publicá-lo.

    Em ``preview``/``producao``, memória (dados somem entre instâncias) ou o cifrador de teste
    (texto livre sem sigilo) ficam proibidos: a API sobe, mas estas rotas respondem 503.
    """
    inseguro = servico is None or _inseguro_em_ambiente_publicado(servico)
    if config.ambiente in AMBIENTES_PUBLICADOS and inseguro:
        log.error(
            "solicitacoes_indisponiveis",
            extra={
                "dados": {
                    "ambiente": config.ambiente,
                    "motivo": "persistência em memória ou cifrador de teste em ambiente publicado",
                }
            },
        )
        return None
    return servico or criar_servico_padrao(config)


def criar_servico_padrao(config: Configuracao | None = None) -> ServicoSolicitacoes:
    """Serviço com o catálogo de ``config/dominio`` e o cifrador de teste (dev/teste).

    Com ``DATABASE_URL`` na configuração, persistência Postgres; sem ela, em memória.
    """
    cifrador = CifradorDeTeste()  # TODO(#298): cifrador real (pgcrypto) para preview/produção.
    url = config.database_url.get_secret_value() if config and config.database_url else None
    banco = banco_da_configuracao(url, config.database_papel if config else None)
    persistencia: PersistenciaSolicitacoesEmMemoria | PersistenciaSolicitacoesPostgres
    if banco is not None:
        persistencia = PersistenciaSolicitacoesPostgres(banco, cifrador)
    else:
        persistencia = PersistenciaSolicitacoesEmMemoria()
    return ServicoSolicitacoes(persistencia, persistencia.anexos(), carregar_catalogo(), cifrador)


def servico_solicitacoes(request: Request) -> ServicoSolicitacoes:
    """Serviço guardado em ``app.state.solicitacoes``; ausente → 503 ``servico-indisponivel``."""
    svc = getattr(request.app.state, "solicitacoes", None)
    if svc is None:
        raise ServicoIndisponivel(MSG_INDISPONIVEL)
    return svc


Servico = Annotated[ServicoSolicitacoes, Depends(servico_solicitacoes)]
Usuario = Annotated[UsuarioAutenticado, exige(Permissao.SOLICITACAO_PROPRIA)]


# --------------------------------------------------------------------------- schemas
ValorCampo = str | StrictInt | StrictFloat | StrictBool | None


def _validar_campos(valor: dict[str, ValorCampo]) -> dict[str, ValorCampo]:
    """Mesmos limites de ``SolicitacaoEntrada.campos`` no contrato 1.4.0 (maxProperties, propertyNames)."""
    if len(valor) > MAX_CAMPOS:
        raise ErroValidacaoPublica(f"Envie no máximo {MAX_CAMPOS} campos.")
    if any(not 1 <= len(chave) <= MAX_CHAVE_CAMPO for chave in valor):
        raise ErroValidacaoPublica(f"O nome de cada campo deve ter de 1 a {MAX_CHAVE_CAMPO} caracteres.")
    if any(isinstance(v, str) and len(v) > MAX_TEXTO_CAMPO for v in valor.values()):
        raise ErroValidacaoPublica(f"Cada campo aceita até {MAX_TEXTO_CAMPO} caracteres.")
    return valor


def _sem_anexo_repetido(valor: list[UUID]) -> list[UUID]:
    if len(set(valor)) != len(valor):
        raise ErroValidacaoPublica("Não repita o mesmo anexo.")
    return valor


class SolicitacaoEntrada(BaseModel):
    """Schema ``SolicitacaoEntrada``. Faltas de campos/anexos do serviço não bloqueiam (RN02)."""

    servico: CodigoServico
    descricao: str = Field(max_length=5000)
    campos: dict[str, ValorCampo] = Field(default_factory=dict)
    anexo_ids: list[UUID] = Field(default_factory=list, max_length=10)
    conversa_id: UUID | None = None
    protocolo_origem: str | None = Field(default=None, pattern=PADRAO_PROTOCOLO)

    @field_validator("descricao")
    @classmethod
    def _descricao(cls, valor: str) -> str:
        # Mesmo critério do minLength do contrato (sem strip); só espaços é regra à parte.
        if len(valor) < DESCRICAO_MINIMA_CARACTERES or not valor.strip():
            raise ErroValidacaoPublica(MSG_DESCRICAO_CURTA)
        return valor

    @field_validator("campos")
    @classmethod
    def _campos(cls, valor: dict[str, ValorCampo]) -> dict[str, ValorCampo]:
        return _validar_campos(valor)

    @field_validator("anexo_ids")
    @classmethod
    def _sem_repetidos(cls, valor: list[UUID]) -> list[UUID]:
        return _sem_anexo_repetido(valor)

    def para_dominio(self) -> EntradaSolicitacao:
        return EntradaSolicitacao(
            servico=self.servico,
            descricao=self.descricao,
            campos=dict(self.campos),
            anexo_ids=tuple(self.anexo_ids),
            conversa_id=self.conversa_id,
            protocolo_origem=self.protocolo_origem,
        )


class ComplementacaoEntrada(BaseModel):
    """Schema ``ComplementacaoEntrada``: texto (1..5000), campos e até 10 anexos, ao menos um item.

    ``campos`` segue os mesmos limites da criação (a junção com os anteriores é conferida no
    domínio). ``texto`` nulo é recusado (o contrato pede ``string``).
    """

    texto: str | None = Field(default=None, min_length=1, max_length=5000)
    campos: dict[str, ValorCampo] = Field(default_factory=dict)
    anexo_ids: list[UUID] = Field(default_factory=list, max_length=10)

    @model_validator(mode="before")
    @classmethod
    def _corpo(cls, dados: Any) -> Any:
        if isinstance(dados, dict):
            if not dados:  # minProperties: 1
                raise ErroValidacaoPublica("Envie o texto, os campos ou os anexos pedidos.")
            if "texto" in dados and dados["texto"] is None:
                raise ErroValidacaoPublica("O texto não pode ser nulo.")
        return dados

    @field_validator("texto")
    @classmethod
    def _texto(cls, valor: str | None) -> str | None:
        if valor is not None and not valor.strip():
            raise ErroValidacaoPublica("O texto não pode ficar em branco.")
        return valor

    @field_validator("campos")
    @classmethod
    def _campos(cls, valor: dict[str, ValorCampo]) -> dict[str, ValorCampo]:
        return _validar_campos(valor)

    @field_validator("anexo_ids")
    @classmethod
    def _sem_repetidos(cls, valor: list[UUID]) -> list[UUID]:
        return _sem_anexo_repetido(valor)

    @model_validator(mode="after")
    def _com_conteudo(self) -> ComplementacaoEntrada:
        # Uma complementação vazia ({"campos": {}}, chave desconhecida) não pode mudar o estado.
        if self.texto is None and not self.campos and not self.anexo_ids:
            raise ErroValidacaoPublica("Envie o texto, os campos ou os anexos pedidos.")
        return self

    def para_dominio(self) -> EntradaComplementacao:
        return EntradaComplementacao(
            texto=self.texto, campos=dict(self.campos), anexo_ids=tuple(self.anexo_ids)
        )


class AnexoSaida(BaseModel):
    """Schema ``Anexo``."""

    id: UUID
    nome_arquivo: str
    tipo: str
    tamanho_bytes: int
    sha256: str
    protocolo: str | None
    situacao_extracao: Literal["pendente", "extraido", "erro"]
    criado_em: datetime

    @classmethod
    def de(cls, anexo: RegistroAnexo) -> AnexoSaida:
        return cls(
            id=anexo.id,
            nome_arquivo=anexo.nome_arquivo,
            tipo=anexo.tipo.value,
            tamanho_bytes=anexo.tamanho_bytes,
            sha256=anexo.sha256,
            protocolo=anexo.protocolo,
            situacao_extracao=anexo.situacao_extracao,  # type: ignore[arg-type]
            criado_em=anexo.criado_em,
        )


class EventoLinhaTempoPublico(BaseModel):
    """Schema ``EventoLinhaTempoPublico`` (fechado)."""

    model_config = ConfigDict(extra="forbid")

    situacao: str
    quando: datetime
    descricao_publica: str

    @classmethod
    def de(cls, evento: EventoPublico) -> EventoLinhaTempoPublico:
        return cls(
            situacao=evento.situacao.value, quando=evento.quando, descricao_publica=evento.descricao_publica
        )


def _pendencia(p: PendenciaPublica) -> dict[str, Any]:
    """``PendenciaPublica``: sem regra de prazo (orientação da resposta), só código e texto."""
    corpo: dict[str, Any] = {"codigo": p.codigo.value, "descricao": p.descricao}
    if p.prazo_interno_simulacao is not None:
        corpo.update(
            prazo=p.prazo,
            fonte_prazo=dict(p.fonte_prazo) if p.fonte_prazo else None,
            prazo_interno_simulacao=p.prazo_interno_simulacao,
        )
    return corpo


class SolicitacaoResumo(BaseModel):
    """Schema ``SolicitacaoResumo`` (só situação pública)."""

    protocolo: str
    servico: str
    situacao: str
    prazo: date | None
    criada_em: datetime
    atualizada_em: datetime

    @classmethod
    def de(cls, resumo: ResumoPublico) -> SolicitacaoResumo:
        return cls(
            protocolo=resumo.protocolo,
            servico=resumo.servico,
            situacao=resumo.situacao.value,
            prazo=resumo.prazo,
            criada_em=resumo.criada_em,
            atualizada_em=resumo.atualizada_em,
        )


class SolicitacaoDetalhe(SolicitacaoResumo):
    """Schema ``SolicitacaoDetalhe``."""

    descricao: str
    campos: dict[str, Any]
    anexos: list[AnexoSaida]
    linha_do_tempo: list[EventoLinhaTempoPublico]
    pendencias: list[dict[str, Any]]
    mensagem_complementacao: str | None
    protocolo_origem: str | None
    resposta: dict[str, Any] | None

    @classmethod
    def de_detalhe(cls, detalhe: DetalhePublico) -> SolicitacaoDetalhe:
        resposta = detalhe.resposta
        return cls(
            **SolicitacaoResumo.de(detalhe.resumo).model_dump(),
            descricao=detalhe.descricao,
            campos=dict(detalhe.campos),
            anexos=[AnexoSaida.de(a) for a in detalhe.anexos],
            linha_do_tempo=[EventoLinhaTempoPublico.de(e) for e in detalhe.linha_do_tempo],
            pendencias=[_pendencia(p) for p in detalhe.pendencias],
            mensagem_complementacao=detalhe.mensagem_complementacao,
            protocolo_origem=detalhe.protocolo_origem,
            resposta=(
                {
                    "protocolo": resposta.protocolo,
                    "categoria": resposta.categoria,
                    "minuta_resposta": resposta.minuta_resposta,
                    "fontes": [dict(f) for f in resposta.fontes],
                    "pendencias": [_pendencia(p) for p in resposta.pendencias],
                    "versao": resposta.versao,
                    "publicada_em": resposta.publicada_em,
                }
                if resposta
                else None
            ),
        )


class PaginaSolicitacoes(BaseModel):
    """``Paginacao`` + ``itens`` de ``SolicitacaoResumo``."""

    itens: list[SolicitacaoResumo]
    total: int
    pagina: int
    por_pagina: int


# --------------------------------------------------------------------------- rotas: solicitações
router = APIRouter(prefix="/solicitacoes", tags=["solicitacoes"])


def _usuario_id(usuario: UsuarioAutenticado) -> UUID:
    return UUID(usuario.id)


@router.get(
    "",
    response_model=PaginaSolicitacoes,
    operation_id="solicitacoes_listar_minhas",
    summary="Minhas solicitações (RF19)",
)
def solicitacoes_listar_minhas(
    usuario: Usuario,
    svc: Servico,
    situacao: Annotated[list[SituacaoSolicitacao] | None, Query()] = None,
    pagina: Annotated[int, Query(ge=1)] = 1,
    por_pagina: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PaginaSolicitacoes:
    """Só as do usuário do token, mais novas primeiro. O filtro é convertido para a situação pública."""
    filtro = situacoes_publicas_do_filtro(situacao) if situacao else None
    resultado = svc.listar_minhas(_usuario_id(usuario), filtro, pagina, por_pagina)
    return PaginaSolicitacoes(
        itens=[SolicitacaoResumo.de(r) for r in resultado.itens],
        total=resultado.total,
        pagina=resultado.pagina,
        por_pagina=resultado.por_pagina,
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=SolicitacaoDetalhe,
    operation_id="solicitacoes_criar",
    summary="Abre solicitação formal e gera o protocolo SEPLAG-AAAA-NNNNNN (RF01, RN01, RN02)",
)
def solicitacoes_criar(
    usuario: Usuario,
    svc: Servico,
    entrada: SolicitacaoEntrada,
    request: Request,
    response: Response,
    tarefas: BackgroundTasks,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=16, max_length=64)],
) -> SolicitacaoDetalhe:
    """201 com ``Location``; repetição com a mesma chave e o mesmo corpo → 200 + ``Idempotency-Replayed``.

    Depois da resposta, dispara o Workflow ``ProcessarSolicitacao`` com ``motivo="criacao"`` (#179).
    Na repetição também: se o primeiro disparo se perdeu, este retoma; se a solicitação já saiu de
    ``recebida``/``em_processamento``, o Workflow a ignora.
    """
    criacao = svc.criar(_usuario_id(usuario), entrada.para_dominio(), idempotency_key)
    protocolo = criacao.detalhe.resumo.protocolo
    disparo = getattr(request.app.state, "processamento", None)
    if disparo is not None:
        disparo.agendar(tarefas, protocolo, "criacao")
    if criacao.repetida:
        response.status_code = status.HTTP_200_OK
        response.headers["Idempotency-Replayed"] = "true"
    else:
        response.headers["Location"] = f"/v1/solicitacoes/{protocolo}"
    return SolicitacaoDetalhe.de_detalhe(criacao.detalhe)


@router.get(
    "/{protocolo}",
    response_model=SolicitacaoDetalhe,
    operation_id="solicitacoes_obter",
    summary="Detalhe do protocolo com linha do tempo, pendências e resposta aprovada (RF19)",
)
def solicitacoes_obter(usuario: Usuario, svc: Servico, protocolo: str) -> SolicitacaoDetalhe:
    """Só do dono (de outro usuário ou com formato inválido → 404, sem revelar existência)."""
    return SolicitacaoDetalhe.de_detalhe(svc.obter(_usuario_id(usuario), protocolo))


@router.post(
    "/{protocolo}/complementacao",
    response_model=SolicitacaoDetalhe,
    operation_id="solicitacoes_complementar",
    summary="Solicitante envia a complementação pedida (aguardando_complementacao → em_processamento)",
)
def solicitacoes_complementar(
    usuario: Usuario,
    svc: Servico,
    protocolo: str,
    entrada: ComplementacaoEntrada,
    request: Request,
    response: Response,
    tarefas: BackgroundTasks,
    idempotency_key: Annotated[str, Header(alias="Idempotency-Key", min_length=16, max_length=64)],
) -> SolicitacaoDetalhe:
    """200 com o detalhe; fora de ``aguardando_complementacao`` → 409 com a situação pública.

    De outro usuário → 404. Repetição com a mesma chave e o mesmo corpo → 200 +
    ``Idempotency-Replayed`` e **sem** novo disparo. Depois da resposta, dispara o Workflow
    ``ProcessarSolicitacao`` com ``motivo="complementacao"`` (rodada nova).
    """
    resultado = svc.complementar(_usuario_id(usuario), protocolo, entrada.para_dominio(), idempotency_key)
    if resultado.repetida:
        response.headers["Idempotency-Replayed"] = "true"
    else:
        disparo = getattr(request.app.state, "processamento", None)
        if disparo is not None:
            disparo.agendar(tarefas, resultado.detalhe.resumo.protocolo, "complementacao")
    return SolicitacaoDetalhe.de_detalhe(resultado.detalhe)


# --------------------------------------------------------------------------- rotas: anexos
router_anexos = APIRouter(prefix="/anexos", tags=["anexos"])


@router_anexos.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=AnexoSaida,
    operation_id="anexos_enviar",
    summary="Envia um arquivo (≤ 4 MB) para usar em solicitação, complementação ou mensagem do chat (RF02)",
)
async def anexos_enviar(usuario: Usuario, svc: Servico, request: Request) -> AnexoSaida:
    """``multipart/form-data`` com o campo ``arquivo``. > 4 MB → 413; tipo fora da lista → 422."""
    # TODO(#298): limite de 10 uploads/h por usuário (RNF-SEG-06, tabela de rate limit no Postgres).
    corpo = await ler_corpo_limitado(request.stream(), request.headers.get("content-length"))
    # Parsing e validação gastam CPU: rodam no threadpool para não travar o event loop.
    nome, conteudo = await run_in_threadpool(extrair_arquivo, corpo, request.headers.get("content-type"))
    anexo = await run_in_threadpool(svc.enviar_anexo, _usuario_id(usuario), nome, conteudo)
    return AnexoSaida.de(anexo)


@router_anexos.get(
    "/{anexo_id}",
    response_model=AnexoSaida,
    operation_id="anexos_obter",
    summary="Metadados de um anexo do próprio usuário",
)
def anexos_obter(usuario: Usuario, svc: Servico, anexo_id: str) -> AnexoSaida:
    """De outro usuário ou id inválido → 404."""
    return AnexoSaida.de(svc.obter_anexo(_usuario_id(usuario), anexo_id))


@router_anexos.delete(
    "/{anexo_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    operation_id="anexos_excluir",
    summary="Remove um anexo ainda não vinculado a solicitação",
)
def anexos_excluir(usuario: Usuario, svc: Servico, anexo_id: str) -> Response:
    """Vinculado a uma solicitação → 409; de outro usuário → 404."""
    svc.excluir_anexo(_usuario_id(usuario), anexo_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router_anexos.get(
    "/{anexo_id}/conteudo",
    response_class=Response,
    operation_id="anexos_baixar",
    summary="Baixa o arquivo original de um anexo do próprio usuário",
)
def anexos_baixar(usuario: Usuario, svc: Servico, anexo_id: str) -> Response:
    """``application/octet-stream`` com ``Content-Disposition: attachment`` (nome já saneado)."""
    anexo, conteudo = svc.baixar_anexo(_usuario_id(usuario), anexo_id)
    return Response(
        content=conteudo,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{anexo.nome_arquivo}"',
            "Cache-Control": "no-store",
        },
    )
