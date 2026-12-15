"""Issue #235: a API lê os textos que a carga fictícia grava. Só dados fictícios."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from datetime import date
from urllib.parse import urlsplit
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict

from seplag_ia.api.auth import UsuarioAutenticado, usuario_atual, usuario_com_aceites_em_dia
from seplag_ia.api.main import criar_app
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.privacidade import mascarar
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dados.ficticios.carga import carregar
from seplag_ia.dados.ficticios.gerador import gerar
from seplag_ia.dados.ficticios.modelo import Conjunto
from seplag_ia.dados.ficticios.parametros import Parametros

pytestmark = pytest.mark.integration

Entrar = Callable[[UUID], TestClient]


@pytest.fixture(scope="module")
def lote() -> Conjunto:
    return gerar(Parametros(data_referencia=date(2026, 12, 12)))


@pytest.fixture(scope="module")
def protocolos(url_repositorios: str, lote: Conjunto) -> dict[UUID, str]:
    with psycopg.connect(url_repositorios) as conn:
        assert carregar(lote, conn)
        # A carga cria contas pendentes, que a API recusa. Para ativá-las, o banco exige e-mail e senha.
        conn.execute(
            "UPDATE app.usuario SET status = 'ativo', senha_hash = 'sem-login', email_cifrado = %s",
            (CifradorDeTeste().cifrar("conta@exemplo.invalid"),),
        )
        return dict(conn.execute("SELECT id, protocolo FROM app.solicitacao").fetchall())


@pytest.fixture(scope="module")
def entrar(url_repositorios: str, lote: Conjunto, protocolos: dict[UUID, str]) -> Iterator[Entrar]:
    """Cliente da API na pele de uma conta do lote. Elas não têm senha, então só a identificação é trocada."""
    # A URL de teste vem no formato "chave=valor"; a configuração da API pede o formato com esquema.
    banco = conninfo_to_dict(url_repositorios)["dbname"]
    url = urlsplit(os.environ["DATABASE_URL"])._replace(path=f"/{banco}").geturl()
    env = {"AMBIENTE": "teste", "DATABASE_URL": url}
    app = criar_app(carregar_configuracao(env))
    papeis = {u.id: u.papel for u in lote.usuarios}

    def _entrar(usuario_id: UUID) -> TestClient:
        usuario = UsuarioAutenticado(id=str(usuario_id), sid="ficticio", papeis=(papeis[usuario_id],))
        for dependencia in (usuario_atual, usuario_com_aceites_em_dia):
            app.dependency_overrides[dependencia] = lambda: usuario
        return TestClient(app)

    yield _entrar


def test_mesa_abre_os_pedidos_da_fila(entrar: Entrar, lote: Conjunto, protocolos: dict[UUID, str]) -> None:
    cliente = entrar(next(u.id for u in lote.usuarios if u.papel == "revisor"))
    na_fila = [s for s in lote.solicitacoes if s.situacao in ("aguardando_revisao", "em_correcao")]
    assert {s.situacao for s in na_fila} == {"aguardando_revisao", "em_correcao"}
    respondidas = [s for s in lote.solicitacoes if s.situacao == "respondida"][:5]
    for s in na_fila + respondidas:
        resposta = cliente.get(f"/v1/revisao/{protocolos[s.id]}")
        assert resposta.status_code == 200, (s.situacao, resposta.text)
        assert resposta.json()["solicitacao"]["descricao"] == mascarar(s.descricao)


def test_dono_le_pedido_e_mensagem_da_complementacao(
    entrar: Entrar, lote: Conjunto, protocolos: dict[UUID, str]
) -> None:
    ultimo = {p.solicitacao_id: p for p in sorted(lote.pedidos_complementacao, key=lambda p: p.registrado_em)}
    com_mensagem = [
        s
        for s in lote.solicitacoes
        if s.situacao == "aguardando_complementacao" and s.id in ultimo and ultimo[s.id].mensagem
    ]
    assert com_mensagem
    for s in com_mensagem:
        resposta = entrar(s.usuario_id).get(f"/v1/solicitacoes/{protocolos[s.id]}")
        assert resposta.status_code == 200, resposta.text
        assert resposta.json()["descricao"] == s.descricao
        assert resposta.json()["mensagem_complementacao"] == ultimo[s.id].mensagem


def test_dono_le_conversas_e_mensagens(entrar: Entrar, lote: Conjunto) -> None:
    for c in lote.conversas[:10]:
        cliente = entrar(c.usuario_id)
        assert cliente.get(f"/v1/conversas/{c.id}").json()["titulo"] == c.titulo
        corpo = cliente.get(f"/v1/conversas/{c.id}/mensagens").json()
        lidas = {m["id"]: m["conteudo"] for m in corpo["itens"]}
        assert lidas
        assert lidas.items() <= {str(m.id): m.conteudo for m in lote.mensagens}.items()


def test_workflow_le_as_respostas_da_complementacao(entrar: Entrar, lote: Conjunto) -> None:
    respondidos = [p for p in lote.pedidos_complementacao if p.resposta]
    assert respondidos
    revisao = entrar(lote.usuarios[0].id).app.state.revisao
    for p in respondidos:
        cifrados = revisao.solicitacoes.textos_complementacao(p.solicitacao_id)
        assert p.resposta in [revisao.cifrador.decifrar(t) for t in cifrados]
