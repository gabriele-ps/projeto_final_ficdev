"""Relatório gerencial em memória (#34): testes e demonstração sem banco.

:class:`ArmazenamentoRelatoriosEmMemoria` usa o mesmo
:class:`~seplag_ia.dominio.repositorios.ArmazenamentoEmMemoria` das solicitações para a cadeia de
auditoria (uma cadeia só, como ``audit.evento``). A unidade de trabalho trabalha numa cópia e só
aplica no ``commit()``, imitando o Postgres:

* relatório nasce em ``aguardando_revisao``; mudança de situação só pela tabela
  ``TRANSICOES_RELATORIO`` (*trigger* ``app.validar_situacao_relatorio``);
* aprovado não aceita versão nova (*trigger* ``app.validar_versao_relatorio``) e só é aprovado
  com o texto da versão atual gravado;
* concorrência: se outra unidade mudou o mesmo relatório no meio tempo, o ``commit()`` recusa
  com ``VersaoDesatualizada`` (no Postgres, a trava ``FOR UPDATE`` serializa).
"""

from __future__ import annotations

import threading
from collections.abc import Iterable
from dataclasses import replace
from datetime import datetime
from types import TracebackType
from typing import Self
from uuid import UUID

from seplag_ia.core.erros import Conflito, NaoEncontrado, TransicaoInvalida, VersaoDesatualizada
from seplag_ia.dominio.estados import SituacaoRelatorio, transicao_relatorio
from seplag_ia.dominio.relatorios_portas import (
    ChaveRelatorio,
    ChaveUsada,
    DecisaoRelatorio,
    RelatorioRegistro,
    RepositorioRelatorios,
    VersaoRelatorio,
)
from seplag_ia.dominio.repositorios import ArmazenamentoEmMemoria, RepositorioAuditoria

R = SituacaoRelatorio
MSG_CONCORRENTE = "O relatório foi alterado por outra pessoa. Recarregue e tente de novo."
MSG_CHAVE_CONCORRENTE = "Outro pedido com esta Idempotency-Key chegou ao mesmo tempo. Tente de novo."
MSG_APROVADO_CONGELADO = "Relatório aprovado não aceita nova versão."

_ChaveId = tuple[UUID, str, str]


def _id_chave(chave: ChaveRelatorio) -> _ChaveId:
    return (chave.usuario_id, chave.operacao, chave.chave)


class ArmazenamentoRelatoriosEmMemoria:
    """Relatórios, versões, decisões e chaves em memória.

    ``nomes_exibicao`` faz o papel de ``app.usuario.nome_exibicao`` (preencha nos testes).
    """

    def __init__(self, auditoria: ArmazenamentoEmMemoria | None = None) -> None:
        self.auditoria = auditoria or ArmazenamentoEmMemoria()
        self.trava = threading.Lock()
        self.relatorios: dict[UUID, RelatorioRegistro] = {}
        self.versoes: dict[UUID, list[VersaoRelatorio]] = {}
        self.decisoes: list[DecisaoRelatorio] = []
        self.chaves: dict[_ChaveId, ChaveUsada] = {}
        self.nomes_exibicao: dict[UUID, str] = {}

    def unidade_de_trabalho(self) -> UnidadeDeTrabalhoRelatoriosEmMemoria:
        """Fábrica das unidades de trabalho."""
        return UnidadeDeTrabalhoRelatoriosEmMemoria(self)


class _RelatoriosEmMemoria:
    def __init__(self, base: ArmazenamentoRelatoriosEmMemoria) -> None:
        self._base = base
        with base.trava:
            self.relatorios = dict(base.relatorios)
            self._versoes = {k: list(v) for k, v in base.versoes.items()}
            self.chaves = dict(base.chaves)
        self.chaves_iniciais = dict(self.chaves)
        self.lidos: dict[UUID, tuple[int, int]] = {}
        self.decisoes_novas: list[DecisaoRelatorio] = []
        self.chaves_alteradas: set[_ChaveId] = set()

    def _marcar(self, relatorio_id: UUID) -> None:
        if relatorio_id not in self.lidos:
            atual = self.relatorios.get(relatorio_id)
            self.lidos[relatorio_id] = (
                atual.versao_linha if atual else 0,
                len(self._versoes.get(relatorio_id, ())),
            )

    def travar(self, relatorio_id: UUID) -> RelatorioRegistro:
        registro = self.obter(relatorio_id)
        if registro is None:
            raise NaoEncontrado("Relatório não encontrado.")
        return registro

    def obter(self, relatorio_id: UUID) -> RelatorioRegistro | None:
        return self.relatorios.get(relatorio_id)

    def listar(self, situacao: SituacaoRelatorio | None) -> list[RelatorioRegistro]:
        itens = [r for r in self.relatorios.values() if situacao is None or r.situacao is situacao]
        return sorted(itens, key=lambda r: (r.criado_em, str(r.id)), reverse=True)

    def inserir(self, relatorio: RelatorioRegistro) -> None:
        if relatorio.situacao is not R.AGUARDANDO_REVISAO:
            raise TransicaoInvalida(
                "O relatório precisa começar aguardando revisão.", situacao_atual=relatorio.situacao.value
            )
        self._marcar(relatorio.id)
        self.relatorios[relatorio.id] = replace(relatorio, versao_linha=1)

    def atualizar(
        self, relatorio_id: UUID, situacao: SituacaoRelatorio, versao_atual: int, versao_linha_esperada: int
    ) -> RelatorioRegistro:
        atual = self.travar(relatorio_id)
        if atual.versao_linha != versao_linha_esperada:
            raise TransicaoInvalida(MSG_CONCORRENTE, situacao_atual=atual.situacao.value)
        mudou = (situacao, versao_atual) != (atual.situacao, atual.versao_atual)
        if mudou and transicao_relatorio(atual.situacao, situacao) is None:
            raise TransicaoInvalida(
                f"transição não permitida: {atual.situacao.value} para {situacao.value}",
                situacao_atual=atual.situacao.value,
            )
        numeros = {v.versao for v in self._versoes.get(relatorio_id, ())}
        if situacao is R.APROVADO and versao_atual not in numeros:
            raise TransicaoInvalida(
                "Relatório sem o texto da versão atual.", situacao_atual=atual.situacao.value
            )
        self._marcar(relatorio_id)
        novo = replace(
            atual, situacao=situacao, versao_atual=versao_atual, versao_linha=atual.versao_linha + 1
        )
        self.relatorios[relatorio_id] = novo
        return novo

    def versoes(self, relatorio_id: UUID) -> list[VersaoRelatorio]:
        return list(self._versoes.get(relatorio_id, []))

    def inserir_versao(self, versao: VersaoRelatorio) -> None:
        relatorio = self.travar(versao.relatorio_id)
        if relatorio.situacao is R.APROVADO:
            raise TransicaoInvalida(MSG_APROVADO_CONGELADO, situacao_atual=relatorio.situacao.value)
        lista = self._versoes.setdefault(versao.relatorio_id, [])
        if any(v.versao == versao.versao for v in lista):
            raise VersaoDesatualizada(MSG_CONCORRENTE, versao_atual=lista[-1].versao)
        self._marcar(versao.relatorio_id)
        lista.append(versao)

    def registrar_decisao(self, decisao: DecisaoRelatorio) -> None:
        self.decisoes_novas.append(decisao)

    def decisoes(self, relatorio_id: UUID) -> list[DecisaoRelatorio]:
        with self._base.trava:
            gravadas = [d for d in self._base.decisoes if d.relatorio_id == relatorio_id]
        return gravadas + [d for d in self.decisoes_novas if d.relatorio_id == relatorio_id]

    def reservar_chave(self, chave: ChaveRelatorio, agora: datetime) -> ChaveUsada | None:
        del agora
        existente = self.chaves.get(_id_chave(chave))
        if existente is not None:
            return existente
        self.chaves[_id_chave(chave)] = ChaveUsada(chave.corpo_hash, None)
        self.chaves_alteradas.add(_id_chave(chave))
        return None

    def vincular_chave(self, chave: ChaveRelatorio, relatorio_id: UUID) -> None:
        self.chaves[_id_chave(chave)] = ChaveUsada(chave.corpo_hash, relatorio_id)
        self.chaves_alteradas.add(_id_chave(chave))

    def liberar_chave(self, chave: ChaveRelatorio) -> None:
        self.chaves.pop(_id_chave(chave), None)
        self.chaves_alteradas.add(_id_chave(chave))

    def nomes(self, usuario_ids: Iterable[UUID]) -> dict[UUID, str]:
        with self._base.trava:
            return {u: self._base.nomes_exibicao[u] for u in usuario_ids if u in self._base.nomes_exibicao}


class UnidadeDeTrabalhoRelatoriosEmMemoria:
    """Unidade de trabalho do relatório em memória, com a auditoria compartilhada."""

    def __init__(self, armazenamento: ArmazenamentoRelatoriosEmMemoria) -> None:
        self._armazenamento = armazenamento
        self._ativa = False

    def __enter__(self) -> Self:
        self._base = self._armazenamento.auditoria.unidade_de_trabalho().__enter__()
        self.auditoria: RepositorioAuditoria = self._base.auditoria
        self._repo = _RelatoriosEmMemoria(self._armazenamento)
        self.relatorios: RepositorioRelatorios = self._repo
        self._ativa = True
        return self

    def __exit__(
        self,
        tipo: type[BaseException] | None,
        erro: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self._ativa = False
        self._base.__exit__(tipo, erro, tb)

    def commit(self) -> None:
        if not self._ativa:
            raise RuntimeError("unidade de trabalho já encerrada")
        arm, repo = self._armazenamento, self._repo
        with arm.trava:
            for rid, (linha, n_versoes) in repo.lidos.items():
                gravado = arm.relatorios.get(rid)
                if (gravado.versao_linha if gravado else 0, len(arm.versoes.get(rid, ()))) != (
                    linha,
                    n_versoes,
                ):
                    raise VersaoDesatualizada(
                        MSG_CONCORRENTE, versao_atual=gravado.versao_atual if gravado else 1
                    )
            for cid in repo.chaves_alteradas:
                if arm.chaves.get(cid) != repo.chaves_iniciais.get(cid):
                    raise Conflito(MSG_CHAVE_CONCORRENTE)
        self._base.commit()
        with arm.trava:
            for rid in repo.lidos:
                arm.relatorios[rid] = repo.relatorios[rid]
                arm.versoes[rid] = list(repo._versoes.get(rid, []))
            arm.decisoes.extend(repo.decisoes_novas)
            for cid in repo.chaves_alteradas:
                if cid in repo.chaves:
                    arm.chaves[cid] = repo.chaves[cid]
                else:
                    arm.chaves.pop(cid, None)
        self._ativa = False

    def rollback(self) -> None:
        self._ativa = False
        self._base.rollback()
