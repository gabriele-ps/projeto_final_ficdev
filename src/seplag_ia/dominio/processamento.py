"""Porta do Workflow ``ProcessarSolicitacao`` sobre o domínio (#179; RF11, RF12, regra 5).

:class:`PortaSolicitacaoDominio` implementa a ``PortaSolicitacao`` de
:mod:`seplag_ia.ia.workflow.portas` (a interface acordada com o Squad IA em
``docs/ia/workflow.md``). O Workflow lê e grava só por ela; toda decisão fica aqui:

* ``carregar``: a solicitação com descrição, campos e textos das complementações (#188)
  **decifrados** e os anexos vinculados;
* ``conteudo_anexo``: os bytes **só** de anexo desta solicitação (no Postgres, o filtro de dono
  está no próprio ``SELECT``); de outra solicitação → ``None``;
* ``salvar_dicionario``: :meth:`ServicoRevisao.registrar_minuta_ia`, que grava a versão da IA e
  leva ``em_processamento → aguardando_revisao`` na mesma transação (idempotente);
* ``transicionar``: as demais transições do sistema pela :class:`MaquinaEstados`, com
  ``Ator.sistema()``. ``em_processamento → aguardando_revisao`` é só uma **confirmação**: a minuta
  já levou a solicitação para lá; se ela já está em ``aguardando_revisao``, nada acontece, e se
  não está, a transição é recusada (sem minuta não se vai para a revisão);
* ``marcar_extracao`` e ``registrar_execucao``: gravação simples, pelo
  :class:`ArmazenamentoProcessamento` (memória ou Postgres).

Nada de conteúdo de anexo, descrição ou dado pessoal vai para log ou auditoria: só ids, códigos e
contagens.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Literal, Protocol
from uuid import UUID

from seplag_ia.core.correlacao import correlation_id_atual
from seplag_ia.core.erros import TransicaoInvalida
from seplag_ia.dominio.contratos import CodigoServico, DicionarioResposta
from seplag_ia.dominio.contratos import SituacaoSolicitacao as SituacaoContrato
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import Ator
from seplag_ia.dominio.repositorios import mensagem_transicao_invalida
from seplag_ia.dominio.revisao import ServicoRevisao
from seplag_ia.ia.workflow.portas import AnexoParaProcessar, DadosSolicitacao, ExecucaoAgente

S = SituacaoSolicitacao

# Só as transições que o Workflow pede (defesa em profundidade): as do job diário ficam fora.
TRANSICOES_DO_WORKFLOW = frozenset(
    {
        (S.RECEBIDA, S.EM_PROCESSAMENTO),
        (S.EM_PROCESSAMENTO, S.ERRO_PROCESSAMENTO),
        (S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO),
    }
)

SituacaoExtracao = Literal["extraido", "erro"]
"""Valores de ``app.anexo.situacao_extracao`` que o Workflow grava (o CHECK aceita também ``pendente``)."""

_EXTRACAO_DO_WORKFLOW: Mapping[str, SituacaoExtracao] = {"concluida": "extraido", "erro": "erro"}


class ArmazenamentoProcessamento(Protocol):
    """O que a porta grava ou lê fora dos repositórios do domínio (memória ou Postgres)."""

    def conteudo_anexo(self, solicitacao_id: UUID, anexo_id: UUID) -> bytes | None:
        """Bytes do anexo se ele estiver vinculado a ``solicitacao_id``; senão ``None``."""
        ...

    def marcar_extracao(self, anexo_id: UUID, situacao: SituacaoExtracao) -> None:
        """Grava ``app.anexo.situacao_extracao``."""
        ...

    def registrar_execucao(self, execucao: ExecucaoAgente, correlation_id: str | None) -> None:
        """Grava a linha de ``audit.execucao_agente``, uma por ``id``.

        ``em_andamento`` no início e o resultado no fim; linha já encerrada não muda.
        """
        ...


class PortaSolicitacaoDominio:
    """``PortaSolicitacao`` do Workflow sobre a revisão, a máquina de estados e o armazenamento.

    Args:
        revisao: serviço de revisão (repositórios de solicitações e anexos, cifrador, máquina).
        armazenamento: anexos e auditoria das execuções (memória ou Postgres).
    """

    def __init__(self, revisao: ServicoRevisao, armazenamento: ArmazenamentoProcessamento) -> None:
        self._revisao = revisao
        self._armazenamento = armazenamento

    def carregar(self, solicitacao_id: UUID) -> DadosSolicitacao:
        """Dados da solicitação, já decifrados.

        Raises:
            LookupError: a solicitação não existe.
        """
        registro = self._revisao.solicitacoes.obter(solicitacao_id)
        if registro is None:
            raise LookupError("solicitação não encontrada")
        cifrador = self._revisao.cifrador
        campos = json.loads(cifrador.decifrar(registro.campos_cifrados)) if registro.campos_cifrados else {}
        anexos = self._revisao.anexos.listar_da_solicitacao(registro.id)
        return DadosSolicitacao(
            solicitacao_id=registro.id,
            protocolo=registro.protocolo,
            servico=CodigoServico(registro.servico),
            descricao=cifrador.decifrar(registro.descricao_cifrada),
            situacao=SituacaoContrato(registro.situacao.value),
            campos=campos,
            anexos=tuple(AnexoParaProcessar(a.id, a.tipo.value, a.nome_arquivo) for a in anexos),
            complementacoes=tuple(
                cifrador.decifrar(t) for t in self._revisao.solicitacoes.textos_complementacao(registro.id)
            ),
        )

    def conteudo_anexo(self, solicitacao_id: UUID, anexo_id: UUID) -> bytes | None:
        """Bytes do anexo **só se** ele pertencer à solicitação; senão ``None``."""
        return self._armazenamento.conteudo_anexo(solicitacao_id, anexo_id)

    def marcar_extracao(self, anexo_id: UUID, situacao: Literal["concluida", "erro"]) -> None:
        """``concluida`` vira ``extraido`` (valor do banco e do contrato); ``erro`` fica ``erro``.

        Raises:
            ValueError: situação fora das duas aceitas.
        """
        if situacao not in _EXTRACAO_DO_WORKFLOW:
            raise ValueError(f"situação de extração inválida: {situacao}")
        self._armazenamento.marcar_extracao(anexo_id, _EXTRACAO_DO_WORKFLOW[situacao])

    def salvar_dicionario(self, solicitacao_id: UUID, dicionario: DicionarioResposta) -> None:
        """Grava a versão da IA e leva a solicitação para ``aguardando_revisao`` (idempotente).

        Raises:
            NaoEncontrado, DadosInvalidos, TransicaoInvalida: os de
                :meth:`ServicoRevisao.registrar_minuta_ia`.
        """
        self._revisao.registrar_minuta_ia(solicitacao_id, dicionario)

    def transicionar(
        self, solicitacao_id: UUID, de: SituacaoContrato, para: SituacaoContrato, motivo: str
    ) -> None:
        """Pede a transição ao domínio com ``Ator.sistema()``. O domínio valida e pode recusar.

        ``em_processamento → aguardando_revisao`` só confirma o que :meth:`salvar_dicionario` já
        fez: já em ``aguardando_revisao`` → nada acontece; em outra situação → ``TransicaoInvalida``.

        As situações chegam no enum do contrato (o do Workflow) e são convertidas para o do
        domínio, que a máquina compara por identidade.

        Só aceita :data:`TRANSICOES_DO_WORKFLOW`; qualquer outra → ``TransicaoInvalida``.

        Raises:
            TransicaoInvalida, PermissaoNegada, NaoEncontrado: os da :class:`MaquinaEstados`.
        """
        origem, destino = S(de.value), S(para.value)
        if (origem, destino) not in TRANSICOES_DO_WORKFLOW:
            raise TransicaoInvalida(mensagem_transicao_invalida(origem, destino), situacao_atual=origem.value)
        if origem is S.EM_PROCESSAMENTO and destino is S.AGUARDANDO_REVISAO:
            self._confirmar_revisao(solicitacao_id)
            return
        self._revisao.maquina.transicionar(
            solicitacao_id, origem, destino, Ator.sistema(), motivo, correlation_id_atual.get()
        )

    def registrar_execucao(self, execucao: ExecucaoAgente) -> None:
        """Grava a linha de ``audit.execucao_agente`` (só metadados, com o ``correlation_id``)."""
        self._armazenamento.registrar_execucao(execucao, correlation_id_atual.get())

    def _confirmar_revisao(self, solicitacao_id: UUID) -> None:
        registro = self._revisao.solicitacoes.obter(solicitacao_id)
        if registro is None:
            raise LookupError("solicitação não encontrada")
        if registro.situacao is not S.AGUARDANDO_REVISAO:
            raise TransicaoInvalida(
                mensagem_transicao_invalida(registro.situacao, S.AGUARDANDO_REVISAO),
                situacao_atual=registro.situacao.value,
            )
