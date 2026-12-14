"""rotulo_campo, resumo_erros e resumo_texto (AC-05, AC-20, AC-21)."""

import pytest
from componentes.formulario import resumo_erros, rotulo_campo
from componentes.graficos import formatar_numero, resumo_texto


def test_rotulo_campo_simples():
    assert rotulo_campo("CPF") == "CPF"


def test_rotulo_campo_com_ajuda_opcional_e_erro_na_ordem():
    assert rotulo_campo("CPF", ajuda="só números") == "CPF (só números)"
    assert rotulo_campo("Telefone", opcional=True) == "Telefone (opcional)"
    assert rotulo_campo("Telefone", ajuda="com DDD", opcional=True) == "Telefone (com DDD) (opcional)"
    assert (
        rotulo_campo("CPF", erro="este CPF não é válido", ajuda="só números", opcional=True)
        == "CPF (opcional) — erro: este CPF não é válido (só números)"
    )


def test_rotulo_campo_erro_antes_da_ajuda_como_no_wireframe():
    # wireframes §1.4: "CPF — erro: este CPF não é válido (só números ou com pontos e traço)"
    assert (
        rotulo_campo("CPF", erro="este CPF não é válido", ajuda="só números ou com pontos e traço")
        == "CPF — erro: este CPF não é válido (só números ou com pontos e traço)"
    )


def test_rotulo_campo_ignora_espacos_e_valores_vazios():
    assert rotulo_campo("  Senha  ", erro="  ", ajuda="") == "Senha"


def test_rotulo_campo_vazio_levanta():
    with pytest.raises(ValueError):
        rotulo_campo("   ")


def test_resumo_erros():
    assert resumo_erros(["CPF", "Senha"]) == "Confira 2 campos: CPF, Senha."
    assert resumo_erros(["CPF"]) == "Confira 1 campo: CPF."
    assert resumo_erros([]) == ""
    assert resumo_erros(["CPF", "CPF", " ", "Senha"]) == "Confira 2 campos: CPF, Senha."


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [(0, "0"), (1234, "1.234"), (1234567.0, "1.234.567"), (12.5, "12,5"), (3.14159, "3,14"), (-2.0, "-2")],
)
def test_formatar_numero_ptbr(valor, esperado):
    assert formatar_numero(valor) == esperado


def test_resumo_texto_serie_que_sobe():
    serie = [("jan", 10), ("fev", 30), ("mar", 20), ("abr", 15)]
    assert resumo_texto(serie, titulo="Solicitações por mês", unidade="solicitações") == (
        "Solicitações por mês: 4 pontos, de jan a abr. "
        "Maior valor: 30 solicitações em fev. Menor valor: 10 solicitações em jan. "
        "Do primeiro ao último ponto, o valor subiu de 10 solicitações para 15 solicitações (50%)."
    )


def test_resumo_texto_cai_com_percentual_e_dicionario():
    texto = resumo_texto({"A": 80.0, "B": 60.0}, unidade="%")
    assert "caiu de 80% para 60% (20 pontos percentuais)" in texto
    assert "Maior valor: 80% em A." in texto


def test_resumo_texto_estavel_empate_e_ponto_unico():
    assert "ficou igual a 5" in resumo_texto([("a", 5), ("b", 5)])
    assert "Maior valor: 5 em a." in resumo_texto([("a", 5), ("b", 5)])
    assert resumo_texto([("jan", 7)]) == "Um ponto: jan com 7."


def test_resumo_texto_sem_dados_e_pontos_ausentes():
    assert resumo_texto([]) == "Não há dados para mostrar."
    assert resumo_texto([("a", None)], titulo="G1") == "G1: Não há dados para mostrar."
    texto = resumo_texto([("a", 1), ("b", None), ("c", 3)])
    assert "2 pontos, de a a c." in texto
    assert texto.endswith("1 ponto sem dado.")


def test_resumo_texto_primeiro_valor_zero_nao_divide():
    assert resumo_texto([("a", 0), ("b", 4)]).endswith("o valor subiu de 0 para 4.")


def test_resumo_texto_trata_nan_do_pandas_como_sem_dado():
    texto = resumo_texto([("jan", float("nan")), ("fev", 2), ("mar", 4)])
    assert "1 ponto sem dado." in texto
    assert "2 pontos, de fev a mar." in texto


def test_resumo_texto_em_percentual_usa_pontos_percentuais():
    texto = resumo_texto([("jan", 80), ("fev", 60)], unidade="%")
    assert "caiu de 80% para 60% (20 pontos percentuais)" in texto


def test_formatar_numero_nao_mostra_zero_negativo():
    assert formatar_numero(-0.004) == "0"
