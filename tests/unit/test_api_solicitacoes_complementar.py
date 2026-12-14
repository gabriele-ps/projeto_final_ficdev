"""Issue #114: ``POST /v1/solicitacoes/{protocolo}/complementacao`` contra o contrato.

Sem rede, banco nem LLM: autenticação e solicitações em memória, Workflow trocado por um dublê que
só anota os disparos, relógio controlado e dados fictícios.
"""

from uuid import UUID, uuid4

import pytest
from apoio_auth import entrar_como, servico_teste
from fastapi.testclient import TestClient
from test_api_solicitacoes import (
    CPF_FICTICIO,
    PDF,
    SOL,
    Relogio,
    enviar,
    forcar_situacao,
    problema,
    status_do_contrato,
    validar,
)

from seplag_ia.api.main import criar_app
from seplag_ia.api.processamento import DisparoProcessamento
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.situacao_publica import MSG_CONFLITO_SOLICITANTE
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.ia.workflow import ResultadoWorkflow

S = SituacaoSolicitacao
CAMINHO = "/v1/solicitacoes/{protocolo}/complementacao"
DESCRICAO = "Quero saber quais documentos preciso para a licença para capacitação."
TEXTO = "Segue o certificado do curso fictício pedido pela equipe."


class ExecutorFalso:
    """Dublê do Workflow: anota ``(solicitacao_id, motivo)`` e não muda nada."""

    def __init__(self) -> None:
        self.chamadas: list[tuple[UUID, str]] = []

    def executar(self, solicitacao_id: UUID, *, motivo: str = "retomada") -> ResultadoWorkflow:
        self.chamadas.append((solicitacao_id, motivo))
        return ResultadoWorkflow("exec-ficticia", "concluida", S.EM_PROCESSAMENTO, ())


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture
def auth():
    return servico_teste()


@pytest.fixture
def persistencia():
    return PersistenciaSolicitacoesEmMemoria()


@pytest.fixture
def svc(persistencia, relogio):
    return ServicoSolicitacoes(
        persistencia, persistencia.anexos(), carregar_catalogo(), CifradorDeTeste(), relogio
    )


@pytest.fixture
def executor():
    return ExecutorFalso()


@pytest.fixture
def cli(auth, svc, persistencia, executor):
    def resolver(protocolo: str) -> UUID | None:
        registro = persistencia.obter_por_protocolo(protocolo)
        return registro.id if registro else None

    app = criar_app(
        carregar_configuracao({"AMBIENTE": "teste"}),
        autenticacao=auth,
        servico_solicitacoes=svc,
        disparo_processamento=DisparoProcessamento(lambda: executor, resolver),
    )
    return TestClient(app)


def _cabecalhos(auth, papeis=("solicitante",)):
    usuario_id, token = entrar_como(auth, list(papeis))
    return UUID(usuario_id), {"Authorization": f"Bearer {token}"}


@pytest.fixture
def h(auth):
    return _cabecalhos(auth)[1]


def _aguardando(cli, h, persistencia, relogio, executor, **extra):
    """Cria (o dublê anota o disparo da criação), e leva a ``aguardando_complementacao``."""
    corpo = {"servico": "SEP07", "descricao": DESCRICAO, **extra}
    resp = cli.post(SOL, headers={**h, "Idempotency-Key": uuid4().hex}, json=corpo)
    assert resp.status_code == 201, resp.text
    protocolo = resp.json()["protocolo"]
    forcar_situacao(persistencia, protocolo, S.EM_PROCESSAMENTO, relogio.agora)
    forcar_situacao(persistencia, protocolo, S.AGUARDANDO_COMPLEMENTACAO, relogio.agora)
    executor.chamadas.clear()
    return protocolo


@pytest.fixture
def protocolo(cli, h, persistencia, relogio, executor):
    return _aguardando(cli, h, persistencia, relogio, executor)


def complementar(cli, h, protocolo, corpo=None, chave=None):
    return cli.post(
        CAMINHO.format(protocolo=protocolo),
        headers={**h, "Idempotency-Key": chave or uuid4().hex},
        json={"texto": TEXTO} if corpo is None else corpo,
    )


def test_caminho_feliz_200_contrato_e_disparo_com_motivo_complementacao(
    cli, h, protocolo, persistencia, executor
):
    anexo = enviar(cli, h).json()
    resp = complementar(
        cli, h, protocolo, {"texto": TEXTO, "campos": {"horas": 40}, "anexo_ids": [anexo["id"]]}
    )
    assert resp.status_code == 200, resp.text
    assert resp.status_code in status_do_contrato(CAMINHO, "post")
    corpo = resp.json()
    validar("SolicitacaoDetalhe", corpo)
    assert corpo["situacao"] == "em_processamento"
    assert corpo["campos"] == {"horas": 40}
    assert [a["id"] for a in corpo["anexos"]] == [anexo["id"]]
    assert corpo["anexos"][0]["protocolo"] == protocolo
    assert "idempotency-replayed" not in resp.headers
    registro = persistencia.obter_por_protocolo(protocolo)
    assert registro.situacao is S.EM_PROCESSAMENTO
    assert executor.chamadas == [(registro.id, "complementacao")]


def test_rota_declara_a_permissao_e_a_idempotency_key_do_contrato(cli):
    operacao = cli.app.openapi()["paths"][CAMINHO]["post"]
    assert operacao["operationId"] == "solicitacoes_complementar"
    from test_api_solicitacoes import CONTRATO

    contrato = CONTRATO["paths"][CAMINHO]["post"]
    assert contrato["x-permissao"] == "solicitacao:propria"
    assert {"$ref": "#/components/parameters/IdempotencyKey"} in contrato["parameters"]


def test_de_outro_usuario_404_sem_disparo(cli, auth, protocolo, persistencia, executor):
    _, intruso = _cabecalhos(auth)
    problema(complementar(cli, intruso, protocolo), 404, "nao-encontrado")
    problema(complementar(cli, intruso, "SEPLAG-2026-999999"), 404, "nao-encontrado")
    assert persistencia.obter_por_protocolo(protocolo).situacao is S.AGUARDANDO_COMPLEMENTACAO
    assert executor.chamadas == []


@pytest.mark.parametrize(
    ("interna", "publica"),
    [
        (S.EM_PROCESSAMENTO, "em_processamento"),
        (S.AGUARDANDO_REVISAO, "em_processamento"),
        (S.CANCELADA_POR_DECURSO, "cancelada_por_decurso"),
    ],
)
def test_fora_de_aguardando_complementacao_409_com_situacao_publica(
    cli, h, protocolo, persistencia, relogio, executor, interna, publica
):
    forcar_situacao(persistencia, protocolo, interna, relogio.agora)
    corpo = problema(complementar(cli, h, protocolo), 409, "transicao-invalida")
    assert corpo["situacao_atual"] == publica
    assert corpo["detail"] == MSG_CONFLITO_SOLICITANTE
    assert interna.value not in corpo["detail"]
    assert executor.chamadas == []


def test_mesma_chave_mesmo_corpo_repete_sem_disparar_de_novo(cli, h, protocolo, executor):
    chave = uuid4().hex
    primeira = complementar(cli, h, protocolo, chave=chave)
    segunda = complementar(cli, h, protocolo, chave=chave)
    assert segunda.status_code == 200
    assert segunda.headers["idempotency-replayed"] == "true"
    validar("SolicitacaoDetalhe", segunda.json())
    assert segunda.json() == primeira.json()
    assert len(executor.chamadas) == 1


def test_mesma_chave_com_corpo_diferente_409_sem_ecoar_o_corpo(cli, h, protocolo):
    chave = uuid4().hex
    complementar(cli, h, protocolo, chave=chave)
    resp = complementar(cli, h, protocolo, {"texto": f"CPF {CPF_FICTICIO}"}, chave)
    corpo = problema(resp, 409, "conflito")
    assert CPF_FICTICIO not in resp.text
    assert "Idempotency-Key" in corpo["detail"]


@pytest.mark.parametrize("chave", [None, "curta", "x" * 65])
def test_idempotency_key_obrigatoria_e_com_tamanho(cli, h, protocolo, chave):
    cabecalhos = {**h, **({"Idempotency-Key": chave} if chave else {})}
    resp = cli.post(CAMINHO.format(protocolo=protocolo), headers=cabecalhos, json={"texto": TEXTO})
    problema(resp, 400, "requisicao-invalida")


@pytest.mark.parametrize(
    "corpo",
    [
        {},
        {"texto": ""},
        {"texto": "   "},
        {"texto": None},
        {"campos": {}},
        {"anexo_ids": []},
        {"desconhecida": 1},
        {"texto": "x" * 5001},
        {"texto": 123},
        {"anexo_ids": ["nao-e-uuid"]},
        {"anexo_ids": [str(uuid4()) for _ in range(11)]},
        {"anexo_ids": ["00000000-0000-4000-8000-000000000001"] * 2},
        {"campos": {"a": [1, 2]}},
        {"campos": {"": "vazio"}},
        {"campos": {"a": "x" * 1001}},
        [],
    ],
)
def test_corpo_fora_do_contrato_422_sem_mudar_nada(cli, h, protocolo, persistencia, executor, corpo):
    resp = complementar(cli, h, protocolo, corpo)
    problema(resp, 422)
    assert persistencia.obter_por_protocolo(protocolo).situacao is S.AGUARDANDO_COMPLEMENTACAO
    assert executor.chamadas == []


@pytest.mark.parametrize("corpo", [{"texto": "a"}, {"campos": {"matricula": "123"}}, {"texto": "x" * 5000}])
def test_corpo_minimo_do_contrato_e_aceito(cli, h, protocolo, corpo):
    resp = complementar(cli, h, protocolo, corpo)
    assert resp.status_code == 200, resp.text


def test_anexo_de_outro_usuario_422_sem_vincular(cli, h, auth, protocolo, persistencia, executor):
    _, outro = _cabecalhos(auth)
    alheio = enviar(cli, outro, conteudo=PDF + b"outro").json()
    corpo = problema(complementar(cli, h, protocolo, {"anexo_ids": [alheio["id"]]}), 422)
    assert corpo["erros"][0]["campo"] == "anexo_ids"
    assert cli.get(f"/v1/anexos/{alheio['id']}", headers=outro).json()["protocolo"] is None
    assert persistencia.obter_por_protocolo(protocolo).situacao is S.AGUARDANDO_COMPLEMENTACAO
    assert executor.chamadas == []


def test_sem_token_401(cli, protocolo):
    problema(complementar(cli, {}, protocolo), 401)
