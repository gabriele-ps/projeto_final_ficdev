"""Relatório gerencial: geração sob demanda, fila do gestor, edição e decisão (#34; RF08, RF09, RN09).

Casos de uso (tag ``relatorio`` do contrato):

* **gerar** (``relatorios_gerar``): registra período, filtros, ``versao_dados`` e indicadores usados;
  pede o snapshot à :class:`~seplag_ia.dominio.relatorios_portas.FonteSnapshot` e a minuta ao
  :class:`~seplag_ia.dominio.relatorios_portas.RedatorMinuta`, que **só** recebe o snapshot
  (números já calculados). Resultado em ``aguardando_revisao``. Idempotente por
  ``Idempotency-Key``;
* **fila e consulta**: o gestor vê o texto, o snapshot (dados, gráficos e fontes), os alertas
  do validador, as versões e a diferença entre elas;
* **editar**: toda edição cria a versão N+1 e roda o validador de números de novo;
* **decidir**: aprovar, reprovar ou pedir correção, com revisor, data, justificativa e versão;
* **regerar**: depois de reprovar ou pedir correção, nova versão da IA com o mesmo snapshot;
* **exportar** em Markdown só o aprovado (PDF fora do MVP, ``docs/05``).

Regras impostas aqui (CONTRIBUTING.md, regra 5): só pessoa muda a situação, e só por este serviço, com a
tabela :data:`~seplag_ia.dominio.estados.TRANSICOES_RELATORIO` e a permissão do ator (o ``id`` vem
do token). O redator nunca aprova nem muda situação. Versão com ``numero_fora_do_snapshot`` não
pode ser aprovada (RF08: a minuta é bloqueada); o gestor edita, regera ou reprova. Quem editou a
versão atual não a aprova (RN10, segregação de funções, 403). ``aprovado`` é
final: nenhuma versão nova (o banco repete a trava por *trigger*). Aprovar o relatório não aprova
solicitações (RN09): este serviço não toca em ``app.solicitacao``.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from seplag_ia.core.correlacao import correlation_id_atual
from seplag_ia.core.erros import (
    Conflito,
    DadosInvalidos,
    EmAndamento,
    NaoEncontrado,
    PermissaoNegada,
    SegregacaoDeFuncoes,
    ServicoIndisponivel,
    TransicaoInvalida,
    VersaoDesatualizada,
)
from seplag_ia.core.privacidade import mascarar
from seplag_ia.dominio.auditoria import novo_evento
from seplag_ia.dominio.estados import SituacaoRelatorio, transicao_relatorio
from seplag_ia.dominio.maquina_estados import Ator
from seplag_ia.dominio.permissoes import Permissao
from seplag_ia.dominio.relatorios_portas import (
    ALERTAS_QUE_BLOQUEIAM,
    ChaveRelatorio,
    DecisaoRelatorio,
    FiltrosRelatorio,
    FonteSnapshot,
    MinutaGerada,
    RedatorMinuta,
    RelatorioRegistro,
    Snapshot,
    UnidadeDeTrabalhoRelatorios,
    VersaoRelatorio,
)
from seplag_ia.dominio.revisao_portas import Decisao, OrigemVersao

log = logging.getLogger("seplag_ia.dominio.relatorios")

R = SituacaoRelatorio
ENTIDADE = "relatorio_gerencial"
RETRY_EM_ANDAMENTO_SEGUNDOS = 5

MSG_NAO_ENCONTRADO = "Relatório não encontrado."
MSG_VERSAO_NAO_ENCONTRADA = "Versão do relatório não encontrada."
MSG_VERSAO_CONCORRENTE = "Outra pessoa salvou uma versão nova. Veja as diferenças antes de continuar."
MSG_SEM_PERMISSAO = "Seu perfil não permite esta ação."
MSG_GERACAO_INDISPONIVEL = (
    "A geração do relatório ainda não está disponível neste ambiente (snapshot ou minuta da IA)."
)
MSG_CHAVE_REUSADA = (
    "Esta Idempotency-Key já foi usada com outros filtros. Gere uma chave nova para um pedido diferente."
)
MSG_EM_ANDAMENTO = (
    "Um pedido com esta Idempotency-Key ainda está gerando o relatório. Tente de novo em instantes."
)
MSG_JUSTIFICATIVA = "Informe a justificativa para reprovar ou pedir correção."
MSG_BLOQUEADA = (
    "Esta versão tem número que não está nos dados do relatório. Edite o texto, regere ou reprove."
)
MSG_EXPORTAR_NAO_APROVADO = "Só o relatório aprovado pode ser exportado."
MSG_ULTIMO_EDITOR = "Quem editou a última versão não pode aprová-la. Peça a outro gestor."
MSG_SEM_APROVAR = "Seu perfil não aprova relatórios."
MSG_FORA_DA_REVISAO = "O relatório não está aguardando revisão."
MSG_SO_MARKDOWN = "Nesta versão só há exportação em Markdown (formato md)."

EDITAVEIS = frozenset({R.AGUARDANDO_REVISAO, R.EM_CORRECAO})
REGERAVEIS = frozenset({R.REPROVADO, R.EM_CORRECAO})
_DESTINO_DA_DECISAO = {
    Decisao.APROVAR: R.APROVADO,
    Decisao.REPROVAR: R.REPROVADO,
    Decisao.CORRIGIR: R.EM_CORRECAO,
}


# --------------------------------------------------------------------------- saídas do serviço
@dataclass(frozen=True, slots=True)
class RevisaoRelatorio:
    """A última decisão humana (``Relatorio.revisao``). ``revisor`` é o nome de exibição."""

    decisao: Decisao
    revisor: str
    decidida_em: datetime
    justificativa: str | None
    versao: int


@dataclass(frozen=True, slots=True)
class RelatorioDetalhe:
    """O relatório com a versão em vigor (``Relatorio`` do contrato).

    ``pode_aprovar`` vale para o ator que pediu (permissão, situação, RN10 e bloqueio do
    validador); quando é ``False``, ``motivo_nao_pode_aprovar`` diz por quê em linguagem simples.
    """

    registro: RelatorioRegistro
    versao: VersaoRelatorio
    revisao: RevisaoRelatorio | None
    pode_aprovar: bool = False
    motivo_nao_pode_aprovar: str | None = None


@dataclass(frozen=True, slots=True)
class ResultadoGeracao:
    """Saída de :meth:`ServicoRelatorios.gerar`: ``repetido`` = repetição idempotente (200)."""

    relatorio: RelatorioDetalhe
    repetido: bool


@dataclass(frozen=True, slots=True)
class PaginaRelatorios:
    """Página da fila do gestor."""

    itens: tuple[RelatorioRegistro, ...]
    total: int
    pagina: int
    por_pagina: int


@dataclass(frozen=True, slots=True)
class VersaoResumoRelatorio:
    """``VersaoResumo`` de uma versão do relatório (``situacao`` = a decisão tomada sobre ela)."""

    versao: int
    criada_em: datetime
    origem: OrigemVersao
    editado_por: str | None
    situacao: str


@dataclass(frozen=True, slots=True)
class Alteracao:
    """Item de ``Diff.alteracoes``."""

    campo: str
    tipo: str
    antes: Any
    depois: Any


@dataclass(frozen=True, slots=True)
class DiffRelatorio:
    """``Diff`` entre duas versões."""

    de: int
    para: int
    alteracoes: tuple[Alteracao, ...]
    diff_unificado: str


# --------------------------------------------------------------------------- funções puras
def hash_filtros(filtros: FiltrosRelatorio) -> str:
    """SHA-256 do JSON canônico dos filtros (o "corpo" da idempotência)."""
    canonico = json.dumps(filtros.como_json(), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def bloqueia_aprovacao(alertas: Sequence[str]) -> bool:
    """``True`` se algum alerta do validador impede aprovar a versão."""
    return any(a in ALERTAS_QUE_BLOQUEIAM for a in alertas)


def _pode_aprovar(ator: Ator, situacao: SituacaoRelatorio, atual: VersaoRelatorio) -> tuple[bool, str | None]:
    """Mesmas regras de :meth:`ServicoRelatorios.decidir` para ``aprovar``, sem lançar erro."""
    if Permissao.RELATORIO_APROVAR not in ator.permissoes:
        return False, MSG_SEM_APROVAR
    if situacao is not R.AGUARDANDO_REVISAO:
        return False, MSG_FORA_DA_REVISAO
    if atual.editado_por is not None and atual.editado_por == ator.id:
        return False, MSG_ULTIMO_EDITOR
    if bloqueia_aprovacao(atual.alertas):
        return False, MSG_BLOQUEADA
    return True, None


def _exigir(ator: Ator, permissao: Permissao) -> UUID:
    """Defesa em profundidade: a API já exigiu a permissão; o domínio confere de novo."""
    if ator.id is None or permissao not in ator.permissoes:
        raise PermissaoNegada(MSG_SEM_PERMISSAO, permissao=permissao.value)
    return ator.id


def _agora_utc() -> datetime:
    return datetime.now(UTC)


def _limpar(texto: str | None) -> str | None:
    return mascarar(texto.strip()) if texto and texto.strip() else None


# --------------------------------------------------------------------------- serviço
class ServicoRelatorios:
    """Casos de uso do relatório gerencial.

    Args:
        fabrica_uow: abre uma :class:`UnidadeDeTrabalhoRelatorios` (memória ou Postgres).
        fonte: snapshot das views gold (``None`` = geração indisponível, 503).
        redator: minuta da IA e validador (``None`` = geração e edição indisponíveis, 503).
        relogio: hora atual em UTC (injetável nos testes).
    """

    def __init__(
        self,
        fabrica_uow: Callable[[], UnidadeDeTrabalhoRelatorios],
        fonte: FonteSnapshot | None = None,
        redator: RedatorMinuta | None = None,
        relogio: Callable[[], datetime] = _agora_utc,
    ) -> None:
        self._fabrica = fabrica_uow
        self._fonte = fonte
        self._redator = redator
        self._relogio = relogio

    # ------------------------------------------------------------------ leitura
    def listar(
        self, ator: Ator, situacao: SituacaoRelatorio | None, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaRelatorios:
        """Fila do gestor (mais recentes primeiro), opcionalmente por situação."""
        _exigir(ator, Permissao.RELATORIO_GERAR)
        with self._fabrica() as uow:
            todos = uow.relatorios.listar(situacao)
        inicio = (pagina - 1) * por_pagina
        return PaginaRelatorios(tuple(todos[inicio : inicio + por_pagina]), len(todos), pagina, por_pagina)

    def obter(self, ator: Ator, relatorio_id: UUID) -> RelatorioDetalhe:
        """Relatório com a versão atual, o snapshot, os alertas e a última decisão."""
        _exigir(ator, Permissao.RELATORIO_GERAR)
        with self._fabrica() as uow:
            return self._detalhe(uow, self._registro(uow, relatorio_id), ator)

    def listar_versoes(self, ator: Ator, relatorio_id: UUID) -> tuple[VersaoResumoRelatorio, ...]:
        """Versões em ordem crescente, com quem editou e a decisão tomada sobre cada uma."""
        _exigir(ator, Permissao.RELATORIO_GERAR)
        with self._fabrica() as uow:
            registro = self._registro(uow, relatorio_id)
            versoes = uow.relatorios.versoes(relatorio_id)
            decididas = {d.versao: d.decisao for d in uow.relatorios.decisoes(relatorio_id)}
            nomes = uow.relatorios.nomes({v.editado_por for v in versoes if v.editado_por})
        return tuple(self._resumo(v, registro, decididas, nomes) for v in versoes)

    def diff(self, ator: Ator, relatorio_id: UUID, de: int, para: int) -> DiffRelatorio:
        """Diferença de texto, alertas e dados entre duas versões."""
        _exigir(ator, Permissao.RELATORIO_GERAR)
        with self._fabrica() as uow:
            self._registro(uow, relatorio_id)
            por_numero = {v.versao: v for v in uow.relatorios.versoes(relatorio_id)}
        if de not in por_numero or para not in por_numero:
            raise NaoEncontrado(MSG_VERSAO_NAO_ENCONTRADA)
        a, b = por_numero[de], por_numero[para]
        campos = {
            "texto_markdown": (a.texto_markdown, b.texto_markdown),
            "alertas": (list(a.alertas), list(b.alertas)),
            "versao_dados": (a.snapshot.versao_dados, b.snapshot.versao_dados),
            "origem": (a.origem.value, b.origem.value),
        }
        alteracoes = tuple(Alteracao(c, "alterado", x, y) for c, (x, y) in campos.items() if x != y)
        linhas = difflib.unified_diff(
            a.texto_markdown.splitlines(),
            b.texto_markdown.splitlines(),
            fromfile=f"v{de}",
            tofile=f"v{para}",
            lineterm="",
        )
        unificado = "".join(f"{linha}\n" for linha in linhas)
        return DiffRelatorio(de, para, alteracoes, unificado)

    def exportar(self, ator: Ator, relatorio_id: UUID, formato: str) -> str:
        """Markdown da versão aprovada (congelada). PDF fica fora do MVP (422)."""
        _exigir(ator, Permissao.RELATORIO_GERAR)
        if formato != "md":
            raise DadosInvalidos(MSG_SO_MARKDOWN, erros=[{"campo": "formato", "mensagem": MSG_SO_MARKDOWN}])
        detalhe = self.obter(ator, relatorio_id)
        if detalhe.registro.situacao is not R.APROVADO:
            raise Conflito(MSG_EXPORTAR_NAO_APROVADO, situacao_atual=detalhe.registro.situacao.value)
        return detalhe.versao.texto_markdown

    # ------------------------------------------------------------------ escrita
    def gerar(self, ator: Ator, filtros: FiltrosRelatorio, chave_idempotencia: str) -> ResultadoGeracao:
        """Gera a minuta sob demanda (``aguardando_revisao``), idempotente por chave.

        Ordem: reserva a chave (repetição → devolve o relatório já gerado, sem chamar a IA) →
        snapshot → minuta (fora de transação, pode demorar) → grava relatório, versão 1 e
        auditoria numa transação. Se a geração falhar, a reserva é desfeita.
        """
        usuario_id = _exigir(ator, Permissao.RELATORIO_GERAR)
        fonte, redator = self._portas()
        chave = ChaveRelatorio(usuario_id, chave_idempotencia, hash_filtros(filtros))
        with self._fabrica() as uow:
            usada = uow.relatorios.reservar_chave(chave, self._agora())
            uow.commit()
        if usada is not None:
            return ResultadoGeracao(self._repeticao(usada, chave, ator), repetido=True)
        try:
            snapshot = fonte.obter(filtros)
            minuta = redator.gerar(snapshot, filtros)
            relatorio_id = self._gravar_geracao(ator, usuario_id, filtros, snapshot, minuta, chave)
        except BaseException:
            with self._fabrica() as uow:
                uow.relatorios.liberar_chave(chave)
                uow.commit()
            raise
        return ResultadoGeracao(self.obter(ator, relatorio_id), repetido=False)

    def editar(self, ator: Ator, relatorio_id: UUID, versao_base: int, texto: str) -> RelatorioDetalhe:
        """Nova versão humana (o validador roda de novo); ``em_correcao`` volta a ``aguardando_revisao``."""
        editor = _exigir(ator, Permissao.RELATORIO_GERAR)
        _, redator = self._portas(exige_fonte=False)
        with self._fabrica() as uow:
            registro = uow.relatorios.travar(relatorio_id)
            if registro.situacao not in EDITAVEIS:
                raise TransicaoInvalida(
                    "Este relatório não pode mais ser editado nesta situação.",
                    situacao_atual=registro.situacao.value,
                )
            atual = self._versao_atual(uow, registro)
            if versao_base != atual.versao:
                raise VersaoDesatualizada(MSG_VERSAO_CONCORRENTE, versao_atual=atual.versao)
            alertas = redator.validar(texto, atual.snapshot, registro.filtros)
            nova = VersaoRelatorio(
                relatorio_id=relatorio_id,
                versao=atual.versao + 1,
                origem=OrigemVersao.EDICAO_HUMANA,
                editado_por=editor,
                texto_markdown=texto,
                snapshot=atual.snapshot,
                indicadores_usados=atual.indicadores_usados,
                alertas=tuple(alertas),
                modelo=None,
                prompt_versao=None,
                criada_em=self._agora(),
            )
            self._nova_versao(uow, registro, nova, ator, "relatorio.versao_editada")
            uow.commit()
        return self.obter(ator, relatorio_id)

    def decidir(
        self, ator: Ator, relatorio_id: UUID, decisao: Decisao, versao: int, justificativa: str | None
    ) -> RelatorioDetalhe:
        """Aprovar (congela), reprovar (impede exportar; regerar) ou pedir correção.

        Ordem: permissão → situação ``aguardando_revisao`` → versão informada = atual →
        segregação de funções (só aprovar: quem editou a versão atual recebe 403, RN10) →
        justificativa (reprovar/corrigir) → bloqueio do validador (só aprovar).
        """
        revisor = _exigir(ator, Permissao.RELATORIO_APROVAR)
        motivo = _limpar(justificativa)
        with self._fabrica() as uow:
            registro = uow.relatorios.travar(relatorio_id)
            destino = _DESTINO_DA_DECISAO[decisao]
            transicao = transicao_relatorio(registro.situacao, destino)
            if transicao is None:
                raise TransicaoInvalida(
                    f'O relatório está em "{registro.situacao.value}" e não pode ir para "{destino.value}".',
                    situacao_atual=registro.situacao.value,
                )
            atual = self._versao_atual(uow, registro)
            if versao != atual.versao:
                raise VersaoDesatualizada(MSG_VERSAO_CONCORRENTE, versao_atual=atual.versao)
            if decisao is Decisao.APROVAR and atual.editado_por == revisor:
                raise SegregacaoDeFuncoes(MSG_ULTIMO_EDITOR)
            if transicao.exige_motivo and motivo is None:
                raise DadosInvalidos(
                    MSG_JUSTIFICATIVA, erros=[{"campo": "justificativa", "mensagem": MSG_JUSTIFICATIVA}]
                )
            if decisao is Decisao.APROVAR and bloqueia_aprovacao(atual.alertas):
                raise TransicaoInvalida(MSG_BLOQUEADA, situacao_atual=registro.situacao.value)
            agora = self._agora()
            uow.relatorios.registrar_decisao(
                DecisaoRelatorio(relatorio_id, atual.versao, decisao, revisor, motivo, agora)
            )
            self._transicionar(uow, registro, destino, atual.versao, ator, motivo, "relatorio.decisao")
            uow.commit()
        return self.obter(ator, relatorio_id)

    def regerar(self, ator: Ator, relatorio_id: UUID) -> RelatorioDetalhe:
        """Nova versão da IA com o mesmo snapshot, depois de reprovar ou pedir correção.

        A IA recebe só o snapshot e os filtros (RF08): a justificativa do gestor não vai ao LLM.
        A IA roda fora da transação; se o relatório mudou no meio tempo → 409.
        """
        _exigir(ator, Permissao.RELATORIO_GERAR)
        _, redator = self._portas(exige_fonte=False)
        with self._fabrica() as uow:
            registro = self._registro(uow, relatorio_id)
            if registro.situacao not in REGERAVEIS:
                raise TransicaoInvalida(
                    "Só é possível regerar depois de reprovar ou pedir correção.",
                    situacao_atual=registro.situacao.value,
                )
            atual = self._versao_atual(uow, registro)
        minuta = redator.gerar(atual.snapshot, registro.filtros)
        with self._fabrica() as uow:
            travado = uow.relatorios.travar(relatorio_id)
            if (travado.situacao, travado.versao_atual) != (registro.situacao, registro.versao_atual):
                raise VersaoDesatualizada(MSG_VERSAO_CONCORRENTE, versao_atual=travado.versao_atual)
            nova = self._versao_ia(relatorio_id, atual.versao + 1, atual.snapshot, minuta)
            self._nova_versao(uow, travado, nova, ator, "relatorio.regerado")
            uow.commit()
        return self.obter(ator, relatorio_id)

    # ------------------------------------------------------------------ apoio
    def _portas(self, *, exige_fonte: bool = True) -> tuple[FonteSnapshot, RedatorMinuta]:
        if self._redator is None or (exige_fonte and self._fonte is None):
            raise ServicoIndisponivel(MSG_GERACAO_INDISPONIVEL)
        return self._fonte, self._redator  # type: ignore[return-value]

    def _agora(self) -> datetime:
        agora = self._relogio()
        if agora.tzinfo is None:
            raise ValueError("o relógio precisa devolver data com fuso")
        return agora

    def _repeticao(self, usada: Any, chave: ChaveRelatorio, ator: Ator) -> RelatorioDetalhe:
        if usada.corpo_hash != chave.corpo_hash:
            raise Conflito(MSG_CHAVE_REUSADA)
        if usada.relatorio_id is None:
            raise EmAndamento(MSG_EM_ANDAMENTO, retry_after=RETRY_EM_ANDAMENTO_SEGUNDOS)
        with self._fabrica() as uow:
            return self._detalhe(uow, self._registro(uow, usada.relatorio_id), ator)

    def _gravar_geracao(
        self,
        ator: Ator,
        usuario_id: UUID,
        filtros: FiltrosRelatorio,
        snapshot: Snapshot,
        minuta: MinutaGerada,
        chave: ChaveRelatorio,
    ) -> UUID:
        relatorio_id = uuid4()
        agora = self._agora()
        with self._fabrica() as uow:
            uow.relatorios.inserir(
                RelatorioRegistro(relatorio_id, R.AGUARDANDO_REVISAO, filtros, 1, usuario_id, agora)
            )
            uow.relatorios.inserir_versao(self._versao_ia(relatorio_id, 1, snapshot, minuta))
            uow.relatorios.vincular_chave(chave, relatorio_id)
            self._auditar(
                uow,
                relatorio_id,
                ator,
                "relatorio.gerado",
                {"para": R.AGUARDANDO_REVISAO.value, "versao": 1, "versao_dados": snapshot.versao_dados},
            )
            uow.commit()
        return relatorio_id

    def _versao_ia(
        self, relatorio_id: UUID, numero: int, snapshot: Snapshot, minuta: MinutaGerada
    ) -> VersaoRelatorio:
        return VersaoRelatorio(
            relatorio_id=relatorio_id,
            versao=numero,
            origem=OrigemVersao.IA,
            editado_por=None,
            texto_markdown=minuta.texto_markdown,
            snapshot=snapshot,
            indicadores_usados=tuple(minuta.indicadores_usados),
            alertas=tuple(minuta.alertas),
            modelo=minuta.modelo,
            prompt_versao=minuta.prompt_versao,
            criada_em=self._agora(),
        )

    def _nova_versao(
        self,
        uow: UnidadeDeTrabalhoRelatorios,
        registro: RelatorioRegistro,
        versao: VersaoRelatorio,
        ator: Ator,
        tipo_evento: str,
    ) -> None:
        """Grava a versão N+1 e leva o relatório a ``aguardando_revisao`` (edição ou regeração)."""
        uow.relatorios.inserir_versao(versao)
        self._transicionar(uow, registro, R.AGUARDANDO_REVISAO, versao.versao, ator, None, tipo_evento)

    def _transicionar(
        self,
        uow: UnidadeDeTrabalhoRelatorios,
        registro: RelatorioRegistro,
        para: SituacaoRelatorio,
        versao_atual: int,
        ator: Ator,
        motivo: str | None,
        tipo_evento: str,
    ) -> None:
        """Único ponto que muda a situação do relatório: tabela de transições + permissão + auditoria."""
        transicao = transicao_relatorio(registro.situacao, para)
        if transicao is None:
            raise TransicaoInvalida(
                f'O relatório está em "{registro.situacao.value}" e não pode ir para "{para.value}".',
                situacao_atual=registro.situacao.value,
            )
        if not any(isinstance(p, Permissao) and p in ator.permissoes for p in transicao.autorizados):
            raise PermissaoNegada(MSG_SEM_PERMISSAO)
        uow.relatorios.atualizar(registro.id, para, versao_atual, registro.versao_linha)
        self._auditar(
            uow,
            registro.id,
            ator,
            tipo_evento,
            {"de": registro.situacao.value, "para": para.value, "versao": versao_atual, "motivo": motivo},
        )

    def _auditar(
        self,
        uow: UnidadeDeTrabalhoRelatorios,
        relatorio_id: UUID,
        ator: Ator,
        tipo: str,
        dados: Mapping[str, str | int | None],
    ) -> None:
        uow.auditoria.anexar(
            novo_evento(
                uow.auditoria.ultimo(),
                tipo=tipo,
                entidade=ENTIDADE,
                entidade_id=str(relatorio_id),
                ator_id=str(ator.id) if ator.id else None,
                ator_papel=ator.papel,
                dados=dados,
                correlation_id=correlation_id_atual.get(),
                ocorrido_em=self._agora().isoformat(),
            )
        )
        log.info("relatorio_evento", extra={"dados": {"tipo": tipo, "relatorio_id": str(relatorio_id)}})

    @staticmethod
    def _registro(uow: UnidadeDeTrabalhoRelatorios, relatorio_id: UUID) -> RelatorioRegistro:
        registro = uow.relatorios.obter(relatorio_id)
        if registro is None:
            raise NaoEncontrado(MSG_NAO_ENCONTRADO)
        return registro

    @staticmethod
    def _versao_atual(uow: UnidadeDeTrabalhoRelatorios, registro: RelatorioRegistro) -> VersaoRelatorio:
        versoes = uow.relatorios.versoes(registro.id)
        atual = next((v for v in versoes if v.versao == registro.versao_atual), None)
        if atual is None:  # pragma: no cover - o banco não deixa o relatório sem a versão atual
            raise NaoEncontrado(MSG_VERSAO_NAO_ENCONTRADA)
        return atual

    def _detalhe(
        self, uow: UnidadeDeTrabalhoRelatorios, registro: RelatorioRegistro, ator: Ator
    ) -> RelatorioDetalhe:
        atual = self._versao_atual(uow, registro)
        decisoes = uow.relatorios.decisoes(registro.id)
        revisao = None
        if decisoes:
            ultima = decisoes[-1]
            nome = uow.relatorios.nomes([ultima.revisor_id]).get(ultima.revisor_id, str(ultima.revisor_id))
            revisao = RevisaoRelatorio(
                ultima.decisao, nome, ultima.decidida_em, ultima.justificativa, ultima.versao
            )
        pode, motivo = _pode_aprovar(ator, registro.situacao, atual)
        return RelatorioDetalhe(registro, atual, revisao, pode, motivo)

    @staticmethod
    def _resumo(
        versao: VersaoRelatorio,
        registro: RelatorioRegistro,
        decididas: Mapping[int, Decisao],
        nomes: Mapping[UUID, str],
    ) -> VersaoResumoRelatorio:
        if versao.versao in decididas:
            situacao = _DESTINO_DA_DECISAO[decididas[versao.versao]].value
        elif versao.versao == registro.versao_atual:
            situacao = registro.situacao.value
        else:
            situacao = "substituida"
        editor = nomes.get(versao.editado_por) if versao.editado_por else None
        if versao.editado_por and editor is None:
            editor = str(versao.editado_por)
        return VersaoResumoRelatorio(versao.versao, versao.criada_em, versao.origem, editor, situacao)
