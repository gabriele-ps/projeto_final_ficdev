"""Modelos das solicitações (#28): entidades, visão pública, mensagens e formato do protocolo.

Só dados imutáveis e funções puras. As portas de persistência ficam em
:mod:`seplag_ia.dominio.solicitacoes_portas` e o serviço em :mod:`seplag_ia.dominio.solicitacoes`.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Final
from uuid import UUID

from seplag_ia.dominio.anexos import TipoArquivo
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.repositorios import RegistroHistorico
from seplag_ia.dominio.situacao_publica import EventoPublico, SituacaoPublica

OPERACAO_CRIAR: Final = "solicitacoes_criar"
OPERACAO_COMPLEMENTAR: Final = "solicitacoes_complementar"
MAX_SEQUENCIA_ANO: Final = 999_999
FORMATO_PROTOCOLO: Final = "SEPLAG-{ano:04d}-{numero:06d}"

DESCRICAO_MINIMA_CARACTERES: Final = 20
"""Mesmo critério do ``minLength`` de ``SolicitacaoEntrada.descricao`` (conta todos os caracteres)."""
# O valor oficial está em config/dominio/regras.json; test_regras_negocio confere que os três são iguais.
MSG_DESCRICAO_CURTA: Final = f"Descreva o pedido com pelo menos {DESCRICAO_MINIMA_CARACTERES} caracteres."

MAX_CAMPOS: Final = 50
MAX_CHAVE_CAMPO: Final = 64
MAX_TEXTO_CAMPO: Final = 1000
"""Limites de ``campos`` na borda (quantidade, tamanho da chave e do texto de cada valor).

Espelham ``SolicitacaoEntrada.campos`` no contrato 1.4.0 (``maxProperties``,
``propertyNames.minLength``/``maxLength`` e ``maxLength`` do valor); um teste compara os dois.
"""

MSG_NAO_ENCONTRADA: Final = "Solicitação não encontrada."
MSG_ANEXO_NAO_ENCONTRADO: Final = "Anexo não encontrado."
MSG_CHAVE_REUSADA: Final = (
    "Esta Idempotency-Key já foi usada com outro conteúdo. Gere uma chave nova para um pedido diferente."
)
MSG_SERVICO: Final = "Este serviço não aceita solicitação formal. Tire suas dúvidas pelo chat."
MSG_PROTOCOLO_ORIGEM: Final = "Só é possível reabrir um protocolo seu encerrado por falta de complementação."
MSG_ANEXOS: Final = "Algum anexo não foi encontrado ou já está em outra solicitação. Envie o arquivo de novo."
MSG_ANEXO_VINCULADO: Final = "Este anexo já faz parte de uma solicitação e não pode ser removido."
MSG_CAMPOS_DEMAIS: Final = f"A solicitação pode ter no máximo {MAX_CAMPOS} campos, somando os já enviados."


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
class EntradaComplementacao:
    """Corpo de ``solicitacoes_complementar`` já validado na borda (``ComplementacaoEntrada``).

    ``texto`` ausente é ``None``. ``campos`` completa ou substitui, chave a chave, os campos que
    a solicitação já tinha; ``anexo_ids`` são anexos novos do próprio usuário, ainda soltos.
    """

    texto: str | None = None
    campos: Mapping[str, ValorCampo] = field(default_factory=dict)
    anexo_ids: tuple[UUID, ...] = ()

    def hash_corpo(self, protocolo: str) -> str:
        """SHA-256 do corpo canônico **com o protocolo**: a mesma chave em outro protocolo é outro corpo."""
        canonico = json.dumps(
            {
                "protocolo": protocolo,
                "texto": self.texto,
                "campos": dict(self.campos),
                "anexo_ids": [str(a) for a in self.anexo_ids],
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
    correlation_id: str | None = None
    """Correlação da requisição (``core.correlacao``), gravada no evento de auditoria da criação."""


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

    Invariante (quem grava, #31): o pedido é gravado **na mesma transação** da transição para
    ``aguardando_complementacao``. ``registrado_em`` pode ser igual ou até um pouco anterior ao
    ``ocorrido_em`` dessa transição (relógio lido antes); o domínio só exige que seja **posterior
    à última saída** de ``aguardando_complementacao``, o que separa um ciclo do outro.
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
class ComplementacaoNova:
    """O que o domínio entrega ao repositório ao complementar (texto livre já cifrado).

    ``campos_cifrados`` é o objeto **inteiro** depois da junção com os campos anteriores (``None``
    quando ficou vazio); só é gravado se ``campos_alterados``. ``texto_cifrado`` vai para a
    resposta do último pedido de complementação em aberto (``app.pedido_complementacao``).
    """

    solicitacao_id: UUID
    usuario_id: UUID
    chave: ChaveIdempotencia
    texto_cifrado: bytes | None
    campos_cifrados: bytes | None
    campos_alterados: bool
    anexo_ids: tuple[UUID, ...]
    respondida_em: datetime


@dataclass(frozen=True, slots=True)
class ResultadoComplementacao:
    """Saída de :meth:`ServicoSolicitacoes.complementar` (``repetida``: chave já usada, 200 com replay)."""

    detalhe: DetalhePublico
    repetida: bool


@dataclass(frozen=True, slots=True)
class SolicitacaoCompleta:
    """Solicitação com tudo o que a projeção pública precisa, lido junto (sem N+1 na listagem)."""

    registro: RegistroSolicitacao
    historico: tuple[RegistroHistorico, ...]
    pedidos: tuple[PedidoComplementacaoRegistrado, ...]
    resposta: RespostaPublicadaRegistro | None


@dataclass(frozen=True, slots=True)
class PaginaResumos:
    """Página de ``solicitacoes_listar_minhas``."""

    itens: tuple[ResumoPublico, ...]
    total: int
    pagina: int
    por_pagina: int
