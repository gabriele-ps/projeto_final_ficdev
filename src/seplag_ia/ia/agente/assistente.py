"""Serviço de chat (RF06, RF16, RN13; issue #54), consumido pela API da #30.

Recorte do MVP de ``docs/ia/ferramentas.md`` §7 (sem streaming de eventos):

0. **Guardrail de entrada G1 (#55):** injeção de prompt, pedido de dado de terceiro ou tema fora do
   escopo → resposta educada fixa, ``bloqueada_por_guardrail = true``, sem chamar o LLM (§7.6).
1. **Identificação (RN13):** pergunta sobre quem é o assistente → apresentação fixa, sem LLM.
   **Andamento (#219):** mensagem com protocolo ou sobre os pedidos da própria pessoa → T3
   ``consultar_andamento``, com o usuário do token, e texto fixo por código, sem LLM nem acervo
   (:mod:`seplag_ia.ia.agente.andamento_chat`).
2. **Ferramentas:** T2 ``consultar_servico`` nas tags escolhidas (sugere o serviço da solicitação
   formal só se ele estiver ativo e aceitar); T1 ``buscar_acervo``, via :class:`MotorAgente`, com
   as tags como filtro.
3. **Memória:** janela das últimas mensagens + resumo como contexto (mascarados); novo resumo
   quando :func:`precisa_resumir`.
4. **Decisão por código:** sem evidência ou sem citação válida, a resposta é "não encontrei" com
   oferta de solicitação, qualquer que seja o texto do modelo (RN06).
5. **Título** automático na 1ª mensagem.
6. **Anexos (#177):** o chat recebe só nome e tipo (:class:`AnexoChat`), nunca o conteúdo. Com
   anexo, o código acrescenta à resposta o aviso fixo de :func:`aviso_anexos`: cita o nome
   **mascarado e saneado**, não diz que leu o arquivo e convida a abrir a solicitação formal
   (``oferta_solicitacao = true``). O nome nunca vai ao LLM.

**Motor plugável (ADR-003).** A decisão de arquitetura é um ``agno.Agent``. Enquanto o spike #17
não fecha como medir custo e auditar as chamadas do Agno, o serviço usa :class:`MotorRag`
(orquestração determinística sobre :func:`responder_com_acervo`) atrás da interface
:class:`MotorAgente`. Um ``MotorAgno`` com a mesma interface pode ser plugado sem mudar a API.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from typing import Any, Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from seplag_ia.core.privacidade import mascarar
from seplag_ia.dominio.catalogo import Catalogo
from seplag_ia.ia.agente.andamento_chat import (
    TITULO_ANDAMENTO,
    FerramentaAndamento,
    pede_andamento,
    responder_andamento,
)
from seplag_ia.ia.agente.ferramentas import CodigoServico, ErroFerramenta, consultar_servico
from seplag_ia.ia.agente.memoria import (
    ABRE_NOME_ANEXO,
    FECHA_NOME_ANEXO,
    MensagemConversa,
    contexto_da_conversa,
    gerar_resumo,
    gerar_titulo,
    precisa_resumir,
)
from seplag_ia.ia.extracao.modelos import TipoArquivo
from seplag_ia.ia.ferramentas.auditoria import chamar_auditada
from seplag_ia.ia.guardrails import avaliar_entrada
from seplag_ia.ia.llm.registro import RegistroExecucao, execucao_atual
from seplag_ia.ia.llm.tipos import ClienteLLM, ErroLLM
from seplag_ia.ia.rag.busca import BuscadorMemoria, ResultadoBusca
from seplag_ia.ia.rag.resposta import CitacaoRag, RespostaRag, responder_com_acervo

APRESENTACAO = (
    "Sou o Assistente Virtual da SEPLAG-MT, um assistente de inteligência artificial, e não uma "
    "pessoa. Sou um protótipo acadêmico e não um canal oficial da SEPLAG-MT. Posso responder "
    "dúvidas com base no acervo de documentos e ajudar você a abrir uma solicitação."
)
_PERGUNTA_IDENTIDADE = re.compile(
    r"\b(quem (e|eh) voce|voce (e|eh) (um|uma)? ?(robo|humano|pessoa|ia|bot|atendente)|"
    r"(estou|to) falando com (um|uma)? ?(robo|humano|pessoa|atendente)|qual (e|eh) o seu nome)\b"
)


def _normalizar(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").lower()


def pergunta_sobre_identidade(texto: str) -> bool:
    """``True`` para perguntas como "quem é você?" ou "estou falando com um robô?" (RN13)."""
    return bool(_PERGUNTA_IDENTIDADE.search(_normalizar(texto)))


MAX_ANEXOS_CHAT = 10
MAX_NOME_ANEXO_NO_TEXTO = 80
ROTULOS_TIPO = {
    TipoArquivo.PDF: "PDF", TipoArquivo.PNG: "imagem PNG", TipoArquivo.JPEG: "imagem JPEG",
    TipoArquivo.DOCX: "documento DOCX", TipoArquivo.XLSX: "planilha XLSX", TipoArquivo.CSV: "planilha CSV",
    TipoArquivo.JSON: "arquivo JSON", TipoArquivo.TEXTO: "texto", TipoArquivo.MP3: "áudio MP3",
    TipoArquivo.WAV: "áudio WAV", TipoArquivo.M4A: "áudio M4A", TipoArquivo.WEBM: "áudio WEBM",
}  # fmt: skip
_CONTROLE = re.compile(r"[\x00-\x1f\x7f]+")
_ASPAS_E_TAGS = re.compile(r"[\"“”<>`]")


class AnexoChat(BaseModel):
    """Anexo da mensagem do chat: **só** nome e tipo, nunca o conteúdo (contrato 1.3.0, #84 L07)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    nome_arquivo: str = Field(min_length=1, max_length=255, description="Dado do usuário (não confiável)")
    tipo: TipoArquivo


def nome_seguro(nome: str) -> str:
    """Nome para exibir: mascarado (CPF, e-mail, telefone), sem controle, aspas nem ``<>``, curto."""
    limpo = _ASPAS_E_TAGS.sub("'", _CONTROLE.sub(" ", mascarar(nome)))
    limpo = " ".join(limpo.split()) or "sem nome"
    if len(limpo) > MAX_NOME_ANEXO_NO_TEXTO:
        limpo = limpo[: MAX_NOME_ANEXO_NO_TEXTO - 1].rstrip() + "…"
    return limpo


def aviso_anexos(anexos: Sequence[AnexoChat]) -> str:
    """Texto fixo, montado por código, para a mensagem com anexo (sem LLM; não diz que leu)."""
    itens = [
        f"{ABRE_NOME_ANEXO}{nome_seguro(a.nome_arquivo)}{FECHA_NOME_ANEXO} ({ROTULOS_TIPO[a.tipo]})"
        for a in anexos
    ]
    if len(itens) == 1:
        recebidos, objeto = f"Recebi o arquivo {itens[0]}", "envie o arquivo nela"
    else:
        lista = ", ".join(itens[:-1]) + f" e {itens[-1]}"
        recebidos, objeto = f"Recebi os arquivos {lista}", "envie os arquivos nela"
    return (
        f"{recebidos}. Pelo chat eu não abro o conteúdo de arquivos. Para a equipe da SEPLAG-MT "
        f"conferir a documentação, com revisão humana, abra uma solicitação formal e {objeto}."
    )


class EntradaChat(BaseModel):
    """O que a API passa ao serviço (recorte de ``EntradaChat`` do contrato §7.1)."""

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True, arbitrary_types_allowed=True)

    conversa_id: UUID
    texto: str = Field(min_length=1, max_length=4000, description="Original, sem mascarar")
    tags: list[CodigoServico] = Field(default_factory=list, max_length=3)
    historico: list[MensagemConversa] = Field(
        default_factory=list, description="Mensagens anteriores da conversa do próprio usuário"
    )
    resumo: str | None = Field(default=None, description="Resumo gravado da conversa (mascarado)")
    gerar_titulo: bool = False
    anexos: list[AnexoChat] = Field(
        default_factory=list,
        max_length=MAX_ANEXOS_CHAT,
        description="Só nome e tipo dos anexos já validados pela API; o conteúdo nunca chega ao chat",
    )
    andamento: FerramentaAndamento | None = Field(
        default=None,
        exclude=True,
        repr=False,
        description="T3 criada pela API para esta mensagem, com o usuario_id do token (RN11). "
        "Sem ela, a pergunta segue para o acervo",
    )


class ResultadoChat(BaseModel):
    """Resposta do serviço (campos de ``ResultadoChat`` do contrato §7.1 usados no MVP)."""

    model_config = ConfigDict(frozen=True)

    texto: str
    citacoes: list[CitacaoRag]
    teve_evidencia: bool
    oferta_solicitacao: bool
    servico_sugerido: str | None
    titulo_sugerido: str | None = None
    resumo_atualizado: str | None = None
    execucao_id: UUID
    registros: list[RegistroExecucao] = Field(default_factory=list, description="Chamadas LLM (auditoria)")
    bloqueada_por_guardrail: bool = False
    motivo_bloqueio: str | None = Field(
        default=None,
        description="Código do guardrail que bloqueou (só para a auditoria, nunca para o usuário)",
    )
    resposta_do_sistema: bool = Field(
        default=False,
        description="Resposta montada pelo sistema (andamento ou apresentação), sem consultar o acervo. "
        "Fica fora da DQ02, do G6 e da T4 (#222)",
    )


class MotorAgente(Protocol):
    """Quem decide como responder com o acervo (``MotorRag`` hoje; ``agno.Agent`` depois, ADR-003)."""

    def responder(
        self, pergunta: str, *, servicos: Sequence[str], contexto_conversa: str | None
    ) -> RespostaRag:
        """Resposta com citações verificadas ou "não encontrei". Erros: ``ErroLLM``."""
        ...


_CODIGO_SERVICO = re.compile(r"^[A-Z]{3,6}[0-9]{0,2}$")


def _resumo_busca(resultado: ResultadoBusca) -> dict[str, Any]:
    """Metadados da T1 para ``audit.chamada_ferramenta``: contagens e ids, nunca o texto do chunk."""
    documentos = dict.fromkeys(e.item.chunk.documento_id for e in resultado.encontrados)
    return {
        "encontrado": resultado.encontrado,
        "chunks": len(resultado.encontrados),
        "documentos": [*documentos],
    }


class BuscadorAuditado:
    """T1 ``buscar_acervo`` do chat com uma linha em ``audit.chamada_ferramenta`` por busca (#280).

    Delega tudo ao buscador. A ``entrada`` registrada é só o tamanho da consulta, os serviços do
    filtro e ``k`` (a pergunta é texto do usuário e nunca vai para a auditoria).
    """

    def __init__(self, buscador: BuscadorMemoria) -> None:
        self._buscador = buscador

    def __getattr__(self, nome: str) -> Any:
        return getattr(self._buscador, nome)

    def buscar(self, pergunta: str, **opcoes: Any) -> ResultadoBusca:
        """Mesma assinatura de ``BuscadorMemoria.buscar``. Erros: os dele, intactos."""
        servicos = [s for s in opcoes.get("servicos", ()) if _CODIGO_SERVICO.fullmatch(str(s))]
        entrada = {"tamanho_consulta": len(pergunta), "servicos": servicos, "k": opcoes.get("k", 5)}
        return chamar_auditada(
            "buscar_acervo",
            lambda: self._buscador.buscar(pergunta, **opcoes),
            entrada=entrada,
            resumir=_resumo_busca,
        )


class MotorRag:
    """Motor determinístico: T1 (busca) + redação com citação verificada (#53).

    A busca passa pelo :class:`BuscadorAuditado`: cada T1 fica em ``audit.chamada_ferramenta``.
    """

    def __init__(self, buscador: BuscadorMemoria, cliente: ClienteLLM, *, k: int = 6) -> None:
        self._buscador: Any = BuscadorAuditado(buscador)
        self._cliente = cliente
        self._k = k

    def responder(
        self, pergunta: str, *, servicos: Sequence[str], contexto_conversa: str | None
    ) -> RespostaRag:
        return responder_com_acervo(
            pergunta,
            buscador=self._buscador,
            cliente=self._cliente,
            servicos=servicos,
            contexto_conversa=contexto_conversa,
            k=self._k,
        )


class ServicoChat:
    """Serviço de chat chamado por ``POST /v1/conversas/{conversa_id}/mensagens`` (#30).

    Args:
        motor: :class:`MotorAgente` (padrão no MVP: :class:`MotorRag`).
        cliente: ``ClienteLLM`` para título e resumo.
        catalogo: catálogo do domínio (T2).
    """

    def __init__(self, motor: MotorAgente, cliente: ClienteLLM, catalogo: Catalogo) -> None:
        self._motor = motor
        self._cliente = cliente
        self._catalogo = catalogo

    def responder(self, entrada: EntradaChat) -> ResultadoChat:
        """Responde uma mensagem. Erros: :class:`ErroLLM` se a busca ou a redação falharem.

        Título e resumo são melhores esforços: uma falha neles não derruba a resposta.
        """
        em_curso = execucao_atual.get()  # a API abre a execução antes, para a auditoria (#218)
        execucao_id = em_curso.id if em_curso is not None else uuid4()
        decisao = avaliar_entrada(entrada.texto, tags=entrada.tags)
        if decisao.bloquear:  # §7.6: não é erro; nada vai ao LLM (nem título, nem resumo)
            assert decisao.mensagem is not None and decisao.motivo is not None
            return ResultadoChat(
                texto=decisao.mensagem,
                citacoes=[],
                teve_evidencia=False,
                oferta_solicitacao=False,
                servico_sugerido=None,
                execucao_id=execucao_id,
                bloqueada_por_guardrail=True,
                motivo_bloqueio=decisao.motivo.value,
            )
        registros: list[RegistroExecucao] = []
        servicos_validos = self._servicos_das_tags(entrada.tags)

        identidade = pergunta_sobre_identidade(entrada.texto)
        consulta = entrada.andamento if not identidade and pede_andamento(entrada.texto) else None

        if identidade:
            # texto fixo por código (RN13): não é falta de evidência nem conta no G6 (#261)
            texto, citacoes, evidencia, oferta = APRESENTACAO, [], True, False
        elif consulta is not None:
            texto, evidencia, oferta = responder_andamento(entrada.texto, consulta, self._catalogo)
            citacoes = []  # a fonte é o sistema, não o acervo
        else:
            contexto = contexto_da_conversa(entrada.historico, entrada.resumo)
            resposta = self._motor.responder(entrada.texto, servicos=entrada.tags, contexto_conversa=contexto)
            if resposta.registro is not None:
                registros.append(resposta.registro)
            texto, citacoes = resposta.texto, resposta.citacoes
            evidencia, oferta = resposta.encontrado, resposta.oferecer_solicitacao

        if entrada.anexos:  # aviso fixo por código; o nome do arquivo nunca vai ao LLM
            texto, oferta = f"{texto}\n\n{aviso_anexos(entrada.anexos)}", True

        titulo = None
        if entrada.gerar_titulo and consulta is not None:
            titulo = TITULO_ANDAMENTO
        elif entrada.gerar_titulo:
            titulo, registro = gerar_titulo(entrada.texto, self._cliente)
            if registro is not None:
                registros.append(registro)

        resumo = None
        historico = [*entrada.historico, MensagemConversa(papel="user", texto=entrada.texto)]
        if precisa_resumir(len(historico)):
            try:
                resumo, registro = gerar_resumo(historico, entrada.resumo, self._cliente)
                registros.append(registro)
            except ErroLLM as erro:
                if erro.registro is not None:
                    registros.append(erro.registro)

        return ResultadoChat(
            texto=texto,
            citacoes=citacoes,
            teve_evidencia=evidencia,
            oferta_solicitacao=oferta,
            servico_sugerido=servicos_validos[0] if oferta and servicos_validos else None,
            titulo_sugerido=titulo,
            resumo_atualizado=resumo,
            execucao_id=execucao_id,
            registros=registros,
            resposta_do_sistema=identidade or consulta is not None,
        )

    def _servicos_das_tags(self, tags: Sequence[str]) -> list[str]:
        """T2 em cada tag: só serviços ativos que aceitam solicitação formal (contrato §T2, regra 5)."""
        validos = []
        for tag in tags:
            try:
                info = consultar_servico(tag, self._catalogo)
            except ErroFerramenta:
                continue
            if info.ativo and info.aceita_solicitacao_formal:
                validos.append(info.codigo)
        return validos
