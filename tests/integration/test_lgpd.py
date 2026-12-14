"""Retenção, anonimização do titular e inventário de dados pessoais (#49), com dados fictícios."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
import os
import re
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from psycopg import errors, sql
from psycopg.types.json import Jsonb

from seplag_ia.core.erros import Conflito, NaoEncontrado
from seplag_ia.dados.retencao import aplicar_retencao
from seplag_ia.dados.titular import NOME_REMOVIDO, TEXTO_REMOVIDO, anonimizar_titular, excluir_conversa

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
INVENTARIO = RAIZ / "docs" / "lgpd" / "inventario.md"
PESSOAL = "MARCADOR_PESSOAL"  # vai em todo campo que pode ter dado do titular
ERRO = "tempo_esgotado"  # as colunas de erro só aceitam código
CIFRADO = b"texto removido, cifrado"

_spec = importlib.util.spec_from_file_location("dicionario_lgpd", RAIZ / "scripts" / "gerar_dicionario.py")
dicionario = importlib.util.module_from_spec(_spec)
sys.modules["dicionario_lgpd"] = dicionario
_spec.loader.exec_module(dicionario)


@pytest.fixture(scope="module")
def banco() -> Iterator[psycopg.Connection]:
    """Banco temporário com as migrações. No CI, banco inacessível é falha; local, é skip."""
    url = os.environ.get("DATABASE_URL", "")
    try:
        psycopg.connect(dicionario.migrate.normalizar_url(url), connect_timeout=5).close()
    except psycopg.Error as erro:
        motivo = f"Postgres inacessível: {type(erro).__name__}"
        if os.environ.get("CI"):
            pytest.fail(motivo)
        pytest.skip(motivo)
    with dicionario.banco_migrado(url) as c:
        yield c


def _conectar(banco: psycopg.Connection, **opcoes: object) -> psycopg.Connection:
    return psycopg.connect(banco.info.dsn, password=banco.info.password, **opcoes)


@pytest.fixture
def conn(banco: psycopg.Connection) -> Iterator[psycopg.Connection]:
    """Cada teste roda numa transação desfeita ao final."""
    with _conectar(banco) as c:
        c.execute("SELECT 1")  # abre a transação: a retenção passa a usar savepoints dentro dela
        yield c
        c.rollback()


def _inserir(c: psycopg.Connection, tabela: str, retorno: str = "id", **dados: object) -> object:
    comando = sql.SQL("INSERT INTO {} ({}) VALUES ({}) RETURNING {}").format(
        sql.Identifier(*tabela.split(".")),
        sql.SQL(", ").join(map(sql.Identifier, dados)),
        sql.SQL(", ").join(sql.Placeholder() * len(dados)),
        sql.Identifier(retorno),
    )
    return c.execute(comando, list(dados.values())).fetchone()[0]


def _um(c: psycopg.Connection, consulta: str, *parametros: object) -> object:
    return c.execute(consulta, parametros).fetchone()[0]


def _ha(c: psycopg.Connection, intervalo: str) -> object:
    return _um(c, "SELECT now() - %s::interval", intervalo)


def _existe(c: psycopg.Connection, tabela: str, id_: object) -> bool:
    return bool(_um(c, f"SELECT count(*) FROM {tabela} WHERE id = %s", id_))


def _usuario(c: psycopg.Connection) -> uuid.UUID:
    marca = f"{PESSOAL}-{uuid.uuid4().hex}"
    return _inserir(
        c,
        "app.usuario",
        nome_exibicao=PESSOAL,
        nome_cifrado=PESSOAL.encode(),
        cpf_cifrado=PESSOAL.encode(),
        cpf_hmac=marca,
        email_cifrado=PESSOAL.encode(),
        email_hmac=marca,
        telefone_cifrado=PESSOAL.encode(),
        senha_hash=PESSOAL,
        status="ativo",
    )


def _conversa(c: psycopg.Connection, usuario: uuid.UUID, *mensagens: str, criada: str) -> uuid.UUID:
    """Conversa com uma mensagem para cada intervalo de ``mensagens`` ("181 days" atrás)."""
    criado_em = _ha(c, criada)
    id_ = _inserir(
        c,
        "app.conversa",
        usuario_id=usuario,
        titulo_cifrado=PESSOAL.encode(),
        resumo_cifrado=PESSOAL.encode(),
        criado_em=criado_em,
    )
    for intervalo in mensagens:
        _inserir(
            c,
            "app.mensagem",
            conversa_id=id_,
            papel="usuario",
            conteudo_cifrado=PESSOAL.encode(),
            criado_em=_ha(c, intervalo),
        )
    return id_


def _arquivo(c: psycopg.Connection, texto: str, idade: str = "2 days", origem: str = "anexo") -> uuid.UUID:
    conteudo = f"{PESSOAL} {texto}".encode()
    return _inserir(
        c,
        "bronze.arquivo",
        sha256=hashlib.sha256(conteudo).hexdigest(),
        mime="application/pdf",
        tamanho_bytes=len(conteudo),
        conteudo=conteudo,
        origem_dado=origem,
        data_ingestao=_ha(c, idade),
    )


def _anexo(c: psycopg.Connection, usuario: uuid.UUID, arquivo: uuid.UUID, **dados: object) -> uuid.UUID:
    fixos = {"nome_arquivo": f"{PESSOAL}.pdf", "tipo": "application/pdf", "tamanho_bytes": 10}
    return _inserir(c, "app.anexo", usuario_id=usuario, arquivo_id=arquivo, **fixos, **dados)


def _execucao(
    c: psycopg.Connection, alvo: str, alvo_id: uuid.UUID | None, idade: str = "0 days"
) -> uuid.UUID:
    """Execução do agente com uma chamada de ferramenta."""
    em = _ha(c, idade)
    id_ = _inserir(c, "audit.execucao_agente", alvo=alvo, alvo_id=alvo_id, erro=ERRO, iniciado_em=em)
    _inserir(
        c,
        "audit.chamada_ferramenta",
        execucao_id=id_,
        ferramenta="buscar_acervo",
        entrada=Jsonb({"pergunta": PESSOAL}),
        saida=Jsonb({"texto": PESSOAL}),
        status="ok",
        criado_em=em,
    )
    return id_


def _etapa(c: psycopg.Connection, solicitacao: uuid.UUID, etapa: str = "extrair") -> None:
    """Grava a etapa como o workflow: com a saída e refazendo a que já existe."""
    c.execute(
        "INSERT INTO app.processamento_etapa"
        " (solicitacao_id, rodada, etapa, chave_entrada, status, saida_cifrado, execucao_id)"
        " VALUES (%s, 1, %s, repeat('a', 64), 'concluida', %s, gen_random_uuid())"
        " ON CONFLICT (solicitacao_id, rodada, etapa, item) DO UPDATE"
        " SET saida_cifrado = excluded.saida_cifrado, execucao_id = excluded.execucao_id",
        (solicitacao, etapa, PESSOAL.encode()),
    )


CAMINHOS = {
    "recebida": [],
    "cancelada": ["em_processamento", "aguardando_complementacao", "cancelada"],
    "cancelada_por_decurso": ["em_processamento", "aguardando_complementacao", "cancelada_por_decurso"],
    "respondida": ["em_processamento", "aguardando_revisao", "aprovada", "respondida"],
}


def _solicitacao(c: psycopg.Connection, usuario: uuid.UUID, situacao: str, **dados: object) -> uuid.UUID:
    """Solicitação com etapa, histórico, minuta, revisão e execução do agente, na situação pedida."""
    id_ = _inserir(
        c,
        "app.solicitacao",
        usuario_id=usuario,
        servico_codigo="SEP07",
        descricao_cifrado=PESSOAL.encode(),
        campos=Jsonb({"campo": PESSOAL}),
        campos_cifrado=PESSOAL.encode(),
        pendencias=Jsonb([PESSOAL]),
        idempotency_key=str(uuid.uuid4()),
        **dados,
    )
    _etapa(c, id_)
    anterior = None
    for passo in ["recebida", *CAMINHOS[situacao]]:
        if anterior:
            c.execute("UPDATE app.solicitacao SET situacao = %s WHERE id = %s", (passo, id_))
        _inserir(
            c,
            "app.historico_situacao",
            solicitacao_id=id_,
            de=anterior,
            para=passo,
            ator_papel="sistema",
            motivo=PESSOAL if anterior else None,
        )
        anterior = passo
    _inserir(
        c,
        "app.pedido_complementacao",
        solicitacao_id=id_,
        pendencias=Jsonb([PESSOAL]),
        mensagem_cifrado=PESSOAL.encode(),
        resposta_cifrado=PESSOAL.encode(),
        respondido_em=_ha(c, "0 days"),
    )
    minuta = _inserir(
        c,
        "app.dicionario_resposta",
        solicitacao_id=id_,
        versao=1,
        conteudo=Jsonb({"resumo": PESSOAL}),
        origem="ia",
        situacao="aguardando_revisao",
    )
    for decisao, texto in (("reprovar", PESSOAL), ("aprovar", None)):
        _inserir(
            c,
            "app.revisao",
            alvo_tipo="dicionario_resposta",
            alvo_id=minuta,
            versao=1,
            decisao=decisao,
            revisor_id=usuario,
            justificativa=texto,
        )
    if situacao == "respondida":
        for passo in ("aprovada", "respondida"):
            c.execute("UPDATE app.dicionario_resposta SET situacao = %s WHERE id = %s", (passo, minuta))
        c.execute("UPDATE app.dicionario_resposta SET publicado_em = now() WHERE id = %s", (minuta,))
    _execucao(c, "processar_solicitacao", id_)
    return id_


def _convite(c: psycopg.Connection, convidado_por: uuid.UUID, **dados: object) -> uuid.UUID:
    fixos = {
        "nome_cifrado": PESSOAL.encode(),
        "email_cifrado": PESSOAL.encode(),
        "email_hmac": uuid.uuid4().hex,
        "papeis": ["atendente"],
        "token_hash": hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
    }
    return _inserir(c, "app.convite", convidado_por=convidado_por, **(fixos | dados))


def _reter(c: psycopg.Connection) -> dict[str, dict[str, int]]:
    """Roda a retenção com o papel da API e devolve as contagens por categoria."""
    c.execute("SET LOCAL ROLE seplag_app")
    resultados = aplicar_retencao(c)
    c.execute("RESET ROLE")
    assert [(r.categoria, r.erro) for r in resultados if r.status == "erro"] == []
    return {r.categoria: r.contagens for r in resultados}


# ---------------------------------------------------------------- retenção: conversas


def test_conversa_vence_180_dias_depois_da_ultima_mensagem(conn: psycopg.Connection) -> None:
    u = _usuario(conn)
    vencida = _conversa(conn, u, "200 days", "180 days 1 minute", criada="300 days")
    no_limite = _conversa(conn, u, "180 days", criada="300 days")
    retomada = _conversa(conn, u, "300 days", "1 day", criada="300 days")
    _conversa(conn, u, criada="181 days")  # vazia e antiga: também vence
    vazia_nova = _conversa(conn, u, criada="179 days")
    # Renomear hoje não prorroga o prazo.
    conn.execute("UPDATE app.conversa SET titulo_cifrado = 'Outro' WHERE id = %s", (vencida,))

    assert _reter(conn)["conversas"] == {"conversa": 2, "anexo": 0, "arquivo": 0}
    assert {i for (i,) in conn.execute("SELECT id FROM app.conversa")} == {no_limite, retomada, vazia_nova}
    assert _um(conn, "SELECT count(*) FROM app.mensagem WHERE conversa_id = %s", vencida) == 0


def test_conversa_vencida_leva_os_anexos_que_nao_foram_para_solicitacao(conn: psycopg.Connection) -> None:
    u = _usuario(conn)
    conversa = _conversa(conn, u, "200 days", criada="200 days")
    mensagem = _um(conn, "SELECT id FROM app.mensagem WHERE conversa_id = %s", conversa)
    solicitacao = _solicitacao(conn, u, "recebida", conversa_id=conversa)
    so_do_chat, da_solicitacao, dos_dois = (_arquivo(conn, t) for t in "abc")
    do_acervo = _arquivo(conn, "d", origem="acervo")
    antiga = {"criado_em": _ha(conn, "200 days")}
    apagados = [
        _anexo(conn, u, so_do_chat, mensagem_id=mensagem, **antiga),
        _anexo(conn, u, dos_dois, mensagem_id=mensagem, **antiga),
        _anexo(conn, u, do_acervo, **antiga),  # nunca foi vinculado a nada
    ]
    mantidos = [
        _anexo(conn, u, da_solicitacao, mensagem_id=mensagem, solicitacao_id=solicitacao, **antiga),
        _anexo(conn, u, dos_dois, solicitacao_id=solicitacao, **antiga),
        _anexo(conn, u, _arquivo(conn, "novo", "1 hour")),
    ]

    assert _reter(conn)["conversas"] == {"conversa": 1, "anexo": 3, "arquivo": 1}
    assert not any(_existe(conn, "app.anexo", i) for i in apagados)
    assert all(_existe(conn, "app.anexo", i) for i in mantidos)
    assert not _existe(conn, "bronze.arquivo", so_do_chat)
    assert all(_existe(conn, "bronze.arquivo", i) for i in (da_solicitacao, dos_dois, do_acervo))
    # A solicitação segue inteira, sem o vínculo com a conversa.
    consulta = "SELECT conversa_id IS NULL AND descricao_cifrado = %s FROM app.solicitacao WHERE id = %s"
    assert _um(conn, consulta, PESSOAL.encode(), solicitacao)


def test_arquivo_orfao_e_apagado_so_depois_de_um_dia(conn: psycopg.Connection) -> None:
    velho, recente = _arquivo(conn, "velho", "25 hours"), _arquivo(conn, "recente", "23 hours")
    assert _reter(conn)["conversas"]["arquivo"] == 1
    assert (_existe(conn, "bronze.arquivo", velho), _existe(conn, "bronze.arquivo", recente)) == (False, True)


def test_mensagem_que_chega_durante_a_limpeza_salva_a_conversa(banco: psycopg.Connection) -> None:
    """Outra sessão está gravando uma mensagem: a conversa travada é pulada e depois já não está vencida."""
    with _conectar(banco, autocommit=True) as preparo:
        u = _usuario(preparo)
        conversa = _conversa(preparo, u, "200 days", criada="200 days")
        try:
            with _conectar(banco) as chat, _conectar(banco, autocommit=True) as job:
                job.execute("SET lock_timeout = '5s'")
                _inserir(chat, "app.mensagem", conversa_id=conversa, papel="usuario", conteudo_cifrado=b"oi")
                assert aplicar_retencao(job)[0].contagens["conversa"] == 0
                chat.commit()
                assert aplicar_retencao(job)[0].contagens["conversa"] == 0
            assert _existe(preparo, "app.conversa", conversa)
        finally:
            preparo.execute("DELETE FROM app.usuario WHERE id = %s", (u,))


class _ConexaoComMensagemNova(psycopg.Connection):
    """Grava uma mensagem em cada conversa como se ela chegasse durante a busca que trava."""

    def execute(self, query: object, params: object = None, **kw: object) -> psycopg.Cursor:
        cursor = super().execute(query, params, **kw)
        if "SKIP LOCKED" in str(query):
            super().execute(
                "INSERT INTO app.mensagem (conversa_id, papel, conteudo_cifrado)"
                " SELECT id, 'usuario', 'oi' FROM app.conversa"
            )
        return cursor


def test_conversa_e_conferida_de_novo_depois_da_trava(banco: psycopg.Connection) -> None:
    with _ConexaoComMensagemNova.connect(banco.info.dsn, password=banco.info.password) as c:
        conversa = _conversa(c, _usuario(c), "200 days", criada="200 days")
        assert _reter(c)["conversas"]["conversa"] == 0
        assert _existe(c, "app.conversa", conversa)
        c.rollback()


def test_arquivo_de_anexo_que_virou_documento_do_acervo_fica(conn: psycopg.Connection) -> None:
    compartilhado, orfao = _arquivo(conn, "norma"), _arquivo(conn, "orfao")
    execucao = _inserir(conn, "silver.execucao_pipeline", pipeline="teste")
    _inserir(
        conn,
        "silver.documento",
        id="SEP07-DOC-001",
        titulo="Norma fictícia",
        orgao="Órgão fictício",
        tipo="lei",
        formato="pdf",
        url="https://exemplo.invalid/norma",
        data_acesso="2026-11-01",
        situacao="vigente",
        servicos=["SEP07"],
        finalidade="teste",
        confiabilidade="oficial_primaria",
        id_execucao=execucao,
    )
    _inserir(
        conn,
        "silver.documento_versao",
        documento_id="SEP07-DOC-001",
        versao=1,
        arquivo_id=compartilhado,
        url_final="https://exemplo.invalid/norma.pdf",
        status_extracao="extraido",
        id_execucao=execucao,
        baixado_em="2026-11-02T02:00Z",
    )
    assert _reter(conn)["conversas"]["arquivo"] == 1
    assert _existe(conn, "bronze.arquivo", compartilhado)
    assert not _existe(conn, "bronze.arquivo", orfao)


def test_arquivo_reutilizado_durante_a_limpeza_fica(
    banco: psycopg.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    """Outra sessão está anexando o mesmo arquivo: a limpeza espera, não apaga e avisa no log."""
    with _conectar(banco, autocommit=True) as preparo:
        u, arquivo = _usuario(preparo), _arquivo(preparo, "reutilizado")
        contagens: list[dict[str, int]] = []
        try:
            with _conectar(banco) as envio, _conectar(banco, autocommit=True) as job:
                _anexo(envio, u, arquivo)
                limpeza = threading.Thread(
                    target=lambda: contagens.append(aplicar_retencao(job)[0].contagens), daemon=True
                )
                limpeza.start()
                prazo = time.monotonic() + 10
                while not _um(preparo, "SELECT cardinality(pg_blocking_pids(%s))", job.info.backend_pid):
                    assert time.monotonic() < prazo, "a limpeza não esperou o envio"
                    time.sleep(0.02)
                envio.commit()
                limpeza.join(10)
            assert contagens == [{"conversa": 0, "anexo": 0, "arquivo": 0}]
            assert _existe(preparo, "bronze.arquivo", arquivo)
            assert "arquivo_reutilizado_durante_a_limpeza" in caplog.text
        finally:
            preparo.execute("DELETE FROM app.anexo WHERE usuario_id = %s", (u,))
            preparo.execute("DELETE FROM bronze.arquivo WHERE id = %s", (arquivo,))
            preparo.execute("DELETE FROM app.usuario WHERE id = %s", (u,))


# ---------------------------------------------------------------- retenção: códigos, logs e auditoria


def test_codigos_por_email_vencem_em_90_dias(conn: psycopg.Connection) -> None:
    u = _usuario(conn)
    vencido, no_prazo = (
        _inserir(
            conn,
            "app.otp",
            usuario_id=u,
            finalidade="2fa",
            codigo_hmac="x",
            criado_em=_ha(conn, idade),
            expira_em=_ha(conn, "89 days"),
        )
        for idade in ("91 days", "90 days")
    )
    assert _reter(conn)["otp"] == {"otp": 1, "convite": 0, "convite_expirado": 0}
    assert (_existe(conn, "app.otp", vencido), _existe(conn, "app.otp", no_prazo)) == (False, True)


def test_convite_vence_90_dias_depois_do_fim_da_validade(conn: psycopg.Connection) -> None:
    u = _usuario(conn)

    def convite(expira: str) -> uuid.UUID:
        inicio = _ha(conn, f"{expira} 72 hours")
        return _convite(conn, u, criado_em=inicio, enviado_em=inicio, expira_em=_ha(conn, expira))

    vencido, no_limite, expirado = convite("90 days 1 minute"), convite("90 days"), convite("0 days")
    valido = _convite(conn, u)
    assert _reter(conn)["otp"] == {"otp": 0, "convite": 1, "convite_expirado": 2}
    assert not _existe(conn, "app.convite", vencido)
    situacoes = dict(conn.execute("SELECT id, situacao FROM app.convite").fetchall())
    assert situacoes == {no_limite: "expirado", expirado: "expirado", valido: "pendente"}


def test_relato_perde_so_o_codigo_de_suporte_em_90_dias(conn: psycopg.Connection) -> None:
    antigo, recente = (
        _inserir(
            conn,
            "app.relato_acessibilidade",
            texto_cifrado=b"relato",
            pagina="S08",
            codigo_suporte=uuid.uuid4(),
            recebido_em=_ha(conn, idade),
        )
        for idade in ("91 days", "90 days")
    )
    assert _reter(conn)["logs_tecnicos"]["relato_acessibilidade"] == 1
    consulta = "SELECT codigo_suporte IS NULL FROM app.relato_acessibilidade WHERE id = %s"
    assert (_um(conn, consulta, antigo), _um(conn, consulta, recente)) == (True, False)


def test_logs_tecnicos_vencem_em_90_dias_e_sessao_em_uso_fica(conn: psycopg.Connection) -> None:
    u = _usuario(conn)

    def sessao(criada: str, token_expira: str, revogada: str | None = None) -> uuid.UUID:
        criado_em = _ha(conn, criada)
        revogado_em = _ha(conn, revogada) if revogada else None
        id_ = _inserir(conn, "app.sessao", usuario_id=u, criado_em=criado_em, revogado_em=revogado_em)
        _inserir(
            conn,
            "app.refresh_token",
            "hash",
            hash=uuid.uuid4().hex,
            sessao_id=id_,
            criado_em=criado_em,
            expira_em=_ha(conn, token_expira),
        )
        return id_

    sessoes = {
        "abandonada": sessao("100 days", "93 days"),
        "revogada": sessao("200 days", "80 days", "91 days"),
        "antiga em uso": sessao("200 days", "-7 days"),
        "recente": sessao("10 days", "3 days"),
        "revogada ha pouco": sessao("200 days", "193 days", "89 days"),
    }
    for idade in ("91 days", "89 days"):
        em = _ha(conn, idade)
        _inserir(conn, "app.limite_requisicao", "chave", chave=f"login:{idade}", janela_inicio=em)
        _inserir(
            conn,
            "app.idempotencia",
            "chave",
            usuario_id=u,
            operacao="solicitacoes_criar",
            chave=idade,
            corpo_hash="x",
            criado_em=em,
        )
    antiga, nova = (_execucao(conn, "chat", None, idade) for idade in ("91 days", "89 days"))

    assert _reter(conn)["logs_tecnicos"] == {
        "refresh_token": 2,
        "sessao": 2,
        "limite_requisicao": 1,
        "idempotencia": 1,
        "chamada_ferramenta": 1,
        "execucao_agente": 1,
        "relato_acessibilidade": 0,
    }
    ficaram = [nome for nome, id_ in sessoes.items() if _existe(conn, "app.sessao", id_)]
    assert ficaram == ["antiga em uso", "recente", "revogada ha pouco"]
    consulta = (
        "SELECT e.erro, f.entrada ->> 'pergunta', f.saida ->> 'texto', f.ferramenta"
        " FROM audit.execucao_agente e JOIN audit.chamada_ferramenta f ON f.execucao_id = e.id"
        " WHERE e.id = %s"
    )
    assert conn.execute(consulta, (antiga,)).fetchone() == (None, None, None, "buscar_acervo")
    assert conn.execute(consulta, (nova,)).fetchone() == (ERRO, PESSOAL, PESSOAL, "buscar_acervo")


def _evento(c: psycopg.Connection, **trocas: object) -> None:
    """Primeiro evento da cadeia de auditoria."""
    evento = {
        "sequencia": 1,
        "tipo": "auth.login",
        "entidade": "usuario",
        "entidade_id": None,
        "ator_id": None,
        "ator_papel": "sistema",
        "dados": {},
        "correlation_id": None,
        "ocorrido_em": _ha(c, "0 days").isoformat(),
    } | trocas
    canonico, zeros = json.dumps(evento), "0" * 64
    _inserir(
        c,
        "audit.evento",
        "sequencia",
        **(evento | {"dados": Jsonb({})}),
        canonico=canonico,
        hash_anterior=zeros,
        hash=hashlib.sha256((zeros + canonico).encode()).hexdigest(),
    )


def test_auditoria_vencida_so_e_contada(conn: psycopg.Connection) -> None:
    """Apagar quebraria a cadeia de hash, então o job só avisa quantos eventos venceram."""
    _evento(conn, ocorrido_em=_ha(conn, "1826 days").isoformat())
    assert _reter(conn)["auditoria"] == {"evento_vencido_nao_apagado": 1}
    assert _um(conn, "SELECT count(*) FROM audit.evento") == 1


# ---------------------------------------------------------------- retenção: execução


def test_repetir_a_retencao_nao_muda_nada(conn: psycopg.Connection) -> None:
    u = _usuario(conn)
    _conversa(conn, u, "200 days", criada="200 days")
    _execucao(conn, "chat", None, "91 days")
    assert sum(sum(c.values()) for c in _reter(conn).values()) == 3
    assert sum(sum(c.values()) for c in _reter(conn).values()) == 0


def test_erro_numa_categoria_nao_impede_as_outras_nem_vaza_a_mensagem(
    conn: psycopg.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    u = _usuario(conn)
    conversa = _conversa(conn, u, "200 days", criada="200 days")
    _execucao(conn, "chat", None, "91 days")
    conn.execute(
        "CREATE FUNCTION app.falhar() RETURNS trigger LANGUAGE plpgsql AS"
        f" $$BEGIN RAISE EXCEPTION '{PESSOAL}'; END$$"
    )
    conn.execute(
        "CREATE TRIGGER falhar BEFORE DELETE ON app.conversa FOR EACH ROW EXECUTE FUNCTION app.falhar()"
    )
    with caplog.at_level(logging.INFO, logger="seplag_ia.dados.retencao"):
        resultados = {r.categoria: r for r in aplicar_retencao(conn)}
    situacoes = {"conversas": "erro", "otp": "ok", "logs_tecnicos": "ok", "auditoria": "ok"}
    assert {c: r.status for c, r in resultados.items()} == situacoes
    assert (resultados["conversas"].erro, resultados["conversas"].contagens) == ("RaiseException", {})
    assert resultados["logs_tecnicos"].contagens["chamada_ferramenta"] == 1
    assert _existe(conn, "app.conversa", conversa)
    assert len(caplog.records) == 4
    assert PESSOAL not in json.dumps([r.__dict__ for r in caplog.records], default=str)


def test_texto_da_ferramenta_so_pode_ser_apagado(conn: psycopg.Connection) -> None:
    execucao = _execucao(conn, "chat", None)
    conn.execute("SET LOCAL ROLE seplag_app")
    comando = "UPDATE audit.chamada_ferramenta SET {} WHERE execucao_id = %s"
    for mudanca in ("entrada = '[]'", "saida = '{}'", "entrada = NULL, saida = '{}'", "status = 'erro'"):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(comando.replace("{}", mudanca, 1), (execucao,))
    conn.execute(comando.replace("{}", "entrada = NULL", 1), (execucao,))


# ---------------------------------------------------------------- anonimização


@pytest.fixture
def titular(conn: psycopg.Connection) -> SimpleNamespace:
    """Conta com dado pessoal em tudo que pode ter, e uma conta da equipe ligada às solicitações dela."""
    t = SimpleNamespace(id=_usuario(conn), equipe=_inserir(conn, "app.usuario", nome_exibicao="Equipe"))
    t.conversa = _conversa(conn, t.id, "1 day", criada="1 day")
    mensagem = _um(conn, "SELECT id FROM app.mensagem WHERE conversa_id = %s", t.conversa)
    _inserir(
        conn,
        "app.feedback",
        "mensagem_id",
        mensagem_id=mensagem,
        avaliacao="negativo",
        comentario_cifrado=PESSOAL.encode(),
    )
    _execucao(conn, "chat", mensagem)
    _execucao(conn, "chat", t.conversa)
    t.solicitacoes = [
        _solicitacao(conn, t.id, situacao, conversa_id=t.conversa)
        for situacao in ("respondida", "cancelada", "cancelada_por_decurso")
    ]
    _anexo(conn, t.id, _arquivo(conn, "recente", "1 minute"), solicitacao_id=t.solicitacoes[0])
    _anexo(conn, t.id, _arquivo(conn, "do chat", "1 minute"), mensagem_id=mensagem)
    _anexo(conn, t.equipe, _arquivo(conn, "da equipe", "1 minute"), solicitacao_id=t.solicitacoes[0])
    for destinatario in (t.id, t.equipe):
        _inserir(
            conn,
            "app.notificacao",
            usuario_id=destinatario,
            tipo="resposta_aprovada",
            solicitacao_id=t.solicitacoes[0],
            titulo="Resposta pronta",
            texto=PESSOAL,
            email_erro=ERRO,
        )
    expira_em = _ha(conn, "-10 minutes")
    _inserir(conn, "app.otp", usuario_id=t.id, finalidade="2fa", codigo_hmac=PESSOAL, expira_em=expira_em)
    _inserir(conn, "app.sessao", usuario_id=t.id)
    _inserir(conn, "app.usuario_papel", "papel", usuario_id=t.id, papel="solicitante")
    _inserir(conn, "app.consentimento", usuario_id=t.id, tipo="termo_uso", versao="1.0")
    aviso = {"tipo": "resposta_aprovada", "enviar_email": False}
    _inserir(conn, "app.preferencia_notificacao", "tipo", usuario_id=t.id, **aviso)
    _inserir(conn, "app.preferencia_acessibilidade", "usuario_id", usuario_id=t.id, tamanho_texto="grande")
    # Um convite aceito, ligado à conta, e outro que só tem o mesmo e-mail.
    aceito = _convite(conn, t.equipe)
    conn.execute("UPDATE app.convite SET situacao = 'aceito', usuario_id = %s WHERE id = %s", (t.id, aceito))
    _convite(conn, t.equipe, email_hmac=_um(conn, "SELECT email_hmac FROM app.usuario WHERE id = %s", t.id))
    # Relatos com o código de um erro que ficou nos registros do titular, e um de outra pessoa.
    t.codigos = [uuid.uuid4() for _ in range(4)]
    _evento(conn, ator_id=str(t.id), correlation_id=str(t.codigos[0]))
    _inserir(
        conn,
        "audit.execucao_agente",
        alvo="chat",
        alvo_id=mensagem,
        correlation_id=str(t.codigos[1]),
    )
    _inserir(
        conn,
        "app.historico_situacao",
        solicitacao_id=t.solicitacoes[0],
        de="recebida",
        para="em_processamento",
        ator_papel="sistema",
        correlation_id=str(t.codigos[2]),
    )
    for codigo in t.codigos:
        relato = {"texto_cifrado": b"relato", "pagina": "S08", "codigo_suporte": codigo}
        _inserir(conn, "app.relato_acessibilidade", **relato)
    chave = {"operacao": "solicitacoes_criar", "chave": PESSOAL, "corpo_hash": PESSOAL}
    _inserir(conn, "app.idempotencia", "chave", usuario_id=t.id, **chave)
    return t


def _onde_aparece(c: psycopg.Connection, texto: str) -> list[str]:
    """Tabelas de qualquer schema do projeto em que o texto aparece (em claro ou em bytea)."""
    tabelas = c.execute(
        "SELECT table_schema, table_name FROM information_schema.tables WHERE table_type = 'BASE TABLE'"
        " AND table_schema NOT IN ('pg_catalog', 'information_schema') ORDER BY 1, 2"
    ).fetchall()
    padroes = [f"%{texto}%", f"%{texto.encode().hex()}%"]
    return [
        ".".join(tabela)
        for tabela in tabelas
        if c.execute(
            sql.SQL("SELECT 1 FROM {} x WHERE to_jsonb(x)::text LIKE ANY(%s) LIMIT 1").format(
                sql.Identifier(*tabela)
            ),
            (padroes,),
        ).fetchone()
    ]


def _anonimizar(c: psycopg.Connection, usuario: uuid.UUID) -> dict[str, int]:
    c.execute("SET LOCAL ROLE seplag_app")
    contagens = anonimizar_titular(c, usuario, CIFRADO)
    c.execute("RESET ROLE")
    return contagens


def test_nenhum_dado_do_titular_sobra(conn: psycopg.Connection, titular: SimpleNamespace) -> None:
    conn.execute("SELECT gold.carregar()")
    assert len(_onde_aparece(conn, PESSOAL)) == 16  # o cenário cobre as tabelas do inventário
    _anonimizar(conn, titular.id)
    assert _onde_aparece(conn, PESSOAL) == []
    for tabela in ("preferencia_notificacao", "preferencia_acessibilidade", "convite"):
        assert _um(conn, f"SELECT count(*) FROM app.{tabela}") == 0
    # Nenhum relato leva mais ao titular, e o de outra pessoa continua com o código.
    codigos = conn.execute(
        "SELECT codigo_suporte FROM app.relato_acessibilidade WHERE codigo_suporte IS NOT NULL"
    )
    assert codigos.fetchall() == [(titular.codigos[3],)]
    conn.execute("SELECT gold.carregar()")
    assert _onde_aparece(conn, str(titular.conversa)) == ["audit.execucao_agente"]


def test_anonimizacao_preserva_o_que_o_orgao_precisa(
    conn: psycopg.Connection, titular: SimpleNamespace
) -> None:
    preservado = (
        "SELECT (SELECT jsonb_agg(to_jsonb(h) - 'motivo' ORDER BY h.id) FROM app.historico_situacao h),"
        " (SELECT jsonb_agg(to_jsonb(r) - 'justificativa' ORDER BY r.id) FROM app.revisao r),"
        " (SELECT jsonb_agg(jsonb_build_array(s.protocolo, s.servico_codigo, s.situacao, s.criado_em)"
        " ORDER BY s.protocolo) FROM app.solicitacao s),"
        " (SELECT jsonb_agg(to_jsonb(c)) FROM app.consentimento c),"
        " (SELECT jsonb_agg(to_jsonb(d) - 'conteudo' ORDER BY d.id) FROM app.dicionario_resposta d),"
        " (SELECT count(*) FROM audit.chamada_ferramenta)"
    )
    antes = conn.execute(preservado).fetchone()
    contagens = _anonimizar(conn, titular.id)
    assert conn.execute(preservado).fetchone() == antes
    assert min(contagens.values()) >= 1, contagens  # o cenário exercita todos os comandos
    conta = "SELECT nome_exibicao, status, anonimizado_em IS NOT NULL FROM app.usuario WHERE id = %s"
    assert conn.execute(conta, (titular.id,)).fetchone() == (NOME_REMOVIDO, "desativado", True)
    assert _um(conn, "SELECT count(*) FROM app.solicitacao WHERE descricao_cifrado = %s", CIFRADO) == 3
    textos = {t for (t,) in conn.execute("SELECT motivo FROM app.historico_situacao")}
    textos |= {t for (t,) in conn.execute("SELECT justificativa FROM app.revisao")}
    assert textos == {None, TEXTO_REMOVIDO}  # o que era nulo continua nulo
    assert _um(conn, "SELECT count(*) FROM app.notificacao") == 1  # a da equipe


def test_anonimizacao_nao_quebra_as_regras_de_qualidade(
    conn: psycopg.Connection, titular: SimpleNamespace
) -> None:
    def medir() -> list[tuple]:
        conn.execute("SELECT qualidade.avaliar()")
        return conn.execute("SELECT codigo, situacao, falhas FROM qualidade.vw_t5 ORDER BY 1").fetchall()

    antes = medir()
    assert antes
    _anonimizar(conn, titular.id)
    assert medir() == antes


def test_outra_conta_nao_e_afetada(conn: psycopg.Connection, titular: SimpleNamespace) -> None:
    outra = _usuario(conn)
    conversa = _conversa(conn, outra, "1 day", criada="1 day")
    solicitacao = _solicitacao(conn, outra, "respondida", conversa_id=conversa)
    compartilhado = _um(conn, "SELECT arquivo_id FROM app.anexo WHERE usuario_id = %s LIMIT 1", titular.id)
    _anexo(conn, outra, compartilhado, solicitacao_id=solicitacao)
    # Um servidor que pede a exclusão da conta não leva o que anexou ao pedido de outra pessoa.
    _anexo(conn, titular.id, _arquivo(conn, "do servidor"), solicitacao_id=solicitacao)
    _inserir(
        conn,
        "app.preferencia_notificacao",
        "tipo",
        usuario_id=outra,
        tipo="minuta_sla_d2",
        enviar_email=False,
    )
    _inserir(conn, "app.preferencia_acessibilidade", "usuario_id", usuario_id=outra)
    convite = _convite(conn, titular.id)  # convidado pelo titular, para outra pessoa
    consultas = {
        "app.usuario": ("id", outra),
        "app.preferencia_notificacao": ("usuario_id", outra),
        "app.preferencia_acessibilidade": ("usuario_id", outra),
        "app.convite": ("id", convite),
        "app.conversa": ("id", conversa),
        "app.mensagem": ("conversa_id", conversa),
        "app.solicitacao": ("id", solicitacao),
        "app.historico_situacao": ("solicitacao_id", solicitacao),
        "app.dicionario_resposta": ("solicitacao_id", solicitacao),
        "app.pedido_complementacao": ("solicitacao_id", solicitacao),
        "app.revisao": ("revisor_id", outra),
        "audit.execucao_agente": ("alvo_id", solicitacao),
        "app.anexo": ("solicitacao_id", solicitacao),
        "bronze.arquivo": ("id", compartilhado),
    }

    def retrato() -> list[object]:
        return [
            _um(
                conn,
                f"SELECT jsonb_agg(to_jsonb(t) ORDER BY t::text) FROM {tabela} t WHERE {coluna} = %s",
                valor,
            )
            for tabela, (coluna, valor) in consultas.items()
        ]

    antes = retrato()
    assert None not in antes
    _anonimizar(conn, titular.id)
    assert retrato() == antes


def test_anonimizacao_apaga_so_as_etapas_do_titular(
    conn: psycopg.Connection, titular: SimpleNamespace
) -> None:
    # Ainda em andamento: é quando a saída, que pode ter texto de anexo, está guardada.
    outra = _solicitacao(conn, _usuario(conn), "recebida")
    etapas = "SELECT * FROM app.processamento_etapa WHERE solicitacao_id = ANY(%s)"
    da_outra = conn.execute(etapas, ([outra],)).fetchall()
    assert len(da_outra) == 1
    assert PESSOAL.encode() in da_outra[0]
    assert len(conn.execute(etapas, (titular.solicitacoes,)).fetchall()) == 3
    assert _anonimizar(conn, titular.id)["processamento_etapa"] == 3
    assert conn.execute(etapas, (titular.solicitacoes,)).fetchall() == []
    assert conn.execute(etapas, ([outra],)).fetchall() == da_outra


def test_anonimizacao_espera_o_workflow_sem_deadlock(banco: psycopg.Connection) -> None:
    """O workflow ainda grava etapas de uma solicitação já cancelada: a exclusão espera e apaga todas."""
    with _conectar(banco, autocommit=True) as preparo:
        u = _usuario(preparo)
        solicitacao = _inserir(
            preparo,
            "app.solicitacao",
            usuario_id=u,
            servico_codigo="SEP07",
            descricao_cifrado=PESSOAL.encode(),
            idempotency_key=str(uuid.uuid4()),
        )
        contagens: list[dict[str, int]] = []
        try:
            _etapa(preparo, solicitacao)
            for passo in CAMINHOS["cancelada"]:
                preparo.execute(
                    "UPDATE app.solicitacao SET situacao = %s WHERE id = %s", (passo, solicitacao)
                )
            with _conectar(banco) as workflow, _conectar(banco, autocommit=True) as api:
                _etapa(workflow, solicitacao, "minuta")
                exclusao = threading.Thread(
                    target=lambda: contagens.append(anonimizar_titular(api, u, CIFRADO)), daemon=True
                )
                exclusao.start()
                prazo = time.monotonic() + 10
                while not _um(preparo, "SELECT cardinality(pg_blocking_pids(%s))", api.info.backend_pid):
                    assert time.monotonic() < prazo, "a exclusão não esperou o workflow"
                    time.sleep(0.02)
                _etapa(workflow, solicitacao)  # refaz a etapa que a exclusão vai apagar
                workflow.commit()
                exclusao.join(10)
            assert [c["processamento_etapa"] for c in contagens] == [2]
        finally:
            preparo.execute("DELETE FROM app.solicitacao WHERE id = %s", (solicitacao,))
            preparo.execute("DELETE FROM app.usuario WHERE id = %s", (u,))


def test_resposta_de_conta_ativa_nao_pode_ser_removida(
    conn: psycopg.Connection, titular: SimpleNamespace
) -> None:
    """Nem pela função, nem por UPDATE: a aplicação só remove respostas na anonimização."""
    conn.execute("SET LOCAL ROLE seplag_app")
    with pytest.raises(errors.CheckViolation), conn.transaction():
        conn.execute("SELECT app.remover_respostas_do_titular(%s)", (titular.id,))
    with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
        conn.execute("UPDATE app.dicionario_resposta SET conteudo = '{\"removido\": true}'")


def test_remover_respostas_recusa_solicitacao_em_andamento(
    conn: psycopg.Connection, titular: SimpleNamespace
) -> None:
    _anonimizar(conn, titular.id)
    _solicitacao(conn, titular.id, "recebida")
    with pytest.raises(errors.CheckViolation, match="em andamento"), conn.transaction():
        conn.execute("SELECT app.remover_respostas_do_titular(%s)", (titular.id,))


def test_so_a_aplicacao_pode_remover_respostas(conn: psycopg.Connection) -> None:
    consulta = "SELECT has_function_privilege(%s, 'app.remover_respostas_do_titular(uuid)', 'EXECUTE')"
    # pg_monitor é um papel comum do Postgres: só teria o direito se ele fosse de todos.
    assert (_um(conn, consulta, "seplag_app"), _um(conn, consulta, "pg_monitor")) == (True, False)


def test_anonimizar_recusa_solicitacao_em_andamento(
    conn: psycopg.Connection, titular: SimpleNamespace
) -> None:
    _solicitacao(conn, titular.id, "recebida")
    antes = _onde_aparece(conn, PESSOAL)
    with pytest.raises(Conflito):
        anonimizar_titular(conn, titular.id, CIFRADO)
    assert _onde_aparece(conn, PESSOAL) == antes


def test_anonimizar_de_novo_nao_faz_nada_e_conta_inexistente_da_erro(
    conn: psycopg.Connection, titular: SimpleNamespace
) -> None:
    assert _anonimizar(conn, titular.id)
    assert _anonimizar(conn, titular.id) == {}
    with pytest.raises(NaoEncontrado):
        anonimizar_titular(conn, uuid.uuid4(), CIFRADO)


# ---------------------------------------------------------------- exclusão de uma conversa


def test_excluir_conversa_limpa_o_que_ela_deixou(conn: psycopg.Connection) -> None:
    u = _usuario(conn)
    apagada, outra = (_conversa(conn, u, "1 day", criada="1 day") for _ in range(2))
    solicitacao = _solicitacao(conn, u, "recebida", conversa_id=apagada)
    execucoes, anexos = {}, {}
    for conversa in (apagada, outra):
        mensagem = _um(conn, "SELECT id FROM app.mensagem WHERE conversa_id = %s", conversa)
        execucoes[conversa] = [
            _execucao(conn, "chat", mensagem),
            _execucao(conn, "chat", conversa),
        ]
        arquivo = _arquivo(conn, str(conversa), "1 minute")
        anexos[conversa] = (_anexo(conn, u, arquivo, mensagem_id=mensagem), arquivo)
    mensagem = _um(conn, "SELECT id FROM app.mensagem WHERE conversa_id = %s", apagada)
    da_solicitacao = _anexo(
        conn, u, _arquivo(conn, "pedido"), mensagem_id=mensagem, solicitacao_id=solicitacao
    )

    conn.execute("SET LOCAL ROLE seplag_app")
    excluir_conversa(conn, u, apagada)
    conn.execute("RESET ROLE")

    textos = (
        "SELECT count(*) FROM audit.execucao_agente e JOIN audit.chamada_ferramenta f ON f.execucao_id = e.id"
        " WHERE e.id = ANY(%s) AND num_nonnulls(e.erro, f.entrada, f.saida) > 0"
    )
    for conversa, sobra in ((apagada, False), (outra, True)):
        assert _existe(conn, "app.conversa", conversa) == sobra
        assert _um(conn, textos, execucoes[conversa]) == (2 if sobra else 0)
        assert _existe(conn, "app.anexo", anexos[conversa][0]) == sobra
        assert _existe(conn, "bronze.arquivo", anexos[conversa][1]) == sobra
    assert _existe(conn, "app.anexo", da_solicitacao)


def test_excluir_conversa_de_outra_pessoa_da_nao_encontrado(conn: psycopg.Connection) -> None:
    conversa = _conversa(conn, _usuario(conn), "1 day", criada="1 day")
    with pytest.raises(NaoEncontrado):
        excluir_conversa(conn, _usuario(conn), conversa)
    assert _existe(conn, "app.conversa", conversa)


# ---------------------------------------------------------------- inventário


def test_toda_coluna_de_texto_esta_classificada_no_inventario(banco: psycopg.Connection) -> None:
    """Coluna nova de texto, JSON ou binário falha aqui até entrar numa das duas listas do inventário.

    Colunas de domínio (situações, códigos de serviço e de papel) têm lista fechada de valores.
    """
    colunas = {
        linha[0]
        for linha in banco.execute(
            "SELECT c.table_schema || '.' || c.table_name || '.' || c.column_name"
            " FROM information_schema.columns c"
            " JOIN information_schema.tables t USING (table_schema, table_name)"
            " WHERE t.table_type = 'BASE TABLE' AND c.domain_name IS NULL"
            " AND c.udt_name IN ('text', 'varchar', 'json', 'jsonb', 'bytea', '_text')"
            " AND c.table_schema NOT IN ('public', 'gold', 'pg_catalog', 'information_schema')"
        )
    }
    com_dado, sem_dado = INVENTARIO.read_text(encoding="utf-8").split("## Colunas sem dado pessoal")
    com, sem = (
        {
            f"{tabela}.{coluna}"
            for tabela, lista in re.findall(r"^\| `(\w+\.\w+)` \| ((?:`\w+`(?:, )?)+) \|", parte, re.M)
            for coluna in re.findall(r"`(\w+)`", lista)
        }
        for parte in (com_dado, sem_dado)
    )
    assert com & sem == set()
    assert com | sem == colunas, {"faltam": colunas - com - sem, "sobram": (com | sem) - colunas}


def test_inventario_traz_os_prazos_em_vigor() -> None:
    texto = INVENTARIO.read_text(encoding="utf-8")
    regras = json.loads((RAIZ / "config" / "dominio" / "retencao.json").read_text(encoding="utf-8"))["regras"]
    for regra in regras:
        assert f"| `{regra['categoria']}` | {regra['prazo_dias']} dias |" in texto
