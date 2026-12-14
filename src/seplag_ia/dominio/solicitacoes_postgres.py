"""Persistência Postgres das solicitações e dos anexos (#28), sobre a migração ``V202612121803``.

Implementa :class:`~seplag_ia.dominio.solicitacoes_portas.RepositorioSolicitacoes` e, por
:meth:`PersistenciaSolicitacoesPostgres.anexos`,
:class:`~seplag_ia.dominio.solicitacoes_portas.RepositorioAnexos`, com o mesmo comportamento da
implementação em memória:

* **protocolo**: gerado pelo *trigger* ``app.preparar_solicitacao`` (``app.proximo_protocolo`` do ano
  de ``criado_em`` em America/Cuiaba), na mesma transação que grava a solicitação;
* **idempotência**: ``app.idempotencia`` por ``(usuario_id, operacao, chave)``; a linha é inserida
  **antes** do protocolo e, na mesma transação, recebe o ``recurso_id``;
* **histórico**: o recebimento entra em ``app.historico_situacao`` (``de`` nulo); as leituras do
  domínio devolvem só as mudanças (``de`` preenchido), como a memória;
* **auditoria**: evento ``solicitacao.transicao`` na cadeia ``audit.evento`` (advisory lock
  :data:`~seplag_ia.dominio.repositorios_postgres.CHAVE_LOCK_AUDITORIA`, o mesmo do *trigger*
  ``audit.conferir_evento`` e das transições, #29);
* **anexos**: metadados em ``app.anexo``; o original uma vez só por SHA-256 em ``bronze.arquivo``
  (``origem_dado = 'anexo'``). Gravação e exclusão do mesmo SHA-256 são serializadas por advisory lock.

* **complementação** (#114): :class:`UnidadeDeTrabalhoComplementacaoPostgres` é a unidade da máquina
  de estados com o repositório ``complementacao``, que grava pela mesma conexão: chave em
  ``app.idempotencia`` (reservada antes da transição), anexos, ``app.solicitacao.campos_cifrado`` e o
  texto em ``app.pedido_complementacao.resposta_cifrado`` (colunas da migração ``V202612121803``).

Texto livre (descrição, campos, mensagem de complementação) chega e sai **cifrado** nas colunas
``*_cifrado``. Sem RLS (docs/05): o isolamento é do domínio, que filtra pelo ``usuario_id`` do token
(listagem) ou confere o dono (protocolo e anexo → 404).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Self
from uuid import UUID

from psycopg import errors
from psycopg.types.json import Jsonb

from seplag_ia.core.banco import Banco, Conexao
from seplag_ia.core.erros import Conflito, DadosInvalidos, NaoEncontrado, ServicoIndisponivel
from seplag_ia.core.seguranca.cifragem import Cifrador
from seplag_ia.dominio.anexos import TipoArquivo
from seplag_ia.dominio.auditoria import novo_evento
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import TIPO_EVENTO_TRANSICAO
from seplag_ia.dominio.permissoes import Papel
from seplag_ia.dominio.repositorios import RegistroHistorico
from seplag_ia.dominio.repositorios_postgres import UnidadeDeTrabalhoPostgres, inserir_evento, ultimo_evento
from seplag_ia.dominio.solicitacoes_modelos import (
    MSG_ANEXO_NAO_ENCONTRADO,
    MSG_ANEXO_VINCULADO,
    MSG_CHAVE_REUSADA,
    ChaveIdempotencia,
    CodigoPendencia,
    ComplementacaoNova,
    NovaSolicitacao,
    PedidoComplementacaoRegistrado,
    PendenciaRegistrada,
    RegistroAnexo,
    RegistroIdempotencia,
    RegistroSolicitacao,
    RespostaPublicadaRegistro,
    ResultadoCriacao,
    SolicitacaoCompleta,
)
from seplag_ia.dominio.solicitacoes_portas import (
    AnexoIndisponivel,
    RepositorioAnexos,
    RepositorioComplementacao,
)

MSG_CONVERSA: str = "Conversa não encontrada."
MSG_EM_ANDAMENTO: str = (
    "Um pedido com esta Idempotency-Key ainda está em andamento. Tente de novo em instantes."
)
MSG_PROTOCOLO_ESGOTADO: str = "Não foi possível gerar o protocolo agora. Tente mais tarde."

_SELECT_SOLICITACAO = """
SELECT s.id, s.protocolo, s.usuario_id, s.servico_codigo, s.descricao_cifrado, s.campos_cifrado,
       s.conversa_id, o.protocolo AS protocolo_origem, s.criado_em, s.situacao, s.versao
FROM app.solicitacao s
LEFT JOIN app.solicitacao o ON o.id = s.protocolo_origem
"""

_FILTRO_DO_USUARIO = (
    "WHERE s.usuario_id = %(usuario)s AND (%(filtro)s::text[] IS NULL OR s.situacao = ANY(%(filtro)s))\n"
)
_CONTAR_DO_USUARIO = """
SELECT count(*) AS total FROM app.solicitacao s
WHERE s.usuario_id = %(usuario)s AND (%(filtro)s::text[] IS NULL OR s.situacao = ANY(%(filtro)s))
"""
_PAGINA_DO_USUARIO = (
    _SELECT_SOLICITACAO
    + _FILTRO_DO_USUARIO
    + "ORDER BY s.criado_em DESC, s.protocolo DESC LIMIT %(limite)s OFFSET %(deslocamento)s"
)

_SELECT_ANEXO = """
SELECT a.id, a.usuario_id, a.nome_arquivo, a.tipo, a.tamanho_bytes, f.sha256, a.criado_em,
       a.solicitacao_id, s.protocolo, a.situacao_extracao
FROM app.anexo a
JOIN bronze.arquivo f ON f.id = a.arquivo_id
LEFT JOIN app.solicitacao s ON s.id = a.solicitacao_id
"""


def _registro(linha: Mapping[str, Any]) -> RegistroSolicitacao:
    return RegistroSolicitacao(
        id=linha["id"],
        protocolo=linha["protocolo"],
        usuario_id=linha["usuario_id"],
        servico=linha["servico_codigo"],
        descricao_cifrada=bytes(linha["descricao_cifrado"]),
        campos_cifrados=bytes(linha["campos_cifrado"]) if linha["campos_cifrado"] is not None else None,
        conversa_id=linha["conversa_id"],
        protocolo_origem=linha["protocolo_origem"],
        criada_em=linha["criado_em"],
        situacao=SituacaoSolicitacao(linha["situacao"]),
        versao=linha["versao"],
    )


def _historico(linha: Mapping[str, Any]) -> RegistroHistorico:
    return RegistroHistorico(
        solicitacao_id=linha["solicitacao_id"],
        de=SituacaoSolicitacao(linha["de"]),
        para=SituacaoSolicitacao(linha["para"]),
        ator_id=linha["ator_id"],
        ator_papel=linha["ator_papel"],
        motivo=linha["motivo"],
        automatica=linha["automatica"],
        correlation_id=linha["correlation_id"],
        ocorrido_em=linha["ocorrido_em"],
    )


def _anexo(linha: Mapping[str, Any]) -> RegistroAnexo:
    return RegistroAnexo(
        id=linha["id"],
        usuario_id=linha["usuario_id"],
        nome_arquivo=linha["nome_arquivo"],
        tipo=TipoArquivo(linha["tipo"]),
        tamanho_bytes=linha["tamanho_bytes"],
        sha256=linha["sha256"],
        criado_em=linha["criado_em"],
        solicitacao_id=linha["solicitacao_id"],
        protocolo=linha["protocolo"],
        situacao_extracao=linha["situacao_extracao"],
    )


def _pendencias(itens: Iterable[Mapping[str, Any]]) -> tuple[PendenciaRegistrada, ...]:
    return tuple(PendenciaRegistrada(CodigoPendencia(p["codigo"]), p["descricao"]) for p in itens)


def _resposta(linha: Mapping[str, Any]) -> RespostaPublicadaRegistro:
    """Só os campos públicos da versão publicada (``campos_publicos`` do DicionarioResposta)."""
    conteudo = linha["conteudo"]
    publicos = set(conteudo.get("campos_publicos") or ())
    return RespostaPublicadaRegistro(
        versao=linha["versao"],
        minuta_resposta=conteudo["minuta_resposta"],
        fontes=tuple(conteudo.get("fontes") or ()),
        pendencias=_pendencias(conteudo.get("pendencias") or ()) if "pendencias" in publicos else (),
        publicada_em=linha["publicado_em"],
    )


def _vincular_anexos(
    conn: Conexao, solicitacao_id: UUID, usuario_id: UUID, anexo_ids: Iterable[UUID]
) -> None:
    """Liga à solicitação os anexos soltos do dono; se algum não puder, ``AnexoIndisponivel``."""
    ids = list(dict.fromkeys(anexo_ids))
    if not ids:
        return
    vinculados = conn.execute(
        "UPDATE app.anexo SET solicitacao_id = %s "
        "WHERE id = ANY(%s) AND usuario_id = %s AND solicitacao_id IS NULL",
        (solicitacao_id, ids, usuario_id),
    ).rowcount
    if vinculados != len(ids):
        raise AnexoIndisponivel


def _lock_arquivo(conn: Conexao, sha256: str) -> None:
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", ("anexo:" + sha256,))


class PersistenciaSolicitacoesPostgres:
    """Implementa :class:`RepositorioSolicitacoes` (e, por :meth:`anexos`, :class:`RepositorioAnexos`).

    Args:
        banco: fábrica de transações (papel ``seplag_app``).
        cifrador: decifra a mensagem dos pedidos de complementação (e cifra em
            :meth:`registrar_pedido_complementacao`).
    """

    def __init__(self, banco: Banco, cifrador: Cifrador) -> None:
        self.banco = banco
        self.cifrador = cifrador

    # ---------------------------------------------------------------- solicitações
    def buscar_idempotencia(self, usuario_id: UUID, operacao: str, chave: str) -> RegistroIdempotencia | None:
        with self.banco.transacao() as conn:
            linha = conn.execute(
                "SELECT corpo_hash, recurso_id FROM app.idempotencia "
                "WHERE usuario_id = %s AND operacao = %s AND chave = %s AND recurso_id IS NOT NULL",
                (usuario_id, operacao, chave),
            ).fetchone()
        return RegistroIdempotencia(linha["corpo_hash"], linha["recurso_id"]) if linha else None

    def criar(self, nova: NovaSolicitacao, chave: ChaveIdempotencia) -> ResultadoCriacao:
        with self.banco.transacao() as conn:
            inserida = conn.execute(
                "INSERT INTO app.idempotencia (usuario_id, operacao, chave, corpo_hash, criado_em) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (usuario_id, operacao, chave) DO NOTHING",
                (chave.usuario_id, chave.operacao, chave.chave, chave.corpo_hash, nova.criada_em),
            ).rowcount
            if inserida == 0:
                return self._repeticao(conn, chave)
            self._conferir_conversa(conn, nova)
            try:
                conn.execute(
                    """
                    INSERT INTO app.solicitacao (id, usuario_id, servico_codigo, descricao_cifrado,
                        campos_cifrado, conversa_id, protocolo_origem, idempotency_key, criado_em,
                        atualizado_em)
                    VALUES (%(id)s, %(usuario)s, %(servico)s, %(descricao)s, %(campos)s, %(conversa)s,
                        (SELECT id FROM app.solicitacao
                         WHERE protocolo = %(origem)s AND usuario_id = %(usuario)s),
                        %(chave)s, %(criada)s, %(criada)s)
                    """,
                    {
                        "id": nova.id,
                        "usuario": nova.usuario_id,
                        "servico": nova.servico,
                        "descricao": nova.descricao_cifrada,
                        "campos": nova.campos_cifrados,
                        "conversa": nova.conversa_id,
                        "origem": nova.protocolo_origem,
                        "chave": chave.chave,
                        "criada": nova.criada_em,
                    },
                )
            except errors.CheckViolation as erro:
                if erro.diag.table_name == "protocolo_sequencia":
                    raise ServicoIndisponivel(MSG_PROTOCOLO_ESGOTADO) from None
                raise
            self._vincular_anexos(conn, nova)
            conn.execute(
                """
                INSERT INTO app.historico_situacao (solicitacao_id, de, para, ator_id, ator_papel, automatica,
                    correlation_id, ocorrido_em)
                VALUES (%s, NULL, 'recebida', %s, %s, false, %s, %s)
                """,
                (nova.id, nova.usuario_id, Papel.SOLICITANTE.value, nova.correlation_id, nova.criada_em),
            )
            self._auditar_criacao(conn, nova)
            conn.execute(
                "UPDATE app.idempotencia SET recurso_id = %s "
                "WHERE usuario_id = %s AND operacao = %s AND chave = %s",
                (nova.id, chave.usuario_id, chave.operacao, chave.chave),
            )
            linha = conn.execute(_SELECT_SOLICITACAO + "WHERE s.id = %s", (nova.id,)).fetchone()
            return ResultadoCriacao(_registro(linha), repetida=False)

    def _repeticao(self, conn: Conexao, chave: ChaveIdempotencia) -> ResultadoCriacao:
        existente = conn.execute(
            "SELECT corpo_hash, recurso_id FROM app.idempotencia "
            "WHERE usuario_id = %s AND operacao = %s AND chave = %s",
            (chave.usuario_id, chave.operacao, chave.chave),
        ).fetchone()
        if existente["corpo_hash"] != chave.corpo_hash:
            raise Conflito(MSG_CHAVE_REUSADA)
        if existente["recurso_id"] is None:  # pragma: no cover - a 1ª chamada roda numa transação só
            raise Conflito(MSG_EM_ANDAMENTO)
        linha = conn.execute(_SELECT_SOLICITACAO + "WHERE s.id = %s", (existente["recurso_id"],)).fetchone()
        return ResultadoCriacao(_registro(linha), repetida=True)

    @staticmethod
    def _conferir_conversa(conn: Conexao, nova: NovaSolicitacao) -> None:
        """A conversa citada precisa existir e ser do próprio usuário (senão 422, sem revelar o dono)."""
        if nova.conversa_id is None:
            return
        dono = conn.execute(
            "SELECT 1 FROM app.conversa WHERE id = %s AND usuario_id = %s",
            (nova.conversa_id, nova.usuario_id),
        ).fetchone()
        if dono is None:
            raise DadosInvalidos(
                "Confira os campos destacados.", erros=[{"campo": "conversa_id", "mensagem": MSG_CONVERSA}]
            )

    @staticmethod
    def _vincular_anexos(conn: Conexao, nova: NovaSolicitacao) -> None:
        _vincular_anexos(conn, nova.id, nova.usuario_id, nova.anexo_ids)

    @staticmethod
    def _auditar_criacao(conn: Conexao, nova: NovaSolicitacao) -> None:
        evento = novo_evento(
            ultimo_evento(conn),
            tipo=TIPO_EVENTO_TRANSICAO,
            entidade="solicitacao",
            entidade_id=str(nova.id),
            ator_id=str(nova.usuario_id),
            ator_papel=Papel.SOLICITANTE.value,
            dados={"de": None, "para": SituacaoSolicitacao.RECEBIDA.value, "automatica": False},
            correlation_id=nova.correlation_id,
            ocorrido_em=nova.criada_em.isoformat(),
        )
        inserir_evento(conn, evento)

    def obter(self, solicitacao_id: UUID) -> RegistroSolicitacao | None:
        with self.banco.transacao() as conn:
            linha = conn.execute(_SELECT_SOLICITACAO + "WHERE s.id = %s", (solicitacao_id,)).fetchone()
        return _registro(linha) if linha else None

    def obter_por_protocolo(self, protocolo: str) -> RegistroSolicitacao | None:
        with self.banco.transacao() as conn:
            linha = conn.execute(_SELECT_SOLICITACAO + "WHERE s.protocolo = %s", (protocolo,)).fetchone()
        return _registro(linha) if linha else None

    def listar_do_usuario(
        self,
        usuario_id: UUID,
        situacoes_internas: frozenset[SituacaoSolicitacao] | None,
        limite: int,
        deslocamento: int,
    ) -> tuple[list[SolicitacaoCompleta], int]:
        filtro = None if situacoes_internas is None else [s.value for s in situacoes_internas]
        with self.banco.transacao() as conn:
            parametros = {
                "usuario": usuario_id,
                "filtro": filtro,
                "limite": limite,
                "deslocamento": deslocamento,
            }
            total = conn.execute(_CONTAR_DO_USUARIO, parametros).fetchone()
            linhas = conn.execute(_PAGINA_DO_USUARIO, parametros).fetchall()
            registros = [_registro(linha) for linha in linhas]
            ids = [r.id for r in registros]
            historicos = self._historicos(conn, ids)
            pedidos = self._pedidos(conn, ids)
            respostas = self._respostas(conn, ids)
        itens = [
            SolicitacaoCompleta(
                r, tuple(historicos.get(r.id, ())), tuple(pedidos.get(r.id, ())), respostas.get(r.id)
            )
            for r in registros
        ]
        return itens, int(total["total"])

    @staticmethod
    def _historicos(conn: Conexao, ids: list[UUID]) -> dict[UUID, list[RegistroHistorico]]:
        linhas = conn.execute(
            "SELECT solicitacao_id, de, para, ator_id, ator_papel, motivo, automatica, correlation_id, "
            "ocorrido_em "
            "FROM app.historico_situacao WHERE solicitacao_id = ANY(%s) AND de IS NOT NULL ORDER BY id",
            (ids,),
        ).fetchall()
        saida: dict[UUID, list[RegistroHistorico]] = {}
        for linha in linhas:
            saida.setdefault(linha["solicitacao_id"], []).append(_historico(linha))
        return saida

    def _pedidos(self, conn: Conexao, ids: list[UUID]) -> dict[UUID, list[PedidoComplementacaoRegistrado]]:
        linhas = conn.execute(
            "SELECT solicitacao_id, pendencias, mensagem_cifrado, ator_id, registrado_em "
            "FROM app.pedido_complementacao WHERE solicitacao_id = ANY(%s) ORDER BY registrado_em, id",
            (ids,),
        ).fetchall()
        saida: dict[UUID, list[PedidoComplementacaoRegistrado]] = {}
        for linha in linhas:
            mensagem = linha["mensagem_cifrado"]
            saida.setdefault(linha["solicitacao_id"], []).append(
                PedidoComplementacaoRegistrado(
                    solicitacao_id=linha["solicitacao_id"],
                    pendencias=_pendencias(linha["pendencias"]),
                    mensagem_ao_solicitante=self.cifrador.decifrar(bytes(mensagem))
                    if mensagem is not None
                    else None,
                    ator_id=linha["ator_id"],
                    registrado_em=linha["registrado_em"],
                )
            )
        return saida

    @staticmethod
    def _respostas(conn: Conexao, ids: list[UUID]) -> dict[UUID, RespostaPublicadaRegistro]:
        linhas = conn.execute(
            "SELECT DISTINCT ON (solicitacao_id) solicitacao_id, versao, conteudo, publicado_em "
            "FROM app.dicionario_resposta WHERE solicitacao_id = ANY(%s) AND publicado_em IS NOT NULL "
            "ORDER BY solicitacao_id, versao DESC",
            (ids,),
        ).fetchall()
        return {linha["solicitacao_id"]: _resposta(linha) for linha in linhas}

    def historico(self, solicitacao_id: UUID) -> list[RegistroHistorico]:
        with self.banco.transacao() as conn:
            return self._historicos(conn, [solicitacao_id]).get(solicitacao_id, [])

    def pedidos_complementacao(self, solicitacao_id: UUID) -> list[PedidoComplementacaoRegistrado]:
        with self.banco.transacao() as conn:
            return self._pedidos(conn, [solicitacao_id]).get(solicitacao_id, [])

    def textos_complementacao(self, solicitacao_id: UUID) -> list[bytes]:
        with self.banco.transacao() as conn:
            linhas = conn.execute(
                "SELECT resposta_cifrado FROM app.pedido_complementacao "
                "WHERE solicitacao_id = %s AND resposta_cifrado IS NOT NULL "
                "ORDER BY respondido_em, registrado_em, id",
                (solicitacao_id,),
            ).fetchall()
        return [bytes(linha["resposta_cifrado"]) for linha in linhas]

    def resposta_publicada(self, solicitacao_id: UUID) -> RespostaPublicadaRegistro | None:
        with self.banco.transacao() as conn:
            return self._respostas(conn, [solicitacao_id]).get(solicitacao_id)

    def registrar_pedido_complementacao(self, pedido: PedidoComplementacaoRegistrado) -> None:
        """Grava um pedido de complementação (a mensagem cifrada). A transição é da revisão (#31)."""
        mensagem = pedido.mensagem_ao_solicitante
        with self.banco.transacao() as conn:
            conn.execute(
                "INSERT INTO app.pedido_complementacao (solicitacao_id, pendencias, mensagem_cifrado, "
                "ator_id, registrado_em) VALUES (%s, %s, %s, %s, %s)",
                (
                    pedido.solicitacao_id,
                    Jsonb([{"codigo": p.codigo.value, "descricao": p.descricao} for p in pedido.pendencias]),
                    self.cifrador.cifrar(mensagem) if mensagem else None,
                    pedido.ator_id,
                    pedido.registrado_em,
                ),
            )

    def unidade_de_complementacao(self) -> UnidadeDeTrabalhoComplementacaoPostgres:
        return UnidadeDeTrabalhoComplementacaoPostgres(self.banco)

    # ---------------------------------------------------------------- anexos
    def salvar(self, anexo: RegistroAnexo, conteudo: bytes) -> RegistroAnexo:
        with self.banco.transacao() as conn:
            _lock_arquivo(conn, anexo.sha256)
            repetido = conn.execute(
                _SELECT_ANEXO + "WHERE a.usuario_id = %s AND f.sha256 = %s AND f.origem_dado = 'anexo' "
                "AND a.solicitacao_id IS NULL ORDER BY a.criado_em, a.id LIMIT 1",
                (anexo.usuario_id, anexo.sha256),
            ).fetchone()
            if repetido is not None:
                return _anexo(repetido)
            arquivo = (
                conn.execute(
                    "INSERT INTO bronze.arquivo (sha256, mime, tamanho_bytes, conteudo, origem_dado) "
                    "VALUES (%s, %s, %s, %s, 'anexo') "
                    "ON CONFLICT (sha256, origem_dado) DO NOTHING RETURNING id",
                    (anexo.sha256, anexo.tipo.value, anexo.tamanho_bytes, conteudo),
                ).fetchone()
                or conn.execute(
                    "SELECT id FROM bronze.arquivo WHERE sha256 = %s AND origem_dado = 'anexo'",
                    (anexo.sha256,),
                ).fetchone()
            )
            conn.execute(
                "INSERT INTO app.anexo (id, usuario_id, arquivo_id, nome_arquivo, tipo, tamanho_bytes, "
                "criado_em) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    anexo.id,
                    anexo.usuario_id,
                    arquivo["id"],
                    anexo.nome_arquivo,
                    anexo.tipo.value,
                    anexo.tamanho_bytes,
                    anexo.criado_em,
                ),
            )
            return anexo  # o próprio objeto: o domínio distingue "novo" de "repetido" pela identidade

    def obter_anexo(self, anexo_id: UUID) -> RegistroAnexo | None:
        """Metadados do anexo (nome sem conflito com :meth:`obter` das solicitações)."""
        with self.banco.transacao() as conn:
            linha = conn.execute(_SELECT_ANEXO + "WHERE a.id = %s", (anexo_id,)).fetchone()
        return _anexo(linha) if linha else None

    def conteudo(self, anexo_id: UUID) -> bytes | None:
        with self.banco.transacao() as conn:
            linha = conn.execute(
                "SELECT f.conteudo FROM app.anexo a JOIN bronze.arquivo f ON f.id = a.arquivo_id "
                "WHERE a.id = %s",
                (anexo_id,),
            ).fetchone()
        return bytes(linha["conteudo"]) if linha else None

    def listar_da_solicitacao(self, solicitacao_id: UUID) -> list[RegistroAnexo]:
        with self.banco.transacao() as conn:
            linhas = conn.execute(
                _SELECT_ANEXO + "WHERE a.solicitacao_id = %s ORDER BY a.criado_em, a.id::text",
                (solicitacao_id,),
            ).fetchall()
        return [_anexo(linha) for linha in linhas]

    def excluir_nao_vinculado(self, anexo_id: UUID, usuario_id: UUID) -> None:
        with self.banco.transacao() as conn:
            linha = conn.execute(
                _SELECT_ANEXO + "WHERE a.id = %s AND a.usuario_id = %s", (anexo_id, usuario_id)
            ).fetchone()
            if linha is None:
                raise NaoEncontrado(MSG_ANEXO_NAO_ENCONTRADO)
            _lock_arquivo(conn, linha["sha256"])
            apagado = conn.execute(
                "DELETE FROM app.anexo WHERE id = %s AND usuario_id = %s AND solicitacao_id IS NULL "
                "RETURNING arquivo_id",
                (anexo_id, usuario_id),
            ).fetchone()
            if apagado is None:
                raise Conflito(MSG_ANEXO_VINCULADO)
            conn.execute(
                "DELETE FROM bronze.arquivo f WHERE f.id = %(id)s AND f.origem_dado = 'anexo' "
                "AND NOT EXISTS (SELECT 1 FROM app.anexo a WHERE a.arquivo_id = %(id)s)",
                {"id": apagado["arquivo_id"]},
            )

    def anexos(self) -> RepositorioAnexos:
        """Esta mesma persistência vista como :class:`RepositorioAnexos`."""
        return _AnexosPostgres(self)


class _AnexosPostgres:
    """Adaptador: ``obter`` de anexos sobre :class:`PersistenciaSolicitacoesPostgres`."""

    def __init__(self, base: PersistenciaSolicitacoesPostgres) -> None:
        self.base = base

    def salvar(self, anexo: RegistroAnexo, conteudo: bytes) -> RegistroAnexo:
        return self.base.salvar(anexo, conteudo)

    def obter(self, anexo_id: UUID) -> RegistroAnexo | None:
        return self.base.obter_anexo(anexo_id)

    def conteudo(self, anexo_id: UUID) -> bytes | None:
        return self.base.conteudo(anexo_id)

    def listar_da_solicitacao(self, solicitacao_id: UUID) -> list[RegistroAnexo]:
        return self.base.listar_da_solicitacao(solicitacao_id)

    def excluir_nao_vinculado(self, anexo_id: UUID, usuario_id: UUID) -> None:
        self.base.excluir_nao_vinculado(anexo_id, usuario_id)


class ComplementacaoPostgres:
    """:class:`RepositorioComplementacao` sobre a conexão da unidade de trabalho (sem ``commit``)."""

    def __init__(self, conn: Conexao) -> None:
        self._conn = conn

    def reservar_chave(self, chave: ChaveIdempotencia) -> UUID | None:
        inserida = self._conn.execute(
            "INSERT INTO app.idempotencia (usuario_id, operacao, chave, corpo_hash) "
            "VALUES (%s, %s, %s, %s) ON CONFLICT (usuario_id, operacao, chave) DO NOTHING",
            (chave.usuario_id, chave.operacao, chave.chave, chave.corpo_hash),
        ).rowcount
        if inserida == 1:
            return None
        existente = self._conn.execute(
            "SELECT corpo_hash, recurso_id FROM app.idempotencia "
            "WHERE usuario_id = %s AND operacao = %s AND chave = %s",
            (chave.usuario_id, chave.operacao, chave.chave),
        ).fetchone()
        if existente["corpo_hash"] != chave.corpo_hash:
            raise Conflito(MSG_CHAVE_REUSADA)
        if existente["recurso_id"] is None:  # pragma: no cover - a 1ª chamada roda numa transação só
            raise Conflito(MSG_EM_ANDAMENTO)
        recurso: UUID = existente["recurso_id"]
        return recurso

    def gravar(self, complementacao: ComplementacaoNova) -> None:
        c = complementacao
        _vincular_anexos(self._conn, c.solicitacao_id, c.usuario_id, c.anexo_ids)
        if c.campos_alterados:
            self._conn.execute(
                "UPDATE app.solicitacao SET campos_cifrado = %s WHERE id = %s",
                (c.campos_cifrados, c.solicitacao_id),
            )
        respondido = self._conn.execute(
            """
            UPDATE app.pedido_complementacao SET resposta_cifrado = %(texto)s, respondido_em = %(quando)s
            WHERE id = (SELECT id FROM app.pedido_complementacao
                        WHERE solicitacao_id = %(sid)s AND respondido_em IS NULL
                        ORDER BY registrado_em DESC, id DESC LIMIT 1)
            """,
            {"texto": c.texto_cifrado, "quando": c.respondida_em, "sid": c.solicitacao_id},
        ).rowcount
        if respondido == 0:
            self._conn.execute(
                "INSERT INTO app.pedido_complementacao (solicitacao_id, pendencias, ator_id, registrado_em, "
                "resposta_cifrado, respondido_em) VALUES (%s, '[]', NULL, %s, %s, %s)",
                (c.solicitacao_id, c.respondida_em, c.texto_cifrado, c.respondida_em),
            )
        self._conn.execute(
            "UPDATE app.idempotencia SET recurso_id = %s "
            "WHERE usuario_id = %s AND operacao = %s AND chave = %s",
            (c.solicitacao_id, c.chave.usuario_id, c.chave.operacao, c.chave.chave),
        )


class UnidadeDeTrabalhoComplementacaoPostgres(UnidadeDeTrabalhoPostgres):
    """:class:`UnidadeDeTrabalhoPostgres` com ``complementacao`` gravando pela mesma ``conexao``."""

    def __enter__(self) -> Self:
        super().__enter__()
        self.complementacao: RepositorioComplementacao = ComplementacaoPostgres(self.conexao)
        return self
