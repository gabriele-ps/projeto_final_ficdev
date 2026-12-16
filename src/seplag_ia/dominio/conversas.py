"""Conversas e mensagens do chat (#30; RF06, RF16, RN06, RNF-SEG-06).

O serviço :class:`ServicoConversas` concentra as regras; a API só traduz HTTP ↔ domínio e chama o
assistente (Squad IA) entre :meth:`ServicoConversas.preparar_turno` e
:meth:`ServicoConversas.concluir_turno`. O domínio não importa a IA: o assistente recebe um
:class:`TurnoChat` e devolve uma :class:`RespostaChat`, tipos neutros daqui.

Regras:

* **Isolamento por usuário.** Toda leitura e escrita filtra pelo ``usuario_id`` do token (no SQL,
  ``WHERE usuario_id = ...``). Conversa de outro usuário é tratada como inexistente: 404, nunca
  403, para não revelar que existe.
* **Sigilo.** Título, resumo e conteúdo das mensagens chegam ao repositório já **cifrados**
  (:class:`~seplag_ia.core.seguranca.cifragem.Cifrador`); o repositório nunca vê texto em claro.
* **Título** é gravado só quando a conversa ainda não tem um (o primeiro vence).
* **Anexos no chat:** só anexos do próprio usuário (senão 404). O assistente não lê o conteúdo;
  a resposta sai com ``oferta_solicitacao = true`` (contrato 1.3.0, #84 L07).
* **Limite:** 20 mensagens por minuto por usuário (janela deslizante) → 429 com ``Retry-After``.
* **Atomicidade:** a pergunta, a resposta, as citações, o vínculo dos anexos, o título, o resumo e
  o ``atualizado_em`` são gravados juntos (:meth:`RepositorioConversas.registrar_troca`). Se o
  assistente falhar, nada é gravado.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID, uuid4

from seplag_ia.core.erros import MuitasRequisicoes, NaoEncontrado
from seplag_ia.core.seguranca.cifragem import Cifrador
from seplag_ia.dominio.solicitacoes_modelos import RegistroAnexo

TITULO_PADRAO = "Nova conversa"
"""Título mostrado enquanto a conversa não tem um (coluna nula)."""
MAX_TITULO = 120
MAX_TAGS_MENSAGEM = 3
MAX_ANEXOS_MENSAGEM = 5
LIMITE_MENSAGENS_POR_MINUTO = 20

MSG_CONVERSA_NAO_ENCONTRADA = "Conversa não encontrada."
MSG_ANEXO_NAO_ENCONTRADO = "Anexo não encontrado."
MSG_LIMITE = "Você enviou muitas mensagens em pouco tempo. Aguarde um pouco e tente de novo."

Papel = Literal["usuario", "assistente"]


def _agora_utc() -> datetime:
    return datetime.now(UTC)


# --------------------------------------------------------------------------- registros (persistência)
@dataclass(frozen=True, slots=True)
class CitacaoRegistro:
    """Citação mostrada ao usuário (``app.citacao``; schema ``Citacao``)."""

    indice: int
    documento_id: str
    titulo: str
    url: str
    trecho: str
    data_acesso: date
    chunk_id: str | None = None
    pagina: int | None = None
    revogado: bool = False


@dataclass(frozen=True, slots=True)
class RegistroConversa:
    """Linha de ``app.conversa`` (título e resumo cifrados; ``None`` = ainda não há)."""

    id: UUID
    usuario_id: UUID
    titulo_cifrado: bytes | None
    tags: tuple[str, ...]
    resumo_cifrado: bytes | None
    fixada: bool
    arquivada: bool
    criada_em: datetime
    atualizada_em: datetime


@dataclass(frozen=True, slots=True)
class RegistroMensagem:
    """Linha de ``app.mensagem`` com as citações e os anexos vinculados."""

    id: UUID
    conversa_id: UUID
    papel: Papel
    conteudo_cifrado: bytes
    tags: tuple[str, ...]
    criada_em: datetime
    teve_evidencia: bool | None = None
    oferta_solicitacao: bool = False
    bloqueada_por_guardrail: bool = False
    citacoes: tuple[CitacaoRegistro, ...] = ()
    anexo_ids: tuple[UUID, ...] = ()
    resposta_do_sistema: bool = False


@dataclass(frozen=True, slots=True)
class TrocaRegistro:
    """Uma pergunta e a resposta, gravadas na mesma transação."""

    usuario_id: UUID
    conversa_id: UUID
    pergunta: RegistroMensagem
    resposta: RegistroMensagem
    titulo_cifrado: bytes | None
    resumo_cifrado: bytes | None
    agora: datetime


class RepositorioConversas(Protocol):
    """Porta de persistência. Todo método recebe o dono e filtra por ele."""

    def criar(self, conversa: RegistroConversa) -> None:
        """Grava uma conversa nova."""
        ...

    def obter(self, usuario_id: UUID, conversa_id: UUID) -> RegistroConversa | None:
        """A conversa, se for do usuário; senão ``None``."""
        ...

    def listar(
        self, usuario_id: UUID, arquivadas: bool, limite: int, deslocamento: int
    ) -> tuple[list[RegistroConversa], int]:
        """Página das conversas do usuário (fixadas primeiro, depois ``atualizado_em`` desc) e o total."""
        ...

    def excluir(self, usuario_id: UUID, conversa_id: UUID) -> bool:
        """Apaga a conversa e, em cascata, mensagens e citações. ``False`` se não for do usuário."""
        ...

    def mensagens(
        self, usuario_id: UUID, conversa_id: UUID, limite: int | None, deslocamento: int
    ) -> tuple[list[RegistroMensagem], int]:
        """Mensagens em ordem de gravação (``limite=None``: todas) e o total."""
        ...

    def registrar_troca(self, troca: TrocaRegistro) -> bool:
        """Grava pergunta, resposta, citações, anexos, título (só se vazio), resumo e ``atualizado_em``.

        Returns:
            ``False`` se a conversa não existe mais ou não é do usuário (nada é gravado).
        """
        ...


class ConsultaAnexos(Protocol):
    """O que o chat usa do repositório de anexos (#28)."""

    def obter(self, anexo_id: UUID) -> RegistroAnexo | None: ...


# --------------------------------------------------------------------------- visões (decifradas)
@dataclass(frozen=True, slots=True)
class Conversa:
    """Schema ``Conversa``."""

    id: UUID
    titulo: str
    tags: tuple[str, ...]
    fixada: bool
    arquivada: bool
    criada_em: datetime
    atualizada_em: datetime
    tem_titulo: bool


@dataclass(frozen=True, slots=True)
class Mensagem:
    """Schema ``Mensagem`` (``feedback`` fica fora do MVP)."""

    id: UUID
    papel: Papel
    conteudo: str
    tags: tuple[str, ...]
    citacoes: tuple[CitacaoRegistro, ...]
    teve_evidencia: bool | None
    anexos: tuple[RegistroAnexo, ...]
    criada_em: datetime


@dataclass(frozen=True, slots=True)
class PaginaConversas:
    itens: tuple[Conversa, ...]
    total: int
    pagina: int
    por_pagina: int


@dataclass(frozen=True, slots=True)
class PaginaMensagens:
    itens: tuple[Mensagem, ...]
    total: int
    pagina: int
    por_pagina: int


# --------------------------------------------------------------------------- turno do chat
def sem_trocas_bloqueadas(mensagens: Sequence[RegistroMensagem]) -> list[RegistroMensagem]:
    """Tira a resposta bloqueada pelo guardrail e a pergunta do usuário que a originou.

    As duas são gravadas juntas (``concluir_turno``), com a pergunta logo antes da resposta. A
    pergunta bloqueada pode ser um ataque (injeção de prompt) e não pode voltar ao LLM (#55, B1).
    """
    mantidas: list[RegistroMensagem] = []
    for m in mensagens:
        if m.papel == "assistente" and m.bloqueada_por_guardrail:
            if mantidas and mantidas[-1].papel == "usuario":
                mantidas.pop()
            continue
        mantidas.append(m)
    return mantidas


@dataclass(frozen=True, slots=True)
class MensagemHistorico:
    """Mensagem já gravada, em claro, para a memória do assistente."""

    papel: Papel
    texto: str


@dataclass(frozen=True, slots=True)
class TurnoChat:
    """Tudo o que o assistente precisa para responder (entrada neutra, sem tipos da IA).

    ``mensagem_id`` é o id que a resposta do assistente terá (o SSE o anuncia no ``inicio``).
    """

    usuario_id: UUID
    conversa_id: UUID
    pergunta_id: UUID
    mensagem_id: UUID
    texto: str
    tags: tuple[str, ...]
    historico: tuple[MensagemHistorico, ...]
    resumo: str | None
    gerar_titulo: bool
    anexos: tuple[RegistroAnexo, ...] = ()


@dataclass(frozen=True, slots=True)
class RespostaChat:
    """O que o assistente devolveu (já convertido da IA pela API).

    ``resposta_do_sistema``: andamento ou apresentação, sem consulta ao acervo. Só é gravada, para os
    indicadores do acervo não a contarem (#222); não faz parte do contrato da API.
    """

    texto: str
    citacoes: tuple[CitacaoRegistro, ...]
    teve_evidencia: bool
    oferta_solicitacao: bool
    servico_sugerido: str | None = None
    titulo_sugerido: str | None = None
    resumo_atualizado: str | None = None
    bloqueada_por_guardrail: bool = False
    resposta_do_sistema: bool = False


@dataclass(frozen=True, slots=True)
class RespostaRegistrada:
    """Schema ``RespostaAssistente`` (e os eventos ``citacoes``/``fim`` do SSE)."""

    mensagem_id: UUID
    texto: str
    citacoes: tuple[CitacaoRegistro, ...]
    teve_evidencia: bool
    oferta_solicitacao: bool
    servico_sugerido: str | None
    bloqueada_por_guardrail: bool


# --------------------------------------------------------------------------- limite de taxa
@dataclass
class LimiteJanelaDeslizante:
    """No máximo ``maximo`` eventos por ``janela`` para cada chave (em memória, por instância).

    Args:
        maximo: eventos aceitos na janela.
        janela: duração da janela.
        relogio: fonte de data e hora (injetável nos testes).
    """

    maximo: int = LIMITE_MENSAGENS_POR_MINUTO
    janela: timedelta = timedelta(minutes=1)
    relogio: Callable[[], datetime] = _agora_utc
    _eventos: dict[str, deque[datetime]] = field(default_factory=dict, init=False, repr=False)
    _trava: threading.Lock = field(default_factory=threading.Lock, init=False, repr=False)

    def consumir(self, chave: str) -> None:
        """Conta um evento para ``chave``.

        Raises:
            MuitasRequisicoes: a janela já tem ``maximo`` eventos (``Retry-After`` em segundos).
        """
        agora = self.relogio()
        with self._trava:
            eventos = self._eventos.setdefault(chave, deque())
            while eventos and eventos[0] <= agora - self.janela:
                eventos.popleft()
            if len(eventos) >= self.maximo:
                espera = (eventos[0] + self.janela - agora).total_seconds()
                raise MuitasRequisicoes(MSG_LIMITE, retry_after=max(1, int(espera + 0.999)))
            eventos.append(agora)


# --------------------------------------------------------------------------- serviço
def _unicos[T](itens: Sequence[T]) -> tuple[T, ...]:
    """Sem repetidos, na ordem em que vieram."""
    return tuple(dict.fromkeys(itens))


class ServicoConversas:
    """Regras das conversas do chat.

    Args:
        repositorio: persistência (memória ou Postgres).
        cifrador: cifra título, resumo e conteúdo.
        anexos: consulta dos anexos do usuário (``None``: mensagem com anexo → 404).
        limite: limite de mensagens por usuário (padrão 20/min).
        relogio: fonte de data e hora com fuso.
    """

    def __init__(
        self,
        repositorio: RepositorioConversas,
        cifrador: Cifrador,
        anexos: ConsultaAnexos | None = None,
        *,
        limite: LimiteJanelaDeslizante | None = None,
        relogio: Callable[[], datetime] = _agora_utc,
    ) -> None:
        self.repositorio = repositorio
        self.cifrador = cifrador
        self.anexos = anexos
        self.limite = limite or LimiteJanelaDeslizante(relogio=relogio)
        self._relogio = relogio

    # ---------------------------------------------------------------- conversas
    def criar(self, usuario_id: UUID, titulo: str | None = None, tags: Sequence[str] = ()) -> Conversa:
        """Cria uma conversa do usuário. Título vazio ou só espaços = sem título (gerado depois)."""
        agora = self._relogio()
        titulo = (titulo or "").strip()[:MAX_TITULO] or None
        registro = RegistroConversa(
            id=uuid4(),
            usuario_id=usuario_id,
            titulo_cifrado=self.cifrador.cifrar(titulo) if titulo else None,
            tags=_unicos(tags),
            resumo_cifrado=None,
            fixada=False,
            arquivada=False,
            criada_em=agora,
            atualizada_em=agora,
        )
        self.repositorio.criar(registro)
        return self._conversa(registro)

    def listar(self, usuario_id: UUID, arquivadas: bool, pagina: int, por_pagina: int) -> PaginaConversas:
        """Conversas do usuário (``conversas_listar``)."""
        itens, total = self.repositorio.listar(usuario_id, arquivadas, por_pagina, (pagina - 1) * por_pagina)
        return PaginaConversas(tuple(self._conversa(c) for c in itens), total, pagina, por_pagina)

    def obter(self, usuario_id: UUID, conversa_id: UUID) -> Conversa:
        """Detalhe (``conversas_obter``). De outro usuário ou inexistente → 404."""
        return self._conversa(self._do_dono(usuario_id, conversa_id))

    def excluir(self, usuario_id: UUID, conversa_id: UUID) -> None:
        """Exclui com mensagens e citações (``conversas_excluir``). De outro usuário → 404."""
        if not self.repositorio.excluir(usuario_id, conversa_id):
            raise NaoEncontrado(MSG_CONVERSA_NAO_ENCONTRADA)

    def listar_mensagens(
        self, usuario_id: UUID, conversa_id: UUID, pagina: int, por_pagina: int
    ) -> PaginaMensagens:
        """Histórico em ordem cronológica (``mensagens_listar``). De outro usuário → 404."""
        self._do_dono(usuario_id, conversa_id)
        itens, total = self.repositorio.mensagens(
            usuario_id, conversa_id, por_pagina, (pagina - 1) * por_pagina
        )
        return PaginaMensagens(tuple(self._mensagem(m) for m in itens), total, pagina, por_pagina)

    # ---------------------------------------------------------------- envio de mensagem
    def preparar_turno(
        self,
        usuario_id: UUID,
        conversa_id: UUID,
        texto: str,
        tags: Sequence[str] = (),
        anexo_ids: Sequence[UUID] = (),
    ) -> TurnoChat:
        """Confere limite, dono e anexos e monta a entrada do assistente (nada é gravado aqui).

        Tags: as da mensagem; sem elas, as da conversa (até 3). O histórico vem inteiro, porque a
        memória do assistente decide quando resumir pelo total de mensagens, **menos** as trocas
        bloqueadas pelo guardrail (#55): a resposta com ``bloqueada_por_guardrail`` e a pergunta
        dela nunca voltam ao LLM, nem no contexto do RAG nem no resumo.

        Raises:
            MuitasRequisicoes: mais de 20 mensagens no último minuto.
            NaoEncontrado: conversa ou anexo que não é do usuário.
        """
        self.limite.consumir(str(usuario_id))
        conversa = self._do_dono(usuario_id, conversa_id)
        anexos = tuple(self._anexo_do_dono(usuario_id, aid) for aid in _unicos(anexo_ids))
        mensagens, _ = self.repositorio.mensagens(usuario_id, conversa_id, None, 0)
        historico = tuple(
            MensagemHistorico(m.papel, self.cifrador.decifrar(m.conteudo_cifrado))
            for m in sem_trocas_bloqueadas(mensagens)
        )
        return TurnoChat(
            usuario_id=usuario_id,
            conversa_id=conversa_id,
            pergunta_id=uuid4(),
            mensagem_id=uuid4(),
            texto=texto,
            tags=_unicos(tags or conversa.tags)[:MAX_TAGS_MENSAGEM],
            historico=historico,
            resumo=self.cifrador.decifrar(conversa.resumo_cifrado) if conversa.resumo_cifrado else None,
            gerar_titulo=conversa.titulo_cifrado is None,
            anexos=anexos,
        )

    def concluir_turno(self, turno: TurnoChat, resposta: RespostaChat) -> RespostaRegistrada:
        """Grava a pergunta e a resposta do assistente (e título/resumo) de uma vez.

        Com anexo, ``oferta_solicitacao`` é sempre verdadeira: o assistente não lê o arquivo e a
        análise fica para a solicitação formal.

        Raises:
            NaoEncontrado: a conversa foi excluída enquanto o assistente respondia.
        """
        agora = self._relogio()
        oferta = resposta.oferta_solicitacao or bool(turno.anexos)
        pergunta = RegistroMensagem(
            id=turno.pergunta_id,
            conversa_id=turno.conversa_id,
            papel="usuario",
            conteudo_cifrado=self.cifrador.cifrar(turno.texto),
            tags=turno.tags,
            criada_em=agora,
            anexo_ids=tuple(a.id for a in turno.anexos),
        )
        registro_resposta = RegistroMensagem(
            id=turno.mensagem_id,
            conversa_id=turno.conversa_id,
            papel="assistente",
            conteudo_cifrado=self.cifrador.cifrar(resposta.texto),
            tags=turno.tags,
            criada_em=agora,
            teve_evidencia=resposta.teve_evidencia,
            oferta_solicitacao=oferta,
            bloqueada_por_guardrail=resposta.bloqueada_por_guardrail,
            citacoes=resposta.citacoes,
            resposta_do_sistema=resposta.resposta_do_sistema,
        )
        titulo = (resposta.titulo_sugerido or "").strip()[:MAX_TITULO] if turno.gerar_titulo else ""
        resumo = (resposta.resumo_atualizado or "").strip()
        troca = TrocaRegistro(
            usuario_id=turno.usuario_id,
            conversa_id=turno.conversa_id,
            pergunta=pergunta,
            resposta=registro_resposta,
            titulo_cifrado=self.cifrador.cifrar(titulo) if titulo else None,
            resumo_cifrado=self.cifrador.cifrar(resumo) if resumo else None,
            agora=agora,
        )
        if not self.repositorio.registrar_troca(troca):
            raise NaoEncontrado(MSG_CONVERSA_NAO_ENCONTRADA)
        return RespostaRegistrada(
            mensagem_id=turno.mensagem_id,
            texto=resposta.texto,
            citacoes=resposta.citacoes,
            teve_evidencia=resposta.teve_evidencia,
            oferta_solicitacao=oferta,
            servico_sugerido=resposta.servico_sugerido,
            bloqueada_por_guardrail=resposta.bloqueada_por_guardrail,
        )

    # ---------------------------------------------------------------- apoio
    def _do_dono(self, usuario_id: UUID, conversa_id: UUID) -> RegistroConversa:
        conversa = self.repositorio.obter(usuario_id, conversa_id)
        if conversa is None or conversa.usuario_id != usuario_id:
            raise NaoEncontrado(MSG_CONVERSA_NAO_ENCONTRADA)
        return conversa

    def _anexo_do_dono(self, usuario_id: UUID, anexo_id: UUID) -> RegistroAnexo:
        anexo = self.anexos.obter(anexo_id) if self.anexos is not None else None
        if anexo is None or anexo.usuario_id != usuario_id:
            raise NaoEncontrado(MSG_ANEXO_NAO_ENCONTRADO)
        return anexo

    def _conversa(self, c: RegistroConversa) -> Conversa:
        return Conversa(
            id=c.id,
            titulo=self.cifrador.decifrar(c.titulo_cifrado) if c.titulo_cifrado else TITULO_PADRAO,
            tags=c.tags,
            fixada=c.fixada,
            arquivada=c.arquivada,
            criada_em=c.criada_em,
            atualizada_em=c.atualizada_em,
            tem_titulo=c.titulo_cifrado is not None,
        )

    def _mensagem(self, m: RegistroMensagem) -> Mensagem:
        anexos = tuple(a for a in (self.anexos.obter(aid) for aid in m.anexo_ids) if a) if self.anexos else ()
        return Mensagem(
            id=m.id,
            papel=m.papel,
            conteudo=self.cifrador.decifrar(m.conteudo_cifrado),
            tags=m.tags,
            citacoes=m.citacoes,
            teve_evidencia=m.teve_evidencia,
            anexos=anexos,
            criada_em=m.criada_em,
        )
