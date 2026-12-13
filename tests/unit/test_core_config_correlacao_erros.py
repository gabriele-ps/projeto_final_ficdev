"""Testes de core.config, core.correlacao, core.erros e core.logs."""

import json
import logging
import uuid

import pytest
from pydantic import ValidationError

from seplag_ia.core import correlacao
from seplag_ia.core.config import ORIGEM_PADRAO, ErroConfiguracao, carregar_configuracao
from seplag_ia.core.erros import Conflito, ErroDominio, NaoEncontrado, PermissaoNegada, TransicaoInvalida
from seplag_ia.core.logs import FormatadorJson, configurar_logs


def test_config_padrao_sem_variaveis():
    cfg = carregar_configuracao({})
    assert cfg.ambiente == "desenvolvimento"
    assert cfg.web_origens == (ORIGEM_PADRAO,)
    assert cfg.nivel_log == "INFO"


AMBIENTES = [None, "desenvolvimento", "teste", "preview", "producao", "Producao "]
DERIVADO = {"production": "producao", "preview": "preview", "development": "desenvolvimento"}


@pytest.mark.parametrize("vercel", [None, "1"])
@pytest.mark.parametrize("vercel_env", ["production", "preview", "development", " Preview "])
@pytest.mark.parametrize("ambiente", AMBIENTES)
def test_ambiente_derivado_do_vercel_env(vercel, vercel_env, ambiente):
    env = {"VERCEL_ENV": vercel_env}
    if vercel is not None:
        env["VERCEL"] = vercel
    if ambiente is not None:
        env["AMBIENTE"] = ambiente
    derivado = DERIVADO[vercel_env.strip().lower()]
    if ambiente is None or ambiente.strip().lower() == derivado:
        assert carregar_configuracao(env).ambiente == derivado
    else:  # AMBIENTE que contradiz a Vercel (ex.: teste em production) não sobe
        with pytest.raises(ErroConfiguracao):
            carregar_configuracao(env)


@pytest.mark.parametrize("ambiente", AMBIENTES)
def test_vercel_sem_vercel_env_nao_sobe(ambiente):
    env = {"VERCEL": "1"} | ({"AMBIENTE": ambiente} if ambiente else {})
    with pytest.raises(ErroConfiguracao):
        carregar_configuracao(env)


@pytest.mark.parametrize("vercel_env", ["staging", "prod", "producao"])
def test_vercel_env_desconhecido_nao_sobe(vercel_env):
    with pytest.raises(ErroConfiguracao):
        carregar_configuracao({"VERCEL": "1", "VERCEL_ENV": vercel_env})


@pytest.mark.parametrize(
    ("env", "esperado"),
    [
        ({}, "desenvolvimento"),
        ({"AMBIENTE": "teste"}, "teste"),
        ({"AMBIENTE": "producao"}, "producao"),
        ({"VERCEL": "", "VERCEL_ENV": ""}, "desenvolvimento"),
        ({"VERCEL": " ", "VERCEL_ENV": " ", "AMBIENTE": "preview"}, "preview"),
    ],
)
def test_fora_da_vercel_nada_muda(env, esperado):
    assert carregar_configuracao(env).ambiente == esperado


def test_criar_app_na_vercel_sem_vercel_env_falha_ao_subir(monkeypatch):
    from seplag_ia.api.main import criar_app

    monkeypatch.delenv("VERCEL_ENV", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    with pytest.raises(ErroConfiguracao):
        criar_app()


def test_criar_app_em_preview_da_vercel_sem_configurar_ambiente(monkeypatch):
    from seplag_ia.api.main import criar_app

    monkeypatch.delenv("AMBIENTE", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("VERCEL_ENV", "preview")
    monkeypatch.setenv("JWT_SEGREDO", "x" * 40)
    app = criar_app()
    assert app.state.solicitacoes is None  # publicado com memória → 503, não "desenvolvimento"


def test_config_varias_origens():
    cfg = carregar_configuracao(
        {"WEB_ORIGEM": "https://a.streamlit.app/, http://localhost:8501", "AMBIENTE": "Producao"}
    )
    assert cfg.web_origens == ("https://a.streamlit.app", "http://localhost:8501")
    assert cfg.ambiente == "producao"


@pytest.mark.parametrize("origem", ["*", "a.com", " , "])
def test_config_recusa_origem_invalida(origem):
    with pytest.raises(ValidationError):
        carregar_configuracao({"WEB_ORIGEM": origem})


def test_config_recusa_ambiente_desconhecido():
    with pytest.raises(ValidationError):
        carregar_configuracao({"AMBIENTE": "qualquer"})


def test_correlacao_aceita_uuid_e_normaliza():
    valor = "0B8F3C2E-5D1A-4C6B-9E7F-112233445566"
    assert correlacao.validar_ou_gerar(valor) == valor.lower()


@pytest.mark.parametrize("valor", [None, "", "abc", "x" * 500, "0b8f3c2e5d1a4c6b9e7f112233445566", "a\nb"])
def test_correlacao_invalida_gera_uuid4(valor):
    novo = correlacao.validar_ou_gerar(valor)
    assert novo != valor
    assert uuid.UUID(novo).version == 4


@pytest.mark.parametrize(
    ("classe", "status", "tipo"),
    [
        (TransicaoInvalida, 409, "transicao-invalida"),
        (Conflito, 409, "conflito"),
        (NaoEncontrado, 404, "nao-encontrado"),
        (PermissaoNegada, 403, "sem-permissao"),
    ],
)
def test_erros_de_dominio(classe, status, tipo):
    erro = classe("mensagem", situacao_atual="respondida")
    assert isinstance(erro, ErroDominio)
    assert (erro.status, erro.tipo, erro.detalhe) == (status, tipo, "mensagem")
    assert erro.extensoes == {"situacao_atual": "respondida"}


def _registro(msg, **kwargs):
    return logging.LogRecord("seplag_ia.t", logging.INFO, __file__, 1, msg, (), None, **kwargs)


def test_log_json_mascara_e_tem_correlation_id():
    token = correlacao.correlation_id_atual.set("cid-teste")
    try:
        registro = _registro("cpf 123.456.789-09")
        registro.dados = {"caminho": "/x/fulano@exemplo.gov.br", "status": 200, "lista": ["65 3613-1234"]}
        saida = json.loads(FormatadorJson().format(registro))
    finally:
        correlacao.correlation_id_atual.reset(token)
    assert saida["correlation_id"] == "cid-teste"
    assert "123.456" not in saida["mensagem"]
    assert saida["caminho"] == "/x/[EMAIL]"
    assert saida["status"] == 200
    assert saida["lista"] == ["[TELEFONE]"]


def test_log_excecao_registra_so_o_tipo():
    try:
        raise ValueError("cpf 123.456.789-09")
    except ValueError:
        import sys

        registro = logging.LogRecord("t", logging.ERROR, __file__, 1, "falhou", (), sys.exc_info())
    saida = FormatadorJson().format(registro)
    assert json.loads(saida)["excecao"] == "ValueError"
    assert "123.456" not in saida


def test_configurar_logs_idempotente():
    logger = configurar_logs("INFO")
    quantidade = len(logger.handlers)
    configurar_logs("DEBUG")
    assert len(logger.handlers) == quantidade
    assert logger.level == logging.DEBUG
