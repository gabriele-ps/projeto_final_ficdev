"""Testes da carga do acervo (#42) num banco descartável, sem rede.

Lotes, documentos e trechos são FICTÍCIOS: não descrevem regra alguma da SEPLAG-MT.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import re
import sys
import threading
import time
import uuid
import zipfile
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import openpyxl
import psycopg
import pymupdf
import pytest
from psycopg import sql

from seplag_ia.dados.pipelines.acervo import carga, download, extracao
from seplag_ia.dados.pipelines.acervo.modelos import ArquivoBaixado, ErroAcervo, Pagina, TextoExtraido

pytestmark = pytest.mark.integration

RAIZ = Path(__file__).resolve().parents[2]
DOC, DOC2 = "SEP07-DOC-001", "SEP07-DOC-002"
FATO, FATO2 = "SEP07-FATO-001", "SEP07-FATO-002"
URL, URL2 = "https://ficticio.example/1.pdf", "https://ficticio.example/2"
TRECHO = "o servidor imaginário deve entregar o formulário azul em até 10 dias corridos"
TRECHO2 = "a biblioteca inventada abre somente nas manhãs de terça para leitores cadastrados"
TEXTO = f"[DOCUMENTO FICTÍCIO] Art. 1º Neste teste, {TRECHO}, contados do pedido."
TEXTO2 = f"[DOCUMENTO FICTÍCIO] Neste teste, {TRECHO2}."
# Página HTML com menos de 100 letras e números é recusada.
COMPLEMENTO = "Parágrafo inventado para a página fictícia ter o tamanho de uma com conteúdo de verdade."


def _importar(nome: str) -> Any:
    """Importa um módulo de scripts/, que não faz parte do pacote."""
    if nome not in sys.modules:
        spec = importlib.util.spec_from_file_location(nome, RAIZ / "scripts" / f"{nome}.py")
        sys.modules[nome] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[nome])
    return sys.modules[nome]


migrate = _importar("migrate")
_importar("validar_acervo")
ingerir = _importar("ingerir_acervo")


def _sem_banco(motivo: str) -> None:
    """No CI, banco inacessível é falha; local, é skip."""
    if os.environ.get("CI"):
        pytest.fail(motivo)
    pytest.skip(motivo)


@pytest.fixture(scope="module")
def url_banco() -> Iterator[str]:
    """Banco descartável com todas as migrações do repositório aplicadas."""
    if not os.environ.get("DATABASE_URL"):
        _sem_banco("DATABASE_URL não definida")
    base = migrate.normalizar_url(os.environ["DATABASE_URL"])
    try:
        admin = psycopg.connect(base, autocommit=True, connect_timeout=5)
    except psycopg.Error as erro:
        _sem_banco(f"Postgres inacessível: {type(erro).__name__}")
    nome = f"seplag_acervo_{uuid.uuid4().hex[:10]}"
    try:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(nome)))
        try:
            url = psycopg.conninfo.make_conninfo(base, dbname=nome)
            with psycopg.connect(url, autocommit=True) as conn:
                assert migrate.executar(conn, RAIZ / "db" / "migrations") == 0
            yield url
        finally:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(nome)))
    finally:
        admin.close()


class Cenario:
    """Um lote com dois documentos e dois fatos, e uma "internet" em memória.

    ``sites`` leva a URL às páginas do documento ou à exceção que o download ou a extração deve levantar.
    """

    def __init__(self, conn: psycopg.Connection, pasta: Path) -> None:
        self.conn = conn
        self.caminho = pasta / "SEP07.json"
        self.sites: dict[str, list[str] | Exception] = {URL: [TEXTO], URL2: [TEXTO2]}
        self.baixadas: list[str] = []
        self.extraidos = 0
        self.erros_do_lote: list[str] = []
        self.lote: dict[str, Any] = {
            "lote": "SEP07",
            "documentos": [
                _documento(DOC, "https://ficticio.example/pagina", URL),
                _documento(DOC2, URL2, None),
            ],
            "fatos": [_fato(FATO, DOC, TRECHO), _fato(FATO2, DOC2, TRECHO2)],
        }

    def rodar(self) -> carga.Resumo:
        self.caminho.write_text(json.dumps(self.lote, ensure_ascii=False), encoding="utf-8")
        return carga.executar(
            self.conn, [self.caminho], validar=self._validar, baixar=self._baixar, extrair=self._extrair
        )

    def _validar(self, caminho: Path) -> list[str]:
        return self.erros_do_lote if caminho == self.caminho else ["lote fictício inválido"]

    def _baixar(self, url: str) -> ArquivoBaixado:
        assert self.conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
        self.baixadas.append(url)
        site = self.sites[url]
        if isinstance(site, Exception) and getattr(site, "etapa", "download") == "download":
            raise site
        conteudo = (repr(site) if isinstance(site, Exception) else "\f".join(site)).encode()
        return ArquivoBaixado(conteudo, "application/pdf", hashlib.sha256(conteudo).hexdigest(), url)

    def _extrair(self, conteudo: bytes, mime: str) -> TextoExtraido:
        assert self.conn.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
        self.extraidos += 1
        for site in self.sites.values():
            if isinstance(site, Exception) and repr(site).encode() == conteudo:
                raise site
        paginas = conteudo.decode().split("\f")
        return TextoExtraido(tuple(Pagina(i, t) for i, t in enumerate(paginas, 1)), "falso@1")

    def autorizar(self) -> None:
        self.conn.execute(
            "WITH u AS (INSERT INTO app.usuario (nome_exibicao) VALUES ('Curador Fictício') RETURNING id)"
            " UPDATE silver.documento d SET autorizado = true, autorizado_por = u.id, autorizado_em = now(),"
            " versao_autorizada_id = v.id FROM u, silver.documento_versao v"
            " WHERE v.documento_id = d.id AND v.ativa"
        )

    def autorizados(self) -> list[str]:
        return [r[0] for r in self.ler("SELECT id FROM silver.documento WHERE autorizado ORDER BY id")]

    def ler(self, consulta: str, *parametros: object) -> list[tuple]:
        return self.conn.execute(consulta, parametros).fetchall()

    def versoes(self, doc: str = DOC) -> list[tuple]:
        return self.ler(
            "SELECT versao, ativa, status_extracao FROM silver.documento_versao"
            " WHERE documento_id = %s ORDER BY versao",
            doc,
        )

    def fato(self, id_: str = FATO) -> tuple:
        return self.ler(
            "SELECT verificado, similaridade::float, pagina_encontrada FROM silver.fato WHERE id = %s", id_
        )[0]

    def pendentes(self) -> list[tuple]:
        return self.ler(
            "SELECT etapa, referencia, motivo, ocorrencias FROM quarentena.registro"
            " WHERE resolvido_em IS NULL ORDER BY etapa, referencia, motivo"
        )


def _documento(id_: str, url: str, url_arquivo: str | None) -> dict[str, Any]:
    return {
        "id": id_,
        "titulo": f"Documento fictício {id_}",
        "orgao": "Órgão Fictício",
        "tipo": "manual",
        "formato": "HTML",
        "url": url,
        "url_arquivo": url_arquivo,
        "data_acesso": "2026-12-01",
        "vigencia": {"situacao": "vigente"},
        "servicos_relacionados": ["SEP07"],
        "finalidade": "Testar a carga",
        "confiabilidade": "nao_oficial",
    }


def _fato(id_: str, doc: str, trecho: str) -> dict[str, Any]:
    return {
        "id": id_,
        "servico": "SEP07",
        "tipo_fato": "prazo",
        "afirmacao": f"Afirmação fictícia {id_}",
        "trecho_literal": trecho,
        "documento_id": doc,
        "localizacao": {"pagina": 1},
        "confianca": "alta",
    }


@pytest.fixture
def cenario(url_banco: str, tmp_path: Path) -> Iterator[Cenario]:
    with psycopg.connect(url_banco, autocommit=True) as conn:
        conn.execute(
            "TRUNCATE silver.execucao_pipeline, silver.documento, bronze.arquivo, app.usuario CASCADE"
        )
        yield Cenario(conn, tmp_path)


def test_carga_completa(cenario: Cenario) -> None:
    resumo = cenario.rodar()

    assert resumo.status == "concluida"
    assert set(resumo.contagens) == set(carga.CONTAGENS)
    assert (resumo.contagens["versoes_novas"], resumo.contagens["fatos_verificados"]) == (2, 2)
    assert cenario.baixadas == [URL, URL2]  # url_arquivo primeiro; sem ele, url
    assert cenario.versoes() == [(1, True, "extraido")]
    assert cenario.fato() == (True, 1.0, 1)
    assert cenario.pendentes() == []
    assert cenario.autorizados() == []
    assert cenario.ler("SELECT DISTINCT origem_dado, id_execucao FROM bronze.arquivo") == [
        ("acervo", resumo.id_execucao)
    ]
    assert cenario.ler(
        "SELECT id, status, resumo, concluido_em IS NOT NULL FROM silver.execucao_pipeline"
    ) == [(resumo.id_execucao, "concluida", resumo.contagens, True)]


def test_segunda_execucao_nao_altera_nada(cenario: Cenario) -> None:
    cenario.rodar()
    cenario.autorizar()
    tabelas = ("silver.documento", "silver.documento_versao", "silver.documento_pagina", "silver.fato")
    tabelas += ("bronze.arquivo", "bronze.acervo_catalogo_raw")

    def retrato() -> list[list[tuple]]:
        return [cenario.ler(f"SELECT t.*::text FROM {t} t ORDER BY 1") for t in tabelas]

    antes = retrato()
    resumo = cenario.rodar()

    assert retrato() == antes
    assert {c for c, n in resumo.contagens.items() if n} == {"lotes", "documentos"}
    assert cenario.extraidos == 2
    assert cenario.autorizados() == [DOC, DOC2]


def test_versao_nova_e_volta_a_antiga(cenario: Cenario) -> None:
    cenario.rodar()
    cenario.autorizar()
    cenario.sites[URL] = [TEXTO.replace("10 dias", "20 dias")]
    resumo = cenario.rodar()

    assert cenario.versoes() == [(1, False, "extraido"), (2, True, "extraido")]
    assert cenario.autorizados() == [DOC2]  # só perde a autorização quem mudou
    assert resumo.contagens["autorizacoes_retiradas"] == 1
    assert cenario.pendentes() == [("verificacao", FATO, "numero_divergente", 1)]
    verificado, similaridade, pagina = cenario.fato()
    assert (verificado, pagina) == (False, 1)
    assert similaridade >= 0.8

    cenario.autorizar()
    cenario.sites[URL] = [TEXTO]
    resumo = cenario.rodar()

    assert cenario.versoes() == [(1, True, "extraido"), (2, False, "extraido")]
    assert (resumo.contagens["versoes_novas"], resumo.contagens["versoes_reativadas"]) == (0, 1)
    assert cenario.autorizados() == [DOC2]
    assert cenario.fato() == (True, 1.0, 1)
    assert cenario.pendentes() == []
    assert cenario.extraidos == 3  # a versão antiga já tinha texto


def test_falha_de_download_preserva_a_versao_ativa(cenario: Cenario) -> None:
    cenario.rodar()
    cenario.autorizar()
    cenario.sites[URL] = ErroAcervo("download", "http_404", "fora do ar (fictício)")
    assert cenario.rodar().status == "concluida_com_pendencias"
    cenario.rodar()

    assert cenario.versoes() == [(1, True, "extraido")]
    assert cenario.autorizados() == [DOC, DOC2]
    assert cenario.fato() == (True, 1.0, 1)
    assert cenario.pendentes() == [("download", DOC, "http_404", 2)]

    # Outro motivo na mesma etapa substitui o anterior.
    cenario.sites[URL] = ErroAcervo("download", "tempo_esgotado", "lento (fictício)")
    cenario.rodar()
    assert cenario.pendentes() == [("download", DOC, "tempo_esgotado", 1)]

    cenario.sites[URL] = [TEXTO]
    assert cenario.rodar().contagens["pendencias_resolvidas"] == 1
    assert cenario.pendentes() == []

    # O problema que volta reabre o mesmo registro.
    cenario.sites[URL] = ErroAcervo("download", "http_404", "fora do ar (fictício)")
    cenario.rodar()
    assert cenario.pendentes() == [("download", DOC, "http_404", 3)]


def test_fato_mudado_e_conferido_mesmo_sem_download(cenario: Cenario) -> None:
    cenario.rodar()
    cenario.sites[URL] = ErroAcervo("download", "http_404", "fora do ar (fictício)")
    cenario.lote["fatos"][0]["trecho_literal"] = "receita de bolo de chocolate com cobertura de morango"
    cenario.rodar()

    assert cenario.fato()[0::2] == (False, None)
    assert ("verificacao", FATO, "trecho_nao_encontrado", 1) in cenario.pendentes()

    cenario.lote["fatos"][0]["trecho_literal"] = TRECHO
    cenario.rodar()
    assert cenario.fato() == (True, 1.0, 1)
    assert cenario.pendentes() == [("download", DOC, "http_404", 2)]


def test_lote_invalido_vai_para_quarentena_e_nao_para_os_outros(cenario: Cenario, tmp_path: Path) -> None:
    ruim = tmp_path / "SEP01.json"
    ruim.write_text("{", encoding="utf-8")
    cenario.caminho.write_text(json.dumps(cenario.lote), encoding="utf-8")
    resumo = carga.executar(
        cenario.conn,
        [ruim, cenario.caminho],
        validar=cenario._validar,
        baixar=cenario._baixar,
        extrair=cenario._extrair,
    )

    assert resumo.status == "concluida_com_pendencias"
    assert resumo.contagens["fatos_verificados"] == 2
    assert cenario.pendentes() == [("validacao", "SEP01.json", "lote_invalido", 1)]


def test_lote_corrigido_resolve_a_quarentena(cenario: Cenario) -> None:
    cenario.erros_do_lote = ["contato: fulano@ficticio.example"]
    cenario.rodar()
    assert cenario.ler("SELECT count(*) FROM bronze.acervo_catalogo_raw") == [(0,)]
    assert cenario.ler("SELECT detalhe FROM quarentena.registro") == [("1 erro(s): contato: [EMAIL]",)]

    cenario.erros_do_lote = []
    assert cenario.rodar().status == "concluida"
    assert cenario.pendentes() == []


def test_lote_que_o_banco_recusa(cenario: Cenario) -> None:
    cenario.lote["documentos"][0]["titulo"] = "nulo \x00 no meio"
    assert cenario.rodar().status == "concluida_com_pendencias"
    assert cenario.pendentes() == [("validacao", "SEP07.json", "erro_gravacao", 1)]
    assert cenario.ler("SELECT count(*) FROM silver.documento") == [(0,)]


def test_sem_texto_aguarda_ocr_e_resolve_quando_o_texto_aparece(cenario: Cenario) -> None:
    cenario.rodar()
    cenario.autorizar()
    sem_texto = ErroAcervo("extracao", "sem_texto", "digitalizado (fictício)")
    cenario.sites[URL] = sem_texto
    cenario.rodar()
    cenario.rodar()

    assert cenario.versoes() == [(1, False, "extraido"), (2, True, "aguarda_ocr")]
    assert cenario.pendentes() == [("extracao", DOC, "sem_texto", 2)]
    assert cenario.autorizados() == [DOC2]
    assert cenario.fato() == (False, None, None)

    # Mesmo arquivo, agora lido por um extrator melhor.
    cenario._extrair = lambda conteudo, mime: TextoExtraido((Pagina(1, TEXTO),), "falso@2")
    assert cenario.rodar().status == "concluida"
    assert cenario.versoes() == [(1, False, "extraido"), (2, True, "extraido")]
    assert cenario.fato() == (True, 1.0, 1)
    assert cenario.pendentes() == []


def test_erro_de_extracao_preserva_a_versao_ativa(cenario: Cenario) -> None:
    cenario.rodar()
    cenario.sites[URL] = ErroAcervo("extracao", "arquivo_corrompido", "ilegível (fictício)")
    cenario.rodar()

    assert cenario.versoes() == [(1, True, "extraido")]
    assert cenario.pendentes() == [("extracao", DOC, "arquivo_corrompido", 1)]
    assert cenario.ler("SELECT count(*) FROM bronze.arquivo") == [(3,)]  # o original fica para análise

    cenario.sites[URL] = [TEXTO]
    cenario.rodar()
    assert cenario.pendentes() == []


def test_falha_imprevista_num_documento_nao_para_os_outros(cenario: Cenario) -> None:
    cenario.sites[URL] = RuntimeError("defeito fictício")
    resumo = cenario.rodar()

    assert resumo.status == "concluida_com_pendencias"
    assert cenario.pendentes() == [("download", DOC, "erro_inesperado", 1)]
    assert cenario.fato() == (False, None, None)
    assert cenario.fato(FATO2) == (True, 1.0, 1)


def test_conteudo_que_o_banco_recusa_desfaz_so_aquele_documento(cenario: Cenario) -> None:
    original = cenario._extrair

    def repetir_pagina(conteudo: bytes, mime: str) -> TextoExtraido:
        texto = original(conteudo, mime)
        return TextoExtraido(texto.paginas * 2, "falso@1") if TRECHO in conteudo.decode() else texto

    cenario._extrair = repetir_pagina
    resumo = cenario.rodar()

    assert cenario.versoes() == []
    assert resumo.contagens["versoes_novas"] == 1
    assert cenario.pendentes() == [("extracao", DOC, "erro_gravacao", 1)]


def test_nul_no_texto_e_removido(cenario: Cenario) -> None:
    cenario.sites[URL] = [TEXTO.replace("Art.", "Art\x00.")]
    assert cenario.rodar().status == "concluida"


def test_trecho_entre_paginas(cenario: Cenario) -> None:
    inicio, fim = TEXTO.split("formulário ")
    cenario.sites[URL] = ["[FICTÍCIO] capa", inicio + "formu-\n", "\nlário " + fim]
    assert cenario.rodar().status == "concluida"
    assert cenario.fato() == (True, 1.0, 2)


def test_pdf_com_o_extrator_real(cenario: Cenario) -> None:
    """Contrato com extracao.py: PDF de duas páginas com o trecho na quebra, e outro sem texto."""

    def pdf(*paginas: str) -> bytes:
        with pymupdf.Document() as documento:
            for texto in paginas:
                documento.new_page().insert_textbox((50, 50, 500, 700), texto)
            return documento.tobytes()

    inicio, fim = TEXTO.split("formulário ")
    arquivos = {URL: pdf(inicio, "formulário " + fim), URL2: pdf("")}

    def baixar(url: str) -> ArquivoBaixado:
        conteudo = arquivos[url]
        return ArquivoBaixado(conteudo, "application/pdf", hashlib.sha256(conteudo).hexdigest(), url)

    cenario._baixar, cenario._extrair = baixar, extracao.extrair
    cenario.rodar()

    assert cenario.fato() == (True, 1.0, 1)
    assert cenario.versoes(DOC2) == [(1, True, "aguarda_ocr")]
    assert cenario.pendentes() == [("extracao", DOC2, "sem_texto", 1)]


def test_html_com_codigo_diferente_e_mesmo_texto_nao_cria_versao(cenario: Cenario) -> None:
    acessos = 0

    def baixar(url: str) -> ArquivoBaixado:
        nonlocal acessos
        acessos += 1
        texto = TEXTO if url == URL else TEXTO2
        html = (
            f"<html><body><script>token={acessos}</script><p>{texto} {COMPLEMENTO}</p></body></html>".encode()
        )
        return ArquivoBaixado(html, "text/html", hashlib.sha256(html).hexdigest(), url)

    def rodar() -> carga.Resumo:
        cenario.caminho.write_text(json.dumps(cenario.lote), encoding="utf-8")
        return carga.executar(cenario.conn, [cenario.caminho], validar=lambda _: [], baixar=baixar)

    rodar()
    cenario.autorizar()
    resumo = rodar()

    assert acessos == 4
    assert resumo.contagens["versoes_novas"] == 0
    assert cenario.versoes() == [(1, True, "extraido")]
    assert cenario.autorizados() == [DOC, DOC2]
    assert cenario.ler("SELECT count(*) FROM bronze.arquivo") == [(2,)]  # nem cópia do original


def test_numero_da_pagina_vizinha_nao_valida_trecho_divergente(cenario: Cenario) -> None:
    cenario.sites[URL] = [TEXTO.replace("10 dias", "20 dias"), "Em outro assunto fictício, 10 dias corridos."]
    cenario.rodar()
    assert cenario.pendentes() == [("verificacao", FATO, "numero_divergente", 1)]


def test_o_que_sai_do_lote_fica_fora_de_uso(cenario: Cenario) -> None:
    cenario.sites[URL2] = ErroAcervo("download", "http_404", "fora do ar (fictício)")
    cenario.rodar()
    cenario.autorizar()
    documentos, fatos = cenario.lote["documentos"], cenario.lote["fatos"]
    cenario.lote |= {"documentos": documentos[:1], "fatos": []}
    resumo = cenario.rodar()

    assert (resumo.contagens["documentos_ausentes"], resumo.contagens["fatos_ausentes"]) == (1, 2)
    assert cenario.autorizados() == [DOC]
    assert cenario.fato() == (False, None, None)  # e não é conferido de novo
    assert cenario.pendentes() == []  # não há mais o que corrigir
    assert cenario.ler("SELECT count(*) FROM silver.documento") == [(2,)]

    cenario.lote |= {"documentos": documentos, "fatos": fatos}
    cenario.sites[URL2] = [TEXTO2]
    cenario.rodar()
    assert cenario.fato() == cenario.fato(FATO2) == (True, 1.0, 1)
    assert cenario.autorizados() == [DOC]  # voltar ao lote não devolve a autorização


def test_arquivo_igual_a_um_anexo_ganha_linha_propria_no_acervo(cenario: Cenario) -> None:
    conteudo = TEXTO.encode()
    cenario.conn.execute(
        "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado)"
        " VALUES (%s, 'text/html', %s, %s, 'anexo')",
        (hashlib.sha256(conteudo).hexdigest(), len(conteudo), conteudo),
    )
    assert cenario.rodar().status == "concluida"
    origens = cenario.ler("SELECT origem_dado FROM bronze.arquivo ORDER BY 1")
    assert origens == [("acervo",), ("acervo",), ("anexo",)]
    # O acervo não depende do anexo, que pode ser apagado a pedido do titular (LGPD).
    usadas = cenario.ler(
        "SELECT DISTINCT a.origem_dado FROM silver.documento_versao v"
        " JOIN bronze.arquivo a ON a.id = v.arquivo_id"
    )
    assert usadas == [("acervo",)]


def test_execucao_simultanea_e_recusada(cenario: Cenario, url_banco: str) -> None:
    with psycopg.connect(url_banco, autocommit=True) as outra:
        outra.execute("SELECT pg_advisory_lock(%s)", (carga.CHAVE_LOCK,))
        with pytest.raises(carga.ExecucaoEmAndamento, match="em andamento"):
            cenario.rodar()
    assert cenario.ler("SELECT count(*) FROM silver.execucao_pipeline") == [(0,)]


def test_erro_inesperado_fecha_a_execucao(cenario: Cenario, monkeypatch: pytest.MonkeyPatch) -> None:
    def quebrar(*_: object) -> None:
        raise RuntimeError("defeito fictício")

    monkeypatch.setattr(carga, "_conferir_fatos", quebrar)
    with pytest.raises(RuntimeError):
        cenario.rodar()
    consulta = "SELECT status, resumo->>'erro', concluido_em IS NOT NULL FROM silver.execucao_pipeline"
    assert cenario.ler(consulta) == [("erro", "RuntimeError", True)]
    assert cenario.versoes() == []

    monkeypatch.undo()
    assert cenario.rodar().status == "concluida"  # a trava foi solta


def test_execucao_interrompida_e_fechada_pela_seguinte(cenario: Cenario) -> None:
    cenario.conn.execute("INSERT INTO silver.execucao_pipeline (pipeline) VALUES ('acervo'), ('outro')")
    cenario.rodar()
    assert cenario.ler(
        "SELECT pipeline, status FROM silver.execucao_pipeline ORDER BY iniciado_em, pipeline"
    ) == [
        ("acervo", "erro"),
        ("outro", "em_andamento"),
        ("acervo", "concluida"),
    ]


def test_recusa_conexao_com_transacao_aberta(cenario: Cenario) -> None:
    with cenario.conn.transaction(), pytest.raises(ValueError, match="transação"):
        cenario.rodar()


# --- linha de comando ----------------------------------------------------------------------


def test_cli(
    cenario: Cenario,
    url_banco: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("DATABASE_URL", url_banco)
    invalido = tmp_path / "SEP07.json"
    invalido.write_text("{}", encoding="utf-8")

    assert ingerir.main([str(invalido)]) == 1  # validador real recusa; nada é baixado
    assert cenario.pendentes() == [("validacao", "SEP07.json", "lote_invalido", 1)]
    assert ingerir.main([str(tmp_path / "nao_existe.json")]) == 2

    monkeypatch.setattr(ingerir.validar_acervo, "PASTA_LOTES", tmp_path / "vazia")
    assert ingerir.main([]) == 0

    monkeypatch.setenv("DATABASE_URL", "postgresql://u:segredo-ficticio@127.0.0.1:1/x")
    assert ingerir.main([str(invalido)]) == 2
    monkeypatch.delenv("DATABASE_URL")
    assert ingerir.main([str(invalido)]) == 2
    assert "segredo-ficticio" not in capsys.readouterr().out


# --- ponta a ponta: CLI + servidor HTTP simulado + download e extração reais (QA #42) -------


class _Servidor:
    """Servidor HTTP em 127.0.0.1 que serve arquivos fictícios gerados em memória."""

    def __init__(self, arquivos: dict[str, tuple[str, bytes]]) -> None:
        self.acessos: list[str] = []
        dono = self

        class Atendente(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                dono.acessos.append(self.path)
                tipo, corpo = arquivos.get(self.path, ("text/plain", b""))
                self.send_response(200 if self.path in arquivos else 404)
                self.send_header("Content-Type", tipo)
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def log_message(self, *_: object) -> None:
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Atendente)
        self.porta = self.http.server_address[1]
        self.fio = threading.Thread(target=self.http.serve_forever, daemon=True)

    def __enter__(self) -> _Servidor:
        self.fio.start()
        return self

    def __exit__(self, *_: object) -> None:
        self.http.shutdown()
        self.http.server_close()


def _pdf_ficticio(*paginas: str) -> bytes:
    with pymupdf.Document() as doc:
        for texto in paginas:
            doc.new_page().insert_textbox((50, 50, 550, 700), texto)
        return doc.tobytes()


def _docx_ficticio(*paragrafos: str) -> bytes:
    ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    corpo = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragrafos)
    saida = io.BytesIO()
    with zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as pacote:
        pacote.writestr(
            "_rels/.rels",
            '<Relationships><Relationship Type="x/officeDocument" '
            'Target="word/document.xml"/></Relationships>',
        )
        pacote.writestr(
            "word/document.xml", f'<w:document xmlns:w="{ns}"><w:body>{corpo}</w:body></w:document>'
        )
    return saida.getvalue()


def _xlsx_ficticio(**abas: list[list[str]]) -> bytes:
    pasta = openpyxl.Workbook()
    pasta.remove(pasta.active)
    for nome, linhas in abas.items():
        aba = pasta.create_sheet(nome)
        for linha in linhas:
            aba.append(linha)
    saida = io.BytesIO()
    pasta.save(saida)
    return saida.getvalue()


def _lote_valido_pelo_schema(servidor: _Servidor, hosts: dict[str, str]) -> dict[str, Any]:
    def doc(n: int, formato: str, caminho: str, host: str = "acervo") -> dict[str, Any]:
        base = _documento(
            f"SEP07-DOC-00{n}", f"http://{host}.ficticio.example:{servidor.porta}{caminho}", None
        )
        return base | {"formato": formato}

    def fato(n: int, doc_n: int, trecho: str, pagina: int = 1) -> dict[str, Any]:
        return _fato(f"SEP07-FATO-00{n}", f"SEP07-DOC-00{doc_n}", trecho) | {
            "localizacao": {"pagina": pagina}
        }

    pergunta = {"pergunta": "?", "respondivel": False, "fatos_ids": [], "resposta_esperada": "x"}
    return {
        "schema_version": "1.0",
        "lote": "SEP07",
        "data_pesquisa": "2026-12-01",
        "documentos": [
            doc(1, "PDF", "/a.pdf"),
            doc(2, "HTML", "/b"),
            doc(3, "DOCX", "/c.docx"),
            doc(4, "XLSX", "/d.xlsx"),
            doc(5, "HTML", "/e", host="interno"),
            doc(6, "HTML", "/f", host="metadados"),
        ],
        "fatos": [
            fato(1, 1, "o requerente fictício apresenta o formulário verde no balcão de atendimento", 2),
            fato(2, 2, "a taxa inventada de inscrição custa 45 reais por candidato"),
            fato(3, 3, "o prazo fictício para recurso é de 15 dias corridos"),
            fato(4, 4, "a sala imaginária fica aberta das 9 às 17 horas"),
            fato(5, 2, "a taxa inventada de inscrição custa 54 reais por candidato"),  # número trocado
            fato(6, 3, "trecho que não existe em lugar nenhum do documento fictício"),
            fato(7, 5, "qualquer coisa"),
        ],
        "perguntas_exemplo": [pergunta, pergunta],
        "lacunas": [],
    }


def test_ponta_a_ponta_pelo_cli_com_servidor_simulado(
    cenario: Cenario, url_banco: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Quatro formatos reais, SSRF real, validador real: idempotente, quarentena e nada autorizado."""
    arquivos = {
        "/a.pdf": ("application/pdf", _pdf_do_lote()),
        "/b": (
            "text/html; charset=utf-8",
            (
                "<html><body><script>var t='x'</script><p>[FICTÍCIO] A taxa inventada de inscrição custa"
                f" 45 reais por candidato. {COMPLEMENTO}</p></body></html>"
            ).encode(),
        ),
        "/c.docx": (
            "application/octet-stream",
            _docx_ficticio("Preâmbulo fictício.", "O prazo fictício para recurso é de 15 dias corridos."),
        ),
        "/d.xlsx": (
            "application/octet-stream",
            _xlsx_ficticio(
                Capa=[["Planilha fictícia"]], Horarios=[["A sala imaginária fica aberta das 9 às 17 horas"]]
            ),
        ),
    }
    with _Servidor(arquivos) as servidor:
        ips = {
            "acervo.ficticio.example": "127.0.0.1",
            "interno.ficticio.example": "10.0.0.5",
            "metadados.ficticio.example": "169.254.169.254",
        }
        publico = download._ip_publico
        monkeypatch.setitem(download.baixar.__kwdefaults__, "resolver", lambda nome: [ips[nome]])
        monkeypatch.setattr(download, "_ip_publico", lambda ip: ip == "127.0.0.1" or publico(ip))
        lote = tmp_path / "lotes" / "SEP07.json"
        lote.parent.mkdir()
        lote.write_text(
            json.dumps(_lote_valido_pelo_schema(servidor, ips), ensure_ascii=False), encoding="utf-8"
        )
        monkeypatch.setenv("DATABASE_URL", url_banco)

        assert ingerir.main([str(lote)]) == 1  # pendências, não erro
        primeiro = _retrato(cenario)
        assert ingerir.main([str(lote)]) == 1
        assert _retrato(cenario) == primeiro  # idempotente
        acessos = sorted(set(servidor.acessos))

    assert acessos == ["/a.pdf", "/b", "/c.docx", "/d.xlsx"]  # nada chegou aos hosts bloqueados
    assert cenario.ler(
        "SELECT documento_id, status_extracao, extrator IS NOT NULL FROM silver.documento_versao ORDER BY 1"
    ) == [(f"SEP07-DOC-00{n}", "extraido", True) for n in (1, 2, 3, 4)]
    assert cenario.ler(
        "SELECT d.id, v.arquivo_id IS NOT NULL,"
        " (SELECT count(*) FROM silver.documento_pagina p WHERE p.versao_id = v.id)"
        " FROM silver.documento d JOIN silver.documento_versao v ON v.documento_id = d.id ORDER BY 1"
    ) == [
        ("SEP07-DOC-001", True, 2),
        ("SEP07-DOC-002", True, 1),
        ("SEP07-DOC-003", True, 1),
        ("SEP07-DOC-004", True, 2),
    ]
    assert cenario.ler("SELECT id, verificado, pagina_encontrada FROM silver.fato ORDER BY id") == [
        ("SEP07-FATO-001", True, 2),
        ("SEP07-FATO-002", True, 1),
        ("SEP07-FATO-003", True, 1),
        ("SEP07-FATO-004", True, 2),  # uma página por aba
        ("SEP07-FATO-005", False, 1),  # achado, mas com número trocado
        ("SEP07-FATO-006", False, None),
        ("SEP07-FATO-007", False, None),
    ]
    assert cenario.pendentes() == [
        ("download", "SEP07-DOC-005", "url_nao_permitida", 2),
        ("download", "SEP07-DOC-006", "url_nao_permitida", 2),
        ("verificacao", "SEP07-FATO-005", "numero_divergente", 2),
        ("verificacao", "SEP07-FATO-006", "trecho_nao_encontrado", 2),
    ]
    assert cenario.autorizados() == []
    mimes = {m for (m,) in cenario.ler("SELECT DISTINCT mime FROM bronze.arquivo")}
    assert mimes == {download.MIME_DOCX, download.MIME_HTML, download.MIME_PDF, download.MIME_XLSX}
    assert (
        cenario.ler("SELECT status FROM silver.execucao_pipeline ORDER BY iniciado_em")
        == [("concluida_com_pendencias",)] * 2
    )


def _pdf_do_lote() -> bytes:
    return _pdf_ficticio(
        "[FICTÍCIO] Página um sem relevância.",
        "[FICTÍCIO] Neste teste, o requerente fictício apresenta o formulário verde"
        " no balcão de atendimento.",
    )


def _retrato(cenario: Cenario) -> list[list[tuple]]:
    """Dados gravados; o carimbo da conferência dos fatos pendentes muda a cada execução, por desenho."""
    tabelas = ("silver.documento", "silver.documento_versao", "silver.documento_pagina", "bronze.arquivo")
    fatos = "SELECT id, verificado, similaridade, pagina_encontrada, versao_id FROM silver.fato ORDER BY 1"
    return [cenario.ler(f"SELECT t.*::text FROM {t} t ORDER BY 1") for t in tabelas] + [cenario.ler(fatos)]


# --- lacunas de QA (#42): limite de semelhança, consultas da documentação e desempenho ------

TEXTO_LIMITE = (
    "[DOCUMENTO FICTÍCIO] O servidor imaginário deve entregar o formulário azul no balcão de atendimento"
    " em até dez dias corridos contados do pedido."
)


@pytest.mark.parametrize(
    ("trecho", "verificado", "similaridade"),
    [
        (
            "o servidor imaginario deve entregar o formulario vermelho no balcao"
            " de atendimento em ate dez dias",
            True,
            0.852,
        ),
        (
            "o servidor imaginario deve entregar o formulario vermelho no guiche"
            " de atendimento em ate dez dias",
            False,
            0.716,
        ),
        (
            "o servidor imaginario deve receber o formulario vermelho no guiche de cadastro em ate dez dias",
            False,
            0.473,
        ),
    ],
)
def test_limite_de_semelhanca_de_0_8(
    cenario: Cenario, trecho: str, verificado: bool, similaridade: float
) -> None:
    """Acima do limite verifica; abaixo, nada é gravado como achado e o fato vai para a quarentena."""
    cenario.sites[URL] = [TEXTO_LIMITE]
    cenario.lote["fatos"][0]["trecho_literal"] = trecho
    cenario.rodar()

    achado, sim, pagina = cenario.fato()
    assert (achado, sim) == (verificado, similaridade)
    assert pagina == (1 if verificado else None)
    esperado = [] if verificado else [("verificacao", FATO, "trecho_nao_encontrado", 1)]
    assert cenario.pendentes() == esperado


def test_o_banco_recusa_verificado_abaixo_de_0_8(cenario: Cenario) -> None:
    cenario.rodar()
    with pytest.raises(psycopg.errors.CheckViolation):
        cenario.conn.execute(
            "UPDATE silver.fato SET verificado = true, similaridade = 0.799, verificado_em = now()"
            " WHERE id = %s",
            (FATO,),
        )


def _blocos_sql_da_documentacao() -> list[str]:
    texto = (RAIZ / "docs" / "dados" / "acervo.md").read_text(encoding="utf-8")
    return re.findall(r"```sql\n(.*?)```", texto, re.DOTALL)


def test_consultas_da_documentacao_rodam_sobre_dados_carregados(cenario: Cenario) -> None:
    """As consultas de docs/dados/acervo.md, copiadas do arquivo, devolvem o que a página promete.

    As duas do índice de busca são testadas em test_rag_indice.py.
    """
    blocos = [b for b in _blocos_sql_da_documentacao() if "rag.chunk" not in b]
    leitura, versao_ativa, autorizar, desautorizar, pendencias, ocr = blocos
    cenario.lote["documentos"][1]["vigencia"] = {"situacao": "revogado"}
    cenario.lote["documentos"][0]["servicos_relacionados"] = ["SEP07", "GERAL"]
    cenario.rodar()

    assert cenario.ler(leitura) == []  # nada autorizado, nada a ler
    assert cenario.ler(versao_ativa) == []
    curador = cenario.conn.execute(
        "INSERT INTO app.usuario (nome_exibicao) VALUES ('Curador Fictício') RETURNING id"
    ).fetchone()[0]

    def exibido(doc: str) -> dict[str, Any]:
        """O que a tela de curadoria guarda ao abrir o documento."""
        ((versao, atualizado),) = cenario.ler(
            "SELECT v.id, d.atualizado_em FROM silver.documento d"
            " JOIN silver.documento_versao v ON v.documento_id = d.id AND v.ativa WHERE d.id = %s",
            doc,
        )
        return {
            "id_do_curador": curador,
            "documento_id": doc,
            "versao_exibida": versao,
            "atualizado_em_exibido": atualizado,
        }

    parametros = exibido(DOC)
    comando = lambda texto: re.sub(r":(\w+)", r"%(\1)s", texto)  # noqa: E731
    assert cenario.conn.execute(comando(autorizar), parametros).rowcount == 1
    assert cenario.conn.execute(comando(autorizar), parametros).rowcount == 0  # já autorizado
    assert cenario.conn.execute(comando(autorizar), exibido(DOC2)).rowcount == 1

    linhas = cenario.conn.execute(leitura)
    colunas = [c.name for c in linhas.description]
    paginas = [dict(zip(colunas, linha, strict=True)) for linha in linhas.fetchall()]
    assert [(p["documento_id"], p["pagina"], p["exige_aviso_revogado"]) for p in paginas] == [
        (DOC, 1, False),
        (DOC2, 1, True),
    ]
    assert paginas[0]["texto"] == TEXTO and paginas[0]["servicos"] == ["SEP07", "GERAL"]
    assert [r[0] for r in cenario.ler(versao_ativa)] == [DOC, DOC2]

    assert cenario.conn.execute(comando(desautorizar), parametros).rowcount == 1
    assert cenario.autorizados() == [DOC2]

    cenario.sites[URL] = ErroAcervo("download", "http_404", "fora do ar (fictício)")
    cenario.rodar()
    pendentes = cenario.conn.execute(pendencias.split("-- Resumo")[0]).fetchall()
    assert [(p[0], p[1], p[2]) for p in pendentes] == [("download", "http_404", DOC)]
    resumo = pendencias.split("-- Resumo por etapa e motivo")[1]
    assert cenario.ler(resumo) == [("download", "http_404", 1)]

    cenario.sites[URL] = ErroAcervo("extracao", "sem_texto", "digitalizado (fictício)")
    cenario.rodar()
    assert [tuple(r[1:]) for r in cenario.ler(ocr)] == [("Documento fictício " + DOC, "aguarda_ocr")]


def test_conferencia_de_300_paginas_e_30_fatos(cenario: Cenario) -> None:
    """Documento grande: confere todos os fatos, cada um na página certa, num tempo razoável."""
    paginas = [
        " ".join(f"palavra{n}x{j} prazo{(n * 7 + j) % 97} dias" for j in range(80)) for n in range(1, 301)
    ]
    cenario.sites[URL] = paginas
    cenario.lote["fatos"] = [
        _fato(f"SEP07-FATO-{i + 1:03d}", DOC, " ".join(paginas[i * 10].split()[10:40])) for i in range(30)
    ] + [_fato("SEP07-FATO-031", DOC2, TRECHO2)]
    inicio = time.perf_counter()
    resumo = cenario.rodar()
    duracao = time.perf_counter() - inicio

    assert resumo.contagens["fatos_verificados"] == 31
    achadas = cenario.ler(
        "SELECT pagina_encontrada FROM silver.fato WHERE documento_id = %s ORDER BY id", DOC
    )
    assert [p for (p,) in achadas] == [i * 10 + 1 for i in range(30)]
    assert duracao < 90, f"conferência lenta: {duracao:.1f} s"


@pytest.mark.parametrize(
    ("trecho", "texto", "confere"),
    [
        ("prazo de 30 dias uteis", "o prazo de 30 dias uteis para recurso", True),
        ("prazo de 30 dias uteis", "o prazo de 30 meses uteis para recurso", False),  # unidade trocada
        ("prazo de 3 dias uteis", "o prazo de 30 dias uteis para recurso", False),  # 3 não é 30
        ("prazo de 30 dias uteis", "o prazo de 300 dias uteis para recurso", False),
        ("taxa de 45 reais no balcao", "a taxa de 45 reais no balcao 2 de cadastro", True),
        ("taxa de 45", "a taxa de 45 reais no balcao de cadastro", True),  # número sem palavra seguinte
        ("o prazo de 30 dias uteis", "o prazo de 30 dias uteis. Outra regra: 20 dias", True),
    ],
)
def test_numeros_conferem_exige_o_numero_com_a_palavra_seguinte(
    cenario: Cenario, trecho: str, texto: str, confere: bool
) -> None:
    ((_, numeros),) = cenario.ler("SELECT * FROM silver.conferir_trecho(%s, %s)", trecho, texto)
    assert numeros is confere


def test_semelhanca_exatamente_0_8_verifica(cenario: Cenario) -> None:
    """O limite é inclusivo (>= 0,8): trecho com semelhança 0,800 passa, e o banco aceita."""
    texto = (
        "o servidor imaginario deve entregar o formulario azul no balcao de atendimento"
        " em ate dez dias corridos contados do pedido"
    )
    cenario.sites[URL] = [texto]
    cenario.lote["fatos"][0]["trecho_literal"] = "o sebvidor imaginario deve entregar o formylario azul no"
    cenario.rodar()

    assert cenario.fato() == (True, 0.8, 1)
    assert cenario.pendentes() == []


# --- autorização e fonte -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("titulo", "Outra norma fictícia"),
        ("url_arquivo", "https://ficticio.example/novo.pdf"),
        ("vigencia", {"situacao": "revogado"}),
        ("servicos_relacionados", ["GERAL"]),
    ],
)
def test_mudar_citacao_ou_vigencia_retira_a_autorizacao(cenario: Cenario, campo: str, valor: Any) -> None:
    """Mesmo com o download novo falhando: o texto antigo não pode sair com uma fonte que ninguém viu."""
    cenario.rodar()
    cenario.autorizar()
    cenario.lote["documentos"][0][campo] = valor
    cenario.sites["https://ficticio.example/novo.pdf"] = ErroAcervo("download", "http_404", "fictício")
    resumo = cenario.rodar()

    assert cenario.autorizados() == [DOC2]
    assert resumo.contagens["autorizacoes_retiradas"] == 1
    assert cenario.versoes() == [(1, True, "extraido")]


def test_mudar_so_a_data_de_acesso_mantem_a_autorizacao(cenario: Cenario) -> None:
    cenario.rodar()
    cenario.autorizar()
    cenario.lote["documentos"][0]["data_acesso"] = "2026-12-11"
    assert cenario.rodar().contagens["documentos_gravados"] == 1
    assert cenario.autorizados() == [DOC, DOC2]


def test_autorizacao_da_versao_antiga_nao_libera_a_nova(cenario: Cenario) -> None:
    """O curador lê a versão 1, o pipeline ativa a 2 e só então a autorização da 1 é gravada."""
    cenario.rodar()
    cenario.autorizar()
    ((curador, lida),) = cenario.ler(
        "SELECT autorizado_por, versao_autorizada_id FROM silver.documento WHERE id = %s", DOC
    )
    cenario.sites[URL] = [TEXTO.replace("10 dias", "20 dias")]
    cenario.rodar()
    cenario.conn.execute(
        "UPDATE silver.documento SET autorizado = true, autorizado_por = %s, autorizado_em = now(),"
        " versao_autorizada_id = %s WHERE id = %s",
        (curador, lida, DOC),
    )

    leitura = _blocos_sql_da_documentacao()[0]
    assert {linha[0] for linha in cenario.ler(leitura)} == {DOC2}


def test_versao_autorizada_precisa_ser_do_mesmo_documento(cenario: Cenario) -> None:
    cenario.rodar()
    cenario.autorizar()
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        cenario.conn.execute(
            "UPDATE silver.documento SET versao_autorizada_id ="
            " (SELECT id FROM silver.documento_versao WHERE documento_id = %s) WHERE id = %s",
            (DOC2, DOC),
        )


@pytest.mark.parametrize(
    ("corpo", "motivo"), [("", "sem_texto"), ("<p>Pular para o conteúdo principal</p>", "pouco_texto")]
)
def test_html_sem_conteudo_preserva_a_versao_boa(cenario: Cenario, corpo: str, motivo: str) -> None:
    """Página de bloqueio ou manutenção com status 200 não vira versão nem tira a autorização."""
    cenario.rodar()
    cenario.autorizar()
    acessos = iter(range(10))
    original = cenario._baixar

    def baixar(url: str) -> ArquivoBaixado:
        if url != URL:
            return original(url)
        html = f"<html><body><script>desafio={next(acessos)}</script>{corpo}</body></html>".encode()
        return ArquivoBaixado(html, "text/html", hashlib.sha256(html).hexdigest(), url)

    falso = cenario._extrair
    cenario._baixar = baixar
    cenario._extrair = lambda c, m: extracao.extrair(c, m) if m == "text/html" else falso(c, m)
    cenario.rodar()
    cenario.rodar()

    assert cenario.versoes() == [(1, True, "extraido")]
    assert cenario.autorizados() == [DOC, DOC2]
    assert cenario.fato() == (True, 1.0, 1)
    assert cenario.pendentes() == [("extracao", DOC, motivo, 2)]


def test_pagina_so_com_menu_nao_vira_versao_e_se_resolve_com_o_conteudo(cenario: Cenario) -> None:
    """Primeira carga: sem versão, sem texto para o RAG, e o fato fica por conferir."""
    corpo = "Em construção"

    def baixar(url: str) -> ArquivoBaixado:
        html = (
            f"<html><body><p>{corpo if url == URL else f'{TEXTO2} {COMPLEMENTO}'}</p></body></html>".encode()
        )
        return ArquivoBaixado(html, "text/html", hashlib.sha256(html).hexdigest(), url)

    cenario._baixar, cenario._extrair = baixar, extracao.extrair
    cenario.rodar()
    assert cenario.versoes() == []
    assert cenario.fato()[0] is False
    assert cenario.pendentes() == [("extracao", DOC, "pouco_texto", 1)]

    corpo = f"{TEXTO} {COMPLEMENTO}"
    cenario.rodar()
    assert cenario.versoes() == [(1, True, "extraido")]
    assert cenario.fato() == (True, 1.0, 1)
    assert cenario.pendentes() == []


def test_trecho_nao_atravessa_pagina_que_falta(cenario: Cenario) -> None:
    """Com a página 2 em imagem, o fim da 1 e o começo da 3 não são texto contínuo."""
    inicio, fim = TEXTO.split("formulário ")
    paginas = (Pagina(1, inicio), Pagina(3, "formulário " + fim))
    falso = cenario._extrair
    cenario._extrair = lambda c, m: TextoExtraido(paginas, "falso@1") if c == TEXTO.encode() else falso(c, m)
    cenario.rodar()
    assert cenario.fato()[0] is False


def test_curador_nao_grava_enquanto_os_metadados_mudam(
    cenario: Cenario, url_banco: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    cenario.rodar()
    original = carga._upsert
    bloqueios: list[str] = []

    def upsert(conn: psycopg.Connection, tabela: str, linha: dict[str, Any], *resto: Any) -> int:
        if tabela == "documento":
            with psycopg.connect(url_banco, autocommit=True) as curador:
                curador.execute("SET lock_timeout = '100ms'")
                with pytest.raises(psycopg.errors.LockNotAvailable):
                    curador.execute(
                        "UPDATE silver.documento SET autorizado = false WHERE id = %s", (linha["id"],)
                    )
            bloqueios.append(linha["id"])
        return original(conn, tabela, linha, *resto)

    monkeypatch.setattr(carga, "_upsert", upsert)
    cenario.rodar()
    assert bloqueios == [DOC, DOC2]


def test_papel_da_aplicacao_so_grava_a_autorizacao(cenario: Cenario) -> None:
    cenario.rodar()
    cenario.conn.execute("SET ROLE seplag_app")
    cenario.autorizar()
    assert {linha[0] for linha in cenario.ler(_blocos_sql_da_documentacao()[0])} == {DOC, DOC2}
    for comando in (
        "UPDATE silver.documento SET titulo = 'x'",
        "UPDATE silver.documento_pagina SET texto = 'x'",
        "DELETE FROM silver.fato",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cenario.conn.execute(comando)
