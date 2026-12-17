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
    SegregacaoDeFuncoes,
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
from seplag_ia.dominio.maquina_estados import NAO_INFORMADO, Ator, MaquinaEstados, ator_autorizado
from seplag_ia.dominio.permissoes import PAPEIS_DE_ATOR, Papel, Permissao
from seplag_ia.dominio.repositorios import (
    ArmazenamentoEmMemoria,
    Solicitacao,
    UnidadeDeTrabalho,
    UnidadeDeTrabalhoEmMemoria,
)

S = SituacaoSolicitacao
DONO = UUID("00000000-0000-4000-8000-000000000001")
REVISOR = UUID("00000000-0000-4000-8000-000000000002")
EDITOR = UUID("00000000-0000-4000-8000-000000000003")  # último editor da minuta (≠ REVISOR)
CORR = "0b8f3c2e-5d1a-4c6b-9e7f-112233445566"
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


def ator_que_alcanca(para: SituacaoSolicitacao) -> Ator:
    """Um ator que passa na checagem de permissão pelo destino (para chegar ao 409)."""
    autorizados = {a for t in TRANSICOES_SOLICITACAO if t.para is para for a in t.autorizados}
    if TipoAtor.SISTEMA in autorizados:
        return Ator.sistema()
    if TipoAtor.SOLICITANTE in autorizados:
        return Ator.solicitante(DONO)
    return Ator.equipe(REVISOR, "admin", TODAS_PERMISSOES)


def destino_final(t: Transicao[SituacaoSolicitacao]) -> tuple[SituacaoSolicitacao, int]:
    """Situação final depois das automáticas e número de transições gravadas."""
    atual, total = t.para, 1
    while (auto := transicao_automatica(atual)) is not None:
        atual, total = auto.para, total + 1
    return atual, total


VALIDAS = [(t, item) for t in TRANSICOES_SOLICITACAO for item in sorted(t.autorizados, key=str)]
PARES_VALIDOS = {(t.de, t.para) for t in TRANSICOES_SOLICITACAO}
INVALIDAS = [p for p in itertools.product(S, S) if p not in PARES_VALIDOS]
# Nenhuma transição chega em ``recebida``: esses pares param no 403 (permissão pelo destino).
INVALIDAS_409 = [(d, p) for d, p in INVALIDAS if p is not S.RECEBIDA]


# ------------------------------------------------------------------ válidas


@pytest.mark.parametrize(
    ("transicao", "autorizado"), VALIDAS, ids=[f"{t.de}->{t.para}:{a}" for t, a in VALIDAS]
)
def test_toda_transicao_valida_com_cada_ator_autorizado(
    transicao: Transicao[SituacaoSolicitacao], autorizado: TipoAtor | Permissao
) -> None:
    arm, maquina, sid, pub = montar(transicao.de)
    resultado = maquina.transicionar(
        sid,
        transicao.de,
        transicao.para,
        ator_para(autorizado),
        "justificativa de teste",
        CORR,
        ultimo_editor_id=EDITOR,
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
        assert evento.correlation_id == registro.correlation_id == CORR


def test_quantidade_de_casos_validos_e_invalidos() -> None:
    assert len(PARES_VALIDOS) == 18
    assert len(INVALIDAS) == len(S) ** 2 - 18 == 103


# ------------------------------------------------------------------ inválidas


@pytest.mark.parametrize(("de", "para"), INVALIDAS_409, ids=[f"{d}->{p}" for d, p in INVALIDAS_409])
def test_transicao_fora_da_tabela_e_409_e_nada_e_gravado(
    de: SituacaoSolicitacao, para: SituacaoSolicitacao
) -> None:
    arm, maquina, sid, _ = montar(de)
    with pytest.raises(TransicaoInvalida) as erro:
        maquina.transicionar(sid, de, para, ator_que_alcanca(para), "motivo", ultimo_editor_id=EDITOR)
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
    outros: list[Ator] = []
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
        maquina.transicionar(sid, transicao.de, transicao.para, ator, "motivo", ultimo_editor_id=EDITOR)
    assert erro.value.status == 403
    assert "situacao_atual" not in erro.value.extensoes
    assert arm.solicitacoes[sid].versao == 1 and arm.historico == [] and arm.eventos == []
    assert pub.chamadas == []


def test_permissao_negada_informa_a_permissao_exigida() -> None:
    _, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    atendente = Ator.equipe(REVISOR, "atendente", frozenset({Permissao.MINUTA_EDITAR}))
    with pytest.raises(PermissaoNegada) as erro:
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, atendente, ultimo_editor_id=EDITOR)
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
        sid, S.AGUARDANDO_REVISAO, S.APROVADA, ator_para(Permissao.MINUTA_APROVAR), ultimo_editor_id=EDITOR
    )
    assert resultado.solicitacao.situacao is S.RESPONDIDA
    assert [r.para for r in resultado.registros] == [S.APROVADA, S.RESPONDIDA]
    assert pub.chamadas == [sid]
    assert [e.dados["automatica"] for e in arm.eventos] == [False, True]


def test_falha_ao_publicar_desfaz_a_aprovacao() -> None:
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO, PublicadorFalso(falhar=True))
    with pytest.raises(RuntimeError, match="publicar"):
        maquina.transicionar(
            sid,
            S.AGUARDANDO_REVISAO,
            S.APROVADA,
            ator_para(Permissao.MINUTA_APROVAR),
            ultimo_editor_id=EDITOR,
        )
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
        maquina.transicionar(sid, de, para, ator, ultimo_editor_id=EDITOR)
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


def test_versao_linha_esperada_desatualizada_e_transicao_invalida() -> None:
    arm, maquina, sid, _ = montar(S.RECEBIDA)
    with pytest.raises(TransicaoInvalida) as erro:
        maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema(), versao_linha_esperada=7)
    assert erro.value.status == 409 and erro.value.extensoes["situacao_atual"] == "recebida"
    assert arm.historico == []
    resultado = maquina.transicionar(
        sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema(), versao_linha_esperada=1
    )
    assert resultado.solicitacao.versao == 2


def test_duas_unidades_concorrentes_so_a_primeira_vence() -> None:
    """Simula duas requisições que leram a versão 1 ao mesmo tempo."""
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    lenta = arm.unidade_de_trabalho()
    with lenta:
        lenta.solicitacoes.atualizar_situacao(sid, S.EM_CORRECAO, 1)
        # outra requisição conclui primeiro
        maquina.transicionar(
            sid,
            S.AGUARDANDO_REVISAO,
            S.APROVADA,
            ator_para(Permissao.MINUTA_APROVAR),
            ultimo_editor_id=EDITOR,
        )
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
        maquina.transicionar(sid, de, para, ator, "motivo do passo", ultimo_editor_id=EDITOR)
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
    registros_log = [r for r in caplog.records if r.name.startswith("seplag_ia.dominio")]
    assert len(registros_log) == 2
    pedacos = [json.dumps([asdict(e) for e in arm.eventos], default=str), repr(arm.historico)]
    for r in registros_log:
        dados = r.dados  # type: ignore[attr-defined]
        assert set(dados) == {"solicitacao_id", "de", "para", "automatica", "ator_papel"}
        pedacos += [r.getMessage(), json.dumps(dados, default=str), repr(r.args)]
    texto = "".join(pedacos)
    for pii in ("123.456.789-09", "fulano@exemplo.com", "99999-1234"):
        assert pii not in texto
    assert all("motivo" not in r.dados for r in registros_log)  # type: ignore[attr-defined]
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
        maquina.transicionar(
            sid,
            S.AGUARDANDO_REVISAO,
            S.APROVADA,
            ator_para(Permissao.MINUTA_APROVAR),
            ultimo_editor_id=EDITOR,
        )
        with pytest.raises(TransicaoInvalida) as erro:
            lenta.commit()
    assert erro.value.status == 409 and erro.value.extensoes["situacao_atual"] == "respondida"
    with arm.unidade_de_trabalho() as uow, pytest.raises(TransicaoInvalida) as erro_repo:
        uow.solicitacoes.atualizar_situacao(sid, S.CANCELADA, 1)  # versão velha
    assert erro_repo.value.extensoes["situacao_atual"] == "respondida"
    assert not isinstance(erro_repo.value, Conflito)


def test_ordem_das_validacoes_posse_permissao_versao_segregacao_transicao_motivo() -> None:
    """Contrato (revisao_decidir): posse (404) → permissão (403) → versão (409) → segregação (403)
    → transição (409) → motivo (400). Um 403 nunca revela ``situacao_atual``."""
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    estranho = Ator.solicitante(uuid4())
    sem_permissao = Ator.equipe(REVISOR, "auditor", frozenset({Permissao.FILA_VER}))
    revisor = ator_para(Permissao.MINUTA_APROVAR)
    with pytest.raises(NaoEncontrado):
        maquina.transicionar(uuid4(), S.RECEBIDA, S.CANCELADA, estranho, versao_linha_esperada=9)
    # não dono: 404 mesmo com versão e estado errados; nada sobre a solicitação vaza
    with pytest.raises(NaoEncontrado) as nao_dono:
        maquina.transicionar(sid, S.RECEBIDA, S.CANCELADA, estranho, versao_linha_esperada=9)
    assert nao_dono.value.extensoes == {}
    # sem permissão + versão errada + estado errado: vence a permissão, sem situacao_atual
    with pytest.raises(PermissaoNegada) as negada:
        maquina.transicionar(sid, S.EM_CORRECAO, S.REPROVADA, sem_permissao, versao_linha_esperada=9)
    assert negada.value.extensoes == {"permissao": "minuta:aprovar"}
    # com permissão + versão errada + estado errado: vence a versão
    with pytest.raises(TransicaoInvalida, match="alterada"):
        maquina.transicionar(sid, S.EM_CORRECAO, S.REPROVADA, revisor, versao_linha_esperada=9)
    # último editor aprovando + estado errado: vence a segregação
    with pytest.raises(SegregacaoDeFuncoes):
        maquina.transicionar(sid, S.EM_CORRECAO, S.APROVADA, revisor, ultimo_editor_id=revisor.id)
    # estado errado + sem motivo: vence o estado (409, não 400)
    with pytest.raises(TransicaoInvalida):
        maquina.transicionar(sid, S.EM_CORRECAO, S.REPROVADA, revisor)
    # permissão negada + sem motivo: vence a permissão (403, não 400)
    with pytest.raises(PermissaoNegada):
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.REPROVADA, sem_permissao)
    assert arm.historico == [] and arm.eventos == []


def test_sistema_nunca_aprova_reprova_nem_pede_correcao() -> None:
    """Aprovação humana imposta pelo código (CONTRIBUTING.md, regra 5), mesmo com versão e motivo corretos."""
    for para in (S.APROVADA, S.REPROVADA, S.EM_CORRECAO):
        arm, maquina, sid, pub = montar(S.AGUARDANDO_REVISAO)
        with pytest.raises(PermissaoNegada):
            maquina.transicionar(
                sid,
                S.AGUARDANDO_REVISAO,
                para,
                Ator.sistema(),
                "motivo",
                versao_linha_esperada=1,
                ultimo_editor_id=EDITOR,
            )
        assert arm.solicitacoes[sid].situacao is S.AGUARDANDO_REVISAO and pub.chamadas == []
    # nem usando o atalho da retomada: aprovada -> respondida é só do sistema, mas exige estado aprovada
    _, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    with pytest.raises(TransicaoInvalida):
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.RESPONDIDA, Ator.sistema())


def test_transicoes_automaticas_encadeadas_sao_do_sistema_sem_motivo_e_na_ordem() -> None:
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    revisor = ator_para(Permissao.MINUTA_APROVAR)
    resultado = maquina.transicionar(
        sid, S.AGUARDANDO_REVISAO, S.APROVADA, revisor, "ok", CORR, ultimo_editor_id=EDITOR
    )
    manual, auto = resultado.registros
    assert (manual.automatica, manual.ator_papel) == (False, "revisor")
    assert (auto.automatica, auto.ator_papel, auto.ator_id, auto.motivo) == (True, "sistema", None, None)
    assert (auto.de, auto.para) == (S.APROVADA, S.RESPONDIDA)
    assert [e.sequencia for e in arm.eventos] == [1, 2]
    assert arm.eventos[1].hash_anterior == arm.eventos[0].hash
    assert arm.eventos[1].dados["automatica"] is True and arm.eventos[1].correlation_id == CORR
    assert verificar_cadeia(arm.eventos).integra


def test_evento_e_log_nao_trazem_pii_alem_do_necessario(caplog: pytest.LogCaptureFixture) -> None:
    arm, maquina, sid, _ = montar(S.RECEBIDA)
    with caplog.at_level("INFO", logger="seplag_ia.dominio"):
        maquina.transicionar(sid, S.RECEBIDA, S.CANCELADA, Ator.solicitante(DONO), "Tel (65) 98888-7777")
    assert "98888-7777" not in caplog.text + repr(arm.eventos) + repr(arm.historico)
    registro = next(r for r in caplog.records if r.getMessage() == "transicao")
    assert set(registro.dados) == {"solicitacao_id", "de", "para", "automatica", "ator_papel"}  # type: ignore[attr-defined]


# ------------------------------------------------------------------ revisão do nucleo-revisor


@pytest.mark.parametrize(
    "transicao", TRANSICOES_SOLICITACAO, ids=[f"{t.de}->{t.para}" for t in TRANSICOES_SOLICITACAO]
)
def test_nao_dono_recebe_404_sem_situacao_atual_em_qualquer_transicao(
    transicao: Transicao[SituacaoSolicitacao],
) -> None:
    arm, maquina, sid, _ = montar(transicao.de)
    with pytest.raises(NaoEncontrado) as erro:
        maquina.transicionar(
            sid, transicao.de, transicao.para, Ator.solicitante(uuid4()), "m", ultimo_editor_id=EDITOR
        )
    assert erro.value.status == 404 and erro.value.extensoes == {}
    assert arm.historico == [] and arm.eventos == []


def test_segregacao_ultimo_editor_nao_aprova() -> None:
    arm, maquina, sid, pub = montar(S.AGUARDANDO_REVISAO)
    revisor = ator_para(Permissao.MINUTA_APROVAR)
    with pytest.raises(SegregacaoDeFuncoes) as erro:
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, revisor, ultimo_editor_id=revisor.id)
    assert isinstance(erro.value, PermissaoNegada)
    assert (erro.value.status, erro.value.tipo) == (403, "segregacao-de-funcoes")
    assert "situacao_atual" not in erro.value.extensoes
    assert arm.historico == [] and arm.eventos == [] and pub.chamadas == []
    # outro revisor aprova normalmente
    outro = Ator.equipe(uuid4(), "gestor", frozenset({Permissao.MINUTA_APROVAR}))
    resultado = maquina.transicionar(
        sid, S.AGUARDANDO_REVISAO, S.APROVADA, outro, ultimo_editor_id=revisor.id
    )
    assert resultado.solicitacao.situacao is S.RESPONDIDA


def test_segregacao_vale_so_para_aprovar() -> None:
    _, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    revisor = ator_para(Permissao.MINUTA_APROVAR)
    resultado = maquina.transicionar(
        sid, S.AGUARDANDO_REVISAO, S.REPROVADA, revisor, "faltou fonte", ultimo_editor_id=revisor.id
    )
    assert resultado.solicitacao.situacao is S.EM_CORRECAO


def test_aprovar_sem_ultimo_editor_e_erro_de_programacao() -> None:
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    with pytest.raises(ValueError, match="ultimo_editor_id"):
        maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, ator_para(Permissao.MINUTA_APROVAR))
    assert arm.historico == []


@pytest.mark.parametrize("valor", ["corr-1", "", "0b8f3c2e", "x" * 40])
def test_correlation_id_precisa_ser_uuid(valor: str) -> None:
    arm, maquina, sid, _ = montar(S.RECEBIDA)
    with pytest.raises(ValueError, match="correlation_id"):
        maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema(), None, valor)
    assert arm.historico == []


def test_correlation_id_maiusculo_e_normalizado() -> None:
    arm, maquina, sid, _ = montar(S.RECEBIDA)
    maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema(), None, CORR.upper())
    assert arm.eventos[0].correlation_id == CORR == arm.historico[0].correlation_id


def test_relogio_sem_fuso_e_recusado_e_nada_e_gravado() -> None:
    arm = ArmazenamentoEmMemoria()
    sid = uuid4()
    arm.adicionar_solicitacao(Solicitacao(sid, DONO, S.RECEBIDA))
    maquina = MaquinaEstados(
        arm.unidade_de_trabalho, PublicadorFalso(), relogio=lambda: datetime(2026, 12, 12)
    )
    with pytest.raises(ValueError, match="fuso"):
        maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema())
    assert arm.solicitacoes[sid].versao == 1 and arm.historico == [] and arm.eventos == []


def test_relogio_padrao_e_utc() -> None:
    arm = ArmazenamentoEmMemoria()
    sid = uuid4()
    arm.adicionar_solicitacao(Solicitacao(sid, DONO, S.RECEBIDA))
    MaquinaEstados(arm.unidade_de_trabalho, PublicadorFalso()).transicionar(
        sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema()
    )
    assert arm.historico[0].ocorrido_em.utcoffset() is not None


def test_laco_de_automaticas_e_interrompido(monkeypatch: pytest.MonkeyPatch) -> None:
    import seplag_ia.dominio.maquina_estados as me
    from seplag_ia.dominio import repositorios

    ida = Transicao(S.REPROVADA, S.EM_CORRECAO, frozenset({TipoAtor.SISTEMA}), automatica=True)
    volta = Transicao(S.EM_CORRECAO, S.REPROVADA, frozenset({TipoAtor.SISTEMA}), automatica=True)
    monkeypatch.setattr(me, "transicao_automatica", lambda de: ida if de is S.REPROVADA else volta)
    # O repositório em memória confere a tabela como o trigger do banco: libera o laço falso.
    monkeypatch.setattr(repositorios, "transicao_solicitacao", lambda de, para: ida)
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    with pytest.raises(RuntimeError, match="laço"):
        maquina.transicionar(
            sid, S.AGUARDANDO_REVISAO, S.REPROVADA, ator_para(Permissao.MINUTA_APROVAR), "motivo"
        )
    assert arm.historico == [] and arm.eventos == []


def _evento(anterior: object = None, **troca: object) -> object:
    from dataclasses import replace

    evento = novo_evento(
        anterior,  # type: ignore[arg-type]
        tipo="teste",
        entidade="solicitacao",
        entidade_id="x",
        ator_id=None,
        ator_papel="sistema",
        dados={},
        correlation_id=None,
        ocorrido_em=INSTANTE.isoformat(),
    )
    return replace(evento, **troca) if troca else evento


def test_repositorio_recusa_primeiro_evento_sem_genesis() -> None:
    arm = ArmazenamentoEmMemoria()
    with arm.unidade_de_trabalho() as uow, pytest.raises(Conflito, match="cadeia"):
        uow.auditoria.anexar(_evento(hash_anterior="f" * 64))  # type: ignore[arg-type]


def test_repositorio_recusa_evento_com_hash_que_nao_confere() -> None:
    arm = ArmazenamentoEmMemoria()
    with arm.unidade_de_trabalho() as uow:
        with pytest.raises(Conflito, match="hash"):
            uow.auditoria.anexar(_evento(hash="0" * 64))  # type: ignore[arg-type]
        with pytest.raises(Conflito, match="hash"):
            uow.auditoria.anexar(_evento(ator_papel="admin"))  # type: ignore[arg-type]
        uow.auditoria.anexar(_evento())  # type: ignore[arg-type]
        uow.commit()
    assert len(arm.eventos) == 1


@pytest.mark.parametrize("de", list(S), ids=[d.value for d in S])
@pytest.mark.parametrize(
    "ator",
    [
        Ator.sistema(),
        Ator.solicitante(DONO),
        Ator.equipe(REVISOR, "admin", TODAS_PERMISSOES),
        Ator.equipe(REVISOR, "auditor", frozenset({Permissao.FILA_VER})),
    ],
    ids=["sistema", "dono", "admin", "auditor"],
)
def test_destino_sem_transicao_recebida_e_403_sem_situacao_atual(de: SituacaoSolicitacao, ator: Ator) -> None:
    arm, maquina, sid, _ = montar(de)
    with pytest.raises(PermissaoNegada) as erro:
        maquina.transicionar(sid, de, S.RECEBIDA, ator, "motivo")
    assert erro.value.status == 403 and "situacao_atual" not in erro.value.extensoes
    assert arm.historico == [] and arm.eventos == []


def test_versao_gerada_pela_ia_sem_editor_pode_ser_aprovada() -> None:
    """``ultimo_editor_id=None`` = v1 gerada só pela IA (``VersaoResumo.editado_por`` nulo)."""
    arm, maquina, sid, pub = montar(S.AGUARDANDO_REVISAO)
    revisor = ator_para(Permissao.MINUTA_APROVAR)
    resultado = maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, revisor, ultimo_editor_id=None)
    assert resultado.solicitacao.situacao is S.RESPONDIDA and pub.chamadas == [sid]
    assert len(arm.historico) == 2


def test_ultimo_editor_nao_informado_ao_aprovar_e_value_error() -> None:
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    with pytest.raises(ValueError, match="ultimo_editor_id"):
        maquina.transicionar(
            sid,
            S.AGUARDANDO_REVISAO,
            S.APROVADA,
            ator_para(Permissao.MINUTA_APROVAR),
            ultimo_editor_id=NAO_INFORMADO,
        )
    assert arm.historico == [] and arm.eventos == []


# ------------------------------------------------------------------ papel do ator (CHECK do PR #86)


@pytest.mark.parametrize("papel", ["", "equipe", "sistema", "superusuario", "Revisor"])
def test_ator_da_equipe_exige_papel_do_contrato(papel: str) -> None:
    with pytest.raises(ValueError, match="papel"):
        Ator.equipe(REVISOR, papel, frozenset())
    with pytest.raises(ValueError, match="papel"):
        Ator(TipoAtor.EQUIPE, REVISOR, papel)


@pytest.mark.parametrize("papel", list(Papel))
def test_ator_da_equipe_aceita_todo_papel_do_contrato(papel: Papel) -> None:
    ator = Ator.equipe(REVISOR, papel, frozenset())
    assert ator.papel == papel.value and type(ator.papel) is str


def test_papel_padrao_de_sistema_e_solicitante_e_incompativel_recusado() -> None:
    assert Ator.sistema().papel == "sistema"
    assert Ator.solicitante(DONO).papel == "solicitante"
    with pytest.raises(ValueError, match="incompatível"):
        Ator(TipoAtor.SOLICITANTE, DONO, "revisor")
    with pytest.raises(ValueError, match="incompatível"):
        Ator(TipoAtor.SISTEMA, None, "admin")


def test_ator_papel_gravado_esta_sempre_no_check_do_banco() -> None:
    arm, maquina, sid, _ = montar(S.AGUARDANDO_REVISAO)
    maquina.transicionar(
        sid,
        S.AGUARDANDO_REVISAO,
        S.REPROVADA,
        Ator.equipe(REVISOR, Papel.GESTOR, frozenset(TODAS_PERMISSOES)),
        "m",
    )
    papeis = {r.ator_papel for r in arm.historico} | {e.ator_papel for e in arm.eventos}
    assert papeis == {"gestor", "sistema"} and papeis <= PAPEIS_DE_ATOR


@pytest.mark.parametrize("para", [S.APROVADA, S.REPROVADA])
def test_ultimo_editor_que_nao_e_uuid_e_type_error_e_nada_e_gravado(para: SituacaoSolicitacao) -> None:
    """Id em texto não pode cair em "sem editor" e burlar a RN10."""
    arm, maquina, sid, pub = montar(S.AGUARDANDO_REVISAO)
    revisor = ator_para(Permissao.MINUTA_APROVAR)
    with pytest.raises(TypeError, match="UUID ou None"):
        maquina.transicionar(
            sid,
            S.AGUARDANDO_REVISAO,
            para,
            revisor,
            "motivo",
            ultimo_editor_id=str(revisor.id),  # type: ignore[arg-type]
        )
    assert arm.solicitacoes[sid].versao == 1 and arm.historico == [] and arm.eventos == []
    assert pub.chamadas == []
