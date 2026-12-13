"""Testes da carga do acervo (#42) num banco descartável, sem rede.

Lotes, documentos e trechos são FICTÍCIOS: não descrevem regra alguma da SEPLAG-MT.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pymupdf
import pytest
from psycopg import sql

from seplag_ia.dados.pipelines.acervo import carga, extracao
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
        return ArquivoBaixado(conteudo, "text/html", hashlib.sha256(conteudo).hexdigest(), url)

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
            " UPDATE silver.documento SET autorizado = true, autorizado_por = u.id, autorizado_em = now()"
            " FROM u"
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
        with pymupdf.open() as documento:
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
        html = f"<html><body><script>token={acessos}</script><p>{texto}</p></body></html>".encode()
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


def test_arquivo_ja_guardado_como_anexo_e_reaproveitado(cenario: Cenario) -> None:
    conteudo = TEXTO.encode()
    cenario.conn.execute(
        "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado)"
        " VALUES (%s, 'text/html', %s, %s, 'anexo')",
        (hashlib.sha256(conteudo).hexdigest(), len(conteudo), conteudo),
    )
    assert cenario.rodar().status == "concluida"
    assert cenario.ler("SELECT origem_dado FROM bronze.arquivo ORDER BY 1") == [("acervo",), ("anexo",)]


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
