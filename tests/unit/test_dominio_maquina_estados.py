"""Máquina de estados: transições válidas/inválidas, ator, automáticas, atomicidade e concorrência.

Sem banco e sem rede: usa o armazenamento em memória. Dados fictícios.
"""

from __future__ import annotations

import itertools
import json
from dataclasses import asdict
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from seplag_ia.core.erros import (
    Conflito,
    ErroDominio,
    NaoEncontrado,
    PermissaoNegada,
    TransicaoInvalida,
)
from seplag_ia.dominio.auditoria import novo_evento, verificar_cadeia
from seplag_ia.dominio.estados import (
    TRANSICOES_SOLICITACAO,
    SituacaoSolicitacao,
    TipoAtor,
    Transicao,
    transicao_automatica,
)
from seplag_ia.dominio.maquina_estados import Ator, MaquinaEstados, ator_autorizado
from seplag_ia.dominio.permissoes import Permissao
from seplag_ia.dominio.repositorios import (
    ArmazenamentoEmMemoria,
    Solicitacao,
    UnidadeDeTrabalho,
    UnidadeDeTrabalhoEmMemoria,
)

S = SituacaoSolicitacao
DONO = UUID("00000000-0000-4000-8000-000000000001")
REVISOR = UUID("00000000-0000-4000-8000-000000000002")
TODAS_PERMISSOES = frozenset(Permissao)
INSTANTE = datetime(2026, 12, 12, 15, 0, tzinfo=UTC)


class PublicadorFalso:
    """Registra as publicações; pode falhar de propósito."""

    def __init__(self, falhar: bool = False) -> None:
        self.chamadas: list[UUID] = []
        self.falhar = falhar

    def __call__(self, solicitacao: Solicitacao, uow: UnidadeDeTrabalho, correlation_id: str | None) -> None:
        assert solicitacao.situacao is S.APROVADA
        if self.falhar:
            raise RuntimeError("falha simulada ao publicar")
        self.chamadas.append(solicitacao.id)


def montar(
    situacao: SituacaoSolicitacao, publicar: PublicadorFalso | None = None
) -> tuple[ArmazenamentoEmMemoria, MaquinaEstados, UUID, PublicadorFalso]:
    arm = ArmazenamentoEmMemoria()
    sid = uuid4()
    arm.adicionar_solicitacao(Solicitacao(sid, DONO, situacao))
    pub = publicar or PublicadorFalso()
    maquina = MaquinaEstados(arm.unidade_de_trabalho, pub, relogio=lambda: INSTANTE)
    return arm, maquina, sid, pub


def ator_para(item: TipoAtor | Permissao) -> Ator:
    if item is TipoAtor.SISTEMA:
        return Ator.sistema()
    if item is TipoAtor.SOLICITANTE:
        return Ator.solicitante(DONO)
    assert isinstance(item, Permissao)
    return Ator.equipe(REVISOR, "revisor", frozenset({item}))


def destino_final(t: Transicao[SituacaoSolicitacao]) -> tuple[SituacaoSolicitacao, int]:
    """Situação final depois das automáticas e número de transições gravadas."""
    atual, total = t.para, 1
    while (auto := transicao_automatica(atual)) is not None:
        atual, total = auto.para, total + 1
    return atual, total


VALIDAS = [(t, item) for t in TRANSICOES_SOLICITACAO for item in sorted(t.autorizados, key=str)]
PARES_VALIDOS = {(t.de, t.para) for t in TRANSICOES_SOLICITACAO}
INVALIDAS = [p for p in itertools.product(S, S) if p not in PARES_VALIDOS]


# ------------------------------------------------------------------ válidas


@pytest.mark.parametrize(
    ("transicao", "autorizado"), VALIDAS, ids=[f"{t.de}->{t.para}:{a}" for t, a in VALIDAS]
)
def test_toda_transicao_valida_com_cada_ator_autorizado(
    transicao: Transicao[SituacaoSolicitacao], autorizado: TipoAtor | Permissao
) -> None:
    arm, maquina, sid, pub = montar(transicao.de)
    resultado = maquina.transicionar(
        sid, transicao.de, transicao.para, ator_para(autorizado), "justificativa de teste", "corr-1"
    )

    final, total = destino_final(transicao)
    assert resultado.solicitacao.situacao is final
    assert arm.solicitacoes[sid].situacao is final
    assert arm.solicitacoes[sid].versao == 1 + total
    primeira = resultado.registros[0]
    assert (primeira.de, primeira.para) == (transicao.de, transicao.para)
    assert len(arm.historico) == len(arm.eventos) == total
    assert verificar_cadeia(arm.eventos).integra
    assert pub.chamadas == ([sid] if final is S.RESPONDIDA else [])
    for registro, evento in zip(arm.historico, arm.eventos, strict=True):
        assert evento.entidade_id == str(sid)
        assert (evento.dados["de"], evento.dados["para"]) == (registro.de.value, registro.para.value)
        assert evento.correlation_id == registro.correlation_id == "corr-1"


def test_quantidade_de_casos_validos_e_invalidos() -> None:
    assert len(PARES_VALIDOS) == 18
    assert len(INVALIDAS) == len(S) ** 2 - 18 == 103


# ------------------------------------------------------------------ inválidas


@pytest.mark.parametrize(("de", "para"), INVALIDAS, ids=[f"{d}->{p}" for d, p in INVALIDAS])
def test_transicao_fora_da_tabela_e_409_e_nada_e_gravado(
    de: SituacaoSolicitacao, para: SituacaoSolicitacao
) -> None:
    arm, maquina, sid, _ = montar(de)
    super_ator = Ator.equipe(REVISOR, "admin", TODAS_PERMISSOES)
    with pytest.raises(TransicaoInvalida) as erro:
        maquina.transicionar(sid, de, para, super_ator, "motivo")
    assert erro.value.status == 409
    assert erro.value.extensoes["situacao_atual"] == de.value
    assert arm.solicitacoes[sid].situacao is de and arm.solicitacoes[sid].versao == 1
    assert arm.historico == [] and arm.eventos == []


def test_de_diferente_da_situacao_atual_e_409_com_situacao_atual() -> None:
    arm, maquina, sid, _ = montar(S.RESPONDIDA)
    with pytest.raises(TransicaoInvalida) as erro:
        maquina.transicionar(
            sid, S.AGUARDANDO_REVISAO, S.EM_CORRECAO, ator_para(Permissao.MINUTA_APROVAR), "x"
        )
    assert erro.value.extensoes == {"situacao_atual": "respondida"}
    assert erro.value.detalhe == 'A solicitação está em "respondida" e não pode ir para "em_correcao".'
    assert arm.historico == [] and arm.eventos == []


def test_solicitacao_inexistente_e_404() -> None:
    _, maquina, _, _ = montar(S.RECEBIDA)
    with pytest.raises(NaoEncontrado):
        maquina.transicionar(uuid4(), S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema())


# ------------------------------------------------------------------ ator


def atores_nao_autorizados(t: Transicao[SituacaoSolicitacao]) -> list[Ator]:
    outros: list[Ator] = [Ator.solicitante(uuid4())]  # nunca é o dono
    if TipoAtor.SISTEMA not in t.autorizados:
        outros.append(Ator.sistema())
    if TipoAtor.SOLICITANTE not in t.autorizados:
        outros.append(Ator.solicitante(DONO))
    outros.append(Ator.equipe(REVISOR, "auditor", TODAS_PERMISSOES - t.autorizados))  # type: ignore[operator]
    return outros


NEGADAS = [(t, a) for t in TRANSICOES_SOLICITACAO for a in atores_nao_autorizados(t)]


@pytest.mark.parametrize(
    ("transicao", "ator"), NEGADAS, ids=[f"{t.de}->{t.para}:{a.papel}" for t, a in NEGADAS]
)
def test_ator_nao_autorizado_e_403_e_nada_e_gravado(
    transicao: Transicao[SituacaoSolicitacao], ator: Ator
) -> None:
    arm, maquina, sid, pub = montar(transicao.de)
    with pytest.raises(PermissaoNegada) as erro:
        maquina.transicionar(sid, transicao.de, transicao.para, ator, "motivo")
    assert erro.value.status == 403
    assert arm.solicitacoes[sid].versao == 1 and arm.historico == [] and arm.eventos == []
    assert pub.chamadas == []


def test_permissao_negada_informa_a_permissao_exigida() -> None:
    _, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    atendente = Ator.equipe(REVISOR, "atendente", frozenset({Permissao.MINUTA_EDITAR}))
    with pytest.raises(PermissaoNegada) as erro:
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, atendente)
    assert erro.value.extensoes == {"permissao": "minuta:aprovar"}


def test_equipe_dona_da_solicitacao_pode_cancelar_a_propria() -> None:
    _, maquina, sid, _ = montar(S.RECEBIDA)
    servidor = Ator.equipe(DONO, "atendente", frozenset())
    assert maquina.transicionar(sid, S.RECEBIDA, S.CANCELADA, servidor).solicitacao.situacao is S.CANCELADA


def test_ator_valida_id() -> None:
    with pytest.raises(ValueError, match="sistema"):
        Ator(TipoAtor.SISTEMA, uuid4())
    with pytest.raises(ValueError, match="sistema"):
        Ator(TipoAtor.SOLICITANTE)
    assert Ator.solicitante(DONO).papel == "solicitante"


def test_ator_autorizado_sem_itens_nega() -> None:
    vazia = Transicao(S.RECEBIDA, S.CANCELADA, frozenset())
    assert not ator_autorizado(vazia, Ator.sistema(), DONO)


# ------------------------------------------------------------------ motivo


@pytest.mark.parametrize("motivo", [None, "", "   "])
@pytest.mark.parametrize("para", [S.REPROVADA, S.EM_CORRECAO])
def test_reprovar_e_pedir_correcao_exigem_justificativa(
    motivo: str | None, para: SituacaoSolicitacao
) -> None:
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    with pytest.raises(ErroDominio) as erro:
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, para, ator_para(Permissao.MINUTA_APROVAR), motivo)
    assert type(erro.value) is ErroDominio and erro.value.status == 400
    assert arm.historico == [] and arm.eventos == []


# ------------------------------------------------------------------ automáticas


def test_reprovar_grava_reprovada_e_em_correcao_na_mesma_transacao() -> None:
    arm, maquina, sid, pub = montar(S.AGUARDANDO_REVISAO)
    resultado = maquina.transicionar(
        sid, S.AGUARDANDO_REVISAO, S.REPROVADA, ator_para(Permissao.MINUTA_APROVAR), "Falta citar a fonte."
    )
    assert resultado.solicitacao.situacao is S.EM_CORRECAO
    assert [(r.de, r.para, r.automatica, r.ator_papel) for r in arm.historico] == [
        (S.AGUARDANDO_REVISAO, S.REPROVADA, False, "revisor"),
        (S.REPROVADA, S.EM_CORRECAO, True, "sistema"),
    ]
    assert arm.historico[0].motivo == "Falta citar a fonte."
    assert arm.historico[1].ator_id is None and arm.eventos[1].ator_id is None
    assert pub.chamadas == []


def test_aprovar_publica_e_vai_para_respondida_numa_transacao() -> None:
    arm, maquina, sid, pub = montar(S.AGUARDANDO_REVISAO)
    resultado = maquina.transicionar(
        sid, S.AGUARDANDO_REVISAO, S.APROVADA, ator_para(Permissao.MINUTA_APROVAR)
    )
    assert resultado.solicitacao.situacao is S.RESPONDIDA
    assert [r.para for r in resultado.registros] == [S.APROVADA, S.RESPONDIDA]
    assert pub.chamadas == [sid]
    assert [e.dados["automatica"] for e in arm.eventos] == [False, True]


def test_falha_ao_publicar_desfaz_a_aprovacao() -> None:
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO, PublicadorFalso(falhar=True))
    with pytest.raises(RuntimeError, match="publicar"):
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, ator_para(Permissao.MINUTA_APROVAR))
    assert arm.solicitacoes[sid].situacao is S.AGUARDANDO_REVISAO
    assert arm.solicitacoes[sid].versao == 1 and arm.historico == [] and arm.eventos == []


def test_sistema_retoma_aprovada_parada_publicando() -> None:
    """Defesa do job retomar_processamento (§10): aprovada parada vira respondida."""
    _, maquina, sid, pub = montar(S.APROVADA)
    resultado = maquina.transicionar(sid, S.APROVADA, S.RESPONDIDA, Ator.sistema())
    assert resultado.solicitacao.situacao is S.RESPONDIDA and pub.chamadas == [sid]


# ------------------------------------------------------------------ atomicidade


class _UnidadeComFalha(UnidadeDeTrabalhoEmMemoria):
    """Unidade em memória cuja gravação no repositório ``alvo`` falha."""

    alvo = "auditoria"

    def __enter__(self) -> _UnidadeComFalha:
        super().__enter__()

        def falhar(*_: object) -> None:
            raise OSError("disco cheio (simulado)")

        if self.alvo == "auditoria":
            self.auditoria.anexar = falhar  # type: ignore[method-assign]
        else:
            self.historico.registrar = falhar  # type: ignore[method-assign]
        return self


@pytest.mark.parametrize("alvo", ["historico", "auditoria"])
@pytest.mark.parametrize(
    ("de", "para", "ator"),
    [
        (S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema()),
        (
            S.AGUARDANDO_REVISAO,
            S.APROVADA,
            Ator.equipe(REVISOR, "revisor", frozenset({Permissao.MINUTA_APROVAR})),
        ),
    ],
)
def test_falha_ao_gravar_historico_ou_auditoria_nao_grava_nada(
    alvo: str, de: SituacaoSolicitacao, para: SituacaoSolicitacao, ator: Ator
) -> None:
    arm, _, sid, pub = montar(de)

    def fabrica() -> UnidadeDeTrabalho:
        uow = _UnidadeComFalha(arm)
        uow.alvo = alvo
        return uow

    maquina = MaquinaEstados(fabrica, pub, relogio=lambda: INSTANTE)
    with pytest.raises(OSError, match="disco cheio"):
        maquina.transicionar(sid, de, para, ator)
    assert arm.solicitacoes[sid].situacao is de and arm.solicitacoes[sid].versao == 1
    assert arm.historico == [] and arm.eventos == []


def test_unidade_sem_commit_nao_grava_nada() -> None:
    arm, _, sid, _ = montar(S.RECEBIDA)
    with arm.unidade_de_trabalho() as uow:
        uow.solicitacoes.atualizar_situacao(sid, S.EM_PROCESSAMENTO, 1)
    assert arm.solicitacoes[sid].situacao is S.RECEBIDA


def test_commit_depois_de_encerrada_e_erro() -> None:
    arm, _, _, _ = montar(S.RECEBIDA)
    uow = arm.unidade_de_trabalho()
    with uow:
        uow.commit()
    with pytest.raises(RuntimeError, match="encerrada"):
        uow.commit()


# ------------------------------------------------------------------ concorrência


def test_versao_esperada_desatualizada_e_transicao_invalida() -> None:
    arm, maquina, sid, _ = montar(S.RECEBIDA)
    with pytest.raises(TransicaoInvalida) as erro:
        maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema(), versao_esperada=7)
    assert erro.value.status == 409 and erro.value.extensoes["situacao_atual"] == "recebida"
    assert arm.historico == []
    resultado = maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema(), versao_esperada=1)
    assert resultado.solicitacao.versao == 2


def test_duas_unidades_concorrentes_so_a_primeira_vence() -> None:
    """Simula duas requisições que leram a versão 1 ao mesmo tempo."""
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    lenta = arm.unidade_de_trabalho()
    with lenta:
        lenta.solicitacoes.atualizar_situacao(sid, S.EM_CORRECAO, 1)
        # outra requisição conclui primeiro
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, ator_para(Permissao.MINUTA_APROVAR))
        with pytest.raises(TransicaoInvalida):
            lenta.commit()
    assert arm.solicitacoes[sid].situacao is S.RESPONDIDA
    assert verificar_cadeia(arm.eventos).integra


def test_cadeia_de_auditoria_nao_bifurca_com_unidades_concorrentes() -> None:
    arm = ArmazenamentoEmMemoria()
    a, b = uuid4(), uuid4()
    arm.adicionar_solicitacao(Solicitacao(a, DONO, S.RECEBIDA))
    arm.adicionar_solicitacao(Solicitacao(b, DONO, S.RECEBIDA))
    maquina = MaquinaEstados(arm.unidade_de_trabalho, PublicadorFalso(), relogio=lambda: INSTANTE)
    lenta = arm.unidade_de_trabalho()
    with lenta:
        lenta.auditoria.anexar(
            novo_evento(
                lenta.auditoria.ultimo(),
                tipo="teste",
                entidade="solicitacao",
                entidade_id=str(b),
                ator_id=None,
                ator_papel="sistema",
                dados={},
                correlation_id=None,
                ocorrido_em=INSTANTE.isoformat(),
            )
        )
        maquina.transicionar(a, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema())
        with pytest.raises(Conflito, match="cadeia"):
            lenta.commit()
    assert len(arm.eventos) == 1 and verificar_cadeia(arm.eventos).integra


def test_repositorio_recusa_evento_que_nao_continua_a_cadeia() -> None:
    arm, maquina, sid, _ = montar(S.RECEBIDA)
    maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema())
    with arm.unidade_de_trabalho() as uow, pytest.raises(Conflito):
        uow.auditoria.anexar(arm.eventos[0])  # repetir o elo 1


def test_repositorio_atualizar_inexistente_e_404() -> None:
    arm, _, _, _ = montar(S.RECEBIDA)
    with arm.unidade_de_trabalho() as uow, pytest.raises(NaoEncontrado):
        uow.solicitacoes.atualizar_situacao(uuid4(), S.CANCELADA, 1)


# ------------------------------------------------------------------ fluxo e PII


def test_fluxo_completo_e_historico_listado_em_ordem() -> None:
    arm, maquina, sid, _ = montar(S.RECEBIDA)
    revisor = ator_para(Permissao.MINUTA_APROVAR)
    editor = ator_para(Permissao.MINUTA_EDITAR)
    passos = [
        (S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema()),
        (S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, Ator.sistema()),
        (S.AGUARDANDO_REVISAO, S.REPROVADA, revisor),
        (S.EM_CORRECAO, S.AGUARDANDO_REVISAO, editor),
        (S.AGUARDANDO_REVISAO, S.APROVADA, revisor),
    ]
    for de, para, ator in passos:
        maquina.transicionar(sid, de, para, ator, "motivo do passo")
    with arm.unidade_de_trabalho() as uow:
        linha = [(r.de, r.para) for r in uow.historico.listar(sid)]
    assert linha[-1] == (S.APROVADA, S.RESPONDIDA)
    assert len(linha) == 7 and arm.solicitacoes[sid].versao == 8
    assert [e.sequencia for e in arm.eventos] == list(range(1, 8))
    assert verificar_cadeia(arm.eventos).integra


def test_motivo_com_pii_e_mascarado_no_historico_na_auditoria_e_no_log(
    caplog: pytest.LogCaptureFixture,
) -> None:
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    # CPF, e-mail e telefone FICTÍCIOS
    motivo = "Contato 123.456.789-09, fulano@exemplo.com, (65) 99999-1234"
    with caplog.at_level("INFO", logger="seplag_ia.dominio"):
        maquina.transicionar(
            sid, S.AGUARDANDO_REVISAO, S.REPROVADA, ator_para(Permissao.MINUTA_APROVAR), motivo
        )
    texto = json.dumps([asdict(e) for e in arm.eventos], default=str) + repr(arm.historico) + caplog.text
    for pii in ("123.456.789-09", "fulano@exemplo.com", "99999-1234"):
        assert pii not in texto
    assert arm.historico[0].motivo == "Contato [CPF], [EMAIL], [TELEFONE]"
    assert set(arm.eventos[0].dados) == {"de", "para", "automatica", "motivo"}


def test_tipo_do_evento_e_horario_vem_do_relogio() -> None:
    arm, maquina, sid, _ = montar(S.RECEBIDA)
    maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema())
    assert arm.eventos[0].tipo == "solicitacao.transicao"
    assert arm.eventos[0].ocorrido_em == "2026-12-12T15:00:00+00:00"
    assert arm.historico[0].ocorrido_em == INSTANTE


# ------------------------------------------------------------------ regressões da revisão de QA


def test_concorrencia_da_solicitacao_traz_situacao_atual_e_cadeia_continua_conflito() -> None:
    """Versão de recurso → TransicaoInvalida (contrato); cadeia de auditoria → Conflito."""
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    lenta = arm.unidade_de_trabalho()
    with lenta:
        lenta.solicitacoes.atualizar_situacao(sid, S.EM_CORRECAO, 1)
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, ator_para(Permissao.MINUTA_APROVAR))
        with pytest.raises(TransicaoInvalida) as erro:
            lenta.commit()
    assert erro.value.status == 409 and erro.value.extensoes["situacao_atual"] == "respondida"
    with arm.unidade_de_trabalho() as uow, pytest.raises(TransicaoInvalida) as erro_repo:
        uow.solicitacoes.atualizar_situacao(sid, S.CANCELADA, 1)  # versão velha
    assert erro_repo.value.extensoes["situacao_atual"] == "respondida"
    assert not isinstance(erro_repo.value, Conflito)


def test_ordem_das_validacoes_inexistente_versao_estado_permissao_motivo() -> None:
    """404 antes de tudo; depois versão; depois estado; depois permissão; por fim motivo."""
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    sem_permissao = Ator.solicitante(uuid4())
    with pytest.raises(NaoEncontrado):
        maquina.transicionar(uuid4(), S.RECEBIDA, S.CANCELADA, sem_permissao, versao_esperada=9)
    # versão errada + estado errado + sem permissão: vence a versão
    with pytest.raises(TransicaoInvalida, match="alterada"):
        maquina.transicionar(sid, S.RECEBIDA, S.CANCELADA, sem_permissao, versao_esperada=9)
    # estado errado + sem permissão + sem motivo: vence o estado (409, não 403)
    with pytest.raises(TransicaoInvalida):
        maquina.transicionar(sid, S.RECEBIDA, S.REPROVADA, sem_permissao)
    # permissão negada + sem motivo: vence a permissão (403, não 400)
    with pytest.raises(PermissaoNegada):
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.REPROVADA, sem_permissao)
    assert arm.historico == [] and arm.eventos == []


def test_sistema_nunca_aprova_reprova_nem_pede_correcao() -> None:
    """Aprovação humana imposta pelo código (CLAUDE.md §2.5), mesmo com versão e motivo corretos."""
    for para in (S.APROVADA, S.REPROVADA, S.EM_CORRECAO):
        arm, maquina, sid, pub = montar(S.AGUARDANDO_REVISAO)
        with pytest.raises(PermissaoNegada):
            maquina.transicionar(sid, S.AGUARDANDO_REVISAO, para, Ator.sistema(), "motivo", versao_esperada=1)
        assert arm.solicitacoes[sid].situacao is S.AGUARDANDO_REVISAO and pub.chamadas == []
    # nem usando o atalho da retomada: aprovada -> respondida é só do sistema, mas exige estado aprovada
    _, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    with pytest.raises(TransicaoInvalida):
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.RESPONDIDA, Ator.sistema())


def test_transicoes_automaticas_encadeadas_sao_do_sistema_sem_motivo_e_na_ordem() -> None:
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    revisor = ator_para(Permissao.MINUTA_APROVAR)
    resultado = maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, revisor, "ok", "c-9")
    manual, auto = resultado.registros
    assert (manual.automatica, manual.ator_papel) == (False, "revisor")
    assert (auto.automatica, auto.ator_papel, auto.ator_id, auto.motivo) == (True, "sistema", None, None)
    assert (auto.de, auto.para) == (S.APROVADA, S.RESPONDIDA)
    assert [e.sequencia for e in arm.eventos] == [1, 2]
    assert arm.eventos[1].hash_anterior == arm.eventos[0].hash
    assert arm.eventos[1].dados["automatica"] is True and arm.eventos[1].correlation_id == "c-9"
    assert verificar_cadeia(arm.eventos).integra


def test_evento_e_log_nao_trazem_pii_alem_do_necessario(caplog: pytest.LogCaptureFixture) -> None:
    arm, maquina, sid, _ = montar(S.RECEBIDA)
    with caplog.at_level("INFO", logger="seplag_ia.dominio"):
        maquina.transicionar(sid, S.RECEBIDA, S.CANCELADA, Ator.solicitante(DONO), "Tel (65) 98888-7777")
    assert "98888-7777" not in caplog.text + repr(arm.eventos) + repr(arm.historico)
    registro = next(r for r in caplog.records if r.getMessage() == "transicao")
    assert set(registro.dados) == {"solicitacao_id", "de", "para", "automatica", "ator_papel"}  # type: ignore[attr-defined]
