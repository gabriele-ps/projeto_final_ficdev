"""Issue #179: Workflow ``ProcessarSolicitacao`` ligado à API e ao Postgres (LLM falso).

Criar a solicitação pela API dispara o Workflow em segundo plano; ela chega a
``aguardando_revisao`` com o dicionário gravado, o anexo marcado como ``extraido``, o checkpoint
em ``app.processamento_etapa`` e uma linha em ``audit.execucao_agente`` (só metadados). Repetir o
encaminhamento não dá erro nem duplica a versão; o anexo de outra solicitação nunca é lido.
O Postgres roda como ``seplag_app`` num banco descartável (pulado sem ``DATABASE_URL``).
Só dados fictícios.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from apoio_auth import entrar_como, servico_teste

from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.api.processamento import preparar_processamento
from seplag_ia.api.revisao import criar_servico_revisao
from seplag_ia.core.banco import Banco
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.contratos import SituacaoSolicitacao as C
from seplag_ia.dominio.processamento import PortaSolicitacaoDominio
from seplag_ia.dominio.processamento_postgres import ProcessamentoPostgres
from seplag_ia.dominio.solicitacoes import EntradaSolicitacao, ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_postgres import PersistenciaSolicitacoesPostgres
from seplag_ia.ia.extracao import Extrator
from seplag_ia.ia.llm import ClienteFalso
from seplag_ia.ia.solicitacao.classificacao import SaidaClassificacao
from seplag_ia.ia.workflow import CheckpointPostgres, ProcessarSolicitacao

pytestmark = pytest.mark.integration

SOL = PREFIXO_V1 + "/solicitacoes"
CPF_FICTICIO = "999.982.247-99"
DESCRICAO = f"Quero a licença para capacitação; meu CPF é {CPF_FICTICIO}, conforme o anexo."
SEGREDO_ANEXO = "texto reservado do anexo ficticio"
ANEXO_JSON = json.dumps({"matricula": "123456", "observacao": SEGREDO_ANEXO}).encode()


class Ambiente:
    """API real com solicitações, revisão e Workflow sobre o mesmo Postgres; LLM falso."""

    def __init__(self, banco: Banco, dono: psycopg.Connection) -> None:
        self.banco = banco
        self.dono = dono
        self.cifrador = CifradorDeTeste()
        self.persistencia = PersistenciaSolicitacoesPostgres(banco, self.cifrador)
        self.solicitacoes = ServicoSolicitacoes(
            self.persistencia, self.persistencia.anexos(), carregar_catalogo(), self.cifrador
        )
        revisao = criar_servico_revisao(self.solicitacoes)
        assert revisao is not None
        self.revisao = revisao
        self.llm = ClienteFalso(padrao=SaidaClassificacao(codigo="SEP07", confianca=0.9, justificativa="x"))
        config = carregar_configuracao({"AMBIENTE": "teste"})
        disparo = preparar_processamento(
            config,
            self.solicitacoes,
            self.revisao,
            fabrica=lambda porta, ck: ProcessarSolicitacao(
                porta, Extrator(), checkpoint=ck, cliente=self.llm
            ),
        )
        assert disparo is not None
        self.disparo = disparo
        self.auth = servico_teste()
        app = criar_app(
            config,
            autenticacao=self.auth,
            servico_solicitacoes=self.solicitacoes,
            servico_revisao=self.revisao,
            disparo_processamento=disparo,
        )
        self.cli = TestClient(app)
        self.porta = PortaSolicitacaoDominio(self.revisao, ProcessamentoPostgres(banco))

    def cidadao(self) -> tuple[UUID, dict[str, str]]:
        usuario_id, token = entrar_como(self.auth, ["solicitante"])
        uid = UUID(usuario_id)
        self.dono.execute(
            "INSERT INTO app.usuario (id, nome_exibicao) VALUES (%s, %s)", (uid, "Pessoa Fictícia")
        )
        return uid, {"Authorization": f"Bearer {token}"}

    def criar_pela_api(self, uid: UUID, h: dict[str, str]) -> tuple[UUID, UUID, Any]:
        anexo = self.solicitacoes.enviar_anexo(uid, "dados.json", ANEXO_JSON)
        corpo = {
            "servico": "SEP07",
            "descricao": DESCRICAO,
            "campos": {"matricula": "123456"},
            "anexo_ids": [str(anexo.id)],
        }
        resp = self.cli.post(SOL, headers={**h, "Idempotency-Key": uuid4().hex}, json=corpo)
        assert resp.status_code == 201, resp.text
        registro = self.persistencia.obter_por_protocolo(resp.json()["protocolo"])
        assert registro is not None
        return registro.id, anexo.id, resp

    def um(self, sql: str, *params: Any) -> Any:
        return self.dono.execute(sql, params).fetchone()[0]


@pytest.fixture
def amb(banco_app: Banco, dono: psycopg.Connection) -> Ambiente:
    return Ambiente(banco_app, dono)


def test_criar_pela_api_leva_a_aguardando_revisao_com_dicionario_gravado(amb: Ambiente) -> None:
    uid, h = amb.cidadao()
    sid, anexo, resp = amb.criar_pela_api(uid, h)
    assert resp.json()["situacao"] == "recebida"  # a resposta sai antes do Workflow

    assert amb.um("SELECT situacao FROM app.solicitacao WHERE id = %s", sid) == "aguardando_revisao"
    assert amb.um("SELECT processando_ate FROM app.solicitacao WHERE id = %s", sid) is None  # trava liberada
    versoes = amb.dono.execute(
        "SELECT versao, origem, conteudo FROM app.dicionario_resposta WHERE solicitacao_id = %s", (sid,)
    ).fetchall()
    assert [(v[0], v[1]) for v in versoes] == [(1, "ia")]
    assert versoes[0][2]["protocolo"] == resp.json()["protocolo"]
    assert amb.um("SELECT situacao_extracao FROM app.anexo WHERE id = %s", anexo) == "extraido"
    papeis = [
        r[0]
        for r in amb.dono.execute(
            "SELECT ator_papel FROM app.historico_situacao WHERE solicitacao_id = %s AND de IS NOT NULL",
            (sid,),
        ).fetchall()
    ]
    assert papeis == ["sistema", "sistema"]  # recebida → em_processamento → aguardando_revisao
    # checkpoint cifrado no banco; ao fim da rodada só a extração fica guardada
    etapas = amb.dono.execute(
        "SELECT etapa, saida_cifrado IS NOT NULL FROM app.processamento_etapa WHERE solicitacao_id = %s"
        " ORDER BY etapa",
        (sid,),
    ).fetchall()
    assert ("extrair", True) in etapas and ("gerar_dicionario", False) in etapas
    assert amb.llm.chamadas and CPF_FICTICIO not in str(amb.llm.chamadas[0].mensagens)


def test_auditoria_da_execucao_so_com_metadados(amb: Ambiente) -> None:
    uid, h = amb.cidadao()
    sid, _, resp = amb.criar_pela_api(uid, h)
    linhas = amb.dono.execute(
        "SELECT row_to_json(e)::text, status, passos, erro, correlation_id FROM audit.execucao_agente e"
        " WHERE alvo = 'processar_solicitacao' AND alvo_id = %s",
        (sid,),
    ).fetchall()
    assert len(linhas) == 1
    texto, status, passos, erro, correlation_id = linhas[0]
    assert (status, passos, erro) == ("concluida", 3, None)
    assert correlation_id == resp.headers["x-correlation-id"]
    for segredo in (CPF_FICTICIO, SEGREDO_ANEXO, DESCRICAO, "123456"):
        assert segredo not in texto


def test_repetir_encaminhar_nao_da_erro_nem_duplica_versao(amb: Ambiente) -> None:
    uid, h = amb.cidadao()
    sid, _, _ = amb.criar_pela_api(uid, h)
    for _ in range(2):
        amb.porta.transicionar(sid, C.EM_PROCESSAMENTO, C.AGUARDANDO_REVISAO, "minuta pronta")
    (atual,) = amb.dono.execute(
        "SELECT conteudo FROM app.dicionario_resposta WHERE solicitacao_id = %s", (sid,)
    ).fetchone()
    from seplag_ia.dominio.contratos import DicionarioResposta

    amb.porta.salvar_dicionario(sid, DicionarioResposta.model_validate(atual))  # mesma minuta: nada novo
    workflow = ProcessarSolicitacao(
        amb.porta, Extrator(), checkpoint=CheckpointPostgres(amb.banco, amb.cifrador), cliente=amb.llm
    )
    assert workflow.executar(sid, motivo="retomada").status == "ignorada"
    assert amb.um("SELECT count(*) FROM app.dicionario_resposta WHERE solicitacao_id = %s", sid) == 1
    assert amb.um("SELECT situacao FROM app.solicitacao WHERE id = %s", sid) == "aguardando_revisao"


def test_anexo_de_outra_solicitacao_nunca_e_lido(amb: Ambiente) -> None:
    uid_a, h_a = amb.cidadao()
    uid_b, _ = amb.cidadao()
    sid_a, anexo_a, _ = amb.criar_pela_api(uid_a, h_a)
    anexo_b = amb.solicitacoes.enviar_anexo(uid_b, "outro.json", b'{"de": "outra pessoa"}')
    entrada = EntradaSolicitacao("SEP07", DESCRICAO, anexo_ids=(anexo_b.id,))
    criada_b = amb.solicitacoes.criar(uid_b, entrada, uuid4().hex)
    sid_b = amb.persistencia.obter_por_protocolo(criada_b.detalhe.resumo.protocolo).id
    solto = amb.solicitacoes.enviar_anexo(uid_a, "solto.json", b'{"solto": true}')

    assert amb.porta.conteudo_anexo(sid_a, anexo_a) == ANEXO_JSON
    assert amb.porta.conteudo_anexo(sid_a, anexo_b.id) is None
    assert amb.porta.conteudo_anexo(sid_b, anexo_a) is None
    assert amb.porta.conteudo_anexo(sid_a, solto.id) is None
    assert [a.anexo_id for a in amb.porta.carregar(sid_a).anexos] == [anexo_a]


def test_carregar_decifra_e_marcar_extracao(amb: Ambiente) -> None:
    uid, h = amb.cidadao()
    sid, anexo, _ = amb.criar_pela_api(uid, h)
    dados = amb.porta.carregar(sid)
    assert dados.descricao == DESCRICAO and dict(dados.campos) == {"matricula": "123456"}
    assert dados.situacao is C.AGUARDANDO_REVISAO
    amb.porta.marcar_extracao(anexo, "erro")
    assert amb.um("SELECT situacao_extracao FROM app.anexo WHERE id = %s", anexo) == "erro"
    with pytest.raises(LookupError):
        amb.porta.carregar(uuid4())


def test_retomada_ao_ligar_processa_a_solicitacao_parada(amb: Ambiente) -> None:
    """#244: a API reiniciou com a solicitação em em_processamento; ao ligar, o Workflow a retoma."""
    uid, _ = amb.cidadao()
    entrada = EntradaSolicitacao(servico="SEP07", descricao=DESCRICAO, campos={"matricula": "123456"})
    criada = amb.solicitacoes.criar(uid, entrada, uuid4().hex)  # pelo serviço: nada é disparado
    registro = amb.persistencia.obter_por_protocolo(criada.detalhe.resumo.protocolo)
    assert registro is not None
    sid = registro.id
    amb.porta.transicionar(sid, C.RECEBIDA, C.EM_PROCESSAMENTO, "início do processamento automático")
    assert sid in ProcessamentoPostgres(amb.banco).ids_para_retomar()

    assert amb.disparo.retomar_parados() >= 1
    assert amb.um("SELECT situacao FROM app.solicitacao WHERE id = %s", sid) == "aguardando_revisao"
    assert sid not in ProcessamentoPostgres(amb.banco).ids_para_retomar()


def test_retomada_ao_ligar_processa_a_solicitacao_parada_em_recebida(amb: Ambiente) -> None:
    """#312: a API caiu antes da transição recebida → em_processamento; ao ligar, o Workflow a processa."""
    uid, _ = amb.cidadao()
    entrada = EntradaSolicitacao(servico="SEP07", descricao=DESCRICAO, campos={"matricula": "123456"})
    criada = amb.solicitacoes.criar(uid, entrada, uuid4().hex)  # pelo serviço: nada é disparado
    registro = amb.persistencia.obter_por_protocolo(criada.detalhe.resumo.protocolo)
    assert registro is not None
    sid = registro.id
    assert amb.um("SELECT situacao FROM app.solicitacao WHERE id = %s", sid) == "recebida"
    assert sid in ProcessamentoPostgres(amb.banco).ids_para_retomar()

    assert amb.disparo.retomar_parados() >= 1
    assert amb.um("SELECT situacao FROM app.solicitacao WHERE id = %s", sid) == "aguardando_revisao"
    assert sid not in ProcessamentoPostgres(amb.banco).ids_para_retomar()
