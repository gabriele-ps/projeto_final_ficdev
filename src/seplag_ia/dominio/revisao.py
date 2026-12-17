"""Revisão humana da minuta individual (#31; RF09, RF10, RF20, RN04, RN08, RN10).

Casos de uso da mesa de revisão (tag ``revisao`` do contrato):

* **fila** ordenada pelo prazo de SLA (vencidas primeiro) e filtrada pelo papel: quem aprova vê
  ``aguardando_revisao``; quem edita vê também ``em_correcao`` e ``erro_processamento``; quem só
  lê (auditor, admin) vê todas as situações em andamento. O filtro ``situacao`` explícito vale
  por cima disso. Dados do solicitante sempre mascarados;
* **mesa**: solicitação, dicionário atual, fontes, anexos (metadados), linha do tempo interna e
  histórico de versões. Sem ``solicitacao:ver_conteudo``, ``dados_extraidos`` vem mascarado;
* **edição**: toda edição cria a versão N+1 (RN08); quem edita vira o último editor (RN10);
* **decisões** aprovar, reprovar e pedir correção; e **pedir complementação** ao cidadão.

Regras impostas aqui (CONTRIBUTING.md, regra 5): toda mudança de situação passa pela
:class:`~seplag_ia.dominio.maquina_estados.MaquinaEstados`, com ator humano (o ``id`` vem do
token). O LLM nunca aprova: a única entrada do sistema é :meth:`ServicoRevisao.registrar_minuta_ia`,
que só leva ``em_processamento → aguardando_revisao``.

Ordem das validações (contrato, ``revisao_decidir``): permissão (``exige`` na API) → versão
informada = versão atual (``VersaoDesatualizada``, 409) → segregação de funções só para aprovar
(403) → transição a partir de ``aguardando_revisao`` (409). Tudo numa unidade de trabalho que trava
a solicitação antes de ler a versão (sem TOCTOU, #29).

Aprovar publica, na mesma transação, **só os ``campos_publicos``** da versão aprovada
(:func:`~seplag_ia.dominio.revisao_portas.resposta_publicada_de`) e grava o aviso na outbox. Se
algo falhar, nada é gravado e a solicitação continua em ``aguardando_revisao``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import ValidationError

from seplag_ia.core.correlacao import correlation_id_atual
from seplag_ia.core.erros import (
    DadosInvalidos,
    NaoEncontrado,
    PermissaoNegada,
    TransicaoInvalida,
    VersaoDesatualizada,
)
from seplag_ia.core.privacidade import mascarar
from seplag_ia.core.seguranca.cifragem import Cifrador
from seplag_ia.dominio.catalogo import data_de_negocio
from seplag_ia.dominio.contratos import (
    CAMPOS_PUBLICOS_OBRIGATORIOS,
    CAMPOS_PUBLICOS_PERMITIDOS,
    CODIGOS_PENDENCIA_PUBLICOS,
    DicionarioResposta,
)
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import Ator, MaquinaEstados
from seplag_ia.dominio.permissoes import Permissao
from seplag_ia.dominio.repositorios import Solicitacao, UnidadeDeTrabalho
from seplag_ia.dominio.revisao_portas import (
    Decisao,
    DecisaoRegistrada,
    ItemFilaRegistro,
    NotificacaoNova,
    OrigemVersao,
    TipoNotificacao,
    UnidadeDeTrabalhoRevisao,
    VersaoDicionario,
)
from seplag_ia.dominio.solicitacoes_modelos import (
    PedidoComplementacaoRegistrado,
    PendenciaRegistrada,
    RegistroAnexo,
    RegistroSolicitacao,
)
from seplag_ia.dominio.solicitacoes_portas import RepositorioAnexos, RepositorioSolicitacoes

log = logging.getLogger("seplag_ia.dominio.revisao")

S = SituacaoSolicitacao

SLA_REVISAO_DIAS_UTEIS = 5
"""RN04: revisão em até 5 dias úteis, contados do recebimento (America/Cuiaba, sem feriados)."""
DIAS_ALERTA_SLA = 2
"""RN04: alerta em D-2."""

MASCARA = "***"
MSG_SEM_MINUTA = "Ainda não há minuta para revisar nesta solicitação."
MSG_VERSAO_DESATUALIZADA = "Outra pessoa salvou uma versão nova. Veja as diferenças antes de continuar."
MSG_NAO_ENCONTRADA = "Solicitação não encontrada."
MSG_VERSAO_NAO_ENCONTRADA = "Versão não encontrada."
MSG_PENDENCIA_INTERNA = "A pendência FUNDAMENTACAO_INSUFICIENTE é interna e não vai ao solicitante."
MSG_MINUTA_INVALIDA = "A minuta não segue o contrato do dicionário de resposta."
MSG_SEM_APROVAR = "Seu perfil não aprova minutas."
MSG_ULTIMO_EDITOR = "Você editou a última versão. Peça a outro revisor ou ao gestor para aprovar."
MSG_FORA_DA_REVISAO = "A solicitação não está aguardando revisão."
MSG_NAO_REPROCESSA = "Só dá para processar de novo uma solicitação em correção ou com erro de processamento."

_EDITAVEIS: frozenset[S] = frozenset({S.AGUARDANDO_REVISAO, S.EM_CORRECAO, S.APROVADA})
"""Situações em que editar cria versão nova (contrato, ``revisao_criar_versao``)."""

_EM_ANDAMENTO: frozenset[S] = frozenset(
    {
        S.EM_PROCESSAMENTO,
        S.AGUARDANDO_REVISAO,
        S.AGUARDANDO_COMPLEMENTACAO,
        S.EM_CORRECAO,
        S.ERRO_PROCESSAMENTO,
    }
)
_FILA_DE_QUEM_APROVA: frozenset[S] = frozenset({S.AGUARDANDO_REVISAO})
_FILA_DE_QUEM_EDITA: frozenset[S] = frozenset({S.AGUARDANDO_REVISAO, S.EM_CORRECAO, S.ERRO_PROCESSAMENTO})

_MOTIVO_DO_REPROCESSAMENTO: dict[S, Literal["reprocessamento", "retentativa"]] = {
    S.EM_CORRECAO: "reprocessamento",
    S.ERRO_PROCESSAMENTO: "retentativa",
}

_DESTINO_DA_DECISAO: dict[Decisao, S] = {
    Decisao.APROVAR: S.APROVADA,
    Decisao.REPROVAR: S.REPROVADA,
    Decisao.CORRIGIR: S.EM_CORRECAO,
}
_SITUACAO_DA_VERSAO: dict[Decisao, S] = {Decisao.REPROVAR: S.REPROVADA, Decisao.CORRIGIR: S.EM_CORRECAO}
_DECISAO_NO_DICIONARIO: dict[Decisao, str] = {
    Decisao.APROVAR: "aprovada",
    Decisao.REPROVAR: "reprovada",
    Decisao.CORRIGIR: "correcao",
}


class FaixaSla(StrEnum):
    """``FaixaSla`` do contrato."""

    NO_PRAZO = "no_prazo"
    VENCE_D2 = "vence_d2"
    VENCIDA = "vencida"


# --------------------------------------------------------------------------- modelos de saída
@dataclass(frozen=True, slots=True)
class ItemFila:
    """``ItemFila`` do contrato."""

    protocolo: str
    servico: str
    situacao: S
    recebida_em: datetime
    prazo_sla: date
    faixa_sla: FaixaSla
    solicitante_mascarado: str
    responsavel: str | None
    alertas: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PaginaFila:
    """Página da fila (``Paginacao`` + ``ItemFila``)."""

    itens: tuple[ItemFila, ...]
    total: int
    pagina: int
    por_pagina: int


@dataclass(frozen=True, slots=True)
class EventoInterno:
    """``EventoLinhaTempo`` (visão da equipe, com o estado interno e sem nome de servidor)."""

    situacao: S
    situacao_anterior: S | None
    quando: datetime


@dataclass(frozen=True, slots=True)
class VersaoResumo:
    """``VersaoResumo`` do contrato (``editado_por`` é nome de exibição)."""

    versao: int
    criada_em: datetime
    origem: OrigemVersao
    editado_por: str | None
    situacao: S


@dataclass(frozen=True, slots=True)
class MesaRevisao:
    """``ItemRevisao`` do contrato."""

    item: ItemFila
    descricao: str | None
    anexos: tuple[RegistroAnexo, ...]
    linha_do_tempo: tuple[EventoInterno, ...]
    dicionario: Mapping[str, Any]
    versoes: tuple[VersaoResumo, ...]
    pode_aprovar: bool
    motivo_nao_pode_aprovar: str | None


@dataclass(frozen=True, slots=True)
class ResultadoDecisao:
    """``DecisaoResultado`` do contrato."""

    protocolo: str
    situacao: S
    versao: int
    registrada_em: datetime
    publicada: bool


@dataclass(frozen=True, slots=True)
class ResultadoReprocessamento:
    """Resultado de :meth:`ServicoRevisao.reprocessar` e o ``motivo`` do Workflow a disparar."""

    decisao: ResultadoDecisao
    motivo: Literal["reprocessamento", "retentativa"]


@dataclass(frozen=True, slots=True)
class EdicaoMinuta:
    """``EdicaoMinuta`` do contrato, já validada na borda (``prazo`` das pendências ignorado)."""

    versao_base: int
    minuta_resposta: str
    pendencias: tuple[PendenciaRegistrada, ...] | None = None
    campos_publicos: tuple[str, ...] | None = None
    comentario: str | None = None


# --------------------------------------------------------------------------- funções puras
def somar_dias_uteis(inicio: date, dias: int) -> date:
    """``inicio`` + ``dias`` dias úteis (segunda a sexta; sem calendário de feriados)."""
    atual = inicio
    restantes = dias
    while restantes > 0:
        atual += timedelta(days=1)
        if atual.weekday() < 5:
            restantes -= 1
    return atual


def prazo_sla(recebida_em: datetime) -> date:
    """Vencimento do SLA de revisão (RN04): recebimento + 5 dias úteis, em America/Cuiaba."""
    return somar_dias_uteis(data_de_negocio(recebida_em), SLA_REVISAO_DIAS_UTEIS)


def faixa_sla(prazo: date, hoje: date) -> FaixaSla:
    """Vencida depois do prazo; ``vence_d2`` a 2 dias ou menos (RN04); senão no prazo."""
    dias = (prazo - hoje).days
    if dias < 0:
        return FaixaSla.VENCIDA
    if dias <= DIAS_ALERTA_SLA:
        return FaixaSla.VENCE_D2
    return FaixaSla.NO_PRAZO


def mascarar_nome(nome: str | None) -> str:
    """Só a inicial de cada parte do nome (``M*** F***``); sem nome → ``***``."""
    partes = (nome or "").split()
    return " ".join(p[0] + MASCARA for p in partes) if partes else MASCARA


def situacoes_da_fila(permissoes: frozenset[Permissao]) -> frozenset[S]:
    """Situações padrão da fila para quem tem ``permissoes`` (fila filtrada pelo papel)."""
    situacoes: set[S] = set()
    if Permissao.MINUTA_APROVAR in permissoes:
        situacoes |= _FILA_DE_QUEM_APROVA
    if Permissao.MINUTA_EDITAR in permissoes:
        situacoes |= _FILA_DE_QUEM_EDITA
    return frozenset(situacoes) or _EM_ANDAMENTO


def _mascarar_valor(valor: Any, em_claro: bool) -> Any:
    if isinstance(valor, list):
        return [_mascarar_valor(v, em_claro) for v in valor]
    if valor is None or isinstance(valor, bool):
        return valor
    if not em_claro:
        return MASCARA
    return mascarar(valor) if isinstance(valor, str) else valor


def mascarar_dados_extraidos(dados: Mapping[str, Any], em_claro: bool) -> dict[str, Any]:
    """``dados_extraidos`` para a equipe: CPF, e-mail e telefone sempre mascarados.

    Sem ``solicitacao:ver_conteudo`` (``em_claro = False``), todo valor e todo trecho viram ``***``.
    """
    saida: dict[str, Any] = {}
    for chave, item in dados.items():
        origem = dict(item.get("origem") or {})
        if origem.get("trecho") is not None:
            origem["trecho"] = mascarar(origem["trecho"]) if em_claro else MASCARA
        saida[chave] = {"valor": _mascarar_valor(item.get("valor"), em_claro), "origem": origem}
    return saida


def _validar_dicionario(conteudo: Mapping[str, Any]) -> dict[str, Any]:
    try:
        return DicionarioResposta.model_validate(conteudo).model_dump(mode="json", exclude_none=True)
    except ValidationError:
        raise DadosInvalidos(
            MSG_MINUTA_INVALIDA, erros=[{"campo": "dicionario", "mensagem": MSG_MINUTA_INVALIDA}]
        ) from None


def _campos_publicos(pedidos: Iterable[str] | None, anteriores: Iterable[str]) -> list[str]:
    """Lista permitida, sempre com os obrigatórios, na ordem do contrato."""
    escolhidos = set(pedidos if pedidos is not None else anteriores) | set(CAMPOS_PUBLICOS_OBRIGATORIOS)
    return [c for c in CAMPOS_PUBLICOS_PERMITIDOS if c in escolhidos]


def _agora_utc() -> datetime:
    return datetime.now(UTC)


def _exigir(ator: Ator, permissao: Permissao) -> UUID:
    """Defesa em profundidade: a API já confere com ``exige``. Devolve o id da pessoa (do token)."""
    if ator.id is None or permissao not in ator.permissoes:
        raise PermissaoNegada("Seu perfil não permite esta ação.", permissao=permissao.value)
    return ator.id


# --------------------------------------------------------------------------- serviço
class ServicoRevisao:
    """Casos de uso da mesa de revisão.

    Args:
        unidade_de_trabalho: fábrica de :class:`UnidadeDeTrabalhoRevisao` (memória ou Postgres).
        solicitacoes: leitura das solicitações (protocolo, descrição cifrada, histórico).
        anexos: leitura dos metadados dos anexos.
        cifrador: decifra a descrição da solicitação.
        relogio: data e hora com fuso (injetável nos testes); é o mesmo da máquina de estados.
    """

    def __init__(
        self,
        unidade_de_trabalho: Callable[[], UnidadeDeTrabalhoRevisao],
        solicitacoes: RepositorioSolicitacoes,
        anexos: RepositorioAnexos,
        cifrador: Cifrador,
        relogio: Callable[[], datetime] = _agora_utc,
    ) -> None:
        self._uow = unidade_de_trabalho
        self.solicitacoes = solicitacoes
        self.anexos = anexos
        self.cifrador = cifrador
        self._relogio = relogio
        self._maquina = MaquinaEstados(unidade_de_trabalho, self._publicar, relogio)

    @property
    def maquina(self) -> MaquinaEstados:
        """A máquina de estados desta revisão (mesma unidade de trabalho e mesmo publicador).

        Para o processamento automático (#179), que pede as transições do sistema por ela.
        """
        return self._maquina

    # ---------------------------------------------------------------- leitura
    def fila(
        self,
        ator: Ator,
        situacoes: Iterable[S] | None = None,
        servicos: Iterable[str] | None = None,
        faixa: FaixaSla | None = None,
        atribuidas_a_mim: bool = False,
        pagina: int = 1,
        por_pagina: int = 20,
    ) -> PaginaFila:
        """``revisao_listar_fila``: ordenada por ``prazo_sla`` crescente (vencidas primeiro)."""
        _exigir(ator, Permissao.FILA_VER)
        filtro = frozenset(situacoes) if situacoes else situacoes_da_fila(ator.permissoes)
        with self._uow() as uow:
            registros = uow.revisao.fila(
                filtro,
                frozenset(servicos) if servicos else None,
                ator.id if atribuidas_a_mim else None,
            )
        hoje = data_de_negocio(self._agora())
        itens = [self._item_fila(r, hoje) for r in registros]
        if faixa is not None:
            itens = [i for i in itens if i.faixa_sla is faixa]
        itens.sort(key=lambda i: (i.prazo_sla, i.recebida_em, i.protocolo))
        inicio = (pagina - 1) * por_pagina
        return PaginaFila(tuple(itens[inicio : inicio + por_pagina]), len(itens), pagina, por_pagina)

    def obter(self, ator: Ator, protocolo: str) -> MesaRevisao:
        """``revisao_obter``: a mesa com o dicionário da versão atual. Sem minuta → 404."""
        _exigir(ator, Permissao.FILA_VER)
        registro = self._registro(protocolo)
        with self._uow() as uow:
            versoes = uow.revisao.versoes(registro.id)
            decisoes = uow.revisao.decisoes(registro.id)
            editores = {v.editado_por for v in versoes if v.editado_por}
            nomes = uow.revisao.nomes({registro.usuario_id} | editores)
        if not versoes:
            raise NaoEncontrado(MSG_SEM_MINUTA)
        atual = versoes[-1]
        em_claro = Permissao.SOLICITACAO_VER_CONTEUDO in ator.permissoes
        item = self._item_fila(
            ItemFilaRegistro(
                solicitacao_id=registro.id,
                protocolo=registro.protocolo,
                servico=registro.servico,
                situacao=registro.situacao,
                recebida_em=registro.criada_em,
                solicitante_nome=nomes.get(registro.usuario_id),
                responsavel_nome=None,
                alertas=tuple(atual.conteudo.get("alertas") or ()),
            ),
            data_de_negocio(self._agora()),
        )
        pode, motivo = self._pode_aprovar(ator, registro.situacao, atual)
        return MesaRevisao(
            item=item,
            descricao=mascarar(self.cifrador.decifrar(registro.descricao_cifrada)) if em_claro else None,
            anexos=tuple(self.anexos.listar_da_solicitacao(registro.id)),
            linha_do_tempo=self._linha_do_tempo(registro),
            dicionario=self._dicionario(atual, decisoes, em_claro),
            versoes=tuple(self._resumo(v, nomes) for v in versoes),
            pode_aprovar=pode,
            motivo_nao_pode_aprovar=motivo,
        )

    def listar_versoes(self, ator: Ator, protocolo: str) -> tuple[VersaoResumo, ...]:
        """``revisao_listar_versoes``: versões em ordem crescente (quem editou, quando, situação)."""
        _exigir(ator, Permissao.FILA_VER)
        registro = self._registro(protocolo)
        with self._uow() as uow:
            versoes = uow.revisao.versoes(registro.id)
            nomes = uow.revisao.nomes({v.editado_por for v in versoes if v.editado_por})
        return tuple(self._resumo(v, nomes) for v in versoes)

    def obter_versao(self, ator: Ator, protocolo: str, numero: int) -> dict[str, Any]:
        """``revisao_obter_versao``: o dicionário completo de uma versão (mascarado como na mesa)."""
        _exigir(ator, Permissao.FILA_VER)
        registro = self._registro(protocolo)
        with self._uow() as uow:
            versoes = uow.revisao.versoes(registro.id)
            decisoes = uow.revisao.decisoes(registro.id)
        versao = next((v for v in versoes if v.versao == numero), None)
        if versao is None:
            raise NaoEncontrado(MSG_VERSAO_NAO_ENCONTRADA)
        return self._dicionario(versao, decisoes, Permissao.SOLICITACAO_VER_CONTEUDO in ator.permissoes)

    # ---------------------------------------------------------------- escrita (humano)
    def criar_versao(self, ator: Ator, protocolo: str, edicao: EdicaoMinuta) -> MesaRevisao:
        """``revisao_criar_versao``: cria a versão N+1 e devolve a mesa atualizada.

        ``em_correcao`` e ``aprovada`` voltam para ``aguardando_revisao`` (RN08: nova aprovação);
        ``aguardando_revisao`` continua. Fora disso → 409. Quem edita vira o último editor (RN10).
        """
        _exigir(ator, Permissao.MINUTA_EDITAR)
        registro = self._registro(protocolo)
        cid = correlation_id_atual.get()
        with self._uow() as uow:
            uow.revisao.travar(registro.id)
            atual = self._versao_atual(uow, registro.id)
            if edicao.versao_base != atual.versao:
                raise VersaoDesatualizada(MSG_VERSAO_DESATUALIZADA, versao_atual=atual.versao)
            situacao = self._situacao(uow, registro.id)
            if situacao not in _EDITAVEIS:
                raise TransicaoInvalida(
                    f'A solicitação está em "{situacao.value}" e a minuta não pode ser editada.',
                    situacao_atual=situacao.value,
                )
            conteudo = dict(atual.conteudo)
            conteudo["minuta_resposta"] = edicao.minuta_resposta
            if edicao.pendencias is not None:
                conteudo["pendencias"] = [
                    {"codigo": p.codigo.value, "descricao": p.descricao} for p in edicao.pendencias
                ]
            conteudo["campos_publicos"] = _campos_publicos(
                edicao.campos_publicos, conteudo["campos_publicos"]
            )
            nova = self._nova_versao(
                atual.solicitacao_id, atual.versao + 1, conteudo, OrigemVersao.EDICAO_HUMANA, ator.id
            )
            resultado = None
            if situacao is not S.AGUARDANDO_REVISAO:
                resultado = self._maquina.transicionar_na_unidade(
                    uow, registro.id, situacao, S.AGUARDANDO_REVISAO, ator, edicao.comentario, cid
                )
            uow.revisao.inserir_versao(nova)
            uow.commit()
        if resultado is not None:
            MaquinaEstados.logar(resultado)
        log.info(
            "revisao_versao_criada",
            extra={"dados": {"solicitacao_id": str(registro.id), "versao": nova.versao}},
        )
        return self.obter(ator, protocolo)

    def decidir(
        self, ator: Ator, protocolo: str, decisao: Decisao, versao: int, justificativa: str | None
    ) -> ResultadoDecisao:
        """``revisao_decidir``: aprovar (publica, ``respondida``); reprovar ou corrigir (``em_correcao``)."""
        revisor_id = _exigir(ator, Permissao.MINUTA_APROVAR)
        registro = self._registro(protocolo)
        cid = correlation_id_atual.get()
        texto = mascarar(justificativa.strip()) if justificativa and justificativa.strip() else None
        with self._uow() as uow:
            uow.revisao.travar(registro.id)
            atual = self._versao_atual(uow, registro.id, para_decidir=True)
            if versao != atual.versao:
                raise VersaoDesatualizada(MSG_VERSAO_DESATUALIZADA, versao_atual=atual.versao)
            resultado = self._maquina.transicionar_na_unidade(
                uow,
                registro.id,
                S.AGUARDANDO_REVISAO,
                _DESTINO_DA_DECISAO[decisao],
                ator,
                texto,
                cid,
                ultimo_editor_id=atual.editado_por,
            )
            if decisao in _SITUACAO_DA_VERSAO:
                uow.revisao.marcar_versao(registro.id, atual.versao, _SITUACAO_DA_VERSAO[decisao])
            agora = self._agora()
            uow.revisao.registrar_decisao(
                DecisaoRegistrada(atual.id, registro.id, atual.versao, decisao, revisor_id, texto, agora)
            )
            uow.commit()
        MaquinaEstados.logar(resultado)
        final = resultado.solicitacao.situacao
        log.info(
            "revisao_decisao",
            extra={
                "dados": {
                    "solicitacao_id": str(registro.id),
                    "decisao": decisao.value,
                    "versao": atual.versao,
                }
            },
        )
        return ResultadoDecisao(registro.protocolo, final, atual.versao, agora, final is S.RESPONDIDA)

    def pedir_complementacao(
        self,
        ator: Ator,
        protocolo: str,
        versao: int,
        pendencias: Iterable[PendenciaRegistrada],
        mensagem: str | None,
    ) -> ResultadoDecisao:
        """``revisao_pedir_complementacao``: ``aguardando_revisao → aguardando_complementacao``.

        O pedido é gravado na mesma transação e **depois** da transição (invariante da #28). Não
        conta como edição para a segregação de funções.
        """
        _exigir(ator, Permissao.MINUTA_EDITAR)
        lista = tuple(pendencias)
        if not lista or any(p.codigo not in CODIGOS_PENDENCIA_PUBLICOS for p in lista):
            raise DadosInvalidos(
                MSG_PENDENCIA_INTERNA, erros=[{"campo": "pendencias", "mensagem": MSG_PENDENCIA_INTERNA}]
            )
        registro = self._registro(protocolo)
        cid = correlation_id_atual.get()
        with self._uow() as uow:
            uow.revisao.travar(registro.id)
            atual = self._versao_atual(uow, registro.id, para_decidir=True)
            if versao != atual.versao:
                raise VersaoDesatualizada(MSG_VERSAO_DESATUALIZADA, versao_atual=atual.versao)
            resultado = self._maquina.transicionar_na_unidade(
                uow, registro.id, S.AGUARDANDO_REVISAO, S.AGUARDANDO_COMPLEMENTACAO, ator, None, cid
            )
            uow.revisao.marcar_versao(registro.id, atual.versao, S.AGUARDANDO_COMPLEMENTACAO)
            agora = self._agora()
            uow.revisao.registrar_pedido(
                PedidoComplementacaoRegistrado(registro.id, lista, mensagem or None, ator.id, agora)
            )
            uow.revisao.notificar(
                NotificacaoNova(
                    registro.usuario_id,
                    TipoNotificacao.COMPLEMENTACAO_PEDIDA,
                    registro.id,
                    f"Complemente a solicitação {registro.protocolo}",
                    "A equipe precisa de mais informações. Veja o que falta no detalhe do protocolo.",
                )
            )
            uow.commit()
        MaquinaEstados.logar(resultado)
        return ResultadoDecisao(
            registro.protocolo, resultado.solicitacao.situacao, atual.versao, agora, False
        )

    def reprocessar(self, ator: Ator, protocolo: str) -> ResultadoReprocessamento:
        """``revisao_reprocessar``: volta ao processamento (RF12, PDF §8 e §9).

        ``em_correcao → em_processamento`` (motivo ``reprocessamento``, "regerar com IA") ou
        ``erro_processamento → em_processamento`` (motivo ``retentativa``). Outras situações →
        ``TransicaoInvalida``; por isso um segundo pedido, com o primeiro ainda em curso, não
        dispara outra execução. O Workflow grava a minuta nova como versão N+1, sem apagar as
        anteriores. Sem orientação, o último editor não muda (RN10). Sem minuta ainda (erro antes da
        1ª versão), ``versao`` é 1, a que o Workflow vai gerar: o contrato exige ``versao >= 1``.
        """
        _exigir(ator, Permissao.MINUTA_EDITAR)
        registro = self._registro(protocolo)
        cid = correlation_id_atual.get()
        with self._uow() as uow:
            uow.revisao.travar(registro.id)
            de = self._situacao(uow, registro.id)
            if de not in _MOTIVO_DO_REPROCESSAMENTO:
                raise TransicaoInvalida(MSG_NAO_REPROCESSA, situacao_atual=de.value)
            resultado = self._maquina.transicionar_na_unidade(
                uow, registro.id, de, S.EM_PROCESSAMENTO, ator, None, cid
            )
            atual = uow.revisao.versao_atual(registro.id)
            agora = self._agora()
            uow.commit()
        MaquinaEstados.logar(resultado)
        decisao = ResultadoDecisao(
            registro.protocolo, resultado.solicitacao.situacao, atual.versao if atual else 1, agora, False
        )
        return ResultadoReprocessamento(decisao, _MOTIVO_DO_REPROCESSAMENTO[de])

    # ---------------------------------------------------------------- escrita (sistema)
    def registrar_minuta_ia(
        self,
        solicitacao_id: UUID,
        dicionario: DicionarioResposta | Mapping[str, Any],
        orientador_id: UUID | None = None,
    ) -> VersaoDicionario:
        """Grava a minuta gerada pelo Workflow e leva ``em_processamento → aguardando_revisao``.

        Interface para o Squad IA (``ProcessarSolicitacao``). A versão nasce em
        ``aguardando_revisao``; ``versao`` e ``situacao`` do dicionário são definidos aqui. Último
        editor (RN10): quem orientou o reprocessamento; sem orientação, o da versão anterior.

        **Idempotente (#179):** se a solicitação já está em ``aguardando_revisao`` e a versão
        atual é da IA com o mesmo conteúdo, devolve essa versão sem gravar nada (o Workflow
        repetiu a gravação depois de uma falha). Conteúdo diferente continua sendo recusado.

        Erros: ``NaoEncontrado``; ``DadosInvalidos`` (fora do contrato ou protocolo diferente);
        ``TransicaoInvalida`` (a solicitação não está em ``em_processamento``).
        """
        registro = self.solicitacoes.obter(solicitacao_id)
        if registro is None:
            raise NaoEncontrado(MSG_NAO_ENCONTRADA)
        bruto = (
            dicionario.model_dump(mode="json")
            if isinstance(dicionario, DicionarioResposta)
            else dict(dicionario)
        )
        if bruto.get("protocolo") != registro.protocolo:
            raise DadosInvalidos(
                MSG_MINUTA_INVALIDA, erros=[{"campo": "protocolo", "mensagem": MSG_MINUTA_INVALIDA}]
            )
        with self._uow() as uow:
            uow.revisao.travar(solicitacao_id)
            anterior = uow.revisao.versao_atual(solicitacao_id)
            if self._repeticao_da_ia(uow, solicitacao_id, anterior, bruto):
                assert anterior is not None
                return anterior
            editor = (
                orientador_id if orientador_id is not None else (anterior.editado_por if anterior else None)
            )
            nova = self._nova_versao(
                solicitacao_id, (anterior.versao + 1) if anterior else 1, bruto, OrigemVersao.IA, editor
            )
            resultado = self._maquina.transicionar_na_unidade(
                uow,
                solicitacao_id,
                S.EM_PROCESSAMENTO,
                S.AGUARDANDO_REVISAO,
                Ator.sistema(),
                None,
                correlation_id_atual.get(),
            )
            uow.revisao.inserir_versao(nova)
            uow.commit()
        MaquinaEstados.logar(resultado)
        return nova

    # ---------------------------------------------------------------- apoio
    def _repeticao_da_ia(
        self,
        uow: UnidadeDeTrabalhoRevisao,
        solicitacao_id: UUID,
        anterior: VersaoDicionario | None,
        bruto: Mapping[str, Any],
    ) -> bool:
        """A minuta pedida já é a versão atual (mesmo conteúdo, da IA, em ``aguardando_revisao``)."""
        if anterior is None or anterior.origem is not OrigemVersao.IA:
            return False
        if self._situacao(uow, solicitacao_id) is not S.AGUARDANDO_REVISAO:
            return False
        mesma = dict(bruto)
        mesma.update(versao=anterior.versao, situacao=S.AGUARDANDO_REVISAO.value, revisao=None)
        return _validar_dicionario(mesma) == dict(anterior.conteudo)

    def _publicar(self, solicitacao: Solicitacao, uow: UnidadeDeTrabalho, correlation_id: str | None) -> None:
        """``Publicador`` da máquina: aprova e publica a versão atual na mesma transação (RN08)."""
        revisao = getattr(uow, "revisao", None)
        if revisao is None:
            raise RuntimeError("a publicação precisa da unidade de trabalho da revisão")
        atual = revisao.versao_atual(solicitacao.id)
        if atual is None:
            raise TransicaoInvalida(MSG_SEM_MINUTA, situacao_atual=solicitacao.situacao.value)
        agora = self._agora()
        revisao.marcar_versao(solicitacao.id, atual.versao, S.APROVADA)
        revisao.marcar_versao(solicitacao.id, atual.versao, S.RESPONDIDA, publicada_em=agora)
        protocolo = atual.conteudo["protocolo"]
        revisao.notificar(
            NotificacaoNova(
                solicitacao.usuario_id,
                TipoNotificacao.RESPOSTA_APROVADA,
                solicitacao.id,
                f"Resposta disponível: {protocolo}",
                "A resposta da sua solicitação foi aprovada pela equipe. Veja no detalhe do protocolo.",
            )
        )

    def _agora(self) -> datetime:
        agora = self._relogio()
        if agora.tzinfo is None or agora.utcoffset() is None:
            raise ValueError("o relógio precisa devolver data e hora com fuso")
        return agora.astimezone(UTC)

    def _registro(self, protocolo: str) -> RegistroSolicitacao:
        registro = self.solicitacoes.obter_por_protocolo(protocolo)
        if registro is None:
            raise NaoEncontrado(MSG_NAO_ENCONTRADA)
        return registro

    @staticmethod
    def _situacao(uow: UnidadeDeTrabalhoRevisao, solicitacao_id: UUID) -> S:
        atual = uow.solicitacoes.obter(solicitacao_id)
        if atual is None:
            raise NaoEncontrado(MSG_NAO_ENCONTRADA)
        return atual.situacao

    def _versao_atual(
        self, uow: UnidadeDeTrabalhoRevisao, solicitacao_id: UUID, *, para_decidir: bool = False
    ) -> VersaoDicionario:
        atual = uow.revisao.versao_atual(solicitacao_id)
        if atual is None:
            situacao = self._situacao(uow, solicitacao_id)
            raise TransicaoInvalida(
                MSG_SEM_MINUTA if not para_decidir else MSG_FORA_DA_REVISAO, situacao_atual=situacao.value
            )
        return atual

    def _nova_versao(
        self,
        solicitacao_id: UUID,
        numero: int,
        conteudo: Mapping[str, Any],
        origem: OrigemVersao,
        editor: UUID | None,
    ) -> VersaoDicionario:
        bruto = dict(conteudo)
        bruto.update(versao=numero, situacao=S.AGUARDANDO_REVISAO.value, revisao=None)
        return VersaoDicionario(
            id=uuid4(),
            solicitacao_id=solicitacao_id,
            versao=numero,
            conteudo=_validar_dicionario(bruto),
            origem=origem,
            editado_por=editor,
            situacao=S.AGUARDANDO_REVISAO,
            criada_em=self._agora(),
        )

    def _item_fila(self, r: ItemFilaRegistro, hoje: date) -> ItemFila:
        prazo = prazo_sla(r.recebida_em)
        return ItemFila(
            protocolo=r.protocolo,
            servico=r.servico,
            situacao=r.situacao,
            recebida_em=r.recebida_em.astimezone(UTC),
            prazo_sla=prazo,
            faixa_sla=faixa_sla(prazo, hoje),
            solicitante_mascarado=mascarar_nome(r.solicitante_nome),
            responsavel=r.responsavel_nome,
            alertas=r.alertas,
        )

    @staticmethod
    def _pode_aprovar(ator: Ator, situacao: S, atual: VersaoDicionario) -> tuple[bool, str | None]:
        if Permissao.MINUTA_APROVAR not in ator.permissoes:
            return False, MSG_SEM_APROVAR
        if situacao is not S.AGUARDANDO_REVISAO:
            return False, MSG_FORA_DA_REVISAO
        if atual.editado_por is not None and atual.editado_por == ator.id:
            return False, MSG_ULTIMO_EDITOR
        return True, None

    def _linha_do_tempo(self, registro: RegistroSolicitacao) -> tuple[EventoInterno, ...]:
        eventos = [EventoInterno(S.RECEBIDA, None, registro.criada_em.astimezone(UTC))]
        eventos += [
            EventoInterno(h.para, h.de, h.ocorrido_em.astimezone(UTC))
            for h in self.solicitacoes.historico(registro.id)
        ]
        return tuple(eventos)

    @staticmethod
    def _resumo(versao: VersaoDicionario, nomes: Mapping[UUID, str]) -> VersaoResumo:
        editor = None
        if versao.origem is OrigemVersao.EDICAO_HUMANA and versao.editado_por is not None:
            editor = nomes.get(versao.editado_por, MASCARA)
        return VersaoResumo(
            versao.versao, versao.criada_em.astimezone(UTC), versao.origem, editor, versao.situacao
        )

    @staticmethod
    def _dicionario(
        versao: VersaoDicionario, decisoes: Iterable[DecisaoRegistrada], em_claro: bool
    ) -> dict[str, Any]:
        """Dicionário da versão para a equipe: ``versao``/``situacao`` da linha e a última decisão dela."""
        saida = dict(versao.conteudo)
        saida["versao"] = versao.versao
        saida["situacao"] = versao.situacao.value
        saida["dados_extraidos"] = mascarar_dados_extraidos(saida.get("dados_extraidos") or {}, em_claro)
        da_versao = [d for d in decisoes if d.alvo_id == versao.id]
        if da_versao:
            ultima = da_versao[-1]
            saida["revisao"] = {
                "decisao": _DECISAO_NO_DICIONARIO[ultima.decisao],
                "revisor_id": str(ultima.revisor_id),
                "data": ultima.decidida_em.astimezone(UTC).isoformat(),
                "justificativa": ultima.justificativa,
                "versao_aprovada": versao.versao if ultima.decisao is Decisao.APROVAR else None,
            }
        else:
            saida["revisao"] = None
        return saida
