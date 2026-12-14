"""AppTest de S13–S17 (#67): Minhas solicitações, nova solicitação, detalhe e complementação.

Sem rede: tudo com `MOCK=1` (ClienteMock com estado em `st.session_state["mock_estado"]`).
Dados FICTÍCIOS de `web/mock/solicitacoes.json`.
"""

import copy
import re
from pathlib import Path

import cliente_api
import pytest
from cliente_api import ClienteMock, ErroApi
from componentes.solicitacoes import MSG_COMPLEMENTACAO_VAZIA, MSG_DESCRICAO_CURTA
from componentes.texto import escapar_markdown
from streamlit.testing.v1 import AppTest

INICIO = str(Path(__file__).resolve().parents[3] / "web" / "Inicio.py")
LISTA = "paginas/cidadao_solicitacoes.py"
NOVA = "paginas/cidadao_nova_solicitacao.py"
TEMPO_LIMITE = 15
PENDENTE = "SEPLAG-2026-000118"
RESPONDIDA = "SEPLAG-2026-000097"
EM_ANALISE = "SEPLAG-2026-000123"
RECEBIDA = "SEPLAG-2026-000130"
CANCELADA = "SEPLAG-2026-000070"
DECURSO = "SEPLAG-2026-000085"
ALHEIO = "SEPLAG-2026-000301"  # do perfil atendente
DESCRICAO = "Pedido fictício de teste com bem mais de vinte caracteres."


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setenv("MOCK", "1")


def abrir(pagina: str = LISTA, perfil: str = "solicitante", **query: str) -> AppTest:
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    tokens = ClienteMock.entrar_como(perfil)
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = ClienteMock(tokens).auth_eu()
    at.run()
    for chave, valor in query.items():
        at.query_params[chave] = valor
    at.switch_page(pagina).run()
    assert not at.exception
    return at


def botao(at: AppTest, rotulo: str):
    return next(b for b in at.button if b.label == rotulo)


def rotulos(at: AppTest) -> list[str]:
    """Botões da página, inclusive os de um diálogo aberto (na ordem do DOM)."""
    return [b.label for b in at.button]


def textos(at: AppTest) -> list[str]:
    grupos = (at.main.markdown, at.main.text, at.main.caption, at.main.info, at.main.warning)
    valores = [e.value for g in grupos for e in g]
    valores += [e.value for e in at.main.error] + [e.value for e in at.main.success]
    return [str(v) for v in valores]


def consultar(protocolo: str) -> str:
    return f"Consultar {escapar_markdown(protocolo)}"


def clicar(at: AppTest, rotulo: str) -> AppTest:
    botao(at, rotulo).click().run()
    assert not at.exception
    return at


def solicitacoes_mock(at: AppTest, perfil: str = "solicitante") -> list[dict]:
    return at.session_state["mock_estado"]["solicitacoes"][perfil]


# ------------------------------------------------------------------ S15 lista
def test_lista_tem_bloco_de_acao_antes_da_tabela_e_um_botao_por_linha():
    at = abrir()
    assert [t.value for t in at.title] == ["Minhas solicitações"]
    assert [h.value for h in at.main.header] == ["Precisa da sua ação (1)", "Todas"]
    assert f"Complementar {escapar_markdown(PENDENTE)}" in rotulos(at)
    consultas = [r for r in rotulos(at) if r.startswith("Consultar ")]
    assert len(consultas) == 6
    assert consultas[0] == consultar(RECEBIDA)  # criada_em desc
    assert at.main.segmented_control(key="lista_filtro").label == "Situação"
    assert "Mostrando 1–6 de 6" in textos(at)
    selos = [m.value for m in at.main.markdown if "badge[" in m.value]
    assert any("Respondida" in s for s in selos) and any("Em análise" in s for s in selos)


def test_lista_sem_pendencia_nao_mostra_o_bloco_de_acao():
    at = abrir(perfil="gestor")
    assert [h.value for h in at.main.header] == ["Todas"]
    assert not any(r.startswith("Complementar") for r in rotulos(at))


def test_filtro_respondidas_e_filtro_vazio_com_limpar():
    at = abrir()
    at.main.segmented_control(key="lista_filtro").set_value("Respondidas").run()
    assert [r for r in rotulos(at) if r.startswith("Consultar")] == [consultar(RESPONDIDA)]
    at.main.segmented_control(key="lista_filtro").set_value("Encerradas").run()
    assert {r for r in rotulos(at) if r.startswith("Consultar")} == {consultar(CANCELADA), consultar(DECURSO)}
    gestor = abrir(perfil="gestor")
    gestor.main.segmented_control(key="lista_filtro").set_value("Respondidas").run()
    assert "Nenhuma solicitação nesta situação." in textos(gestor)
    clicar(gestor, "Limpar filtro")
    assert gestor.main.segmented_control(key="lista_filtro").value == "Todas"
    assert any(r.startswith("Consultar") for r in rotulos(gestor))


def test_paginacao_de_20_em_20():
    at = abrir()
    modelo = solicitacoes_mock(at)[1]
    for numero in range(20):
        copia = copy.deepcopy(modelo)
        copia["protocolo"] = f"SEPLAG-2025-{numero:06d}"
        copia["criada_em"] = f"2025-01-{numero + 1:02d}T12:00:00Z"
        solicitacoes_mock(at).append(copia)
    at.run()
    assert "Mostrando 1–20 de 26" in textos(at)
    assert len([r for r in rotulos(at) if r.startswith("Consultar")]) == 20
    assert botao(at, "Anteriores").disabled and not botao(at, "Próximas").disabled
    clicar(at, "Próximas")
    assert "Mostrando 21–26 de 26" in textos(at)
    assert len([r for r in rotulos(at) if r.startswith("Consultar")]) == 6
    assert botao(at, "Próximas").disabled


def test_lista_vazia_explica_e_oferece_a_proxima_acao():
    at = abrir()
    solicitacoes_mock(at).clear()
    at.run()
    assert any(t.startswith("Você ainda não abriu nenhuma solicitação.") for t in textos(at))
    assert "Nova solicitação" in rotulos(at)
    assert "Ir ao assistente" in [p.label for p in at.main.page_link]


def test_lista_com_erro_mostra_tentar_de_novo(monkeypatch):
    def falha(self, *args, **kwargs):
        raise ErroApi(503, correlation_id="0b8f3c2e-5d1a-4c6b-9e7f-112233445566")

    monkeypatch.setattr(ClienteMock, "solicitacoes_listar_minhas", falha)
    at = abrir()
    assert "Não conseguimos carregar suas solicitações." in textos(at)
    assert "Tentar de novo" in rotulos(at)


def test_botoes_tem_nome_acessivel_unico():
    at = abrir()
    assert len(rotulos(at)) == len(set(rotulos(at)))
    clicar(at, consultar(PENDENTE))
    assert len(rotulos(at)) == len(set(rotulos(at)))


# ------------------------------------------------------------------ S16 detalhe
def test_detalhe_respondida_mostra_resposta_fontes_e_linha_do_tempo():
    at = abrir()
    clicar(at, consultar(RESPONDIDA))
    assert at.query_params["protocolo"] == RESPONDIDA
    assert [t.value for t in at.title] == [escapar_markdown(RESPONDIDA)]
    assert [h.value for h in at.main.header] == ["Resposta", "Linha do tempo", "Seu pedido"]
    assert any(t.startswith("Resposta FICTÍCIA") for t in textos(at))
    assert any("(abre em outra aba)" in t and "acesso em 10/12/2026" in t for t in textos(at))
    assert "Resposta aprovada por uma pessoa da equipe em 10/12/2026 (versão 2)." in textos(at)
    linha = next(t for t in textos(at) if "**Recebida** —" in t)
    assert linha.index("Recebida") < linha.index("Em análise") < linha.index("Respondida")
    assert "02/12/2026 09:14" in linha  # fuso de Cuiabá
    assert "Cancelar solicitação..." not in rotulos(at)


@pytest.mark.parametrize("protocolo", [EM_ANALISE, RECEBIDA])
def test_detalhe_sem_resposta_nao_mostra_texto_de_resposta(protocolo):
    at = abrir()
    clicar(at, consultar(protocolo))
    assert "A resposta aparece aqui quando a análise terminar." in textos(at)
    assert not any(t.startswith("Resposta FICTÍCIA") for t in textos(at))
    assert "Linha do tempo" in [h.value for h in at.main.header]


def test_resposta_so_aparece_em_respondida_mesmo_se_a_api_mandar(monkeypatch):
    at = abrir()
    respondida = next(s for s in solicitacoes_mock(at) if s["protocolo"] == RESPONDIDA)
    em_analise = next(s for s in solicitacoes_mock(at) if s["protocolo"] == EM_ANALISE)
    em_analise["resposta"] = copy.deepcopy(respondida["resposta"])  # defesa: não deveria vir
    clicar(at, consultar(EM_ANALISE))
    assert not any(t.startswith("Resposta FICTÍCIA") for t in textos(at))


def test_detalhe_encerrado_sem_secao_resposta_e_com_reabertura():
    at = abrir()
    clicar(at, consultar(DECURSO))
    assert "Resposta" not in [h.value for h in at.main.header]
    assert any(t.startswith("O prazo para enviar a informação terminou em 30/11/2026") for t in textos(at))
    clicar(at, "Abrir nova solicitação")
    assert [t.value for t in at.title] == ["Nova solicitação"]
    assert any(f"reabre o protocolo {escapar_markdown(DECURSO)}" in t for t in textos(at))


def test_voltar_para_a_lista_mantem_os_outros_parametros_da_url():
    at = abrir(fonte="grande")
    clicar(at, consultar(RESPONDIDA))
    clicar(at, "Voltar para a lista")
    assert "protocolo" not in at.query_params
    assert [t.value for t in at.title] == ["Minhas solicitações"]


@pytest.mark.parametrize("protocolo", [ALHEIO, "SEPLAG-2026-999999", "../v1/revisao/fila"])
def test_protocolo_alheio_inexistente_ou_invalido_e_404(protocolo):
    at = abrir(protocolo=protocolo)
    assert "Não encontramos este protocolo na sua conta." in textos(at)
    assert "Voltar para a lista" in rotulos(at)
    assert "Resposta" not in [h.value for h in at.main.header]


def test_baixar_documento_busca_o_arquivo_quando_pedido():
    at = abrir(protocolo=RESPONDIDA)
    nome = escapar_markdown("comprovante-ficticio.pdf")
    clicar(at, f"Baixar {nome}")
    assert f"Arquivo pronto: use Salvar {nome}" in textos(at)
    assert at.main.download_button[0].label == f"Salvar {nome}"


# ------------------------------------------------------------------ cancelamento
def test_cancelar_abre_dialogo_com_manter_antes_de_confirmar():
    at = abrir(protocolo=RECEBIDA)
    clicar(at, "Cancelar solicitação...")
    ordem = rotulos(at)
    assert ordem.index("Manter pedido") < ordem.index("Cancelar solicitação")
    clicar(at, "Manter pedido")
    assert "Manter pedido" not in rotulos(at)
    clicar(at, "Cancelar solicitação...")
    clicar(at, "Cancelar solicitação")
    assert "Solicitação cancelada." in textos(at)
    assert any("Cancelada por você" in t for t in textos(at))
    assert "Cancelar solicitação..." not in rotulos(at)


def test_cancelar_quando_a_situacao_mudou_avisa_e_recarrega():
    at = abrir(protocolo=RECEBIDA)
    clicar(at, "Cancelar solicitação...")
    next(s for s in solicitacoes_mock(at) if s["protocolo"] == RECEBIDA)["situacao"] = "em_processamento"
    clicar(at, "Cancelar solicitação")
    assert "Este pedido mudou de situação enquanto você trabalhava. Os dados foram atualizados." in textos(at)


# ------------------------------------------------------------------ S17 complementação
def test_complementar_exige_pelo_menos_um_item_e_envia():
    at = abrir()
    clicar(at, f"Complementar {escapar_markdown(PENDENTE)}")
    assert at.query_params["etapa"] == "complementar"
    assert [t.value for t in at.title] == [f"Enviar complementação — {escapar_markdown(PENDENTE)}"]
    assert "Envie até 20/12/2026. Depois dessa data, o pedido é encerrado." in textos(at)
    assert any("Mensagem FICTÍCIA da equipe" in t for t in textos(at))
    pedidos = next(t for t in textos(at) if "Documento obrigatório não enviado" in t)
    assert "Pedido pouco claro" in pedidos and "prazo interno da simulação" in pedidos
    clicar(at, "Enviar complementação")
    assert MSG_COMPLEMENTACAO_VAZIA in textos(at)
    at.main.text_area(key="complementar_texto").set_value("Segue a informação fictícia pedida.").run()
    clicar(at, "Enviar complementação")
    assert "Complementação enviada. Seu pedido voltou para análise." in textos(at)
    assert "etapa" not in at.query_params
    assert any("Em análise" in t for t in textos(at))
    ultimo = next(s for s in solicitacoes_mock(at) if s["protocolo"] == PENDENTE)["linha_do_tempo"][-1]
    assert ultimo["descricao_publica"] == "Recebemos sua complementação."


def test_complementar_com_documento_conta_como_item():
    at = abrir(protocolo=PENDENTE, etapa="complementar")
    at.main.file_uploader[0].set_value(("curso.pdf", b"%PDF ficticio", "application/pdf")).run()
    assert f"Remover {escapar_markdown('curso.pdf')}" in rotulos(at)
    clicar(at, "Enviar complementação")
    assert "Complementação enviada. Seu pedido voltou para análise." in textos(at)
    anexos = next(s for s in solicitacoes_mock(at) if s["protocolo"] == PENDENTE)["anexos"]
    assert [a["nome_arquivo"] for a in anexos][-1] == "curso.pdf"


def test_complementar_409_avisa_e_volta_ao_detalhe(monkeypatch):
    def prazo_venceu(self, protocolo, entrada, chave):
        raise ErroApi(409, type="https://seplag-ia.exemplo.gov.br/problemas/transicao-invalida")

    at = abrir(protocolo=PENDENTE, etapa="complementar")
    at.main.text_area(key="complementar_texto").set_value("Texto fictício.").run()
    monkeypatch.setattr(ClienteMock, "solicitacoes_complementar", prazo_venceu)
    clicar(at, "Enviar complementação")
    assert "Não é mais possível complementar este pedido." in textos(at)
    assert "etapa" not in at.query_params


def test_etapa_complementar_fora_da_situacao_abre_o_detalhe():
    at = abrir(protocolo=RESPONDIDA, etapa="complementar")
    assert [t.value for t in at.title] == [escapar_markdown(RESPONDIDA)]
    assert "etapa" not in at.query_params


# ------------------------------------------------------------------ S13–S14 nova solicitação
def test_nova_so_lista_servicos_com_pedido_formal():
    at = abrir(NOVA)
    servicos = at.main.selectbox(key="nova_servico").options
    assert servicos == ["Concursos públicos", "Progressão funcional", "Licenças", "Atualização cadastral"]
    assert "A resposta individual depende de revisão humana." in textos(at)
    assert at.main.text_area(key="nova_descricao").label == (
        "Descrição (pelo menos 20 caracteres; não escreva senhas)"
    )
    assert at.main.text_area(key="nova_descricao").max_chars == 5000


def test_nova_descricao_curta_mostra_erro_antes_e_no_campo():
    at = abrir(NOVA)
    at.main.text_area(key="nova_descricao").set_value("curta").run()
    clicar(at, "Revisar pedido")
    assert "Confira 1 campo: Descrição." in textos(at)
    assert at.main.text_area(key="nova_descricao").label.startswith(
        f"Descrição — erro: {MSG_DESCRICAO_CURTA}"
    )
    assert "Confira seu pedido" not in [h.value for h in at.main.header]


def test_nova_revisao_envio_e_protocolo(monkeypatch):
    chaves: list[str] = []
    original = ClienteMock.solicitacoes_criar
    falhas = iter([True])

    def criar_com_falha_de_rede(self, entrada, chave):
        chaves.append(chave)
        resultado = original(self, entrada, chave)
        if next(falhas, False):  # a API criou, mas a resposta se perdeu
            raise ErroApi(0, correlation_id="0b8f3c2e-5d1a-4c6b-9e7f-112233445566")
        return resultado

    monkeypatch.setattr(ClienteMock, "solicitacoes_criar", criar_com_falha_de_rede)
    at = abrir(NOVA)
    at.main.selectbox(key="nova_servico").set_value("SEP07").run()
    at.main.text_area(key="nova_descricao").set_value(DESCRICAO).run()
    at.main.file_uploader[0].set_value(("pedido.pdf", b"%PDF ficticio", "application/pdf")).run()
    assert f"Remover {escapar_markdown('pedido.pdf')}" in rotulos(at)
    clicar(at, "Revisar pedido")
    assert "Confira seu pedido" in [h.value for h in at.main.header]
    assert DESCRICAO in textos(at)
    assert any("pedido\\.pdf" in t for t in textos(at))
    assert rotulos(at).index("Voltar e editar") < rotulos(at).index("Enviar solicitação")
    clicar(at, "Enviar solicitação")
    assert any(t.startswith("Não conseguimos falar com o servidor") for t in textos(at))
    total = len(solicitacoes_mock(at))
    clicar(at, "Enviar solicitação")  # de novo: mesma chave, a API devolve a que já criou
    assert chaves[0] == chaves[1]
    assert len(solicitacoes_mock(at)) == total
    assert [t.value for t in at.title] == ["Solicitação registrada"]
    protocolo = at.main.code[0].value
    assert protocolo.startswith("SEPLAG-") and protocolo.endswith("000500")
    assert (
        f"Anote o número: {escapar_markdown(protocolo)}. Ele também está em 'Minhas solicitações'."
        in textos(at)
    )
    criada = next(s for s in solicitacoes_mock(at) if s["protocolo"] == protocolo)
    assert criada["servico"] == "SEP07" and criada["anexos"][0]["nome_arquivo"] == "pedido.pdf"
    clicar(at, "Ver minha solicitação")
    assert [t.value for t in at.title] == [escapar_markdown(protocolo)]


def test_nova_remover_documento_e_abrir_outra():
    at = abrir(NOVA)
    at.main.file_uploader[0].set_value(("pedido.pdf", b"%PDF ficticio", "application/pdf")).run()
    clicar(at, f"Remover {escapar_markdown('pedido.pdf')}")
    assert not any(r.startswith("Remover") for r in rotulos(at))
    assert at.session_state["mock_estado"]["anexos"] == {}


def test_nova_recusa_arquivo_grande_sem_chamar_a_api(monkeypatch):
    chamadas: list[str] = []
    monkeypatch.setattr(ClienteMock, "anexos_enviar", lambda self, *a: chamadas.append(a[0]))
    at = abrir(NOVA)
    grande = b"0" * (cliente_api.TAMANHO_MAXIMO_ANEXO + 1)
    at.main.file_uploader[0].set_value(("grande.pdf", grande, "application/pdf")).run()
    assert any("Este arquivo passa de 4 MB" in t for t in textos(at))
    assert chamadas == []


def test_nova_rascunho_volta_depois_de_trocar_de_pagina():
    at = abrir(NOVA)
    at.main.text_area(key="nova_descricao").set_value(DESCRICAO).run()
    at.switch_page(LISTA).run()
    at.switch_page(NOVA).run()
    assert at.main.text_area(key="nova_descricao").value == DESCRICAO


def test_telas_do_solicitante_nao_usam_a_revisao():
    web = Path(cliente_api.__file__).parent
    for pagina in ("cidadao_solicitacoes.py", "cidadao_nova_solicitacao.py"):
        fonte = (web / "paginas" / pagina).read_text(encoding="utf-8")
        assert not re.search(r"\.revisao_\w+\(", fonte)


# ------------------------------------------------------------------ revisão da #67
PREFIXO_PROBLEMA = "https://seplag-ia.exemplo.gov.br/problemas/"
DETAIL_MALICIOSO = "Recusado [x](https://exemplo.invalid) **agora**"


def _escapado(textos_da_tela: list[str]) -> bool:
    """O detail aparece escapado: nenhum link nem negrito vindo da API."""
    alvo = [t for t in textos_da_tela if "Recusado" in t]
    return bool(alvo) and all("[x](" not in t and "\\[x\\]" in t for t in alvo)


def test_detail_da_api_vai_escapado_no_aviso_da_s13(monkeypatch):
    def conflito(self, entrada, chave):
        raise ErroApi(409, type=f"{PREFIXO_PROBLEMA}conflito", detail=DETAIL_MALICIOSO)

    monkeypatch.setattr(ClienteMock, "solicitacoes_criar", conflito)
    at = abrir(NOVA)
    at.main.text_area(key="nova_descricao").set_value(DESCRICAO).run()
    clicar(at, "Revisar pedido")
    clicar(at, "Enviar solicitação")
    assert _escapado(textos(at))


def test_detail_da_api_vai_escapado_nos_documentos(monkeypatch):
    def recusa(self, nome, conteudo, tipo):
        raise ErroApi(400, type=f"{PREFIXO_PROBLEMA}requisicao-invalida", detail=DETAIL_MALICIOSO)

    monkeypatch.setattr(ClienteMock, "anexos_enviar", recusa)
    at = abrir(NOVA)
    at.main.file_uploader[0].set_value(("a.pdf", b"%PDF ficticio", "application/pdf")).run()
    assert _escapado(textos(at))


def test_detail_da_api_vai_escapado_no_aviso_do_detalhe(monkeypatch):
    def recusa(self, anexo_id):
        raise ErroApi(400, type=f"{PREFIXO_PROBLEMA}requisicao-invalida", detail=DETAIL_MALICIOSO)

    monkeypatch.setattr(ClienteMock, "anexos_baixar", recusa)
    at = abrir(protocolo=RESPONDIDA)
    clicar(at, f"Baixar {escapar_markdown('comprovante-ficticio.pdf')}")
    assert _escapado(textos(at))


def _catalogo_com_campo(at: AppTest) -> None:
    catalogo = ClienteMock().listar_servicos()
    licencas = next(s for s in catalogo if s["codigo"] == "SEP07")
    licencas["campos_obrigatorios"] = [{"nome": "data_inicio", "rotulo": "Início do curso", "tipo": "texto"}]
    at.session_state["catalogo_servicos"] = catalogo


@pytest.mark.parametrize(
    ("campo", "chave", "rotulo"),
    [
        ("body.descricao", "nova_descricao", "Descrição"),
        ("campos.data_inicio", "nova_campo_data_inicio", "Início do curso"),
    ],
)
def test_422_da_api_na_s13_volta_ao_formulario_com_erro_no_rotulo(monkeypatch, campo, chave, rotulo):
    def invalido(self, entrada, chave_idem):
        raise ErroApi(
            422, type=f"{PREFIXO_PROBLEMA}validacao", erros=[{"campo": campo, "mensagem": "Confira [isto]."}]
        )

    at = abrir(NOVA)
    _catalogo_com_campo(at)
    at.run()
    at.main.selectbox(key="nova_servico").set_value("SEP07").run()
    at.main.text_area(key="nova_descricao").set_value(DESCRICAO).run()
    clicar(at, "Revisar pedido")
    monkeypatch.setattr(ClienteMock, "solicitacoes_criar", invalido)
    clicar(at, "Enviar solicitação")
    assert f"Confira 1 campo: {rotulo}." in textos(at)
    widget = at.main.text_area(key=chave) if chave == "nova_descricao" else at.main.text_input(key=chave)
    assert widget.label.startswith(f"{rotulo} — erro: Confira \\[isto\\]\\.")
    assert "Confira seu pedido" not in [h.value for h in at.main.header]


def test_409_em_andamento_na_s17_mantem_a_etapa(monkeypatch):
    def em_andamento(self, protocolo, entrada, chave):
        raise ErroApi(409, type=f"{PREFIXO_PROBLEMA}em-andamento", retry_after=2)

    at = abrir(protocolo=PENDENTE, etapa="complementar")
    at.main.text_area(key="complementar_texto").set_value("Texto fictício.").run()
    monkeypatch.setattr(ClienteMock, "solicitacoes_complementar", em_andamento)
    clicar(at, "Enviar complementação")
    assert at.query_params["etapa"] == "complementar"
    assert any("Ainda estamos registrando" in t for t in textos(at))
    assert at.main.text_area(key="complementar_texto").value == "Texto fictício."


def test_reabertura_comeca_a_s13_do_zero():
    at = abrir(NOVA)
    at.main.text_area(key="nova_descricao").set_value(DESCRICAO).run()
    at.main.file_uploader[0].set_value(("antigo.pdf", b"%PDF antigo", "application/pdf")).run()
    clicar(at, "Revisar pedido")
    at.query_params["protocolo"] = DECURSO
    at.switch_page(LISTA).run()
    clicar(at, "Abrir nova solicitação")
    assert at.main.text_area(key="nova_descricao").value == ""
    assert not any(r.startswith("Remover") for r in rotulos(at))
    anexos = at.session_state["mock_estado"]["anexos"].values()
    assert all(a["dados"].get("protocolo") for a in anexos)  # o documento solto foi apagado na API
    assert any(f"reabre o protocolo {escapar_markdown(DECURSO)}" in t for t in textos(at))


def test_anexos_com_o_mesmo_nome_tem_botoes_unicos():
    at = abrir(protocolo=RESPONDIDA)
    pedido = next(s for s in solicitacoes_mock(at) if s["protocolo"] == RESPONDIDA)
    outro = {**pedido["anexos"][0], "id": "00000000-0000-4000-a000-000000000999", "tamanho_bytes": 2048}
    pedido["anexos"].append(outro)
    at.run()
    baixar = [r for r in rotulos(at) if r.startswith("Baixar")]
    assert len(baixar) == 2 and len(set(baixar)) == 2
