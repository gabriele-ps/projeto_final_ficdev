"""Router ``/v1/conversas`` (tags ``conversas`` e ``mensagens`` do contrato; RF06, RF16) — #30.

Operações: ``conversas_listar``, ``conversas_criar``, ``conversas_obter``, ``conversas_excluir``,
``mensagens_listar`` e ``mensagens_enviar``. Todas exigem ``chat:usar``; a posse é conferida no
domínio (:mod:`seplag_ia.dominio.conversas`), com 404 para quem não é dono. O ``usuario_id`` vem
sempre do token.

Fora do MVP (docs/05, RF06 enxuto): ``conversas_atualizar`` (renomear, fixar, arquivar) e
``mensagens_registrar_feedback`` não são servidas. ``arquivadas=true`` funciona, mas sempre volta
vazio, porque nada arquiva conversas no MVP.

``POST .../mensagens``:

* ``Accept: text/event-stream`` → SSE ``inicio``, ``delta`` (o texto em pedaços), ``citacoes``,
  ``fim``; falha depois do ``inicio`` → evento ``erro`` com um ``Problema``. O ``tipo`` do JSON é
  sempre igual ao ``event:``. O serviço da IA devolve a resposta inteira; o "streaming" é da API.
* Qualquer outro ``Accept`` → ``RespostaAssistente`` em JSON; falha do LLM → 503.
* Sem LLM configurado (``OPENAI_API_KEY``) e sem ``servico_chat`` injetado → 503.

Com o LLM configurado, o ``ServicoChat`` é montado na **primeira** mensagem (indexa o acervo
Gemini em memória; a indexação usa cache de embeddings) e reaproveitado depois.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, date, datetime
from functools import partial
from typing import Annotated, Any, Literal, Protocol, get_args
from uuid import UUID, uuid4

from fastapi import APIRouter, Body, Depends, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, model_serializer

from seplag_ia.api.auth import UsuarioAutenticado
from seplag_ia.api.erros import corpo_problema
from seplag_ia.api.permissoes import exige
from seplag_ia.api.solicitacoes import AnexoSaida, CodigoServico
from seplag_ia.core.banco import Banco, banco_da_configuracao
from seplag_ia.core.config import AMBIENTES_PUBLICADOS, Configuracao
from seplag_ia.core.correlacao import correlation_id_atual
from seplag_ia.core.erros import ErroDominio, NaoEncontrado, ServicoIndisponivel
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.conversas import (
    MAX_ANEXOS_MENSAGEM,
    MAX_TAGS_MENSAGEM,
    MAX_TITULO,
    CitacaoRegistro,
    ConsultaAnexos,
    Conversa,
    Mensagem,
    RespostaChat,
    RespostaRegistrada,
    ServicoConversas,
    TurnoChat,
)
from seplag_ia.dominio.conversas_memoria import RepositorioConversasEmMemoria
from seplag_ia.dominio.conversas_postgres import RepositorioConversasPostgres
from seplag_ia.dominio.permissoes import Permissao
from seplag_ia.dominio.processamento_postgres import ProcessamentoPostgres
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.ia.agente import EntradaChat, MensagemConversa, ResultadoChat
from seplag_ia.ia.ferramentas import ConsultarAndamento
from seplag_ia.ia.ferramentas.andamento import FonteAndamento
from seplag_ia.ia.ferramentas.auditoria import RegistradorFerramentas, auditando_ferramentas
from seplag_ia.ia.ferramentas.auditoria_postgres import RegistradorFerramentasPostgres
from seplag_ia.ia.llm import ErroLLM, carregar_configuracao_llm, na_execucao, registrador_padrao
from seplag_ia.ia.rag import AcervoCompartilhado
from seplag_ia.ia.workflow import ExecucaoAgente, codigo_erro_execucao

log = logging.getLogger("seplag_ia.api.conversas")

MSG_INDISPONIVEL = "Conversas indisponíveis: persistência não configurada."
MSG_ASSISTENTE_INDISPONIVEL = "O assistente está indisponível agora. Tente de novo em instantes."
MSG_ASSISTENTE_SEM_LLM = "O assistente está indisponível: modelo de linguagem não configurado."
TAMANHO_DELTA = 80
"""Tamanho aproximado (caracteres) de cada evento ``delta``; o corte é sempre entre palavras."""


# --------------------------------------------------------------------------- assistente (IA)
class ServicoChatIA(Protocol):
    """O que a API usa do ``seplag_ia.ia.agente.ServicoChat`` (#54)."""

    def responder(self, entrada: EntradaChat) -> ResultadoChat: ...


def _citacao_do_rag(c: Any) -> CitacaoRegistro:
    return CitacaoRegistro(
        indice=c.indice,
        documento_id=c.documento_id,
        chunk_id=c.chunk_id or None,
        titulo=c.titulo,
        url=c.url,
        trecho=c.trecho,
        pagina=c.pagina,
        data_acesso=date.fromisoformat(c.data_acesso),
        revogado=c.revogado,
    )


RegistrarExecucao = Callable[[ExecucaoAgente, str | None], None]
"""Grava a linha de ``audit.execucao_agente`` (``ProcessamentoPostgres.registrar_execucao``)."""

_CODIGOS_SERVICO = frozenset(get_args(CodigoServico))  # a IA só pode sugerir código do contrato


class AssistenteChat:
    """Adapta o ``ServicoChat`` da IA ao turno do domínio e o monta na primeira chamada, se preciso.

    Args:
        servico: ``ServicoChat`` pronto (testes ou montagem explícita).
        fabrica: monta o ``ServicoChat`` sob demanda (uma vez; falha → 503 e nova tentativa depois).
        registrar_execucao: auditoria de cada resposta em ``audit.execucao_agente`` (``None`` = sem
            banco, só log). Falha nela nunca derruba a resposta.
        andamento: solicitações que a T3 ``consultar_andamento`` lê (``ServicoSolicitacoes``);
            ``None`` = o chat não consulta andamento (#219).
        registrar_ferramentas: destino das ferramentas acionadas (T1 e T3) em
            ``audit.chamada_ferramenta`` (#280). Só vale com ``registrar_execucao``: cada linha
            aponta para a execução ``chat`` da mensagem. Falha nele nunca derruba a resposta.
    """

    def __init__(
        self,
        servico: ServicoChatIA | None = None,
        fabrica: Callable[[], ServicoChatIA] | None = None,
        registrar_execucao: RegistrarExecucao | None = None,
        andamento: FonteAndamento | None = None,
        registrar_ferramentas: RegistradorFerramentas | None = None,
    ) -> None:
        if servico is None and fabrica is None:
            raise ValueError("Informe o serviço de chat ou a fábrica.")
        self._servico = servico
        self._fabrica = fabrica
        self._registrar_execucao = registrar_execucao
        self._andamento = andamento
        self._registrar_ferramentas = registrar_ferramentas
        self._trava = threading.Lock()

    def _obter(self) -> ServicoChatIA:
        if self._servico is None:
            with self._trava:
                if self._servico is None:
                    assert self._fabrica is not None
                    try:
                        self._servico = self._fabrica()
                    except Exception as erro:  # rede, chave inválida, acervo ilegível
                        log.error(
                            "assistente_montagem_falhou", extra={"dados": {"erro": type(erro).__name__}}
                        )
                        raise ServicoIndisponivel(MSG_ASSISTENTE_INDISPONIVEL) from None
        return self._servico

    def aquecer(self) -> None:
        """Monta o assistente (e indexa o acervo) antes da 1ª pergunta (#244).

        Feito para rodar em segundo plano quando a API liga. Já montado: não faz nada. Falha: fica
        só no log (``assistente_montagem_falhou``), e a 1ª pergunta tenta de novo, como antes.
        """
        if self._servico is not None:
            return
        try:
            self._obter()
        except ServicoIndisponivel:
            return
        log.info("assistente_aquecido")

    def responder(self, turno: TurnoChat) -> RespostaChat:
        """Chama a IA. ``ErroLLM`` vira 503 (as chamadas já foram registradas pelo cliente LLM).

        Os anexos não vão à IA: na v1 o assistente não lê o conteúdo (contrato 1.3.0, #84 L07).
        """
        servico = self._obter()
        entrada = EntradaChat(
            conversa_id=turno.conversa_id,
            texto=turno.texto,
            tags=list(turno.tags),
            historico=[
                MensagemConversa(papel="user" if m.papel == "usuario" else "assistant", texto=m.texto)
                for m in turno.historico
            ],
            resumo=turno.resumo,
            gerar_titulo=turno.gerar_titulo,
            andamento=self._consulta_andamento(turno),
        )
        try:
            r = self._responder_com_auditoria(servico, entrada, turno.mensagem_id)
        except ErroLLM as erro:
            log.warning("assistente_falhou", extra={"dados": {"erro": erro.tipo}})
            raise ServicoIndisponivel(MSG_ASSISTENTE_INDISPONIVEL) from None
        log.info(
            "assistente_respondeu",
            extra={
                "dados": {
                    "execucao_id": str(r.execucao_id),
                    "chamadas_llm": len(r.registros),
                    "teve_evidencia": r.teve_evidencia,
                    "citacoes": len(r.citacoes),
                    "motivo_bloqueio": r.motivo_bloqueio,
                }
            },
        )
        return RespostaChat(
            texto=r.texto,
            citacoes=tuple(_citacao_do_rag(c) for c in r.citacoes),
            teve_evidencia=r.teve_evidencia,
            oferta_solicitacao=r.oferta_solicitacao,
            servico_sugerido=r.servico_sugerido if r.servico_sugerido in _CODIGOS_SERVICO else None,
            titulo_sugerido=r.titulo_sugerido,
            resumo_atualizado=r.resumo_atualizado,
            bloqueada_por_guardrail=r.bloqueada_por_guardrail,
            resposta_do_sistema=r.resposta_do_sistema,
        )

    def _consulta_andamento(self, turno: TurnoChat) -> ConsultarAndamento | None:
        """T3 desta mensagem, presa ao usuário **do token** (``turno.usuario_id``), nunca ao texto (RN11)."""
        if self._andamento is None:
            return None
        do_usuario = [m.texto for m in turno.historico if m.papel == "usuario"]
        return ConsultarAndamento(self._andamento, turno.usuario_id, [*do_usuario, turno.texto])

    def _responder_com_auditoria(
        self, servico: ServicoChatIA, entrada: EntradaChat, mensagem_id: UUID
    ) -> ResultadoChat:
        """Responde dentro de uma execução ``chat`` (``alvo_id`` = mensagem da resposta, #218).

        A linha é aberta antes da IA para as chamadas em ``audit.chamada_llm`` apontarem para ela;
        é por esse vínculo que a gold soma o custo do chat.
        """
        if self._registrar_execucao is None:
            return servico.responder(entrada)
        iniciado_em = datetime.now(UTC)

        def gravar(
            status: str, custo_usd: float | None = None, erro: str | None = None, passos: int = 0
        ) -> None:
            assert self._registrar_execucao is not None
            try:
                self._registrar_execucao(
                    ExecucaoAgente(
                        id=em_curso.id,
                        alvo="chat",
                        alvo_id=mensagem_id,
                        status=status,
                        passos=passos,
                        custo_usd=custo_usd,
                        erro=erro,
                        iniciado_em=iniciado_em,
                        concluido_em=None if status == "em_andamento" else datetime.now(UTC),
                    ),
                    correlation_id_atual.get(),
                )
            except Exception as falha:  # banco fora: a resposta sai do mesmo jeito
                log.warning("falha_auditoria_chat", extra={"dados": {"erro_tipo": type(falha).__name__}})

        with na_execucao(uuid4()) as em_curso, auditando_ferramentas(self._registrar_ferramentas):
            gravar("em_andamento")
            try:
                r = servico.responder(entrada)
            except Exception as erro:
                tipo = erro.tipo if isinstance(erro, ErroLLM) else type(erro).__name__
                gravar("erro", em_curso.custo_usd(), codigo_erro_execucao(f"chat.{tipo}"))
                raise
            # passos = ferramentas usadas: a busca (é ela quem pede o embedding) e a T3 do andamento
            buscas = sum(c.operacao == "embeddings" for c in em_curso.registros)
            t3 = entrada.andamento
            consultas = t3.chamadas if isinstance(t3, ConsultarAndamento) else 0
            gravar("concluida", em_curso.custo_usd(r.registros), passos=buscas + consultas)
            return r


def montar_servico_chat_padrao(  # pragma: no cover - chama a OpenAI de verdade
    banco: Banco | None = None,
    acervo: AcervoCompartilhado | None = None,
) -> ServicoChatIA:
    """Monta o ``ServicoChat`` como em ``docs/ia/guia-integracao.md`` §1.

    ``banco``: grava as chamadas em ``audit.chamada_llm``; sem ele, só no log (#218).
    ``acervo``: índice em memória compartilhado com o Workflow (#217; padrão: um só do chat).
    """
    from seplag_ia.dominio.catalogo import carregar_catalogo
    from seplag_ia.ia.agente import MotorRag, ServicoChat
    from seplag_ia.ia.llm import ClienteOpenAI

    cliente = ClienteOpenAI(carregar_configuracao_llm(), registrador=registrador_padrao(banco))
    buscador = (acervo or AcervoCompartilhado()).buscador(cliente)
    return ServicoChat(MotorRag(buscador, cliente), cliente, carregar_catalogo())


def preparar_assistente(
    servico_chat: ServicoChatIA | None = None,
    ambiente: Mapping[str, str] | None = None,
    fabrica: Callable[[], ServicoChatIA] | None = None,
    banco: Banco | None = None,
    acervo: AcervoCompartilhado | None = None,
    andamento: FonteAndamento | None = None,
) -> AssistenteChat | None:
    """Assistente da API: o injetado; senão, com ``OPENAI_API_KEY``, montado ao ligar (#244).

    Sem os dois, ``None``: o envio de mensagem responde 503. ``banco`` (o das conversas) liga a
    auditoria em ``audit.execucao_agente`` e ``audit.chamada_llm``; sem ele, só o log. ``acervo`` é
    o índice compartilhado com o Workflow. ``andamento`` liga a T3 (#219). Com ``banco``, as
    ferramentas acionadas vão para ``audit.chamada_ferramenta`` (#280).
    """
    registrar = ProcessamentoPostgres(banco).registrar_execucao if banco is not None else None
    ferramentas = RegistradorFerramentasPostgres(banco) if banco is not None else None
    if servico_chat is not None:
        return AssistenteChat(
            servico_chat, registrar_execucao=registrar, andamento=andamento, registrar_ferramentas=ferramentas
        )
    try:
        api_key = carregar_configuracao_llm(ambiente).api_key
    except ValueError as erro:  # LLM_* inválida: só o chat fica indisponível, não a API inteira
        log.error("assistente_indisponivel", extra={"dados": {"motivo": type(erro).__name__}})
        return None
    if api_key is not None:
        fabrica = fabrica or partial(montar_servico_chat_padrao, banco, acervo)
        return AssistenteChat(
            fabrica=fabrica,
            registrar_execucao=registrar,
            andamento=andamento,
            registrar_ferramentas=ferramentas,
        )
    log.warning("assistente_indisponivel", extra={"dados": {"motivo": "OPENAI_API_KEY ausente"}})
    return None


# --------------------------------------------------------------------------- serviço de conversas
def preparar_conversas(
    config: Configuracao,
    servico: ServicoConversas | None = None,
    solicitacoes: ServicoSolicitacoes | None = None,
) -> ServicoConversas | None:
    """Serviço das conversas, ou ``None`` (rotas em 503) se não for seguro publicá-lo.

    Mesmo critério das solicitações: em ``preview``/``producao``, memória ou cifrador de teste → 503.
    """
    if servico is None:
        servico = criar_servico_padrao(config, solicitacoes.anexos if solicitacoes else None)
    cifrador_seguro = getattr(servico.cifrador, "seguro_para_producao", False) is True
    inseguro = isinstance(servico.repositorio, RepositorioConversasEmMemoria) or not cifrador_seguro
    if config.ambiente in AMBIENTES_PUBLICADOS and inseguro:
        log.error("conversas_indisponiveis", extra={"dados": {"ambiente": config.ambiente}})
        return None
    return servico


def banco_das_conversas(servico: ServicoConversas | None) -> Banco | None:
    """Banco em que as conversas são gravadas, ou ``None`` (memória ou conversas indisponíveis)."""
    repositorio = servico.repositorio if servico is not None else None
    return repositorio.banco if isinstance(repositorio, RepositorioConversasPostgres) else None


def criar_servico_padrao(config: Configuracao, anexos: ConsultaAnexos | None = None) -> ServicoConversas:
    """Postgres com ``DATABASE_URL``; sem ela, memória. Cifrador de teste (o real é da #298)."""
    cifrador = CifradorDeTeste()  # TODO(#298): cifrador real (pgcrypto) para preview/produção.
    url = config.database_url.get_secret_value() if config.database_url else None
    banco = banco_da_configuracao(url, config.database_papel)
    repositorio = RepositorioConversasPostgres(banco) if banco else RepositorioConversasEmMemoria()
    return ServicoConversas(repositorio, cifrador, anexos)


def servico_conversas(request: Request) -> ServicoConversas:
    svc = getattr(request.app.state, "conversas", None)
    if svc is None:
        raise ServicoIndisponivel(MSG_INDISPONIVEL)
    return svc


def assistente_chat(request: Request) -> AssistenteChat:
    assistente = getattr(request.app.state, "assistente", None)
    if assistente is None:
        raise ServicoIndisponivel(MSG_ASSISTENTE_SEM_LLM)
    return assistente


Servico = Annotated[ServicoConversas, Depends(servico_conversas)]
Assistente = Annotated[AssistenteChat, Depends(assistente_chat)]
Usuario = Annotated[UsuarioAutenticado, exige(Permissao.CHAT_USAR)]


# --------------------------------------------------------------------------- schemas
class ConversaEntrada(BaseModel):
    """Corpo opcional de ``conversas_criar``."""

    titulo: str | None = Field(default=None, max_length=MAX_TITULO)
    tags: list[CodigoServico] = Field(default_factory=list)


class MensagemEntrada(BaseModel):
    """Schema ``MensagemEntrada``."""

    texto: str = Field(min_length=1, max_length=4000)
    tags: list[CodigoServico] = Field(default_factory=list, max_length=MAX_TAGS_MENSAGEM)
    anexo_ids: list[UUID] = Field(default_factory=list, max_length=MAX_ANEXOS_MENSAGEM)


class ConversaSaida(BaseModel):
    """Schema ``Conversa``."""

    id: UUID
    titulo: str
    tags: list[str]
    fixada: bool
    arquivada: bool
    criada_em: datetime
    atualizada_em: datetime

    @classmethod
    def de(cls, c: Conversa) -> ConversaSaida:
        return cls(
            id=c.id,
            titulo=c.titulo,
            tags=list(c.tags),
            fixada=c.fixada,
            arquivada=c.arquivada,
            criada_em=c.criada_em,
            atualizada_em=c.atualizada_em,
        )


class CitacaoSaida(BaseModel):
    """Schema ``Citacao`` (``chunk_id`` só aparece quando existe: no contrato ele não é anulável)."""

    indice: int
    documento_id: str
    chunk_id: str | None = None
    titulo: str
    url: str
    trecho: str
    pagina: int | None
    data_acesso: date
    revogado: bool

    @model_serializer(mode="wrap")
    def _sem_chunk_nulo(self, serializar: Any) -> dict[str, Any]:
        dados: dict[str, Any] = serializar(self)
        if dados.get("chunk_id") is None:
            dados.pop("chunk_id", None)
        return dados

    @classmethod
    def de(cls, c: CitacaoRegistro) -> CitacaoSaida:
        return cls(
            indice=c.indice,
            documento_id=c.documento_id,
            chunk_id=c.chunk_id,
            titulo=c.titulo,
            url=c.url,
            trecho=c.trecho,
            pagina=c.pagina,
            data_acesso=c.data_acesso,
            revogado=c.revogado,
        )


class MensagemSaida(BaseModel):
    """Schema ``Mensagem`` (``feedback`` sempre nulo: RF26 está fora do MVP)."""

    id: UUID
    papel: Literal["usuario", "assistente"]
    conteudo: str
    tags: list[str]
    citacoes: list[CitacaoSaida]
    teve_evidencia: bool | None
    feedback: None = None
    anexos: list[AnexoSaida]
    criada_em: datetime

    @classmethod
    def de(cls, m: Mensagem) -> MensagemSaida:
        return cls(
            id=m.id,
            papel=m.papel,
            conteudo=m.conteudo,
            tags=list(m.tags),
            citacoes=[CitacaoSaida.de(c) for c in m.citacoes],
            teve_evidencia=m.teve_evidencia,
            anexos=[AnexoSaida.de(a) for a in m.anexos],
            criada_em=m.criada_em,
        )


class RespostaAssistente(BaseModel):
    """Schema ``RespostaAssistente``."""

    mensagem_id: UUID
    texto: str
    citacoes: list[CitacaoSaida]
    teve_evidencia: bool
    oferta_solicitacao: bool
    servico_sugerido: str | None
    bloqueada_por_guardrail: bool

    @classmethod
    def de(cls, r: RespostaRegistrada) -> RespostaAssistente:
        return cls(
            mensagem_id=r.mensagem_id,
            texto=r.texto,
            citacoes=[CitacaoSaida.de(c) for c in r.citacoes],
            teve_evidencia=r.teve_evidencia,
            oferta_solicitacao=r.oferta_solicitacao,
            servico_sugerido=r.servico_sugerido,
            bloqueada_por_guardrail=r.bloqueada_por_guardrail,
        )


class PaginaConversasSaida(BaseModel):
    itens: list[ConversaSaida]
    total: int
    pagina: int
    por_pagina: int


class PaginaMensagensSaida(BaseModel):
    itens: list[MensagemSaida]
    total: int
    pagina: int
    por_pagina: int


# --------------------------------------------------------------------------- SSE
def pedacos(texto: str, tamanho: int = TAMANHO_DELTA) -> list[str]:
    """Corta ``texto`` em pedaços de ~``tamanho`` caracteres, sempre entre palavras (juntos = original)."""
    partes: list[str] = []
    atual = ""
    for palavra in re.findall(r"\S+\s*|\s+", texto):
        if atual and len(atual) + len(palavra) > tamanho:
            partes.append(atual)
            atual = ""
        atual += palavra
    if atual:
        partes.append(atual)
    return partes


def evento_sse(tipo: str, dados: Mapping[str, Any]) -> str:
    """Um evento SSE com ``event:`` e ``data:`` (JSON numa linha, ``tipo`` igual ao ``event:``)."""
    corpo = json.dumps({"tipo": tipo, **dados}, ensure_ascii=False, separators=(",", ":"))
    return f"event: {tipo}\ndata: {corpo}\n\n"


def _fim(r: RespostaRegistrada) -> dict[str, Any]:
    return {
        "mensagem_id": str(r.mensagem_id),
        "teve_evidencia": r.teve_evidencia,
        "oferta_solicitacao": r.oferta_solicitacao,
        "servico_sugerido": r.servico_sugerido,
        "bloqueada_por_guardrail": r.bloqueada_por_guardrail,
    }


def eventos_chat(
    request: Request, svc: ServicoConversas, assistente: AssistenteChat, turno: TurnoChat
) -> Iterator[str]:
    """Gera os eventos do ``mensagens_enviar`` em SSE (roda no *threadpool* do Starlette)."""
    yield evento_sse("inicio", {"mensagem_id": str(turno.mensagem_id)})
    try:
        registrada = svc.concluir_turno(turno, assistente.responder(turno))
    except ErroDominio as erro:
        problema = corpo_problema(
            request,
            erro.status,
            tipo=erro.tipo,
            titulo=erro.titulo,
            detalhe=erro.detalhe,
            extensoes=erro.extensoes,
        )
    except Exception as erro:  # o stream já começou: o erro precisa ir como evento
        log.error("chat_stream_falhou", extra={"dados": {"erro": type(erro).__name__}})
        problema = corpo_problema(request, 500)
    else:
        for pedaco in pedacos(registrada.texto):
            yield evento_sse("delta", {"texto": pedaco})
        citacoes = [CitacaoSaida.de(c).model_dump(mode="json") for c in registrada.citacoes]
        yield evento_sse("citacoes", {"citacoes": citacoes})
        yield evento_sse("fim", _fim(registrada))
        return
    yield evento_sse("erro", {"problema": problema})


def _quer_sse(request: Request) -> bool:
    return "text/event-stream" in request.headers.get("accept", "").lower()


# --------------------------------------------------------------------------- rotas
router = APIRouter(prefix="/conversas", tags=["conversas"])


def _uid(usuario: UsuarioAutenticado) -> UUID:
    return UUID(usuario.id)


def _conversa_id(valor: str) -> UUID:
    """Id da rota; formato inválido é tratado como inexistente (404, como no contrato)."""
    try:
        return UUID(valor)
    except ValueError:
        raise NaoEncontrado("Conversa não encontrada.") from None


@router.get(
    "",
    response_model=PaginaConversasSaida,
    operation_id="conversas_listar",
    summary="Lista as conversas do usuário (barra lateral)",
)
def conversas_listar(
    usuario: Usuario,
    svc: Servico,
    arquivadas: Annotated[bool, Query()] = False,
    pagina: Annotated[int, Query(ge=1)] = 1,
    por_pagina: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PaginaConversasSaida:
    """Só as do usuário do token: fixadas primeiro, depois ``atualizada_em`` desc."""
    p = svc.listar(_uid(usuario), arquivadas, pagina, por_pagina)
    return PaginaConversasSaida(
        itens=[ConversaSaida.de(c) for c in p.itens], total=p.total, pagina=p.pagina, por_pagina=p.por_pagina
    )


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ConversaSaida,
    operation_id="conversas_criar",
    summary="Cria nova conversa",
)
def conversas_criar(
    usuario: Usuario,
    svc: Servico,
    response: Response,
    entrada: Annotated[ConversaEntrada | None, Body()] = None,
) -> ConversaSaida:
    """201 com ``Location``. Sem título, ele é gerado a partir da 1ª mensagem."""
    entrada = entrada or ConversaEntrada()
    conversa = svc.criar(_uid(usuario), entrada.titulo, entrada.tags)
    response.headers["Location"] = f"/v1/conversas/{conversa.id}"
    return ConversaSaida.de(conversa)


@router.get(
    "/{conversa_id}",
    response_model=ConversaSaida,
    operation_id="conversas_obter",
    summary="Detalhe de uma conversa do usuário",
)
def conversas_obter(usuario: Usuario, svc: Servico, conversa_id: str) -> ConversaSaida:
    """De outro usuário ou id inválido → 404."""
    return ConversaSaida.de(svc.obter(_uid(usuario), _conversa_id(conversa_id)))


@router.delete(
    "/{conversa_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    operation_id="conversas_excluir",
    summary="Exclui a conversa e suas mensagens (o registro de auditoria é preservado)",
)
def conversas_excluir(usuario: Usuario, svc: Servico, conversa_id: str) -> Response:
    """De outro usuário → 404."""
    svc.excluir(_uid(usuario), _conversa_id(conversa_id))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/{conversa_id}/mensagens",
    response_model=PaginaMensagensSaida,
    operation_id="mensagens_listar",
    summary="Histórico de mensagens da conversa (ordem cronológica)",
    tags=["mensagens"],
)
def mensagens_listar(
    usuario: Usuario,
    svc: Servico,
    conversa_id: str,
    pagina: Annotated[int, Query(ge=1)] = 1,
    por_pagina: Annotated[int, Query(ge=1, le=100)] = 20,
) -> PaginaMensagensSaida:
    """Ordem de gravação (a pergunta sempre antes da resposta). De outro usuário → 404."""
    p = svc.listar_mensagens(_uid(usuario), _conversa_id(conversa_id), pagina, por_pagina)
    return PaginaMensagensSaida(
        itens=[MensagemSaida.de(m) for m in p.itens], total=p.total, pagina=p.pagina, por_pagina=p.por_pagina
    )


@router.post(
    "/{conversa_id}/mensagens",
    response_model=RespostaAssistente,
    operation_id="mensagens_enviar",
    summary="Envia pergunta e recebe a resposta do assistente (streaming SSE + citações) (RF06)",
    tags=["mensagens"],
    responses={200: {"content": {"text/event-stream": {}}}},
)
async def mensagens_enviar(
    usuario: Usuario,
    svc: Servico,
    assistente: Assistente,
    request: Request,
    conversa_id: str,
    entrada: MensagemEntrada,
) -> Response:
    """Erros antes da resposta (401/403/404/422/429/503) saem como ``problem+json`` em qualquer ``Accept``."""
    turno = await run_in_threadpool(
        svc.preparar_turno,
        _uid(usuario),
        _conversa_id(conversa_id),
        entrada.texto,
        entrada.tags,
        entrada.anexo_ids,
    )
    if _quer_sse(request):
        return StreamingResponse(
            eventos_chat(request, svc, assistente, turno),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )
    resposta = await run_in_threadpool(assistente.responder, turno)
    registrada = await run_in_threadpool(svc.concluir_turno, turno, resposta)
    return JSONResponse(RespostaAssistente.de(registrada).model_dump(mode="json"))
