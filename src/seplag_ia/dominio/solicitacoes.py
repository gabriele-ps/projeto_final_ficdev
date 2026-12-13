"""Solicitações do próprio usuário: criação com protocolo, idempotência, anexos e consulta (#28).

Regras (RF01, RF02, RF19, RN01, RN02, RN03, ADR-006, ADR-007):

* **Protocolo** ``SEPLAG-AAAA-NNNNNN``: sequência por ano, gerada pelo repositório na mesma
  operação atômica que grava a solicitação (no Postgres, ``app.proximo_protocolo`` do PR #86). O
  ano é o da data de criação em America/Cuiaba.
* **Idempotência** por ``(usuario_id, operacao, Idempotency-Key)``: mesma chave e mesmo corpo
  devolvem a solicitação já criada (``repetida = True``); mesma chave e corpo diferente →
  ``Conflito`` (409). A conferência final acontece dentro da operação atômica do repositório,
  então requisições simultâneas com a mesma chave criam uma solicitação só.
* **Reabertura** (RN03): ``protocolo_origem`` precisa ser do próprio usuário e estar em
  ``cancelada_por_decurso``; senão 422 com a mesma mensagem (não revela se o protocolo existe).
* **Posse**: o ``usuario_id`` vem sempre do token. Protocolo ou anexo de outro usuário → 404.
* **Situação pública**: toda saída para o solicitante passa por
  :mod:`seplag_ia.dominio.situacao_publica` (nunca o estado interno).
* **Pendências públicas** (ADR-007): só as do último pedido de complementação feito por uma
  pessoa da equipe, só em ``aguardando_complementacao`` e nunca ``FUNDAMENTACAO_INSUFICIENTE``.
  O prazo é calculado aqui (data em que a solicitação entrou em ``aguardando_complementacao`` +
  prazo de complementação do serviço no catálogo), com a fonte ou a marca de simulação.
* **Texto livre cifrado**: descrição e campos do serviço vão ao repositório só como ``bytes``
  de um :class:`~seplag_ia.core.seguranca.cifragem.Cifrador`. Nenhum log leva texto livre,
  CPF ou nome de arquivo.

Persistência: :class:`RepositorioSolicitacoes` e :class:`RepositorioAnexos` são portas
(``Protocol``). A implementação em memória fica em :mod:`seplag_ia.dominio.solicitacoes_memoria`
e divide o armazenamento com a máquina de estados (#29).
"""

# TODO(#28): repositório Postgres sobre app.solicitacao, app.idempotencia, app.anexo e bronze.arquivo
# (tabelas do PR #86).

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from enum import StrEnum
from types import MappingProxyType
from typing import Any, Final, Protocol
from uuid import UUID, uuid4

from seplag_ia.core.erros import Conflito, DadosInvalidos, NaoEncontrado
from seplag_ia.core.seguranca.cifragem import Cifrador
from seplag_ia.dominio.anexos import TipoArquivo, validar_arquivo
from seplag_ia.dominio.catalogo import Catalogo, PrazoComplementacao
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.repositorios import RegistroHistorico
from seplag_ia.dominio.situacao_publica import (
    EventoPublico,
    SituacaoPublica,
    linha_do_tempo_publica,
    situacao_publica,
)

log = logging.getLogger("seplag_ia.dominio.solicitacoes")

OPERACAO_CRIAR: Final = "solicitacoes_criar"
MAX_SEQUENCIA_ANO: Final = 999_999
FORMATO_PROTOCOLO: Final = "SEPLAG-{ano:04d}-{numero:06d}"

MSG_NAO_ENCONTRADA: Final = "Solicitação não encontrada."
MSG_ANEXO_NAO_ENCONTRADO: Final = "Anexo não encontrado."
MSG_CHAVE_REUSADA: Final = (
    "Esta Idempotency-Key já foi usada com outro conteúdo. Gere uma chave nova para um pedido diferente."
)
MSG_SERVICO: Final = "Este serviço não aceita solicitação formal. Tire suas dúvidas pelo chat."
MSG_PROTOCOLO_ORIGEM: Final = "Só é possível reabrir um protocolo seu encerrado por falta de complementação."
MSG_ANEXOS: Final = "Algum anexo não foi encontrado ou já está em outra solicitação. Envie o arquivo de novo."
MSG_ANEXO_VINCULADO: Final = "Este anexo já faz parte de uma solicitação e não pode ser removido."


def formatar_protocolo(ano: int, numero: int) -> str:
    """``SEPLAG-AAAA-NNNNNN``.

    Raises:
        ValueError: ano fora de 2000..9999 ou número fora de 1..999999.
    """
    if not 2000 <= ano <= 9999 or not 1 <= numero <= MAX_SEQUENCIA_ANO:
        raise ValueError("ano ou número de protocolo fora do intervalo")
    return FORMATO_PROTOCOLO.format(ano=ano, numero=numero)


# --------------------------------------------------------------------------- entidades
class CodigoPendencia(StrEnum):
    """Enum ``CodigoPendencia`` do contrato (ADR-007)."""

    DOC_AUSENTE = "DOC_AUSENTE"
    CAMPO_AUSENTE = "CAMPO_AUSENTE"
    DOC_ILEGIVEL = "DOC_ILEGIVEL"
    DOC_INVALIDO = "DOC_INVALIDO"
    INFORMACAO_DIVERGENTE = "INFORMACAO_DIVERGENTE"
    DESCRICAO_INSUFICIENTE = "DESCRICAO_INSUFICIENTE"
    FUNDAMENTACAO_INSUFICIENTE = "FUNDAMENTACAO_INSUFICIENTE"
    OUTRO = "OUTRO"


CODIGOS_INTERNOS: Final = frozenset({CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE})
"""Códigos que nunca vão ao solicitante (RN06)."""

ValorCampo = str | int | float | bool | None


@dataclass(frozen=True, slots=True)
class EntradaSolicitacao:
    """Corpo de ``solicitacoes_criar`` já validado na borda (``SolicitacaoEntrada``)."""

    servico: str
    descricao: str
    campos: Mapping[str, ValorCampo] = field(default_factory=dict)
    anexo_ids: tuple[UUID, ...] = ()
    conversa_id: UUID | None = None
    protocolo_origem: str | None = None

    def hash_corpo(self) -> str:
        """SHA-256 do corpo canônico (chaves ordenadas): compara repetições da mesma chave."""
        canonico = json.dumps(
            {
                "servico": self.servico,
                "descricao": self.descricao,
                "campos": dict(self.campos),
                "anexo_ids": [str(a) for a in self.anexo_ids],
                "conversa_id": str(self.conversa_id) if self.conversa_id else None,
                "protocolo_origem": self.protocolo_origem,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class ChaveIdempotencia:
    """Linha de ``app.idempotencia`` (PR #86): quem, qual operação, qual chave e o hash do corpo."""

    usuario_id: UUID
    operacao: str
    chave: str
    corpo_hash: str


@dataclass(frozen=True, slots=True)
class RegistroIdempotencia:
    """O que o repositório guarda de uma chave já usada."""

    corpo_hash: str
    recurso_id: UUID


@dataclass(frozen=True, slots=True)
class NovaSolicitacao:
    """O que o domínio entrega ao repositório para criar (texto livre já cifrado)."""

    id: UUID
    usuario_id: UUID
    servico: str
    descricao_cifrada: bytes
    campos_cifrados: bytes | None
    anexo_ids: tuple[UUID, ...]
    conversa_id: UUID | None
    protocolo_origem: str | None
    criada_em: datetime


@dataclass(frozen=True, slots=True)
class RegistroSolicitacao:
    """Solicitação lida do repositório (estado interno; nunca vai assim ao solicitante)."""

    id: UUID
    protocolo: str
    usuario_id: UUID
    servico: str
    descricao_cifrada: bytes
    campos_cifrados: bytes | None
    conversa_id: UUID | None
    protocolo_origem: str | None
    criada_em: datetime
    situacao: SituacaoSolicitacao
    versao: int


@dataclass(frozen=True, slots=True)
class ResultadoCriacao:
    """Saída de :meth:`RepositorioSolicitacoes.criar`. ``repetida``: a chave já tinha sido usada."""

    solicitacao: RegistroSolicitacao
    repetida: bool


@dataclass(frozen=True, slots=True)
class RegistroAnexo:
    """Linha de ``app.anexo`` (o conteúdo fica à parte, em ``bronze.arquivo``)."""

    id: UUID
    usuario_id: UUID
    nome_arquivo: str
    tipo: TipoArquivo
    tamanho_bytes: int
    sha256: str
    criado_em: datetime
    solicitacao_id: UUID | None = None
    protocolo: str | None = None
    situacao_extracao: str = "pendente"


@dataclass(frozen=True, slots=True)
class PendenciaRegistrada:
    """Pendência como a equipe (ou o sistema) registrou, antes do filtro público."""

    codigo: CodigoPendencia
    descricao: str


@dataclass(frozen=True, slots=True)
class PedidoComplementacaoRegistrado:
    """Um pedido de complementação (o da equipe vem de ``revisao_pedir_complementacao``, #31).

    ``ator_id`` é ``None`` quando o pedido foi do sistema (Workflow, RN02); só os pedidos de uma
    pessoa (``ator_id`` preenchido) vão ao solicitante.
    """

    solicitacao_id: UUID
    pendencias: tuple[PendenciaRegistrada, ...]
    mensagem_ao_solicitante: str | None
    ator_id: UUID | None
    registrado_em: datetime

    @property
    def humano(self) -> bool:
        """``True`` se foi feito por uma pessoa da equipe."""
        return self.ator_id is not None


@dataclass(frozen=True, slots=True)
class RespostaPublicadaRegistro:
    """Campos públicos da versão aprovada (RF10, RN08), gravados pela publicação (#31)."""

    versao: int
    minuta_resposta: str
    fontes: tuple[Mapping[str, Any], ...]
    pendencias: tuple[PendenciaRegistrada, ...]
    publicada_em: datetime


# --------------------------------------------------------------------------- visão pública
@dataclass(frozen=True, slots=True)
class PendenciaPublica:
    """``PendenciaPublica`` do contrato: código, texto e prazo calculado pelo domínio."""

    codigo: CodigoPendencia
    descricao: str
    prazo: date | None
    fonte_prazo: Mapping[str, str] | None
    prazo_interno_simulacao: bool | None


@dataclass(frozen=True, slots=True)
class RespostaPublica:
    """``RespostaPublicada`` do contrato (fechada)."""

    protocolo: str
    categoria: str
    minuta_resposta: str
    fontes: tuple[Mapping[str, Any], ...]
    pendencias: tuple[PendenciaPublica, ...]
    versao: int
    publicada_em: datetime


@dataclass(frozen=True, slots=True)
class ResumoPublico:
    """``SolicitacaoResumo`` do contrato: só situação pública e horários públicos."""

    protocolo: str
    servico: str
    situacao: SituacaoPublica
    prazo: date | None
    criada_em: datetime
    atualizada_em: datetime


@dataclass(frozen=True, slots=True)
class DetalhePublico:
    """``SolicitacaoDetalhe`` do contrato (visão do dono)."""

    resumo: ResumoPublico
    descricao: str
    campos: Mapping[str, ValorCampo]
    anexos: tuple[RegistroAnexo, ...]
    linha_do_tempo: tuple[EventoPublico, ...]
    pendencias: tuple[PendenciaPublica, ...]
    mensagem_complementacao: str | None
    protocolo_origem: str | None
    resposta: RespostaPublica | None


@dataclass(frozen=True, slots=True)
class CriacaoSolicitacao:
    """Saída de :meth:`ServicoSolicitacoes.criar`."""

    detalhe: DetalhePublico
    repetida: bool


@dataclass(frozen=True, slots=True)
class PaginaResumos:
    """Página de ``solicitacoes_listar_minhas``."""

    itens: tuple[ResumoPublico, ...]
    total: int
    pagina: int
    por_pagina: int


# --------------------------------------------------------------------------- portas
class AnexoIndisponivel(Exception):
    """O repositório recusou vincular um anexo (não existe, é de outro dono ou já foi usado)."""


class RepositorioSolicitacoes(Protocol):
    """Persistência das solicitações (``app.solicitacao``, ``app.idempotencia``, histórico)."""

    def buscar_idempotencia(self, usuario_id: UUID, operacao: str, chave: str) -> RegistroIdempotencia | None:
        """Chave já usada por este usuário nesta operação, ou ``None``."""
        ...

    def criar(self, nova: NovaSolicitacao, chave: ChaveIdempotencia) -> ResultadoCriacao:
        """Cria a solicitação numa operação atômica.

        Na mesma transação: confere a chave de idempotência (se já existir com o mesmo hash,
        devolve a solicitação dela com ``repetida=True``; com outro hash, ``Conflito``), gera o
        protocolo do ano de ``criada_em`` em America/Cuiaba, grava a solicitação em ``recebida``,
        vincula os anexos, grava a chave e o evento de auditoria.

        Erros: ``Conflito`` (chave com outro corpo); ``AnexoIndisponivel`` (anexo inexistente, de
        outro dono ou já vinculado); ``ServicoIndisponivel`` (sequência do ano esgotada).
        """
        ...

    def obter(self, solicitacao_id: UUID) -> RegistroSolicitacao | None:
        """Solicitação pelo id interno, ou ``None``."""
        ...

    def obter_por_protocolo(self, protocolo: str) -> RegistroSolicitacao | None:
        """Solicitação pelo protocolo, ou ``None`` (o chamador confere a posse)."""
        ...

    def listar_do_usuario(self, usuario_id: UUID) -> list[RegistroSolicitacao]:
        """Solicitações do usuário, da mais nova para a mais antiga (``criada_em`` desc)."""
        ...

    def historico(self, solicitacao_id: UUID) -> list[RegistroHistorico]:
        """Mudanças de situação, da mais antiga para a mais nova."""
        ...

    def pedidos_complementacao(self, solicitacao_id: UUID) -> list[PedidoComplementacaoRegistrado]:
        """Pedidos de complementação, do mais antigo para o mais novo."""
        ...

    def resposta_publicada(self, solicitacao_id: UUID) -> RespostaPublicadaRegistro | None:
        """Resposta publicada (só existe depois da aprovação), ou ``None``."""
        ...


class RepositorioAnexos(Protocol):
    """Persistência dos anexos (``app.anexo`` + original em ``bronze.arquivo``)."""

    def salvar(self, anexo: RegistroAnexo, conteudo: bytes) -> RegistroAnexo:
        """Grava o anexo e o original. Mesmo dono e mesmo SHA-256 → devolve o anexo existente (RN05)."""
        ...

    def obter(self, anexo_id: UUID) -> RegistroAnexo | None:
        """Metadados do anexo, ou ``None``."""
        ...

    def conteudo(self, anexo_id: UUID) -> bytes | None:
        """Arquivo original, ou ``None``."""
        ...

    def listar_da_solicitacao(self, solicitacao_id: UUID) -> list[RegistroAnexo]:
        """Anexos vinculados à solicitação, em ordem de envio."""
        ...

    def excluir_nao_vinculado(self, anexo_id: UUID, usuario_id: UUID) -> None:
        """Remove o anexo do usuário se ainda não estiver vinculado.

        Erros: ``NaoEncontrado`` (inexistente ou de outro dono); ``Conflito`` (já vinculado).
        """
        ...


# --------------------------------------------------------------------------- serviço
def _agora_utc() -> datetime:
    return datetime.now(UTC)


def _como_uuid(valor: str | UUID) -> UUID | None:
    if isinstance(valor, UUID):
        return valor
    try:
        return UUID(valor)
    except (ValueError, TypeError, AttributeError):
        return None


class ServicoSolicitacoes:
    """Casos de uso do solicitante sobre as próprias solicitações e anexos.

    Args:
        repositorio: persistência das solicitações.
        anexos: persistência dos anexos (precisa enxergar os mesmos dados de ``repositorio``,
            porque a criação vincula os anexos na mesma operação).
        catalogo: catálogo de serviços (só leitura).
        cifrador: cifra a descrição e os campos antes de gravar.
        relogio: fonte de data e hora com fuso (injetável nos testes).
    """

    def __init__(
        self,
        repositorio: RepositorioSolicitacoes,
        anexos: RepositorioAnexos,
        catalogo: Catalogo,
        cifrador: Cifrador,
        relogio: Callable[[], datetime] = _agora_utc,
    ) -> None:
        self.repositorio = repositorio
        self.anexos = anexos
        self.catalogo = catalogo
        self.cifrador = cifrador
        self._relogio = relogio

    # ---------------------------------------------------------------- criação
    def criar(
        self, usuario_id: UUID, entrada: EntradaSolicitacao, chave_idempotencia: str
    ) -> CriacaoSolicitacao:
        """Abre a solicitação (``solicitacoes_criar``) e gera o protocolo.

        Entrada: dono (do token), corpo validado e o cabeçalho ``Idempotency-Key``.
        Saída: :class:`CriacaoSolicitacao` (``repetida=True`` quando a chave já tinha sido usada
        com o mesmo corpo; a API responde 200 em vez de 201).

        Erros: ``Conflito`` (409, chave com outro corpo); ``DadosInvalidos`` (422: serviço que
        não aceita solicitação formal, ``protocolo_origem`` inválido, anexo indisponível).
        """
        chave = ChaveIdempotencia(usuario_id, OPERACAO_CRIAR, chave_idempotencia, entrada.hash_corpo())
        anterior = self.repositorio.buscar_idempotencia(usuario_id, OPERACAO_CRIAR, chave_idempotencia)
        if anterior is not None:
            if anterior.corpo_hash != chave.corpo_hash:
                raise Conflito(MSG_CHAVE_REUSADA)
            registro = self.repositorio.obter(anterior.recurso_id)
            if registro is None:  # pragma: no cover - chave sem recurso é erro de persistência
                raise RuntimeError("chave de idempotência sem solicitação")
            return CriacaoSolicitacao(self._detalhe(registro), repetida=True)

        self._validar_criacao(usuario_id, entrada)
        nova = NovaSolicitacao(
            id=uuid4(),
            usuario_id=usuario_id,
            servico=entrada.servico,
            descricao_cifrada=self.cifrador.cifrar(entrada.descricao),
            campos_cifrados=(
                self.cifrador.cifrar(json.dumps(dict(entrada.campos), ensure_ascii=False, sort_keys=True))
                if entrada.campos
                else None
            ),
            anexo_ids=entrada.anexo_ids,
            conversa_id=entrada.conversa_id,
            protocolo_origem=entrada.protocolo_origem,
            criada_em=self._agora(),
        )
        try:
            resultado = self.repositorio.criar(nova, chave)
        except AnexoIndisponivel:
            raise _erro_campo("anexo_ids", MSG_ANEXOS) from None
        log.info(
            "solicitacao_criada",
            extra={
                "dados": {
                    "protocolo": resultado.solicitacao.protocolo,
                    "servico": resultado.solicitacao.servico,
                    "repetida": resultado.repetida,
                    "anexos": len(entrada.anexo_ids),
                    "reabertura": entrada.protocolo_origem is not None,
                }
            },
        )
        return CriacaoSolicitacao(self._detalhe(resultado.solicitacao), resultado.repetida)

    def _validar_criacao(self, usuario_id: UUID, entrada: EntradaSolicitacao) -> None:
        # TODO(#30): conferir que conversa_id é uma conversa do próprio usuário (rotas de conversas).
        if not self.catalogo.aceita_solicitacao(entrada.servico):
            raise _erro_campo("servico", MSG_SERVICO)
        if entrada.protocolo_origem is not None:
            origem = self.repositorio.obter_por_protocolo(entrada.protocolo_origem)
            if (
                origem is None
                or origem.usuario_id != usuario_id
                or origem.situacao is not SituacaoSolicitacao.CANCELADA_POR_DECURSO
            ):
                raise _erro_campo("protocolo_origem", MSG_PROTOCOLO_ORIGEM)
        for anexo_id in entrada.anexo_ids:
            anexo = self.anexos.obter(anexo_id)
            if anexo is None or anexo.usuario_id != usuario_id or anexo.solicitacao_id is not None:
                raise _erro_campo("anexo_ids", MSG_ANEXOS)

    # ---------------------------------------------------------------- consulta
    def listar_minhas(
        self,
        usuario_id: UUID,
        situacoes: frozenset[SituacaoPublica] | None = None,
        pagina: int = 1,
        por_pagina: int = 20,
    ) -> PaginaResumos:
        """Minhas solicitações (``solicitacoes_listar_minhas``), mais novas primeiro.

        ``situacoes`` já vem convertido para a situação pública (ver
        :func:`~seplag_ia.dominio.situacao_publica.situacoes_publicas_do_filtro`).
        """
        if pagina < 1 or not 1 <= por_pagina <= 100:
            raise ValueError("paginação fora do intervalo")
        resumos = [self._resumo(r) for r in self.repositorio.listar_do_usuario(usuario_id)]
        if situacoes:
            resumos = [r for r in resumos if r.situacao in situacoes]
        inicio = (pagina - 1) * por_pagina
        return PaginaResumos(tuple(resumos[inicio : inicio + por_pagina]), len(resumos), pagina, por_pagina)

    def obter(self, usuario_id: UUID, protocolo: str) -> DetalhePublico:
        """Detalhe do protocolo (``solicitacoes_obter``). De outro dono ou inexistente → 404."""
        return self._detalhe(self._do_dono(usuario_id, protocolo))

    def _do_dono(self, usuario_id: UUID, protocolo: str) -> RegistroSolicitacao:
        registro = self.repositorio.obter_por_protocolo(protocolo)
        if registro is None or registro.usuario_id != usuario_id:
            raise NaoEncontrado(MSG_NAO_ENCONTRADA)
        return registro

    # ---------------------------------------------------------------- anexos
    def enviar_anexo(self, usuario_id: UUID, nome: str, conteudo: bytes) -> RegistroAnexo:
        """Valida e guarda um anexo (``anexos_enviar``). Mesmo arquivo do mesmo dono → o existente.

        Erros: ``ArquivoGrandeDemais`` (413); ``TipoArquivoNaoPermitido`` (422).
        """
        nome_saneado, tipo = validar_arquivo(nome, conteudo)
        anexo = RegistroAnexo(
            id=uuid4(),
            usuario_id=usuario_id,
            nome_arquivo=nome_saneado,
            tipo=tipo,
            tamanho_bytes=len(conteudo),
            sha256=hashlib.sha256(conteudo).hexdigest(),
            criado_em=self._agora(),
        )
        salvo = self.anexos.salvar(anexo, conteudo)
        log.info(
            "anexo_recebido",
            extra={
                "dados": {
                    "tipo": salvo.tipo.value,
                    "tamanho_bytes": salvo.tamanho_bytes,
                    "repetido": salvo is not anexo,
                }
            },
        )
        return salvo

    def obter_anexo(self, usuario_id: UUID, anexo_id: str | UUID) -> RegistroAnexo:
        """Metadados de um anexo do usuário (``anexos_obter``). De outro dono ou inexistente → 404."""
        aid = _como_uuid(anexo_id)
        anexo = self.anexos.obter(aid) if aid else None
        if anexo is None or anexo.usuario_id != usuario_id:
            raise NaoEncontrado(MSG_ANEXO_NAO_ENCONTRADO)
        return anexo

    def baixar_anexo(self, usuario_id: UUID, anexo_id: str | UUID) -> tuple[RegistroAnexo, bytes]:
        """Original de um anexo do usuário (``anexos_baixar``). De outro dono ou inexistente → 404."""
        anexo = self.obter_anexo(usuario_id, anexo_id)
        conteudo = self.anexos.conteudo(anexo.id)
        if conteudo is None:  # pragma: no cover - metadado sem arquivo é erro de persistência
            raise NaoEncontrado(MSG_ANEXO_NAO_ENCONTRADO)
        return anexo, conteudo

    def excluir_anexo(self, usuario_id: UUID, anexo_id: str | UUID) -> None:
        """Remove um anexo ainda não vinculado (``anexos_excluir``). Vinculado → 409."""
        aid = _como_uuid(anexo_id)
        if aid is None:
            raise NaoEncontrado(MSG_ANEXO_NAO_ENCONTRADO)
        self.anexos.excluir_nao_vinculado(aid, usuario_id)

    # ---------------------------------------------------------------- projeção pública
    def _agora(self) -> datetime:
        agora = self._relogio()
        if agora.tzinfo is None or agora.utcoffset() is None:
            raise ValueError("o relógio precisa devolver data e hora com fuso")
        return agora.astimezone(UTC)

    def _linha(self, registro: RegistroSolicitacao) -> list[EventoPublico]:
        eventos = [(SituacaoSolicitacao.RECEBIDA, registro.criada_em)]
        eventos += [(h.para, h.ocorrido_em) for h in self.repositorio.historico(registro.id)]
        return linha_do_tempo_publica(eventos)

    def _entrada_na_complementacao(self, registro: RegistroSolicitacao) -> datetime | None:
        if registro.situacao is not SituacaoSolicitacao.AGUARDANDO_COMPLEMENTACAO:
            return None
        entradas = [
            h.ocorrido_em
            for h in self.repositorio.historico(registro.id)
            if h.para is SituacaoSolicitacao.AGUARDANDO_COMPLEMENTACAO
        ]
        return entradas[-1] if entradas else None

    def _prazo(self, registro: RegistroSolicitacao) -> tuple[date | None, PrazoComplementacao | None]:
        entrada = self._entrada_na_complementacao(registro)
        regra = self.catalogo.prazo_complementacao(registro.servico)
        if entrada is None or regra is None:
            return None, regra
        return regra.vencimento(entrada), regra

    def _resumo(
        self, registro: RegistroSolicitacao, linha: Sequence[EventoPublico] | None = None
    ) -> ResumoPublico:
        linha = linha if linha is not None else self._linha(registro)
        return ResumoPublico(
            protocolo=registro.protocolo,
            servico=registro.servico,
            situacao=situacao_publica(registro.situacao),
            prazo=self._prazo(registro)[0],
            criada_em=registro.criada_em.astimezone(UTC),
            atualizada_em=linha[-1].quando.astimezone(UTC),
        )

    def _pendencias_publicas(
        self, registro: RegistroSolicitacao
    ) -> tuple[tuple[PendenciaPublica, ...], str | None]:
        entrada = self._entrada_na_complementacao(registro)
        if entrada is None:
            return (), None
        humanos = [p for p in self.repositorio.pedidos_complementacao(registro.id) if p.humano]
        if not humanos or humanos[-1].registrado_em < entrada:
            return (), None
        pedido = humanos[-1]
        prazo, regra = self._prazo(registro)
        return _filtrar_pendencias(pedido.pendencias, prazo, regra), pedido.mensagem_ao_solicitante

    def _resposta(self, registro: RegistroSolicitacao) -> RespostaPublica | None:
        if registro.situacao is not SituacaoSolicitacao.RESPONDIDA:
            return None
        publicada = self.repositorio.resposta_publicada(registro.id)
        if publicada is None:
            return None
        return RespostaPublica(
            protocolo=registro.protocolo,
            categoria=registro.servico,
            minuta_resposta=publicada.minuta_resposta,
            fontes=publicada.fontes,
            pendencias=_filtrar_pendencias(publicada.pendencias, None, None),
            versao=publicada.versao,
            publicada_em=publicada.publicada_em.astimezone(UTC),
        )

    def _detalhe(self, registro: RegistroSolicitacao) -> DetalhePublico:
        linha = self._linha(registro)
        pendencias, mensagem = self._pendencias_publicas(registro)
        campos: Mapping[str, ValorCampo] = (
            json.loads(self.cifrador.decifrar(registro.campos_cifrados)) if registro.campos_cifrados else {}
        )
        return DetalhePublico(
            resumo=self._resumo(registro, linha),
            descricao=self.cifrador.decifrar(registro.descricao_cifrada),
            campos=MappingProxyType(campos),
            anexos=tuple(self.anexos.listar_da_solicitacao(registro.id)),
            linha_do_tempo=tuple(linha),
            pendencias=pendencias,
            mensagem_complementacao=mensagem,
            protocolo_origem=registro.protocolo_origem,
            resposta=self._resposta(registro),
        )


def _filtrar_pendencias(
    pendencias: Sequence[PendenciaRegistrada], prazo: date | None, regra: PrazoComplementacao | None
) -> tuple[PendenciaPublica, ...]:
    """Tira as pendências internas (RN06) e acrescenta o prazo calculado e a fonte (ADR-007).

    Sem ``regra`` (orientações da resposta publicada), não há prazo: os três campos de prazo
    ficam ``None``.
    """
    simulacao = regra.prazo_interno_simulacao if regra else None
    fonte = regra.fonte if regra and not simulacao else None
    return tuple(
        PendenciaPublica(p.codigo, p.descricao, prazo, fonte, simulacao)
        for p in pendencias
        if p.codigo not in CODIGOS_INTERNOS
    )


def _erro_campo(campo: str, mensagem: str) -> DadosInvalidos:
    return DadosInvalidos("Confira os campos destacados.", erros=[{"campo": campo, "mensagem": mensagem}])
