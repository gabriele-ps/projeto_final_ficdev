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


@pytest.mark.parametrize(
    "env",
    [{"VERCEL": "1"}, {"VERCEL_ENV": "preview"}, {"VERCEL_ENV": "production", "AMBIENTE": "  "}],
)
def test_config_na_vercel_sem_ambiente_nao_sobe(env):
    with pytest.raises(ErroConfiguracao):
        carregar_configuracao(env)


def test_config_na_vercel_com_ambiente_e_fora_dela_sem_ambiente():
    assert carregar_configuracao({"VERCEL": "1", "AMBIENTE": "preview"}).ambiente == "preview"
    assert carregar_configuracao({"VERCEL": "", "VERCEL_ENV": ""}).ambiente == "desenvolvimento"


def test_criar_app_na_vercel_sem_ambiente_falha_ao_subir(monkeypatch):
    from seplag_ia.api.main import criar_app

    monkeypatch.delenv("AMBIENTE", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    with pytest.raises(ErroConfiguracao):
        criar_app()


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
