"""Implementação em memória das portas de :mod:`seplag_ia.dominio.solicitacoes` (testes e demo).

:class:`PersistenciaSolicitacoesEmMemoria` divide o
:class:`~seplag_ia.dominio.repositorios.ArmazenamentoEmMemoria` com a máquina de estados (#29): a
situação, a versão, o histórico e a auditoria são os mesmos. Cada escrita roda sob a trava do
armazenamento, como uma transação, e imita o que o Postgres fará (PR #86):

* protocolo pela sequência do ano em America/Cuiaba (``app.proximo_protocolo``);
* chave de idempotência única por ``(usuario_id, operacao, chave)`` (``app.idempotencia``);
* anexo vinculado a uma solicitação só uma vez; reenvio do mesmo arquivo devolve o anexo ainda
  não vinculado; o original é guardado uma vez por SHA-256 (``bronze.arquivo``);
* evento ``solicitacao.transicao`` (``de = null``, ``para = recebida``) na cadeia de auditoria.

Nada persiste entre reinícios: em ``preview``/``producao`` a API recusa esta implementação (503).
"""

from __future__ import annotations

import threading
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from seplag_ia.core.erros import Conflito, NaoEncontrado, ServicoIndisponivel
from seplag_ia.dominio.auditoria import novo_evento
from seplag_ia.dominio.catalogo import data_de_negocio
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import TIPO_EVENTO_TRANSICAO
from seplag_ia.dominio.permissoes import Papel
from seplag_ia.dominio.repositorios import ArmazenamentoEmMemoria, RegistroHistorico, Solicitacao
from seplag_ia.dominio.solicitacoes_modelos import (
    MAX_SEQUENCIA_ANO,
    MSG_ANEXO_NAO_ENCONTRADO,
    MSG_ANEXO_VINCULADO,
    MSG_CHAVE_REUSADA,
    ChaveIdempotencia,
    NovaSolicitacao,
    PedidoComplementacaoRegistrado,
    RegistroAnexo,
    RegistroIdempotencia,
    RegistroSolicitacao,
    RespostaPublicadaRegistro,
    ResultadoCriacao,
    SolicitacaoCompleta,
    formatar_protocolo,
)
from seplag_ia.dominio.solicitacoes_portas import AnexoIndisponivel, RepositorioAnexos


@dataclass(slots=True)
class _DadosSolicitacao:
    protocolo: str
    servico: str
    descricao_cifrada: bytes
    campos_cifrados: bytes | None
    conversa_id: UUID | None
    protocolo_origem: str | None
    criada_em: datetime


class PersistenciaSolicitacoesEmMemoria:
    """Implementa :class:`RepositorioSolicitacoes` e :class:`RepositorioAnexos` em memória.

    Divide o :class:`ArmazenamentoEmMemoria` com a máquina de estados: a situação, a versão, o
    histórico e a auditoria ficam lá. Cada operação de escrita roda sob a trava do
    armazenamento, como uma transação. Para testes e demonstração: nada persiste.

    :meth:`registrar_pedido_complementacao` e :meth:`publicar_resposta` simulam o que a revisão
    humana (#31) vai gravar.
    """

    def __init__(self, armazenamento: ArmazenamentoEmMemoria | None = None) -> None:
        self.armazenamento = armazenamento or ArmazenamentoEmMemoria()
        self._trava: threading.Lock = self.armazenamento.trava
        self._dados: dict[UUID, _DadosSolicitacao] = {}
        self._por_protocolo: dict[str, UUID] = {}
        self._sequencias: dict[int, int] = {}
        self._idempotencia: dict[tuple[UUID, str, str], RegistroIdempotencia] = {}
        self._anexos: dict[UUID, RegistroAnexo] = {}
        self._arquivos: dict[str, bytes] = {}
        self._pedidos: dict[UUID, list[PedidoComplementacaoRegistrado]] = {}
        self._respostas: dict[UUID, RespostaPublicadaRegistro] = {}

    # ---------------------------------------------------------------- solicitações
    def buscar_idempotencia(self, usuario_id: UUID, operacao: str, chave: str) -> RegistroIdempotencia | None:
        with self._trava:
            return self._idempotencia.get((usuario_id, operacao, chave))

    def criar(self, nova: NovaSolicitacao, chave: ChaveIdempotencia) -> ResultadoCriacao:
        with self._trava:
            existente = self._idempotencia.get((chave.usuario_id, chave.operacao, chave.chave))
            if existente is not None:
                if existente.corpo_hash != chave.corpo_hash:
                    raise Conflito(MSG_CHAVE_REUSADA)
                return ResultadoCriacao(self._registro(existente.recurso_id), repetida=True)
            anexos = [self._anexos.get(a) for a in nova.anexo_ids]
            if any(a is None or a.usuario_id != nova.usuario_id or a.solicitacao_id for a in anexos):
                raise AnexoIndisponivel
            ano = data_de_negocio(nova.criada_em).year
            numero = self._sequencias.get(ano, 0) + 1
            if numero > MAX_SEQUENCIA_ANO:
                raise ServicoIndisponivel("Não foi possível gerar o protocolo agora. Tente mais tarde.")
            protocolo = formatar_protocolo(ano, numero)
            self._sequencias[ano] = numero
            self.armazenamento.solicitacoes[nova.id] = Solicitacao(
                nova.id, nova.usuario_id, SituacaoSolicitacao.RECEBIDA
            )
            self._dados[nova.id] = _DadosSolicitacao(
                protocolo=protocolo,
                servico=nova.servico,
                descricao_cifrada=nova.descricao_cifrada,
                campos_cifrados=nova.campos_cifrados,
                conversa_id=nova.conversa_id,
                protocolo_origem=nova.protocolo_origem,
                criada_em=nova.criada_em,
            )
            self._por_protocolo[protocolo] = nova.id
            for anexo in anexos:
                assert anexo is not None
                self._anexos[anexo.id] = replace(anexo, solicitacao_id=nova.id, protocolo=protocolo)
            self._idempotencia[(chave.usuario_id, chave.operacao, chave.chave)] = RegistroIdempotencia(
                chave.corpo_hash, nova.id
            )
            eventos = self.armazenamento.eventos
            eventos.append(
                novo_evento(
                    eventos[-1] if eventos else None,
                    tipo=TIPO_EVENTO_TRANSICAO,
                    entidade="solicitacao",
                    entidade_id=str(nova.id),
                    ator_id=str(nova.usuario_id),
                    ator_papel=Papel.SOLICITANTE.value,
                    dados={"de": None, "para": SituacaoSolicitacao.RECEBIDA.value, "automatica": False},
                    correlation_id=nova.correlation_id,
                    ocorrido_em=nova.criada_em.isoformat(),
                )
            )
            return ResultadoCriacao(self._registro(nova.id), repetida=False)

    def _registro(self, solicitacao_id: UUID) -> RegistroSolicitacao:
        dados = self._dados[solicitacao_id]
        estado = self.armazenamento.solicitacoes[solicitacao_id]
        return RegistroSolicitacao(
            id=solicitacao_id,
            protocolo=dados.protocolo,
            usuario_id=estado.usuario_id,
            servico=dados.servico,
            descricao_cifrada=dados.descricao_cifrada,
            campos_cifrados=dados.campos_cifrados,
            conversa_id=dados.conversa_id,
            protocolo_origem=dados.protocolo_origem,
            criada_em=dados.criada_em,
            situacao=estado.situacao,
            versao=estado.versao,
        )

    def obter(self, solicitacao_id: UUID) -> RegistroSolicitacao | None:
        with self._trava:
            return self._registro(solicitacao_id) if solicitacao_id in self._dados else None

    def obter_por_protocolo(self, protocolo: str) -> RegistroSolicitacao | None:
        with self._trava:
            sid = self._por_protocolo.get(protocolo)
            return self._registro(sid) if sid else None

    def listar_do_usuario(
        self,
        usuario_id: UUID,
        situacoes_internas: frozenset[SituacaoSolicitacao] | None,
        limite: int,
        deslocamento: int,
    ) -> tuple[list[SolicitacaoCompleta], int]:
        with self._trava:
            estados = self.armazenamento.solicitacoes
            ids = [
                sid
                for sid in self._dados
                if estados[sid].usuario_id == usuario_id
                and (situacoes_internas is None or estados[sid].situacao in situacoes_internas)
            ]
            ids.sort(key=lambda sid: (self._dados[sid].criada_em, self._dados[sid].protocolo), reverse=True)
            pagina = ids[deslocamento : deslocamento + limite]
            # Uma passada no histórico para a página inteira (o Postgres faz ``= ANY(:ids)``).
            historicos: dict[UUID, list[RegistroHistorico]] = {sid: [] for sid in pagina}
            for registro in self.armazenamento.historico:
                if registro.solicitacao_id in historicos:
                    historicos[registro.solicitacao_id].append(registro)
            itens = [
                SolicitacaoCompleta(
                    self._registro(sid),
                    tuple(historicos[sid]),
                    tuple(self._pedidos.get(sid, ())),
                    self._respostas.get(sid),
                )
                for sid in pagina
            ]
            return itens, len(ids)

    def historico(self, solicitacao_id: UUID) -> list[RegistroHistorico]:
        with self._trava:
            return [r for r in self.armazenamento.historico if r.solicitacao_id == solicitacao_id]

    def pedidos_complementacao(self, solicitacao_id: UUID) -> list[PedidoComplementacaoRegistrado]:
        with self._trava:
            return list(self._pedidos.get(solicitacao_id, ()))

    def resposta_publicada(self, solicitacao_id: UUID) -> RespostaPublicadaRegistro | None:
        with self._trava:
            return self._respostas.get(solicitacao_id)

    def registrar_pedido_complementacao(self, pedido: PedidoComplementacaoRegistrado) -> None:
        """Grava um pedido de complementação (simula a #31)."""
        with self._trava:
            self._pedidos.setdefault(pedido.solicitacao_id, []).append(pedido)

    def publicar_resposta(self, solicitacao_id: UUID, resposta: RespostaPublicadaRegistro) -> None:
        """Grava a resposta publicada (simula a publicação da #31)."""
        with self._trava:
            self._respostas[solicitacao_id] = resposta

    # ---------------------------------------------------------------- anexos
    def salvar(self, anexo: RegistroAnexo, conteudo: bytes) -> RegistroAnexo:
        with self._trava:
            for existente in self._anexos.values():
                if (
                    existente.usuario_id == anexo.usuario_id
                    and existente.sha256 == anexo.sha256
                    and existente.solicitacao_id is None
                ):
                    return existente
            self._arquivos.setdefault(anexo.sha256, bytes(conteudo))  # blob único por SHA-256
            self._anexos[anexo.id] = anexo
            return anexo

    def obter_anexo(self, anexo_id: UUID) -> RegistroAnexo | None:
        """Metadados do anexo (nome sem conflito com :meth:`obter` das solicitações)."""
        with self._trava:
            return self._anexos.get(anexo_id)

    def conteudo(self, anexo_id: UUID) -> bytes | None:
        with self._trava:
            anexo = self._anexos.get(anexo_id)
            return self._arquivos.get(anexo.sha256) if anexo else None

    def listar_da_solicitacao(self, solicitacao_id: UUID) -> list[RegistroAnexo]:
        with self._trava:
            anexos = [a for a in self._anexos.values() if a.solicitacao_id == solicitacao_id]
        return sorted(anexos, key=lambda a: (a.criado_em, str(a.id)))

    def marcar_extracao(self, anexo_id: UUID, situacao: str) -> None:
        """Grava a ``situacao_extracao`` do anexo (o Workflow, #179). Anexo inexistente: nada muda."""
        with self._trava:
            anexo = self._anexos.get(anexo_id)
            if anexo is not None:
                self._anexos[anexo_id] = replace(anexo, situacao_extracao=situacao)

    def excluir_nao_vinculado(self, anexo_id: UUID, usuario_id: UUID) -> None:
        with self._trava:
            anexo = self._anexos.get(anexo_id)
            if anexo is None or anexo.usuario_id != usuario_id:
                raise NaoEncontrado(MSG_ANEXO_NAO_ENCONTRADO)
            if anexo.solicitacao_id is not None:
                raise Conflito(MSG_ANEXO_VINCULADO)
            del self._anexos[anexo_id]
            if all(a.sha256 != anexo.sha256 for a in self._anexos.values()):
                self._arquivos.pop(anexo.sha256, None)

    def anexos(self) -> RepositorioAnexos:
        """Esta mesma persistência vista como :class:`RepositorioAnexos`."""
        return _AnexosEmMemoria(self)


class _AnexosEmMemoria:
    """Adaptador: ``obter`` de anexos sobre :class:`PersistenciaSolicitacoesEmMemoria`."""

    def __init__(self, base: PersistenciaSolicitacoesEmMemoria) -> None:
        self.base = base

    def salvar(self, anexo: RegistroAnexo, conteudo: bytes) -> RegistroAnexo:
        return self.base.salvar(anexo, conteudo)

    def obter(self, anexo_id: UUID) -> RegistroAnexo | None:
        return self.base.obter_anexo(anexo_id)

    def conteudo(self, anexo_id: UUID) -> bytes | None:
        return self.base.conteudo(anexo_id)

    def listar_da_solicitacao(self, solicitacao_id: UUID) -> list[RegistroAnexo]:
        return self.base.listar_da_solicitacao(solicitacao_id)

    def excluir_nao_vinculado(self, anexo_id: UUID, usuario_id: UUID) -> None:
        self.base.excluir_nao_vinculado(anexo_id, usuario_id)
