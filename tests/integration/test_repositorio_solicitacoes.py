"""Issue #28: a mesma bateria das solicitações contra a persistência em memória e a Postgres.

Protocolo, idempotência, anexos (com o original em ``bronze.arquivo``), histórico, pendências,
resposta publicada e isolamento entre dois solicitantes. O Postgres roda como ``seplag_app`` num
banco descartável (pulado sem ``DATABASE_URL``). Dados fictícios.
"""

from __future__ import annotations

import dataclasses
import re
import threading
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import psycopg
import pytest
from psycopg.types.json import Jsonb

from seplag_ia.core.erros import Conflito, DadosInvalidos, NaoEncontrado
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import catalogo_de_dados
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.repositorios import RegistroHistorico
from seplag_ia.dominio.situacao_publica import SituacaoPublica
from seplag_ia.dominio.solicitacoes import (
    MSG_ANEXOS,
    MSG_PROTOCOLO_ORIGEM,
    CodigoPendencia,
    EntradaSolicitacao,
    PedidoComplementacaoRegistrado,
    PendenciaRegistrada,
    RespostaPublicadaRegistro,
    ServicoSolicitacoes,
)
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_postgres import MSG_CONVERSA, PersistenciaSolicitacoesPostgres

pytestmark = pytest.mark.integration

S = SituacaoSolicitacao
PDF = b"%PDF-1.7 ficticio"
DESCRICAO = "Quero saber quais documentos preciso para a licença para capacitação."
CATALOGO = catalogo_de_dados(
    {
        "servicos": [
            {
                "codigo": "SEP07",
                "nome": "Serviço SEP07",
                "aceita_solicitacao_formal": True,
                "ativo": True,
                "prazo_complementacao_dias": 10,
                "prazo_interno_simulacao": True,
                "fonte_prazo": None,
            }
        ]
    }
)


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **delta: float) -> datetime:
        self.agora += timedelta(**delta)
        return self.agora


class Cenario:
    """Persistência + atalhos para montar o que outras issues (#29, #31) vão gravar."""

    def __init__(self, backend: str, persistencia, dono: psycopg.Connection | None) -> None:
        self.backend = backend
        self.persistencia = persistencia
        self.dono = dono

    def novo_usuario(self) -> UUID:
        if self.dono is None:
            return uuid4()
        return self.dono.execute(
            "INSERT INTO app.usuario (nome_exibicao) VALUES ('Fictício') RETURNING id"
        ).fetchone()[0]

    def transitar(self, sid: UUID, de: S, para: S, quando: datetime) -> None:
        if self.dono is None:
            arm = self.persistencia.armazenamento
            with arm.trava:
                atual = arm.solicitacoes[sid]
                arm.solicitacoes[sid] = dataclasses.replace(atual, situacao=para, versao=atual.versao + 1)
                arm.historico.append(
                    RegistroHistorico(sid, de, para, None, "sistema", None, True, None, quando)
                )
            return
        self.dono.execute(
            "UPDATE app.solicitacao SET situacao = %s, versao = versao + 1 WHERE id = %s AND situacao = %s",
            (para.value, sid, de.value),
        )
        self.dono.execute(
            "INSERT INTO app.historico_situacao (solicitacao_id, de, para, ator_papel, automatica, "
            "ocorrido_em) VALUES (%s, %s, %s, 'sistema', true, %s)",
            (sid, de.value, para.value, quando),
        )

    def caminho(self, sid: UUID, *estados: S, inicio: datetime) -> None:
        anterior = S.RECEBIDA
        for i, estado in enumerate(estados):
            self.transitar(sid, anterior, estado, inicio + timedelta(minutes=i))
            anterior = estado

    def publicar(self, sid: UUID, resposta: RespostaPublicadaRegistro, campos_publicos: list[str]) -> None:
        if self.dono is None:
            self.persistencia.publicar_resposta(sid, resposta)
            return
        conteudo = {
            "minuta_resposta": resposta.minuta_resposta,
            "fontes": list(resposta.fontes),
            "pendencias": [{"codigo": p.codigo.value, "descricao": p.descricao} for p in resposta.pendencias],
            "campos_publicos": campos_publicos,
        }
        did = self.dono.execute(
            "INSERT INTO app.dicionario_resposta (solicitacao_id, versao, conteudo, origem, situacao) "
            "VALUES (%s, %s, %s, 'ia', 'aguardando_revisao') RETURNING id",
            (sid, resposta.versao, Jsonb(conteudo)),
        ).fetchone()[0]
        self.dono.execute(
            "UPDATE app.dicionario_resposta SET situacao = 'aprovada', publicado_em = %s WHERE id = %s",
            (resposta.publicada_em, did),
        )


@pytest.fixture
def relogio() -> Relogio:
    return Relogio()


@pytest.fixture
def cenario(backend: str, request: pytest.FixtureRequest) -> Cenario:
    if backend == "memoria":
        return Cenario(backend, PersistenciaSolicitacoesEmMemoria(), None)
    persistencia = PersistenciaSolicitacoesPostgres(request.getfixturevalue("banco_app"), CifradorDeTeste())
    return Cenario(backend, persistencia, request.getfixturevalue("dono"))


@pytest.fixture
def svc(cenario: Cenario, relogio: Relogio) -> ServicoSolicitacoes:
    p = cenario.persistencia
    return ServicoSolicitacoes(p, p.anexos(), CATALOGO, CifradorDeTeste(), relogio)


def _entrada(**extra) -> EntradaSolicitacao:
    return EntradaSolicitacao(servico="SEP07", descricao=DESCRICAO, **extra)


def _campo(erro: pytest.ExceptionInfo[DadosInvalidos]) -> dict[str, str]:
    """O único erro de campo do 422."""
    (unico,) = erro.value.extensoes["erros"]
    return unico


def _numero(protocolo: str) -> int:
    assert re.fullmatch(r"SEPLAG-2026-\d{6}", protocolo)
    return int(protocolo[-6:])


# --------------------------------------------------------------------------- criação
def test_cria_com_protocolo_sequencial_e_idempotencia(svc, cenario):
    usuario = cenario.novo_usuario()
    primeira = svc.criar(usuario, _entrada(campos={"matricula": "123"}), "chave-1")
    assert not primeira.repetida
    assert primeira.detalhe.descricao == DESCRICAO
    assert primeira.detalhe.campos == {"matricula": "123"}
    assert primeira.detalhe.resumo.situacao is SituacaoPublica.RECEBIDA

    repetida = svc.criar(usuario, _entrada(campos={"matricula": "123"}), "chave-1")
    assert repetida.repetida
    assert repetida.detalhe.resumo.protocolo == primeira.detalhe.resumo.protocolo
    with pytest.raises(Conflito):
        svc.criar(usuario, _entrada(campos={"matricula": "999"}), "chave-1")

    segunda = svc.criar(usuario, _entrada(), "chave-2")
    assert _numero(segunda.detalhe.resumo.protocolo) == _numero(primeira.detalhe.resumo.protocolo) + 1
    # A mesma chave é de cada usuário: outro solicitante pode usá-la.
    assert not svc.criar(cenario.novo_usuario(), _entrada(), "chave-1").repetida


def test_ano_do_protocolo_e_o_de_cuiaba(svc, cenario, relogio):
    relogio.agora = datetime(2027, 1, 1, 3, 30, tzinfo=UTC)  # ainda 31/12/2026 em Cuiabá
    criada = svc.criar(cenario.novo_usuario(), _entrada(), "virada")
    assert criada.detalhe.resumo.protocolo.startswith("SEPLAG-2026-")


def test_mesma_chave_em_paralelo_cria_uma_solicitacao(svc, cenario):
    usuario = cenario.novo_usuario()
    protocolos: list[str] = []
    erros: list[Exception] = []
    barreira = threading.Barrier(5)

    def criar() -> None:
        barreira.wait()
        try:
            protocolos.append(svc.criar(usuario, _entrada(), "clique-duplo").detalhe.resumo.protocolo)
        except Exception as erro:  # pragma: no cover - mostrado no assert
            erros.append(erro)

    threads = [threading.Thread(target=criar) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert erros == []
    assert len(set(protocolos)) == 1
    assert svc.listar_minhas(usuario).total == 1


# --------------------------------------------------------------------------- anexos
def test_anexos_dedup_vinculo_e_exclusao(svc, cenario):
    usuario = cenario.novo_usuario()
    anexo = svc.enviar_anexo(usuario, "comprovante.pdf", PDF)
    assert svc.enviar_anexo(usuario, "de-novo.pdf", PDF).id == anexo.id  # reenvio do mesmo arquivo
    assert svc.baixar_anexo(usuario, anexo.id)[1] == PDF

    criada = svc.criar(usuario, _entrada(anexo_ids=(anexo.id,)), "com-anexo")
    assert [a.id for a in criada.detalhe.anexos] == [anexo.id]
    vinculado = svc.obter_anexo(usuario, anexo.id)
    assert vinculado.protocolo == criada.detalhe.resumo.protocolo
    with pytest.raises(Conflito):
        svc.excluir_anexo(usuario, anexo.id)
    with pytest.raises(DadosInvalidos) as erro:  # já usado
        svc.criar(usuario, _entrada(anexo_ids=(anexo.id,)), "anexo-repetido")
    assert _campo(erro)["mensagem"] == MSG_ANEXOS

    # O mesmo arquivo depois do vínculo vira um anexo novo, que reaproveita o original.
    novo = svc.enviar_anexo(usuario, "copia.pdf", PDF)
    assert novo.id != anexo.id and novo.solicitacao_id is None
    svc.excluir_anexo(usuario, novo.id)
    with pytest.raises(NaoEncontrado):
        svc.obter_anexo(usuario, novo.id)
    assert svc.baixar_anexo(usuario, anexo.id)[1] == PDF  # o original do vinculado continua


def test_ids_de_anexo_invalidos_sao_404(svc, cenario):
    usuario = cenario.novo_usuario()
    with pytest.raises(NaoEncontrado):
        svc.obter_anexo(usuario, "nao-e-uuid")
    with pytest.raises(NaoEncontrado):
        svc.obter_anexo(usuario, uuid4())
    with pytest.raises(NaoEncontrado):
        svc.excluir_anexo(usuario, uuid4())


# --------------------------------------------------------------------------- isolamento
def test_dois_solicitantes_nao_se_enxergam(svc, cenario):
    ana, bia = cenario.novo_usuario(), cenario.novo_usuario()
    anexo_ana = svc.enviar_anexo(ana, "ana.pdf", PDF)
    protocolo_ana = svc.criar(ana, _entrada(), "a").detalhe.resumo.protocolo
    protocolo_bia = svc.criar(bia, _entrada(), "b").detalhe.resumo.protocolo

    assert [i.protocolo for i in svc.listar_minhas(ana).itens] == [protocolo_ana]
    assert [i.protocolo for i in svc.listar_minhas(bia).itens] == [protocolo_bia]
    with pytest.raises(NaoEncontrado):
        svc.obter(bia, protocolo_ana)
    with pytest.raises(NaoEncontrado):
        svc.obter_anexo(bia, anexo_ana.id)
    with pytest.raises(NaoEncontrado):
        svc.baixar_anexo(bia, anexo_ana.id)
    with pytest.raises(NaoEncontrado):
        svc.excluir_anexo(bia, anexo_ana.id)
    with pytest.raises(DadosInvalidos) as erro:
        svc.criar(bia, _entrada(anexo_ids=(anexo_ana.id,)), "anexo-alheio")
    assert _campo(erro)["mensagem"] == MSG_ANEXOS
    # O mesmo arquivo enviado por Bia é um anexo dela, não o de Ana.
    assert svc.enviar_anexo(bia, "bia.pdf", PDF).id != anexo_ana.id


def test_reabertura_so_do_proprio_protocolo_cancelado_por_decurso(svc, cenario, relogio):
    ana, bia = cenario.novo_usuario(), cenario.novo_usuario()
    origem = svc.criar(ana, _entrada(), "origem").detalhe.resumo.protocolo
    with pytest.raises(DadosInvalidos) as erro:
        svc.criar(ana, _entrada(protocolo_origem=origem), "cedo")
    assert _campo(erro)["mensagem"] == MSG_PROTOCOLO_ORIGEM
    sid = cenario.persistencia.obter_por_protocolo(origem).id
    cenario.caminho(
        sid, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO, S.CANCELADA_POR_DECURSO, inicio=relogio()
    )
    with pytest.raises(DadosInvalidos) as erro:
        svc.criar(bia, _entrada(protocolo_origem=origem), "alheio")
    assert _campo(erro)["mensagem"] == MSG_PROTOCOLO_ORIGEM
    reaberta = svc.criar(ana, _entrada(protocolo_origem=origem), "reabre")
    assert reaberta.detalhe.protocolo_origem == origem


# --------------------------------------------------------------------------- consulta
def test_listagem_pagina_e_filtra_pela_situacao_publica(svc, cenario, relogio):
    usuario = cenario.novo_usuario()
    protocolos = []
    for i in range(3):
        protocolos.append(svc.criar(usuario, _entrada(), f"lista-{i}").detalhe.resumo.protocolo)
        relogio.avancar(minutes=1)
    sid = cenario.persistencia.obter_por_protocolo(protocolos[0]).id
    cenario.caminho(sid, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, inicio=relogio())

    pagina = svc.listar_minhas(usuario, pagina=1, por_pagina=2)
    assert pagina.total == 3
    assert [i.protocolo for i in pagina.itens] == protocolos[:0:-1]
    assert [i.protocolo for i in svc.listar_minhas(usuario, pagina=2, por_pagina=2).itens] == [protocolos[0]]
    # aguardando_revisao aparece como em_processamento para o solicitante.
    filtrada = svc.listar_minhas(usuario, frozenset({SituacaoPublica.EM_PROCESSAMENTO}))
    assert [(i.protocolo, i.situacao) for i in filtrada.itens] == [
        (protocolos[0], SituacaoPublica.EM_PROCESSAMENTO)
    ]
    assert svc.listar_minhas(usuario, frozenset({SituacaoPublica.RESPONDIDA})).total == 0


def test_pendencias_do_pedido_humano_com_mensagem_decifrada(svc, cenario, relogio):
    usuario = cenario.novo_usuario()
    protocolo = svc.criar(usuario, _entrada(), "pendencias").detalhe.resumo.protocolo
    sid = cenario.persistencia.obter_por_protocolo(protocolo).id
    inicio = relogio.avancar(hours=1)
    cenario.caminho(sid, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO, inicio=inicio)
    cenario.persistencia.registrar_pedido_complementacao(
        PedidoComplementacaoRegistrado(
            solicitacao_id=sid,
            pendencias=(
                PendenciaRegistrada(CodigoPendencia.DOC_AUSENTE, "Envie o comprovante (fictício)."),
                PendenciaRegistrada(CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE, "Nota interna."),
            ),
            mensagem_ao_solicitante="Faltou o comprovante.",
            ator_id=cenario.novo_usuario(),
            registrado_em=inicio + timedelta(minutes=1),
        )
    )
    detalhe = svc.obter(usuario, protocolo)
    assert detalhe.resumo.situacao is SituacaoPublica.AGUARDANDO_COMPLEMENTACAO
    assert [p.codigo for p in detalhe.pendencias] == [CodigoPendencia.DOC_AUSENTE]
    assert detalhe.mensagem_complementacao == "Faltou o comprovante."
    assert [e.situacao for e in detalhe.linha_do_tempo] == [
        SituacaoPublica.RECEBIDA,
        SituacaoPublica.EM_PROCESSAMENTO,
        SituacaoPublica.AGUARDANDO_COMPLEMENTACAO,
    ]


def test_resposta_publicada_so_com_os_campos_publicos(svc, cenario, relogio):
    usuario = cenario.novo_usuario()
    protocolo = svc.criar(usuario, _entrada(), "resposta").detalhe.resumo.protocolo
    sid = cenario.persistencia.obter_por_protocolo(protocolo).id
    inicio = relogio.avancar(hours=1)
    cenario.caminho(sid, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, S.APROVADA, inicio=inicio)
    publicada_em = inicio + timedelta(minutes=5)
    cenario.publicar(
        sid,
        RespostaPublicadaRegistro(
            versao=1,
            minuta_resposta="Resposta fictícia aprovada [1].",
            fontes=({"indice": 1, "documento_id": "SEP07-DOC-001", "trecho": "Trecho fictício."},),
            pendencias=(),
            publicada_em=publicada_em,
        ),
        ["protocolo", "categoria", "minuta_resposta", "fontes"],
    )
    assert svc.obter(usuario, protocolo).resposta is None  # aprovada ainda não é respondida
    cenario.transitar(sid, S.APROVADA, S.RESPONDIDA, publicada_em)
    resposta = svc.obter(usuario, protocolo).resposta
    assert resposta.minuta_resposta == "Resposta fictícia aprovada [1]."
    assert resposta.versao == 1 and resposta.publicada_em == publicada_em
    assert resposta.fontes[0]["documento_id"] == "SEP07-DOC-001"
    assert svc.listar_minhas(usuario).itens[0].situacao is SituacaoPublica.RESPONDIDA


# --------------------------------------------------------------------------- só Postgres
@pytest.mark.parametrize("backend", ["postgres"], indirect=True)
def test_banco_guarda_texto_cifrado_historico_e_auditoria(svc, cenario, relogio):
    usuario = cenario.novo_usuario()
    anexo = svc.enviar_anexo(usuario, "comprovante.pdf", PDF)
    criada = svc.criar(usuario, _entrada(campos={"obs": "texto livre"}, anexo_ids=(anexo.id,)), "cifra")
    dono = cenario.dono
    linha = dono.execute(
        "SELECT id, descricao_cifrado, campos_cifrado, campos, idempotency_key, situacao "
        "FROM app.solicitacao WHERE protocolo = %s",
        (criada.detalhe.resumo.protocolo,),
    ).fetchone()
    sid, descricao, campos, campos_claros, chave, situacao = linha
    assert DESCRICAO.encode() not in bytes(descricao) and b"texto livre" not in bytes(campos)
    assert (campos_claros, chave, situacao) == ({}, "cifra", "recebida")
    historico = dono.execute(
        "SELECT de, para, ator_id, ator_papel FROM app.historico_situacao WHERE solicitacao_id = %s", (sid,)
    ).fetchall()
    assert historico == [(None, "recebida", usuario, "solicitante")]
    assert dono.execute("SELECT audit.verificar_cadeia()").fetchone()[0] is None
    evento = dono.execute(
        "SELECT tipo, ator_id, dados FROM audit.evento WHERE entidade_id = %s", (str(sid),)
    ).fetchone()
    assert evento == ("solicitacao.transicao", usuario, {"de": None, "para": "recebida", "automatica": False})
    arquivo = dono.execute(
        "SELECT f.origem_dado, f.conteudo FROM app.anexo a JOIN bronze.arquivo f ON f.id = a.arquivo_id "
        "WHERE a.id = %s",
        (anexo.id,),
    ).fetchone()
    assert arquivo == ("anexo", PDF)
    recurso = dono.execute(
        "SELECT recurso_id FROM app.idempotencia WHERE usuario_id = %s AND chave = 'cifra'", (usuario,)
    ).fetchone()
    assert recurso == (sid,)


@pytest.mark.parametrize("backend", ["postgres"], indirect=True)
def test_conversa_de_outro_usuario_e_recusada(svc, cenario):
    ana, bia = cenario.novo_usuario(), cenario.novo_usuario()
    conversa_ana = cenario.dono.execute(
        "INSERT INTO app.conversa (usuario_id) VALUES (%s) RETURNING id", (ana,)
    ).fetchone()[0]
    with pytest.raises(DadosInvalidos) as erro:
        svc.criar(bia, _entrada(conversa_id=conversa_ana), "conversa-alheia")
    assert _campo(erro)["mensagem"] == MSG_CONVERSA
    assert svc.criar(ana, _entrada(conversa_id=conversa_ana), "conversa-propria").detalhe


@pytest.mark.parametrize("backend", ["postgres"], indirect=True)
def test_arquivo_sai_do_bronze_quando_o_ultimo_anexo_e_excluido(svc, cenario):
    usuario = cenario.novo_usuario()
    conteudo = b"%PDF-1.7 unico " + uuid4().bytes
    anexo = svc.enviar_anexo(usuario, "unico.pdf", conteudo)
    contar = "SELECT count(*) FROM bronze.arquivo WHERE conteudo = %s"
    assert cenario.dono.execute(contar, (conteudo,)).fetchone()[0] == 1
    svc.excluir_anexo(usuario, anexo.id)
    assert cenario.dono.execute(contar, (conteudo,)).fetchone()[0] == 0
