"""Prompt rag_resposta@0.2.0 (#61, calibração da recusa indevida): versão atual e regras."""

from __future__ import annotations

from seplag_ia.ia.carregador_prompts import carregar_prompt
from seplag_ia.ia.rag.resposta import MARCA_NAO_ENCONTREI, montar_mensagens


def test_versao_atual_e_0_2_0_e_a_0_1_0_continua_carregavel() -> None:
    assert carregar_prompt("rag_resposta").prompt_versao == "rag_resposta@0.2.0"
    assert carregar_prompt("rag_resposta", "0.1.0").prompt_versao == "rag_resposta@0.1.0"


def test_regras_da_resposta_direta_parcial_e_da_recusa() -> None:
    texto = carregar_prompt("rag_resposta").renderizar()
    # resposta direta ou parcial, sempre citando e dizendo o que a fonte não cobre
    assert "forma direta" in texto and "forma parcial" in texto
    assert "o que a fonte não cobre" in texto and "[1]" in texto
    # recusa correta preservada: sem o dado central, NAO_ENCONTREI exato e nada de consolação
    assert f"exatamente {MARCA_NAO_ENCONTREI}" in texto
    assert "ponto central" in texto and "informação vizinha" in texto
    assert "Não acrescente prazos, valores" in texto


def test_montar_mensagens_usa_a_versao_atual() -> None:
    _, versao = montar_mensagens("Como peço férias?", [])
    assert versao == "rag_resposta@0.2.0"
