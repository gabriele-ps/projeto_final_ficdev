"""Implementação em memória de :class:`~seplag_ia.dominio.conversas.RepositorioConversas` (testes e demo).

Imita o Postgres (``V202612121802``): título só gravado se vazio, ``atualizado_em`` a cada troca,
exclusão em cascata, ordem de gravação das mensagens. Nada persiste entre reinícios; em
``preview``/``producao`` a API recusa esta implementação (503).
"""

from __future__ import annotations

import threading
from dataclasses import replace
from uuid import UUID

from seplag_ia.dominio.conversas import RegistroConversa, RegistroMensagem, TrocaRegistro


class RepositorioConversasEmMemoria:
    """Conversas e mensagens em dicionários, sob uma trava (cada método é uma "transação")."""

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._conversas: dict[UUID, RegistroConversa] = {}
        self._mensagens: dict[UUID, list[RegistroMensagem]] = {}

    def criar(self, conversa: RegistroConversa) -> None:
        with self._trava:
            self._conversas[conversa.id] = conversa
            self._mensagens[conversa.id] = []

    def _do_dono(self, usuario_id: UUID, conversa_id: UUID) -> RegistroConversa | None:
        conversa = self._conversas.get(conversa_id)
        return conversa if conversa is not None and conversa.usuario_id == usuario_id else None

    def obter(self, usuario_id: UUID, conversa_id: UUID) -> RegistroConversa | None:
        with self._trava:
            return self._do_dono(usuario_id, conversa_id)

    def listar(
        self, usuario_id: UUID, arquivadas: bool, limite: int, deslocamento: int
    ) -> tuple[list[RegistroConversa], int]:
        with self._trava:
            do_usuario = [
                c
                for c in self._conversas.values()
                if c.usuario_id == usuario_id and c.arquivada == arquivadas
            ]
        do_usuario.sort(key=lambda c: (c.fixada, c.atualizada_em, str(c.id)), reverse=True)
        return do_usuario[deslocamento : deslocamento + limite], len(do_usuario)

    def excluir(self, usuario_id: UUID, conversa_id: UUID) -> bool:
        with self._trava:
            if self._do_dono(usuario_id, conversa_id) is None:
                return False
            del self._conversas[conversa_id]
            del self._mensagens[conversa_id]
            return True

    def mensagens(
        self, usuario_id: UUID, conversa_id: UUID, limite: int | None, deslocamento: int
    ) -> tuple[list[RegistroMensagem], int]:
        with self._trava:
            if self._do_dono(usuario_id, conversa_id) is None:
                return [], 0
            todas = list(self._mensagens[conversa_id])
        fim = None if limite is None else deslocamento + limite
        return todas[deslocamento:fim], len(todas)

    def registrar_troca(self, troca: TrocaRegistro) -> bool:
        with self._trava:
            conversa = self._do_dono(troca.usuario_id, troca.conversa_id)
            if conversa is None:
                return False
            self._mensagens[conversa.id] += [troca.pergunta, troca.resposta]
            self._conversas[conversa.id] = replace(
                conversa,
                titulo_cifrado=conversa.titulo_cifrado or troca.titulo_cifrado,
                resumo_cifrado=troca.resumo_cifrado or conversa.resumo_cifrado,
                atualizada_em=troca.agora,
            )
            return True
