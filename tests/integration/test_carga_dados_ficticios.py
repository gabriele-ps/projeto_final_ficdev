"""Carga dos dados fictícios (#43) num banco descartável."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import uuid
from collections import Counter
from datetime import date
from pathlib import Path

import psycopg
import pytest
from psycopg import sql

from seplag_ia.dados.ficticios.carga import PREFIXO_SEM_CIFRA, carregar
from seplag_ia.dados.ficticios.gerador import gerar
from seplag_ia.dados.ficticios.parametros import Parametros

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]


def _sem_banco(motivo: str):
    """No CI, banco inacessível é falha (não pode passar em silêncio); local, é skip."""
    if os.environ.get("CI"):
        pytest.fail(motivo)
    pytest.skip(motivo)


@pytest.fixture(scope="module")
def conexao():
    url = os.environ.get("DATABASE_URL")
    if not url:
        _sem_banco("DATABASE_URL não definida")
    base = re.sub(r"^postgres(?:ql)?(?:\+\w+)?://", "postgresql://", url)
    try:
        admin = psycopg.connect(base, autocommit=True, connect_timeout=5)
    except psycopg.Error as erro:
        _sem_banco(f"Postgres inacessível: {type(erro).__name__}")
    nome = f"seplag_ficticios43_{uuid.uuid4().hex[:10]}"
    with admin:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
        try:
            destino = psycopg.conninfo.make_conninfo(base, dbname=nome)
            subprocess.run(
                [sys.executable, str(RAIZ / "scripts" / "migrate.py")],
                env={**os.environ, "DATABASE_URL": destino},
                check=True,
                capture_output=True,
            )
            with psycopg.connect(destino, autocommit=True) as conexao:
                yield conexao
        finally:
            admin.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(nome)))


@pytest.fixture(scope="module")
def lote():
    return gerar(Parametros(data_referencia=date(2026, 12, 12)))


def _um(conexao: psycopg.Connection, consulta: str):
    return conexao.execute(consulta).fetchone()[0]


def test_carga_completa_e_idempotente(conexao, lote):
    tabelas = {
        "app.usuario": lote.usuarios,
        "app.usuario_papel": lote.usuarios,
        "app.conversa": lote.conversas,
        "app.mensagem": lote.mensagens,
        "app.citacao": lote.citacoes,
        "app.feedback": lote.feedbacks,
        "app.solicitacao": lote.solicitacoes,
        "app.historico_situacao": lote.historico,
        "app.pedido_complementacao": lote.pedidos_complementacao,
        "app.dicionario_resposta": lote.respostas,
        "app.revisao": lote.revisoes,
        "audit.execucao_agente": lote.execucoes,
        "audit.chamada_llm": lote.execucoes,
    }
    assert carregar(lote, conexao) is True
    esperado = {tabela: len(registros) for tabela, registros in tabelas.items()}
    assert {t: _um(conexao, f"SELECT count(*) FROM {t}") for t in tabelas} == esperado
    sequencia = _um(conexao, "SELECT sum(ultimo) FROM app.protocolo_sequencia")

    assert carregar(lote, conexao) is False
    assert {t: _um(conexao, f"SELECT count(*) FROM {t}") for t in tabelas} == esperado
    assert _um(conexao, "SELECT sum(ultimo) FROM app.protocolo_sequencia") == sequencia

    situacoes = dict(conexao.execute("SELECT situacao, count(*) FROM app.solicitacao GROUP BY 1").fetchall())
    assert situacoes == Counter(s.situacao for s in lote.solicitacoes)
    # Em banco vazio, a numeração do banco coincide com a dos arquivos.
    protocolos = dict(conexao.execute("SELECT id, protocolo FROM app.solicitacao").fetchall())
    assert protocolos == {s.id: s.protocolo for s in lote.solicitacoes}


def test_coerencia_no_banco(conexao, lote):
    carregar(lote, conexao)
    # A última linha do histórico (pela ordem de gravação) é a situação atual.
    divergentes = """
        SELECT count(*) FROM app.solicitacao s JOIN LATERAL (
            SELECT para FROM app.historico_situacao h WHERE h.solicitacao_id = s.id ORDER BY id DESC LIMIT 1
        ) h ON true WHERE h.para <> s.situacao
    """
    assert _um(conexao, divergentes) == 0
    protocolo_divergente = """
        SELECT count(*) FROM app.dicionario_resposta r JOIN app.solicitacao s ON s.id = r.solicitacao_id
        WHERE r.conteudo ->> 'protocolo' <> s.protocolo
    """
    assert _um(conexao, protocolo_divergente) == 0
    # O custo inventado se separa do real pelo lote.
    origens = conexao.execute("SELECT DISTINCT correlation_id FROM audit.execucao_agente").fetchall()
    assert origens == [(f"ficticio:{lote.lote_id}",)]
    chamadas = conexao.execute("""
        SELECT DISTINCT e.alvo, l.operacao, l.correlation_id
        FROM audit.chamada_llm l JOIN audit.execucao_agente e ON e.id = l.execucao_id ORDER BY 1
    """).fetchall()
    origem = f"ficticio:{lote.lote_id}"
    assert chamadas == [
        ("chat", "transmitir", origem),
        ("processar_solicitacao", "completar_estruturado", origem),
    ]


def test_banco_sem_dado_pessoal_nem_senha_nem_efeito_colateral(conexao, lote):
    carregar(lote, conexao)
    com_dado = """
        SELECT count(*) FROM app.usuario WHERE num_nonnulls(nome_cifrado, cpf_cifrado, email_cifrado,
            telefone_cifrado) > 0 OR senha_hash IS NOT NULL OR status <> 'pendente'
            OR nome_exibicao NOT LIKE '%[FICTÍCIO]' OR email_hmac NOT LIKE 'ficticio:%'
    """
    assert _um(conexao, com_dado) == 0
    assert _um(conexao, "SELECT count(*) FROM app.notificacao") == 0
    assert _um(conexao, "SELECT count(*) FROM audit.evento") == 0


def test_texto_livre_entra_marcado_como_sem_cifra(conexao, lote):
    carregar(lote, conexao)
    mensagens = dict(conexao.execute("SELECT id, conteudo_cifrado FROM app.mensagem").fetchall())
    assert mensagens == {m.id: PREFIXO_SEM_CIFRA + m.conteudo.encode() for m in lote.mensagens}
    pedidos = dict(conexao.execute("SELECT id, descricao_cifrado FROM app.solicitacao").fetchall())
    assert pedidos == {s.id: PREFIXO_SEM_CIFRA + s.descricao.encode() for s in lote.solicitacoes}


def test_titulos_e_complementacoes_entram_marcados_como_sem_cifra(conexao, lote):
    carregar(lote, conexao)
    titulos = dict(conexao.execute("SELECT id, titulo_cifrado FROM app.conversa").fetchall())
    assert titulos == {c.id: PREFIXO_SEM_CIFRA + c.titulo.encode() for c in lote.conversas}
    consulta = (
        "SELECT id, mensagem_cifrado, resposta_cifrado, ator_id, respondido_em FROM app.pedido_complementacao"
    )
    esperado = {
        (
            p.id,
            PREFIXO_SEM_CIFRA + p.mensagem.encode() if p.mensagem else None,
            PREFIXO_SEM_CIFRA + p.resposta.encode() if p.resposta else None,
            p.ator_id,
            p.respondido_em,
        )
        for p in lote.pedidos_complementacao
    }
    assert set(conexao.execute(consulta).fetchall()) == esperado


def test_versoes_da_resposta_terminam_na_situacao_gerada(conexao, lote):
    carregar(lote, conexao)
    consulta = "SELECT id, situacao, publicado_em FROM app.dicionario_resposta"
    assert set(conexao.execute(consulta).fetchall()) == {
        (r.id, r.situacao, r.publicado_em) for r in lote.respostas
    }


def test_falha_desfaz_o_lote_inteiro(conexao):
    lote = gerar(Parametros(data_referencia=date(2026, 12, 12), seed=99, solicitacoes=5, conversas=5))
    lote.execucoes[-1].custo_usd = -1
    antes = _um(conexao, "SELECT count(*) FROM app.usuario")
    with pytest.raises(psycopg.errors.CheckViolation):
        carregar(lote, conexao)
    assert _um(conexao, "SELECT count(*) FROM app.usuario") == antes


def test_ordem_das_mensagens_reproduz_a_conversa_gerada(conexao, lote):
    carregar(lote, conexao)
    esperado = {}
    for m in lote.mensagens:
        esperado.setdefault(m.conversa_id, []).append(m.id)
    lidas = {}
    consulta = "SELECT conversa_id, id FROM app.mensagem ORDER BY conversa_id, ordem"
    for conversa_id, mensagem_id in conexao.execute(consulta):
        lidas.setdefault(conversa_id, []).append(mensagem_id)
    assert lidas == esperado
    # Pergunta e resposta alternam, e o tempo nunca anda para trás pela ordem do banco.
    fora_de_ordem = """
        SELECT count(*) FROM (
            SELECT criado_em, papel, lag(criado_em) OVER w AS antes, lag(papel) OVER w AS papel_antes
            FROM app.mensagem WINDOW w AS (PARTITION BY conversa_id ORDER BY ordem)
        ) t WHERE criado_em < antes OR papel = papel_antes
    """
    assert _um(conexao, fora_de_ordem) == 0


def test_carga_repetida_nao_toca_nas_linhas_ja_gravadas(conexao, lote):
    carregar(lote, conexao)
    consulta = """
        SELECT (SELECT string_agg(xmin::text, ',' ORDER BY id) FROM app.historico_situacao),
               (SELECT string_agg(xmin::text, ',' ORDER BY id) FROM app.solicitacao),
               (SELECT string_agg(xmin::text, ',' ORDER BY id) FROM app.mensagem)
    """
    antes = conexao.execute(consulta).fetchone()
    assert carregar(lote, conexao) is False
    assert conexao.execute(consulta).fetchone() == antes


def test_carga_so_cria_contas_pendentes_e_nao_toca_em_sessao_nem_otp(conexao, lote):
    carregar(lote, conexao)
    assert _um(conexao, "SELECT count(*) FROM app.usuario WHERE status <> 'pendente'") == 0
    for tabela in (
        "app.refresh_token",
        "app.otp",
        "app.limite_requisicao",
        "app.notificacao",
        "audit.evento",
    ):
        assert _um(conexao, f"SELECT count(*) FROM {tabela}") == 0, tabela
