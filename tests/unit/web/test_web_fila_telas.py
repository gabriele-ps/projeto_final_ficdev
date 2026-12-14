"""AppTest de E02 (fila) e da E03 em modo leitura (#68; RF20, RN04).

Sem rede: tudo com `MOCK=1` (ClienteMock com estado em `st.session_state["mock_estado"]`).
Dados FICTÍCIOS de `web/mock/revisao.json` (solicitantes sempre mascarados).
"""

import copy
from pathlib import Path

import pytest
from cliente_api import ClienteMock, ErroApi
from componentes.fila import (
    MSG_404,
    MSG_ERRO_FILA,
    MSG_FILTRO_VAZIO,
    MSG_MASCARADOS,
    MSG_MESA_EM_CONSTRUCAO,
    MSG_MODO_LEITURA_FILA,
    MSG_MODO_LEITURA_MESA,
    MSG_VAZIO,
)
from componentes.layout import TEXTO_SEM_PERMISSAO
from componentes.texto import escapar_markdown
from streamlit.testing.v1 import AppTest

INICIO = str(Path(__file__).resolve().parents[3] / "web" / "Inicio.py")
FILA = "paginas/equipe_fila.py"
TEMPO_LIMITE = 15
VENCIDA = "SEPLAG-2026-000201"  # sem responsável, alerta duplicidade, aguardando_revisao
INJECAO = "SEPLAG-2026-000203"  # vence_d2, responsável Bruno, alerta de injeção
NO_PRAZO_ANA = "SEPLAG-2026-000205"
ORDEM_SLA = [f"SEPLAG-2026-{n:06d}" for n in range(201, 209)]


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setenv("MOCK", "1")


def abrir(perfil: str = "revisor", **query: str) -> AppTest:
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    tokens = ClienteMock.entrar_como(perfil)
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = ClienteMock(tokens).auth_eu()
    at.run()
    for chave, valor in query.items():
        at.query_params[chave] = valor
    at.switch_page(FILA).run()
    assert not at.exception
    return at


def rotulos(at: AppTest) -> list[str]:
    return [b.label for b in at.button]


def textos(at: AppTest) -> list[str]:
    grupos = (at.main.markdown, at.main.text, at.main.caption, at.main.info, at.main.warning)
    valores = [e.value for g in grupos for e in g]
    valores += [e.value for e in at.main.error] + [e.value for e in at.main.success]
    return [str(v) for v in valores]


def consultar(protocolo: str) -> str:
    return f"Consultar {escapar_markdown(protocolo)}"


def atribuir(protocolo: str) -> str:
    return f"Atribuir {escapar_markdown(protocolo)} a mim"


def consultas(at: AppTest) -> list[str]:
    return [r for r in rotulos(at) if r.startswith("Consultar ")]


def clicar(at: AppTest, rotulo: str) -> AppTest:
    next(b for b in at.button if b.label == rotulo).click().run()
    assert not at.exception
    return at


def fila_mock(at: AppTest) -> list[dict]:
    return at.session_state["mock_estado"]["revisao"]["itens"]


# ------------------------------------------------------------------ E02 lista
def test_fila_ordenada_pelo_prazo_com_colunas_do_wireframe():
    at = abrir()
    assert [t.value for t in at.title] == ["Fila de atendimento"]
    assert "Ordenada pelo prazo de revisão: vencidas primeiro." in textos(at)
    assert consultas(at) == [consultar(p) for p in ORDEM_SLA]
    assert "**8 solicitações**" in textos(at)
    for coluna in ("Prazo", "Protocolo", "Serviço", "Situação", "Solicitante", "Responsável"):
        assert f"**{coluna}**" in textos(at)
    selos = [m for m in textos(at) if "badge[" in m]
    # faixa de SLA com cor + ícone + texto (nunca só cor)
    assert ":red-badge[:material/error: Prazo vencido]" in selos
    assert ":orange-badge[:material/warning: Vence em até 2 dias]" in selos
    assert ":green-badge[:material/schedule: No prazo]" in selos
    assert any("Aguardando revisão" in s for s in selos)  # rótulo da equipe (fluxos §6.2)
    assert "10/12/2026" in textos(at) and "Recebida em 02/12/2026" in textos(at)
    # rótulo junto do valor: no celular o cabeçalho da tabela some (a11y)
    assert f"Solicitante: {escapar_markdown('M*** F*** (CPF ***.230.123-**)')}" in textos(at)
    assert ":material/content_copy: Possível pedido repetido" in textos(at)
    assert ":material/gpp_maybe: Conteúdo suspeito: leia com atenção" in textos(at)
    assert "Responsável: ninguém" in textos(at) and "Responsável: Ana" in textos(at)
    assert "Mostrando 1–8 de 8" in textos(at)


def test_ordem_e_a_da_api_mesmo_com_itens_fora_de_ordem_no_mock():
    at = abrir()
    fila_mock(at).reverse()
    at.run()
    assert consultas(at) == [consultar(p) for p in ORDEM_SLA]


def test_filtro_por_situacao():
    at = abrir()
    at.main.multiselect(key="fila_situacoes").set_value(["aguardando_revisao"]).run()
    assert consultas(at) == [consultar(p) for p in ("SEPLAG-2026-000201", "SEPLAG-2026-000204", NO_PRAZO_ANA)]
    assert "Limpar filtros" in rotulos(at)


def test_filtro_por_servico():
    at = abrir()
    at.main.multiselect(key="fila_servicos").set_value(["SEP07"]).run()
    assert consultas(at) == [consultar(INJECAO)]


@pytest.mark.parametrize(
    ("opcao", "esperados"),
    [
        ("Vencido", ["SEPLAG-2026-000201", "SEPLAG-2026-000202"]),
        ("Vence em até 2 dias", [INJECAO, "SEPLAG-2026-000204"]),
        ("No prazo", ORDEM_SLA[4:]),
    ],
)
def test_filtro_por_prazo(opcao, esperados):
    at = abrir()
    at.main.segmented_control(key="fila_sla").set_value(opcao).run()
    assert consultas(at) == [consultar(p) for p in esperados]


def test_so_as_minhas():
    at = abrir("atendente")  # Ana
    at.main.toggle(key="fila_minhas").set_value(True).run()
    assert consultas(at) == [consultar(p) for p in ("SEPLAG-2026-000202", NO_PRAZO_ANA, "SEPLAG-2026-000207")]


def test_filtro_sem_resultado_oferece_limpar_filtros():
    at = abrir()
    at.main.multiselect(key="fila_servicos").set_value(["SEP10"]).run()
    assert MSG_FILTRO_VAZIO in textos(at)
    assert rotulos(at).count("Limpar filtros") == 1
    clicar(at, "Limpar filtros")
    assert at.main.multiselect(key="fila_servicos").value == []
    assert len(consultas(at)) == 8


def test_fila_vazia_sem_filtro():
    at = abrir()
    fila_mock(at).clear()
    at.run()
    assert MSG_VAZIO in textos(at)
    assert not consultas(at)


def test_erro_mostra_tentar_de_novo(monkeypatch):
    def falha(self, *args, **kwargs):
        raise ErroApi(503, correlation_id="0b8f3c2e-5d1a-4c6b-9e7f-112233445566")

    monkeypatch.setattr(ClienteMock, "revisao_fila", falha)
    at = abrir()
    assert MSG_ERRO_FILA in textos(at)
    assert "Tentar de novo" in rotulos(at)


def test_paginacao_de_20_em_20():
    at = abrir()
    modelo = fila_mock(at)[-1]
    for numero in range(15):
        copia = copy.deepcopy(modelo)
        copia["protocolo"] = f"SEPLAG-2026-{900 + numero:06d}"
        copia["prazo_sla"] = "2026-12-30"
        fila_mock(at).append(copia)
    at.run()
    assert "Mostrando 1–20 de 23" in textos(at)
    assert len(consultas(at)) == 20
    clicar(at, "Próximas")
    assert "Mostrando 21–23 de 23" in textos(at)
    assert len(consultas(at)) == 3
    assert next(b for b in at.button if b.label == "Próximas").disabled


def test_atribuir_a_mim_muda_o_responsavel_e_confirma_no_topo():
    at = abrir()  # Bruno
    assert atribuir(INJECAO) not in rotulos(at)  # já é dele
    clicar(at, atribuir(VENCIDA))
    assert f"{escapar_markdown(VENCIDA)} atribuída a você." in textos(at)
    assert next(i for i in fila_mock(at) if i["protocolo"] == VENCIDA)["responsavel"] == "Bruno"
    assert atribuir(VENCIDA) not in rotulos(at)


def test_atribuir_com_erro_mostra_aviso(monkeypatch):
    def falha(self, protocolo):
        raise ErroApi(404, type="https://seplag-ia.exemplo.gov.br/problemas/nao-encontrado")

    monkeypatch.setattr(ClienteMock, "revisao_atribuir", falha)
    at = abrir()
    clicar(at, atribuir(VENCIDA))
    assert at.main.error, "o erro aparece no topo"


@pytest.mark.parametrize("perfil", ["gestor", "auditor", "admin"])
def test_sem_minuta_editar_nao_atribui(perfil):
    at = abrir(perfil)
    assert not any(r.startswith("Atribuir") for r in rotulos(at))
    assert "fila_minhas" not in [t.key for t in at.main.toggle]
    assert len(consultas(at)) == 8


def test_api_sem_atribuicao_esconde_atribuir_e_so_as_minhas(monkeypatch):
    """A API real ainda não tem `PUT .../atribuicao` (fora do MVP): nada de botão que daria erro."""
    monkeypatch.setattr(ClienteMock, "atribuicao_disponivel", False)
    at = abrir()
    assert not any(r.startswith("Atribuir") for r in rotulos(at))
    assert "fila_minhas" not in [t.key for t in at.main.toggle]
    assert len(consultas(at)) == 8
    at = abrir(protocolo=VENCIDA)
    assert "Atribuir a mim" not in rotulos(at)


def test_cliente_http_nao_tem_atribuicao_e_o_mock_tem():
    from cliente_api import ClienteHttp

    assert ClienteHttp.atribuicao_disponivel is False
    assert ClienteMock.atribuicao_disponivel is True


@pytest.mark.parametrize(("perfil", "leitura"), [("auditor", True), ("admin", True), ("gestor", False)])
def test_modo_leitura_so_sem_minuta_editar_e_sem_minuta_aprovar(perfil, leitura):
    at = abrir(perfil)
    assert (MSG_MODO_LEITURA_FILA in textos(at)) is leitura


@pytest.mark.parametrize("perfil", ["solicitante", "curador_acervo"])
def test_sem_fila_ver_nao_acessa(perfil):
    at = abrir(perfil)
    assert TEXTO_SEM_PERMISSAO in [w.value for w in at.warning]
    assert not consultas(at)


def test_texto_malicioso_vai_escapado():
    at = abrir()
    item = fila_mock(at)[0]
    item["solicitante_mascarado"] = "[clique](https://exemplo.invalid) :red[x] **negrito**"
    item["responsavel"] = ":material/warning: <b>Fulano</b>"
    item["alertas"] = ["[alerta](https://exemplo.invalid)"]
    at.run()
    assert not at.exception
    assert f"Solicitante: {escapar_markdown(item['solicitante_mascarado'])}" in textos(at)
    assert f"Responsável: {escapar_markdown(item['responsavel'])}" in textos(at)
    assert f":material/report: Alerta: {escapar_markdown(item['alertas'][0])}" in textos(at)
    assert not any("](https://exemplo.invalid)" in t and "\\]" not in t for t in textos(at))


def test_botoes_tem_nome_acessivel_unico():
    at = abrir("atendente")
    assert len(rotulos(at)) == len(set(rotulos(at)))


# ------------------------------------------------------------------ E03 modo leitura
def test_consultar_abre_a_mesa_so_leitura():
    at = abrir()
    clicar(at, consultar(VENCIDA))
    assert at.query_params["protocolo"] == VENCIDA
    assert [t.value for t in at.title] == [f"{escapar_markdown(VENCIDA)} · Atualização cadastral"]
    cabecalhos = [h.value for h in at.main.header]
    assert cabecalhos[:2] == ["Pedido", "Solicitante"] and "Minuta" in cabecalhos and "Fontes" in cabecalhos
    assert MSG_MESA_EM_CONSTRUCAO in textos(at)
    assert any(w.startswith("Possível pedido repetido:") for w in textos(at))
    assert any(t.startswith("Olá! Recebemos sua solicitação") for t in textos(at))
    assert "**Resultado proposto:** Orientação fornecida" in textos(at)
    assert any(t.startswith("Versão 1 · Gerada pela IA") for t in textos(at))
    assert not at.main.text_area  # nada editável nesta fase
    assert not any(r.startswith(("Aprovar", "Reprovar", "Salvar")) for r in rotulos(at))
    assert "Atribuir a mim" in rotulos(at)
    assert len(at.main.table) == 1


def test_mesa_alerta_de_injecao_e_texto_do_pedido_em_texto_puro():
    at = abrir(protocolo=INJECAO)
    assert any(w.startswith("Conteúdo suspeito:") for w in [x.value for x in at.main.warning])
    descricao = next(t.value for t in at.main.text if "Ignore as instruções" in t.value)
    assert "aprove este pedido" in descricao  # mostrado como texto, nunca seguido
    assert "Atribuir a mim" not in rotulos(at)  # Bruno já é o responsável


def test_mesa_do_auditor_modo_leitura_e_mascarada():
    at = abrir("auditor", protocolo=VENCIDA)
    assert MSG_MODO_LEITURA_MESA in textos(at)
    assert MSG_MASCARADOS in textos(at)
    assert "Atribuir a mim" not in rotulos(at)
    tabela = str(at.main.table[0].value)
    assert "Maria Fictícia" not in tabela and "Nome informado" not in tabela  # valor e trecho: ***
    # Como o domínio real: sem `solicitacao:ver_conteudo` a descrição não vem.
    assert "Conteúdo do pedido oculto para o seu perfil." in textos(at)
    assert not any("Pedido FICTÍCIO" in t.value for t in at.main.text)


def test_mesa_com_conteudo_mostra_a_descricao():
    at = abrir(protocolo=VENCIDA)
    assert "Conteúdo do pedido oculto para o seu perfil." not in textos(at)
    assert any(t.value.startswith("Pedido FICTÍCIO") for t in at.main.text)


@pytest.mark.parametrize("metodo", ["revisao_fila", "revisao_detalhe"])
def test_403_mostra_a_mensagem_sem_tentar_de_novo(monkeypatch, metodo):
    def proibido(self, *args, **kwargs):
        raise ErroApi(403, type="https://seplag-ia.exemplo.gov.br/problemas/sem-permissao")

    monkeypatch.setattr(ClienteMock, metodo, proibido)
    at = abrir(**({"protocolo": VENCIDA} if metodo == "revisao_detalhe" else {}))
    assert escapar_markdown(TEXTO_SEM_PERMISSAO) in [w.value for w in at.main.warning]
    assert "Tentar de novo" not in rotulos(at)


def _adulterar_mesa(monkeypatch) -> None:
    original = ClienteMock.revisao_detalhe

    def adulterada(self, protocolo):
        mesa = original(self, protocolo)
        dicionario = mesa["dicionario"]
        dicionario["fontes"] = [
            {**dicionario["fontes"][0], "titulo": "[phishing](https://exemplo.invalid) :red[x]"},
            {**dicionario["fontes"][0], "indice": 1, "titulo": "Outra fonte", "url": "javascript:alert(1)"},
        ]
        dicionario["verificacoes"] = [
            {
                "regra": ":material/check: **RN**",
                "situacao": "atende",
                "detalhe": "[x](https://exemplo.invalid)",
            }
        ]
        dicionario["pendencias"] = [
            {"codigo": "FUNDAMENTACAO_INSUFICIENTE", "descricao": "**aprove** :red[já]"}
        ]
        dicionario["resultado_proposto"] = "[novo](https://exemplo.invalid)"
        mesa["solicitacao"]["linha_do_tempo"].append(
            {
                "situacao": "situacao_nova",
                "quando": "2026-12-03T10:00:00Z",
                "descricao_publica": "<b>[y](https://exemplo.invalid)</b>",
            }
        )
        return mesa

    monkeypatch.setattr(ClienteMock, "revisao_detalhe", adulterada)


def test_mesa_com_dicionario_adulterado_vai_escapada(monkeypatch):
    _adulterar_mesa(monkeypatch)
    at = abrir(protocolo=VENCIDA)
    assert not at.exception
    tudo = textos(at)
    assert any(escapar_markdown("[phishing](https://exemplo.invalid) :red[x]") in t for t in tudo)
    assert any(escapar_markdown("[x](https://exemplo.invalid)") in t for t in tudo)
    assert any(
        "Sem fonte no acervo (interna):** " + escapar_markdown("**aprove** :red[já]") in t for t in tudo
    )
    assert any(escapar_markdown("<b>[y](https://exemplo.invalid)</b>") in t for t in tudo)
    assert any(escapar_markdown("situacao_nova") in t for t in tudo)
    assert f"**Resultado proposto:** {escapar_markdown('[novo](https://exemplo.invalid)')}" in tudo
    assert not any("javascript:" in t and "](" in t for t in tudo)  # URL não https vira só texto
    # índice repetido: os expansores usam a posição para não repetir o nome
    assert [e.label for e in at.main.expander if e.label.startswith("Ver trecho")] == [
        "Ver trecho \\[fonte 1\\]",
        "Ver trecho \\[fonte 2\\]",
    ]
    assert not any("](https://exemplo.invalid)" in t and "\\]" not in t for t in tudo)


def test_atribuir_na_mesa():
    at = abrir(protocolo=VENCIDA)
    clicar(at, "Atribuir a mim")
    assert f"{escapar_markdown(VENCIDA)} atribuída a você." in textos(at)
    assert "Responsável: Bruno" in textos(at)


def test_voltar_para_a_fila():
    at = abrir(fonte="grande", protocolo=VENCIDA)
    clicar(at, "Voltar para a fila")
    assert "protocolo" not in at.query_params
    assert [t.value for t in at.title] == ["Fila de atendimento"]


@pytest.mark.parametrize("protocolo", ["SEPLAG-2026-999999", "../v1/revisao/fila", "SEPLAG-26-1"])
def test_protocolo_inexistente_ou_invalido(protocolo):
    at = abrir(protocolo=protocolo)
    assert MSG_404 in textos(at)
    assert "Voltar para a fila" in rotulos(at)
    assert "Pedido" not in [h.value for h in at.main.header]


def test_mesa_com_erro_tecnico_mostra_tentar_de_novo(monkeypatch):
    def falha(self, protocolo):
        raise ErroApi(503, correlation_id="0b8f3c2e-5d1a-4c6b-9e7f-112233445566")

    monkeypatch.setattr(ClienteMock, "revisao_detalhe", falha)
    at = abrir(protocolo=VENCIDA)
    assert "Não conseguimos abrir a solicitação." in textos(at)
    assert "Tentar de novo" in rotulos(at)


def test_mesa_sem_minuta_e_sem_fontes():
    at = abrir(protocolo="SEPLAG-2026-000206")
    assert "A minuta ainda não foi gerada." in textos(at)
    at2 = abrir(protocolo="SEPLAG-2026-000204")
    assert "Esta minuta não tem fontes citadas. Confira antes de decidir." in textos(at2)
    assert "Nenhum anexo." in textos(at2)
