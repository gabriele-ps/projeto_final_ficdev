"""Mede as consultas críticas do banco com volume, num banco temporário (#50).

Uso: ``python scripts/medir_desempenho.py [--solicitacoes 50000] [--planos PASTA]``

Cria um banco com todas as migrações, enche com dados inventados, mede cada consulta com
``EXPLAIN (ANALYZE, BUFFERS)`` e apaga o banco. Só aceita servidor local. ``DATABASE_URL`` vem do
ambiente e nunca é impressa. O usuário precisa ser superusuário, como o do Docker Compose.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg

from seplag_ia.dados.retencao import aplicar_retencao
from seplag_ia.dados.titular import excluir_conversa

RAIZ = Path(__file__).resolve().parents[1]
REPETICOES = 5

_spec = importlib.util.spec_from_file_location("dicionario_medir", RAIZ / "scripts" / "gerar_dicionario.py")
dicionario = importlib.util.module_from_spec(_spec)
sys.modules["dicionario_medir"] = dicionario
_spec.loader.exec_module(dicionario)

# 10% das solicitações ficam abertas e 1% é do mesmo solicitante, para haver uma conta com muito dado.
# session_replication_role evita o custo dos triggers e das chaves estrangeiras, então a coerência depende
# destes comandos. {n} é o número de solicitações. Há uma conversa para cada duas, com quatro mensagens cada.
VOLUME = (
    """INSERT INTO app.usuario (id, nome_exibicao)
       SELECT md5('u' || i)::uuid, 'Conta ' || i FROM generate_series(0, {n} / 10) i""",
    """INSERT INTO app.conversa (id, usuario_id, tags, criado_em)
       SELECT md5('c' || i)::uuid, md5('u' || CASE WHEN i % 100 = 0 THEN 0 ELSE i % ({n} / 10) END)::uuid,
              ARRAY['SEP0' || (1 + i % 9)], now() - make_interval(hours => i % 8700)
       FROM generate_series(1, {n} / 2) i""",
    """INSERT INTO app.mensagem (id, conversa_id, papel, conteudo_cifrado, tags, teve_evidencia, criado_em)
       SELECT md5('m' || i || '-' || j)::uuid, md5('c' || i)::uuid,
              CASE WHEN j % 2 = 1 THEN 'usuario' ELSE 'assistente' END, convert_to(repeat('x', 300), 'UTF8'),
              CASE WHEN j % 2 = 1 THEN ARRAY['SEP0' || (1 + i % 9)] ELSE '{{}}' END,
              CASE WHEN j % 2 = 0 THEN i % 5 > 0 END, now() - make_interval(hours => i % 8700, mins => 10 - j)
       FROM generate_series(1, {n} / 2) i, generate_series(1, 4) j""",
    """INSERT INTO silver.execucao_pipeline (id, pipeline) VALUES (md5('p')::uuid, 'medicao')""",
    """INSERT INTO silver.documento (id, titulo, orgao, tipo, formato, url, data_acesso, situacao, servicos,
                                     finalidade, confiabilidade, id_execucao)
       SELECT 'SEP0' || (1 + i % 9) || '-DOC-' || lpad(i::text, 3, '0'), 'Norma', 'Órgão', 'lei', 'pdf',
              'https://exemplo.invalid', '2026-11-01', 'vigente', ARRAY['SEP0' || (1 + i % 9)], 'teste',
              'oficial_primaria', md5('p')::uuid
       FROM generate_series(1, 200) i""",
    """INSERT INTO app.citacao (mensagem_id, indice, documento_id, titulo, url, trecho, data_acesso)
       SELECT m.id, k, 'SEP0' || (1 + d % 9) || '-DOC-' || lpad(d::text, 3, '0'), 'Norma',
              'https://exemplo.invalid', 'trecho', '2026-11-01'
       FROM app.mensagem m, generate_series(1, 2) k, LATERAL (SELECT 1 + (m.ordem * k) % 200 AS d) x
       WHERE m.teve_evidencia""",
    """INSERT INTO app.feedback (mensagem_id, avaliacao)
       SELECT id, CASE WHEN ordem % 8 = 0 THEN 'negativo' ELSE 'positivo' END
       FROM app.mensagem WHERE papel = 'assistente' AND ordem % 4 = 0""",
    """INSERT INTO app.solicitacao (id, protocolo, usuario_id, servico_codigo, descricao_cifrado, situacao,
                                    prazo_sla, responsavel_id, conversa_id, criado_em)
       SELECT md5('s' || i)::uuid, 'SEPLAG-2026-' || lpad(i::text, 6, '0'),
              md5('u' || CASE WHEN i % 100 = 0 THEN 0 ELSE i % ({n} / 10) END)::uuid,
              (ARRAY['SEP01', 'SEP06', 'SEP07', 'SEP09'])[1 + i % 4], convert_to(repeat('x', 400), 'UTF8'),
              CASE WHEN i % 10 = 0 THEN (ARRAY['aguardando_revisao', 'em_correcao',
                                              'aguardando_complementacao', 'em_processamento']
                                              )[1 + i / 10 % 4]
                   WHEN i % 10 = 1 THEN 'cancelada' ELSE 'respondida' END,
              current_date + (i / 10 % 20) - 5, md5('u' || i / 10 % 7)::uuid,
              CASE WHEN i % 2 = 0 THEN md5('c' || i / 2)::uuid END, now() - make_interval(hours => i % 8700)
       FROM generate_series(1, {n}) i""",
    """INSERT INTO app.historico_situacao (solicitacao_id, de, para, ator_papel, motivo, ocorrido_em)
       SELECT s.id, p.de, p.para, 'sistema', 'motivo', s.criado_em + make_interval(hours => p.k)
       FROM app.solicitacao s, LATERAL (VALUES (0, NULL, 'recebida'), (1, 'recebida', 'em_processamento'),
            (2, 'em_processamento', 'aguardando_revisao'), (30, 'aguardando_revisao', 'aprovada'),
            (30, 'aprovada', 'respondida')) p (k, de, para)
       WHERE p.k < 3 OR s.situacao = 'respondida'""",
    """INSERT INTO app.dicionario_resposta (id, solicitacao_id, versao, conteudo, origem, situacao)
       SELECT md5('d' || id)::uuid, id, 1, '{{"texto": "x"}}', 'ia', 'aguardando_revisao'
       FROM app.solicitacao""",
    """INSERT INTO app.revisao (alvo_tipo, alvo_id, versao, decisao, revisor_id, decidido_em)
       SELECT 'dicionario_resposta', md5('d' || id)::uuid, 1, 'aprovar', responsavel_id,
              criado_em + interval '30 hours'
       FROM app.solicitacao WHERE situacao = 'respondida'""",
    """INSERT INTO app.notificacao (usuario_id, tipo, solicitacao_id, titulo, texto, email_status, criado_em)
       SELECT usuario_id, 'resposta_aprovada', id, 'Aviso', 'texto', 'enviada', criado_em
       FROM app.solicitacao""",
    """INSERT INTO audit.execucao_agente (id, alvo, alvo_id, status, iniciado_em)
       SELECT md5('e' || id)::uuid, 'processar_solicitacao', id, 'concluida', criado_em FROM app.solicitacao
       UNION ALL
       SELECT md5('e' || id)::uuid, 'chat', id, 'concluida', criado_em
       FROM app.mensagem WHERE papel = 'assistente'""",
    """INSERT INTO audit.chamada_llm (execucao_id, operacao, modelo, custo_usd, criado_em)
       SELECT id, 'completar', 'ficticio', 0.001, iniciado_em
       FROM audit.execucao_agente, generate_series(1, 2)""",
    """INSERT INTO audit.chamada_ferramenta (execucao_id, ferramenta, entrada, saida, status, criado_em)
       SELECT id, 'buscar_acervo', '{{"a": 1}}', '{{"b": 2}}', 'ok', iniciado_em
       FROM audit.execucao_agente""",
    """INSERT INTO app.sessao (usuario_id, criado_em)
       SELECT id, now() - make_interval(days => k) FROM app.usuario, generate_series(1, 5) k""",
)

_FILA = """SELECT s.protocolo, s.servico_codigo, s.situacao, s.criado_em, s.prazo_sla, u.nome_exibicao
    FROM app.solicitacao s LEFT JOIN app.usuario u ON u.id = s.responsavel_id
    WHERE s.situacao = ANY (ARRAY['aguardando_revisao', 'em_correcao']::text[]) {filtro}
    ORDER BY s.prazo_sla, s.criado_em, s.id LIMIT 20"""

# Nome, limite em milissegundos e consulta. Os limites são da equipe: tela em até 200 ms no banco, painel em
# até 3 s e rotina diária em até 60 s. O docs/01 só define tempo para o chat (RNF-UX-07).
CONSULTAS: tuple[tuple[str, int, str], ...] = (
    ("Fila: primeira página", 200, _FILA.format(filtro="")),
    ("Fila: atribuídas a mim", 200, _FILA.format(filtro="AND s.responsavel_id = md5('u3')::uuid")),
    (
        "Fila: total de itens",
        200,
        "SELECT count(*) FROM app.solicitacao"
        " WHERE situacao = ANY (ARRAY['aguardando_revisao', 'em_correcao']::text[])",
    ),
    (
        "Minhas solicitações",
        200,
        "SELECT * FROM app.solicitacao WHERE usuario_id = md5('u0')::uuid ORDER BY criado_em DESC LIMIT 20",
    ),
    (
        "Minhas conversas",
        200,
        "SELECT * FROM app.conversa WHERE usuario_id = md5('u0')::uuid AND NOT arquivada"
        " ORDER BY fixada DESC, atualizado_em DESC LIMIT 50",
    ),
    (
        "Mensagens e fontes de uma conversa",
        200,
        "SELECT m.*, (SELECT jsonb_agg(to_jsonb(c) ORDER BY c.indice) FROM app.citacao c"
        " WHERE c.mensagem_id = m.id)"
        " FROM app.mensagem m WHERE m.conversa_id = md5('c100')::uuid ORDER BY m.ordem",
    ),
    (
        "Linha do tempo da solicitação",
        200,
        "SELECT * FROM app.historico_situacao WHERE solicitacao_id = md5('s100')::uuid ORDER BY id",
    ),
    (
        "Avisos do usuário",
        200,
        "SELECT * FROM app.notificacao WHERE usuario_id = md5('u0')::uuid ORDER BY criado_em DESC LIMIT 20",
    ),
    (
        "Execuções do agente por alvo",
        200,
        "SELECT * FROM audit.execucao_agente WHERE alvo_id = ANY"
        " (ARRAY[md5('s100')::uuid, md5('s200')::uuid])",
    ),
    ("Painel: indicadores, sem filtro", 3000, "SELECT * FROM gold.indicadores()"),
    (
        "Painel: indicadores, 30 dias",
        3000,
        "SELECT * FROM gold.indicadores(current_date - 30, current_date)",
    ),
    ("Painel: T2, sem filtro", 3000, "SELECT * FROM gold.tab_t2()"),
    ("Painel: T6, sem filtro", 3000, "SELECT * FROM gold.tab_t6()"),
    ("Relatório: snapshot, sem filtro", 3000, "SELECT gold.snapshot_indicadores()"),
    (
        "Relatório: snapshot, 30 dias",
        3000,
        "SELECT gold.snapshot_indicadores(jsonb_build_object('inicio', current_date - 30))",
    ),
    ("Rotina: carga da gold", 60000, "SELECT gold.carregar()"),
    ("Rotina: qualidade dos dados", 60000, "SELECT qualidade.avaliar()"),
)


def encher(conn: psycopg.Connection[Any], solicitacoes: int) -> None:
    """Grava o volume e faz a primeira carga da gold."""
    conn.execute("SET session_replication_role = replica")
    for comando in VOLUME:
        conn.execute(comando.format(n=solicitacoes))
    conn.execute("SET session_replication_role = origin")
    conn.execute("VACUUM ANALYZE")
    conn.execute("SELECT gold.carregar()")
    conn.execute("VACUUM ANALYZE")


def leitura(plano: dict[str, Any]) -> str:
    """Tabelas lidas inteiras, para o relatório. O EXPLAIN não mostra o que uma função faz por dentro."""
    if plano["Node Type"] in ("Function Scan", "Result"):
        return "não visível (função)"
    return ", ".join(f"`{t}`" for t in sorted(tabelas_inteiras(plano)))


def tabelas_inteiras(no: dict[str, Any]) -> set[str]:
    """Tabelas que o plano lê do começo ao fim."""
    achadas = {no["Relation Name"]} if no.get("Node Type") == "Seq Scan" else set()
    return achadas.union(*(tabelas_inteiras(filho) for filho in no.get("Plans", [])))


def medir(conn: psycopg.Connection[Any], consulta: str, vezes: int) -> tuple[float, int, dict[str, Any]]:
    """Mediana do tempo (ms), blocos de 8 kB lidos e o último plano, com o papel da API."""
    tempos, plano = [], {}
    for _ in range(vezes):
        with conn.transaction(force_rollback=True):
            conn.execute("SET LOCAL ROLE seplag_app")
            linha = conn.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {consulta}").fetchone()
        plano = linha[0][0] if linha else {}
        tempos.append(plano["Planning Time"] + plano["Execution Time"])
    raiz = plano["Plan"]
    return statistics.median(tempos), raiz["Shared Hit Blocks"] + raiz["Shared Read Blocks"], plano


def _retencao(conn: psycopg.Connection[Any]) -> None:
    erros = [r.erro for r in aplicar_retencao(conn) if r.status == "erro"]
    if erros:
        raise RuntimeError(f"a retenção falhou: {erros}")


def medir_rotina(conn: psycopg.Connection[Any], rotina: Callable[[psycopg.Connection[Any]], None]) -> float:
    """Tempo (ms) de uma função Python, com o papel da API. Nada é gravado."""
    with conn.transaction(force_rollback=True):
        conn.execute("SET LOCAL ROLE seplag_app")
        inicio = time.monotonic()
        rotina(conn)
        return (time.monotonic() - inicio) * 1000


def _excluir_conversa(conn: psycopg.Connection[Any]) -> None:
    conta, conversa = conn.execute("SELECT usuario_id, id FROM app.conversa ORDER BY id LIMIT 1").fetchone()
    excluir_conversa(conn, conta, conversa)


# Nome, limite em milissegundos e função.
ROTINAS: tuple[tuple[str, int, Callable[[psycopg.Connection[Any]], None]], ...] = (
    ("Excluir uma conversa", 200, _excluir_conversa),
    ("Rotina: retenção (metade das conversas vencida)", 60000, _retencao),
)


def _relatorio(url: str, solicitacoes: int, planos: Path | None) -> int:
    """Imprime a tabela e devolve quantas consultas passaram do limite."""
    acima = 0
    with dicionario.banco_migrado(url) as conn:
        inicio = time.monotonic()
        encher(conn, solicitacoes)
        print(f"Volume: {solicitacoes} solicitações ({time.monotonic() - inicio:.0f} s)\n")
        print("| Consulta | Tempo (ms) | Limite (ms) | Blocos lidos | Tabelas lidas inteiras |")
        print("|---|---:|---:|---:|---|")
        for i, (nome, limite, consulta) in enumerate(CONSULTAS, 1):
            tempo, blocos, plano = medir(conn, consulta, 1 if nome.startswith("Rotina") else REPETICOES)
            print(f"| {nome} | {tempo:.1f} | {limite} | {blocos} | {leitura(plano['Plan'])} |", flush=True)
            acima += tempo > limite
            if planos and plano:
                planos.mkdir(parents=True, exist_ok=True)
                texto = json.dumps(plano, ensure_ascii=False, indent=2)
                (planos / f"{i:02d}.json").write_text(texto, encoding="utf-8")
        for nome, limite, rotina in ROTINAS:
            tempo = medir_rotina(conn, rotina)
            print(f"| {nome} | {tempo:.1f} | {limite} | | |", flush=True)
            acima += tempo > limite
    return acima


def main(argumentos: list[str] | None = None) -> int:
    analisador = argparse.ArgumentParser(description="Mede as consultas críticas num banco temporário.")
    analisador.add_argument("--solicitacoes", type=int, default=50_000)
    analisador.add_argument("--planos", type=Path, help="pasta onde gravar os planos em JSON")
    opcoes = analisador.parse_args(argumentos)
    url = os.environ.get("DATABASE_URL", "")
    migrate = dicionario.migrate
    if opcoes.solicitacoes < 1000:
        print("ERRO: use pelo menos 1000 solicitações.", file=sys.stderr)
        return 2
    if not url or migrate.url_malformada(url) or not dicionario._servidor_local(url):
        print("ERRO: defina DATABASE_URL com o endereço de um banco local.", file=sys.stderr)
        return 2
    try:
        acima = _relatorio(url, opcoes.solicitacoes, opcoes.planos)
    except migrate.ErroMigracao as erro:
        print(f"ERRO: {erro}", file=sys.stderr)
        return 2
    except psycopg.Error as erro:
        print(f"ERRO: {migrate.mascarar_texto(str(erro), url)}", file=sys.stderr)
        return 2
    print(f"\n{acima} consulta(s) acima do limite")
    return 1 if acima else 0


if __name__ == "__main__":
    sys.exit(main())
