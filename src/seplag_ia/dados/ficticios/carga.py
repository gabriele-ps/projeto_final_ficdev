"""Carga do lote no Postgres. É o único ponto que conhece as tabelas e colunas do banco (#11).

Idempotência por lote: tudo entra numa transação, então o lote está inteiro ou ausente. Repetir a carga não
altera nada.

O que fica de fora, de propósito:

- CPF, nome completo, e-mail e telefone: as colunas cifradas ficam nulas, porque a chave pertence à aplicação
  (#26). As colunas de HMAC recebem ``ficticio:<id>``, que não é HMAC de nada.
- Cifra do texto livre: as colunas ``*_cifrado`` de conversas, mensagens, solicitações e complementações
  recebem o texto fictício legível, com o prefixo ``PREFIXO_SEM_CIFRA``, porque a forma de cifrar ainda será
  definida na #37. Quem tentar decifrar essas linhas terá erro.
- Senha: ``senha_hash`` fica nulo e as contas entram como ``pendente``. Ninguém entra com elas.
- ``app.notificacao``: é a fila de e-mails; preenchê-la dispararia envios.
- ``audit.evento``: não aceita exclusão, e registros fictícios ficariam para sempre na cadeia.

Em ``audit.execucao_agente``, ``correlation_id`` recebe ``ficticio:<lote_id>``, para separar o custo inventado
do real.

``app.solicitacao.atualizado_em`` fica com a hora da carga, porque um trigger o redefine a cada UPDATE.
As datas simuladas do andamento estão em ``app.historico_situacao.ocorrido_em``.
"""

from __future__ import annotations

import ipaddress
import os
import re
from collections import defaultdict
from collections.abc import Iterable, Mapping
from typing import Any
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from seplag_ia.core.config import carregar_configuracao
from seplag_ia.dados.ficticios.modelo import Conjunto, Solicitacao, Transicao

AMBIENTES_PERMITIDOS = frozenset({"desenvolvimento", "teste"})
_HOSTS_LOCAIS = frozenset({"localhost", "db"})  # "db" é o serviço do Docker Compose
_CHAVE_LOCK = 7_300_000_043
PREFIXO_SEM_CIFRA = b"ficticio:sem-cifra:"


class CargaRecusada(Exception):
    """A carga não pode rodar neste destino."""


def _host_local(host: str) -> bool:
    if host in _HOSTS_LOCAIS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def validar_destino(url: str, ambiente: Mapping[str, str] | None = None) -> str:
    """Devolve a URL no formato do psycopg, ou recusa se o destino não for um banco local de desenvolvimento.

    Raises:
        CargaRecusada: ambiente diferente de desenvolvimento/teste, URL inválida ou servidor não local.
    """
    env = os.environ if ambiente is None else ambiente
    try:
        configurado = carregar_configuracao(env).ambiente
    except ValueError:
        raise CargaRecusada("configuração de ambiente inválida") from None
    if configurado not in AMBIENTES_PERMITIDOS:
        raise CargaRecusada(f"ambiente {configurado!r} não aceita dados fictícios")
    normalizada = re.sub(r"^postgres(?:ql)?(?:\+\w+)?://", "postgresql://", url.strip())
    try:
        dados = conninfo_to_dict(normalizada)
    except psycopg.Error:
        raise CargaRecusada("DATABASE_URL inválida") from None  # a mensagem original pode conter a senha
    # PGHOSTADDR e PGSERVICE podem desviar a conexão sem aparecer na URL.
    if "service" in dados or env.get("PGHOSTADDR") or env.get("PGSERVICE"):
        raise CargaRecusada("informe o servidor em DATABASE_URL, sem PGSERVICE nem PGHOSTADDR")
    hosts = [h for campo in ("host", "hostaddr") for h in str(dados.get(campo) or "").split(",") if h]
    if not hosts or not all(_host_local(h) for h in hosts):
        raise CargaRecusada("a carga só aceita banco local (localhost ou o serviço db do Compose)")
    return normalizada


def carregar(conjunto: Conjunto, conexao: psycopg.Connection) -> bool:
    """Grava o lote. Devolve ``False``, sem alterar nada, se ele já estava no banco.

    Quem chama deve ter validado o destino com :func:`validar_destino`.
    """
    with conexao.transaction(), conexao.cursor() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(%s)", (_CHAVE_LOCK,))
        cur.execute("SELECT 1 FROM app.usuario WHERE id = %s", (conjunto.usuarios[0].id,))
        if cur.fetchone():
            return False
        _carregar_usuarios(cur, conjunto)
        _carregar_chat(cur, conjunto)
        protocolos = _carregar_solicitacoes(cur, conjunto)
        _carregar_respostas(cur, conjunto, protocolos)
        _carregar_execucoes(cur, conjunto)
    return True


def _inserir(cur: psycopg.Cursor, tabela: str, colunas: str, linhas: Iterable[tuple[Any, ...]]) -> None:
    nomes = colunas.split()
    comando = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
        sql.Identifier(*tabela.split(".")),
        sql.SQL(", ").join(map(sql.Identifier, nomes)),
        sql.SQL(", ").join([sql.Placeholder()] * len(nomes)),
    )
    cur.executemany(comando, list(linhas))


def _sem_cifra(texto: str) -> bytes:
    """Marca o texto fictício que ocupa uma coluna cifrada sem estar cifrado."""
    return PREFIXO_SEM_CIFRA + texto.encode("utf-8")


def _campos(registro: object, nomes: str) -> tuple[Any, ...]:
    return tuple(getattr(registro, nome) for nome in nomes.split())


def _inserir_direto(cur: psycopg.Cursor, tabela: str, colunas: str, registros: Iterable[object]) -> None:
    """Para as tabelas em que a coluna e o campo do registro têm o mesmo nome."""
    _inserir(cur, tabela, colunas, (_campos(r, colunas) for r in registros))


def _carregar_usuarios(cur: psycopg.Cursor, c: Conjunto) -> None:
    _inserir(
        cur,
        "app.usuario",
        "id nome_exibicao cpf_hmac email_hmac status criado_em atualizado_em",
        (
            (
                u.id,
                u.nome_exibicao,
                f"ficticio:{u.id}" if u.cpf_ficticio else None,
                f"ficticio:{u.id}",
                "pendente",
                u.criado_em,
                u.criado_em,
            )
            for u in c.usuarios
        ),
    )
    papeis = ((u.id, u.papel, u.criado_em) for u in c.usuarios)
    _inserir(cur, "app.usuario_papel", "usuario_id papel atribuido_em", papeis)


def _carregar_chat(cur: psycopg.Cursor, c: Conjunto) -> None:
    colunas = "id usuario_id tags criado_em atualizado_em"
    _inserir(
        cur,
        "app.conversa",
        f"{colunas} titulo_cifrado",
        ((*_campos(x, colunas), _sem_cifra(x.titulo)) for x in c.conversas),
    )
    colunas = "id conversa_id papel tags teve_evidencia oferta_solicitacao bloqueada_por_guardrail criado_em"
    _inserir(
        cur,
        "app.mensagem",
        f"{colunas} conteudo_cifrado",
        ((*_campos(m, colunas), _sem_cifra(m.conteudo)) for m in c.mensagens),
    )
    _inserir_direto(
        cur, "app.citacao", "id mensagem_id indice documento_id titulo url trecho data_acesso", c.citacoes
    )
    _inserir_direto(cur, "app.feedback", "mensagem_id avaliacao motivo criado_em", c.feedbacks)


def _carregar_solicitacoes(cur: psycopg.Cursor, c: Conjunto) -> dict[UUID, str]:
    """Insere cada solicitação como ``recebida`` e refaz o andamento. Devolve os protocolos do banco."""
    andamento: dict[UUID, list[Transicao]] = defaultdict(list)
    for transicao in c.historico:
        andamento[transicao.solicitacao_id].append(transicao)
    protocolos = {}
    for s in c.solicitacoes:
        protocolos[s.id] = _inserir_solicitacao(cur, s)
        for t in andamento[s.id]:
            if t.de is not None:
                cur.execute(
                    "UPDATE app.solicitacao SET situacao = %s, versao = versao + 1 WHERE id = %s",
                    (t.para, s.id),
                )
    _inserir_direto(
        cur,
        "app.historico_situacao",
        "solicitacao_id de para ator_id ator_papel motivo automatica ocorrido_em",
        c.historico,
    )
    colunas = "id solicitacao_id ator_id registrado_em respondido_em"
    _inserir(
        cur,
        "app.pedido_complementacao",
        f"{colunas} pendencias mensagem_cifrado resposta_cifrado",
        (
            (
                *_campos(pedido, colunas),
                Jsonb(pedido.pendencias),
                None if pedido.mensagem is None else _sem_cifra(pedido.mensagem),
                None if pedido.resposta is None else _sem_cifra(pedido.resposta),
            )
            for pedido in c.pedidos_complementacao
        ),
    )
    return protocolos


def _inserir_solicitacao(cur: psycopg.Cursor, s: Solicitacao) -> str:
    colunas = "id usuario_id servico_codigo prazo prazo_sla responsavel_id conversa_id criado_em"
    cur.execute(
        """
        INSERT INTO app.solicitacao (id, usuario_id, servico_codigo, prazo, prazo_sla,
            responsavel_id, conversa_id, criado_em, descricao_cifrado, pendencias, idempotency_key)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING protocolo
        """,
        (*_campos(s, colunas), _sem_cifra(s.descricao), Jsonb(s.pendencias), f"ficticio:{s.id}"),
    )
    linha = cur.fetchone()
    assert linha is not None
    return linha[0]


def _carregar_respostas(cur: psycopg.Cursor, c: Conjunto, protocolos: Mapping[UUID, str]) -> None:
    # O banco não aceita uma versão que já nasça aprovada: ela entra em revisão e refaz o caminho até o fim.
    colunas = "id solicitacao_id versao origem editado_por criado_em"
    _inserir(
        cur,
        "app.dicionario_resposta",
        f"{colunas} situacao conteudo",
        (
            (
                *_campos(r, colunas),
                "aguardando_revisao" if r.situacao == "respondida" else r.situacao,
                Jsonb({**r.conteudo, "protocolo": protocolos[r.solicitacao_id]}),
            )
            for r in c.respostas
        ),
    )
    publicadas = [r for r in c.respostas if r.situacao == "respondida"]
    cur.executemany(
        "UPDATE app.dicionario_resposta SET situacao = 'aprovada' WHERE id = %s",
        [(r.id,) for r in publicadas],
    )
    cur.executemany(
        "UPDATE app.dicionario_resposta SET situacao = 'respondida', publicado_em = %s WHERE id = %s",
        [(r.publicado_em, r.id) for r in publicadas],
    )
    _inserir(
        cur,
        "app.revisao",
        "alvo_tipo alvo_id id versao decisao revisor_id justificativa decidido_em",
        (
            (
                "dicionario_resposta",
                r.resposta_id,
                *_campos(r, "id versao decisao revisor_id justificativa decidido_em"),
            )
            for r in c.revisoes
        ),
    )


def _carregar_execucoes(cur: psycopg.Cursor, c: Conjunto) -> None:
    origem = f"ficticio:{c.lote_id}"
    colunas = "id alvo alvo_id status custo_usd iniciado_em concluido_em"
    _inserir(
        cur,
        "audit.execucao_agente",
        f"{colunas} passos erro correlation_id",
        (
            (*_campos(e, colunas), 1, "erro.simulado" if e.status == "erro" else None, origem)
            for e in c.execucoes
        ),
    )
    # O id da chamada repete o da execução: há uma chamada por execução.
    colunas = "id modelo prompt_versao tokens_entrada tokens_saida custo_usd latencia_ms"
    _inserir(
        cur,
        "audit.chamada_llm",
        f"{colunas} execucao_id operacao status criado_em correlation_id",
        (
            (
                *_campos(e, colunas),
                e.id,
                # O chat responde em streaming; a minuta sai em formato estruturado.
                "transmitir" if e.alvo == "chat" else "completar_estruturado",
                "erro" if e.status == "erro" else "ok",
                e.iniciado_em,
                origem,
            )
            for e in c.execucoes
        ),
    )
