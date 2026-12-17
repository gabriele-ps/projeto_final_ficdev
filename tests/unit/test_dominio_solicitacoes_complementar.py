"""Issue #114: o solicitante envia a complementação pedida (``solicitacoes_complementar``).

Sem banco: persistência em memória dividida com a máquina de estados, relógio controlado,
cifrador de teste e dados fictícios.
"""

import dataclasses
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from seplag_ia.core.erros import Conflito, DadosInvalidos, NaoEncontrado, TransicaoInvalida
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import TIPO_EVENTO_TRANSICAO, Ator, MaquinaEstados
from seplag_ia.dominio.situacao_publica import MSG_CONFLITO_SOLICITANTE, SituacaoPublica
from seplag_ia.dominio.solicitacoes import (
    MAX_CAMPOS,
    MSG_ANEXOS,
    MSG_CAMPOS_DEMAIS,
    OPERACAO_COMPLEMENTAR,
    AnexoIndisponivel,
    ChaveIdempotencia,
    CodigoPendencia,
    ComplementacaoNova,
    EntradaComplementacao,
    EntradaSolicitacao,
    PedidoComplementacaoRegistrado,
    PendenciaRegistrada,
    RegistroIdempotencia,
    ServicoSolicitacoes,
)
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria

S = SituacaoSolicitacao
PDF = b"%PDF-1.7 ficticio"
CPF_FICTICIO = "999.982.247-99"
DESCRICAO = "Quero saber quais documentos preciso para a licença para capacitação."
TEXTO = "Segue o certificado do curso fictício pedido pela equipe."


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **delta) -> None:
        self.agora += timedelta(**delta)


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture
def persistencia():
    return PersistenciaSolicitacoesEmMemoria()


@pytest.fixture
def svc(persistencia, relogio):
    return ServicoSolicitacoes(
        persistencia, persistencia.anexos(), carregar_catalogo(), CifradorDeTeste(), relogio
    )


@pytest.fixture
def maquina(persistencia, relogio):
    return MaquinaEstados(persistencia.armazenamento.unidade_de_trabalho, lambda *a: None, relogio)


def chave() -> str:
    return uuid4().hex


def criar(svc, dono, **extra):
    corpo = {"servico": "SEP07", "descricao": DESCRICAO, **extra}
    return svc.criar(dono, EntradaSolicitacao(**corpo), chave()).detalhe.resumo.protocolo


def aguardando(svc, persistencia, maquina, relogio, dono, pedido=True, **extra):
    """Cria e leva a ``aguardando_complementacao`` (Workflow + pedido humano da equipe)."""
    protocolo = criar(svc, dono, **extra)
    registro = persistencia.obter_por_protocolo(protocolo)
    relogio.avancar(minutes=1)
    maquina.transicionar(registro.id, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema())
    relogio.avancar(minutes=1)
    maquina.transicionar(registro.id, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO, Ator.sistema())
    if pedido:
        persistencia.registrar_pedido_complementacao(
            PedidoComplementacaoRegistrado(
                registro.id,
                (PendenciaRegistrada(CodigoPendencia.DOC_AUSENTE, "Envie o certificado (fictício)."),),
                "Faltou o certificado.",
                uuid4(),
                relogio.agora,
            )
        )
    relogio.avancar(hours=1)
    return protocolo


def test_caminho_feliz_vai_para_em_processamento_com_historico_e_auditoria(
    svc, persistencia, maquina, relogio
):
    dono = uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono)
    anexo = svc.enviar_anexo(dono, "certificado.pdf", PDF)
    resultado = svc.complementar(
        dono, protocolo, EntradaComplementacao(TEXTO, {"matricula": "123"}, (anexo.id,)), chave()
    )
    assert resultado.repetida is False
    detalhe = resultado.detalhe
    assert detalhe.resumo.situacao is SituacaoPublica.EM_PROCESSAMENTO
    assert detalhe.pendencias == () and detalhe.mensagem_complementacao is None
    assert [a.id for a in detalhe.anexos] == [anexo.id]
    assert detalhe.anexos[0].protocolo == protocolo
    assert dict(detalhe.campos) == {"matricula": "123"}

    registro = persistencia.obter_por_protocolo(protocolo)
    assert registro.situacao is S.EM_PROCESSAMENTO
    ultimo = persistencia.historico(registro.id)[-1]
    assert (ultimo.de, ultimo.para, ultimo.ator_id, ultimo.ator_papel) == (
        S.AGUARDANDO_COMPLEMENTACAO,
        S.EM_PROCESSAMENTO,
        dono,
        "solicitante",
    )
    assert ultimo.ocorrido_em == relogio.agora
    evento = persistencia.armazenamento.eventos[-1]
    assert evento.tipo == TIPO_EVENTO_TRANSICAO and evento.ator_id == str(dono)
    assert evento.dados["para"] == "em_processamento"


def test_texto_e_campos_so_cifrados(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono, campos={"curso": "Gestão"})
    svc.complementar(dono, protocolo, EntradaComplementacao(TEXTO, {"cpf": CPF_FICTICIO}), chave())
    registro = persistencia.obter_por_protocolo(protocolo)
    gravada = persistencia.complementacoes[registro.id][-1]
    assert TEXTO.encode() not in gravada.texto_cifrado
    assert CPF_FICTICIO.encode() not in registro.campos_cifrados
    cifrador = CifradorDeTeste()
    assert cifrador.decifrar(gravada.texto_cifrado) == TEXTO
    assert json.loads(cifrador.decifrar(registro.campos_cifrados)) == {"curso": "Gestão", "cpf": CPF_FICTICIO}
    assert gravada.respondida_em == relogio.agora


def test_campos_novos_valem_sobre_os_antigos_e_sem_campos_nao_regrava(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono, campos={"curso": "A", "horas": 10})
    antes = persistencia.obter_por_protocolo(protocolo).campos_cifrados
    svc.complementar(dono, protocolo, EntradaComplementacao(TEXTO), chave())
    registro = persistencia.obter_por_protocolo(protocolo)
    assert registro.campos_cifrados == antes
    assert persistencia.complementacoes[registro.id][-1].campos_alterados is False

    outro = aguardando(svc, persistencia, maquina, relogio, dono, campos={"curso": "A", "horas": 10})
    detalhe = svc.complementar(dono, outro, EntradaComplementacao(campos={"horas": 20}), chave()).detalhe
    assert dict(detalhe.campos) == {"curso": "A", "horas": 20}


def test_so_campos_sem_texto_grava_texto_nulo(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono, pedido=False)
    svc.complementar(dono, protocolo, EntradaComplementacao(campos={"a": 1}), chave())
    registro = persistencia.obter_por_protocolo(protocolo)
    assert persistencia.complementacoes[registro.id][-1].texto_cifrado is None


def test_campos_somados_acima_do_limite_sao_422(svc, persistencia, maquina, relogio):
    dono = uuid4()
    antigos = {f"a{i}": i for i in range(MAX_CAMPOS)}
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono, campos=antigos)
    with pytest.raises(DadosInvalidos) as erro:
        svc.complementar(dono, protocolo, EntradaComplementacao(campos={"novo": 1}), chave())
    assert erro.value.extensoes["erros"] == [{"campo": "campos", "mensagem": MSG_CAMPOS_DEMAIS}]
    assert persistencia.obter_por_protocolo(protocolo).situacao is S.AGUARDANDO_COMPLEMENTACAO


def test_de_outro_usuario_ou_inexistente_e_404(svc, persistencia, maquina, relogio):
    protocolo = aguardando(svc, persistencia, maquina, relogio, uuid4())
    for usuario, prot in ((uuid4(), protocolo), (uuid4(), "SEPLAG-2026-999999")):
        with pytest.raises(NaoEncontrado):
            svc.complementar(usuario, prot, EntradaComplementacao(TEXTO), chave())
    assert persistencia.obter_por_protocolo(protocolo).situacao is S.AGUARDANDO_COMPLEMENTACAO


@pytest.mark.parametrize(
    ("destinos", "publica"),
    [
        ((), "recebida"),
        ((S.EM_PROCESSAMENTO,), "em_processamento"),
        ((S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO), "em_processamento"),
    ],
)
def test_fora_de_aguardando_complementacao_e_409_com_situacao_publica(
    svc, persistencia, maquina, destinos, publica
):
    dono = uuid4()
    protocolo = criar(svc, dono)
    registro = persistencia.obter_por_protocolo(protocolo)
    atual = S.RECEBIDA
    for destino in destinos:
        maquina.transicionar(registro.id, atual, destino, Ator.sistema())
        atual = destino
    with pytest.raises(TransicaoInvalida) as erro:
        svc.complementar(dono, protocolo, EntradaComplementacao(TEXTO), chave())
    assert erro.value.detalhe == MSG_CONFLITO_SOLICITANTE
    assert erro.value.extensoes == {"situacao_atual": publica}
    assert persistencia.obter_por_protocolo(protocolo).situacao is atual


def test_concorrencia_na_maquina_vira_409_publico(svc, persistencia, maquina, relogio, monkeypatch):
    """Se a solicitação mudou entre a leitura e a transição, a versão da linha recusa (409 público)."""
    dono = uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono)
    registro = persistencia.obter_por_protocolo(protocolo)
    original = svc._do_dono

    def le_e_outro_muda(usuario_id, prot):
        lido = original(usuario_id, prot)
        maquina.transicionar(
            registro.id, S.AGUARDANDO_COMPLEMENTACAO, S.CANCELADA_POR_DECURSO, Ator.sistema()
        )
        return lido

    monkeypatch.setattr(svc, "_do_dono", le_e_outro_muda)
    with pytest.raises(TransicaoInvalida) as erro:
        svc.complementar(dono, protocolo, EntradaComplementacao(TEXTO), chave())
    assert erro.value.extensoes == {"situacao_atual": "cancelada_por_decurso"}
    assert erro.value.detalhe == MSG_CONFLITO_SOLICITANTE
    assert registro.id not in persistencia.complementacoes


def test_mesma_chave_devolve_a_mesma_sem_gravar_de_novo(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono)
    k = chave()
    corpo = EntradaComplementacao(TEXTO)
    primeira = svc.complementar(dono, protocolo, corpo, k)
    eventos = len(persistencia.armazenamento.eventos)
    segunda = svc.complementar(dono, protocolo, corpo, k)
    assert segunda.repetida is True and primeira.repetida is False
    assert segunda.detalhe == primeira.detalhe
    assert len(persistencia.armazenamento.eventos) == eventos
    registro = persistencia.obter_por_protocolo(protocolo)
    assert len(persistencia.complementacoes[registro.id]) == 1


def test_mesma_chave_com_outro_corpo_ou_outro_protocolo_e_conflito(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono)
    outro = aguardando(svc, persistencia, maquina, relogio, dono)
    k = chave()
    svc.complementar(dono, protocolo, EntradaComplementacao(TEXTO), k)
    with pytest.raises(Conflito):
        svc.complementar(dono, protocolo, EntradaComplementacao("Outro texto fictício."), k)
    with pytest.raises(Conflito):
        svc.complementar(dono, outro, EntradaComplementacao(TEXTO), k)
    assert persistencia.obter_por_protocolo(outro).situacao is S.AGUARDANDO_COMPLEMENTACAO


def test_chave_da_criacao_nao_colide_com_a_da_complementacao(svc, persistencia, maquina, relogio):
    dono = uuid4()
    k = chave()
    protocolo = svc.criar(dono, EntradaSolicitacao("SEP07", DESCRICAO), k).detalhe.resumo.protocolo
    registro = persistencia.obter_por_protocolo(protocolo)
    maquina.transicionar(registro.id, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema())
    maquina.transicionar(registro.id, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO, Ator.sistema())
    assert svc.complementar(dono, protocolo, EntradaComplementacao(TEXTO), k).repetida is False


def test_anexo_de_outro_inexistente_ou_ja_usado_e_422(svc, persistencia, maquina, relogio):
    dono, intruso = uuid4(), uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono)
    alheio = svc.enviar_anexo(intruso, "dele.pdf", PDF)
    usado = svc.enviar_anexo(dono, "usado.pdf", PDF + b"1")
    criar(svc, dono, anexo_ids=(usado.id,))
    for anexo_id in (alheio.id, uuid4(), usado.id):
        with pytest.raises(DadosInvalidos) as erro:
            svc.complementar(dono, protocolo, EntradaComplementacao(anexo_ids=(anexo_id,)), chave())
        assert erro.value.extensoes["erros"] == [{"campo": "anexo_ids", "mensagem": MSG_ANEXOS}]
    assert persistencia.obter_por_protocolo(protocolo).situacao is S.AGUARDANDO_COMPLEMENTACAO
    assert svc.obter_anexo(intruso, alheio.id).solicitacao_id is None


def test_anexo_tomado_no_meio_vira_422_e_nada_muda(svc, persistencia, maquina, relogio, monkeypatch):
    dono = uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono)
    anexo = svc.enviar_anexo(dono, "certificado.pdf", PDF)
    monkeypatch.setattr(svc, "_validar_anexos", lambda *a: None)
    criar(svc, dono, anexo_ids=(anexo.id,))
    with pytest.raises(DadosInvalidos):
        svc.complementar(dono, protocolo, EntradaComplementacao(anexo_ids=(anexo.id,)), chave())
    registro = persistencia.obter_por_protocolo(protocolo)
    assert registro.situacao is S.AGUARDANDO_COMPLEMENTACAO
    assert registro.id not in persistencia.complementacoes


def test_commit_confere_de_novo_anexos_e_chave(persistencia):
    """Corrida só da memória: entre ``gravar`` e ``commit`` outro pedido levou o anexo ou a chave."""
    dono = uuid4()
    k = ChaveIdempotencia(dono, OPERACAO_COMPLEMENTAR, "k" * 16, "h")
    nova = ComplementacaoNova(uuid4(), dono, k, None, None, False, (uuid4(),), datetime.now(UTC))
    with persistencia.unidade_de_complementacao() as uow:
        assert uow.complementacao.reservar_chave(k) is None
        with pytest.raises(AnexoIndisponivel):
            uow.complementacao.gravar(nova)
    sem_anexo = ComplementacaoNova(uuid4(), dono, k, None, None, False, (), datetime.now(UTC))
    with persistencia.unidade_de_complementacao() as uow:
        with pytest.raises(RuntimeError):
            uow.complementacao.gravar(sem_anexo)  # sem reservar a chave antes
        uow.complementacao.reservar_chave(k)
        uow.complementacao.gravar(sem_anexo)
        persistencia._idempotencia[(dono, OPERACAO_COMPLEMENTAR, k.chave)] = RegistroIdempotencia(
            "h", uuid4()
        )
        with pytest.raises(Conflito):
            uow.commit()
    with persistencia.unidade_de_complementacao() as uow:
        uow.rollback()
        with pytest.raises(RuntimeError):
            uow.commit()


def test_repeticao_simultanea_ja_concluida_devolve_a_mesma(svc, persistencia, maquina, relogio, monkeypatch):
    """A chave não estava gravada na leitura, mas a outra chamada concluiu antes da reserva."""
    dono = uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono)
    k = chave()
    primeira = svc.complementar(dono, protocolo, EntradaComplementacao(TEXTO), k)
    lido_antes = dataclasses.replace(
        persistencia.obter_por_protocolo(protocolo), situacao=S.AGUARDANDO_COMPLEMENTACAO
    )
    monkeypatch.setattr(persistencia, "buscar_idempotencia", lambda *a: None)
    monkeypatch.setattr(svc, "_do_dono", lambda *a: lido_antes)
    segunda = svc.complementar(dono, protocolo, EntradaComplementacao(TEXTO), k)
    assert segunda.repetida is True
    assert segunda.detalhe.resumo == primeira.detalhe.resumo


def test_hash_considera_protocolo_e_todos_os_campos():
    base = EntradaComplementacao(TEXTO, {"a": 1}, (uuid4(),))
    assert base.hash_corpo("SEPLAG-2026-000001") != base.hash_corpo("SEPLAG-2026-000002")
    for outra in (
        EntradaComplementacao(None, base.campos, base.anexo_ids),
        EntradaComplementacao(TEXTO, {"a": 2}, base.anexo_ids),
        EntradaComplementacao(TEXTO, base.campos, ()),
    ):
        assert outra.hash_corpo("SEPLAG-2026-000001") != base.hash_corpo("SEPLAG-2026-000001")


def test_log_sem_texto_livre_nem_cpf(svc, persistencia, maquina, relogio, registros_log):
    dono = uuid4()
    protocolo = aguardando(svc, persistencia, maquina, relogio, dono)
    svc.complementar(dono, protocolo, EntradaComplementacao(f"{TEXTO} CPF {CPF_FICTICIO}"), chave())
    bruto = registros_log.texto_bruto()
    assert "solicitacao_complementada" in registros_log.mensagens()
    for proibido in (CPF_FICTICIO, "999982247", "certificado do curso"):
        assert proibido not in bruto
