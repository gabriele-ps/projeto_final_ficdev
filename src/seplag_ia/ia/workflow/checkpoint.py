"""Checkpoint e trava do Workflow ``ProcessarSolicitacao`` (RF12; docs/ia/ferramentas.md §8.4).

Tudo vai para ``app.processamento_etapa`` e ``app.solicitacao.processando_*`` (migração
``V202612141000``, #148), **nunca** para o ``session_state`` do Agno: a saída de uma etapa pode
ter texto de anexo (dado pessoal), então é gravada **cifrada** pelo :class:`Cifrador` e o banco
a apaga quando a solicitação chega a uma situação final (RNF-LGPD-06).

* **Trava (lease):** :meth:`PortaCheckpoint.pegar_trava` só devolve ``True`` para uma execução
  por vez; a trava vence sozinha se a execução morrer, e só a dona libera.
* **Rodada:** sobe 1 a cada complementação, reprocessamento ou nova tentativa. Dentro da
  rodada, uma etapa ``concluida`` com a mesma ``chave_entrada`` é reaproveitada (retomada).
* **Entre rodadas:** só a extração de anexos é reaproveitada, pela ``chave_entrada`` (sha256 do
  arquivo), para não refazer OCR nem transcrição. As demais saídas são apagadas no fim da rodada.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol
from uuid import UUID

from seplag_ia.core.seguranca.cifragem import Cifrador

SEM_ITEM = "-"
StatusEtapa = Literal["concluida", "erro"]
_ERRO_CODIGO = re.compile(r"^[A-Za-z][A-Za-z0-9_.]{0,59}$")  # CHECK de app.processamento_etapa


def chave_entrada(*partes: Any) -> str:
    """SHA-256 (hex) do JSON canônico das partes: mudou a entrada, a etapa é refeita."""
    bruto = json.dumps(partes, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class EtapaGravada:
    """Uma linha de ``app.processamento_etapa`` já decifrada."""

    rodada: int
    etapa: str
    item: str
    chave_entrada: str
    status: StatusEtapa
    saida: Mapping[str, Any] | None
    erro_codigo: str | None


class PortaCheckpoint(Protocol):
    """Trava e checkpoint da solicitação. Implementações: memória e Postgres."""

    def pegar_trava(self, solicitacao_id: UUID, execucao_id: UUID, duracao_s: float) -> bool:
        """``True`` se esta execução pegou a solicitação (livre ou trava vencida)."""
        ...

    def liberar_trava(self, solicitacao_id: UUID, execucao_id: UUID) -> None:
        """Libera só se ``execucao_id`` ainda for a dona."""
        ...

    def ultima_rodada(self, solicitacao_id: UUID) -> int:
        """Maior rodada gravada (0 se nenhuma)."""
        ...

    def ler(self, solicitacao_id: UUID, rodada: int, etapa: str, item: str) -> EtapaGravada | None:
        """A linha da rodada, se existir."""
        ...

    def procurar_concluida(
        self, solicitacao_id: UUID, etapa: str, item: str, chave: str
    ) -> EtapaGravada | None:
        """Linha ``concluida`` de qualquer rodada com a mesma chave e a saída ainda guardada."""
        ...

    def gravar(
        self,
        solicitacao_id: UUID,
        rodada: int,
        etapa: str,
        item: str,
        chave: str,
        status: StatusEtapa,
        saida: Mapping[str, Any] | None,
        erro_codigo: str | None,
        execucao_id: UUID,
    ) -> None:
        """Insere ou atualiza (``ON CONFLICT``) a linha; a saída é cifrada antes de gravar."""
        ...

    def apagar_saidas(self, solicitacao_id: UUID, rodada: int, manter: Sequence[str] = ()) -> None:
        """Anula a saída das etapas da rodada, menos as de ``manter`` (fim da rodada)."""
        ...


def validar_linha(etapa: str, item: str, status: StatusEtapa, saida: object, erro_codigo: str | None) -> None:
    """Os mesmos CHECKs da tabela, para a memória se comportar como o banco."""
    if not re.fullmatch(r"[a-z][a-z_]{0,39}", etapa):
        raise ValueError("etapa inválida")
    if item != SEM_ITEM and not re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", item):
        raise ValueError("item inválido")
    if (status == "erro") != (erro_codigo is not None):
        raise ValueError("erro_codigo só (e sempre) com status erro")
    if erro_codigo is not None and not _ERRO_CODIGO.fullmatch(erro_codigo):
        raise ValueError("erro_codigo inválido")
    if status == "erro" and saida is not None:
        raise ValueError("etapa com erro não guarda saída")


class CheckpointMemoria:
    """Checkpoint em memória (testes e demo local) com a mesma semântica do Postgres.

    A saída fica **cifrada** (``self.linhas[...]["saida_cifrado"]``), como no banco.
    ``agora`` é injetável para testar o vencimento da trava.
    """

    def __init__(self, cifrador: Cifrador, agora: Any = None) -> None:
        self._cifrador = cifrador
        self._agora = agora or (lambda: datetime.now(UTC))
        self.travas: dict[UUID, tuple[datetime, UUID]] = {}
        self.linhas: dict[tuple[UUID, int, str, str], dict[str, Any]] = {}

    def pegar_trava(self, solicitacao_id: UUID, execucao_id: UUID, duracao_s: float) -> bool:
        agora = self._agora()
        atual = self.travas.get(solicitacao_id)
        if atual is not None and atual[0] >= agora:
            return False
        self.travas[solicitacao_id] = (agora + timedelta(seconds=duracao_s), execucao_id)
        return True

    def liberar_trava(self, solicitacao_id: UUID, execucao_id: UUID) -> None:
        atual = self.travas.get(solicitacao_id)
        if atual is not None and atual[1] == execucao_id:
            del self.travas[solicitacao_id]

    def ultima_rodada(self, solicitacao_id: UUID) -> int:
        return max((k[1] for k in self.linhas if k[0] == solicitacao_id), default=0)

    def _decifrar(self, chave: tuple[UUID, int, str, str]) -> EtapaGravada:
        linha = self.linhas[chave]
        cifrado = linha["saida_cifrado"]
        return EtapaGravada(
            rodada=chave[1],
            etapa=chave[2],
            item=chave[3],
            chave_entrada=linha["chave_entrada"],
            status=linha["status"],
            saida=json.loads(self._cifrador.decifrar(cifrado)) if cifrado is not None else None,
            erro_codigo=linha["erro_codigo"],
        )

    def ler(self, solicitacao_id: UUID, rodada: int, etapa: str, item: str) -> EtapaGravada | None:
        chave = (solicitacao_id, rodada, etapa, item)
        return self._decifrar(chave) if chave in self.linhas else None

    def procurar_concluida(
        self, solicitacao_id: UUID, etapa: str, item: str, chave: str
    ) -> EtapaGravada | None:
        candidatas = [
            k
            for k, v in self.linhas.items()
            if k[0] == solicitacao_id
            and k[2:] == (etapa, item)
            and v["status"] == "concluida"
            and v["chave_entrada"] == chave
            and v["saida_cifrado"] is not None
        ]
        candidatas.sort(key=lambda k: k[1])
        return self._decifrar(candidatas[-1]) if candidatas else None

    def gravar(
        self,
        solicitacao_id: UUID,
        rodada: int,
        etapa: str,
        item: str,
        chave: str,
        status: StatusEtapa,
        saida: Mapping[str, Any] | None,
        erro_codigo: str | None,
        execucao_id: UUID,
    ) -> None:
        validar_linha(etapa, item, status, saida, erro_codigo)
        self.linhas[(solicitacao_id, rodada, etapa, item)] = {
            "chave_entrada": chave,
            "status": status,
            "saida_cifrado": None
            if saida is None
            else self._cifrador.cifrar(json.dumps(saida, ensure_ascii=False)),
            "erro_codigo": erro_codigo,
            "execucao_id": execucao_id,
        }

    def apagar_saidas(self, solicitacao_id: UUID, rodada: int, manter: Sequence[str] = ()) -> None:
        for (sid, r, etapa, _), linha in self.linhas.items():
            if sid == solicitacao_id and r == rodada and etapa not in manter:
                linha["saida_cifrado"] = None
