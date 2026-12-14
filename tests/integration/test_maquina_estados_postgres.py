"""Issue #29: a máquina de estados contra a unidade de trabalho em memória e a Postgres.

Cada transição grava situação (com versão), histórico e ``audit.evento`` numa transação só.
Caminho feliz do §10, complementação, correção, erro de processamento, 409 do domínio e do
*trigger* do banco, concorrência otimista, cadeia de hash íntegra e recuperação após reinício.
O Postgres roda como ``seplag_app`` num banco descartável (pulado sem ``DATABASE_URL``).
Dados fictícios.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import psycopg
import pytest

from seplag_ia.core.banco import Banco
from seplag_ia.core.erros import NaoEncontrado, TransicaoInvalida
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.auditoria import verificar_cadeia
from seplag_ia.dominio.catalogo import catalogo_de_dados
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import Ator, MaquinaEstados
from seplag_ia.dominio.permissoes import PERMISSOES_POR_PAPEL, Papel
from seplag_ia.dominio.repositorios import Solicitacao, UnidadeDeTrabalho
from seplag_ia.dominio.repositorios_postgres import UnidadeDeTrabalhoPostgres
from seplag_ia.dominio.solicitacoes import EntradaSolicitacao, ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres

pytestmark = pytest.mark.integration

S = SituacaoSolicitacao
INICIO = datetime(2026, 12, 1, 15, 0, tzinfo=UTC)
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
ENTRADA = EntradaSolicitacao(
    servico="SEP07", descricao="Quero saber quais documentos preciso para a licença para capacitação."
)


class Relogio:
    """Avança um minuto a cada leitura (ordem estável no histórico)."""

    def __init__(self) -> None:
        self.agora = INICIO

    def __call__(self) -> datetime:
        self.agora += timedelta(minutes=1)
        return self.agora


class Publicador:
    def __init__(self) -> None:
        self.chamadas: list[UUID] = []

    def __call__(self, solicitacao: Solicitacao, uow: UnidadeDeTrabalho, correlation_id: str | None) -> None:
        assert solicitacao.situacao is S.APROVADA
        self.chamadas.append(solicitacao.id)


class Ambiente:
    """Persistência, fábrica de unidades de trabalho e atalhos para os dois backends."""

    def __init__(self, backend: str, request: pytest.FixtureRequest) -> None:
        self.backend = backend
        self.dono: psycopg.Connection | None = None
        if backend == "memoria":
            self.persistencia = PersistenciaSolicitacoesEmMemoria()
            self.banco: Banco | None = None
        else:
            self.url: str = request.getfixturevalue("url_repositorios")
            self.banco = request.getfixturevalue("banco_app")
            self.dono = request.getfixturevalue("dono")
            self.persistencia = PersistenciaSolicitacoesPostgres(self.banco, CifradorDeTeste())
        self.relogio = Relogio()
        self.publicador = Publicador()

    def fabrica_uow(self) -> Callable[[], UnidadeDeTrabalho]:
        if self.banco is None:
            return self.persistencia.armazenamento.unidade_de_trabalho
        banco = self.banco
        return lambda: UnidadeDeTrabalhoPostgres(banco)

    def maquina(self, relogio: Callable[[], datetime] | None = None) -> MaquinaEstados:
        return MaquinaEstados(self.fabrica_uow(), self.publicador, relogio or self.relogio)

    def reiniciar(self) -> MaquinaEstados:
        """Simula o reinício da API: objetos novos; no Postgres, até o ``Banco`` é novo."""
        if self.banco is not None:
            self.banco = Banco(self.url)
        return self.maquina(Relogio())

    def novo_usuario(self) -> UUID:
        if self.dono is None:
            return uuid4()
        return self.dono.execute(
            "INSERT INTO app.usuario (nome_exibicao) VALUES ('Fictício') RETURNING id"
        ).fetchone()[0]

    def nova_solicitacao(self, dono: UUID) -> UUID:
        svc = ServicoSolicitacoes(
            self.persistencia, self.persistencia.anexos(), CATALOGO, CifradorDeTeste(), lambda: INICIO
        )
        criada = svc.criar(dono, ENTRADA, f"chave-{uuid4().hex[:8]}")
        registro = self.persistencia.obter_por_protocolo(criada.detalhe.resumo.protocolo)
        assert registro is not None
        return registro.id

    def ler(self, sid: UUID) -> Solicitacao:
        with self.fabrica_uow()() as uow:
            atual = uow.solicitacoes.obter(sid)
        assert atual is not None
        return atual

    def historico(self, sid: UUID) -> list[tuple[S, S]]:
        with self.fabrica_uow()() as uow:
            return [(r.de, r.para) for r in uow.historico.listar(sid)]

    def eventos_da(self, sid: UUID) -> list[tuple[str | None, str]]:
        with self.fabrica_uow()() as uow:
            eventos = uow.auditoria.listar()
        return [(e.dados["de"], e.dados["para"]) for e in eventos if e.entidade_id == str(sid)]

    def cadeia_integra(self) -> bool:
        with self.fabrica_uow()() as uow:
            eventos = uow.auditoria.listar()
        integra = verificar_cadeia(eventos).integra
        if self.dono is not None:
            primeira_ruim = self.dono.execute("SELECT audit.verificar_cadeia()").fetchone()[0]
            integra = integra and primeira_ruim is None
        return integra


@pytest.fixture
def amb(backend: str, request: pytest.FixtureRequest) -> Ambiente:
    return Ambiente(backend, request)


@pytest.fixture
def solicitante(amb: Ambiente) -> UUID:
    return amb.novo_usuario()


@pytest.fixture
def revisor(amb: Ambiente) -> Ator:
    return Ator.equipe(amb.novo_usuario(), Papel.REVISOR, PERMISSOES_POR_PAPEL[Papel.REVISOR])


@pytest.fixture
def atendente(amb: Ambiente) -> Ator:
    return Ator.equipe(amb.novo_usuario(), Papel.ATENDENTE, PERMISSOES_POR_PAPEL[Papel.ATENDENTE])


SISTEMA = Ator.sistema()


# --------------------------------------------------------------------------- caminhos do §10
def test_caminho_feliz_grava_situacao_historico_e_auditoria(amb, solicitante, revisor):
    sid = amb.nova_solicitacao(solicitante)
    maquina = amb.maquina()
    maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, SISTEMA, correlation_id=str(uuid4()))
    maquina.transicionar(sid, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, SISTEMA)
    resultado = maquina.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, revisor, ultimo_editor_id=None)

    assert resultado.solicitacao.situacao is S.RESPONDIDA
    assert [r.para for r in resultado.registros] == [S.APROVADA, S.RESPONDIDA]
    assert resultado.registros[1].automatica and resultado.registros[1].ator_papel == "sistema"
    assert amb.publicador.chamadas == [sid]

    atual = amb.ler(sid)
    assert atual.situacao is S.RESPONDIDA and atual.versao == 5
    caminho = [
        (S.RECEBIDA, S.EM_PROCESSAMENTO),
        (S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO),
        (S.AGUARDANDO_REVISAO, S.APROVADA),
        (S.APROVADA, S.RESPONDIDA),
    ]
    assert amb.historico(sid) == caminho
    # O recebimento (#28) e as quatro transições, na mesma cadeia.
    assert amb.eventos_da(sid) == [(None, "recebida")] + [(de.value, para.value) for de, para in caminho]
    assert amb.cadeia_integra()


def test_complementacao_e_correcao_voltam_ao_processamento(amb, solicitante, revisor, atendente):
    sid = amb.nova_solicitacao(solicitante)
    maquina = amb.maquina()
    maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, SISTEMA)
    maquina.transicionar(sid, S.EM_PROCESSAMENTO, S.AGUARDANDO_COMPLEMENTACAO, SISTEMA)
    maquina.transicionar(sid, S.AGUARDANDO_COMPLEMENTACAO, S.EM_PROCESSAMENTO, Ator.solicitante(solicitante))
    maquina.transicionar(sid, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, SISTEMA)
    reprovacao = maquina.transicionar(
        sid, S.AGUARDANDO_REVISAO, S.REPROVADA, revisor, "Faltou citar a fonte do prazo."
    )
    assert reprovacao.solicitacao.situacao is S.EM_CORRECAO  # automática na mesma transação
    maquina.transicionar(sid, S.EM_CORRECAO, S.EM_PROCESSAMENTO, atendente)

    assert amb.ler(sid).situacao is S.EM_PROCESSAMENTO
    assert amb.historico(sid)[-3:] == [
        (S.AGUARDANDO_REVISAO, S.REPROVADA),
        (S.REPROVADA, S.EM_CORRECAO),
        (S.EM_CORRECAO, S.EM_PROCESSAMENTO),
    ]
    with amb.fabrica_uow()() as uow:
        reprovado = next(r for r in uow.historico.listar(sid) if r.para is S.REPROVADA)
    assert reprovado.motivo == "Faltou citar a fonte do prazo." and reprovado.ator_id == revisor.id
    assert amb.cadeia_integra()


def test_erro_de_processamento_e_nova_tentativa(amb, solicitante):
    sid = amb.nova_solicitacao(solicitante)
    maquina = amb.maquina()
    maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, SISTEMA)
    maquina.transicionar(sid, S.EM_PROCESSAMENTO, S.ERRO_PROCESSAMENTO, SISTEMA)
    assert amb.ler(sid).situacao is S.ERRO_PROCESSAMENTO
    maquina.transicionar(sid, S.ERRO_PROCESSAMENTO, S.EM_PROCESSAMENTO, SISTEMA)
    assert amb.historico(sid)[-2:] == [
        (S.EM_PROCESSAMENTO, S.ERRO_PROCESSAMENTO),
        (S.ERRO_PROCESSAMENTO, S.EM_PROCESSAMENTO),
    ]
    assert amb.cadeia_integra()


# --------------------------------------------------------------------------- 409
def test_transicao_invalida_no_dominio_da_409_e_nao_grava(amb, solicitante, revisor):
    sid = amb.nova_solicitacao(solicitante)
    with pytest.raises(TransicaoInvalida) as erro:
        amb.maquina().transicionar(sid, S.RECEBIDA, S.APROVADA, revisor, ultimo_editor_id=None)
    assert erro.value.status == 409
    assert erro.value.extensoes["situacao_atual"] == "recebida"
    assert amb.ler(sid) == Solicitacao(sid, solicitante, S.RECEBIDA, 1)
    assert amb.historico(sid) == []
    assert amb.eventos_da(sid) == [(None, "recebida")]


def test_recusa_da_tabela_no_repositorio_vira_o_mesmo_409(amb, solicitante):
    """No Postgres quem recusa é o trigger ``app.validar_alteracao_solicitacao``."""
    sid = amb.nova_solicitacao(solicitante)
    with amb.fabrica_uow()() as uow:
        with pytest.raises(TransicaoInvalida) as erro:
            uow.solicitacoes.atualizar_situacao(sid, S.RESPONDIDA, 1)
        assert erro.value.status == 409
        assert erro.value.extensoes["situacao_atual"] == "recebida"
        assert "não pode ir para" in erro.value.detalhe
        # A unidade continua utilizável (savepoint) e a transição válida passa.
        assert uow.solicitacoes.atualizar_situacao(sid, S.EM_PROCESSAMENTO, 1).versao == 2
    # Sem commit: nada ficou gravado.
    assert amb.ler(sid).situacao is S.RECEBIDA


def test_versao_desatualizada_e_inexistente(amb, solicitante):
    sid = amb.nova_solicitacao(solicitante)
    with amb.fabrica_uow()() as uow:
        with pytest.raises(TransicaoInvalida) as erro:
            uow.solicitacoes.atualizar_situacao(sid, S.EM_PROCESSAMENTO, 7)
        assert erro.value.extensoes["situacao_atual"] == "recebida"
        with pytest.raises(NaoEncontrado):
            uow.solicitacoes.atualizar_situacao(uuid4(), S.EM_PROCESSAMENTO, 1)


def test_duas_transicoes_concorrentes_uma_passa_outra_da_conflito(amb, solicitante):
    sid = amb.nova_solicitacao(solicitante)
    amb.maquina().transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, SISTEMA)

    # As duas leem a mesma versão antes de gravar: o relógio é lido entre a leitura e o UPDATE.
    barreira = threading.Barrier(2, timeout=10)

    def relogio() -> datetime:
        barreira.wait()
        return datetime.now(UTC)

    maquina = amb.maquina(relogio)
    resultados: dict[S, object] = {}

    def disparar(para: S) -> None:
        try:
            resultados[para] = maquina.transicionar(sid, S.EM_PROCESSAMENTO, para, SISTEMA)
        except Exception as erro:
            resultados[para] = erro

    threads = [
        threading.Thread(target=disparar, args=(p,)) for p in (S.AGUARDANDO_REVISAO, S.ERRO_PROCESSAMENTO)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    erros = [r for r in resultados.values() if isinstance(r, Exception)]
    assert len(resultados) == 2 and len(erros) == 1
    assert isinstance(erros[0], TransicaoInvalida) and erros[0].status == 409
    vencedora = next(p for p, r in resultados.items() if not isinstance(r, Exception))
    atual = amb.ler(sid)
    assert atual.situacao is vencedora and atual.versao == 3
    assert amb.historico(sid) == [(S.RECEBIDA, S.EM_PROCESSAMENTO), (S.EM_PROCESSAMENTO, vencedora)]
    assert len(amb.eventos_da(sid)) == 3
    assert amb.cadeia_integra()


# --------------------------------------------------------------------------- reinício
def test_estado_e_lido_de_novo_apos_reinicio(amb, solicitante, revisor):
    sid = amb.nova_solicitacao(solicitante)
    maquina = amb.maquina()
    maquina.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, SISTEMA)
    maquina.transicionar(sid, S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO, SISTEMA)

    nova = amb.reiniciar()
    assert amb.ler(sid).situacao is S.AGUARDANDO_REVISAO
    with pytest.raises(TransicaoInvalida):
        nova.transicionar(sid, S.RECEBIDA, S.EM_PROCESSAMENTO, SISTEMA)
    resultado = nova.transicionar(sid, S.AGUARDANDO_REVISAO, S.APROVADA, revisor, ultimo_editor_id=None)
    assert resultado.solicitacao.situacao is S.RESPONDIDA
    assert len(amb.historico(sid)) == 4
    assert amb.cadeia_integra()


def test_unidade_postgres_fora_do_bloco(banco_app):
    uow = UnidadeDeTrabalhoPostgres(banco_app)
    with pytest.raises(RuntimeError):
        _ = uow.conexao
    with uow:
        assert uow.conexao.execute("SELECT current_user AS u").fetchone()["u"] == "seplag_app"
        uow.commit()
        with pytest.raises(RuntimeError):
            uow.commit()
