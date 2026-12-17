"""AppTest do Assistente, S08–S12 (#66): conversa nova, resposta, "não encontrei", gerenciar conversa.

Sem rede: tudo com `MOCK=1` (ClienteMock com estado em `st.session_state["mock_estado"]`). Dados
FICTÍCIOS de `web/mock/assistente.json`; o streaming do MOCK roda sem pausa nos testes.
"""

import copy
from collections import Counter
from pathlib import Path

import pytest
from cliente_api import ClienteMock, ErroApi
from componentes.texto import escapar_markdown
from estilo.preferencias import PreferenciasAcessibilidade
from streamlit.testing.v1 import AppTest

INICIO = str(Path(__file__).resolve().parents[3] / "web" / "Inicio.py")
ASSISTENTE = "paginas/cidadao_assistente.py"
TEMPO_LIMITE = 15
SEMENTE = "6f1c2a3b-4d5e-4f60-8a71-0b2c3d4e5f61"  # "Exemplo fictício: dúvida sobre posse"
ARQUIVADA = "6f1c2a3b-4d5e-4f60-8a71-0b2c3d4e5f62"
PERGUNTA_POSSE = "Qual é o prazo para tomar posse?"
PERGUNTA_FORA = "Quanto tempo leva o pedido de licença sem vencimento especial?"
PERGUNTA_SEM_FONTE = "Quero saber sobre um assunto que o acervo não tem"
NAO_ENCONTREI = "Não encontrei isso nas fontes oficiais que consulto."
CORRELACAO = "0b8f3c2e-5d1a-4c6b-9e7f-112233445566"


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setenv("MOCK", "1")
    monkeypatch.setattr(ClienteMock, "PAUSA_STREAMING_S", 0)


def abrir(perfil: str = "solicitante", catalogo: list | None = None, **estado) -> AppTest:
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    tokens = ClienteMock.entrar_como(perfil)
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = ClienteMock(tokens).auth_eu()
    if catalogo is not None:
        at.session_state["catalogo_servicos"] = catalogo
    for chave, valor in estado.items():
        at.session_state[chave] = valor
    at.run()
    at.switch_page(ASSISTENTE).run()
    assert not at.exception
    return at


def perguntar(at: AppTest, texto: str) -> AppTest:
    at.chat_input(key="chat_entrada").set_value(texto).run()
    assert not at.exception
    return at


def textos(at: AppTest) -> list[str]:
    grupos = (at.main.markdown, at.main.text, at.main.caption, at.main.info, at.main.warning, at.main.error)
    return [str(e.value) for g in grupos for e in g] + [str(s.value) for s in at.main.success]


def rotulos(at: AppTest) -> list[str]:
    return [b.label for b in at.button]


def botao(at: AppTest, rotulo: str):
    return next(b for b in at.button if b.label == rotulo)


def clicar(at: AppTest, rotulo: str) -> AppTest:
    botao(at, rotulo).click().run()
    assert not at.exception
    return at


def catalogo_com_perguntas() -> list[dict]:
    """Catálogo do MOCK com só duas perguntas FICTÍCIAS (uma com Markdown malicioso)."""
    catalogo = copy.deepcopy(ClienteMock().listar_servicos())
    perguntas = {
        "SEP02": ["Exemplo fictício: o que levar no dia da posse?"],
        "SEP07": ["Exemplo fictício: [x](javascript:alert(1))", "Exemplo fictício: como pedir licença?"],
    }
    for servico in catalogo:
        servico["perguntas_exemplo"] = perguntas.get(servico["codigo"], [])
    return catalogo


def conversas_mock(at: AppTest) -> list[dict]:
    return at.session_state["mock_estado"]["conversas"]["solicitante"]


def exemplos(at: AppTest) -> list[str]:
    return [b.label for b in at.main.button if (b.key or "").startswith("chat_exemplo_")]


def lista(at: AppTest) -> list[str]:
    """Títulos do painel "Conversas" (coluna da esquerda, na área principal)."""
    return [b.label for b in at.main.button if (b.key or "").startswith("chat_abrir_")]


def trechos(at: AppTest) -> list[str]:
    return [e.label for e in at.main.expander if e.label.startswith("Ver trecho")]


# ------------------------------------------------------------------ S08 conversa nova
def test_conversa_vazia_do_prototipo_com_cartoes_de_exemplo_do_catalogo():
    at = abrir()
    assert [t.value for t in at.title] == ["Assistente SEPLAG"]
    assert [h.value for h in at.main.header] == ["Conversas", "Como posso ajudar?"]
    assert "Faça uma pergunta sobre os serviços da SEPLAG." in textos(at)
    catalogo = ClienteMock().listar_servicos()
    primeiras = [escapar_markdown(s["perguntas_exemplo"][0]) for s in catalogo][:6]
    assert exemplos(at) == primeiras  # uma por serviço, até 6, todas do catálogo (acervo)
    assert len(set(exemplos(at))) == len(exemplos(at))  # nomes acessíveis únicos
    assert not at.main.pills  # sem pílulas de assunto
    assert "Sem assunto marcado, o assistente identifica sozinho." not in textos(at)
    assert "O assistente pode errar. Confira as fontes citadas." in textos(at)
    assert at.chat_input(key="chat_entrada").placeholder == "Digite sua mensagem..."
    assert at.button(key="chat_nova").label == "Nova conversa"
    assert not any(b.label == "Opções desta conversa" for b in at.main.button)  # só com conversa aberta
    assert "conversa" not in at.query_params


def test_sem_perguntas_no_catalogo_nao_mostra_cartoes():
    catalogo = copy.deepcopy(ClienteMock().listar_servicos())
    for servico in catalogo:
        servico["perguntas_exemplo"] = []
    at = abrir(catalogo=catalogo)
    assert [h.value for h in at.main.header] == ["Conversas", "Como posso ajudar?"]
    assert not exemplos(at)  # a web nunca inventa pergunta


def test_perguntas_de_exemplo_do_catalogo_escapadas_e_clicaveis():
    at = abrir(catalogo=catalogo_com_perguntas())
    assert exemplos(at) == [  # a 1ª de cada serviço
        escapar_markdown("Exemplo fictício: o que levar no dia da posse?"),
        "Exemplo fictício\\: \\[x\\]\\(javascript\\:alert\\(1\\)\\)",
    ]
    at.button(key="chat_exemplo_0").click().run()
    assert not at.exception
    assert escapar_markdown("Exemplo fictício: o que levar no dia da posse?") in textos(at)  # foi enviada
    assert [h.value for h in at.main.header] == ["Conversas"]  # a conversa não está mais vazia
    assert not exemplos(at)


def test_painel_de_conversas_na_pagina_com_arquivadas_recolhidas():
    at = abrir()
    assert lista(at) == ["Exemplo fictício\\: dúvida sobre posse"]
    assert [e.label for e in at.main.expander] == ["Conversas arquivadas (1)"]
    assert not at.main.expander[0].proto.expanded  # recolhidas
    assert "Desarquivar Exemplo fictício\\: consignação" in [b.label for b in at.main.button]
    # O menu azul volta a ter só as páginas: nada de conversa lá, "Conectado como…" por último.
    assert not [b for b in at.sidebar.button if (b.key or "").startswith("chat_")]
    assert not at.sidebar.expander
    assert at.sidebar.caption[-1].value.startswith("Conectado como ")


def test_historico_vazio_e_erro_ao_carregar(monkeypatch):
    at = abrir("gestor")
    assert "Suas conversas vão aparecer aqui." in [m.value for m in at.main.markdown]
    assert "Nenhuma conversa arquivada." in [m.value for m in at.main.markdown]

    def falha(self, **_):
        raise ErroApi(503, title="Indisponível", correlation_id=CORRELACAO)

    monkeypatch.setattr(ClienteMock, "conversas_listar", falha)
    at = abrir()
    assert "Não conseguimos carregar suas conversas." in [m.value for m in at.main.markdown]
    assert at.main.button(key="chat_lista_tentar").label == "Tentar de novo"
    assert at.button(key="chat_nova").label == "Nova conversa"  # continua no painel
    assert at.chat_input(key="chat_entrada")  # o chat novo continua usável
    perguntar(at, PERGUNTA_POSSE)
    assert "**Fontes**" in textos(at)


def test_intencao_pos_login_leva_o_servico_sem_pilula():
    at = abrir(intencao_pos_login={"acao": "perguntar", "servico": "SEP07"})
    assert at.session_state["chat_servico"] == "SEP07"
    assert [t.value for t in at.title] == ["Assistente SEPLAG · Licenças"]
    assert not at.main.pills
    assert "intencao_pos_login" not in at.session_state  # usada uma vez
    perguntar(at, PERGUNTA_FORA)
    assert conversas_mock(at)[-1]["tags"] == ["SEP07"]


def test_intencao_de_pedido_formal_nao_e_do_assistente():
    at = abrir(intencao_pos_login={"acao": "pedido_formal", "servico": "SEP07"})
    assert [t.value for t in at.title] == ["Assistente SEPLAG"]
    assert "chat_servico" not in at.session_state
    assert at.session_state["intencao_pos_login"]["acao"] == "pedido_formal"


# ------------------------------------------------------------------ S09 resposta
def test_envio_e_resposta_com_citacao_clicavel_e_trecho():
    at = perguntar(abrir(), PERGUNTA_POSSE)
    valores = textos(at)
    assert "**Você disse:**" in valores and escapar_markdown(PERGUNTA_POSSE) in valores
    assert "**Assistente respondeu:**" in valores
    assert any(v.startswith("Esta é uma resposta FICTÍCIA") for v in valores)
    assert "**Fontes**" in valores
    fonte = next(v for v in valores if v.startswith("\\[1\\] "))
    assert fonte == (
        "\\[1\\] [Documento fictício de exemplo sobre posse (abre em outra aba)]"
        "(https://example.org/acervo-ficticio/posse) · página 2 · acesso em 12/12/2026"
    )
    assert trechos(at) == ["Ver trecho da fonte 1"]
    assert any("Trecho FICTÍCIO" in t.value for t in at.main.text)
    assert "Abrir solicitação formal" not in rotulos(at)  # teve evidência e não oferece
    conversa_id = at.query_params["conversa"]
    assert conversa_id == conversas_mock(at)[-1]["id"]
    assert escapar_markdown(PERGUNTA_POSSE) in lista(at)  # título da 1ª pergunta
    assert any(c.value == f"Conversa: {escapar_markdown(PERGUNTA_POSSE)}" for c in at.main.caption)


def test_norma_revogada_aparece_com_o_aviso():
    at = perguntar(abrir(), "Como pedir licença para capacitação?")
    assert any("Norma revogada — contexto histórico" in m.value for m in at.main.markdown)
    assert trechos(at) == ["Ver trecho da fonte 1", "Ver trecho da fonte 2"]


def test_resposta_completa_da_s20_mostra_tudo_de_uma_vez():
    prefs = PreferenciasAcessibilidade(resposta_completa=True)
    at = perguntar(abrir(preferencias_acessibilidade=prefs), PERGUNTA_POSSE)
    assert "**Fontes**" in textos(at)


def test_texto_malicioso_na_resposta_nunca_vira_link_imagem_ou_html(monkeypatch):
    malicioso = (
        "Veja [clique](javascript:alert(1)) e ![img](https://example.org/r.png) <img src=x onerror=alert(1)>"
    )

    def resposta(self, texto, tags):
        citacao = {
            "indice": 1,
            "documento_id": "MOCK-X",
            "titulo": "[falso](javascript:alert(2))",
            "url": "javascript:alert(3)",
            "trecho": "<script>alert(4)</script>",
            "data_acesso": "2026-12-12",
        }
        return {
            "texto": malicioso,
            "citacoes": [citacao],
            "teve_evidencia": True,
            "oferta_solicitacao": False,
            "servico_sugerido": None,
        }

    monkeypatch.setattr(ClienteMock, "_resposta_ficticia", resposta)
    for prefs in (PreferenciasAcessibilidade(), PreferenciasAcessibilidade(resposta_completa=True)):
        at = perguntar(abrir(preferencias_acessibilidade=prefs), "Pergunta de teste?")
        markdown = [m.value for m in at.main.markdown]
        assert escapar_markdown(malicioso) in markdown
        for valor in markdown:
            assert (
                "](javascript" not in valor
                and "![" not in valor
                and "<img" not in valor.replace("\\<img", "")
            )
        fonte = next(v for v in markdown if v.startswith("\\[1\\] "))
        assert "](" not in fonte  # URL javascript: nunca vira link
        assert "<script>alert(4)</script>" in [t.value for t in at.main.text]  # trecho em st.text


def test_falha_antes_da_resposta_mostra_indisponivel_com_codigo(monkeypatch):
    def falha(self, conversa_id, entrada):
        raise ErroApi(503, title="Indisponível", correlation_id=CORRELACAO)
        yield  # gerador, como o cliente real

    monkeypatch.setattr(ClienteMock, "mensagens_enviar", falha)
    at = perguntar(abrir(), PERGUNTA_POSSE)
    assert [e.value for e in at.main.error] == ["O assistente está indisponível agora."]
    assert any("Código para suporte: 0b8f3c2e." in c.value for c in at.main.caption)
    assert escapar_markdown(PERGUNTA_POSSE) in textos(at)  # a pergunta continua na tela
    assert at.button(key="chat_falha_tentar").label == "Tentar de novo"
    assert "Abrir solicitação formal" in rotulos(at)
    monkeypatch.undo()
    monkeypatch.setenv("MOCK", "1")
    monkeypatch.setattr(ClienteMock, "PAUSA_STREAMING_S", 0)
    at.button(key="chat_falha_tentar").click().run()
    assert not at.exception
    assert not at.main.error and "**Fontes**" in textos(at)


def test_resposta_interrompida_mantem_o_texto_parcial(monkeypatch):
    def interrompida(self, conversa_id, entrada):
        yield {"tipo": "inicio", "mensagem_id": "7b1d1f3e-2c4a-4f6e-9a1b-1c2d3e4f5a6b"}
        yield {"tipo": "delta", "texto": "Começo da resposta "}
        yield {
            "tipo": "erro",
            "problema": {"type": "about:blank", "title": "x", "status": 502, "correlation_id": CORRELACAO},
        }

    monkeypatch.setattr(ClienteMock, "mensagens_enviar", interrompida)
    at = perguntar(abrir(), PERGUNTA_POSSE)
    assert [e.value for e in at.main.error] == ["A resposta foi interrompida."]
    assert "Começo da resposta" in textos(at)
    assert any("Código para suporte: 0b8f3c2e." in c.value for c in at.main.caption)


def test_conversa_inexistente_na_url():
    at = abrir()
    at.query_params["conversa"] = "00000000-0000-4000-8000-000000000000"
    at.run()
    assert not at.exception
    assert "Conversa não encontrada." in [e.value for e in at.main.error]
    assert "conversa" not in at.query_params
    at.query_params["conversa"] = "../../nao-e-uuid"
    at.run()
    assert not at.exception and "conversa" not in at.query_params


# ------------------------------------------------------------------ S11 sem evidência
def test_nao_encontrei_com_etiqueta_e_oferta_de_solicitacao():
    at = perguntar(abrir(), PERGUNTA_SEM_FONTE)
    markdown = [m.value for m in at.main.markdown]
    assert any(v.startswith(escapar_markdown(NAO_ENCONTREI)) for v in markdown)
    etiqueta = next(i for i, v in enumerate(markdown) if "Sem fonte encontrada" in v)
    assert "**Fontes**" not in markdown and not trechos(at)
    assert markdown.index("Esta resposta ajudou?") > etiqueta
    acoes = [
        b.label
        for b in at.main.button
        if b.key in ("chat_abrir_solicitacao", "chat_ajudou", "chat_nao_ajudou")
    ]
    assert acoes == ["Abrir solicitação formal", "Sim, ajudou", "Não ajudou"]  # S11: a oferta vem primeiro
    assert at.button(key="chat_abrir_solicitacao").proto.type == "primary"


# ------------------------------------------------------------------ atalho para a S13
def test_abrir_solicitacao_formal_leva_a_s13_preenchida(monkeypatch):
    enviados: list[dict] = []
    original = ClienteMock.solicitacoes_criar

    def criar(self, entrada, chave):
        enviados.append(dict(entrada))
        return original(self, entrada, chave)

    monkeypatch.setattr(ClienteMock, "solicitacoes_criar", criar)
    at = abrir(intencao_pos_login={"acao": "perguntar", "servico": "SEP07"})
    perguntar(at, PERGUNTA_SEM_FONTE)
    conversa_id = at.query_params["conversa"]
    at.button(key="chat_abrir_solicitacao").click().run()
    assert not at.exception
    assert [t.value for t in at.title] == ["Nova solicitação"]
    assert "Trouxemos o assunto e sua última pergunta da conversa. Confira antes de enviar." in [
        i.value for i in at.main.info
    ]
    assert at.selectbox(key="nova_servico").value == "SEP07"
    assert at.text_area(key="nova_descricao").value == PERGUNTA_SEM_FONTE
    clicar(at, "Revisar pedido")
    clicar(at, "Enviar solicitação")
    assert [t.value for t in at.title] == ["Solicitação registrada"]
    assert enviados[-1]["conversa_id"] == conversa_id
    assert enviados[-1]["servico"] == "SEP07" and enviados[-1]["descricao"] == PERGUNTA_SEM_FONTE


def test_assunto_sem_pedido_formal_avisa_na_s13():
    at = abrir(intencao_pos_login={"acao": "perguntar", "servico": "SEP02"})  # Posse: sem pedido formal
    perguntar(at, PERGUNTA_SEM_FONTE)
    at.button(key="chat_abrir_solicitacao").click().run()
    assert not at.exception
    assert [t.value for t in at.title] == ["Nova solicitação"]
    assert "Este assunto não tem pedido formal por aqui." in [w.value for w in at.main.warning]
    assert at.text_area(key="nova_descricao").value == PERGUNTA_SEM_FONTE


# ------------------------------------------------------------------ RF26 avaliação
def test_avaliacao_positiva_e_negativa_com_motivo():
    at = perguntar(abrir(), PERGUNTA_POSSE)
    at.button(key="chat_ajudou").click().run()
    assert not at.exception
    assert "Obrigado pela avaliação." in [s.value for s in at.main.success]
    mensagens = at.session_state["mock_estado"]["mensagens"][at.query_params["conversa"]]
    assert mensagens[-1]["feedback"] == {"avaliacao": "positivo"}
    assert "Sua avaliação: ajudou." in textos(at)

    at.button(key="chat_nao_ajudou").click().run()
    assert at.selectbox(key="chat_motivo").label == "O que faltou?"
    assert at.selectbox(key="chat_motivo").options == [
        "Incorreta",
        "Incompleta",
        "Sem fonte",
        "Difícil de entender",
        "Fora do tema",
        "Outro",
    ]
    at.selectbox(key="chat_motivo").set_value("sem_fonte")
    at.text_area(key="chat_comentario").set_value("Comentário fictício de teste.")
    at.button(key="chat_enviar_avaliacao").click().run()
    assert not at.exception
    guardada = at.session_state["mock_estado"]["mensagens"][at.query_params["conversa"]][-1]["feedback"]
    assert guardada == {
        "avaliacao": "negativo",
        "motivo": "sem_fonte",
        "comentario": "Comentário fictício de teste.",
    }
    assert "Sua avaliação: não ajudou." in textos(at)


# ------------------------------------------------------------------ S08/S12 gerenciar conversa
def test_nova_conversa_fecha_a_aberta():
    at = perguntar(abrir(intencao_pos_login={"acao": "perguntar", "servico": "SEP07"}), PERGUNTA_POSSE)
    at.button(key="chat_nova").click().run()
    assert not at.exception
    assert "conversa" not in at.query_params
    assert [h.value for h in at.main.header] == ["Conversas", "Como posso ajudar?"]
    assert [t.value for t in at.title] == ["Assistente SEPLAG"]  # o serviço não passa para a nova
    assert "chat_servico" not in at.session_state
    assert "**Você disse:**" not in textos(at)


def test_abrir_conversa_do_historico_mostra_as_mensagens_e_os_assuntos():
    at = abrir()
    at.main.button(key=f"chat_abrir_{SEMENTE}").click().run()
    assert not at.exception
    assert at.query_params["conversa"] == SEMENTE
    assert [t.value for t in at.title] == ["Assistente SEPLAG · Posse"]  # serviço da conversa (tags)
    assert escapar_markdown("Exemplo fictício: quais documentos levo para a posse?") in textos(at)
    # Ações só na última resposta: uma avaliação, uma "Copiar", trecho da última.
    assert rotulos(at).count("Sim, ajudou") == 1


def test_renomear_fixar_e_arquivar():
    at = abrir()
    at.main.button(key=f"chat_abrir_{SEMENTE}").click().run()
    at.text_input(key=f"chat_nome_{SEMENTE}").set_value("Meu nome fictício").run()
    at.button(key="chat_salvar_nome").click().run()
    assert not at.exception
    assert "Conversa renomeada." in [s.value for s in at.main.success]
    assert "Meu nome fictício" in lista(at)

    at.button(key="chat_fixar").click().run()
    assert "Conversa fixada no topo." in [s.value for s in at.main.success]
    assert at.button(key="chat_fixar").label == "Desafixar"
    assert "**Fixadas**" in [m.value for m in at.main.markdown]

    at.button(key="chat_arquivar").click().run()
    assert not at.exception
    assert "Conversa arquivada. Ela está em 'Conversas arquivadas'." in [s.value for s in at.main.success]
    assert "conversa" not in at.query_params  # volta para a conversa nova
    assert "Desarquivar Meu nome fictício" in [b.label for b in at.main.button]
    at.main.button(key=f"chat_desarquivar_{SEMENTE}").click().run()
    assert "Conversa desarquivada." in [s.value for s in at.main.success]
    assert "Meu nome fictício" in lista(at)


def test_excluir_pede_confirmacao_com_cancelar_antes():
    at = abrir()
    at.main.button(key=f"chat_abrir_{SEMENTE}").click().run()
    at.button(key="chat_excluir_abrir").click().run()
    assert not at.exception
    dialogo = rotulos(at)
    assert dialogo.index("Cancelar") < dialogo.index("Excluir conversa")  # D8: cancelar vem antes
    assert any("e todas as mensagens serão apagadas. Não dá para desfazer." in m.value for m in at.markdown)
    clicar(at, "Cancelar")
    assert SEMENTE in [c["id"] for c in conversas_mock(at)]
    at.button(key="chat_excluir_abrir").click().run()
    clicar(at, "Excluir conversa")
    assert "Conversa excluída." in [s.value for s in at.main.success]
    assert SEMENTE not in [c["id"] for c in conversas_mock(at)]
    assert "conversa" not in at.query_params


def test_falha_ao_renomear_mantem_o_estado(monkeypatch):
    at = abrir()
    at.main.button(key=f"chat_abrir_{SEMENTE}").click().run()

    def falha(self, conversa_id, mudancas):
        raise ErroApi(503, title="Indisponível", correlation_id=CORRELACAO)

    monkeypatch.setattr(ClienteMock, "conversas_atualizar", falha)
    at.text_input(key=f"chat_nome_{SEMENTE}").set_value("Outro nome").run()
    at.button(key="chat_salvar_nome").click().run()
    assert not at.exception
    assert "Não conseguimos concluir. Tente de novo." in [e.value for e in at.main.error]
    assert conversas_mock(at)[0]["titulo"] == "Exemplo fictício: dúvida sobre posse"


# ------------------------------------------------------------------ acessibilidade e sessão
def test_nomes_acessiveis_unicos_depois_de_varias_respostas():
    at = abrir()
    perguntar(at, PERGUNTA_POSSE)
    perguntar(at, "Como pedir licença para capacitação?")
    perguntar(at, PERGUNTA_SEM_FONTE)
    at.button(key="chat_nao_ajudou").click().run()
    repetidos = [r for r, n in Counter(rotulos(at)).items() if n > 1]
    assert not repetidos, repetidos
    expansores = [e.label for e in at.expander]
    assert len(expansores) == len(set(expansores))
    falas = [m.value for m in at.main.markdown if m.value in ("**Você disse:**", "**Assistente respondeu:**")]
    assert falas == ["**Você disse:**", "**Assistente respondeu:**"] * 3  # AC-23, ordem cronológica


def test_titulos_repetidos_no_historico_ganham_numero():
    at = abrir()
    for _ in range(2):
        conversa = ClienteMock(at.session_state["sessao_tokens"], estado=at.session_state["mock_estado"])
        conversa.conversas_criar(titulo="Mesmo título")
    at.session_state["chat_lista"] = {}
    at.run()
    titulos = lista(at)
    assert "Mesmo título" in titulos and "Mesmo título (2)" in titulos


def test_sair_apaga_as_conversas_da_sessao():
    at = perguntar(abrir(), PERGUNTA_POSSE)
    assert any(str(c).startswith("chat_") for c in at.session_state)
    at.button(key="botao_sair").click().run()
    assert not at.exception
    assert not [c for c in at.session_state if str(c).startswith("chat_")]


def test_conversa_aberta_mostra_o_titulo_escapado():
    at = abrir()
    at.main.button(key=f"chat_abrir_{SEMENTE}").click().run()
    assert "Conversa: Exemplo fictício\\: dúvida sobre posse" in [c.value for c in at.main.caption]


def test_estilos_do_chat_ficam_no_portal_css():
    css = (Path(INICIO).parent / "estilo" / "portal.css").read_text(encoding="utf-8")
    for seletor in (
        ".st-key-sx_painel_assistente h1",
        ".st-key-sx_chat {",
        ".st-key-sx_chat_vazio",
        '[class*="st-key-sx_msg_assistente_"] [data-testid="stChatMessage"]',
        '[class*="st-key-sx_msg_usuario_"] [data-testid="stChatMessage"]',
        ".st-key-sx_assistente",
        ".st-key-sx_painel_conversas",
        ".st-key-sx_conversa_atual",
        ".st-key-sx_grade_perguntas",
    ):
        assert seletor in css, seletor
    for antigo in (".st-key-sx_historico", ".st-key-sx_chat_acoes"):  # menu lateral e pílulas saíram
        assert antigo not in css, antigo
    assert "flex-direction: column-reverse" in css  # celular: conversas abaixo do chat
    assert "max-width: 90%" in css and "background: var(--sx-fundo-info)" in css  # protótipo: .bubble


# ------------------------------------------------------------------ revisão: nada vaza entre contas e telas
NOVA = "paginas/cidadao_nova_solicitacao.py"


def atalho_para_s13(at: AppTest) -> str:
    perguntar(at, PERGUNTA_SEM_FONTE)
    conversa_id = at.query_params["conversa"]
    at.button(key="chat_abrir_solicitacao").click().run()
    assert not at.exception and [t.value for t in at.title] == ["Nova solicitação"]
    return conversa_id


def test_sair_e_entrar_limpa_a_s13_vinda_do_chat(monkeypatch):
    enviados: list[dict] = []
    original = ClienteMock.solicitacoes_criar

    def criar(self, entrada, chave):
        enviados.append(dict(entrada))
        return original(self, entrada, chave)

    monkeypatch.setattr(ClienteMock, "solicitacoes_criar", criar)
    at = abrir(intencao_pos_login={"acao": "perguntar", "servico": "SEP07"})
    atalho_para_s13(at)
    at.button(key="botao_sair").click().run()
    assert not at.exception
    for chave in (
        "nova_conversa_id",
        "nova_servico_chat",
        "rascunho_nova_descricao",
        "rascunho_nova_servico",
    ):
        assert chave not in at.session_state, chave
    tokens = ClienteMock.entrar_como("solicitante")
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = ClienteMock(tokens).auth_eu()
    at.switch_page(NOVA).run()
    assert not at.exception
    assert at.text_area(key="nova_descricao").value in ("", None)
    assert "Trouxemos o assunto e sua última pergunta da conversa. Confira antes de enviar." not in [
        i.value for i in at.main.info
    ]
    at.text_area(key="nova_descricao").set_value("Pedido fictício de outra pessoa, bem descrito.").run()
    at.button(key="nova_revisar").click().run()
    at.button(key="nova_enviar").click().run()
    assert enviados and "conversa_id" not in enviados[-1]


def test_s13_aberta_pelo_menu_nao_leva_a_conversa(monkeypatch):
    enviados: list[dict] = []
    original = ClienteMock.solicitacoes_criar

    def criar(self, entrada, chave):
        enviados.append(dict(entrada))
        return original(self, entrada, chave)

    monkeypatch.setattr(ClienteMock, "solicitacoes_criar", criar)
    at = abrir(intencao_pos_login={"acao": "perguntar", "servico": "SEP07"})
    atalho_para_s13(at)
    at.switch_page(ASSISTENTE).run()
    at.switch_page(NOVA).run()  # como pelo menu, sem o atalho
    assert not at.exception
    assert "Trouxemos o assunto e sua última pergunta da conversa. Confira antes de enviar." not in [
        i.value for i in at.main.info
    ]
    assert "nova_conversa_id" not in at.session_state
    at.button(key="nova_revisar").click().run()  # o texto digitado continua como rascunho (AC-17)
    at.button(key="nova_enviar").click().run()
    assert not at.exception
    assert enviados and "conversa_id" not in enviados[-1]


def test_atalho_vale_nas_execucoes_seguintes_da_s13():
    at = abrir(intencao_pos_login={"acao": "perguntar", "servico": "SEP07"})
    conversa_id = atalho_para_s13(at)
    at.text_area(key="nova_descricao").set_value(PERGUNTA_SEM_FONTE + " (editada)").run()
    assert at.session_state["nova_conversa_id"] == conversa_id
    assert "Trouxemos o assunto e sua última pergunta da conversa. Confira antes de enviar." in [
        i.value for i in at.main.info
    ]


def test_assunto_sem_pedido_formal_deixa_o_servico_sem_escolha():
    at = abrir(intencao_pos_login={"acao": "perguntar", "servico": "SEP02"})
    atalho_para_s13(at)
    assert at.selectbox(key="nova_servico").value is None
    at.button(key="nova_revisar").click().run()
    assert not at.exception
    assert any("Escolha um serviço." in c.value for c in at.main.caption)
    at.selectbox(key="nova_servico").set_value("SEP07").run()
    at.button(key="nova_revisar").click().run()
    assert not at.exception and "Enviar solicitação" in rotulos(at)


def test_avaliacao_enviada_nao_deixa_o_comentario_na_sessao():
    at = perguntar(abrir(), PERGUNTA_POSSE)
    at.button(key="chat_nao_ajudou").click().run()
    at.text_area(key="chat_comentario").set_value("Comentário fictício.")
    at.button(key="chat_enviar_avaliacao").click().run()
    assert not at.exception
    assert "chat_comentario" not in at.session_state and "chat_motivo" not in at.session_state


def test_entrar_limpa_a_s13_deixada_por_outra_conta(monkeypatch):
    """`iniciar()` (aqui pela entrada automática do MOCK) apaga a S13 de quem usou a aba antes."""
    monkeypatch.setenv("MOCK_ENTRAR_COMO", "cidadao")
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    at.session_state["nova_conversa_id"] = SEMENTE
    at.session_state["nova_servico_chat"] = "SEP07"
    at.session_state["rascunho_nova_descricao"] = "Pergunta de outra pessoa (fictícia)."
    at.session_state["chat_conversa"] = {"id": SEMENTE}
    at.run()
    assert not at.exception
    for chave in ("nova_conversa_id", "nova_servico_chat", "rascunho_nova_descricao", "chat_conversa"):
        assert chave not in at.session_state, chave


def test_conversas_e_exemplos_tem_aparencias_diferentes():
    """Pedido do Squad Experiência: a lista de conversas não pode parecer os cartões de exemplo."""
    at = abrir()
    icones_exemplo = {b.proto.icon for b in at.main.button if (b.key or "").startswith("chat_exemplo_")}
    icones_conversa = {b.proto.icon for b in at.main.button if (b.key or "").startswith("chat_abrir_")}
    assert icones_exemplo == {":material/lightbulb:"}
    assert icones_conversa <= {":material/history:", ":material/push_pin:"}
    css = (Path(__file__).parents[3] / "web" / "estilo" / "portal.css").read_text(encoding="utf-8")
    assert ".st-key-sx_lista_conversas" in css  # lista compacta, sem caixa
    assert '.st-key-sx_grade_perguntas [class*="st-key-sx_tile_"]' in css  # cartões em fundo_info
