"""Anonimização da conta a pedido do titular (RF25, RNF-LGPD-05, #49).

O pedido, a reconfirmação da senha e o registro em auditoria são do Núcleo (#39). Aqui fica só o
que muda no banco.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from seplag_ia.core.erros import Conflito, NaoEncontrado
from seplag_ia.dados.retencao import apagar_arquivos_sem_uso

TEXTO_REMOVIDO = "[conteúdo removido a pedido do titular]"
NOME_REMOVIDO = "Conta removida"

_PARTES = {
    "solicitacoes": sql.SQL("(SELECT id FROM app.solicitacao WHERE usuario_id = %(u)s)"),
    # alvo é texto livre, então a busca é só pelo identificador, que não se repete entre as tabelas.
    "execucoes": sql.SQL(
        "(SELECT id FROM audit.execucao_agente WHERE alvo_id IN ("
        " SELECT id FROM app.solicitacao WHERE usuario_id = %(u)s"
        " UNION ALL SELECT id FROM app.conversa WHERE usuario_id = %(u)s"
        " UNION ALL SELECT m.id FROM app.mensagem m JOIN app.conversa c ON c.id = m.conversa_id"
        " WHERE c.usuario_id = %(u)s))"
    ),
}

# Na ordem: as chamadas do agente são achadas pelas mensagens, então vêm antes de apagar as conversas.
_COMANDOS = {
    "chamada_ferramenta": "UPDATE audit.chamada_ferramenta SET entrada = NULL, saida = NULL"
    " WHERE num_nonnulls(entrada, saida) > 0 AND execucao_id IN {execucoes}",
    "execucao_agente": "UPDATE audit.execucao_agente SET erro = NULL"
    " WHERE erro IS NOT NULL AND id IN {execucoes}",
    "conversa": "DELETE FROM app.conversa WHERE usuario_id = %(u)s",
    "otp": "DELETE FROM app.otp WHERE usuario_id = %(u)s",
    "sessao": "DELETE FROM app.sessao WHERE usuario_id = %(u)s",
    "idempotencia": "DELETE FROM app.idempotencia WHERE usuario_id = %(u)s",
    "usuario_papel": "DELETE FROM app.usuario_papel WHERE usuario_id = %(u)s",
    "notificacao": "DELETE FROM app.notificacao WHERE usuario_id = %(u)s",
    # Avisos da equipe sobre solicitações do titular continuam, sem o texto.
    "notificacao_da_equipe": "UPDATE app.notificacao SET texto = NULL, email_erro = NULL"
    " WHERE solicitacao_id IN {solicitacoes}",
    "historico_situacao": "UPDATE app.historico_situacao SET motivo = %(texto)s"
    " WHERE motivo IS NOT NULL AND solicitacao_id IN {solicitacoes}",
    "revisao": "UPDATE app.revisao SET justificativa = %(texto)s"
    " WHERE justificativa IS NOT NULL AND alvo_tipo = 'dicionario_resposta'"
    " AND alvo_id IN (SELECT id FROM app.dicionario_resposta WHERE solicitacao_id IN {solicitacoes})",
    "dicionario_resposta": "UPDATE app.dicionario_resposta SET conteudo = %(removido)s"
    " WHERE solicitacao_id IN {solicitacoes}",
    "solicitacao": "UPDATE app.solicitacao SET descricao_cifrado = %(descricao)s, campos = %(vazio)s,"
    " campos_cifrado = NULL, pendencias = '[]', idempotency_key = NULL WHERE usuario_id = %(u)s",
    "usuario": "UPDATE app.usuario SET nome_cifrado = NULL, cpf_cifrado = NULL, cpf_hmac = NULL,"
    " email_cifrado = NULL, email_hmac = NULL, telefone_cifrado = NULL, senha_hash = NULL,"
    " nome_exibicao = %(nome)s, status = 'desativado', falhas_login = 0, bloqueado_ate = NULL,"
    " ultimo_login_em = NULL, anonimizado_em = now() WHERE id = %(u)s",
}


def anonimizar_titular(
    conn: psycopg.Connection[Any], usuario_id: UUID, descricao_removida_cifrada: bytes
) -> dict[str, int]:
    """Elimina os dados pessoais da conta, numa transação só, e devolve as linhas afetadas por tabela.

    Entrada: conexão em ``READ COMMITTED`` com o papel ``seplag_app``, a conta e :data:`TEXTO_REMOVIDO`
    já cifrado com a chave da aplicação (a descrição da solicitação é obrigatória e sempre cifrada).

    Continuam: protocolo, serviço, datas, situações, decisões, aceites dos termos e auditoria, ligados
    só ao identificador interno. Conta já anonimizada devolve ``{}``.

    Erros: ``NaoEncontrado`` se a conta não existe; ``Conflito`` se há solicitação em andamento, porque
    sem os dados ela não poderia ser respondida.
    """
    with conn.transaction():
        conta = conn.execute(
            "SELECT anonimizado_em FROM app.usuario WHERE id = %s FOR UPDATE", (usuario_id,)
        ).fetchone()
        if conta is None:
            raise NaoEncontrado("Conta não encontrada.")
        if conta[0] is not None:
            return {}
        aberta = conn.execute(
            "SELECT 1 FROM app.solicitacao WHERE usuario_id = %s"
            " AND situacao NOT IN ('respondida', 'cancelada', 'cancelada_por_decurso') LIMIT 1",
            (usuario_id,),
        ).fetchone()
        if aberta:
            raise Conflito("Há solicitação em andamento. Conclua ou cancele antes de excluir a conta.")

        parametros = {
            "u": usuario_id,
            "texto": TEXTO_REMOVIDO,
            "nome": NOME_REMOVIDO,
            "removido": Jsonb({"removido": True}),
            "vazio": Jsonb({}),
            "descricao": descricao_removida_cifrada,
        }
        arquivos = [
            linha[0]
            for linha in conn.execute(
                sql.SQL(
                    "DELETE FROM app.anexo WHERE usuario_id = %(u)s OR solicitacao_id IN {solicitacoes}"
                    " RETURNING arquivo_id"
                ).format(**_PARTES),
                {"u": usuario_id},
            )
        ]
        contagens = {"anexo": len(arquivos)}
        for tabela, comando in _COMANDOS.items():
            contagens[tabela] = conn.execute(sql.SQL(comando).format(**_PARTES), parametros).rowcount
        contagens["arquivo"] = apagar_arquivos_sem_uso(conn, arquivos)
    return contagens
