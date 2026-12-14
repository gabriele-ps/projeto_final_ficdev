"""Contraste de todos os pares de tokens (WCAG 2.2: 1.4.3 texto 4,5:1; 1.4.11 e 2.4.13 3:1)."""

import pytest
from estilo import tokens
from estilo.tokens import CAMADAS, PARES, medir_pares, razao_contraste

CASOS = [(camada, par) for camada in CAMADAS for par in PARES]


def test_razao_contraste_valores_de_referencia():
    assert razao_contraste("#000000", "#FFFFFF") == pytest.approx(21.0)
    assert razao_contraste("#FFFFFF", "#FFFFFF") == pytest.approx(1.0)
    # Cinza #777777 sobre branco: 4,48:1 (referência clássica, reprova por pouco em 4,5)
    assert razao_contraste("#777777", "#FFFFFF") == pytest.approx(4.48, abs=0.01)
    assert razao_contraste("#FFFFFF", "#000000") == razao_contraste("#000000", "#FFFFFF")


@pytest.mark.parametrize("cor", ["000000", "#FFF", "#GGGGGG", ""])
def test_cor_invalida_levanta(cor):
    with pytest.raises(ValueError):
        tokens.luminancia_relativa(cor)


@pytest.mark.parametrize(
    ("camada", "par"), CASOS, ids=[f"{c}:{p.primeiro_plano}/{p.fundo}" for c, p in CASOS]
)
def test_contraste_de_cada_par(camada, par):
    cores = CAMADAS[camada]
    razao = razao_contraste(cores[par.primeiro_plano], cores[par.fundo])
    assert razao >= par.minimo, f"{par.uso}: {razao:.2f}:1 < {par.minimo}:1"


def test_camadas_tem_as_mesmas_chaves_e_pares_usam_chaves_existentes():
    assert set(tokens.NORMAL) == set(tokens.ALTO_CONTRASTE)
    for par in PARES:
        assert par.primeiro_plano in tokens.NORMAL
        assert par.fundo in tokens.NORMAL


def test_alto_contraste_textos_atingem_7_para_1():
    for par, razao in medir_pares("alto_contraste"):
        if par.minimo == 4.5:
            assert razao >= 7.0, f"{par.uso}: {razao:.2f}"


def test_faixas_de_sla_apontam_para_tokens_semanticos():
    assert set(tokens.COR_SLA) == {"no_prazo", "vence_d2", "vencida"}
    assert all(v in tokens.NORMAL for v in tokens.COR_SLA.values())


def test_tipografia_em_rem_e_legenda_nao_menor_que_14px():
    for valor in (*tokens.TIPOGRAFIA.values(), *tokens.ESPACO.values(), tokens.ALVO_MINIMO):
        assert valor.endswith("rem")
    assert float(tokens.TIPOGRAFIA["pequeno"].removesuffix("rem")) >= 0.875
    assert float(tokens.ALVO_MINIMO.removesuffix("rem")) * 16 >= 24
