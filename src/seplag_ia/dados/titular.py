"""Exclusão a pedido do titular: uma conversa ou a conta inteira (RF16, RF25, RNF-LGPD-05, #49).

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
    # alvo_id pode ser de três tabelas. A busca é só pelo identificador, que não se repete entre elas.
    "execucoes": sql.SQL(
        "(SELECT id FROM audit.execucao_agente WHERE alvo_id IN ("
        " SELECT id FROM app.solicitacao WHERE usuario_id = %(u)s"
        " UNION ALL SELECT id FROM app.conversa WHERE usuario_id = %(u)s"
        " UNION ALL SELECT m.id FROM app.mensagem m JOIN app.conversa c ON c.id = m.conversa_id"
        " WHERE c.usuario_id = %(u)s))"
    ),
}

# Na ordem: o que é achado pelas mensagens vem antes de apagar as conversas.
_COMANDOS = {
    # O relato não guarda a conta, mas o código de suporte pode levar a ela pelos registros do titular.
    "relato_acessibilidade": "UPDATE app.relato_acessibilidade SET codigo_suporte = NULL"
    " WHERE codigo_suporte::text IN ("
    " SELECT lower(correlation_id) FROM audit.evento WHERE ator_id = %(u)s OR entidade_id = %(u)s::text"
    " UNION ALL SELECT lower(correlation_id) FROM app.historico_situacao"
    " WHERE ator_id = %(u)s OR solicitacao_id IN {solicitacoes}"
    " UNION ALL SELECT lower(correlation_id) FROM audit.execucao_agente WHERE id IN {execucoes})",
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
    "preferencia_notificacao": "DELETE FROM app.preferencia_notificacao WHERE usuario_id = %(u)s",
    "preferencia_acessibilidade": "DELETE FROM app.preferencia_acessibilidade WHERE usuario_id = %(u)s",
    # Pelo e-mail também, porque só o convite aceito aponta para a conta. Vem antes de anular o HMAC dela.
    "convite": "DELETE FROM app.convite WHERE usuario_id = %(u)s"
    " OR email_hmac = (SELECT email_hmac FROM app.usuario WHERE id = %(u)s)",
    # Avisos da equipe sobre solicitações do titular continuam, sem o texto.
    "notificacao_da_equipe": "UPDATE app.notificacao SET texto = NULL, email_erro = NULL"
    " WHERE solicitacao_id IN {solicitacoes}",
    "historico_situacao": "UPDATE app.historico_situacao SET motivo = %(texto)s"
    " WHERE motivo IS NOT NULL AND solicitacao_id IN {solicitacoes}",
    "revisao": "UPDATE app.revisao SET justificativa = %(texto)s"
    " WHERE justificativa IS NOT NULL AND alvo_tipo = 'dicionario_resposta'"
    " AND alvo_id IN (SELECT id FROM app.dicionario_resposta WHERE solicitacao_id IN {solicitacoes})",
    "pedido_complementacao": "UPDATE app.pedido_complementacao SET pendencias = '[]',"
    " mensagem_cifrado = NULL, resposta_cifrado = NULL WHERE solicitacao_id IN {solicitacoes}",
    "solicitacao": "UPDATE app.solicitacao SET descricao_cifrado = %(descricao)s, campos = %(vazio)s,"
    " campos_cifrado = NULL, pendencias = '[]' WHERE usuario_id = %(u)s",
    # Depois de "solicitacao", que trava as linhas: quem grava a saída trava a solicitação e depois a etapa.
    "processamento_etapa": "DELETE FROM app.processamento_etapa WHERE solicitacao_id IN {solicitacoes}",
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
            "vazio": Jsonb({}),
            "descricao": descricao_removida_cifrada,
        }
        # Mesma ordem de travas da retenção (conversa, depois anexo), para uma não travar a outra.
        conn.execute("SELECT 1 FROM app.conversa WHERE usuario_id = %s FOR UPDATE", (usuario_id,))
        # O que um servidor anexou à solicitação de outra pessoa fica: pertence à solicitação.
        arquivos = [
            linha[0]
            for linha in conn.execute(
                sql.SQL(
                    "DELETE FROM app.anexo WHERE (usuario_id = %(u)s AND solicitacao_id IS NULL)"
                    " OR solicitacao_id IN {solicitacoes}"
                    " RETURNING arquivo_id"
                ).format(**_PARTES),
                {"u": usuario_id},
            )
        ]
        contagens = {"anexo": len(arquivos)}
        for tabela, comando in _COMANDOS.items():
            contagens[tabela] = conn.execute(sql.SQL(comando).format(**_PARTES), parametros).rowcount
        # Só o banco troca o conteúdo da resposta, e só depois de a conta estar anonimizada.
        respostas = conn.execute("SELECT app.remover_respostas_do_titular(%s)", (usuario_id,)).fetchone()
        contagens["dicionario_resposta"] = respostas[0] if respostas else 0
        contagens["arquivo"] = apagar_arquivos_sem_uso(conn, arquivos)
    return contagens


def excluir_conversa(conn: psycopg.Connection[Any], usuario_id: UUID, conversa_id: UUID) -> None:
    """Exclui uma conversa do titular, com tudo que ela deixa em outras tabelas.

    Use no lugar de um ``DELETE`` direto: depois dele, não há mais como achar o texto que o agente
    guardou sobre a conversa. Anexo que foi para uma solicitação fica com ela.

    Entrada: conexão com o papel ``seplag_app``, o dono e a conversa. Erro: ``NaoEncontrado`` se a
    conversa não existe ou é de outra pessoa.
    """
    with conn.transaction():
        dona = conn.execute(
            "SELECT 1 FROM app.conversa WHERE id = %s AND usuario_id = %s FOR UPDATE",
            (conversa_id, usuario_id),
        ).fetchone()
        if dona is None:
            raise NaoEncontrado("Conversa não encontrada.")
        mensagens = [
            linha[0]
            for linha in conn.execute("SELECT id FROM app.mensagem WHERE conversa_id = %s", (conversa_id,))
        ]
        alvos = [conversa_id, *mensagens]
        conn.execute(
            "UPDATE audit.chamada_ferramenta SET entrada = NULL, saida = NULL"
            " WHERE execucao_id IN (SELECT id FROM audit.execucao_agente WHERE alvo_id = ANY(%s))",
            (alvos,),
        )
        conn.execute("UPDATE audit.execucao_agente SET erro = NULL WHERE alvo_id = ANY(%s)", (alvos,))
        arquivos = [
            linha[0]
            for linha in conn.execute(
                "DELETE FROM app.anexo WHERE solicitacao_id IS NULL AND mensagem_id = ANY(%s)"
                " RETURNING arquivo_id",
                (mensagens,),
            )
        ]
        conn.execute("DELETE FROM app.conversa WHERE id = %s", (conversa_id,))
        apagar_arquivos_sem_uso(conn, arquivos)
