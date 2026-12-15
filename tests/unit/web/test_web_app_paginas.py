"""AppTest do esqueleto (#20): todas as páginas × 7 perfis + anônimo, menu, sem permissão e MOCK.

Sem rede: tudo roda com `MOCK=1` (ClienteMock), exceto o teste que confere que o login de teste some
sem o MOCK.
"""

from pathlib import Path

import pytest
from cliente_api import PERFIS, ClienteMock
from componentes.layout import ABAS_PORTAL, ROTULO_ACESSAR, TEXTO_PRECISA_ENTRAR, TEXTO_SEM_PERMISSAO
from componentes.navegacao import PAGINAS
from componentes.sessao import entrar_automatico_mock
from componentes.visual import TEXTO_AVISO_PROTOTIPO
from mapa_fluxos import PAGINA_INICIAL_D4, TELAS_PRONTAS, menu_esperado
from streamlit.testing.v1 import AppTest

INICIO = str(Path(__file__).resolve().parents[3] / "web" / "Inicio.py")
NAO_LIDAS = {"solicitante": 2}  # web/mock/notificacoes.json; quem tem fila:ver soma 1 da equipe
TEMPO_LIMITE = 10  # s por execução do AppTest
PAGINAS_DE_ENTRADA = {"Boas-vindas", "Entrar", "Criar conta", "Aceitar convite"}
TITULO_BOAS_VINDAS = TELAS_PRONTAS["paginas/publico_boas_vindas.py"]  # wireframes S01
# Telas já construídas (#65, #67): título do wireframe no lugar do nome da página e sem "Em construção".
TITULO_PRONTA = TELAS_PRONTAS


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setenv("MOCK", "1")


def abrir(perfil: str | None = None) -> AppTest:
    """App já executado uma vez; com `perfil`, a sessão é a que o login MOCK deixaria."""
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    if perfil is not None:
        tokens = ClienteMock.entrar_como(perfil)
        at.session_state["sessao_tokens"] = tokens
        at.session_state["sessao_usuario"] = ClienteMock(tokens).auth_eu()
    return at.run()


def css_da_pagina(at: AppTest) -> str:
    """O bloco <style> do design system (a página também tem o HTML da marca, #121)."""
    return next(h.value for h in at.html if h.value.startswith("<style>"))


def links_do_conteudo(at: AppTest) -> list[str]:
    """Links da área principal, sem os da moldura (cabeçalho e abas do portal, #124)."""
    moldura = {ROTULO_ACESSAR, *(rotulo for rotulo, _ in ABAS_PORTAL)}
    return [p.value for p in at.main.page_link if p.value not in moldura]


def abas(at: AppTest) -> list[str]:
    """Rótulos das abas do portal (sem login)."""
    rotulos = {rotulo for rotulo, _ in ABAS_PORTAL}
    return [p.value for p in at.main.page_link if p.value in rotulos]


def links_da_barra(at: AppTest) -> list[str]:
    return [p.value for p in at.sidebar.page_link]


def esperado_ao_abrir(perfil: str | None, titulo: str) -> str:
    """Estado esperado de cada página, derivado da tabela dos fluxos (não do código)."""
    if titulo == "Ajuda":
        return "permitido"
    if perfil is None:
        return "permitido" if titulo in PAGINAS_DE_ENTRADA else "precisa_entrar"
    if titulo in PAGINAS_DE_ENTRADA:
        return "ja_conectado"
    visiveis = {t for paginas in menu_esperado(perfil).values() for t in paginas}
    return "permitido" if titulo in visiveis else "sem_permissao"


# ------------------------------------------------------------------ todas as páginas
@pytest.mark.parametrize("perfil", [None, *PERFIS], ids=lambda p: p or "anonimo")
def test_todas_as_paginas_renderizam_para_cada_perfil(perfil):
    at = abrir(perfil)
    assert not at.exception
    for definicao in PAGINAS:
        at.switch_page(definicao.arquivo).run()
        contexto = f"{perfil or 'anonimo'} em {definicao.arquivo}"
        assert not at.exception, contexto
        estado = esperado_ao_abrir(perfil, definicao.titulo)
        pronta = estado == "permitido" and definicao.arquivo in TITULO_PRONTA
        titulo = TITULO_PRONTA[definicao.arquivo] if pronta else definicao.titulo
        assert [t.value for t in at.title] == [titulo], contexto
        assert at.main.caption[-1].value.endswith(TEXTO_AVISO_PROTOTIPO), contexto
        avisos = [w.value for w in at.warning]
        infos = [i.value for i in at.info]
        if pronta:
            assert not any(i.startswith("Em construção") for i in infos), contexto
        elif estado == "permitido":
            assert any(i.startswith("Em construção — issue #") for i in infos), contexto
            assert TEXTO_SEM_PERMISSAO not in avisos, contexto
        elif estado == "sem_permissao":
            assert avisos == [TEXTO_SEM_PERMISSAO], contexto
            assert links_do_conteudo(at) == ["Ir para a página inicial"], contexto
        elif estado == "precisa_entrar":
            assert avisos == [TEXTO_PRECISA_ENTRAR], contexto
            assert links_do_conteudo(at) == ["Entrar"], contexto
        else:
            assert infos == [definicao.mensagem_conectado], contexto


# ------------------------------------------------------------------ menu e barra lateral
@pytest.mark.parametrize("perfil", PERFIS)
def test_menu_da_barra_lateral_bate_com_fluxos(perfil):
    at = abrir(perfil)
    esperado = menu_esperado(perfil)
    nao_lidas = NAO_LIDAS.get(perfil, 3 if "Equipe SEPLAG" in esperado else 2)
    paginas_menu = [titulo for paginas in esperado.values() for titulo in paginas]
    # Protótipo (#124): sem sino à parte; Notificações fica no menu, com o número de não lidas.
    rotulos = [f"Notificações ({nao_lidas})" if t == "Notificações" else t for t in paginas_menu]
    assert links_da_barra(at) == [*rotulos, "Ajuda"]
    secoes = [m.value.strip("*") for m in at.sidebar.markdown if m.value.strip("*") in esperado]
    assert secoes == list(esperado)
    # Acessibilidade e Sair ficam no cabeçalho, em todas as telas.
    assert at.main.toggle(key="s20_contraste").label == "Alto contraste"  # painel S20 no cabeçalho
    assert at.main.button(key="botao_sair").label == "Sair da conta"
    assert any(c.value.startswith("Conectado como ") for c in at.sidebar.caption)


def test_nome_no_menu_vai_escapado():
    """O nome foi digitado no cadastro: não pode virar link nem negrito no menu."""
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    tokens = ClienteMock.entrar_como("solicitante")
    usuario = ClienteMock(tokens).auth_eu()
    usuario["nome_exibicao"] = "**Ana** [x](https://exemplo.invalid)"
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = usuario
    at.run()
    assert not at.exception
    legenda = next(c.value for c in at.sidebar.caption if c.value.startswith("Conectado como "))
    assert "\\*\\*Ana\\*\\*" in legenda and "\\[x\\]" in legenda


# Título da tela pronta (h1) quando ele não é o nome da página no menu.
TITULO_NA_TELA = {"Assistente virtual": TELAS_PRONTAS["paginas/cidadao_assistente.py"]}


@pytest.mark.parametrize("perfil", PERFIS)
def test_pagina_inicial_por_perfil_d4(perfil):
    at = abrir(perfil)
    inicial = PAGINA_INICIAL_D4[perfil]
    assert [t.value for t in at.title] == [TITULO_NA_TELA.get(inicial, inicial)]


def test_moldura_antes_do_login():
    at = abrir()
    assert len(at.sidebar) == 0  # sem menu lateral antes do login (#124)
    assert abas(at) == ["Início", "Ajuda"]
    assert ROTULO_ACESSAR in [p.value for p in at.main.page_link]
    assert not [b for b in at.button if b.key == "botao_sair"]  # sem Sair
    assert [t.value for t in at.title] == [TITULO_BOAS_VINDAS]
    cartoes = [b.label for b in at.main.button if b.key and b.key.startswith("bv_perguntar_")]
    assert "Concursos" in cartoes  # o cartão é o botão com o nome do serviço (#124)
    assert "Geral" not in cartoes  # GERAL não vira cartão
    assert not any("Concursos" in m.value for m in at.main.markdown)  # dado da API nunca em markdown


def test_sino_sem_numero_quando_a_contagem_falha(monkeypatch):
    from cliente_api import ErroApi

    def falha(self):
        raise ErroApi(503, title="Indisponível", correlation_id="0b8f3c2e-0000-4000-8000-000000000000")

    monkeypatch.setattr(ClienteMock, "contar_notificacoes_nao_lidas", falha)
    at = abrir("solicitante")
    assert not at.exception
    assert "Notificações" in links_da_barra(at)


def test_erro_no_catalogo_mostra_estado_de_erro_com_codigo(monkeypatch):
    from cliente_api import ErroApi

    def falha(self):
        raise ErroApi(0, title="Sem conexão", correlation_id="0b8f3c2e-5d1a-4c6b-9e7f-112233445566")

    monkeypatch.setattr(ClienteMock, "listar_servicos", falha)
    at = abrir()
    assert not at.exception
    assert at.error[0].value == "Não conseguimos carregar a lista de serviços."
    assert any("Código para suporte: 0b8f3c2e." in c.value for c in at.main.caption)
    assert at.button(key="servicos_tentar").label == "Tentar de novo"


# ------------------------------------------------------------------ login MOCK e sair
def test_entrada_automatica_mock_abre_o_perfil_uma_vez(monkeypatch):
    monkeypatch.setenv("MOCK_ENTRAR_COMO", "auditor")
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE).run()
    assert not at.exception
    assert at.session_state["sessao_usuario"]["papeis"] == ["auditor"]
    assert [t.value for t in at.title] == ["Fila de atendimento"]
    at.button(key="botao_sair").click().run()
    at.run()  # depois de sair, não entra de novo sozinho
    assert "sessao_usuario" not in at.session_state
    assert [t.value for t in at.title] == [TITULO_BOAS_VINDAS]


def test_entrada_automatica_ignora_perfil_desconhecido_e_sem_mock(monkeypatch):
    monkeypatch.setenv("MOCK_ENTRAR_COMO", "chefe")
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE).run()
    assert not at.exception
    assert "sessao_usuario" not in at.session_state
    assert entrar_automatico_mock({"MOCK_ENTRAR_COMO": "gestor"}) is False  # sem MOCK=1


def test_tela_entrar_sem_quadro_de_teste_mock():
    at = abrir()
    at.switch_page("paginas/publico_entrar.py").run()
    assert not at.exception
    assert not any("MODO DE TESTE" in w.value for w in at.warning)
    assert len(at.selectbox) == 0


def test_sair_limpa_a_sessao_e_volta_para_boas_vindas():
    at = abrir("solicitante")
    at.button(key="botao_sair").click().run()
    assert not at.exception
    assert "sessao_tokens" not in at.session_state
    assert "sessao_usuario" not in at.session_state
    assert [t.value for t in at.title] == [TITULO_BOAS_VINDAS]
    assert at.success[0].value == "Você saiu da sua conta."
    assert len(at.sidebar) == 0
    assert abas(at) == ["Início", "Ajuda"]


def test_login_mock_nao_aparece_sem_mock(monkeypatch):
    from cliente_api import ClienteHttp, ErroApi

    def sem_conexao(self, metodo, caminho, **_):
        raise ErroApi(0, title="Sem conexão (teste)", correlation_id="0b8f3c2e-0000-4000-8000-000000000000")

    monkeypatch.delenv("MOCK", raising=False)
    monkeypatch.setattr(ClienteHttp, "_enviar", sem_conexao)  # falha na hora, sem tocar a rede
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE).run()
    at.switch_page("paginas/publico_entrar.py").run()
    assert not at.exception
    assert [t.value for t in at.title] == ["Entrar"]
    assert len(at.selectbox) == 0
    assert not any("MOCK" in w.value for w in at.warning)
    assert not any("MOCK" in c.value for c in at.caption)


# ------------------------------------------------------------------ S20 acessibilidade
def test_s20_grava_preferencias_na_sessao_e_na_url():
    at = abrir()
    at.segmented_control(key="s20_tamanho").set_value("Grande").run()
    assert at.query_params["fonte"] == "grande"
    assert at.success[0].value == "Tamanho do texto: Grande."
    at.toggle(key="s20_contraste").set_value(True).run()
    at.toggle(key="s20_voz").set_value(True).run()
    at.toggle(key="s20_completa").set_value(True).run()
    assert dict(at.query_params) == {"fonte": "grande", "contraste": "1", "voz": "1", "completa": "1"}
    assert at.success[0].value == "As respostas vão aparecer completas, de uma vez."
    prefs = at.session_state["preferencias_acessibilidade"]
    assert (prefs.tamanho_texto, prefs.alto_contraste, prefs.leitura_automatica, prefs.resposta_completa) == (
        "grande",
        True,
        True,
        True,
    )
    css = css_da_pagina(at)
    assert "html{font-size:125%;}" in css
    assert "@media (prefers-contrast: more)" not in css  # contraste ligado de vez
    # Troca de página: a sessão mantém as escolhas
    at.switch_page("paginas/ajuda.py").run()
    assert at.query_params["fonte"] == "grande"
    assert at.segmented_control(key="s20_tamanho").value == "Grande"


def test_s20_rele_a_url_no_recarregamento():
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    at.query_params["fonte"] = "muito_grande"
    at.query_params["contraste"] = "1"
    at.query_params["voz"] = "1"
    at.run()
    assert not at.exception
    assert at.segmented_control(key="s20_tamanho").value == "Muito grande"
    assert at.toggle(key="s20_contraste").value is True
    assert at.toggle(key="s20_voz").value is True
    assert at.toggle(key="s20_completa").value is False
    assert "html{font-size:150%;}" in css_da_pagina(at)


def test_s20_url_invalida_vira_padrao():
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    at.query_params["fonte"] = "<script>"
    at.run()
    assert not at.exception
    assert at.segmented_control(key="s20_tamanho").value == "Normal"
    assert "fonte" not in at.query_params


def test_s20_textos_fixos_do_wireframe():
    at = abrir()
    legendas = [c.value for c in at.caption]
    assert "Tab avança · Shift+Tab volta · Enter envia a pergunta · Esc fecha janelas." in legendas
    assert "Esta página guarda suas escolhas só neste navegador até a conta salvar preferências." in legendas
    rotulos = [t.label for t in at.toggle]
    assert rotulos == [
        "Alto contraste",
        "Ouvir cada resposta automaticamente",
        "Esperar a resposta completa para exibir",
    ]


# ------------------------------------------------------------------ 3 visões (Cidadão, Analista, Gestor)
def test_nome_do_perfil_usa_as_tres_visoes_do_prototipo():
    from componentes.layout import nome_perfil

    assert nome_perfil(["solicitante"]) == "Cidadão"
    assert nome_perfil(["atendente"]) == "Analista"
    assert nome_perfil(["atendente", "revisor"]) == "Analista"
    assert nome_perfil(["gestor"]) == "Gestor"


@pytest.mark.parametrize(
    ("visao", "papel", "titulo"),
    [
        ("cidadao", "solicitante", "Assistente virtual"),
        ("analista", "revisor", "Fila de atendimento"),
        ("gestor", "gestor", "Fila de atendimento"),
    ],
)
def test_entrada_automatica_aceita_as_tres_visoes(monkeypatch, visao, papel, titulo):
    monkeypatch.setenv("MOCK_ENTRAR_COMO", visao)
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE).run()
    assert not at.exception
    assert at.session_state["sessao_usuario"]["papeis"] == [papel]
    assert [t.value for t in at.title] == [TITULO_NA_TELA.get(titulo, titulo)]
