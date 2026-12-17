"""AppTest das telas de entrada (#65): S01 Boas-vindas, S02–S03 Criar conta, S04–S07 Entrar.

Sem rede: tudo com `MOCK=1` (ClienteMock com estado em `st.session_state`). O relógio do MOCK e o
da tela são trocados com `monkeypatch`. CPFs fictícios: o exemplo do contrato e um gerado com
dígitos verificadores válidos.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import cliente_api
import httpx
import pytest
from cliente_api import ClienteMock, ErroApi
from componentes import codigo as modulo_codigo
from componentes.layout import ABAS_PORTAL, ROTULO_ACESSAR
from mapa_fluxos import TELAS_PRONTAS
from streamlit.testing.v1 import AppTest

INICIO = str(Path(__file__).resolve().parents[3] / "web" / "Inicio.py")
CADASTRO = "paginas/publico_cadastro.py"
ENTRAR = "paginas/publico_entrar.py"
CPF_NOVO = "999.412.821-37"  # gerado ao acaso com dígitos verificadores válidos (fictício)
CPF_NOVO_DIGITOS = "99941282137"
EMAIL_NOVO = "joana.exemplo@exemplo.gov.br"
EMAIL_MARIA = "maria.ficticia@exemplo.gov.br"
EMAIL_TERMOS = "termos.pendentes@exemplo.gov.br"
SENHA = ClienteMock.SENHA_FICTICIA
SENHA_NOVA = "Outra#Senha2027x"
CODIGO = ClienteMock.CODIGO_FICTICIO
CORRELACAO = "0b8f3c2e-5d1a-4c6b-9e7f-112233445566"
PREFIXO = "https://seplag-ia.exemplo.gov.br/problemas/"
MSG_503 = "Login temporariamente indisponível. Tente de novo mais tarde."
TEMPO_LIMITE = 10
TITULO_ASSISTENTE = TELAS_PRONTAS["paginas/cidadao_assistente.py"]  # S08 pronta (#66)


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 12, 18, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, segundos: int) -> None:
        self.agora += timedelta(seconds=segundos)


@pytest.fixture(autouse=True)
def relogio(monkeypatch) -> Relogio:
    monkeypatch.setenv("MOCK", "1")
    r = Relogio()
    monkeypatch.setattr(cliente_api, "_agora", r)
    monkeypatch.setattr(modulo_codigo, "agora", r)
    return r


def abrir(pagina: str | None = None) -> AppTest:
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE).run()
    if pagina:
        at.switch_page(pagina).run()
    assert not at.exception
    return at


def titulo(at: AppTest) -> str:
    return next(t.value for t in at.title)


def botao(at: AppTest, rotulo: str):
    return next(b for b in at.button if b.label == rotulo)


def textos_visiveis(at: AppTest) -> list[str]:
    """Tudo o que aparece escrito na área principal (sem valores de campos)."""
    grupos = (at.main.text, at.main.markdown, at.main.caption, at.main.error, at.main.info)
    valores = [e.value for grupo in grupos for e in grupo]
    valores += [e.value for e in at.main.success] + [e.value for e in at.main.warning]
    valores += [w.label for w in at.main.text_input] + [w.label for w in at.main.checkbox]
    return [str(v) for v in valores]


def ordem(no) -> list:
    """Elementos da árvore na ordem de leitura."""
    saida = [no]
    for filho in getattr(no, "children", {}).values():
        saida += ordem(filho)
    return saida


def indice(at: AppTest, tipo: str, condicao) -> int:
    for i, no in enumerate(ordem(at.main)):
        if getattr(no, "type", "") == tipo and condicao(no):
            return i
    raise AssertionError(f"{tipo} não encontrado")


# ------------------------------------------------------------------ S01 Boas-vindas
def test_s01_cartoes_sem_geral_e_sem_markdown_com_dado_da_api():
    # Protótipo (#124): o cartão é o botão "perguntar" com o nome do serviço; sem descrição nem tipo.
    at = abrir()
    servicos = ClienteMock().listar_servicos()
    tags = [s["tag"] for s in servicos if s["codigo"] != "GERAL"]
    perguntar = [b for b in at.main.button if b.key and b.key.startswith("bv_perguntar_")]
    assert [b.label for b in perguntar] == tags  # GERAL não vira cartão
    assert all(b.help.startswith(f"Perguntar sobre {t}") for b, t in zip(perguntar, tags, strict=True))
    textos = [t.value for t in at.main.text]
    assert not any(s["tipo_atendimento"] in textos for s in servicos)
    markdown = " ".join(m.value for m in at.main.markdown)
    assert not any(tag in markdown for tag in tags)
    # Pedido formal só depois do login, em Nova solicitação (decisão do Squad Experiência, #124).
    assert not [b for b in at.main.button if b.key and b.key.startswith("bv_pedido_")]


def test_s01_textos_fixos_perguntas_pendentes_e_privacidade():
    at = abrir()
    markdown = " ".join(m.value for m in at.main.markdown)
    # Os painéis "faz / não faz" saíram da tela (decisão do Squad Experiência, 15/12).
    assert "O que o assistente faz" not in markdown
    assert "O que ele não faz" not in markdown
    # Perguntas de exemplo ficam no Assistente (S08, #66), como no protótipo (#124).
    # "Sua privacidade" também saiu (15/12); os termos ficam no cadastro.
    assert [h.value for h in at.main.header] == ["Serviços"]
    assert not at.main.expander
    assert not at.main.get("link_button")
    moldura = {ROTULO_ACESSAR, *(rotulo for rotulo, _ in ABAS_PORTAL)}  # cabeçalho e abas (#124)
    assert [p.label for p in at.main.page_link if p.label not in moldura] == []  # entrar só no cabeçalho


def test_s01_perguntar_guarda_o_servico_e_leva_para_entrar():
    at = abrir()
    at.button(key="bv_perguntar_SEP07").click().run()
    assert not at.exception
    assert titulo(at) == "Entrar"
    assert at.session_state["intencao_pos_login"] == {"acao": "perguntar", "servico": "SEP07"}


def test_s01_nome_com_markdown_no_botao_e_escapado(monkeypatch):
    def servicos(self):
        return [
            {
                "codigo": "SEP01",
                "nome": "x",
                "tag": "[Link](http://x)",
                "tipo_atendimento": "**t**",
                "aceita_solicitacao_formal": False,
            }
        ]

    monkeypatch.setattr(ClienteMock, "listar_servicos", servicos)
    at = abrir()
    assert at.button(key="bv_perguntar_SEP01").label == "\\[Link\\]\\(http\\://x\\)"


def termos_vigentes(monkeypatch, *itens) -> None:
    monkeypatch.setattr(ClienteMock, "catalogo_termos_vigentes", lambda self: [dict(i) for i in itens])


TERMO_URL = {"tipo": "termo_uso", "versao": "2.0", "vigente_desde": "2026-12-01", "url": "https://x.br/t"}
POLITICA_PERIGOSA = {
    "tipo": "politica_privacidade",
    "versao": "$1$ <b>x</b>",
    "vigente_desde": "2026-12-01",
    "url": "javascript:alert(1)",
}


# Os links dos termos saíram da S01 (15/12) e ficam no cadastro (S03): os casos passam a valer lá.
def test_s03_links_dos_termos_vem_da_api_e_url_estranha_nao_vira_link(monkeypatch):
    termos_vigentes(monkeypatch, TERMO_URL, POLITICA_PERIGOSA)
    at = abrir("paginas/publico_cadastro.py")
    assert [b.proto.label for b in at.main.get("link_button")] == ["Ler o termo de uso (abre em outra aba)"]
    assert any("Não conseguimos carregar o texto" in c.value for c in at.main.caption)


def test_s03_termos_fora_do_ar_nao_quebra_a_tela(monkeypatch):
    def fora(self):
        raise ErroApi(0, title="Sem conexão", correlation_id=CORRELACAO)

    monkeypatch.setattr(ClienteMock, "catalogo_termos_vigentes", fora)
    at = abrir("paginas/publico_cadastro.py")
    assert any("Não conseguimos carregar o texto" in c.value for c in at.main.caption)


def servicos_com(monkeypatch, **extras) -> None:
    base = {
        "codigo": "SEP05",
        "nome": "Licenças",
        "tag": "Licenças",
        "tipo_atendimento": "Orientação",
        "aceita_solicitacao_formal": True,
    }
    monkeypatch.setattr(ClienteMock, "listar_servicos", lambda self: [{**base, **extras}])


def test_s01_descricao_do_servico_vai_escapada_na_dica_do_cartao(monkeypatch):
    servicos_com(monkeypatch, descricao="Tire **dúvidas** sobre licenças.")
    at = abrir()
    dicas = [b.help for b in at.main.button if b.key and b.key.startswith("bv_perguntar_")]
    assert any(d.endswith(". Tire \\*\\*dúvidas\\*\\* sobre licenças\\.") for d in dicas)


# ------------------------------------------------------------------ S02 Criar conta
def preencher_cadastro(at: AppTest, cpf: str = CPF_NOVO, senha: str = SENHA) -> AppTest:
    at.text_input(key="cadastro_nome").input("Joana Exemplo")
    at.text_input(key="cadastro_cpf").input(cpf)
    at.text_input(key="cadastro_email").input(EMAIL_NOVO)
    at.text_input(key="cadastro_senha").input(senha)
    at.text_input(key="cadastro_senha2").input(senha)
    at.checkbox(key="cadastro_aceite").check()
    return at.run()


def test_s02_campos_rotulos_e_autocomplete():
    at = abrir(CADASTRO)
    assert titulo(at) == "Criar conta"
    assert at.main.get("progress")[0].proto.text == "Etapa 1 de 2 · Seus dados"
    assert "Todos os campos são obrigatórios, exceto os marcados com (opcional)." in [
        m.value for m in at.main.markdown
    ]
    esperado = {
        "cadastro_nome": ("Nome completo (como está no seu documento)", "name"),
        "cadastro_cpf": ("CPF (só números ou com pontos e traço)", ""),
        "cadastro_email": ("E-mail (vamos enviar um código para confirmar)", "email"),
        "cadastro_senha": ("Senha", "new-password"),
        "cadastro_senha2": ("Repita a senha", "new-password"),
    }
    for chave, (rotulo, autocomplete) in esperado.items():
        campo = at.text_input(key=chave)
        assert (campo.label, campo.proto.autocomplete) == (rotulo, autocomplete), chave
    assert at.text_input(key="cadastro_cpf").proto.max_chars == 14
    assert not at.button(key="cadastro_enviar").disabled  # botão ativo que explica o erro


def test_s02_medidor_de_senha_com_icone_e_palavra():
    at = abrir(CADASTRO)
    at.text_input(key="cadastro_senha").input("SemNumero!").run()
    assert at.main.get("progress")[1].proto.text == "Força da senha: Média"
    criterios = next(m.value for m in at.main.markdown if "Atendido:" in m.value)
    assert ":material/close: Falta: um número" in criterios
    assert ":material/check: Atendido: 8 caracteres ou mais" in criterios
    assert "minúscula" not in criterios and "CPF" not in criterios


def test_s02_erros_no_rotulo_e_resumo_antes_do_formulario():
    at = abrir(CADASTRO)
    at.text_input(key="cadastro_cpf").input("111.111.111-11")
    at.button(key="cadastro_enviar").click().run()
    assert not at.exception
    resumo = at.main.error[0].value
    assert resumo == "Confira 5 campos: Nome completo, CPF, E-mail, Senha, Aceite dos termos."
    assert at.text_input(key="cadastro_cpf").label == (
        "CPF — erro: Este CPF não é válido. Confira os números. (só números ou com pontos e traço)"
    )
    assert at.text_input(key="cadastro_cpf").value == "111.111.111-11"  # o valor digitado fica
    assert "Erro: Este CPF não é válido. Confira os números." in " ".join(c.value for c in at.main.caption)
    assert at.checkbox(key="cadastro_aceite").label.startswith("Li e aceito o Termo de uso (versão 1\\.1)")
    assert (
        "erro: Para criar a conta, marque que leu e aceita os termos."
        in at.checkbox(key="cadastro_aceite").label
    )
    i_resumo = indice(at, "error", lambda n: n.value == resumo)
    i_nome = indice(at, "text_input", lambda n: n.key == "cadastro_nome")
    assert i_resumo < i_nome


def test_s02_s03_cadastro_completo_e_cpf_nunca_aparece_completo(relogio):
    at = preencher_cadastro(abrir(CADASTRO))
    at.button(key="cadastro_enviar").click().run()
    assert not at.exception
    assert titulo(at) == "Confirme seu e-mail"
    assert at.main.get("progress")[0].proto.text == "Etapa 2 de 2 · Código"
    tudo = " ".join(textos_visiveis(at))
    assert CPF_NOVO not in tudo and CPF_NOVO_DIGITOS not in tudo
    assert "CPF informado: ***.412.821-**" in tudo
    assert "cadastro_cpf" not in at.session_state and "cadastro_senha" not in at.session_state
    campo = at.text_input(key="cadastro_codigo")
    assert (campo.proto.max_chars, campo.proto.autocomplete) == (12, "one-time-code")
    assert campo.label == "Código de 6 dígitos (pode colar do e-mail)"
    # o horário do reenvio vem ANTES do botão, em Cuiabá (18:01 UTC = 14:01)
    assert "Você pode pedir outro código às 14:01." in [i.value for i in at.main.info]
    campo.input("123 456").run()
    at.button(key="cadastro_confirmar").click().run()
    assert titulo(at) == "Conta ativada"
    assert at.main.success[0].value == "Conta ativada. Agora é só entrar."
    # a conta nova entra com CPF e senha
    at.switch_page(ENTRAR).run()
    entrar(at, CPF_NOVO, SENHA)
    confirmar_codigo(at, CODIGO)
    assert titulo(at) == TITULO_ASSISTENTE
    assert at.session_state["sessao_usuario"]["nome_exibicao"] == "Joana"


def test_s03_codigo_errado_e_voltar_para_corrigir():
    at = preencher_cadastro(abrir(CADASTRO))
    at.button(key="cadastro_enviar").click().run()
    at.text_input(key="cadastro_codigo").input("000000").run()
    at.button(key="cadastro_confirmar").click().run()
    assert at.main.error[0].value == "Código incorreto ou vencido. Confira o e-mail ou peça um novo."
    at.button(key="cadastro_voltar").click().run()
    assert titulo(at) == "Criar conta"
    assert at.text_input(key="cadastro_nome").value == "Joana Exemplo"
    assert at.text_input(key="cadastro_email").value == EMAIL_NOVO
    assert at.text_input(key="cadastro_cpf").value == ""  # o CPF não volta para a tela


def test_s03_sem_desafio_volta_para_s02():
    at = abrir(CADASTRO)
    at.session_state["cadastro_etapa"] = "codigo"
    at.run()
    assert titulo(at) == "Criar conta"


def recusar_senha(campo: str):
    """422 da API no campo da senha (o cliente aceitou; a API é a autoridade)."""
    erros = [{"campo": campo, "mensagem": "Inclua ao menos um número."}]

    def levantar(self, *args, **kwargs):
        raise ErroApi(422, title="Dados inválidos", erros=erros, correlation_id=CORRELACAO)

    return levantar


def test_s02_422_da_api_aparece_no_campo(monkeypatch):
    monkeypatch.setattr(ClienteMock, "auth_cadastrar", recusar_senha("senha"))
    at = preencher_cadastro(abrir(CADASTRO))
    at.button(key="cadastro_enviar").click().run()
    assert at.main.error[0].value == "Confira 1 campo: Senha."
    assert "Inclua ao menos um número." in at.text_input(key="cadastro_senha").label.replace("\\", "")
    assert titulo(at) == "Criar conta"


def test_s02_status_inesperado_cai_na_mensagem_generica_sem_cpf(monkeypatch):
    def conflito(self, *args, **kwargs):  # fora do contrato do cadastro (não tem 409)
        raise ErroApi(409, title="Conflito", detail=f"CPF {CPF_NOVO} já existe", correlation_id=CORRELACAO)

    monkeypatch.setattr(ClienteMock, "auth_cadastrar", conflito)
    at = preencher_cadastro(abrir(CADASTRO))
    at.button(key="cadastro_enviar").click().run()
    assert (
        at.main.error[0].value == "Não conseguimos criar sua conta agora. Confira os dados e tente de novo."
    )
    tudo = " ".join(textos_visiveis(at))
    assert CPF_NOVO not in tudo and CPF_NOVO_DIGITOS not in tudo
    assert "já existe" not in tudo


def test_s02_versao_dos_termos_vem_da_api_e_entra_escapada(monkeypatch):
    termos_vigentes(monkeypatch, TERMO_URL, {**POLITICA_PERIGOSA, "url": "https://x.br/p"})
    enviados: list = []
    original = ClienteMock.auth_cadastrar

    def capturar(self, nome, cpf, email, senha, aceite_termos):
        enviados.append(dict(aceite_termos))
        vigente = {"termo_uso_versao": "1.1", "politica_privacidade_versao": "1.1"}  # a do MOCK
        return original(self, nome, cpf, email, senha, vigente)

    monkeypatch.setattr(ClienteMock, "auth_cadastrar", capturar)
    at = abrir(CADASTRO)
    assert at.checkbox(key="cadastro_aceite").label == (
        "Li e aceito o Termo de uso (versão 2\\.0) e a Política de privacidade "
        "(versão \\$1\\$ \\<b\\>x\\</b\\>)"
    )
    at = preencher_cadastro(at)
    at.button(key="cadastro_enviar").click().run()
    assert enviados == [{"termo_uso_versao": "2.0", "politica_privacidade_versao": "$1$ <b>x</b>"}]
    assert titulo(at) == "Confirme seu e-mail"


def test_s03_conta_ativada_limpa_o_cadastro_e_oferece_entrar_ou_criar_outra():
    at = preencher_cadastro(abrir(CADASTRO))
    at.button(key="cadastro_enviar").click().run()
    at.text_input(key="cadastro_codigo").input(CODIGO).run()
    at.button(key="cadastro_confirmar").click().run()
    assert titulo(at) == "Conta ativada"
    at.run()  # a limpeza agendada roda no começo da execução seguinte
    # só a etapa e os dois botões desta tela: nome, e-mail, desafio e CPF mascarado saíram
    restantes = {k for k in at.session_state if str(k).startswith("cadastro_")}
    assert restantes <= {"cadastro_etapa", "cadastro_ir_entrar", "cadastro_outra"}
    at.button(key="cadastro_outra").click().run()
    assert titulo(at) == "Criar conta"
    assert at.text_input(key="cadastro_nome").value == ""
    assert at.text_input(key="cadastro_email").value == ""


def test_s03_conta_ativada_botao_entrar_leva_a_s04():
    at = preencher_cadastro(abrir(CADASTRO))
    at.button(key="cadastro_enviar").click().run()
    at.text_input(key="cadastro_codigo").input(CODIGO).run()
    at.button(key="cadastro_confirmar").click().run()
    at.button(key="cadastro_ir_entrar").click().run()
    assert titulo(at) == "Entrar"
    assert "cadastro_etapa" not in at.session_state


def test_s02_erro_tecnico_mostra_codigo_para_suporte(monkeypatch):
    def fora(self, *args, **kwargs):
        raise ErroApi(0, title="Sem conexão", correlation_id=CORRELACAO)

    monkeypatch.setattr(ClienteMock, "auth_cadastrar", fora)
    at = preencher_cadastro(abrir(CADASTRO))
    at.button(key="cadastro_enviar").click().run()
    assert at.main.error[0].value.startswith("Não conseguimos falar com o servidor agora.")
    assert "Código para suporte: 0b8f3c2e. Informe este código à equipe do projeto." in [
        c.value for c in at.main.caption
    ]


def test_s02_cpf_ja_cadastrado_segue_para_s03_sem_enumeracao():
    at = preencher_cadastro(abrir(CADASTRO), cpf="999.230.123-60")
    at.button(key="cadastro_enviar").click().run()
    assert titulo(at) == "Confirme seu e-mail"  # mesma resposta de quem não tem conta


# ------------------------------------------------------------------ S04 Entrar e S05 código
def entrar(at: AppTest, login: str, senha: str) -> AppTest:
    at.text_input(key="entrar_login").input(login)
    at.text_input(key="entrar_senha").input(senha)
    botao(at, "Entrar").click().run()
    assert not at.exception
    return at


def confirmar_codigo(at: AppTest, codigo: str) -> AppTest:
    at.text_input(key="entrar_codigo").input(codigo)
    at.button(key="entrar_confirmar").click().run()
    assert not at.exception
    return at


def test_s04_campos_e_autocomplete():
    at = abrir(ENTRAR)
    assert titulo(at) == "Entrar"
    assert at.text_input(key="entrar_login").proto.autocomplete == "username"
    assert at.text_input(key="entrar_senha").proto.autocomplete == "current-password"
    assert "Ainda não tem conta? Criar conta" in [p.label for p in at.main.page_link]


def test_s04_campos_vazios_mostram_erro_no_rotulo():
    at = entrar(abrir(ENTRAR), "", "")
    assert at.main.error[0].value == "Confira 2 campos: CPF ou e-mail, Senha."
    assert at.text_input(key="entrar_login").label == "CPF ou e-mail — erro: Digite seu CPF ou e-mail."


def test_s04_senha_errada_401_limpa_a_senha_e_429_depois():
    at = entrar(abrir(ENTRAR), EMAIL_MARIA, "errada")
    assert at.main.error[0].value == "CPF/e-mail ou senha incorretos."
    assert at.text_input(key="entrar_senha").value == ""
    assert at.text_input(key="entrar_login").value == EMAIL_MARIA
    for _ in range(ClienteMock.TENTATIVAS_LOGIN - 1):
        entrar(at, EMAIL_MARIA, "errada")
    entrar(at, EMAIL_MARIA, SENHA)
    assert at.main.warning[0].value == "Muitas tentativas seguidas. Tente de novo em 60 segundos."
    assert not botao(at, "Entrar").disabled


def test_s05_login_com_2fa_leva_a_pagina_inicial():
    at = entrar(abrir(ENTRAR), EMAIL_MARIA, SENHA)
    assert titulo(at) == "Digite o código de verificação"
    assert "Enviamos um código de 6 dígitos para m***@exemplo.gov.br. Ele vale por 10 minutos." in [
        t.value for t in at.main.text
    ]
    assert at.text_input(key="entrar_codigo").proto.autocomplete == "one-time-code"
    confirmar_codigo(at, "123-456")
    assert titulo(at) == TITULO_ASSISTENTE
    assert at.success[0].value == "Você entrou na sua conta."
    assert at.session_state["sessao_tokens"]["token_type"] == "Bearer"
    assert not any(str(k).startswith("entrar_") for k in at.session_state)  # nada fica para trás


def test_s05_codigo_errado_e_cinco_erros_sem_chamar_a_api(monkeypatch):
    at = entrar(abrir(ENTRAR), EMAIL_MARIA, SENHA)
    confirmar_codigo(at, "000000")
    assert at.main.error[0].value == "Código incorreto. Confira o e-mail e tente de novo."
    assert at.text_input(key="entrar_codigo").value == ""
    for _ in range(4):
        confirmar_codigo(at, "000000")
    assert at.main.error[0].value == "Você errou o código 5 vezes. Peça um novo código."
    chamadas: list[str] = []
    monkeypatch.setattr(ClienteMock, "auth_verificar_2fa", lambda *a: chamadas.append("x"))
    confirmar_codigo(at, CODIGO)
    assert chamadas == []
    assert at.main.error[0].value == "Você errou o código 5 vezes. Peça um novo código."


def test_s05_formato_do_codigo_no_rotulo():
    at = confirmar_codigo(entrar(abrir(ENTRAR), EMAIL_MARIA, SENHA), "12")
    assert at.text_input(key="entrar_codigo").label.startswith(
        "Código de 6 dígitos — erro: Digite os 6 números"
    )


def test_s05_reenvio_antes_da_hora_so_avisa_e_depois_reenvia(monkeypatch, relogio):
    at = entrar(abrir(ENTRAR), EMAIL_MARIA, SENHA)
    assert "Você pode pedir outro código às 14:01." in [i.value for i in at.main.info]
    original = ClienteMock.auth_reenviar_codigo
    chamadas: list[str] = []

    def espiar(self, desafio_id):
        chamadas.append(desafio_id)
        return original(self, desafio_id)

    monkeypatch.setattr(ClienteMock, "auth_reenviar_codigo", espiar)
    at.button(key="entrar_reenviar").click().run()
    assert chamadas == []
    assert at.main.info[0].value == "Ainda não dá para pedir outro código. Você pode pedir às 14:01."
    relogio.avancar(60)
    at.run()
    assert "Se o código não chegou, você pode pedir outro." in [i.value for i in at.main.info]
    at.button(key="entrar_reenviar").click().run()
    assert len(chamadas) == 1
    assert at.main.success[0].value.startswith("Se o pedido for válido, enviamos um novo código.")
    assert "Você pode pedir outro código às 14:02." in [i.value for i in at.main.info]


def test_s05_reenvio_429_da_api(monkeypatch, relogio):
    def limite(self, desafio_id):
        raise ErroApi(429, title="Muitas", retry_after=30, correlation_id=CORRELACAO)

    monkeypatch.setattr(ClienteMock, "auth_reenviar_codigo", limite)
    at = entrar(abrir(ENTRAR), EMAIL_MARIA, SENHA)
    relogio.avancar(60)
    at.button(key="entrar_reenviar").click().run()
    assert at.main.warning[0].value == "Muitas tentativas seguidas. Tente de novo em 30 segundos."


def test_s05_entrar_com_outra_conta_volta_para_s04():
    at = entrar(abrir(ENTRAR), EMAIL_MARIA, SENHA)
    at.button(key="entrar_outra_conta").click().run()
    assert titulo(at) == "Entrar"


def test_s04_etapa_concluido_sem_2fa(monkeypatch):
    def sem_2fa(self, login, senha):
        return {"etapa": "concluido", "tokens": ClienteMock.entrar_como("solicitante")}

    monkeypatch.setattr(ClienteMock, "auth_login", sem_2fa)
    at = entrar(abrir(ENTRAR), EMAIL_MARIA, SENHA)
    assert titulo(at) == TITULO_ASSISTENTE


def test_s04_erro_tecnico_com_codigo_para_suporte(monkeypatch):
    def fora(self, login, senha):
        raise ErroApi(503, title="Fora", correlation_id=CORRELACAO)

    monkeypatch.setattr(ClienteMock, "auth_login", fora)
    at = entrar(abrir(ENTRAR), EMAIL_MARIA, SENHA)
    assert at.main.error[0].value.startswith("Não conseguimos falar com o servidor agora.")
    assert "Código para suporte: 0b8f3c2e. Informe este código à equipe do projeto." in [
        c.value for c in at.main.caption
    ]


# ------------------------------------------------------------------ S06 Recuperar senha
def test_s06_recuperar_senha_e_entrar_com_a_nova(relogio):
    at = abrir(ENTRAR)
    at.button(key="entrar_esqueci").click().run()
    assert titulo(at) == "Recuperar senha"
    at.button(key="recuperar_enviar").click().run()
    assert at.text_input(key="recuperar_login").label == "CPF ou e-mail — erro: Digite seu CPF ou e-mail."
    at.text_input(key="recuperar_login").input(EMAIL_MARIA)
    at.button(key="recuperar_enviar").click().run()
    assert titulo(at) == "Crie uma nova senha"
    assert any("Se houver uma conta com esses dados" in m.value for m in at.main.markdown)
    assert at.text_input(key="recuperar_senha").proto.autocomplete == "new-password"
    at.text_input(key="recuperar_codigo").input("000000")
    at.text_input(key="recuperar_senha").input(SENHA_NOVA)
    at.text_input(key="recuperar_senha2").input(SENHA_NOVA)
    at.button(key="recuperar_salvar").click().run()
    assert at.main.error[0].value == "Código incorreto ou vencido. Confira o e-mail ou peça um novo."
    at.text_input(key="recuperar_codigo").input(CODIGO)
    at.text_input(key="recuperar_senha2").input("diferente")
    at.button(key="recuperar_salvar").click().run()
    assert at.main.error[0].value == "Confira 1 campo: Repita a nova senha."
    at.text_input(key="recuperar_senha2").input(SENHA_NOVA)
    at.button(key="recuperar_salvar").click().run()
    assert titulo(at) == "Entrar"
    assert at.main.success[0].value.startswith(
        "Senha alterada. Por segurança, encerramos todas as suas sessões."
    )
    confirmar_codigo(entrar(at, EMAIL_MARIA, SENHA_NOVA), CODIGO)
    assert titulo(at) == TITULO_ASSISTENTE


def test_s06_422_da_api_aparece_no_campo(monkeypatch):
    monkeypatch.setattr(ClienteMock, "auth_redefinir_senha", recusar_senha("nova_senha"))
    at = abrir(ENTRAR)
    at.button(key="entrar_esqueci").click().run()
    at.text_input(key="recuperar_login").input(EMAIL_MARIA)
    at.button(key="recuperar_enviar").click().run()
    at.text_input(key="recuperar_codigo").input(CODIGO)
    at.text_input(key="recuperar_senha").input(SENHA_NOVA)
    at.text_input(key="recuperar_senha2").input(SENHA_NOVA)
    at.button(key="recuperar_salvar").click().run()
    assert "Inclua ao menos um número." in at.text_input(key="recuperar_senha").label.replace("\\", "")


# ------------------------------------------------------------------ S07 Aceite dos termos
def entrar_com_aceite_pendente() -> AppTest:
    return confirmar_codigo(entrar(abrir(ENTRAR), EMAIL_TERMOS, SENHA), CODIGO)


def test_s07_aceite_pendente_e_o_unico_destino():
    at = entrar_com_aceite_pendente()
    assert titulo(at) == "Termos atualizados"
    assert [p.value for p in at.sidebar.page_link] == []  # sem menu
    assert at.main.button(key="botao_sair").label == "Sair da conta"  # no cabeçalho (#124)
    for pagina in ("paginas/cidadao_assistente.py", "paginas/cidadao_solicitacoes.py"):
        at.switch_page(pagina).run()
        assert not at.exception
        assert titulo(at) == "Termos atualizados", pagina
    assert [t.value for t in at.main.text][:1] == ["Termo de uso — versão 1.1"]
    rotulos = [c.label for c in at.main.checkbox]
    assert rotulos == [
        "Li e aceito o termo de uso, versão 1\\.1.",
        "Li e aceito a política de privacidade, versão 1\\.1.",
    ]


def test_s07_botao_ativo_explica_e_aceite_leva_a_pagina_inicial():
    at = entrar_com_aceite_pendente()
    assert not at.button(key="aceite_enviar").disabled
    at.button(key="aceite_enviar").click().run()
    assert at.main.error[0].value == "Marque os dois itens para continuar."
    assert at.main.error[1].value == "Confira 2 campos: Termo de uso, Política de privacidade."
    assert "erro: marque para continuar" in at.checkbox(key="aceite_termo_uso").label
    at.checkbox(key="aceite_termo_uso").check()
    at.checkbox(key="aceite_politica_privacidade").check()
    at.button(key="aceite_enviar").click().run()
    assert not at.exception
    assert titulo(at) == TITULO_ASSISTENTE
    assert at.success[0].value == "Aceite registrado. Você já pode usar o assistente."
    assert "Assistente virtual" in [p.value for p in at.sidebar.page_link]


def test_s07_conflito_409_rele_as_versoes(monkeypatch):
    def conflito(self, aceite):
        raise ErroApi(409, title="Conflito", correlation_id=CORRELACAO)

    monkeypatch.setattr(ClienteMock, "titular_aceitar_termos", conflito)
    at = entrar_com_aceite_pendente()
    at.checkbox(key="aceite_termo_uso").check()
    at.checkbox(key="aceite_politica_privacidade").check()
    at.button(key="aceite_enviar").click().run()
    assert at.main.info[0].value.startswith("Os termos mudaram enquanto você lia.")
    assert at.checkbox(key="aceite_termo_uso").value is False
    assert titulo(at) == "Termos atualizados"


def test_s07_um_so_documento_pendente_usa_a_versao_vigente_do_outro(monkeypatch):
    enviados: list = []
    original = ClienteMock.titular_aceitar_termos

    def capturar(self, aceite):
        enviados.append(dict(aceite))
        return original(self, aceite)

    monkeypatch.setattr(ClienteMock, "titular_aceitar_termos", capturar)
    at = AppTest.from_file(INICIO, default_timeout=TEMPO_LIMITE)
    tokens = ClienteMock.entrar_como("solicitante")
    usuario = ClienteMock(tokens).auth_eu()
    usuario["aceites_pendentes"] = [{"tipo": "termo_uso", "versao_vigente": "1.1"}]
    at.session_state["sessao_tokens"] = tokens
    at.session_state["sessao_usuario"] = usuario
    at.run()
    assert titulo(at) == "Termos atualizados"
    assert len(at.main.checkbox) == 1
    at.button(key="aceite_enviar").click().run()
    assert at.main.error[0].value == "Marque o item para continuar."
    at.checkbox(key="aceite_termo_uso").check()
    at.button(key="aceite_enviar").click().run()
    assert enviados == [{"termo_uso_versao": "1.1", "politica_privacidade_versao": "1.1"}]
    assert titulo(at) == TITULO_ASSISTENTE


def test_sair_durante_o_aceite_limpa_a_sessao():
    at = entrar_com_aceite_pendente()
    at.button(key="botao_sair").click().run()
    assert "sessao_usuario" not in at.session_state
    assert titulo(at) == "Tire suas dúvidas sobre serviços da SEPLAG-MT"


# ------------------------------------------------------------------ S06: minimização (LGPD)
def test_s06_voltar_para_entrar_apaga_identificacao_e_desafio():
    at = abrir(ENTRAR)
    at.button(key="entrar_esqueci").click().run()
    at.text_input(key="recuperar_login").input(EMAIL_MARIA)
    at.button(key="recuperar_enviar").click().run()
    assert "entrar_identificacao" not in at.session_state  # o login não fica guardado (#259)
    at.button(key="recuperar_voltar2").click().run()
    assert titulo(at) == "Entrar"
    for chave in ("entrar_identificacao", "entrar_desafio", "entrar_tentativas"):
        assert chave not in at.session_state, chave


# ------------------------------------------------------------------ 503 nas telas de entrada
def indisponivel(caminho: str):
    def levantar(self, *args, **kwargs):
        raise ErroApi(
            503,
            type=f"{PREFIXO}servico-indisponivel",
            title="Serviço indisponível",
            correlation_id=CORRELACAO,
            caminho=caminho,
        )

    return levantar


def ir_ao_codigo_do_cadastro(at: AppTest) -> AppTest:
    preencher_cadastro(at).button(key="cadastro_enviar").click().run()
    return at.text_input(key="cadastro_codigo").input(CODIGO).run()


def ir_a_recuperacao(at: AppTest) -> AppTest:
    at.button(key="entrar_esqueci").click().run()
    return at.text_input(key="recuperar_login").input(EMAIL_MARIA).run()


def ir_a_nova_senha(at: AppTest) -> AppTest:
    ir_a_recuperacao(at).button(key="recuperar_enviar").click().run()
    at.text_input(key="recuperar_codigo").input(CODIGO)
    at.text_input(key="recuperar_senha").input(SENHA_NOVA)
    return at.text_input(key="recuperar_senha2").input(SENHA_NOVA).run()


@pytest.mark.parametrize(
    ("tela", "metodo", "caminho", "preparar", "clicar"),
    [
        ("S02", "auth_cadastrar", "/v1/auth/cadastro", lambda at: preencher_cadastro(at), "cadastro_enviar"),
        (
            "S03",
            "auth_confirmar_email",
            "/v1/auth/confirmar-email",
            ir_ao_codigo_do_cadastro,
            "cadastro_confirmar",
        ),
        ("S04", "auth_login", "/v1/auth/login", None, None),
        ("S05", "auth_verificar_2fa", "/v1/auth/2fa", None, None),
        (
            "S06",
            "auth_iniciar_recuperacao_senha",
            "/v1/auth/senha/recuperacao",
            ir_a_recuperacao,
            "recuperar_enviar",
        ),
        ("S06b", "auth_redefinir_senha", "/v1/auth/senha/redefinicao", ir_a_nova_senha, "recuperar_salvar"),
        ("S07", "titular_aceitar_termos", "/v1/meus-dados/consentimentos", None, None),
    ],
)
def test_503_servico_indisponivel_mostra_login_indisponivel(
    monkeypatch, tela, metodo, caminho, preparar, clicar
):
    monkeypatch.setattr(ClienteMock, metodo, indisponivel(caminho))
    if tela == "S04":
        at = entrar(abrir(ENTRAR), EMAIL_MARIA, SENHA)
    elif tela == "S05":
        at = confirmar_codigo(entrar(abrir(ENTRAR), EMAIL_MARIA, SENHA), CODIGO)
    elif tela == "S07":
        at = entrar_com_aceite_pendente()
        at.checkbox(key="aceite_termo_uso").check()
        at.checkbox(key="aceite_politica_privacidade").check()
        at.button(key="aceite_enviar").click().run()
    else:
        at = preparar(abrir(CADASTRO if tela.startswith(("S02", "S03")) else ENTRAR))
        at.button(key=clicar).click().run()
    assert not at.exception
    assert at.main.error[0].value == MSG_503, tela
    assert "Código para suporte: 0b8f3c2e. Informe este código à equipe do projeto." in [
        c.value for c in at.main.caption
    ]


# ------------------------------------------------------------------ S07: POST e GET separados
def test_s07_aceite_registrado_mas_sessao_nao_rele_explica_sem_repetir_o_erro(monkeypatch):
    at = entrar_com_aceite_pendente()

    def fora(self):
        raise ErroApi(0, title="Sem conexão", correlation_id=CORRELACAO)

    monkeypatch.setattr(ClienteMock, "auth_eu", fora)
    at.checkbox(key="aceite_termo_uso").check()
    at.checkbox(key="aceite_politica_privacidade").check()
    at.button(key="aceite_enviar").click().run()
    assert not at.exception
    assert titulo(at) == "Termos atualizados"
    assert at.main.error[0].value == "Não conseguimos falar com o servidor agora. Tente de novo em instantes."
    assert "Código para suporte: 0b8f3c2e. Informe este código à equipe do projeto." in [
        c.value for c in at.main.caption
    ]


# ------------------------------------------------------------------ sem MOCK: nada fictício na tela
def test_sem_mock_senha_e_codigo_ficticios_nunca_aparecem(monkeypatch):
    monkeypatch.delenv("MOCK", raising=False)
    monkeypatch.setenv("API_URL", "http://127.0.0.1:9")

    def sem_conexao(self, pedido):  # API fora do ar, sem rede de verdade: as telas mostram o erro
        raise httpx.ConnectError("sem conexão", request=pedido)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", sem_conexao)
    for pagina in (None, CADASTRO, ENTRAR):
        at = abrir(pagina)
        tudo = " ".join(textos_visiveis(at) + [b.label for b in at.button])
        assert ClienteMock.SENHA_FICTICIA not in tudo, pagina
        assert ClienteMock.CODIGO_FICTICIO not in tudo, pagina
        assert "Entrar como (MOCK)" not in [s.label for s in at.selectbox]
