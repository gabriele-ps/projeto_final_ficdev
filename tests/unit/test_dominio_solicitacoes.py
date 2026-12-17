"""Issue #28: serviço de solicitações (protocolo, idempotência, posse, situação pública, pendências).

Sem banco: persistência em memória dividida com a máquina de estados da #29, relógio controlado,
cifrador de teste e dados fictícios.
"""

import dataclasses
import threading
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from seplag_ia.core.erros import Conflito, DadosInvalidos, NaoEncontrado, TransicaoInvalida
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.anexos import TipoArquivo
from seplag_ia.dominio.catalogo import (
    PrazoComplementacao,
    carregar_catalogo,
    catalogo_de_dados,
    data_de_negocio,
)
from seplag_ia.dominio.estados import SituacaoSolicitacao, TipoAtor, transicao_solicitacao
from seplag_ia.dominio.maquina_estados import Ator, MaquinaEstados
from seplag_ia.dominio.permissoes import Papel, permissoes_dos_papeis
from seplag_ia.dominio.situacao_publica import (
    MSG_CONFLITO_SOLICITANTE,
    SituacaoPublica,
    conflito_para_solicitante,
)
from seplag_ia.dominio.solicitacoes import (
    MSG_ANEXOS,
    MSG_PROTOCOLO_ORIGEM,
    MSG_SERVICO,
    AnexoIndisponivel,
    CodigoPendencia,
    EntradaSolicitacao,
    PedidoComplementacaoRegistrado,
    PendenciaRegistrada,
    RespostaPublicadaRegistro,
    ServicoSolicitacoes,
    formatar_protocolo,
)
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria

S = SituacaoSolicitacao
P = SituacaoPublica
PDF = b"%PDF-1.7 ficticio"
CPF_FICTICIO = "999.982.247-99"
DESCRICAO = "Quero saber quais documentos preciso para a licença para capacitação."
FONTE = {
    "documento_id": "SEP07-DOC-001",
    "trecho": "Trecho fictício do acervo.",
    "url": "https://exemplo.gov.br/x",
}


def _servico(codigo, aceita=True, ativo=True, **extra):
    return {
        "codigo": codigo,
        "nome": f"Serviço {codigo}",
        "aceita_solicitacao_formal": aceita,
        "ativo": ativo,
        "prazo_complementacao_dias": 10,
        "prazo_interno_simulacao": True,
        "fonte_prazo": None,
        **extra,
    }


CATALOGO = catalogo_de_dados(
    {
        "servicos": [
            _servico("SEP07"),
            _servico("SEP02", aceita=False),
            _servico("SEP09", ativo=False),
            _servico("SEP01", prazo_interno_simulacao=False, fonte_prazo=FONTE, prazo_complementacao_dias=15),
            _servico(
                "SEP06",
                prazos={
                    "complementacao": {"dias": 5, "unidade": "dias_corridos", "prazo_interno_simulacao": True}
                },
            ),
        ]
    }
)


class Relogio:
    def __init__(self, inicio: datetime) -> None:
        self.agora = inicio

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **delta) -> datetime:
        self.agora += timedelta(**delta)
        return self.agora


@pytest.fixture
def relogio():
    return Relogio(datetime(2026, 12, 1, 15, 0, tzinfo=UTC))


@pytest.fixture
def persistencia():
    return PersistenciaSolicitacoesEmMemoria()


@pytest.fixture
def svc(persistencia, relogio):
    return ServicoSolicitacoes(persistencia, persistencia.anexos(), CATALOGO, CifradorDeTeste(), relogio)


@pytest.fixture
def maquina(persistencia, relogio):
    return MaquinaEstados(persistencia.armazenamento.unidade_de_trabalho, lambda *a: None, relogio)


def entrada(**campos) -> EntradaSolicitacao:
    return EntradaSolicitacao(**{"servico": "SEP07", "descricao": DESCRICAO, **campos})


def chave() -> str:
    return uuid4().hex


def mover(maquina, persistencia, protocolo, *destinos, relogio=None):
    """Leva a solicitação pelos ``destinos`` com o ator adequado a cada transição."""
    registro = persistencia.obter_por_protocolo(protocolo)
    revisor = Ator.equipe(uuid4(), Papel.REVISOR, frozenset(permissoes_dos_papeis([Papel.REVISOR])))
    for destino in destinos:
        if relogio:
            relogio.avancar(hours=1)
        atual = persistencia.obter(registro.id).situacao
        autorizados = transicao_solicitacao(atual, destino).autorizados
        if TipoAtor.SISTEMA in autorizados:
            ator = Ator.sistema()
        elif TipoAtor.SOLICITANTE in autorizados:
            ator = Ator.solicitante(registro.usuario_id)
        else:
            ator = revisor
        maquina.transicionar(
            registro.id, atual, destino, ator, motivo="Motivo fictício.", ultimo_editor_id=None
        )
    return persistencia.obter(registro.id)


# ------------------------------------------------------------------ protocolo
def test_protocolo_tem_formato_e_sequencia_por_ano(svc):
    dono = uuid4()
    protocolos = [svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo for _ in range(3)]
    assert protocolos == ["SEPLAG-2026-000001", "SEPLAG-2026-000002", "SEPLAG-2026-000003"]


def test_formatar_protocolo_recusa_fora_do_intervalo():
    assert formatar_protocolo(2026, 999_999) == "SEPLAG-2026-999999"
    for ano, numero in ((2026, 0), (2026, 1_000_000), (1999, 1)):
        with pytest.raises(ValueError):
            formatar_protocolo(ano, numero)


def test_virada_de_ano_segue_o_fuso_de_cuiaba(svc, relogio):
    dono = uuid4()
    # 31/12/2026 23:30 em Cuiabá = 01/01/2027 03:30 UTC: ainda é 2026.
    relogio.agora = datetime(2027, 1, 1, 3, 30, tzinfo=UTC)
    assert svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo == "SEPLAG-2026-000001"
    relogio.agora = datetime(2027, 1, 1, 4, 10, tzinfo=UTC)  # 00:10 em Cuiabá
    assert svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo == "SEPLAG-2027-000001"
    relogio.agora = datetime(2027, 1, 1, 5, 0, tzinfo=UTC)
    assert svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo == "SEPLAG-2027-000002"


def test_sequencia_esgotada_responde_503(svc, persistencia):
    persistencia._sequencias[2026] = 999_999
    with pytest.raises(Exception) as exc:
        svc.criar(uuid4(), entrada(), chave())
    assert exc.value.status == 503


def test_protocolos_unicos_com_criacoes_simultaneas(svc):
    total = 40
    barreira = threading.Barrier(total)
    protocolos: list[str] = []
    trava = threading.Lock()

    def criar():
        barreira.wait()
        protocolo = svc.criar(uuid4(), entrada(), chave()).detalhe.resumo.protocolo
        with trava:
            protocolos.append(protocolo)

    threads = [threading.Thread(target=criar) for _ in range(total)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(protocolos) == [f"SEPLAG-2026-{n:06d}" for n in range(1, total + 1)]


# ------------------------------------------------------------------ idempotência
def test_mesma_chave_e_mesmo_corpo_devolve_a_mesma(svc, persistencia):
    dono, k = uuid4(), chave()
    primeira = svc.criar(dono, entrada(campos={"matricula_ficticia": "x"}), k)
    segunda = svc.criar(dono, entrada(campos={"matricula_ficticia": "x"}), k)
    assert not primeira.repetida and segunda.repetida
    assert primeira.detalhe.resumo.protocolo == segunda.detalhe.resumo.protocolo
    assert len(persistencia.listar_do_usuario(dono, None, 100, 0)[0]) == 1


def test_mesma_chave_com_corpo_diferente_e_conflito(svc):
    dono, k = uuid4(), chave()
    svc.criar(dono, entrada(), k)
    with pytest.raises(Conflito) as exc:
        svc.criar(dono, entrada(descricao=DESCRICAO + " Mudou."), k)
    assert exc.value.status == 409


def test_chave_vale_por_dono(svc):
    k = chave()
    a = svc.criar(uuid4(), entrada(), k)
    b = svc.criar(uuid4(), entrada(), k)
    assert not b.repetida
    assert a.detalhe.resumo.protocolo != b.detalhe.resumo.protocolo


def test_repeticao_vale_mesmo_depois_de_mudar_de_situacao(svc, persistencia, maquina):
    dono, k = uuid4(), chave()
    criada = svc.criar(dono, entrada(), k)
    mover(maquina, persistencia, criada.detalhe.resumo.protocolo, S.EM_PROCESSAMENTO)
    repetida = svc.criar(dono, entrada(), k)
    assert repetida.repetida
    assert repetida.detalhe.resumo.situacao is P.EM_PROCESSAMENTO


def test_mesma_chave_simultanea_cria_uma_so(svc, persistencia):
    dono, k, total = uuid4(), chave(), 30
    barreira = threading.Barrier(total)
    resultados: list[object] = []
    trava = threading.Lock()

    def criar(i):
        corpo = entrada() if i % 2 == 0 else entrada(descricao=DESCRICAO + " Outro corpo.")
        barreira.wait()
        try:
            r = svc.criar(dono, corpo, k)
            saida = (r.detalhe.resumo.protocolo, r.repetida, i % 2)
        except Conflito:
            saida = ("conflito", None, i % 2)
        with trava:
            resultados.append(saida)

    threads = [threading.Thread(target=criar, args=(i,)) for i in range(total)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(persistencia.listar_do_usuario(dono, None, 100, 0)[0]) == 1
    criadas = [r for r in resultados if r[1] is False]
    assert len(criadas) == 1
    vencedor = criadas[0][2]
    for protocolo, _, paridade in resultados:
        assert (protocolo == "SEPLAG-2026-000001") == (paridade == vencedor)


def test_corrida_entre_validacao_e_gravacao_tambem_e_conferida_no_repositorio(persistencia, relogio):
    """Duas chamadas passam pela leitura da chave antes de qualquer gravação: o repositório decide."""

    class SemAtalho(PersistenciaSolicitacoesEmMemoria):
        def buscar_idempotencia(self, *args):
            return None

    base = SemAtalho()
    svc = ServicoSolicitacoes(base, base.anexos(), CATALOGO, CifradorDeTeste(), relogio)
    dono, k = uuid4(), chave()
    assert not svc.criar(dono, entrada(), k).repetida
    assert svc.criar(dono, entrada(), k).repetida
    with pytest.raises(Conflito):
        svc.criar(dono, entrada(descricao=DESCRICAO + "!"), k)


def test_hash_do_corpo_considera_todos_os_campos():
    base = entrada()
    variacoes = [
        entrada(servico="SEP01"),
        entrada(descricao=DESCRICAO + "."),
        entrada(campos={"a": 1}),
        entrada(anexo_ids=(uuid4(),)),
        entrada(conversa_id=uuid4()),
        entrada(protocolo_origem="SEPLAG-2026-000001"),
    ]
    assert len({base.hash_corpo(), *(v.hash_corpo() for v in variacoes)}) == 7
    assert entrada(campos={"a": 1, "b": 2}).hash_corpo() == entrada(campos={"b": 2, "a": 1}).hash_corpo()


# ------------------------------------------------------------------ validação de negócio
@pytest.mark.parametrize("servico", ["SEP02", "SEP09", "SEP99"])
def test_servico_sem_solicitacao_formal_e_422(svc, servico):
    with pytest.raises(DadosInvalidos) as exc:
        svc.criar(uuid4(), entrada(servico=servico), chave())
    assert exc.value.extensoes["erros"] == [{"campo": "servico", "mensagem": MSG_SERVICO}]


def test_reabertura_so_de_protocolo_proprio_cancelado_por_decurso(svc, persistencia, maquina):
    dono, outro = uuid4(), uuid4()
    p_dono = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    p_outro = svc.criar(outro, entrada(), chave()).detalhe.resumo.protocolo
    mover(
        maquina,
        persistencia,
        p_outro,
        S.EM_PROCESSAMENTO,
        S.AGUARDANDO_COMPLEMENTACAO,
        S.CANCELADA_POR_DECURSO,
    )

    mensagens = set()
    for origem in (p_dono, p_outro, "SEPLAG-2026-999999"):  # situação errada, de outro, inexistente
        with pytest.raises(DadosInvalidos) as exc:
            svc.criar(dono, entrada(protocolo_origem=origem), chave())
        mensagens.add(exc.value.extensoes["erros"][0]["mensagem"])
    assert mensagens == {MSG_PROTOCOLO_ORIGEM}  # a mesma mensagem: não revela existência

    mover(
        maquina,
        persistencia,
        p_dono,
        S.EM_PROCESSAMENTO,
        S.AGUARDANDO_COMPLEMENTACAO,
        S.CANCELADA_POR_DECURSO,
    )
    nova = svc.criar(dono, entrada(protocolo_origem=p_dono), chave()).detalhe
    assert nova.protocolo_origem == p_dono
    assert nova.resumo.protocolo != p_dono
    assert nova.resumo.situacao is P.RECEBIDA


def test_anexos_vinculados_na_criacao(svc):
    dono = uuid4()
    anexo = svc.enviar_anexo(dono, "laudo.pdf", PDF)
    detalhe = svc.criar(dono, entrada(anexo_ids=(anexo.id,)), chave()).detalhe
    assert [a.id for a in detalhe.anexos] == [anexo.id]
    assert detalhe.anexos[0].protocolo == detalhe.resumo.protocolo
    assert svc.obter_anexo(dono, anexo.id).protocolo == detalhe.resumo.protocolo


def test_anexo_de_outro_inexistente_ou_ja_usado_e_422(svc):
    dono = uuid4()
    alheio = svc.enviar_anexo(uuid4(), "laudo.pdf", PDF)
    usado = svc.enviar_anexo(dono, "outro.pdf", PDF + b"2")
    svc.criar(dono, entrada(anexo_ids=(usado.id,)), chave())
    for anexo_id in (alheio.id, uuid4(), usado.id):
        with pytest.raises(DadosInvalidos) as exc:
            svc.criar(dono, entrada(anexo_ids=(anexo_id,)), chave())
        assert exc.value.extensoes["erros"] == [{"campo": "anexo_ids", "mensagem": MSG_ANEXOS}]


def test_anexo_tomado_por_outra_criacao_no_meio_vira_422(svc, persistencia, monkeypatch):
    dono = uuid4()
    anexo = svc.enviar_anexo(dono, "laudo.pdf", PDF)

    def criar_com_corrida(nova, chave_idem):
        raise AnexoIndisponivel

    monkeypatch.setattr(persistencia, "criar", criar_com_corrida)
    with pytest.raises(DadosInvalidos) as exc:
        svc.criar(dono, entrada(anexo_ids=(anexo.id,)), chave())
    assert exc.value.extensoes["erros"][0]["campo"] == "anexo_ids"


def test_repositorio_recusa_anexo_ja_vinculado(svc, persistencia):
    dono = uuid4()
    anexo = svc.enviar_anexo(dono, "laudo.pdf", PDF)
    svc.criar(dono, entrada(anexo_ids=(anexo.id,)), chave())
    from seplag_ia.dominio.solicitacoes import ChaveIdempotencia, NovaSolicitacao

    nova = NovaSolicitacao(uuid4(), dono, "SEP07", b"x", None, (anexo.id,), None, None, datetime.now(UTC))
    with pytest.raises(AnexoIndisponivel):
        persistencia.criar(nova, ChaveIdempotencia(dono, "solicitacoes_criar", chave(), "h"))


# ------------------------------------------------------------------ texto livre cifrado
def test_texto_livre_so_cifrado_no_armazenamento(svc, persistencia):
    dono = uuid4()
    campos = {"observacao": f"Meu CPF fictício é {CPF_FICTICIO}", "quantidade": 2, "urgente": True, "x": None}
    detalhe = svc.criar(
        dono, entrada(descricao=DESCRICAO + " " + CPF_FICTICIO, campos=campos), chave()
    ).detalhe
    registro = persistencia.obter_por_protocolo(detalhe.resumo.protocolo)
    guardado = registro.descricao_cifrada + (registro.campos_cifrados or b"")
    assert CPF_FICTICIO.encode() not in guardado
    assert DESCRICAO.encode() not in guardado
    assert detalhe.descricao == DESCRICAO + " " + CPF_FICTICIO
    assert dict(detalhe.campos) == campos


def test_sem_campos_nao_grava_campos_cifrados(svc, persistencia):
    detalhe = svc.criar(uuid4(), entrada(), chave()).detalhe
    assert persistencia.obter_por_protocolo(detalhe.resumo.protocolo).campos_cifrados is None
    assert dict(detalhe.campos) == {}


def test_logs_sem_texto_livre_nem_cpf(svc, registros_log):
    dono = uuid4()
    svc.enviar_anexo(dono, f"cpf {CPF_FICTICIO}.pdf", PDF)
    svc.criar(
        dono, entrada(descricao=f"{DESCRICAO} CPF {CPF_FICTICIO}", campos={"o": "segredo fictício"}), chave()
    )
    bruto = registros_log.texto_bruto()
    assert "solicitacao_criada" in bruto and "anexo_recebido" in bruto
    for proibido in (CPF_FICTICIO, "999982247", "licença para capacitação", "segredo fictício", "cpf "):
        assert proibido not in bruto


# ------------------------------------------------------------------ posse e listagem
def test_detalhe_so_do_dono(svc):
    dono, outro = uuid4(), uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    assert svc.obter(dono, protocolo).resumo.protocolo == protocolo
    for usuario, p in ((outro, protocolo), (dono, "SEPLAG-2026-999999"), (dono, "invalido")):
        with pytest.raises(NaoEncontrado) as exc:
            svc.obter(usuario, p)
        assert exc.value.status == 404


def test_listar_minhas_so_do_dono_mais_novas_primeiro_e_paginadas(svc, relogio):
    dono = uuid4()
    svc.criar(uuid4(), entrada(), chave())
    meus = []
    for _ in range(5):
        relogio.avancar(minutes=1)
        meus.append(svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo)
    pagina1 = svc.listar_minhas(dono, pagina=1, por_pagina=2)
    pagina3 = svc.listar_minhas(dono, pagina=3, por_pagina=2)
    assert pagina1.total == 5
    assert [r.protocolo for r in pagina1.itens] == meus[::-1][:2]
    assert [r.protocolo for r in pagina3.itens] == meus[:1]
    assert svc.listar_minhas(dono, pagina=9).itens == ()
    with pytest.raises(ValueError):
        svc.listar_minhas(dono, pagina=0)


def test_filtro_usa_a_situacao_publica(svc, persistencia, maquina):
    dono = uuid4()
    em_correcao = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    recebida = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    mover(maquina, persistencia, em_correcao, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, S.REPROVADA)
    assert persistencia.obter_por_protocolo(em_correcao).situacao is S.EM_CORRECAO
    filtrada = svc.listar_minhas(dono, frozenset({P.EM_PROCESSAMENTO}))
    assert [r.protocolo for r in filtrada.itens] == [em_correcao]
    assert [r.protocolo for r in svc.listar_minhas(dono, frozenset({P.RECEBIDA})).itens] == [recebida]


# ------------------------------------------------------------------ situação pública
def test_estado_interno_nunca_sai_e_horario_nao_revela_movimento(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, relogio=relogio)
    entrou_em_analise = relogio.agora
    mover(maquina, persistencia, protocolo, S.AGUARDANDO_REVISAO, S.REPROVADA, relogio=relogio)
    mover(maquina, persistencia, protocolo, S.AGUARDANDO_REVISAO, relogio=relogio)
    detalhe = svc.obter(dono, protocolo)
    assert persistencia.obter_por_protocolo(protocolo).situacao is S.AGUARDANDO_REVISAO
    assert detalhe.resumo.situacao is P.EM_PROCESSAMENTO
    assert [e.situacao for e in detalhe.linha_do_tempo] == [P.RECEBIDA, P.EM_PROCESSAMENTO]
    assert detalhe.resumo.atualizada_em == entrou_em_analise
    internos = {"aguardando_revisao", "aprovada", "reprovada", "em_correcao", "erro_processamento"}
    assert not internos & {detalhe.resumo.situacao.value, *(e.situacao.value for e in detalhe.linha_do_tempo)}


def test_conflito_da_maquina_convertido_para_o_solicitante(svc, persistencia, maquina):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    registro = mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, S.REPROVADA)
    with pytest.raises(TransicaoInvalida) as exc:
        maquina.transicionar(registro.id, S.RECEBIDA, S.CANCELADA, Ator.solicitante(dono))
    assert exc.value.extensoes["situacao_atual"] == "em_correcao"  # visão da equipe
    publico = conflito_para_solicitante(exc.value)
    assert publico.extensoes == {"situacao_atual": "em_processamento"}
    assert publico.detalhe == MSG_CONFLITO_SOLICITANTE


# ------------------------------------------------------------------ pendências públicas (ADR-007)
def _pedido(registro, relogio, *codigos, humano=True, mensagem="Envie o diploma (fictício)."):
    return PedidoComplementacaoRegistrado(
        solicitacao_id=registro.id,
        pendencias=tuple(PendenciaRegistrada(CodigoPendencia(c), f"Texto {c}") for c in codigos),
        mensagem_ao_solicitante=mensagem,
        ator_id=uuid4() if humano else None,
        registrado_em=relogio.agora,
    )


def test_pendencias_so_do_ultimo_pedido_humano_sem_fundamentacao(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    registro = mover(
        maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, relogio=relogio
    )
    relogio.agora = datetime(2026, 12, 2, 3, 0, tzinfo=UTC)  # 01/12 23:00 em Cuiabá
    mover(maquina, persistencia, protocolo, S.AGUARDANDO_COMPLEMENTACAO)
    persistencia.registrar_pedido_complementacao(
        _pedido(registro, relogio, "CAMPO_AUSENTE", mensagem="antigo")
    )
    persistencia.registrar_pedido_complementacao(
        _pedido(registro, relogio, "DOC_AUSENTE", "FUNDAMENTACAO_INSUFICIENTE", "OUTRO")
    )
    persistencia.registrar_pedido_complementacao(_pedido(registro, relogio, "DOC_ILEGIVEL", humano=False))

    detalhe = svc.obter(dono, protocolo)
    assert detalhe.resumo.situacao is P.AGUARDANDO_COMPLEMENTACAO
    assert [p.codigo for p in detalhe.pendencias] == [CodigoPendencia.DOC_AUSENTE, CodigoPendencia.OUTRO]
    assert detalhe.mensagem_complementacao == "Envie o diploma (fictício)."
    vencimento = date(2026, 12, 11)  # data do pedido em Cuiabá (01/12) + 10 dias corridos
    assert detalhe.resumo.prazo == vencimento
    assert all(
        p.prazo == vencimento and p.prazo_interno_simulacao and p.fonte_prazo is None
        for p in detalhe.pendencias
    )


def test_pendencias_somem_fora_de_aguardando_complementacao(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    registro = mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO)
    persistencia.registrar_pedido_complementacao(_pedido(registro, relogio, "DOC_AUSENTE"))
    assert svc.obter(dono, protocolo).pendencias
    relogio.avancar(hours=1)
    mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO)
    detalhe = svc.obter(dono, protocolo)
    assert detalhe.pendencias == ()
    assert detalhe.mensagem_complementacao is None
    assert detalhe.resumo.prazo is None


def test_pedido_humano_de_ciclo_anterior_nao_reaparece(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    registro = mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO)
    persistencia.registrar_pedido_complementacao(_pedido(registro, relogio, "DOC_AUSENTE"))
    mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO, relogio=relogio)
    detalhe = svc.obter(dono, protocolo)
    assert detalhe.pendencias == ()
    assert detalhe.mensagem_complementacao is None
    assert detalhe.resumo.prazo == data_de_negocio(relogio.agora) + timedelta(days=10)


def test_pendencias_com_fonte_do_prazo(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(servico="SEP01"), chave()).detalhe.resumo.protocolo
    registro = mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO)
    persistencia.registrar_pedido_complementacao(_pedido(registro, relogio, "DOC_AUSENTE"))
    pendencia = svc.obter(dono, protocolo).pendencias[0]
    assert pendencia.prazo_interno_simulacao is False
    assert dict(pendencia.fonte_prazo) == FONTE
    assert pendencia.prazo == data_de_negocio(relogio.agora) + timedelta(days=15)


def test_prazo_especifico_de_complementacao_tem_precedencia():
    assert CATALOGO.prazo_complementacao("SEP06") == PrazoComplementacao(5, True, None)
    assert CATALOGO.prazo_complementacao("SEP99") is None


# ------------------------------------------------------------------ resposta publicada
def test_resposta_so_em_respondida_e_sem_pendencia_interna(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    registro = mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO)
    persistencia.publicar_resposta(
        registro.id,
        RespostaPublicadaRegistro(
            versao=2,
            minuta_resposta="Resposta fictícia aprovada.",
            fontes=({"indice": 1, "documento_id": "SEP07-DOC-001"},),
            pendencias=(
                PendenciaRegistrada(CodigoPendencia.OUTRO, "Orientação."),
                PendenciaRegistrada(CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE, "Interna."),
            ),
            publicada_em=relogio.agora,
        ),
    )
    assert svc.obter(dono, protocolo).resposta is None  # ainda em análise: nada publicado ao dono
    mover(maquina, persistencia, protocolo, S.APROVADA, relogio=relogio)  # automática → respondida
    detalhe = svc.obter(dono, protocolo)
    assert detalhe.resumo.situacao is P.RESPONDIDA
    assert detalhe.resposta.versao == 2
    assert detalhe.resposta.categoria == "SEP07"
    assert [p.codigo for p in detalhe.resposta.pendencias] == [CodigoPendencia.OUTRO]
    assert detalhe.resposta.pendencias[0].prazo_interno_simulacao is None


def test_respondida_sem_resposta_gravada_nao_inventa(svc, persistencia, maquina):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, S.APROVADA)
    assert svc.obter(dono, protocolo).resposta is None


# ------------------------------------------------------------------ anexos
def test_anexo_repetido_do_mesmo_dono_devolve_o_existente(svc):
    dono = uuid4()
    a = svc.enviar_anexo(dono, "a.pdf", PDF)
    b = svc.enviar_anexo(dono, "b.pdf", PDF)
    c = svc.enviar_anexo(uuid4(), "a.pdf", PDF)
    assert a.id == b.id
    assert c.id != a.id
    assert a.tipo is TipoArquivo.PDF and a.tamanho_bytes == len(PDF)


def test_anexo_so_do_dono_e_ids_invalidos_sao_404(svc):
    dono = uuid4()
    anexo = svc.enviar_anexo(dono, "a.pdf", PDF)
    assert svc.baixar_anexo(dono, str(anexo.id)) == (anexo, PDF)
    for usuario, anexo_id in ((uuid4(), anexo.id), (dono, "nao-e-uuid"), (dono, uuid4())):
        with pytest.raises(NaoEncontrado):
            svc.obter_anexo(usuario, anexo_id)
        with pytest.raises(NaoEncontrado):
            svc.excluir_anexo(usuario, anexo_id)


def test_excluir_anexo_vinculado_e_conflito_e_solto_remove(svc):
    dono = uuid4()
    vinculado = svc.enviar_anexo(dono, "a.pdf", PDF)
    solto = svc.enviar_anexo(dono, "b.pdf", PDF + b"b")
    svc.criar(dono, entrada(anexo_ids=(vinculado.id,)), chave())
    with pytest.raises(Conflito):
        svc.excluir_anexo(dono, vinculado.id)
    svc.excluir_anexo(dono, solto.id)
    with pytest.raises(NaoEncontrado):
        svc.obter_anexo(dono, solto.id)


def test_arquivo_original_continua_enquanto_outro_anexo_usa(svc, persistencia):
    a = svc.enviar_anexo(uuid4(), "a.pdf", PDF)
    dono_b = uuid4()
    b = svc.enviar_anexo(dono_b, "b.pdf", PDF)
    svc.excluir_anexo(dono_b, b.id)
    assert persistencia.conteudo(a.id) == PDF


# ------------------------------------------------------------------ relógio, catálogo e cifrador
def test_relogio_sem_fuso_e_erro_de_programacao(persistencia):
    svc = ServicoSolicitacoes(
        persistencia, persistencia.anexos(), CATALOGO, CifradorDeTeste(), lambda: datetime(2026, 1, 1)
    )
    with pytest.raises(ValueError):
        svc.criar(uuid4(), entrada(), chave())


def test_catalogo_real_de_config_dominio():
    catalogo = carregar_catalogo()
    assert {c for c in ("SEP01", "SEP06", "SEP07", "SEP09") if catalogo.aceita_solicitacao(c)} == {
        "SEP01",
        "SEP06",
        "SEP07",
        "SEP09",
    }
    assert not catalogo.aceita_solicitacao("SEP02")
    assert catalogo.prazo_complementacao("SEP07").prazo_interno_simulacao is True


def test_prazo_sem_simulacao_exige_fonte_e_dias_validos():
    with pytest.raises(ValueError):
        PrazoComplementacao(10, False, None)
    with pytest.raises(ValueError):
        PrazoComplementacao(0, True, None)
    with pytest.raises(ValueError):
        data_de_negocio(datetime(2026, 1, 1))


def test_cifrador_de_teste_e_reversivel_e_recusa_valor_estranho():
    cifrador = CifradorDeTeste()
    texto = f"Descrição com acento e CPF {CPF_FICTICIO}"
    cifrado = cifrador.cifrar(texto)
    assert texto.encode() not in cifrado
    assert cifrador.decifrar(cifrado) == texto
    with pytest.raises(ValueError):
        cifrador.decifrar(b"texto em claro")


def test_criacao_grava_evento_de_auditoria_encadeado(svc, persistencia):
    from seplag_ia.dominio.auditoria import verificar_cadeia

    dono = uuid4()
    svc.criar(dono, entrada(descricao=DESCRICAO + " " + CPF_FICTICIO), chave())
    eventos = persistencia.armazenamento.eventos
    assert len(eventos) == 1
    assert eventos[0].tipo == "solicitacao.transicao"
    assert dict(eventos[0].dados) == {"de": None, "para": "recebida", "automatica": False}
    assert eventos[0].ator_id == str(dono)
    assert verificar_cadeia(eventos).integra
    assert UUID(eventos[0].entidade_id)


# ------------------------------------------------------------------ correções da revisão (#28)
def test_criacao_leva_o_correlation_id_ao_evento_de_auditoria(svc, persistencia):
    from seplag_ia.core.correlacao import correlation_id_atual

    marca = correlation_id_atual.set("corr-ficticio-123")
    try:
        svc.criar(uuid4(), entrada(), chave())
    finally:
        correlation_id_atual.reset(marca)
    svc.criar(uuid4(), entrada(), chave())
    eventos = persistencia.armazenamento.eventos
    assert [e.correlation_id for e in eventos] == ["corr-ficticio-123", None]


def test_mesmo_arquivo_em_duas_solicitacoes_cria_anexo_novo_reusando_o_blob(svc, persistencia):
    dono = uuid4()
    primeiro = svc.enviar_anexo(dono, "a.pdf", PDF)
    svc.criar(dono, entrada(anexo_ids=(primeiro.id,)), chave())
    segundo = svc.enviar_anexo(dono, "segundo.pdf", PDF)
    assert segundo.id != primeiro.id
    assert segundo.nome_arquivo == "segundo.pdf"
    detalhe = svc.criar(dono, entrada(anexo_ids=(segundo.id,)), chave()).detalhe
    assert [a.id for a in detalhe.anexos] == [segundo.id]
    assert persistencia.conteudo(segundo.id) == PDF
    assert len({id(b) for b in persistencia._arquivos.values()}) == 1  # um blob por SHA-256
    # repetir o envio enquanto o novo está solto devolve o mesmo (clique duplo)
    terceiro = svc.enviar_anexo(dono, "terceiro.pdf", PDF)
    assert svc.enviar_anexo(dono, "outro.pdf", PDF).id == terceiro.id


def test_reabrir_o_mesmo_protocolo_mais_de_uma_vez_e_permitido(svc, persistencia, maquina):
    dono = uuid4()
    origem = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    mover(maquina, persistencia, origem, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO)
    mover(maquina, persistencia, origem, S.CANCELADA_POR_DECURSO)
    a = svc.criar(dono, entrada(protocolo_origem=origem), chave()).detalhe
    b = svc.criar(dono, entrada(protocolo_origem=origem), chave()).detalhe
    assert a.resumo.protocolo != b.resumo.protocolo
    assert a.protocolo_origem == b.protocolo_origem == origem


def test_listagem_pagina_no_repositorio_e_carrega_historico_em_lote(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolos = []
    for _ in range(5):
        relogio.avancar(minutes=1)
        protocolos.append(svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo)
    mover(maquina, persistencia, protocolos[0], S.EM_PROCESSAMENTO, relogio=relogio)
    svc.criar(uuid4(), entrada(), chave())

    itens, total = persistencia.listar_do_usuario(dono, None, 2, 1)
    assert total == 5
    assert [c.registro.protocolo for c in itens] == [protocolos[3], protocolos[2]]

    internos = frozenset({S.EM_PROCESSAMENTO})
    itens, total = persistencia.listar_do_usuario(dono, internos, 10, 0)
    assert total == 1 and itens[0].registro.protocolo == protocolos[0]
    assert [h.para for h in itens[0].historico] == [S.EM_PROCESSAMENTO]

    chamadas = []
    original = persistencia.historico
    persistencia.historico = lambda sid: chamadas.append(sid) or original(sid)
    pagina = svc.listar_minhas(dono, (P.EM_PROCESSAMENTO,), 1, 10)
    assert pagina.total == 1 and pagina.itens[0].protocolo == protocolos[0]
    assert chamadas == []  # sem N+1: a listagem não consulta o histórico item a item


@pytest.mark.parametrize("deslocamento", [timedelta(0), timedelta(seconds=-1)])
def test_pedido_no_mesmo_instante_ou_antes_da_entrada_aparece(
    svc, persistencia, maquina, relogio, deslocamento
):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    registro = mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, relogio=relogio)
    relogio.avancar(hours=1)
    mover(maquina, persistencia, protocolo, S.AGUARDANDO_COMPLEMENTACAO)
    pedido = _pedido(registro, relogio, "DOC_AUSENTE")
    pedido = dataclasses.replace(pedido, registrado_em=relogio.agora + deslocamento)
    persistencia.registrar_pedido_complementacao(pedido)
    detalhe = svc.obter(dono, protocolo)
    assert [p.codigo for p in detalhe.pendencias] == [CodigoPendencia.DOC_AUSENTE]


@pytest.mark.parametrize("deslocamento", [timedelta(0), timedelta(seconds=-1)])
def test_pedido_do_ciclo_antigo_com_horario_empatado_ou_invertido_nao_reaparece(
    svc, persistencia, maquina, relogio, deslocamento
):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    registro = mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO)
    relogio.avancar(hours=1)
    mover(maquina, persistencia, protocolo, S.EM_PROCESSAMENTO)  # saída no instante T
    pedido = _pedido(registro, relogio, "DOC_AUSENTE")
    pedido = dataclasses.replace(pedido, registrado_em=relogio.agora + deslocamento)
    persistencia.registrar_pedido_complementacao(pedido)
    relogio.avancar(hours=1)
    mover(maquina, persistencia, protocolo, S.AGUARDANDO_COMPLEMENTACAO)
    detalhe = svc.obter(dono, protocolo)
    assert detalhe.pendencias == ()
    assert detalhe.mensagem_complementacao is None


def test_atualizada_em_considera_pedido_e_resposta_exibidos(svc, persistencia, maquina, relogio):
    dono = uuid4()
    protocolo = svc.criar(dono, entrada(), chave()).detalhe.resumo.protocolo
    registro = mover(
        maquina, persistencia, protocolo, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO, relogio=relogio
    )
    entrada_em = relogio.agora
    relogio.avancar(minutes=5)
    persistencia.registrar_pedido_complementacao(_pedido(registro, relogio, "DOC_AUSENTE"))
    assert svc.obter(dono, protocolo).resumo.atualizada_em == entrada_em + timedelta(minutes=5)
    # pedido não humano não é exibido: não mexe em atualizada_em
    relogio.avancar(minutes=5)
    persistencia.registrar_pedido_complementacao(_pedido(registro, relogio, "DOC_ILEGIVEL", humano=False))
    assert svc.obter(dono, protocolo).resumo.atualizada_em == entrada_em + timedelta(minutes=5)

    mover(
        maquina,
        persistencia,
        protocolo,
        S.EM_PROCESSAMENTO,
        S.AGUARDANDO_REVISAO,
        S.APROVADA,
        relogio=relogio,
    )
    publicada_em = relogio.avancar(minutes=30)
    persistencia.publicar_resposta(
        registro.id,
        RespostaPublicadaRegistro(
            versao=1,
            minuta_resposta="Resposta fictícia.",
            fontes=(),
            pendencias=(),
            publicada_em=publicada_em,
        ),
    )
    resumo = svc.obter(dono, protocolo).resumo
    assert resumo.situacao is P.RESPONDIDA
    assert resumo.atualizada_em == publicada_em
    assert svc.listar_minhas(dono, (), 1, 10).itens[0].atualizada_em == publicada_em
