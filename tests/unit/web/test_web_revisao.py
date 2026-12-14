"""Regras puras da mesa de revisão completa (`web/componentes/revisao.py`, #69). Sem Streamlit."""

import pytest
from cliente_api import ClienteMock
from componentes.revisao import (
    APROVAR,
    CODIGOS_COMPLEMENTACAO,
    COMPLEMENTAR,
    CORRIGIR,
    MSG_JUSTIFICATIVA_CURTA,
    MSG_JUSTIFICATIVA_LONGA,
    MSG_MOTIVO_CPF_CURTO,
    MSG_PENDENCIA_SEM_DETALHE,
    MSG_SEM_PENDENCIA,
    REGERAR,
    REPROCESSAR,
    REPROVAR,
    SEM_QUEBRA_FINAL,
    SUCESSO,
    acoes_disponiveis,
    campos_alterados,
    contar_linhas,
    diff_texto,
    erro_justificativa,
    erro_motivo_cpf,
    frase_campos,
    frase_contagem,
    linhas_versoes,
    mensagens_422,
    montar_edicao,
    montar_pendencias,
    pode_editar,
    texto_execucao,
)
from componentes.texto import escapar_markdown

EDITA = {"fila:ver", "minuta:editar"}
APROVA = {"fila:ver", "minuta:aprovar"}
AMBOS = EDITA | APROVA
MALICIOSO = "[x](https://exemplo.invalid) <b>:red[y]</b>"


@pytest.mark.parametrize(
    ("situacao", "permissoes", "esperado"),
    [
        ("aguardando_revisao", AMBOS, [APROVAR, REPROVAR, CORRIGIR, COMPLEMENTAR]),
        ("aguardando_revisao", APROVA, [APROVAR, REPROVAR, CORRIGIR]),
        ("aguardando_revisao", EDITA, [COMPLEMENTAR]),
        ("aguardando_revisao", {"fila:ver"}, []),
        ("em_correcao", EDITA, [REGERAR]),
        ("em_correcao", APROVA, []),
        ("erro_processamento", EDITA, [REPROCESSAR]),
        ("aguardando_complementacao", AMBOS, []),
        ("em_processamento", AMBOS, []),
        ("respondida", AMBOS, []),
    ],
)
def test_acoes_pela_situacao_e_permissao(situacao, permissoes, esperado):
    assert acoes_disponiveis(situacao, permissoes) == esperado


@pytest.mark.parametrize("situacao", ["em_correcao", "erro_processamento"])
def test_sem_reprocessamento_na_api_nao_ha_regerar_nem_tentar_de_novo(situacao):
    assert acoes_disponiveis(situacao, AMBOS, reprocessamento=False) == []


def test_aprovar_aparece_mesmo_para_o_ultimo_editor():
    # Quem decide o "desabilitado" é `pode_aprovar` da API (RN10), não a lista de ações.
    assert APROVAR in acoes_disponiveis("aguardando_revisao", AMBOS)


@pytest.mark.parametrize(
    ("situacao", "permissoes", "esperado"),
    [
        ("aguardando_revisao", EDITA, True),
        ("em_correcao", EDITA, True),
        ("aguardando_revisao", APROVA, False),
        ("aguardando_complementacao", EDITA, False),
        ("respondida", AMBOS, False),
    ],
)
def test_pode_editar(situacao, permissoes, esperado):
    assert pode_editar(situacao, permissoes) is esperado


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        (None, MSG_JUSTIFICATIVA_CURTA),
        ("", MSG_JUSTIFICATIVA_CURTA),
        ("  abcd  ", MSG_JUSTIFICATIVA_CURTA),
        ("abcde", None),
        ("x" * 2000, None),
        ("x" * 2001, MSG_JUSTIFICATIVA_LONGA),
    ],
)
def test_justificativa_de_5_a_2000(texto, esperado):
    assert erro_justificativa(texto) == esperado


def test_motivo_do_cpf_de_10_a_500():
    assert erro_motivo_cpf("  123456789  ") == MSG_MOTIVO_CPF_CURTO
    assert erro_motivo_cpf("1234567890") is None
    assert erro_motivo_cpf("x" * 501) == "Use até 500 caracteres."


def test_montar_edicao():
    corpo = montar_edicao(3, "Texto\n", True, "  tom  ")
    assert corpo == {
        "versao_base": 3,
        "minuta_resposta": "Texto\n",  # vai como a pessoa escreveu
        "campos_publicos": ["protocolo", "categoria", "minuta_resposta", "fontes", "pendencias"],
        "comentario": "tom",
    }
    assert "comentario" not in montar_edicao(1, "a", False, "   ")
    assert "pendencias" not in montar_edicao(1, "a", False, None)["campos_publicos"]


def test_montar_pendencias():
    assert montar_pendencias([]) == ([], MSG_SEM_PENDENCIA)
    pendencias, erro = montar_pendencias([("DOC_AUSENTE", "  Envie o RG fictício. "), ("OUTRO", " ")])
    assert erro == MSG_PENDENCIA_SEM_DETALHE
    assert pendencias[0] == {"codigo": "DOC_AUSENTE", "descricao": "Envie o RG fictício."}
    assert montar_pendencias([("OUTRO", "ok")]) == ([{"codigo": "OUTRO", "descricao": "ok"}], None)


def test_tipos_de_complementacao_sao_os_que_o_mock_e_o_contrato_aceitam():
    assert set(CODIGOS_COMPLEMENTACAO) == set(ClienteMock._CODIGOS_PEDIDOS)
    assert "FUNDAMENTACAO_INSUFICIENTE" not in CODIGOS_COMPLEMENTACAO  # interna: não vai ao solicitante


def test_diff_texto_e_contagem():
    diff = diff_texto("a\nb\nc\n", "a\nB\nc\nd\n", 1, 2)
    assert diff.splitlines()[:2] == ["--- versão 1", "+++ versão 2"]
    assert contar_linhas(diff) == (2, 1)
    assert diff_texto("igual", "igual", 1, 2) == ""
    assert contar_linhas("") == (0, 0) and contar_linhas(None) == (0, 0)


@pytest.mark.parametrize(
    ("adicionadas", "removidas", "esperado"),
    [
        (1, 1, "1 linha adicionada, 1 removida"),
        (3, 0, "3 linhas adicionadas, 0 removidas"),
        (0, 2, "0 linhas adicionadas, 2 removidas"),
    ],
)
def test_frase_contagem(adicionadas, removidas, esperado):
    assert frase_contagem(adicionadas, removidas) == esperado


def test_campos_alterados_ignora_os_que_mudam_sempre():
    antes = {"versao": 1, "situacao": "a", "minuta_resposta": "x", "fontes": [], "velho": 1}
    depois = {"versao": 2, "situacao": "b", "minuta_resposta": "y", "fontes": [], "novo": 1}
    assert campos_alterados(antes, depois) == [
        {"campo": "minuta_resposta", "tipo": "alterado"},
        {"campo": "novo", "tipo": "adicionado"},
        {"campo": "velho", "tipo": "removido"},
    ]


def test_frase_campos_escapa():
    assert frase_campos([]) == "Nenhum campo do dicionário mudou."
    frase = frase_campos([{"campo": MALICIOSO, "tipo": "alterado"}])
    assert frase == f"Campos alterados: {escapar_markdown(MALICIOSO)} (alterado)"


def test_linhas_versoes_escapa_e_traduz():
    linhas = linhas_versoes(
        [
            {
                "versao": 1,
                "origem": "ia",
                "editado_por": None,
                "criada_em": "2026-12-02T13:22:00Z",
                "situacao": "aguardando_revisao",
            },
            {
                "versao": 2,
                "origem": MALICIOSO,
                "editado_por": MALICIOSO,
                "criada_em": "2026-12-03T10:00:00Z",
                "situacao": "em_correcao",
            },
        ]
    )
    assert linhas[0]["Origem"] == "Gerada pela IA" and linhas[0]["Editado por"] == "—"
    assert linhas[1]["Origem"] == escapar_markdown(MALICIOSO)
    assert linhas[1]["Editado por"] == escapar_markdown(MALICIOSO)
    assert list(linhas[0]) == ["Versão", "Origem", "Editado por", "Criada em", "Situação"]


def test_texto_execucao():
    assert texto_execucao(None) is None and texto_execucao({}) is None
    assert texto_execucao({"modelo": MALICIOSO, "prompt_versao": "v2"}) == (
        f"Modelo: {escapar_markdown(MALICIOSO)} · Prompt: v2"
    )


def test_mensagens_422():
    erros = [{"campo": "a", "mensagem": MALICIOSO}, {"campo": "b", "mensagem": MALICIOSO}, {"campo": "c"}]
    assert mensagens_422(erros, "padrão") == escapar_markdown(MALICIOSO)
    assert mensagens_422(None, "Dados inválidos.") == escapar_markdown("Dados inválidos.")


def test_todas_as_acoes_tem_mensagem_de_sucesso():
    assert set(SUCESSO) == {APROVAR, REPROVAR, CORRIGIR, COMPLEMENTAR, REGERAR, REPROCESSAR}


def test_contar_linhas_so_pula_o_cabecalho():
    diff = diff_texto("a\n-- lista antiga\n", "a\n++ lista nova\n", 1, 2)
    assert diff.splitlines()[-2:] == ["--- lista antiga", "+++ lista nova"]
    assert contar_linhas(diff) == (1, 1)
    assert contar_linhas("@@ -1 +1 @@\n-x\n+y") == (1, 1)  # sem cabeçalho, nada é pulado


def test_diff_mostra_diferenca_so_de_quebra_de_linha_final():
    diff = diff_texto("Texto FICTÍCIO", "Texto FICTÍCIO\n", 1, 2)
    assert diff  # nunca "mesmo texto" quando o campo mudou
    assert SEM_QUEBRA_FINAL in diff.splitlines()
    assert contar_linhas(diff) == (1, 1)
    assert diff_texto("x\n", "x\n", 1, 2) == ""
