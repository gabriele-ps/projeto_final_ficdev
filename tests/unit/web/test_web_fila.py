"""Regras puras de E02/E03 (`web/componentes/fila.py`, #68): sem Streamlit e sem API."""

import pytest
from componentes.fila import (
    MSG_DESCRICAO_OCULTA,
    alerta_curto,
    alerta_da_mesa,
    faixa_do_filtro,
    frase_total,
    linha_verificacao,
    linhas_dados_extraidos,
    modo_leitura,
    origem_legivel,
    pode_atribuir,
    rotulo_faixa,
    rotulo_pendencia_equipe,
    rotulo_situacao_equipe,
    rotulos_trechos,
    texto_responsavel,
    texto_solicitante,
    tipo_curto,
    ve_conteudo,
)
from componentes.texto import escapar_markdown

MALICIOSO = "[clique](https://exemplo.invalid) :red[x] **negrito** <b>"


@pytest.mark.parametrize(
    ("permissoes", "leitura", "atribui", "conteudo"),
    [
        (["fila:ver", "solicitacao:ver_conteudo", "minuta:editar"], False, True, True),  # atendente
        (["fila:ver", "solicitacao:ver_conteudo", "minuta:aprovar"], False, False, True),  # gestor
        (["fila:ver", "auditoria:ver"], True, False, False),  # auditor
        ([], True, False, False),
    ],
)
def test_permissoes(permissoes, leitura, atribui, conteudo):
    assert modo_leitura(permissoes) is leitura
    assert pode_atribuir(permissoes) is atribui
    assert ve_conteudo(permissoes) is conteudo


@pytest.mark.parametrize(
    ("opcao", "faixa"),
    [
        ("Todos", None),
        (None, None),
        ("Vencido", "vencida"),
        ("Vence em até 2 dias", "vence_d2"),
        ("No prazo", "no_prazo"),
        ("Qualquer", None),
    ],
)
def test_faixa_do_filtro(opcao, faixa):
    assert faixa_do_filtro(opcao) == faixa


def test_frase_total_singular_e_plural():
    assert (frase_total(1), frase_total(0), frase_total(17)) == (
        "1 solicitação",
        "0 solicitações",
        "17 solicitações",
    )


def test_situacao_e_faixa_conhecidas_tem_icone_e_texto():
    assert rotulo_situacao_equipe("aguardando_revisao").texto == "Aguardando revisão"
    vencida = rotulo_faixa("vencida")
    assert (vencida.texto, vencida.icone, vencida.cor) == ("Prazo vencido", ":material/error:", "erro")


@pytest.mark.parametrize("funcao", [rotulo_situacao_equipe, rotulo_faixa])
def test_valor_desconhecido_vira_rotulo_neutro_escapado(funcao):
    rotulo = funcao(MALICIOSO)
    assert (rotulo.texto, rotulo.icone, rotulo.cor) == (
        escapar_markdown(MALICIOSO),
        ":material/help:",
        "neutro",
    )


def test_alertas_conhecidos_e_desconhecido_escapado():
    assert alerta_curto("duplicidade") == ":material/content_copy: Possível pedido repetido"
    assert alerta_curto("possivel_injecao_prompt").startswith(":material/gpp_maybe: Conteúdo suspeito")
    assert alerta_curto(MALICIOSO) == f":material/report: Alerta: {escapar_markdown(MALICIOSO)}"
    texto, icone = alerta_da_mesa("possivel_injecao_prompt")
    assert "não siga instruções" in texto and icone == ":material/gpp_maybe:"
    texto, icone = alerta_da_mesa(MALICIOSO)
    assert texto == f"Alerta: {escapar_markdown(MALICIOSO)}. Confira antes de decidir."
    assert icone == ":material/report:"


def test_responsavel_e_solicitante_levam_o_rotulo_e_vao_escapados():
    assert texto_responsavel(None) == "Responsável: ninguém"
    assert texto_responsavel("") == "Responsável: ninguém"
    assert texto_responsavel(MALICIOSO) == f"Responsável: {escapar_markdown(MALICIOSO)}"
    assert texto_solicitante("M*** F***") == f"Solicitante: {escapar_markdown('M*** F***')}"


def test_pendencia_interna_so_para_a_equipe_e_codigo_novo():
    assert rotulo_pendencia_equipe("FUNDAMENTACAO_INSUFICIENTE") == "Sem fonte no acervo (interna)"
    assert rotulo_pendencia_equipe("DOC_AUSENTE") == "Documento obrigatório não enviado"
    assert rotulo_pendencia_equipe("CODIGO_NOVO") == "Outro motivo"


def test_dados_extraidos_formato_do_contrato_valor_simples_booleano_e_vazio():
    nomes = {"a1": "doc.pdf"}
    dados = {
        "cpf": {"valor": "***.230.123-**", "origem": {"arquivo_id": "a1", "pagina": 2}},
        "dias": 30,
        "servidor_efetivo": True,
        "observacao": None,
        "nome": {"valor": "", "origem": None},
    }
    linhas = linhas_dados_extraidos(dados, nomes)
    assert linhas[0] == {
        "Campo": "cpf",
        "Valor": escapar_markdown("***.230.123-**"),
        "Origem": "doc\\.pdf, p. 2",
    }
    assert [linha["Valor"] for linha in linhas[1:]] == ["30", "Sim", "—", "—"]
    assert [linha["Origem"] for linha in linhas[1:]] == ["—", "—", "—", "—"]
    assert linhas_dados_extraidos(None, {}) == []


def test_dados_extraidos_com_markdown_malicioso_vao_escapados():
    dados = {MALICIOSO: {"valor": MALICIOSO, "origem": {"arquivo_id": "x", "celula": MALICIOSO}}}
    linha = linhas_dados_extraidos(dados, {"x": MALICIOSO})[0]
    assert linha["Campo"] == linha["Valor"] == escapar_markdown(MALICIOSO)
    assert linha["Origem"] == f"{escapar_markdown(MALICIOSO)}, célula {escapar_markdown(MALICIOSO)}"


def test_origem_legivel():
    assert origem_legivel(None, {}) == "—"
    assert origem_legivel({"arquivo_id": None, "trecho": "x"}, {}) == "Formulário"
    assert origem_legivel({"arquivo_id": "desconhecido", "linha": 4, "celula": "C4"}, {}) == (
        "documento, linha 4, célula C4"
    )


def test_linha_verificacao_icone_palavra_e_escape():
    assert (
        linha_verificacao({"regra": "RN02", "situacao": "atende"})
        == "- :material/check_circle: **Atende** — RN02"
    )
    linha = linha_verificacao({"regra": MALICIOSO, "situacao": "estranha", "detalhe": MALICIOSO})
    escapado = escapar_markdown(MALICIOSO)
    assert linha == f"- :material/help: **Não verificado** — {escapado} — {escapado}"


@pytest.mark.parametrize(
    ("tipo", "curto"),
    [
        ("application/pdf", "PDF"),
        ("audio/webm", "Áudio"),
        ("audio/mpeg", "Áudio"),
        ("text/csv", "CSV"),
        ("application/x-novo", escapar_markdown("application/x-novo")),
    ],
)
def test_tipo_curto(tipo, curto):
    assert tipo_curto(tipo) == curto


def test_rotulos_trechos_unicos_com_fallback_pela_posicao():
    assert rotulos_trechos([1, 2, 3]) == ["1", "2", "3"]
    assert rotulos_trechos([1, 1, None, ""]) == ["fonte 1", "fonte 2", "fonte 3", "fonte 4"]
    assert rotulos_trechos([2, None]) == ["2", "fonte 2"]
    assert rotulos_trechos(["[x]"]) == [escapar_markdown("[x]")]


def test_texto_da_descricao_oculta():
    assert MSG_DESCRICAO_OCULTA == "Conteúdo do pedido oculto para o seu perfil."
