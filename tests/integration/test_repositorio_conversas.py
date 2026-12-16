"""Issue #30: mesma bateria das conversas em memória e no Postgres (pulado sem ``DATABASE_URL``).

Confere o que só o banco garante: filtro de dono no SQL, título só se vazio (``COALESCE``),
cascata da exclusão, ordem das mensagens pela identidade, citações e o vínculo do anexo, e que
título, resumo e conteúdo ficam cifrados nas colunas ``*_cifrado``.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import psycopg
import pytest

from seplag_ia.core.erros import NaoEncontrado
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.conversas import CitacaoRegistro, RespostaChat, ServicoConversas
from seplag_ia.dominio.conversas_memoria import RepositorioConversasEmMemoria
from seplag_ia.dominio.conversas_postgres import RepositorioConversasPostgres
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres

CITACAO = CitacaoRegistro(
    indice=1,
    documento_id="SEP04-DOC-001",
    chunk_id="SEP04-DOC-001-c0001",
    titulo="Documento fictício",
    url="https://exemplo.gov.br/doc",
    trecho="trecho fictício",
    data_acesso=date(2026, 12, 12),
    pagina=2,
)
PDF = b"%PDF-1.7 ficticio conversa"


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 14, 15, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        self.agora += timedelta(seconds=1)
        return self.agora


@pytest.fixture
def cenario(backend: str, request: pytest.FixtureRequest):
    """``(servico, novo_usuario, dono)``; ``dono`` é ``None`` na memória."""
    if backend == "memoria":
        anexos = PersistenciaSolicitacoesEmMemoria().anexos()
        svc = ServicoConversas(RepositorioConversasEmMemoria(), CifradorDeTeste(), anexos, relogio=Relogio())
        return svc, uuid4, None, anexos
    banco = request.getfixturevalue("banco_app")
    dono: psycopg.Connection = request.getfixturevalue("dono")
    anexos = PersistenciaSolicitacoesPostgres(banco, CifradorDeTeste()).anexos()
    svc = ServicoConversas(RepositorioConversasPostgres(banco), CifradorDeTeste(), anexos, relogio=Relogio())

    def novo_usuario() -> UUID:
        return dono.execute(
            "INSERT INTO app.usuario (nome_exibicao) VALUES ('Fictício') RETURNING id"
        ).fetchone()[0]

    return svc, novo_usuario, dono, anexos


def _resposta(**extra) -> RespostaChat:
    base = {
        "texto": "Resposta fictícia [1].",
        "citacoes": (CITACAO,),
        "teve_evidencia": True,
        "oferta_solicitacao": False,
    }
    return RespostaChat(**(base | extra))


def test_ciclo_completo_e_isolamento(cenario):
    svc, novo_usuario, dono, _ = cenario
    u, outro = novo_usuario(), novo_usuario()
    c = svc.criar(u, tags=["SEP04"])
    svc.criar(outro, "Do outro")

    turno = svc.preparar_turno(u, c.id, "Como tiro o holerite?")
    svc.concluir_turno(turno, _resposta(titulo_sugerido="Holerite", resumo_atualizado="Resumo fictício"))
    turno2 = svc.preparar_turno(u, c.id, "E o informe?")
    assert not turno2.gerar_titulo and turno2.resumo == "Resumo fictício" and len(turno2.historico) == 2
    svc.concluir_turno(turno2, _resposta(titulo_sugerido="Ignorado", citacoes=()))

    assert svc.obter(u, c.id).titulo == "Holerite"
    pagina = svc.listar_mensagens(u, c.id, 1, 3)
    assert pagina.total == 4
    assert [m.papel for m in pagina.itens] == ["usuario", "assistente", "usuario"]
    assert pagina.itens[1].citacoes == (CITACAO,) and pagina.itens[1].teve_evidencia is True
    assert svc.listar_mensagens(u, c.id, 2, 3).itens[0].citacoes == ()

    assert [x.id for x in svc.listar(u, False, 1, 20).itens] == [c.id]
    for chamada in (lambda: svc.obter(outro, c.id), lambda: svc.listar_mensagens(outro, c.id, 1, 20)):
        with pytest.raises(NaoEncontrado):
            chamada()
    with pytest.raises(NaoEncontrado):
        svc.excluir(outro, c.id)

    if dono is not None:
        linha = dono.execute(
            "SELECT titulo_cifrado, resumo_cifrado FROM app.conversa WHERE id = %s", (c.id,)
        ).fetchone()
        assert b"Holerite" not in bytes(linha[0]) and b"Resumo" not in bytes(linha[1])
        conteudos = [
            bytes(r[0]) for r in dono.execute("SELECT conteudo_cifrado FROM app.mensagem").fetchall()
        ]
        assert conteudos and all(b"holerite" not in x for x in conteudos)

    svc.excluir(u, c.id)
    with pytest.raises(NaoEncontrado):
        svc.obter(u, c.id)
    if dono is not None:
        assert (
            dono.execute("SELECT count(*) FROM app.mensagem WHERE conversa_id = %s", (c.id,)).fetchone()[0]
            == 0
        )
        assert dono.execute("SELECT count(*) FROM app.citacao").fetchone()[0] == 0


def test_marca_de_resposta_do_sistema_e_gravada(cenario):
    """#222: com a marca, a DQ02, o G6 e a T4 não contam a resposta; sem ela, contam."""
    svc, novo_usuario, dono, _ = cenario
    u = novo_usuario()
    c = svc.criar(u)
    for do_sistema in (True, False):
        turno = svc.preparar_turno(u, c.id, "Como está meu pedido?")
        svc.concluir_turno(turno, _resposta(citacoes=(), resposta_do_sistema=do_sistema))
    gravadas, _ = svc.repositorio.mensagens(u, c.id, None, 0)
    assert [m.resposta_do_sistema for m in gravadas] == [False, True, False, False]
    if dono is not None:
        linhas = dono.execute(
            "SELECT papel, resposta_do_sistema FROM app.mensagem WHERE conversa_id = %s ORDER BY ordem",
            (c.id,),
        ).fetchall()
        assert [tuple(linha) for linha in linhas] == [
            ("usuario", False),
            ("assistente", True),
            ("usuario", False),
            ("assistente", False),
        ]


def test_listagem_por_atualizacao_e_troca_em_conversa_excluida(cenario):
    svc, novo_usuario, _, _ = cenario
    u = novo_usuario()
    a = svc.criar(u, "A")
    b = svc.criar(u, "B")
    svc.concluir_turno(svc.preparar_turno(u, a.id, "Oi"), _resposta())
    assert [x.id for x in svc.listar(u, False, 1, 20).itens] == [a.id, b.id]
    assert svc.listar(u, True, 1, 20).total == 0

    turno = svc.preparar_turno(u, b.id, "Oi")
    svc.excluir(u, b.id)
    with pytest.raises(NaoEncontrado):
        svc.concluir_turno(turno, _resposta())


def test_anexo_vinculado_a_mensagem(cenario):
    svc, novo_usuario, dono, anexos = cenario
    u = novo_usuario()
    agora = datetime(2026, 12, 14, tzinfo=UTC)
    from seplag_ia.dominio.anexos import TipoArquivo
    from seplag_ia.dominio.solicitacoes_modelos import RegistroAnexo

    anexo = anexos.salvar(
        RegistroAnexo(
            id=uuid4(),
            usuario_id=u,
            nome_arquivo="laudo.pdf",
            tipo=TipoArquivo.PDF,
            tamanho_bytes=len(PDF),
            sha256=hashlib.sha256(PDF).hexdigest(),
            criado_em=agora,
        ),
        PDF,
    )
    c = svc.criar(u)
    r = svc.concluir_turno(svc.preparar_turno(u, c.id, "Segue o laudo", anexo_ids=[anexo.id]), _resposta())
    assert r.oferta_solicitacao is True
    assert [a.id for a in svc.listar_mensagens(u, c.id, 1, 20).itens[0].anexos] == [anexo.id]
    if dono is not None:
        assert (
            dono.execute("SELECT mensagem_id FROM app.anexo WHERE id = %s", (anexo.id,)).fetchone()[0]
            is not None
        )
