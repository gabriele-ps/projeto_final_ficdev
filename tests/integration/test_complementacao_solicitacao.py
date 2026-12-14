"""Issue #114: complementação (``solicitacoes_complementar``) na memória e no Postgres.

A mesma bateria nas duas persistências: transição com histórico e auditoria, campos juntados,
anexos vinculados, texto cifrado em ``app.pedido_complementacao``, idempotência e rollback. O
Postgres roda como ``seplag_app`` num banco descartável (pulado sem ``DATABASE_URL``). Dados
fictícios.
"""

from __future__ import annotations

import threading
from datetime import timedelta
from uuid import UUID

import pytest
from test_repositorio_solicitacoes import CATALOGO, PDF, Cenario, Relogio, _entrada

from seplag_ia.core.erros import DadosInvalidos, TransicaoInvalida
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.situacao_publica import SituacaoPublica
from seplag_ia.dominio.solicitacoes import (
    CodigoPendencia,
    EntradaComplementacao,
    PedidoComplementacaoRegistrado,
    PendenciaRegistrada,
    ServicoSolicitacoes,
)
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres

pytestmark = pytest.mark.integration

S = SituacaoSolicitacao
TEXTO = "Segue o certificado do curso fictício pedido pela equipe."


@pytest.fixture
def relogio() -> Relogio:
    return Relogio()


@pytest.fixture
def cenario(backend: str, request: pytest.FixtureRequest) -> Cenario:
    if backend == "memoria":
        return Cenario(backend, PersistenciaSolicitacoesEmMemoria(), None)
    persistencia = PersistenciaSolicitacoesPostgres(request.getfixturevalue("banco_app"), CifradorDeTeste())
    return Cenario(backend, persistencia, request.getfixturevalue("dono"))


@pytest.fixture
def svc(cenario: Cenario, relogio: Relogio) -> ServicoSolicitacoes:
    p = cenario.persistencia
    return ServicoSolicitacoes(p, p.anexos(), CATALOGO, CifradorDeTeste(), relogio)


def _aguardando(svc, cenario, relogio, usuario: UUID, chave: str, pedido: bool = True, **extra) -> str:
    protocolo = svc.criar(usuario, _entrada(**extra), chave).detalhe.resumo.protocolo
    sid = cenario.persistencia.obter_por_protocolo(protocolo).id
    inicio = relogio.avancar(hours=1)
    cenario.caminho(sid, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO, inicio=inicio)
    if pedido:
        cenario.persistencia.registrar_pedido_complementacao(
            PedidoComplementacaoRegistrado(
                solicitacao_id=sid,
                pendencias=(PendenciaRegistrada(CodigoPendencia.DOC_AUSENTE, "Envie o certificado."),),
                mensagem_ao_solicitante="Faltou o certificado.",
                ator_id=cenario.novo_usuario(),
                registrado_em=inicio + timedelta(minutes=1),
            )
        )
    relogio.avancar(hours=1)
    return protocolo


def test_complementa_com_campos_anexo_e_idempotencia(svc, cenario, relogio):
    usuario = cenario.novo_usuario()
    protocolo = _aguardando(svc, cenario, relogio, usuario, "cria-1", campos={"curso": "A", "horas": 10})
    anexo = svc.enviar_anexo(usuario, "certificado.pdf", PDF)
    entrada = EntradaComplementacao(TEXTO, {"horas": 20}, (anexo.id,))

    primeira = svc.complementar(usuario, protocolo, entrada, "complementa-1")
    assert primeira.repetida is False
    detalhe = primeira.detalhe
    assert detalhe.resumo.situacao is SituacaoPublica.EM_PROCESSAMENTO
    assert dict(detalhe.campos) == {"curso": "A", "horas": 20}
    assert [a.id for a in detalhe.anexos] == [anexo.id]
    assert detalhe.pendencias == () and detalhe.mensagem_complementacao is None

    sid = cenario.persistencia.obter_por_protocolo(protocolo).id
    ultimo = cenario.persistencia.historico(sid)[-1]
    assert (ultimo.de, ultimo.para, ultimo.ator_id, ultimo.ator_papel) == (
        S.AGUARDANDO_COMPLEMENTACAO,
        S.EM_PROCESSAMENTO,
        usuario,
        "solicitante",
    )

    segunda = svc.complementar(usuario, protocolo, entrada, "complementa-1")
    assert segunda.repetida is True and segunda.detalhe == detalhe
    assert len(cenario.persistencia.historico(sid)) == 3  # em_processamento, aguardando, em_processamento


def test_fora_da_situacao_e_409_publico(svc, cenario, relogio):
    usuario = cenario.novo_usuario()
    protocolo = svc.criar(usuario, _entrada(), "cria-2").detalhe.resumo.protocolo
    with pytest.raises(TransicaoInvalida) as erro:
        svc.complementar(usuario, protocolo, EntradaComplementacao(TEXTO), "complementa-2")
    assert erro.value.extensoes == {"situacao_atual": "recebida"}


def test_anexo_de_outro_desfaz_tudo_e_a_chave_fica_livre(svc, cenario, relogio):
    usuario, outro = cenario.novo_usuario(), cenario.novo_usuario()
    protocolo = _aguardando(svc, cenario, relogio, usuario, "cria-3")
    alheio = svc.enviar_anexo(outro, "dele.pdf", PDF + b"x")
    with pytest.raises(DadosInvalidos):
        svc.complementar(usuario, protocolo, EntradaComplementacao(anexo_ids=(alheio.id,)), "complementa-3")
    assert cenario.persistencia.obter_por_protocolo(protocolo).situacao is S.AGUARDANDO_COMPLEMENTACAO
    assert svc.obter_anexo(outro, alheio.id).solicitacao_id is None
    # Nada foi gravado: a mesma chave com outro corpo não é conflito.
    assert (
        svc.complementar(usuario, protocolo, EntradaComplementacao(TEXTO), "complementa-3").repetida is False
    )


# --------------------------------------------------------------------------- só Postgres
@pytest.mark.parametrize("backend", ["postgres"], indirect=True)
def test_banco_guarda_texto_cifrado_no_pedido_e_auditoria(svc, cenario, relogio):
    usuario = cenario.novo_usuario()
    protocolo = _aguardando(svc, cenario, relogio, usuario, "cria-4")
    svc.complementar(usuario, protocolo, EntradaComplementacao(TEXTO, {"obs": "texto livre"}), "comp-4")
    dono = cenario.dono
    sid, campos = dono.execute(
        "SELECT id, campos_cifrado FROM app.solicitacao WHERE protocolo = %s", (protocolo,)
    ).fetchone()
    assert b"texto livre" not in bytes(campos)
    pedidos = dono.execute(
        "SELECT ator_id IS NOT NULL, resposta_cifrado, respondido_em FROM app.pedido_complementacao "
        "WHERE solicitacao_id = %s",
        (sid,),
    ).fetchall()
    assert len(pedidos) == 1
    humano, resposta, respondido_em = pedidos[0]
    assert humano is True and respondido_em == relogio.agora
    assert TEXTO.encode() not in bytes(resposta)
    assert CifradorDeTeste().decifrar(bytes(resposta)) == TEXTO
    evento = dono.execute(
        "SELECT ator_id, dados FROM audit.evento WHERE entidade_id = %s ORDER BY sequencia DESC LIMIT 1",
        (str(sid),),
    ).fetchone()
    assert evento[0] == usuario and evento[1]["para"] == "em_processamento"
    assert dono.execute("SELECT audit.verificar_cadeia()").fetchone()[0] is None
    recurso = dono.execute(
        "SELECT recurso_id FROM app.idempotencia "
        "WHERE usuario_id = %s AND operacao = %s AND chave = 'comp-4'",
        (usuario, "solicitacoes_complementar"),
    ).fetchone()
    assert recurso == (sid,)


def test_textos_complementacao_cifrados_em_ordem_e_sem_os_so_de_campos(svc, cenario, relogio):
    """#188: a leitura que alimenta ``DadosSolicitacao.complementacoes``."""
    usuario = cenario.novo_usuario()
    protocolo = _aguardando(svc, cenario, relogio, usuario, "cria-7")
    sid = cenario.persistencia.obter_por_protocolo(protocolo).id
    assert cenario.persistencia.textos_complementacao(sid) == []
    svc.complementar(usuario, protocolo, EntradaComplementacao(TEXTO), "comp-7a")
    for chave, entrada in (
        ("comp-7b", EntradaComplementacao(campos={"a": 1})),
        ("comp-7c", EntradaComplementacao("Outro.")),
    ):
        cenario.transitar(sid, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO, relogio.avancar(hours=1))
        relogio.avancar(hours=1)
        svc.complementar(usuario, protocolo, entrada, chave)
    textos = cenario.persistencia.textos_complementacao(sid)
    assert TEXTO.encode() not in b"".join(textos)
    assert [CifradorDeTeste().decifrar(t) for t in textos] == [TEXTO, "Outro."]


@pytest.mark.parametrize("backend", ["postgres"], indirect=True)
def test_sem_pedido_aberto_grava_pedido_do_sistema_respondido(svc, cenario, relogio):
    usuario = cenario.novo_usuario()
    protocolo = _aguardando(svc, cenario, relogio, usuario, "cria-5", pedido=False)
    svc.complementar(usuario, protocolo, EntradaComplementacao(TEXTO), "comp-5")
    linhas = cenario.dono.execute(
        "SELECT p.ator_id, p.pendencias, p.respondido_em FROM app.pedido_complementacao p "
        "JOIN app.solicitacao s ON s.id = p.solicitacao_id WHERE s.protocolo = %s",
        (protocolo,),
    ).fetchall()
    assert linhas == [(None, [], relogio.agora)]


@pytest.mark.parametrize("backend", ["postgres"], indirect=True)
def test_mesma_chave_em_paralelo_complementa_uma_vez(svc, cenario, relogio):
    usuario = cenario.novo_usuario()
    protocolo = _aguardando(svc, cenario, relogio, usuario, "cria-6")
    repetidas: list[bool] = []
    erros: list[Exception] = []
    barreira = threading.Barrier(4)

    def complementar() -> None:
        barreira.wait()
        try:
            resultado = svc.complementar(usuario, protocolo, EntradaComplementacao(TEXTO), "clique-duplo")
            repetidas.append(resultado.repetida)
        except Exception as erro:  # pragma: no cover - mostrado no assert
            erros.append(erro)

    threads = [threading.Thread(target=complementar) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert erros == []
    assert sorted(repetidas) == [False, True, True, True]
    sid = cenario.persistencia.obter_por_protocolo(protocolo).id
    assert [h.para for h in cenario.persistencia.historico(sid)].count(S.EM_PROCESSAMENTO) == 2
