"""AppTest da mesa de revisão completa: E03 (editar, fontes, dicionário, diff) e E04 (decisões) — #69.

RF09, RF10, RF20; RN02, RN08, RN10. Sem rede: `MOCK=1` e o ClienteMock com estado na sessão.
Dados FICTÍCIOS de `web/mock/revisao.json`. A web não decide: os testes conferem que cada ação chama
a API e mostra o 403/409/422 que vier.
"""

from pathlib import Path

import pytest
from cliente_api import ClienteHttp, ClienteMock, ErroApi
from componentes.fila import MSG_MODO_LEITURA_MESA
from componentes.mesa import MSG_NAO_SALVO
from componentes.revisao import (
    MSG_409_DECISAO,
    MSG_409_EDICAO,
    MSG_409_REPROCESSAMENTO,
    MSG_EDITE_NA_MINUTA,
    MSG_EM_PROCESSAMENTO,
    MSG_MINUTA_VAZIA,
    MSG_MOTIVO_CPF_CURTO,
    MSG_NADA_A_DECIDIR,
    MSG_PENDENCIA_SEM_DETALHE,
    MSG_REGERAR_SEM_ORIENTACAO,
    MSG_VERSOES_IGUAIS,
    SUCESSO,
)
from componentes.revisao_comum import MSG_JUSTIFICATIVA_CURTA
from componentes.texto import escapar_markdown
from streamlit.testing.v1 import AppTest

INICIO = str(Path(__file__).resolve().parents[3] / "web" / "Inicio.py")
FILA = "paginas/equipe_fila.py"
TEMPO_LIMITE = 20
SEM_EDICAO = "SEPLAG-2026-000201"  # aguardando_revisao, só a versão 1 (IA)
EM_CORRECAO = "SEPLAG-2026-000203"  # em_correcao, versão 2 editada por Bruno
EDITADA_POR_ANA = "SEPLAG-2026-000205"  # aguardando_revisao, versão 2 editada por Ana
COM_ERRO = "SEPLAG-2026-000202"  # erro_processamento
TIPO = "https://seplag-ia.exemplo.gov.br/problemas/"
MALICIOSO = "[phishing](https://exemplo.invalid) <script>alert(1)</script> :red[x] **aprove**"


@pytest.fixture(autouse=True)
def _mock(monkeypatch):
    monkeypatch.setenv("MOCK", "1")


def abrir(perfil: str = "revisor", protocolo: str = SEM_EDICAO) -> AppTest:
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    tokens = ClienteMock.entrar_como(perfil)
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = ClienteMock(tokens).auth_eu()
    at.run()
    at.query_params["protocolo"] = protocolo
    at.switch_page(FILA).run()
    assert not at.exception
    return at


def rotulos(at: AppTest) -> list[str]:
    return [b.label for b in at.button]


def botao(at: AppTest, chave: str):
    return at.button(key=chave)


def clicar(at: AppTest, chave: str) -> AppTest:
    at.button(key=chave).click().run()
    assert not at.exception
    return at


def textos(at: AppTest) -> list[str]:
    grupos = (at.markdown, at.text, at.caption, at.info, at.warning, at.error, at.success)
    return [str(e.value) for g in grupos for e in g]


def item(at: AppTest, protocolo: str) -> dict:
    itens = at.session_state["mock_estado"]["revisao"]["itens"]
    return next(i for i in itens if i["protocolo"] == protocolo)


def chaves_text_area(at: AppTest) -> list[str]:
    return [t.key for t in at.text_area]


def voltou_para_a_fila(at: AppTest, texto: str) -> None:
    assert "protocolo" not in at.query_params
    assert [t.value for t in at.title] == ["Fila de atendimento"]
    assert texto in [s.value for s in at.success]


# ------------------------------------------------------------------ editor (E03)
def test_editor_salva_nova_versao_e_avisa_que_virou_o_ultimo_editor():
    at = abrir("revisor", SEM_EDICAO)
    at.text_area(key="mesa_texto").set_value("Texto FICTÍCIO revisado.\nSegunda linha.")
    at.text_input(key="mesa_comentario").set_value("ajuste de tom")
    clicar(at, "mesa_salvar")
    assert "Versão 2 salva. Você passou a ser o último editor." in [s.value for s in at.success]
    versoes = item(at, SEM_EDICAO)["mesa"]["versoes"]
    assert [(v["versao"], v["origem"], v.get("editado_por")) for v in versoes][-1] == (
        2,
        "edicao_humana",
        "Bruno",
    )
    assert at.text_area(key="mesa_texto").value == "Texto FICTÍCIO revisado.\nSegunda linha."
    # RN10: agora o Bruno é o último editor e o Aprovar fica desabilitado, com o motivo em texto.
    assert botao(at, "mesa_aprovar").disabled
    assert any(escapar_markdown("Você editou a última versão.") in c for c in textos(at))


def test_editor_nao_salva_minuta_vazia():
    at = abrir("atendente", SEM_EDICAO)
    at.text_area(key="mesa_texto").set_value("   ")
    clicar(at, "mesa_salvar")
    assert any(MSG_MINUTA_VAZIA in c for c in textos(at))
    assert len(item(at, SEM_EDICAO)["mesa"]["versoes"]) == 1


def _outra_sessao_salva_antes(monkeypatch, texto: str) -> None:
    """Simula o Bruno salvando uma versão no mesmo instante em que a Ana clica em Salvar."""
    original = ClienteMock.revisao_criar_versao
    feito = []

    def concorrente(self, protocolo, edicao):
        if not feito:
            feito.append(True)
            bruno = ClienteMock(ClienteMock.entrar_como("revisor"), estado=self._estado)
            original(bruno, protocolo, {**edicao, "minuta_resposta": texto})
        return original(self, protocolo, edicao)

    monkeypatch.setattr(ClienteMock, "revisao_criar_versao", concorrente)


def test_409_na_edicao_mantem_o_texto_e_oferece_diff_e_recarregar(monkeypatch):
    _outra_sessao_salva_antes(monkeypatch, "Versão FICTÍCIA do Bruno.")
    at = abrir("atendente", SEM_EDICAO)
    at.text_area(key="mesa_texto").set_value("Rascunho FICTÍCIO da Ana.")
    clicar(at, "mesa_salvar")
    assert MSG_409_EDICAO in [w.value for w in at.warning]
    assert at.text_area(key="mesa_texto").value == "Rascunho FICTÍCIO da Ana."
    assert len(item(at, SEM_EDICAO)["mesa"]["versoes"]) == 2  # só a do Bruno
    clicar(at, "mesa_conflito_diff")
    assert any(c.language == "diff" and "+Versão FICTÍCIA do Bruno." in c.value for c in at.code)
    clicar(at, "mesa_recarregar")
    assert at.text_area(key="mesa_texto").value == "Versão FICTÍCIA do Bruno."
    assert MSG_409_EDICAO not in [w.value for w in at.warning]


# ------------------------------------------------------------------ versões e diferenças
def test_diff_da_api_entre_as_duas_ultimas_versoes():
    at = abrir("revisor", EDITADA_POR_ANA)
    assert at.selectbox(key="mesa_diff_de").value == 1
    assert at.selectbox(key="mesa_diff_para").value == 2
    clicar(at, "mesa_comparar")
    assert "**Versão 1 → versão 2**" in textos(at)
    diff = next(c.value for c in at.code if c.language == "diff")
    assert diff.startswith("--- versão 1")
    assert any(t.endswith("removidas") or t.endswith("removida") for t in textos(at))
    assert any(t.startswith("Campos alterados:") and "minuta\\_resposta" in t for t in textos(at))


def test_sem_diff_na_api_a_web_calcula_com_as_duas_versoes(monkeypatch):
    def nao_chamar(self, *args):
        raise AssertionError("a API real não tem GET .../diff")

    monkeypatch.setattr(ClienteMock, "diff_disponivel", False)
    monkeypatch.setattr(ClienteMock, "revisao_diff", nao_chamar)
    at = abrir("revisor", EDITADA_POR_ANA)
    clicar(at, "mesa_comparar")
    diff = next(c.value for c in at.code if c.language == "diff")
    assert diff.startswith("--- versão 1\n+++ versão 2")
    assert any(t.startswith("Campos alterados:") for t in textos(at))


def test_comparar_a_mesma_versao_pede_duas_diferentes():
    at = abrir("revisor", EDITADA_POR_ANA)
    at.selectbox(key="mesa_diff_de").set_value(2)
    clicar(at, "mesa_comparar")
    assert MSG_VERSOES_IGUAIS in [e.value for e in at.error]
    assert not any(c.language == "diff" for c in at.code)


def test_uma_versao_so_nao_oferece_comparar():
    at = abrir("revisor", SEM_EDICAO)
    assert "Só há uma versão. Ainda não há o que comparar." in textos(at)
    assert "Comparar" not in rotulos(at)


# ------------------------------------------------------------------ decisões (E04)
def test_aprovar_publica_e_volta_para_a_fila():
    at = abrir("revisor", EDITADA_POR_ANA)
    assert not botao(at, "mesa_aprovar").disabled  # Ana editou; Bruno pode aprovar (RN10)
    clicar(at, "mesa_aprovar")
    assert "Aprovar e publicar" in rotulos(at)
    clicar(at, "mesa_dlg_aprovar")
    voltou_para_a_fila(at, SUCESSO["aprovar"])
    assert item(at, EDITADA_POR_ANA)["situacao"] == "respondida"


def test_cancelar_fecha_o_dialogo_sem_decidir():
    at = abrir("revisor", EDITADA_POR_ANA)
    clicar(at, "mesa_aprovar")
    clicar(at, "mesa_dlg_cancelar")
    assert "Aprovar e publicar" not in rotulos(at)
    assert item(at, EDITADA_POR_ANA)["situacao"] == "aguardando_revisao"
    assert at.query_params["protocolo"] == EDITADA_POR_ANA


@pytest.mark.parametrize(("chave", "situacao"), [("reprovar", "em_correcao"), ("corrigir", "em_correcao")])
def test_reprovar_e_pedir_correcao_exigem_justificativa(chave, situacao):
    at = abrir("revisor", SEM_EDICAO)
    clicar(at, f"mesa_{chave}")
    clicar(at, f"mesa_dlg_{chave}")  # vazio: não chama a API
    assert MSG_JUSTIFICATIVA_CURTA in [e.value for e in at.error]
    assert item(at, SEM_EDICAO)["situacao"] == "aguardando_revisao"
    at.text_area(key="mesa_dlg_justificativa").set_value("ruim")
    clicar(at, f"mesa_dlg_{chave}")
    assert MSG_JUSTIFICATIVA_CURTA in [e.value for e in at.error]
    at.text_area(key="mesa_dlg_justificativa").set_value("  Falta citar a norma FICTÍCIA.  ")
    clicar(at, f"mesa_dlg_{chave}")
    voltou_para_a_fila(at, SUCESSO[chave])
    assert item(at, SEM_EDICAO)["situacao"] == situacao


def test_justificativa_vai_sem_espacos_nas_pontas(monkeypatch):
    chamadas = []
    original = ClienteMock.revisao_decidir

    def espiao(self, protocolo, decisao, versao, justificativa=None):
        chamadas.append((protocolo, decisao, versao, justificativa))
        return original(self, protocolo, decisao, versao, justificativa)

    monkeypatch.setattr(ClienteMock, "revisao_decidir", espiao)
    at = abrir("revisor", SEM_EDICAO)
    clicar(at, "mesa_corrigir")
    at.text_area(key="mesa_dlg_justificativa").set_value("  Ajustar o prazo FICTÍCIO.  ")
    clicar(at, "mesa_dlg_corrigir")
    assert chamadas == [(SEM_EDICAO, "corrigir", 1, "Ajustar o prazo FICTÍCIO.")]


def test_422_da_api_fica_no_dialogo(monkeypatch):
    def recusa(self, *args, **kwargs):
        raise ErroApi(
            422,
            type=f"{TIPO}validacao",
            detail="Dados inválidos.",
            erros=[{"campo": "justificativa", "mensagem": MALICIOSO}],
        )

    monkeypatch.setattr(ClienteMock, "revisao_decidir", recusa)
    at = abrir("revisor", SEM_EDICAO)
    clicar(at, "mesa_reprovar")
    at.text_area(key="mesa_dlg_justificativa").set_value("Justificativa FICTÍCIA.")
    clicar(at, "mesa_dlg_reprovar")
    assert escapar_markdown(MALICIOSO) in [e.value for e in at.error]
    assert "mesa_dlg_justificativa" in chaves_text_area(at)  # o diálogo continua aberto
    assert at.query_params["protocolo"] == SEM_EDICAO


def test_403_de_segregacao_da_api_aparece_e_a_mesa_continua(monkeypatch):
    def segregacao(self, *args, **kwargs):
        raise ErroApi(
            403,
            type=f"{TIPO}segregacao-de-funcoes",
            detail="Você editou a última versão. Peça a outro revisor ou ao gestor para aprovar.",
        )

    monkeypatch.setattr(ClienteMock, "revisao_decidir", segregacao)
    at = abrir("revisor", EDITADA_POR_ANA)
    clicar(at, "mesa_aprovar")
    clicar(at, "mesa_dlg_aprovar")
    assert at.query_params["protocolo"] == EDITADA_POR_ANA
    assert "Aprovar e publicar" not in rotulos(at)
    assert item(at, EDITADA_POR_ANA)["situacao"] == "aguardando_revisao"
    assert at.error  # a mensagem da API, escapada


def test_409_versao_desatualizada_na_decisao_pede_para_ver_as_diferencas(monkeypatch):
    original = ClienteMock.revisao_decidir

    def concorrente(self, protocolo, decisao, versao, justificativa=None):
        ana = ClienteMock(ClienteMock.entrar_como("atendente"), estado=self._estado)
        ana.revisao_criar_versao(
            protocolo,
            {"versao_base": versao, "minuta_resposta": "Versão FICTÍCIA da Ana.", "campos_publicos": []},
        )
        return original(self, protocolo, decisao, versao, justificativa)

    monkeypatch.setattr(ClienteMock, "revisao_decidir", concorrente)
    at = abrir("revisor", SEM_EDICAO)
    clicar(at, "mesa_aprovar")
    clicar(at, "mesa_dlg_aprovar")
    assert MSG_409_DECISAO in [i.value for i in at.info]
    assert at.query_params["protocolo"] == SEM_EDICAO
    assert botao(at, "mesa_aprovar").label == "Aprovar versão 2..."
    assert item(at, SEM_EDICAO)["situacao"] == "aguardando_revisao"


def test_409_da_decisao_oferece_ver_diferencas_entre_a_versao_decidida_e_a_atual(monkeypatch):
    original = ClienteMock.revisao_decidir

    def concorrente(self, protocolo, decisao, versao, justificativa=None):
        ana = ClienteMock(ClienteMock.entrar_como("atendente"), estado=self._estado)
        ana.revisao_criar_versao(
            protocolo,
            {"versao_base": versao, "minuta_resposta": "Versão FICTÍCIA da Ana.", "campos_publicos": []},
        )
        return original(self, protocolo, decisao, versao, justificativa)

    monkeypatch.setattr(ClienteMock, "revisao_decidir", concorrente)
    at = abrir("revisor", SEM_EDICAO)
    clicar(at, "mesa_reprovar")
    at.text_area(key="mesa_dlg_justificativa").set_value("Justificativa FICTÍCIA.")
    clicar(at, "mesa_dlg_reprovar")
    assert MSG_409_DECISAO in [i.value for i in at.info]
    clicar(at, "mesa_decisao_diff")
    assert "**Versão 1 → versão 2**" in textos(at)
    diff = next(c.value for c in at.code if c.language == "diff")
    assert "+Versão FICTÍCIA da Ana." in diff


def test_aprovar_avisa_alteracoes_nao_salvas_no_editor():
    at = abrir("revisor", EDITADA_POR_ANA)
    clicar(at, "mesa_aprovar")
    assert MSG_NAO_SALVO not in [w.value for w in at.warning]
    clicar(at, "mesa_dlg_cancelar")
    at.text_area(key="mesa_texto").set_value("Rascunho FICTÍCIO não salvo.")
    clicar(at, "mesa_aprovar")
    assert MSG_NAO_SALVO in [w.value for w in at.warning]
    clicar(at, "mesa_dlg_aprovar")  # aprova a versão salva, não o rascunho
    voltou_para_a_fila(at, SUCESSO["aprovar"])
    versao = item(at, EDITADA_POR_ANA)["mesa"]["versoes"][-1]
    assert (versao["versao"], versao["situacao"]) == (2, "respondida")


def test_429_na_decisao_vira_atencao(monkeypatch):
    def limite(self, *args, **kwargs):
        raise ErroApi(429, type=f"{TIPO}muitas-requisicoes", retry_after=30)

    monkeypatch.setattr(ClienteMock, "revisao_decidir", limite)
    at = abrir("revisor", EDITADA_POR_ANA)
    clicar(at, "mesa_aprovar")
    clicar(at, "mesa_dlg_aprovar")
    texto = escapar_markdown(ErroApi(429, type=f"{TIPO}muitas-requisicoes", retry_after=30).mensagem_amigavel)
    assert texto in [w.value for w in at.warning]
    assert texto not in [e.value for e in at.error]


def test_409_de_transicao_avisa_que_a_situacao_mudou(monkeypatch):
    def mudou(self, *args, **kwargs):
        raise ErroApi(
            409, type=f"{TIPO}transicao-invalida", detail="A solicitação não está aguardando revisão."
        )

    monkeypatch.setattr(ClienteMock, "revisao_decidir", mudou)
    at = abrir("revisor", EDITADA_POR_ANA)
    clicar(at, "mesa_aprovar")
    clicar(at, "mesa_dlg_aprovar")
    assert "Este pedido mudou de situação enquanto você trabalhava. Os dados foram atualizados." in [
        i.value for i in at.info
    ]


def test_aprovar_desabilitado_mostra_o_motivo_da_api_escapado(monkeypatch):
    original = ClienteMock.revisao_detalhe

    def bloqueada(self, protocolo):
        mesa = original(self, protocolo)
        return {**mesa, "pode_aprovar": False, "motivo_nao_pode_aprovar": MALICIOSO}

    monkeypatch.setattr(ClienteMock, "revisao_detalhe", bloqueada)
    at = abrir("revisor", EDITADA_POR_ANA)
    assert botao(at, "mesa_aprovar").disabled
    assert f":material/block: {escapar_markdown(MALICIOSO)}" in textos(at)


def test_complementacao_exige_detalhe_e_aceita_varias_pendencias():
    at = abrir("atendente", SEM_EDICAO)
    assert "Aprovar versão 1..." not in rotulos(at)  # a Ana não aprova
    clicar(at, "mesa_complementar")
    clicar(at, "mesa_dlg_complementar")
    assert MSG_PENDENCIA_SEM_DETALHE in [e.value for e in at.error]
    at.text_input(key="mesa_dlg_detalhe_1").set_value("Envie o comprovante FICTÍCIO legível.")
    clicar(at, "mesa_dlg_mais")
    at.text_input(key="mesa_dlg_detalhe_2").set_value("Informe a matrícula FICTÍCIA.")
    clicar(at, "mesa_dlg_complementar")
    voltou_para_a_fila(at, SUCESSO["complementar"])
    assert item(at, SEM_EDICAO)["situacao"] == "aguardando_complementacao"
    assert not any(str(c).startswith("mesa_dlg_") for c in at.session_state)


def ficou_na_mesa_em_processamento(at: AppTest, protocolo: str, texto: str) -> None:
    """Depois do 202 a mesa fica aberta em "Em processamento", com o aviso e o "Atualizar"."""
    assert at.query_params["protocolo"] == protocolo
    assert texto in [s.value for s in at.success]
    assert MSG_EM_PROCESSAMENTO in textos(at)
    assert botao(at, "mesa_atualizar").label == "Atualizar"
    assert not any(r.startswith(("Regerar", "Tentar processar")) for r in rotulos(at))
    assert not any(str(c).startswith("mesa_dlg_") for c in at.session_state)


def espiar_reprocessar(monkeypatch) -> list[tuple]:
    chamadas: list[tuple] = []
    original = ClienteMock.revisao_reprocessar

    def espiao(self, *args, **kwargs):
        chamadas.append((args, kwargs))
        return original(self, *args, **kwargs)

    monkeypatch.setattr(ClienteMock, "revisao_reprocessar", espiao)
    return chamadas


def test_em_correcao_edita_e_regera_com_ia_sem_orientacao(monkeypatch):
    chamadas = espiar_reprocessar(monkeypatch)
    at = abrir("atendente", EM_CORRECAO)
    assert "mesa_texto" in chaves_text_area(at)
    assert MSG_EDITE_NA_MINUTA in textos(at)
    assert not any(r.startswith("Aprovar") for r in rotulos(at))
    clicar(at, "mesa_regerar")
    assert MSG_REGERAR_SEM_ORIENTACAO in textos(at)
    assert "mesa_dlg_orientacao" not in chaves_text_area(at)  # a API dá 422 com orientação (#256)
    clicar(at, "mesa_dlg_regerar")
    assert chamadas == [((EM_CORRECAO,), {})]  # sem orientação
    ficou_na_mesa_em_processamento(at, EM_CORRECAO, SUCESSO["regerar"])
    assert item(at, EM_CORRECAO)["situacao"] == "em_processamento"
    clicar(at, "mesa_atualizar")  # recarrega a mesa pela API
    assert MSG_EM_PROCESSAMENTO in textos(at)


def test_erro_de_processamento_tenta_de_novo(monkeypatch):
    chamadas = espiar_reprocessar(monkeypatch)
    at = abrir("atendente", COM_ERRO)
    clicar(at, "mesa_reprocessar")
    clicar(at, "mesa_dlg_reprocessar")
    assert chamadas == [((COM_ERRO,), {})]
    ficou_na_mesa_em_processamento(at, COM_ERRO, SUCESSO["reprocessar"])
    assert item(at, COM_ERRO)["situacao"] == "em_processamento"


@pytest.mark.parametrize(
    ("protocolo", "botao_barra", "botao_dialogo"),
    [
        (EM_CORRECAO, "mesa_regerar", "mesa_dlg_regerar"),
        (COM_ERRO, "mesa_reprocessar", "mesa_dlg_reprocessar"),
    ],
)
def test_409_no_reprocessamento_avisa_e_recarrega_a_mesa(monkeypatch, protocolo, botao_barra, botao_dialogo):
    def repetido(self, *args, **kwargs):
        raise ErroApi(
            409,
            type=f"{TIPO}transicao-invalida",
            detail="Só dá para processar de novo uma solicitação em correção ou com erro de processamento.",
        )

    monkeypatch.setattr(ClienteMock, "revisao_reprocessar", repetido)
    at = abrir("atendente", protocolo)
    clicar(at, botao_barra)
    clicar(at, botao_dialogo)
    assert MSG_409_REPROCESSAMENTO in [i.value for i in at.info]
    assert at.query_params["protocolo"] == protocolo
    assert not any(str(c).startswith("mesa_dlg_") for c in at.session_state)


@pytest.mark.parametrize("protocolo", [SEM_EDICAO, EDITADA_POR_ANA, "SEPLAG-2026-000207"])
def test_regerar_e_tentar_de_novo_so_em_correcao_ou_com_erro(protocolo):
    at = abrir("atendente", protocolo)
    assert not any(r.startswith(("Regerar", "Tentar processar")) for r in rotulos(at))


def test_sem_minuta_editar_nao_ha_regerar_nem_tentar_de_novo():
    for protocolo in (EM_CORRECAO, COM_ERRO):
        at = abrir("gestor", protocolo)  # só `minuta:aprovar`
        assert not any(r.startswith(("Regerar", "Tentar processar")) for r in rotulos(at))


def test_situacao_sem_decisao_nao_mostra_botoes():
    at = abrir("revisor", "SEPLAG-2026-000207")  # aguardando_complementacao
    assert MSG_NADA_A_DECIDIR in textos(at)
    assert "mesa_texto" not in chaves_text_area(at)
    assert not any(r.startswith(("Aprovar", "Reprovar", "Salvar")) for r in rotulos(at))


# ------------------------------------------------------------------ capacidades da API
def test_api_sem_reprocessamento_nem_cpf_esconde_os_controles(monkeypatch):
    monkeypatch.setattr(ClienteMock, "reprocessamento_disponivel", False)
    monkeypatch.setattr(ClienteMock, "cpf_completo_disponivel", False)
    at = abrir("revisor", EM_CORRECAO)
    assert "Regerar com IA..." not in rotulos(at)
    assert "Ver CPF completo..." not in rotulos(at)
    assert MSG_NADA_A_DECIDIR in textos(at)
    assert "mesa_texto" in chaves_text_area(at)  # editar continua (o backend tem)


def test_cliente_http_nao_tem_diff_nem_cpf_e_o_mock_tem():
    for flag in ("diff_disponivel", "cpf_completo_disponivel"):
        assert getattr(ClienteHttp, flag) is False
        assert getattr(ClienteMock, flag) is True


def test_cliente_http_e_mock_tem_reprocessamento():  # API com a rota desde a #256 (#257)
    assert ClienteHttp.reprocessamento_disponivel is True
    assert ClienteMock.reprocessamento_disponivel is True


# ------------------------------------------------------------------ CPF completo
def test_ver_cpf_pede_motivo_e_nao_guarda_o_cpf_na_sessao():
    at = abrir("revisor", SEM_EDICAO)
    clicar(at, "mesa_ver_cpf")
    at.text_area(key="mesa_dlg_motivo_cpf").set_value("curto")
    clicar(at, "mesa_dlg_cpf")
    assert MSG_MOTIVO_CPF_CURTO in [e.value for e in at.error]
    at.text_area(key="mesa_dlg_motivo_cpf").set_value("Conferir duplicidade FICTÍCIA de cadastro.")
    clicar(at, "mesa_dlg_cpf")
    cpf = next(t.value for t in at.text if t.value.startswith("CPF: "))
    assert cpf.removeprefix("CPF: ")[3:11] == ".230.123"  # o meio é o mesmo da máscara
    estado = at.session_state._state.filtered_state
    guardado = [str(v) for c, v in estado.items() if c != "mock_estado"]
    assert not any(cpf.removeprefix("CPF: ") in v for v in guardado)
    clicar(at, "mesa_dlg_fechar")
    # "Fechar" fecha mesmo o diálogo (antes ele só sumia com o CPF e o diálogo ficava aberto).
    assert not any(t.value.startswith("CPF: ") for t in at.text)
    assert "mesa_dlg_motivo_cpf" not in chaves_text_area(at)
    assert not {"Mostrar CPF", "Fechar", "Cancelar"} & set(rotulos(at))
    assert not any(str(c).startswith("mesa_dlg_") for c in at.session_state)


def test_sem_cpf_ver_completo_nao_oferece():
    at = abrir("atendente", SEM_EDICAO)
    assert "Ver CPF completo..." not in rotulos(at)


# ------------------------------------------------------------------ perfis
@pytest.mark.parametrize("perfil", ["auditor", "admin"])
def test_modo_leitura_sem_nenhum_controle(perfil):
    at = abrir(perfil, SEM_EDICAO)
    assert MSG_MODO_LEITURA_MESA in textos(at)
    assert not at.main.text_area
    assert "Decisão" not in [h.value for h in at.main.header]
    proibidos = ("Aprovar", "Reprovar", "Pedir", "Salvar", "Regerar", "Tentar processar", "Ver CPF")
    assert not any(r.startswith(proibidos) for r in rotulos(at))
    assert "Comparar" not in rotulos(at)  # só uma versão aqui; o diff segue disponível em leitura


def test_gestor_decide_mas_nao_edita():
    at = abrir("gestor", EDITADA_POR_ANA)
    assert "mesa_texto" not in chaves_text_area(at)
    assert "**Texto da resposta ao solicitante**" in textos(at)  # minuta só para ler
    assert {"Aprovar versão 2...", "Reprovar...", "Pedir correção..."} <= set(rotulos(at))
    assert "Pedir complementação..." not in rotulos(at)  # complementar exige minuta:editar


# ------------------------------------------------------------------ segurança da apresentação
def test_texto_malicioso_da_api_nunca_vira_markdown(monkeypatch):
    original = ClienteMock.revisao_detalhe

    def adulterada(self, protocolo):
        mesa = original(self, protocolo)
        mesa["dicionario"]["minuta_resposta"] = MALICIOSO
        mesa["dicionario"]["execucao"] = {"modelo": MALICIOSO, "prompt_versao": "v1"}
        for versao in mesa["versoes"]:
            versao["editado_por"] = MALICIOSO
        return mesa

    monkeypatch.setattr(ClienteMock, "revisao_detalhe", adulterada)
    at = abrir("revisor", EDITADA_POR_ANA)
    assert at.text_area(key="mesa_texto").value == MALICIOSO  # campo de texto: nunca interpretado
    assert set(at.table[-1].value["Editado por"]) == {escapar_markdown(MALICIOSO)}
    assert f"Modelo: {escapar_markdown(MALICIOSO)} · Prompt: v1" in textos(at)
    assert not any("<script>" in t for t in textos(at))
    leitura = abrir("auditor", EDITADA_POR_ANA)
    assert MALICIOSO in [t.value for t in leitura.text]  # leitura: st.text, nunca Markdown


def test_botoes_da_mesa_tem_nome_acessivel_unico():
    at = abrir("revisor", EDITADA_POR_ANA)
    nomes = rotulos(at)
    assert len(nomes) == len(set(nomes))
    clicar(at, "mesa_reprovar")
    nomes = rotulos(at)
    assert len(nomes) == len(set(nomes))  # "Reprovar..." na barra × "Reprovar" no diálogo
