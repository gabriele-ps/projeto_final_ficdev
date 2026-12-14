"""Orquestração e carga do acervo: lotes -> bronze -> silver, com quarentena (docs/01 §9, docs/02 §13).

Os lotes são gravados primeiro. Depois, cada documento é baixado fora de transação e gravado numa
transação só dele, junto com a conferência dos seus fatos. Rodar de novo sem novidade não altera os dados.

O pipeline nunca autoriza um documento: só retira a autorização quando o conteúdo em uso, a
citação ou a vigência mudam, ou quando o documento sai do lote. Autorizar é decisão do curador.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.pq import TransactionStatus
from psycopg.types.json import Jsonb

from seplag_ia.core.privacidade import mascarar
from seplag_ia.dados.pipelines.acervo import download, extracao
from seplag_ia.dados.pipelines.acervo.modelos import ArquivoBaixado, ErroAcervo, Etapa, TextoExtraido

PIPELINE = "acervo"
CHAVE_LOCK = 7_300_000_003  # 7300000001 é de scripts/migrate.py e 7300000002, da auditoria
SIMILARIDADE_MINIMA = Decimal("0.8")  # o banco devolve numeric; com float, 0,800 ficaria abaixo
MAX_DETALHE = 2000

CONTAGENS = (
    "lotes",
    "lotes_novos",
    "documentos",
    "documentos_gravados",
    "documentos_ausentes",
    "versoes_novas",
    "versoes_reativadas",
    "autorizacoes_retiradas",
    "fatos_gravados",
    "fatos_ausentes",
    "fatos_conferidos",
    "fatos_verificados",
    "pendencias",
    "pendencias_resolvidas",
)

Status = Literal["concluida", "concluida_com_pendencias"]
Baixar = Callable[[str], ArquivoBaixado]
Extrair = Callable[[bytes, str], TextoExtraido]

log = logging.getLogger("seplag_ia.dados.acervo")


class ExecucaoEmAndamento(RuntimeError):
    """Outra execução do pipeline está com a trava."""


@dataclass(frozen=True, slots=True)
class Resumo:
    """Resultado da execução. ``contagens`` tem sempre todas as chaves de ``CONTAGENS``."""

    id_execucao: UUID
    status: Status
    contagens: dict[str, int]


@dataclass(frozen=True, slots=True)
class _Documento:
    """Documento a baixar e os fatos que o lote atual atribui a ele."""

    id: str
    url: str
    fatos: list[str]


def executar(
    conn: psycopg.Connection,
    lotes: Sequence[Path],
    *,
    validar: Callable[[Path], list[str]],
    baixar: Baixar = download.baixar,
    extrair: Extrair = extracao.extrair,
) -> Resumo:
    """Ingere os lotes e devolve o resumo, também gravado em ``silver.execucao_pipeline``.

    ``validar`` devolve os erros do lote (lista vazia = válido). ``conn`` não pode ter transação aberta.

    Raises:
        ExecucaoEmAndamento: outra execução está em curso; nada é gravado.
        Exception: erro inesperado (ex.: banco fora do ar). A execução fica com status ``erro``.
    """
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise ValueError("a conexão não pode ter transação aberta")
    with _autocommit(conn), _trava(conn):
        # Com a trava na mão, uma execução ainda "em andamento" só pode ter sido interrompida.
        conn.execute(
            "UPDATE silver.execucao_pipeline SET status = 'erro', concluido_em = now(), resumo = %s"
            " WHERE pipeline = %s AND status = 'em_andamento'",
            (Jsonb({"erro": "interrompida"}), PIPELINE),
        )
        id_execucao = _um(
            conn, "INSERT INTO silver.execucao_pipeline (pipeline) VALUES (%s) RETURNING id", (PIPELINE,)
        )[0]
        total = Counter(dict.fromkeys(CONTAGENS, 0))
        try:
            documentos: dict[str, _Documento] = {}
            for caminho in dict.fromkeys(lotes):
                novos, contagem = _carregar_lote(conn, caminho, validar, id_execucao)
                documentos |= {d.id: d for d in novos}
                total.update(contagem)
            for documento in documentos.values():
                total.update(_carregar_documento(conn, documento, baixar, extrair, id_execucao))
        except BaseException as erro:
            log.error("execucao_com_erro", exc_info=True, extra={"dados": {"id_execucao": str(id_execucao)}})
            with contextlib.suppress(psycopg.Error):  # sem conexão, a próxima execução corrige o status
                _finalizar(conn, id_execucao, "erro", {**total, "erro": type(erro).__name__})
            raise
        status: Status = "concluida_com_pendencias" if total["pendencias"] else "concluida"
        _finalizar(conn, id_execucao, status, dict(total))
        log.info(
            "execucao_concluida",
            extra={"dados": {"id_execucao": str(id_execucao), "status": status, **total}},
        )
        return Resumo(id_execucao, status, dict(total))


# --- execução ------------------------------------------------------------------------------


@contextlib.contextmanager
def _autocommit(conn: psycopg.Connection) -> Iterator[None]:
    """Nenhuma transação fica aberta fora dos blocos ``conn.transaction()``."""
    anterior = conn.autocommit
    conn.autocommit = True
    try:
        yield
    finally:
        if not conn.closed:
            conn.autocommit = anterior


@contextlib.contextmanager
def _trava(conn: psycopg.Connection) -> Iterator[None]:
    if not _um(conn, "SELECT pg_try_advisory_lock(%s)", (CHAVE_LOCK,))[0]:
        raise ExecucaoEmAndamento("já há uma execução do pipeline do acervo em andamento; tente mais tarde")
    try:
        yield
    finally:
        with contextlib.suppress(psycopg.Error):  # conexão caída já soltou a trava
            conn.execute("SELECT pg_advisory_unlock(%s)", (CHAVE_LOCK,))


def _finalizar(conn: psycopg.Connection, id_execucao: UUID, status: str, resumo: dict[str, Any]) -> None:
    conn.execute(
        "UPDATE silver.execucao_pipeline SET status = %s, resumo = %s, concluido_em = now() WHERE id = %s",
        (status, Jsonb(resumo), id_execucao),
    )


def _um(conn: psycopg.Connection, consulta: str, parametros: Any) -> tuple[Any, ...]:
    """Linha de uma consulta que sempre devolve uma."""
    linha = conn.execute(consulta, parametros).fetchone()
    if linha is None:
        raise LookupError("a consulta não devolveu linha")
    return linha


def _texto_gravavel(texto: str) -> str:
    """Remove o que o Postgres não aceita em ``text`` (NUL e surrogates soltos)."""
    return texto.replace("\x00", "").encode("utf-8", "replace").decode("utf-8")


# --- quarentena ----------------------------------------------------------------------------


def _quarentenar(
    conn: psycopg.Connection, erro: ErroAcervo, referencia: str, id_execucao: UUID
) -> Counter[str]:
    """Registra o problema e resolve os outros motivos da mesma etapa, que deixaram de ocorrer."""
    conn.execute(
        """
        INSERT INTO quarentena.registro AS r (etapa, referencia, motivo, detalhe, id_execucao)
        VALUES (%s, %s, %s, %s, %s)
        ON CONFLICT (etapa, referencia, motivo) DO UPDATE SET
            detalhe = excluded.detalhe,
            ocorrencias = r.ocorrencias + (r.id_execucao <> excluded.id_execucao)::int,
            id_execucao = excluded.id_execucao,
            atualizado_em = now(),
            resolvido_em = NULL
        """,
        (
            erro.etapa,
            referencia,
            erro.motivo,
            mascarar(_texto_gravavel(erro.detalhe))[:MAX_DETALHE],
            id_execucao,
        ),
    )
    log.warning(
        "quarentena", extra={"dados": {"etapa": erro.etapa, "referencia": referencia, "motivo": erro.motivo}}
    )
    return Counter(pendencias=1) + _resolver(conn, [erro.etapa], [referencia], exceto=erro.motivo)


def _resolver(
    conn: psycopg.Connection, etapas: list[Etapa], referencias: list[str], exceto: str = ""
) -> Counter[str]:
    resolvidas = conn.execute(
        "UPDATE quarentena.registro SET resolvido_em = now() WHERE resolvido_em IS NULL"
        " AND etapa = ANY(%s::text[]) AND referencia = ANY(%s::text[]) AND motivo <> %s",
        (etapas, referencias, exceto),
    ).rowcount
    return Counter(pendencias_resolvidas=resolvidas)


# --- lotes ---------------------------------------------------------------------------------


def _carregar_lote(
    conn: psycopg.Connection, caminho: Path, validar: Callable[[Path], list[str]], id_execucao: UUID
) -> tuple[list[_Documento], Counter[str]]:
    """Grava o lote e devolve os documentos a baixar (nenhum, se o lote for inválido)."""
    contagem = Counter(lotes=1)
    erros = validar(caminho)
    if erros:
        falha = ErroAcervo("validacao", "lote_invalido", f"{len(erros)} erro(s): " + "; ".join(erros))
    else:
        bruto = caminho.read_bytes()
        dados = json.loads(bruto)
        try:
            with conn.transaction():
                contagem += _gravar_lote(conn, caminho.name, bruto, dados, id_execucao)
            documentos = [
                _Documento(
                    id=d["id"],
                    url=d.get("url_arquivo") or d["url"],
                    fatos=[f["id"] for f in dados["fatos"] if f["documento_id"] == d["id"]],
                )
                for d in dados["documentos"]
            ]
            return documentos, contagem
        except (psycopg.DataError, psycopg.IntegrityError, UnicodeEncodeError) as erro:
            falha = ErroAcervo("validacao", "erro_gravacao", f"o banco recusou o lote: {type(erro).__name__}")
    with conn.transaction():
        contagem += _quarentenar(conn, falha, caminho.name, id_execucao)
    return [], contagem


def _gravar_lote(
    conn: psycopg.Connection, arquivo: str, bruto: bytes, dados: dict[str, Any], id_execucao: UUID
) -> Counter[str]:
    contagem: Counter[str] = Counter()
    contagem["lotes_novos"] = conn.execute(
        "INSERT INTO bronze.acervo_catalogo_raw (lote, origem_dado, sha256, conteudo, id_execucao)"
        " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (sha256) DO NOTHING",
        (dados["lote"], arquivo, hashlib.sha256(bruto).hexdigest(), Jsonb(dados), id_execucao),
    ).rowcount
    for d in dados["documentos"]:
        vigencia = d["vigencia"]
        linha = {
            **{c: d[c] for c in ("id", "titulo", "orgao", "tipo", "formato", "url", "data_acesso")},
            **{c: d.get(c) for c in ("numero_ato", "url_arquivo", "data_publicacao")},
            "versao_informada": d.get("versao"),
            "situacao": vigencia["situacao"],
            "vigencia_inicio": vigencia.get("inicio"),
            "vigencia_fim": vigencia.get("fim"),
            "alterado_por": vigencia.get("alterado_por", []),
            "servicos": d["servicos_relacionados"],
            "finalidade": d["finalidade"],
            "publico_alvo": d.get("publico_alvo", []),
            "confiabilidade": d["confiabilidade"],
            "id_execucao": id_execucao,
        }
        # Sem a trava, o curador poderia autorizar os metadados antigos entre os dois comandos.
        conn.execute("SELECT 1 FROM silver.documento WHERE id = %s FOR UPDATE", (d["id"],))
        contagem["autorizacoes_retiradas"] += _desautorizar_se_mudou(conn, linha)
        contagem["documentos_gravados"] += _upsert(conn, "documento", linha)
    for f in dados["fatos"]:
        linha = {
            **{
                c: f[c]
                for c in ("id", "documento_id", "tipo_fato", "afirmacao", "trecho_literal", "confianca")
            },
            "servico_codigo": f["servico"],
            "localizacao": Jsonb(f["localizacao"]),
            "id_execucao": id_execucao,
        }
        contagem["fatos_gravados"] += _upsert(conn, "fato", linha, _SEM_CONFERENCIA)
    contagem += _tratar_ausentes(conn, dados, id_execucao)
    return contagem + _resolver(conn, ["validacao"], [arquivo])


# Volta o fato para "ainda não conferido".
_SEM_CONFERENCIA = {
    "verificado": False,
    "similaridade": None,
    "pagina_encontrada": None,
    "versao_id": None,
    "verificado_em": None,
}
_SET_SEM_CONFERENCIA = ", ".join(
    f"{c} = {'false' if v is False else 'NULL'}" for c, v in _SEM_CONFERENCIA.items()
)


def _upsert(
    conn: psycopg.Connection, tabela: str, linha: dict[str, Any], ao_mudar: dict[str, Any] | None = None
) -> int:
    """Insere ou atualiza em ``silver`` pelo ``id``; linha igual não é tocada. Devolve as linhas gravadas.

    ``ao_mudar`` são colunas fora da ``linha`` que recebem um valor fixo quando algo muda.
    """
    comparadas = [sql.Identifier(c) for c in linha if c not in ("id", "id_execucao")]
    atribuicoes = [
        sql.SQL("{0} = excluded.{0}").format(c) for c in (*comparadas, sql.Identifier("id_execucao"))
    ] + [sql.SQL("{} = {}").format(sql.Identifier(c), sql.Literal(v)) for c, v in (ao_mudar or {}).items()]
    comando = sql.SQL(
        "INSERT INTO silver.{tabela} AS t ({colunas}) VALUES ({valores})"
        " ON CONFLICT (id) DO UPDATE SET {sets} WHERE ({atuais}) IS DISTINCT FROM ({novas})"
    ).format(
        tabela=sql.Identifier(tabela),
        colunas=sql.SQL(", ").join(map(sql.Identifier, linha)),
        valores=sql.SQL(", ").join(map(sql.Placeholder, linha)),
        sets=sql.SQL(", ").join(atribuicoes),
        atuais=sql.SQL(", ").join(sql.SQL("t.{}").format(c) for c in comparadas),
        novas=sql.SQL(", ").join(sql.SQL("excluded.{}").format(c) for c in comparadas),
    )
    return conn.execute(comando, linha).rowcount


def _tratar_ausentes(conn: psycopg.Connection, dados: dict[str, Any], id_execucao: UUID) -> Counter[str]:
    """O que saiu do lote fica no banco, mas fora de uso: documento não autorizado, fato não verificado."""

    def ausentes(tabela: str, colecao: str) -> list[str]:
        consulta = sql.SQL(
            "SELECT id FROM silver.{} WHERE split_part(id, '-', 1) = %s AND id <> ALL(%s::text[]) ORDER BY id"
        ).format(sql.Identifier(tabela))
        return [r[0] for r in conn.execute(consulta, (dados["lote"], [i["id"] for i in dados[colecao]]))]

    documentos, fatos = ausentes("documento", "documentos"), ausentes("fato", "fatos")
    contagem = Counter(documentos_ausentes=len(documentos), fatos_ausentes=len(fatos))
    if documentos or fatos:
        log.warning("ausentes_no_lote", extra={"dados": {"documentos": documentos, "fatos": fatos}})
    contagem["autorizacoes_retiradas"] = _desautorizar(conn, documentos, id_execucao)
    conn.execute(
        f"UPDATE silver.fato SET {_SET_SEM_CONFERENCIA}, id_execucao = %s"  # noqa: S608 (constante interna)
        " WHERE id = ANY(%s::text[]) AND verificado_em IS NOT NULL",
        (id_execucao, fatos),
    )
    contagem += _resolver(conn, ["download", "extracao"], documentos)
    return contagem + _resolver(conn, ["verificacao"], fatos)


_SEM_AUTORIZACAO = (
    "UPDATE silver.documento SET autorizado = false, autorizado_por = NULL, autorizado_em = NULL,"
    " versao_autorizada_id = NULL, id_execucao = %(id_execucao)s WHERE autorizado"
)
# O que o chatbot cita, em que assunto o documento aparece e o que define se a norma vale.
# Mudou, o curador precisa ver de novo.
_CITACAO_E_VIGENCIA = (
    "titulo",
    "orgao",
    "tipo",
    "numero_ato",
    "url",
    "url_arquivo",
    "situacao",
    "vigencia_inicio",
    "vigencia_fim",
    "alterado_por",
    "servicos",
    "confiabilidade",
)


def _desautorizar(conn: psycopg.Connection, documentos: list[str], id_execucao: UUID) -> int:
    return conn.execute(
        _SEM_AUTORIZACAO + " AND id = ANY(%(documentos)s::text[])",
        {"id_execucao": id_execucao, "documentos": documentos},
    ).rowcount


def _desautorizar_se_mudou(conn: psycopg.Connection, linha: dict[str, Any]) -> int:
    """Antes do upsert: sem isto, o texto já autorizado sairia citado com título ou URL que ninguém viu."""
    condicao = sql.SQL(" AND id = %(id)s AND ({}) IS DISTINCT FROM ({})").format(
        sql.SQL(", ").join(map(sql.Identifier, _CITACAO_E_VIGENCIA)),
        sql.SQL(", ").join(map(sql.Placeholder, _CITACAO_E_VIGENCIA)),
    )
    return conn.execute(sql.SQL(_SEM_AUTORIZACAO) + condicao, linha).rowcount


# --- documentos ----------------------------------------------------------------------------


def _carregar_documento(
    conn: psycopg.Connection, documento: _Documento, baixar: Baixar, extrair: Extrair, id_execucao: UUID
) -> Counter[str]:
    """Baixa, extrai, grava e confere um documento. Problema do item vai para a quarentena."""
    contagem = Counter(documentos=1)
    try:
        return contagem + _processar_documento(conn, documento, baixar, extrair, id_execucao)
    except (psycopg.DataError, psycopg.IntegrityError) as erro:  # a transação do documento foi desfeita
        falha = ErroAcervo("extracao", "erro_gravacao", f"o banco recusou o conteúdo: {type(erro).__name__}")
        with conn.transaction():
            return contagem + _quarentenar(conn, falha, documento.id, id_execucao)


def _processar_documento(
    conn: psycopg.Connection, documento: _Documento, baixar: Baixar, extrair: Extrair, id_execucao: UUID
) -> Counter[str]:
    id_ = documento.id
    falha: ErroAcervo | None = None
    arquivo = arquivo_id = texto = None
    try:
        arquivo = _etapa("download", baixar, documento.url)
        arquivo_id = _arquivo_ja_extraido(conn, id_, arquivo.sha256)
        if arquivo_id is None:
            texto = _etapa("extracao", extrair, arquivo.conteudo, arquivo.mime)
            if arquivo.mime == download.MIME_HTML and (em_uso := _versao_com_texto(conn, id_, texto)):
                arquivo_id, texto = em_uso, None
    except ErroAcervo as erro:
        falha = erro
    if arquivo and arquivo_id is None:  # o original fica guardado mesmo quando a extração falha
        arquivo_id = _guardar_arquivo(conn, arquivo, id_execucao)

    # Arquivo sem texto vira versão à espera de OCR. HTML sem texto ou com pouco texto é página de bloqueio,
    # manutenção ou montada por JavaScript: não há o que o OCR ler, e a versão boa continua em uso.
    ativar = falha is None or (
        falha.motivo == "sem_texto" and arquivo is not None and arquivo.mime != download.MIME_HTML
    )
    contagem: Counter[str] = Counter()
    with conn.transaction():
        if arquivo and arquivo_id and ativar:
            contagem += _ativar_versao(conn, id_, arquivo_id, arquivo.url_final, texto, id_execucao)
        if falha is None or falha.etapa != "download":
            contagem += _resolver(conn, ["download"], [id_])
        if falha is None:
            contagem += _resolver(conn, ["extracao"], [id_])
        else:
            contagem += _quarentenar(conn, falha, id_, id_execucao)
        # Mesmo com falha no download: o lote pode ter mudado um fato da versão que já estava ativa.
        return contagem + _conferir_fatos(conn, documento, id_execucao)


def _etapa[**P, R](nome: Etapa, funcao: Callable[P, R], *args: P.args, **kwargs: P.kwargs) -> R:
    """Chama a etapa; exceção imprevista vira ``ErroAcervo``, para não interromper os outros documentos."""
    try:
        return funcao(*args, **kwargs)
    except ErroAcervo:
        raise
    except Exception as erro:
        log.exception("etapa_com_erro_inesperado", extra={"dados": {"etapa": nome}})
        raise ErroAcervo(nome, "erro_inesperado", f"falha não prevista: {type(erro).__name__}") from erro


def _arquivo_ja_extraido(conn: psycopg.Connection, documento_id: str, sha256: str) -> UUID | None:
    """Versão já lida não é extraída de novo; a que aguarda OCR é, porque o extrator pode ter mudado."""
    linha = conn.execute(
        "SELECT a.id FROM silver.documento_versao v JOIN bronze.arquivo a ON a.id = v.arquivo_id"
        " WHERE v.documento_id = %s AND a.sha256 = %s AND v.status_extracao = 'extraido'",
        (documento_id, sha256),
    ).fetchone()
    return linha[0] if linha else None


def _guardar_arquivo(conn: psycopg.Connection, arquivo: ArquivoBaixado, id_execucao: UUID) -> UUID:
    """Guarda o original em bronze; conteúdo repetido reaproveita a linha."""
    conn.execute(
        "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado, id_execucao)"
        " VALUES (%s, %s, %s, %s, 'acervo', %s) ON CONFLICT (sha256, origem_dado) DO NOTHING",
        (arquivo.sha256, arquivo.mime, len(arquivo.conteudo), arquivo.conteudo, id_execucao),
    )
    consulta = "SELECT id FROM bronze.arquivo WHERE sha256 = %s AND origem_dado = 'acervo'"
    return _um(conn, consulta, (arquivo.sha256,))[0]


def _versao_com_texto(conn: psycopg.Connection, documento_id: str, texto: TextoExtraido) -> UUID | None:
    """Arquivo da versão ativa, se o texto dela for igual a ``texto``.

    Portais trocam o código da página a cada acesso (token, script). Sem isto, cada execução criaria uma
    versão e retiraria a autorização do curador com o mesmo texto.
    """
    linhas = conn.execute(
        "SELECT v.arquivo_id, p.numero, p.texto FROM silver.documento_versao v"
        " JOIN silver.documento_pagina p ON p.versao_id = v.id"
        " WHERE v.documento_id = %s AND v.ativa AND v.status_extracao = 'extraido' ORDER BY p.numero",
        (documento_id,),
    ).fetchall()
    iguais = [(n, t) for _, n, t in linhas] == [(p.numero, _texto_gravavel(p.texto)) for p in texto.paginas]
    return linhas[0][0] if linhas and iguais else None


def _ativar_versao(
    conn: psycopg.Connection,
    documento_id: str,
    arquivo_id: UUID,
    url_final: str,
    texto: TextoExtraido | None,
    id_execucao: UUID,
) -> Counter[str]:
    """Deixa ativa a versão do arquivo baixado. Se o conteúdo em uso mudou, retira a autorização.

    ``texto`` nulo: a versão já estava extraída ou o arquivo não tem texto.
    """
    existente = conn.execute(
        "SELECT id, ativa FROM silver.documento_versao WHERE documento_id = %s AND arquivo_id = %s",
        (documento_id, arquivo_id),
    ).fetchone()
    if existente and existente[1] and texto is None:
        return Counter()

    contagem = Counter(autorizacoes_retiradas=_desautorizar(conn, [documento_id], id_execucao))
    conn.execute(
        "UPDATE silver.documento_versao SET ativa = false WHERE documento_id = %s AND ativa", (documento_id,)
    )
    if existente:
        versao_id, estava_ativa = existente
        conn.execute("UPDATE silver.documento_versao SET ativa = true WHERE id = %s", (versao_id,))
        contagem["versoes_reativadas"] += not estava_ativa
    else:
        versao_id = _um(
            conn,
            "INSERT INTO silver.documento_versao"
            " (documento_id, versao, arquivo_id, url_final, status_extracao, id_execucao)"
            " SELECT %(doc)s, coalesce(max(versao), 0) + 1, %(arquivo)s, %(url)s, 'aguarda_ocr', %(execucao)s"
            " FROM silver.documento_versao WHERE documento_id = %(doc)s RETURNING id",
            {"doc": documento_id, "arquivo": arquivo_id, "url": url_final, "execucao": id_execucao},
        )[0]
        contagem["versoes_novas"] += 1
    if texto is not None:
        conn.execute(
            "UPDATE silver.documento_versao SET status_extracao = 'extraido', extrator = %s WHERE id = %s",
            (texto.extrator, versao_id),
        )
        conn.execute("DELETE FROM silver.documento_pagina WHERE versao_id = %s", (versao_id,))
        with conn.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO silver.documento_pagina (versao_id, numero, texto) VALUES (%s, %s, %s)",
                [(versao_id, p.numero, _texto_gravavel(p.texto)) for p in texto.paginas],
            )
    conn.execute(
        f"UPDATE silver.fato SET {_SET_SEM_CONFERENCIA} WHERE documento_id = %s",  # noqa: S608 (constante)
        (documento_id,),
    )
    return contagem


# --- conferência ---------------------------------------------------------------------------

# Cada página sozinha e cada quebra entre páginas seguidas (1 e 3 não são, se a 2 for imagem). Da quebra
# entra só o entorno, e ela só conta se for melhor que as duas páginas: senão, um número solto na página
# ao lado validaria um trecho divergente.
_CONFERIR = """
WITH pagina AS MATERIALIZED (
    SELECT p.numero, c.similaridade, c.numeros_conferem,
           CASE WHEN lead(p.numero) OVER ordem = p.numero + 1 THEN
               right(rtrim(p.texto, E' \\n\\r\\t\\f'), 2 * length(%(trecho)s)) || E'\\n'
               || left(ltrim(lead(p.texto) OVER ordem, E' \\n\\r\\t\\f'), 2 * length(%(trecho)s))
           END AS quebra,
           greatest(c.similaridade, lead(c.similaridade) OVER ordem) AS melhor_sozinha
    FROM silver.documento_pagina p, LATERAL silver.conferir_trecho(%(trecho)s, p.texto) c
    WHERE p.versao_id = %(versao)s
    WINDOW ordem AS (ORDER BY p.numero)
), candidato AS (
    SELECT numero, similaridade, numeros_conferem FROM pagina
    UNION ALL
    SELECT p.numero, c.similaridade, c.numeros_conferem
    FROM pagina p, LATERAL silver.conferir_trecho(%(trecho)s, p.quebra) c
    WHERE p.quebra IS NOT NULL AND c.similaridade > p.melhor_sozinha
)
SELECT numero, similaridade, numeros_conferem FROM candidato
ORDER BY (similaridade >= %(minima)s AND numeros_conferem) DESC, similaridade DESC, numero
LIMIT 1
"""


def _conferir_fatos(conn: psycopg.Connection, documento: _Documento, id_execucao: UUID) -> Counter[str]:
    """Confere na versão ativa os fatos ainda não verificados. Sem texto extraído, não há o que conferir."""
    contagem: Counter[str] = Counter()
    versao = conn.execute(
        "SELECT id FROM silver.documento_versao"
        " WHERE documento_id = %s AND ativa AND status_extracao = 'extraido'",
        (documento.id,),
    ).fetchone()
    if versao is None:
        return contagem
    fatos = conn.execute(
        "SELECT id, trecho_literal FROM silver.fato WHERE id = ANY(%s::text[]) AND NOT verificado"
        " ORDER BY id",
        (documento.fatos,),
    ).fetchall()
    for fato_id, trecho in fatos:
        pagina, similaridade, numeros_conferem = conn.execute(
            _CONFERIR, {"trecho": trecho, "versao": versao[0], "minima": SIMILARIDADE_MINIMA}
        ).fetchone() or (None, 0, False)
        encontrado = similaridade >= SIMILARIDADE_MINIMA
        verificado = encontrado and numeros_conferem
        conn.execute(
            "UPDATE silver.fato SET verificado = %s, similaridade = %s, pagina_encontrada = %s,"
            " versao_id = %s, verificado_em = now(), id_execucao = %s WHERE id = %s",
            (verificado, similaridade, pagina if encontrado else None, versao[0], id_execucao, fato_id),
        )
        contagem["fatos_conferidos"] += 1
        if verificado:
            contagem["fatos_verificados"] += 1
            contagem += _resolver(conn, ["verificacao"], [fato_id])
        elif encontrado:
            detalhe = f"trecho parecido na página {pagina} ({similaridade}), mas com número diferente"
            falha = ErroAcervo("verificacao", "numero_divergente", detalhe)
            contagem += _quarentenar(conn, falha, fato_id, id_execucao)
        else:
            detalhe = f"melhor semelhança {similaridade}; mínimo {SIMILARIDADE_MINIMA}"
            falha = ErroAcervo("verificacao", "trecho_nao_encontrado", detalhe)
            contagem += _quarentenar(conn, falha, fato_id, id_execucao)
    return contagem
