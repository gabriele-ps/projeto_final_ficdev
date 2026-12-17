"""Serviço de transição de estado da solicitação (§10, RN08, RF12, RNF-SEG-12).

:meth:`MaquinaEstados.transicionar` é o **único** caminho para mudar a situação de uma
solicitação. Numa só unidade de trabalho ele:

1. lê a solicitação e confere a versão esperada (concorrência otimista → ``TransicaoInvalida``);
2. confere que a situação atual é ``de`` e que ``de → para`` está na tabela de
   :mod:`seplag_ia.dominio.estados` (senão ``TransicaoInvalida``, 409, com ``situacao_atual``);
3. confere o ator (sistema, dono da solicitação ou permissão exigida → ``PermissaoNegada``);
4. grava a nova situação, o histórico e o evento de auditoria encadeado;
5. dispara as automáticas encadeadas: ``reprovada → em_correcao`` e, depois de publicar a
   versão aprovada, ``aprovada → respondida``;
6. faz ``commit()``. Qualquer falha antes disso desfaz tudo.

O LLM nunca chama este serviço para aprovar: a aprovação exige a permissão
``minuta:aprovar`` de um humano (CONTRIBUTING.md, regra 5). A segregação de funções (RN10) é imposta
aqui: ao aprovar, o chamador informa o último editor da versão atual da minuta e, se for o próprio
ator, a aprovação é recusada (``SegregacaoDeFuncoes``, 403).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import Enum, auto
from types import MappingProxyType
from typing import Final, Protocol
from uuid import UUID

from seplag_ia.core.erros import (
    ErroDominio,
    NaoEncontrado,
    PermissaoNegada,
    SegregacaoDeFuncoes,
    TransicaoInvalida,
)
from seplag_ia.core.privacidade import mascarar
from seplag_ia.dominio.auditoria import novo_evento
from seplag_ia.dominio.estados import (
    TRANSICOES_SOLICITACAO,
    Autorizado,
    SituacaoSolicitacao,
    TipoAtor,
    Transicao,
    transicao_automatica,
    transicao_solicitacao,
)
from seplag_ia.dominio.permissoes import PAPEL_SISTEMA, Papel, Permissao
from seplag_ia.dominio.repositorios import (
    MSG_VERSAO_DESATUALIZADA,
    RegistroHistorico,
    Solicitacao,
    UnidadeDeTrabalho,
    mensagem_transicao_invalida,
)

log = logging.getLogger("seplag_ia.dominio.maquina_estados")

TIPO_EVENTO_TRANSICAO = "solicitacao.transicao"


@dataclass(frozen=True, slots=True)
class Ator:
    """Quem pede a transição. O ``id`` vem sempre do token, nunca do corpo da requisição.

    Atributos:
        tipo: ``sistema``, ``solicitante`` ou ``equipe``.
        id: UUID do usuário (``None`` só para o sistema).
        papel: rótulo gravado em ``ator_papel`` (histórico e auditoria). Sistema → ``sistema``;
            solicitante → ``solicitante`` (papel do cidadão no contrato); equipe →
            **obrigatório** e um dos valores de :class:`Papel`. O CHECK do banco aceita só
            :data:`PAPEIS_DE_ATOR`.
        permissoes: permissões efetivas do usuário (lidas de ``app.papel_permissao``).
    """

    tipo: TipoAtor
    id: UUID | None = None
    papel: str = ""
    permissoes: frozenset[Permissao] = field(default_factory=frozenset)

    def __post_init__(self) -> None:
        if (self.tipo is TipoAtor.SISTEMA) != (self.id is None):
            raise ValueError("o sistema não tem id; usuários sempre têm")
        padrao = {TipoAtor.SISTEMA: PAPEL_SISTEMA, TipoAtor.SOLICITANTE: Papel.SOLICITANTE.value}
        if self.tipo is TipoAtor.EQUIPE:
            if self.papel not in set(Papel):
                raise ValueError("ator da equipe precisa de um papel do contrato (Papel)")
            papel = Papel(self.papel).value
        else:
            if self.papel and self.papel != padrao[self.tipo]:
                raise ValueError("papel incompatível com o tipo do ator")
            papel = padrao[self.tipo]
        object.__setattr__(self, "papel", papel)

    @classmethod
    def sistema(cls) -> Ator:
        """O próprio domínio (Workflow, job diário)."""
        return cls(TipoAtor.SISTEMA)

    @classmethod
    def solicitante(cls, usuario_id: UUID) -> Ator:
        """Usuário agindo sobre a própria solicitação."""
        return cls(TipoAtor.SOLICITANTE, usuario_id)

    @classmethod
    def equipe(cls, usuario_id: UUID, papel: Papel | str, permissoes: frozenset[Permissao]) -> Ator:
        """Usuário interno da SEPLAG com as permissões dos seus papéis (``papel`` em :class:`Papel`)."""
        return cls(TipoAtor.EQUIPE, usuario_id, str(papel), permissoes)


def ator_autorizado(transicao: Transicao[SituacaoSolicitacao], ator: Ator, dono_id: UUID) -> bool:
    """Diz se ``ator`` pode disparar ``transicao`` numa solicitação de ``dono_id``.

    - ``sistema`` autoriza só o ator do tipo sistema;
    - ``solicitante`` autoriza só o dono da solicitação (qualquer tipo de usuário);
    - uma permissão autoriza usuário da equipe que a tenha.
    """
    return _algum_autoriza(transicao.autorizados, ator, dono_id)


class Publicador(Protocol):
    """Publica os campos públicos da versão aprovada e grava o e-mail na outbox (RN08).

    É chamado **dentro** da unidade de trabalho, antes de ``aprovada → respondida``; se levantar
    exceção, nada é gravado e a solicitação continua em ``aguardando_revisao``.
    A implementação real é do serviço de revisão/notificações (versões do DicionarioResposta).
    """

    def __call__(
        self, solicitacao: Solicitacao, uow: UnidadeDeTrabalho, correlation_id: str | None
    ) -> None: ...


@dataclass(frozen=True, slots=True)
class ResultadoTransicao:
    """Saída de :meth:`MaquinaEstados.transicionar`.

    ``solicitacao`` é o estado final (depois das automáticas); ``registros`` traz, em ordem,
    cada transição gravada no histórico (a pedida e as automáticas).
    """

    solicitacao: Solicitacao
    registros: tuple[RegistroHistorico, ...]


EditorDaVersao = UUID | None
"""Último editor da versão atual da minuta: UUID do usuário, ou ``None`` se só a IA gerou."""


class NaoInformado(Enum):
    """Tipo do sentinela :data:`NAO_INFORMADO` (o chamador não disse quem editou)."""

    NAO_INFORMADO = auto()


NAO_INFORMADO: Final = NaoInformado.NAO_INFORMADO
"""Padrão de ``ultimo_editor_id``: o chamador não disse quem editou (erro ao aprovar).

Diferente de ``None``, que significa "versão gerada só pela IA, sem editor humano"
(``VersaoResumo.editado_por`` nulo no contrato).
"""

MAX_AUTOMATICAS_ENCADEADAS = 5
"""Defesa contra laço na tabela: hoje a maior cadeia tem 1 automática."""

_AUTORIZADOS_POR_DESTINO: Final[Mapping[SituacaoSolicitacao, frozenset[Autorizado]]] = MappingProxyType(
    {
        destino: frozenset().union(*(t.autorizados for t in TRANSICOES_SOLICITACAO if t.para is destino))
        for destino in {t.para for t in TRANSICOES_SOLICITACAO}
    }
)


def _algum_autoriza(autorizados: frozenset[Autorizado], ator: Ator, dono_id: UUID) -> bool:
    for item in autorizados:
        if item is TipoAtor.SISTEMA and ator.tipo is TipoAtor.SISTEMA:
            return True
        if item is TipoAtor.SOLICITANTE and ator.tipo is not TipoAtor.SISTEMA and ator.id == dono_id:
            return True
        if isinstance(item, Permissao) and ator.tipo is TipoAtor.EQUIPE and item in ator.permissoes:
            return True
    return False


def _permissao_negada(autorizados: frozenset[Autorizado]) -> PermissaoNegada:
    permissoes = sorted(p.value for p in autorizados if isinstance(p, Permissao))
    extras = {"permissao": permissoes[0]} if permissoes else {}
    return PermissaoNegada("Você não tem permissão para esta mudança de situação.", **extras)


def _validar_correlation_id(valor: str | None) -> str | None:
    if valor is None:
        return None
    try:
        return str(UUID(valor))
    except (ValueError, TypeError, AttributeError):
        raise ValueError("correlation_id precisa ser um UUID") from None


def _agora_utc() -> datetime:
    return datetime.now(UTC)


class MaquinaEstados:
    """Aplica as transições da solicitação com histórico e auditoria na mesma transação.

    Args:
        unidade_de_trabalho: fábrica de :class:`UnidadeDeTrabalho` (uma por chamada).
        publicar: ação executada antes de toda gravação de ``aprovada → respondida``.
        relogio: fonte de data e hora com fuso (injetável nos testes).
    """

    def __init__(
        self,
        unidade_de_trabalho: Callable[[], UnidadeDeTrabalho],
        publicar: Publicador,
        relogio: Callable[[], datetime] = _agora_utc,
    ) -> None:
        self._uow = unidade_de_trabalho
        self._publicar = publicar
        self._relogio = relogio

    def transicionar(
        self,
        solicitacao_id: UUID,
        de: SituacaoSolicitacao,
        para: SituacaoSolicitacao,
        ator: Ator,
        motivo: str | None = None,
        correlation_id: str | None = None,
        *,
        versao_linha_esperada: int | None = None,
        ultimo_editor_id: EditorDaVersao | NaoInformado = NAO_INFORMADO,
    ) -> ResultadoTransicao:
        """Muda a situação de ``de`` para ``para`` e dispara as automáticas encadeadas.

        Entrada:
            solicitacao_id: id da solicitação.
            de: situação que o chamador viu (precisa ser a atual).
            para: situação desejada.
            ator: quem pede (ver :class:`Ator`); o ``id`` vem do token.
            motivo: justificativa; obrigatória em reprovar e pedir correção. Vai mascarada
                para o histórico e a auditoria.
            correlation_id: UUID (texto) da requisição ou ``None``; gravado no histórico e na
                auditoria.
            versao_linha_esperada: controle **interno** de concorrência da linha da solicitação
                (``app.solicitacao.versao``, sobe 1 a cada transição). **Não** é a versão da
                minuta do contrato (``DecisaoEntrada.versao``): essa é conferida pelo serviço de
                revisão (#31) antes de chamar aqui. Se informada e diferente →
                ``TransicaoInvalida``.
            ultimo_editor_id: quem criou a versão atual da minuta (RN10). **Obrigatório**
                quando ``para`` é ``aprovada`` (sem ele → ``ValueError``). ``None`` = versão
                gerada só pela IA, sem editor humano: qualquer pessoa com ``minuta:aprovar``
                aprova. Ignorado nas demais transições.

        Responsabilidade do serviço de revisão (#31), que chama este método ao decidir:
            - ler a versão atual da minuta e o último editor **na mesma transação** que a
              decisão (``SELECT ... FOR UPDATE`` na minuta) ou incrementar
              ``app.solicitacao.versao`` ao criar versão, para que uma edição concorrente não
              escape da segregação nem da conferência de versão;
            - rodar ``exige(permissao)`` na API **antes** de conferir ``DecisaoEntrada.versao``,
              mantendo a ordem do contrato (permissão → versão).

        Ordem das validações (contrato, ``revisao_decidir``): existência e posse → permissão →
        versão → segregação de funções → transição → motivo. Um 403 nunca traz
        ``situacao_atual``; quem não é dono recebe 404 e não descobre nada da solicitação.

        Saída: :class:`ResultadoTransicao`.

        Erros (nada é gravado em nenhum deles):
            ``ValueError``: erro de programação (``ultimo_editor_id`` ausente ao aprovar,
                ``correlation_id`` que não é UUID, relógio sem fuso).
            ``NaoEncontrado`` (404): a solicitação não existe ou o solicitante não é o dono.
            ``PermissaoNegada`` (403): o ator não pode disparar essa transição.
            ``SegregacaoDeFuncoes`` (403): quem editou a versão atual tenta aprová-la.
            ``TransicaoInvalida`` (409): versão da linha diferente, gravação concorrente da
                solicitação, situação atual ≠ ``de`` ou ``de → para`` não permitida;
                ``extensoes["situacao_atual"]`` traz a situação atual.
            ``Conflito`` (409): só a cadeia de auditoria foi estendida por outra unidade.
            ``ErroDominio`` (400): motivo obrigatório ausente.
            Qualquer exceção do ``publicar`` ou da gravação é propagada.
        """
        with self._uow() as uow:
            resultado = self.transicionar_na_unidade(
                uow,
                solicitacao_id,
                de,
                para,
                ator,
                motivo,
                correlation_id,
                versao_linha_esperada=versao_linha_esperada,
                ultimo_editor_id=ultimo_editor_id,
            )
            uow.commit()
        self.logar(resultado)
        return resultado

    def transicionar_na_unidade(
        self,
        uow: UnidadeDeTrabalho,
        solicitacao_id: UUID,
        de: SituacaoSolicitacao,
        para: SituacaoSolicitacao,
        ator: Ator,
        motivo: str | None = None,
        correlation_id: str | None = None,
        *,
        versao_linha_esperada: int | None = None,
        ultimo_editor_id: EditorDaVersao | NaoInformado = NAO_INFORMADO,
    ) -> ResultadoTransicao:
        """Igual a :meth:`transicionar`, mas dentro de uma unidade **já aberta** e sem ``commit()``.

        Para o serviço de revisão (#31), que precisa ler a versão da minuta com trava, transicionar
        e gravar a decisão (ou o pedido de complementação) na **mesma** transação. Quem chama faz o
        ``commit()`` e depois :meth:`logar`. Mesmas validações e erros de :meth:`transicionar`.
        """
        if (
            ultimo_editor_id is not None
            and ultimo_editor_id is not NAO_INFORMADO
            and not isinstance(ultimo_editor_id, UUID)
        ):
            raise TypeError("ultimo_editor_id precisa ser UUID ou None")
        if para is SituacaoSolicitacao.APROVADA and ultimo_editor_id is NAO_INFORMADO:
            raise ValueError("ultimo_editor_id é obrigatório para aprovar (RN10)")
        correlation_id = _validar_correlation_id(correlation_id)
        motivo_limpo = mascarar(motivo.strip()) if motivo and motivo.strip() else None
        solicitacao = uow.solicitacoes.obter(solicitacao_id)
        if solicitacao is None or (ator.tipo is TipoAtor.SOLICITANTE and ator.id != solicitacao.usuario_id):
            raise NaoEncontrado("Solicitação não encontrada.")
        dono = solicitacao.usuario_id
        # A permissão é conferida pelo destino pedido (dado do cliente) e não pelo par
        # (de, para): assim o 403 sai antes de qualquer resposta que revele a situação
        # atual. Destino que nenhuma transição alcança (ex.: recebida) também é 403.
        autorizam_destino = _AUTORIZADOS_POR_DESTINO.get(para, frozenset())
        if not autorizam_destino or not _algum_autoriza(autorizam_destino, ator, dono):
            raise _permissao_negada(autorizam_destino)
        if versao_linha_esperada is not None and solicitacao.versao != versao_linha_esperada:
            raise TransicaoInvalida(MSG_VERSAO_DESATUALIZADA, situacao_atual=solicitacao.situacao.value)
        if (
            para is SituacaoSolicitacao.APROVADA
            and isinstance(ultimo_editor_id, UUID)
            and ultimo_editor_id == ator.id
        ):
            raise SegregacaoDeFuncoes(
                "Quem editou a última versão não pode aprová-la. Peça a outro revisor ou ao gestor."
            )
        if solicitacao.situacao is not de:
            raise TransicaoInvalida(
                mensagem_transicao_invalida(solicitacao.situacao, para),
                situacao_atual=solicitacao.situacao.value,
            )
        transicao = transicao_solicitacao(de, para)
        if transicao is None:
            raise TransicaoInvalida(mensagem_transicao_invalida(de, para), situacao_atual=de.value)
        if not ator_autorizado(transicao, ator, dono):
            raise _permissao_negada(transicao.autorizados)
        if transicao.exige_motivo and motivo_limpo is None:
            raise ErroDominio("Informe a justificativa para esta decisão.")

        registros = [self._aplicar(uow, solicitacao, transicao, ator, motivo_limpo, correlation_id)]
        solicitacao = self._atual(uow, solicitacao_id)
        while (automatica := transicao_automatica(solicitacao.situacao)) is not None:
            if len(registros) > MAX_AUTOMATICAS_ENCADEADAS:
                raise RuntimeError("laço de transições automáticas: revise a tabela de estados")
            registros.append(
                self._aplicar(uow, solicitacao, automatica, Ator.sistema(), None, correlation_id)
            )
            solicitacao = self._atual(uow, solicitacao_id)
        return ResultadoTransicao(solicitacao, tuple(registros))

    @staticmethod
    def logar(resultado: ResultadoTransicao) -> None:
        """Registra no log estruturado cada transição de ``resultado`` (chame depois do commit)."""
        for r in resultado.registros:
            log.info(
                "transicao",
                extra={
                    "dados": {
                        "solicitacao_id": str(r.solicitacao_id),
                        "de": r.de.value,
                        "para": r.para.value,
                        "automatica": r.automatica,
                        "ator_papel": r.ator_papel,
                    }
                },
            )

    @staticmethod
    def _atual(uow: UnidadeDeTrabalho, solicitacao_id: UUID) -> Solicitacao:
        atual = uow.solicitacoes.obter(solicitacao_id)
        if atual is None:
            raise RuntimeError("solicitação sumiu dentro da própria unidade de trabalho")
        return atual

    def _agora(self) -> datetime:
        agora = self._relogio()
        if agora.tzinfo is None or agora.utcoffset() is None:
            raise ValueError("o relógio precisa devolver data e hora com fuso")
        return agora

    def _aplicar(
        self,
        uow: UnidadeDeTrabalho,
        solicitacao: Solicitacao,
        transicao: Transicao[SituacaoSolicitacao],
        ator: Ator,
        motivo: str | None,
        correlation_id: str | None,
    ) -> RegistroHistorico:
        """Grava situação, histórico e evento de auditoria de uma transição (sem commit).

        Chegar em ``respondida`` exige publicar antes (RN08), seja pela automática depois de
        aprovar, seja pela retomada de uma ``aprovada`` parada.
        """
        if transicao.para is SituacaoSolicitacao.RESPONDIDA:
            self._publicar(solicitacao, uow, correlation_id)
        agora = self._agora()
        uow.solicitacoes.atualizar_situacao(solicitacao.id, transicao.para, solicitacao.versao)
        registro = RegistroHistorico(
            solicitacao_id=solicitacao.id,
            de=transicao.de,
            para=transicao.para,
            ator_id=ator.id,
            ator_papel=ator.papel,
            motivo=motivo,
            automatica=transicao.automatica,
            correlation_id=correlation_id,
            ocorrido_em=agora,
        )
        uow.historico.registrar(registro)
        uow.auditoria.anexar(
            novo_evento(
                uow.auditoria.ultimo(),
                tipo=TIPO_EVENTO_TRANSICAO,
                entidade="solicitacao",
                entidade_id=str(solicitacao.id),
                ator_id=str(ator.id) if ator.id else None,
                ator_papel=ator.papel,
                dados={
                    "de": transicao.de.value,
                    "para": transicao.para.value,
                    "automatica": transicao.automatica,
                    "motivo": motivo,
                },
                correlation_id=correlation_id,
                ocorrido_em=agora.isoformat(),
            )
        )
        return registro
