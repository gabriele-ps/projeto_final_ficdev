"""Issue #30: rotas /v1/conversas contra o contrato (sem rede, sem banco e sem LLM; dados fictícios)."""

import json
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import yaml
from apoio_auth import entrar_como, servico_teste
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from seplag_ia.api.conversas import AssistenteChat, eventos_chat, pedacos, preparar_assistente
from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.conversas import LimiteJanelaDeslizante, ServicoConversas
from seplag_ia.dominio.conversas_memoria import RepositorioConversasEmMemoria
from seplag_ia.ia.agente import ResultadoChat
from seplag_ia.ia.llm import ErroLLM
from seplag_ia.ia.rag.resposta import CitacaoRag

CONTRATO = yaml.safe_load(
    (Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
)
CONV = PREFIXO_V1 + "/conversas"
PDF = b"%PDF-1.7\n% arquivo ficticio\n"
SSE = {"Accept": "text/event-stream"}
CITACAO = CitacaoRag(
    indice=1,
    documento_id="SEP04-DOC-001",
    chunk_id="SEP04-DOC-001-c0001",
    titulo="Documento fictício",
    url="https://exemplo.gov.br/documento",
    trecho="trecho fictício",
    data_acesso="2026-12-12",
)
TEXTO_LONGO = "Você pode tirar o holerite pelo portal fictício de servidores do estado, " * 3 + "[1]."


def validar(nome_schema: str, corpo) -> None:
    schema = {"$ref": f"#/components/schemas/{nome_schema}", "components": CONTRATO["components"]}
    validador = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    erros = [e.message for e in validador.iter_errors(corpo)]
    assert not erros, erros


def problema(resp, status: int, tipo: str | None = None) -> dict:
    assert resp.status_code == status, resp.text
    assert resp.headers["content-type"].startswith("application/problem+json")
    corpo = resp.json()
    validar("Problema", corpo)
    if tipo:
        assert corpo["type"].endswith("/" + tipo)
    return corpo


class ChatFalso:
    """Imita ``ServicoChat.responder``: guarda as entradas e devolve um roteiro (ou levanta)."""

    def __init__(self) -> None:
        self.entradas = []
        self.falha: Exception | None = None
        self.sem_evidencia = False
        self.servico_sugerido = "SEP07"

    def responder(self, entrada):
        self.entradas.append(entrada)
        if self.falha:
            raise self.falha
        if self.sem_evidencia:
            return ResultadoChat(
                texto="Não encontrei essa informação no acervo.",
                citacoes=[],
                teve_evidencia=False,
                oferta_solicitacao=True,
                servico_sugerido=self.servico_sugerido,
                execucao_id=uuid4(),
            )
        return ResultadoChat(
            texto=TEXTO_LONGO,
            citacoes=[CITACAO],
            teve_evidencia=True,
            oferta_solicitacao=False,
            servico_sugerido=None,
            titulo_sugerido="Holerite pela internet" if entrada.gerar_titulo else None,
            execucao_id=uuid4(),
        )


@pytest.fixture
def auth():
    return servico_teste()


@pytest.fixture
def chat():
    return ChatFalso()


@pytest.fixture
def conversas():
    return ServicoConversas(RepositorioConversasEmMemoria(), CifradorDeTeste())


@pytest.fixture
def app(auth, chat, conversas):
    return criar_app(
        carregar_configuracao({"AMBIENTE": "teste"}),
        autenticacao=auth,
        servico_conversas=conversas,
        servico_chat=chat,
    )


@pytest.fixture
def cli(app):
    return TestClient(app)


def entrar(auth, papeis=("solicitante",), **kwargs):
    _, token = entrar_como(auth, list(papeis), **kwargs)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def h(auth):
    return entrar(auth)


def nova(cli, h, corpo=None) -> dict:
    resp = cli.post(CONV, headers=h, json=corpo) if corpo is not None else cli.post(CONV, headers=h)
    assert resp.status_code == 201, resp.text
    return resp.json()


def enviar(cli, h, conversa_id, texto="Onde tiro o holerite?", accept=None, **extra):
    headers = {**h, **({"Accept": accept} if accept else {})}
    return cli.post(f"{CONV}/{conversa_id}/mensagens", headers=headers, json={"texto": texto, **extra})


def eventos(texto: str) -> list[tuple[str, dict]]:
    saida = []
    for bloco in texto.strip().split("\n\n"):
        linhas = dict(linha.split(": ", 1) for linha in bloco.splitlines())
        saida.append((linhas["event"], json.loads(linhas["data"])))
    return saida


# --------------------------------------------------------------------------- CRUD
def test_criar_listar_obter_excluir(cli, h):
    sem_corpo = nova(cli, h)
    validar("Conversa", sem_corpo)
    assert sem_corpo["titulo"] == "Nova conversa" and sem_corpo["tags"] == []
    com = cli.post(CONV, headers=h, json={"titulo": "Licença", "tags": ["SEP07"]})
    assert com.headers["Location"] == f"/v1/conversas/{com.json()['id']}"
    assert com.json()["titulo"] == "Licença"

    lista = cli.get(CONV, headers=h, params={"por_pagina": 1})
    assert lista.status_code == 200
    validar("Paginacao", lista.json())
    assert lista.json()["total"] == 2 and len(lista.json()["itens"]) == 1
    assert cli.get(CONV, headers=h, params={"arquivadas": "true"}).json()["total"] == 0

    obtida = cli.get(f"{CONV}/{sem_corpo['id']}", headers=h)
    assert obtida.status_code == 200 and obtida.json() == sem_corpo
    assert cli.delete(f"{CONV}/{sem_corpo['id']}", headers=h).status_code == 204
    problema(cli.get(f"{CONV}/{sem_corpo['id']}", headers=h), 404, "nao-encontrado")
    problema(cli.get(f"{CONV}/nao-e-uuid", headers=h), 404)


def test_validacao_da_criacao(cli, h):
    problema(cli.post(CONV, headers=h, json={"titulo": "x" * 121}), 422, "validacao")
    problema(cli.post(CONV, headers=h, json={"tags": ["SEP99"]}), 422, "validacao")
    problema(cli.get(CONV, headers=h, params={"por_pagina": 101}), 400)


def test_isolamento_entre_usuarios_em_todas_as_rotas(cli, auth, h):
    conversa = nova(cli, h)["id"]
    assert enviar(cli, h, conversa).status_code == 200
    outro = entrar(auth)
    for resp in (
        cli.get(f"{CONV}/{conversa}", headers=outro),
        cli.delete(f"{CONV}/{conversa}", headers=outro),
        cli.get(f"{CONV}/{conversa}/mensagens", headers=outro),
        enviar(cli, outro, conversa),
        enviar(cli, outro, conversa, accept="text/event-stream"),
    ):
        problema(resp, 404, "nao-encontrado")
    assert cli.get(CONV, headers=outro).json()["total"] == 0
    assert cli.get(f"{CONV}/{conversa}/mensagens", headers=h).json()["total"] == 2


def test_usuario_id_do_corpo_e_ignorado(cli, auth, h):
    outro = entrar(auth)
    conversa = cli.post(CONV, headers=outro, json={"usuario_id": str(uuid4())}).json()["id"]
    assert cli.get(f"{CONV}/{conversa}", headers=outro).status_code == 200
    problema(cli.get(f"{CONV}/{conversa}", headers=h), 404)


# --------------------------------------------------------------------------- autenticação e permissão
def test_sem_token_401_e_aceite_pendente_403(cli, auth):
    problema(cli.get(CONV), 401, "nao-autenticado")
    problema(cli.post(f"{CONV}/{uuid4()}/mensagens", json={"texto": "Oi"}), 401)
    pendente = entrar(auth, aceites_em_dia=False)
    problema(cli.get(CONV, headers=pendente), 403, "aceite-pendente")


# --------------------------------------------------------------------------- envio em JSON
def test_json_grava_mensagens_titulo_e_segue_o_contrato(cli, h, chat):
    conversa = nova(cli, h, {"tags": ["SEP04"]})["id"]
    resp = enviar(cli, h, conversa, accept="application/json")
    assert resp.status_code == 200, resp.text
    corpo = resp.json()
    validar("RespostaAssistente", corpo)
    assert corpo["teve_evidencia"] is True and corpo["oferta_solicitacao"] is False
    assert corpo["citacoes"][0]["chunk_id"] == "SEP04-DOC-001-c0001"
    assert chat.entradas[0].gerar_titulo is True and chat.entradas[0].tags == ["SEP04"]
    assert cli.get(f"{CONV}/{conversa}", headers=h).json()["titulo"] == "Holerite pela internet"

    msgs = cli.get(f"{CONV}/{conversa}/mensagens", headers=h).json()
    validar("Paginacao", msgs)
    for m in msgs["itens"]:
        validar("Mensagem", m)
    assert [m["papel"] for m in msgs["itens"]] == ["usuario", "assistente"]
    assert (
        msgs["itens"][1]["id"] == corpo["mensagem_id"] and msgs["itens"][1]["citacoes"] == corpo["citacoes"]
    )


def test_titulo_gerado_so_na_primeira_mensagem(cli, h, chat):
    conversa = nova(cli, h)["id"]
    enviar(cli, h, conversa)
    enviar(cli, h, conversa, texto="E o informe de rendimentos?")
    assert [e.gerar_titulo for e in chat.entradas] == [True, False]
    segunda = chat.entradas[1]
    assert [(m.papel, m.texto) for m in segunda.historico] == [
        ("user", "Onde tiro o holerite?"),
        ("assistant", TEXTO_LONGO),
    ]
    assert cli.get(f"{CONV}/{conversa}", headers=h).json()["titulo"] == "Holerite pela internet"


def test_sem_evidencia_oferece_solicitacao(cli, h, chat):
    chat.sem_evidencia = True
    conversa = nova(cli, h)["id"]
    corpo = enviar(cli, h, conversa, tags=["SEP07"]).json()
    validar("RespostaAssistente", corpo)
    assert corpo["teve_evidencia"] is False and corpo["oferta_solicitacao"] is True
    assert corpo["servico_sugerido"] == "SEP07" and corpo["citacoes"] == []


def test_servico_sugerido_fora_do_contrato_e_descartado(cli, h, chat):
    chat.sem_evidencia, chat.servico_sugerido = True, "SEP99"
    corpo = enviar(cli, h, nova(cli, h)["id"]).json()
    validar("RespostaAssistente", corpo)
    assert corpo["servico_sugerido"] is None and corpo["oferta_solicitacao"] is True


def test_configuracao_llm_invalida_deixa_so_o_chat_indisponivel():
    ambiente = {"OPENAI_API_KEY": "chave-ficticia", "LLM_TIMEOUT_S": "nao-e-numero"}
    assert preparar_assistente(ambiente=ambiente) is None


def test_falha_do_llm_no_json_e_503_sem_gravar(cli, h, chat):
    chat.falha = ErroLLM("RateLimitError")
    conversa = nova(cli, h)["id"]
    problema(enviar(cli, h, conversa), 503, "servico-indisponivel")
    assert cli.get(f"{CONV}/{conversa}/mensagens", headers=h).json()["total"] == 0


def test_validacao_da_mensagem(cli, h):
    conversa = nova(cli, h)["id"]
    problema(enviar(cli, h, conversa, texto=""), 422, "validacao")
    problema(enviar(cli, h, conversa, texto="x" * 4001), 422)
    problema(enviar(cli, h, conversa, tags=["SEP01", "SEP02", "SEP03", "SEP04"]), 422)
    problema(enviar(cli, h, conversa, anexo_ids=[str(uuid4()) for _ in range(6)]), 422)


# --------------------------------------------------------------------------- SSE
def test_sse_ordem_e_formato_dos_eventos(cli, h):
    conversa = nova(cli, h)["id"]
    resp = enviar(cli, h, conversa, accept="text/event-stream")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")
    lista = eventos(resp.text)
    tipos = [t for t, _ in lista]
    assert tipos[0] == "inicio" and tipos[-2:] == ["citacoes", "fim"]
    assert set(tipos[1:-2]) == {"delta"} and len(tipos[1:-2]) > 1
    for tipo, dados in lista:
        assert dados["tipo"] == tipo
        validar("EventoChat", dados)
    assert "".join(d["texto"] for t, d in lista if t == "delta") == TEXTO_LONGO
    mensagem_id = lista[0][1]["mensagem_id"]
    assert lista[-1][1]["mensagem_id"] == mensagem_id and lista[-1][1]["teve_evidencia"] is True
    msgs = cli.get(f"{CONV}/{conversa}/mensagens", headers=h).json()["itens"]
    assert msgs[1]["id"] == mensagem_id


def test_sse_falha_do_llm_vira_evento_erro(cli, h, chat):
    chat.falha = ErroLLM("APITimeoutError")
    conversa = nova(cli, h)["id"]
    resp = enviar(cli, h, conversa, accept="text/event-stream")
    assert resp.status_code == 200
    lista = eventos(resp.text)
    assert [t for t, _ in lista] == ["inicio", "erro"]
    validar("EventoChat", lista[1][1])
    assert lista[1][1]["problema"]["status"] == 503
    assert lista[1][1]["problema"]["correlation_id"] == resp.headers["X-Correlation-ID"]
    assert cli.get(f"{CONV}/{conversa}/mensagens", headers=h).json()["total"] == 0


def test_sse_erro_inesperado_vira_evento_erro_500(cli, h, chat):
    chat.falha = RuntimeError("falha fictícia")
    conversa = nova(cli, h)["id"]
    lista = eventos(enviar(cli, h, conversa, accept="text/event-stream").text)
    assert lista[-1][0] == "erro" and lista[-1][1]["problema"]["status"] == 500
    assert "fictícia" not in json.dumps(lista[-1][1])


def test_sse_erro_antes_do_stream_sai_como_problema(cli, h):
    problema(enviar(cli, h, uuid4(), accept="text/event-stream"), 404)


# --------------------------------------------------------------------------- anexos
def test_anexo_do_usuario_oferta_solicitacao_e_de_outro_404(auth, chat):
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste"}), autenticacao=auth, servico_chat=chat)
    cli = TestClient(app)
    h = entrar(auth)
    anexo = cli.post(
        f"{PREFIXO_V1}/anexos", headers=h, files={"arquivo": ("laudo.pdf", PDF, "application/pdf")}
    )
    assert anexo.status_code == 201, anexo.text
    anexo_id = anexo.json()["id"]
    conversa = nova(cli, h)["id"]
    corpo = enviar(cli, h, conversa, anexo_ids=[anexo_id]).json()
    assert corpo["oferta_solicitacao"] is True
    msgs = cli.get(f"{CONV}/{conversa}/mensagens", headers=h).json()["itens"]
    validar("Mensagem", msgs[0])
    assert [a["id"] for a in msgs[0]["anexos"]] == [anexo_id]

    outro = entrar(auth)
    conversa_outro = nova(cli, outro)["id"]
    problema(enviar(cli, outro, conversa_outro, anexo_ids=[anexo_id]), 404)


# --------------------------------------------------------------------------- limite e disponibilidade
def test_limite_de_20_mensagens_por_minuto(auth, chat):
    conversas = ServicoConversas(
        RepositorioConversasEmMemoria(), CifradorDeTeste(), limite=LimiteJanelaDeslizante()
    )
    cli = TestClient(
        criar_app(
            carregar_configuracao({"AMBIENTE": "teste"}),
            autenticacao=auth,
            servico_conversas=conversas,
            servico_chat=chat,
        )
    )
    h = entrar(auth)
    conversa = nova(cli, h)["id"]
    for _ in range(20):
        assert enviar(cli, h, conversa).status_code == 200
    resp = enviar(cli, h, conversa)
    problema(resp, 429, "muitas-requisicoes")
    assert int(resp.headers["Retry-After"]) >= 1
    outro = entrar(auth)
    assert enviar(cli, outro, nova(cli, outro)["id"]).status_code == 200


def test_sem_llm_configurado_envio_503_e_resto_funciona(auth, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    cli = TestClient(criar_app(carregar_configuracao({"AMBIENTE": "teste"}), autenticacao=auth))
    h = entrar(auth)
    conversa = nova(cli, h)["id"]
    corpo = problema(enviar(cli, h, conversa), 503, "servico-indisponivel")
    assert "não configurado" in corpo["detail"]
    assert cli.get(f"{CONV}/{conversa}/mensagens", headers=h).status_code == 200


def test_em_producao_sem_persistencia_conversas_503(auth):
    config = carregar_configuracao({"AMBIENTE": "producao", "JWT_SEGREDO": "x" * 40})
    cli = TestClient(criar_app(config, autenticacao=auth))
    problema(cli.get(CONV, headers=entrar(auth)), 503, "servico-indisponivel")


def test_assistente_montado_uma_vez_na_primeira_mensagem(chat):
    chamadas = []

    def fabrica():
        chamadas.append(1)
        return chat

    assistente = preparar_assistente(ambiente={"OPENAI_API_KEY": "chave-ficticia"}, fabrica=fabrica)
    assert isinstance(assistente, AssistenteChat) and chamadas == []
    assert preparar_assistente(ambiente={}) is None
    conversas = ServicoConversas(RepositorioConversasEmMemoria(), CifradorDeTeste())
    u = uuid4()
    c = conversas.criar(u)
    for _ in range(2):
        assistente.responder(conversas.preparar_turno(u, c.id, "Oi"))
    assert chamadas == [1]


def test_falha_ao_montar_assistente_e_503_e_tenta_de_novo(chat):
    from seplag_ia.core.erros import ServicoIndisponivel

    tentativas = []

    def fabrica():
        tentativas.append(1)
        if len(tentativas) == 1:
            raise ConnectionError("rede fictícia")
        return chat

    assistente = AssistenteChat(fabrica=fabrica)
    conversas = ServicoConversas(RepositorioConversasEmMemoria(), CifradorDeTeste())
    u = uuid4()
    turno = conversas.preparar_turno(u, conversas.criar(u).id, "Oi")
    with pytest.raises(ServicoIndisponivel):
        assistente.responder(turno)
    assert assistente.responder(turno).teve_evidencia is True
    with pytest.raises(ValueError):
        AssistenteChat()


# --------------------------------------------------------------------------- apoio do SSE
def test_pedacos_preserva_o_texto_e_corta_entre_palavras():
    assert pedacos("") == []
    partes = pedacos(TEXTO_LONGO, 40)
    assert "".join(partes) == TEXTO_LONGO and all(len(p) <= 60 for p in partes)
    assert pedacos("palavra" * 20, 10) == ["palavra" * 20]


def test_eventos_chat_conversa_excluida_durante_resposta(chat):
    conversas = ServicoConversas(RepositorioConversasEmMemoria(), CifradorDeTeste())
    u = uuid4()
    c = conversas.criar(u)
    turno = conversas.preparar_turno(u, c.id, "Oi")
    conversas.excluir(u, c.id)

    class Req:
        url = type("U", (), {"path": "/v1/conversas/x/mensagens"})()
        state = type("S", (), {"correlation_id": str(UUID(int=1))})()

    lista = eventos("".join(eventos_chat(Req(), conversas, AssistenteChat(chat), turno)))
    assert [t for t, _ in lista] == ["inicio", "erro"] and lista[1][1]["problema"]["status"] == 404


# ---- #244: a API prepara o assistente ao ligar ---------------------------------------------


def test_aquecer_monta_uma_vez_e_responder_reaproveita():
    montagens = []

    def fabrica():
        montagens.append(1)
        return ChatFalso()

    assistente = AssistenteChat(fabrica=fabrica)
    assistente.aquecer()
    assistente.aquecer()  # já montado: não monta de novo
    assert montagens == [1]
    assert assistente._obter() is assistente._obter()
    assert montagens == [1]


def test_aquecer_que_falha_so_registra_e_a_pergunta_tenta_de_novo(caplog):
    tentativas = []

    def fabrica():
        tentativas.append(1)
        if len(tentativas) == 1:
            raise OSError("acervo ilegível")
        return ChatFalso()

    assistente = AssistenteChat(fabrica=fabrica)
    with caplog.at_level("ERROR"):
        assistente.aquecer()  # não propaga
    assert "assistente_montagem_falhou" in caplog.text
    assert isinstance(assistente._obter(), ChatFalso)
    assert len(tentativas) == 2


def test_lifespan_aquece_o_assistente_em_segundo_plano(auth, conversas):
    import threading

    montado = threading.Event()

    def fabrica():
        montado.set()
        return ChatFalso()

    app = criar_app(
        carregar_configuracao({"AMBIENTE": "teste"}), autenticacao=auth, servico_conversas=conversas
    )
    app.state.assistente = AssistenteChat(fabrica=fabrica)
    assert not montado.is_set()  # criar a app não monta (testes não chamam a OpenAI)
    with TestClient(app):
        assert montado.wait(5)


def test_lifespan_sem_assistente_liga_normalmente(auth, conversas, monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    app = criar_app(
        carregar_configuracao({"AMBIENTE": "teste"}), autenticacao=auth, servico_conversas=conversas
    )
    assert app.state.assistente is None
    with TestClient(app) as cli:
        assert cli.get("/health").status_code == 200
