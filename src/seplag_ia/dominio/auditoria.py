"""Eventos de auditoria com cadeia de hash (RF12, RNF-SEG-12).

Cada evento guarda o hash do anterior e o próprio hash::

    hash = SHA-256(hash_anterior + JSON canônico do evento)

O JSON canônico tem chaves ordenadas, sem espaços e em UTF-8, e cobre todos os campos do
evento menos ``hash_anterior`` e ``hash``. O primeiro evento usa :data:`HASH_GENESIS`.
Alterar, remover ou reordenar qualquer evento quebra a cadeia (:func:`verificar_cadeia`).

**Sem dado pessoal:** o evento leva só ids, situações, o ator (id e papel) e textos passados
por :func:`~seplag_ia.core.privacidade.mascarar` (motivo). Nada de nome, CPF, e-mail ou
telefone. Na tabela ``audit.evento`` (handoff #81) ``UPDATE`` e ``DELETE`` ficam revogados.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Final

from seplag_ia.core.privacidade import mascarar

HASH_GENESIS: Final[str] = "0" * 64
"""``hash_anterior`` do primeiro evento da cadeia."""

Escalar = str | int | bool | None
"""Valores aceitos em ``EventoAuditoria.dados`` (planos de propósito: nada de objeto aninhado)."""


@dataclass(frozen=True, slots=True)
class EventoAuditoria:
    """Um elo da cadeia de auditoria (uma linha de ``audit.evento``).

    Atributos:
        sequencia: posição na cadeia, começando em 1 e sem buracos.
        tipo: nome do evento (ex.: ``solicitacao.transicao``).
        entidade, entidade_id: o que mudou (ex.: ``solicitacao`` e o UUID em texto).
        ator_id: UUID do usuário em texto, ou ``None`` para o sistema.
        ator_papel: papel/tipo do ator (ex.: ``sistema``, ``solicitante``, ``revisor``).
        dados: detalhes escalares já mascarados (situações, motivo, automática).
        correlation_id: id da requisição de origem, se houver.
        ocorrido_em: data e hora em ISO 8601 (UTC).
        hash_anterior: ``hash`` do evento anterior (ou :data:`HASH_GENESIS`).
        hash: SHA-256 em hexadecimal de ``hash_anterior + JSON canônico``.
    """

    sequencia: int
    tipo: str
    entidade: str
    entidade_id: str
    ator_id: str | None
    ator_papel: str
    dados: Mapping[str, Escalar] = field(hash=False)
    correlation_id: str | None
    ocorrido_em: str
    hash_anterior: str
    hash: str


def json_canonico(evento: EventoAuditoria) -> str:
    """JSON canônico do evento (sem ``hash_anterior`` e ``hash``): chaves ordenadas, sem espaços."""
    conteudo = asdict(evento)
    del conteudo["hash_anterior"], conteudo["hash"]
    conteudo["dados"] = dict(evento.dados)
    return json.dumps(conteudo, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def calcular_hash(hash_anterior: str, canonico: str) -> str:
    """SHA-256 (hex) de ``hash_anterior + canonico`` em UTF-8."""
    return hashlib.sha256((hash_anterior + canonico).encode("utf-8")).hexdigest()


def novo_evento(
    anterior: EventoAuditoria | None,
    *,
    tipo: str,
    entidade: str,
    entidade_id: str,
    ator_id: str | None,
    ator_papel: str,
    dados: Mapping[str, Escalar],
    correlation_id: str | None,
    ocorrido_em: str,
) -> EventoAuditoria:
    """Cria o próximo elo da cadeia depois de ``anterior`` (``None`` = primeiro evento).

    Entrada: campos do evento; todo texto em ``dados`` passa por ``mascarar()`` aqui, então o
    chamador não consegue gravar CPF, e-mail ou telefone por descuido.
    Saída: evento com ``sequencia``, ``hash_anterior`` e ``hash`` preenchidos.
    Erro: ``TypeError`` se algum valor de ``dados`` não for escalar.
    """
    limpos: dict[str, Escalar] = {}
    for chave, valor in dados.items():
        if not isinstance(valor, str | int | bool) and valor is not None:
            raise TypeError("dados de auditoria aceitam só valores escalares")
        limpos[chave] = mascarar(valor) if isinstance(valor, str) else valor
    sem_hash = EventoAuditoria(
        sequencia=1 if anterior is None else anterior.sequencia + 1,
        tipo=tipo,
        entidade=entidade,
        entidade_id=entidade_id,
        ator_id=ator_id,
        ator_papel=ator_papel,
        dados=limpos,
        correlation_id=correlation_id,
        ocorrido_em=ocorrido_em,
        hash_anterior=HASH_GENESIS if anterior is None else anterior.hash,
        hash="",
    )
    return _com_hash(sem_hash)


def _com_hash(evento: EventoAuditoria) -> EventoAuditoria:
    return replace(evento, hash=calcular_hash(evento.hash_anterior, json_canonico(evento)))


@dataclass(frozen=True, slots=True)
class ResultadoVerificacao:
    """Resultado de :func:`verificar_cadeia`.

    ``integra`` é ``True`` quando nada falhou; senão ``posicao`` é o índice (0-based) do
    primeiro evento com problema e ``motivo`` diz qual verificação falhou.
    """

    integra: bool
    posicao: int | None = None
    motivo: str | None = None


def verificar_cadeia(
    eventos: Sequence[EventoAuditoria], hash_final_esperado: str | None = None
) -> ResultadoVerificacao:
    """Confere a cadeia inteira, na ordem dada (a da coluna ``sequencia``).

    Detecta: conteúdo adulterado (hash não confere), evento removido ou reordenado
    (sequência com buraco e ``hash_anterior`` que não aponta para o anterior).
    A remoção dos **últimos** eventos só é detectável comparando com um hash final guardado
    fora da tabela: passe-o em ``hash_final_esperado``.
    Entrada: eventos em ordem. Saída: :class:`ResultadoVerificacao`. Não levanta exceção.
    """
    hash_anterior = HASH_GENESIS
    for posicao, evento in enumerate(eventos):
        if evento.sequencia != posicao + 1:
            return ResultadoVerificacao(False, posicao, "sequencia fora de ordem ou com buraco")
        if evento.hash_anterior != hash_anterior:
            return ResultadoVerificacao(False, posicao, "hash_anterior não aponta para o evento anterior")
        if calcular_hash(evento.hash_anterior, json_canonico(evento)) != evento.hash:
            return ResultadoVerificacao(False, posicao, "hash não confere com o conteúdo")
        hash_anterior = evento.hash
    if hash_final_esperado is not None and hash_anterior != hash_final_esperado:
        return ResultadoVerificacao(False, len(eventos), "último hash difere do esperado")
    return ResultadoVerificacao(True)
