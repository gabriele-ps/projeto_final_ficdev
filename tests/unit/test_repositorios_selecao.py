"""Issues #26 e #28: escolha do repositório pela configuração e conexão com o banco (sem banco).

Com ``DATABASE_URL``, Postgres; sem ela, memória. Em ``preview``/``producao``, persistência ou
cifrador inseguros mantêm o 503. Nada aqui conecta de verdade: criar o repositório não abre conexão.
"""

import pytest

from seplag_ia.api import auth, solicitacoes
from seplag_ia.core.banco import Banco, banco_da_configuracao, normalizar_url
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.erros import ServicoIndisponivel
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.core.seguranca.tokens import EmissorTokens
from seplag_ia.dominio.autenticacao import NotificadorMemoria, RepositorioMemoria, ServicoAutenticacao
from seplag_ia.dominio.autenticacao_postgres import RepositorioAutenticacaoPostgres
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres

URL = "postgresql+psycopg://usuario:senha-ficticia@127.0.0.1:1/banco"
SEGREDO = "x" * 40


class CifradorSeguroFalso(CifradorDeTeste):
    """Finge sigilo só para testar a regra do 503 (nunca usado fora do teste)."""

    seguro_para_producao = True


def test_normaliza_a_url_do_sqlalchemy():
    assert normalizar_url(URL) == "postgresql://usuario:senha-ficticia@127.0.0.1:1/banco"
    assert normalizar_url(" postgresql://x/y ") == "postgresql://x/y"


def test_configuracao_le_url_e_papel_sem_expor_a_senha():
    cfg = carregar_configuracao({"DATABASE_URL": URL})
    assert cfg.database_url.get_secret_value() == URL
    assert cfg.database_papel == "seplag_app"
    assert "senha-ficticia" not in repr(cfg)
    assert carregar_configuracao({"DATABASE_PAPEL": " "}).database_papel is None
    assert carregar_configuracao({}).database_url is None


def test_banco_indisponivel_vira_503_sem_a_url(registros_log):
    banco = Banco(URL, connect_timeout=1)
    assert "senha-ficticia" not in repr(banco)
    with pytest.raises(ServicoIndisponivel) as erro, banco.transacao():
        pass  # pragma: no cover - não chega a conectar
    assert "senha-ficticia" not in str(erro.value)
    assert "senha-ficticia" not in registros_log.texto_bruto()
    assert banco_da_configuracao(None) is None


def test_autenticacao_usa_postgres_com_database_url():
    svc = auth.criar_servico_padrao(carregar_configuracao({"AMBIENTE": "teste", "DATABASE_URL": URL}))
    assert isinstance(svc.repo, RepositorioAutenticacaoPostgres)
    assert svc.repo.banco.papel == "seplag_app"
    sem_banco = auth.criar_servico_padrao(carregar_configuracao({"AMBIENTE": "teste"}))
    assert isinstance(sem_banco.repo, RepositorioMemoria)


def test_solicitacoes_usam_postgres_com_database_url():
    svc = solicitacoes.criar_servico_padrao(carregar_configuracao({"AMBIENTE": "teste", "DATABASE_URL": URL}))
    assert isinstance(svc.repositorio, PersistenciaSolicitacoesPostgres)
    assert isinstance(solicitacoes.criar_servico_padrao().repositorio, PersistenciaSolicitacoesEmMemoria)


def test_chave_hmac_curta_e_recusada():
    with pytest.raises(ValueError):
        RepositorioAutenticacaoPostgres(Banco(URL), CifradorDeTeste(), b"curta")


@pytest.mark.parametrize("ambiente", ["preview", "producao"])
def test_publicado_com_postgres_mas_cifrador_de_teste_continua_503(ambiente):
    config = carregar_configuracao({"AMBIENTE": ambiente, "JWT_SEGREDO": SEGREDO, "DATABASE_URL": URL})
    banco = Banco(URL)
    autenticacao = ServicoAutenticacao(
        RepositorioAutenticacaoPostgres(banco, CifradorDeTeste(), b"k" * 32),
        NotificadorMemoria(),
        EmissorTokens(b"j" * 32),
        b"c" * 32,
    )
    assert auth.preparar_autenticacao(config, autenticacao) is None
    assert auth.preparar_autenticacao(config) is None
    persistencia = PersistenciaSolicitacoesPostgres(banco, CifradorDeTeste())
    inseguro = ServicoSolicitacoes(
        persistencia, persistencia.anexos(), carregar_catalogo(), CifradorDeTeste()
    )
    assert solicitacoes.preparar_solicitacoes(config, inseguro) is None
    assert solicitacoes.preparar_solicitacoes(config) is None


def test_publicado_com_postgres_e_cifradores_seguros_fica_disponivel():
    config = carregar_configuracao({"AMBIENTE": "producao", "JWT_SEGREDO": SEGREDO, "DATABASE_URL": URL})
    banco = Banco(URL)
    autenticacao = ServicoAutenticacao(
        RepositorioAutenticacaoPostgres(banco, CifradorSeguroFalso(), b"k" * 32),
        NotificadorMemoria(),
        EmissorTokens(b"j" * 32),
        b"c" * 32,
    )
    assert auth.preparar_autenticacao(config, autenticacao) is autenticacao
    persistencia = PersistenciaSolicitacoesPostgres(banco, CifradorSeguroFalso())
    seguro = ServicoSolicitacoes(
        persistencia, persistencia.anexos(), carregar_catalogo(), CifradorSeguroFalso()
    )
    assert solicitacoes.preparar_solicitacoes(config, seguro) is seguro
