"""Issue #30: regras do domínio das conversas do chat (memória, sem LLM, dados fictícios)."""

from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from seplag_ia.core.erros import MuitasRequisicoes, NaoEncontrado
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.anexos import TipoArquivo
from seplag_ia.dominio.conversas import (
    TITULO_PADRAO,
    CitacaoRegistro,
    LimiteJanelaDeslizante,
    RespostaChat,
    ServicoConversas,
)
from seplag_ia.dominio.conversas_memoria import RepositorioConversasEmMemoria
from seplag_ia.dominio.solicitacoes_modelos import RegistroAnexo

CITACAO = CitacaoRegistro(
    indice=1,
    documento_id="SEP04-DOC-001",
    chunk_id="SEP04-DOC-001-c0001",
    titulo="Documento fictício",
    url="https://exemplo.gov.br/doc",
    trecho="trecho fictício",
    data_acesso=date(2026, 12, 12),
)


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 14, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **delta: float) -> None:
        self.agora += timedelta(**delta)


class Anexos:
    def __init__(self) -> None:
        self.itens: dict = {}

    def obter(self, anexo_id):
        return self.itens.get(anexo_id)

    def novo(self, usuario_id):
        anexo = RegistroAnexo(
            id=uuid4(),
            usuario_id=usuario_id,
            nome_arquivo="ficticio.pdf",
            tipo=TipoArquivo.PDF,
            tamanho_bytes=10,
            sha256="0" * 64,
            criado_em=datetime(2026, 12, 14, tzinfo=UTC),
        )
        self.itens[anexo.id] = anexo
        return anexo


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture
def anexos():
    return Anexos()


@pytest.fixture
def repo():
    return RepositorioConversasEmMemoria()


@pytest.fixture
def svc(repo, relogio, anexos):
    return ServicoConversas(repo, CifradorDeTeste(), anexos, relogio=relogio)


def resposta(**extra) -> RespostaChat:
    base = {
        "texto": "Resposta fictícia [1].",
        "citacoes": (CITACAO,),
        "teve_evidencia": True,
        "oferta_solicitacao": False,
    }
    return RespostaChat(**(base | extra))


def test_criar_sem_titulo_mostra_padrao_e_cifra(svc, repo):
    u = uuid4()
    c = svc.criar(u, "  ", ["SEP04", "SEP04"])
    assert c.titulo == TITULO_PADRAO and not c.tem_titulo and c.tags == ("SEP04",)
    assert repo.obter(u, c.id).titulo_cifrado is None
    com = svc.criar(u, "Holerite")
    assert repo.obter(u, com.id).titulo_cifrado != b"Holerite"
    assert svc.obter(u, com.id).titulo == "Holerite"


def test_isolamento_entre_usuarios(svc, relogio):
    dono, outro = uuid4(), uuid4()
    c = svc.criar(dono)
    for chamada in (
        lambda: svc.obter(outro, c.id),
        lambda: svc.excluir(outro, c.id),
        lambda: svc.listar_mensagens(outro, c.id, 1, 20),
        lambda: svc.preparar_turno(outro, c.id, "Oi"),
    ):
        with pytest.raises(NaoEncontrado):
            chamada()
    assert svc.listar(outro, False, 1, 20).total == 0
    assert svc.listar(dono, False, 1, 20).total == 1


def test_listar_ordena_por_atualizacao_e_pagina(svc, relogio):
    u = uuid4()
    a = svc.criar(u, "A")
    relogio.avancar(minutes=1)
    b = svc.criar(u, "B")
    relogio.avancar(minutes=1)
    svc.concluir_turno(svc.preparar_turno(u, a.id, "Pergunta"), resposta())
    pagina = svc.listar(u, False, 1, 1)
    assert [c.id for c in pagina.itens] == [a.id] and pagina.total == 2
    assert [c.id for c in svc.listar(u, False, 2, 1).itens] == [b.id]
    assert svc.listar(u, True, 1, 20).total == 0


def test_turno_completo_grava_mensagens_titulo_e_resumo(svc, repo):
    u = uuid4()
    c = svc.criar(u, tags=["SEP04"])
    turno = svc.preparar_turno(u, c.id, "Como tiro o holerite?")
    assert turno.gerar_titulo and turno.tags == ("SEP04",) and turno.historico == () and turno.resumo is None
    r = svc.concluir_turno(turno, resposta(titulo_sugerido="Holerite", resumo_atualizado="Resumo fictício"))
    assert r.mensagem_id == turno.mensagem_id and r.citacoes == (CITACAO,)
    assert svc.obter(u, c.id).titulo == "Holerite"
    msgs = svc.listar_mensagens(u, c.id, 1, 20)
    assert [m.papel for m in msgs.itens] == ["usuario", "assistente"]
    assert msgs.itens[0].conteudo == "Como tiro o holerite?" and msgs.itens[1].citacoes == (CITACAO,)
    assert msgs.itens[1].teve_evidencia is True and msgs.itens[0].teve_evidencia is None
    gravada = repo.mensagens(u, c.id, None, 0)[0][0]
    assert b"holerite" not in gravada.conteudo_cifrado

    turno2 = svc.preparar_turno(u, c.id, "E o informe?", ["SEP01"])
    assert not turno2.gerar_titulo and turno2.tags == ("SEP01",) and turno2.resumo == "Resumo fictício"
    assert [h.papel for h in turno2.historico] == ["usuario", "assistente"]
    svc.concluir_turno(turno2, resposta(titulo_sugerido="Outro título"))
    assert svc.obter(u, c.id).titulo == "Holerite"
    assert svc.listar_mensagens(u, c.id, 2, 3).itens[0].conteudo == "Resposta fictícia [1]."


def test_titulo_gerado_nao_sobrescreve_titulo_ja_gravado(svc):
    u = uuid4()
    c = svc.criar(u, "Escolhido")
    turno = svc.preparar_turno(u, c.id, "Oi")
    assert not turno.gerar_titulo
    svc.concluir_turno(turno, resposta(titulo_sugerido="Gerado"))
    assert svc.obter(u, c.id).titulo == "Escolhido"


def test_excluir_e_conversa_excluida_durante_resposta(svc):
    u = uuid4()
    c = svc.criar(u)
    turno = svc.preparar_turno(u, c.id, "Oi")
    svc.excluir(u, c.id)
    with pytest.raises(NaoEncontrado):
        svc.concluir_turno(turno, resposta())
    with pytest.raises(NaoEncontrado):
        svc.excluir(u, c.id)


def test_anexo_do_usuario_forca_oferta_e_aparece_na_mensagem(svc, anexos):
    u = uuid4()
    c = svc.criar(u)
    anexo = anexos.novo(u)
    turno = svc.preparar_turno(u, c.id, "Segue meu documento", anexo_ids=[anexo.id, anexo.id])
    assert turno.anexos == (anexo,)
    r = svc.concluir_turno(turno, resposta(oferta_solicitacao=False))
    assert r.oferta_solicitacao is True
    assert svc.listar_mensagens(u, c.id, 1, 20).itens[0].anexos == (anexo,)


def test_anexo_de_outro_usuario_ou_sem_repositorio_e_404(svc, anexos, repo):
    u = uuid4()
    c = svc.criar(u)
    alheio = anexos.novo(uuid4())
    with pytest.raises(NaoEncontrado):
        svc.preparar_turno(u, c.id, "Oi", anexo_ids=[alheio.id])
    sem_anexos = ServicoConversas(repo, CifradorDeTeste())
    with pytest.raises(NaoEncontrado):
        sem_anexos.preparar_turno(u, c.id, "Oi", anexo_ids=[uuid4()])
    assert sem_anexos.listar_mensagens(u, c.id, 1, 20).total == 0


def test_limite_janela_deslizante(relogio):
    limite = LimiteJanelaDeslizante(maximo=2, janela=timedelta(minutes=1), relogio=relogio)
    limite.consumir("u")
    relogio.avancar(seconds=30)
    limite.consumir("u")
    limite.consumir("outro")
    with pytest.raises(MuitasRequisicoes) as erro:
        limite.consumir("u")
    assert erro.value.cabecalhos["Retry-After"] == "30"
    relogio.avancar(seconds=30)
    limite.consumir("u")


def test_preparar_turno_respeita_limite(svc):
    u = uuid4()
    c = svc.criar(u)
    for _ in range(20):
        svc.preparar_turno(u, c.id, "Oi")
    with pytest.raises(MuitasRequisicoes):
        svc.preparar_turno(u, c.id, "Oi")
