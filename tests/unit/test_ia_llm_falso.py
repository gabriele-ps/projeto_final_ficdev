"""ClienteFalso e registradores (#16)."""

import pytest
from pydantic import BaseModel

from seplag_ia.core.correlacao import correlation_id_atual
from seplag_ia.ia.llm import (
    ClienteFalso,
    ClienteLLM,
    ErroLLM,
    Mensagem,
    PrecoModelo,
    RegistradorMemoria,
    RegistroExecucao,
    TabelaPrecos,
)

MSGS = [Mensagem(papel="user", conteudo="12345678")]  # 2 tokens simulados


class Saida(BaseModel):
    n: int


def test_respeita_o_protocolo_e_consome_a_fila_em_ordem():
    falso = ClienteFalso(["a", "b"])
    assert isinstance(falso, ClienteLLM)
    assert falso.completar(MSGS).texto == "a"
    assert falso.completar(MSGS, prompt_versao="p@1.0.0", modelo="outro").texto == "b"
    assert [c.operacao for c in falso.chamadas] == ["completar", "completar"]
    assert falso.chamadas[1].prompt_versao == "p@1.0.0" and falso.chamadas[1].modelo == "outro"
    assert falso.chamadas[0].mensagens == tuple(MSGS)


def test_fila_esgotada_falha_alto_ou_usa_padrao():
    with pytest.raises(AssertionError, match="esgotado"):
        ClienteFalso([]).completar(MSGS)
    assert ClienteFalso([], padrao="x").completar(MSGS).texto == "x"


def test_roteiro_por_funcao():
    falso = ClienteFalso(lambda chamada: f"eco:{chamada.mensagens[-1].conteudo}")
    assert falso.completar(MSGS).texto == "eco:12345678"


def test_sem_tabela_custo_e_latencia_sao_desconhecidos():
    """#150 (6 e 7): sem tabela de preços o custo é None (nunca 0 inventado); latência não medida é None."""
    registrador = RegistradorMemoria()
    falso = ClienteFalso(["abcdefgh"], registrador=registrador)
    r = falso.completar(MSGS, prompt_versao="p@1.0.0").registro
    assert (r.tokens_entrada, r.tokens_saida, r.custo_usd, r.latencia_ms) == (2, 2, None, None)
    assert registrador.registros == [r]
    assert registrador.custo_total_usd is None and registrador.custos_desconhecidos == 1


def test_custo_total_soma_quando_todos_sao_conhecidos():
    tabela = TabelaPrecos(modelos={"falso": PrecoModelo(entrada_por_1m=1_000_000, saida_por_1m=1_000_000)})
    registrador = RegistradorMemoria()
    falso = ClienteFalso(["abcd", "abcd"], tabela_precos=tabela, registrador=registrador)
    falso.completar(MSGS)
    falso.completar(MSGS)
    assert registrador.custo_total_usd == 6.0 and registrador.custos_desconhecidos == 0
    assert registrador.registros[0].tabela_precos_versao == tabela.versao


def test_registrador_que_falha_nao_derruba_a_chamada(caplog):
    class Quebrado:
        def registrar(self, registro):
            raise RuntimeError("banco fora")

    falso = ClienteFalso(["ok"], registrador=Quebrado())
    assert falso.completar(MSGS).texto == "ok"
    assert "falha_registrar_execucao" in caplog.text


def test_custo_calculado_quando_ha_tabela():
    tabela = TabelaPrecos(modelos={"falso": PrecoModelo(entrada_por_1m=1_000_000, saida_por_1m=1_000_000)})
    r = ClienteFalso(["abcd"], tabela_precos=tabela).completar(MSGS).registro
    assert r.custo_usd == 3.0  # 2 tokens de entrada + 1 de saída


def test_estruturado_aceita_modelo_dict_e_json():
    falso = ClienteFalso([Saida(n=1), {"n": 2}, '{"n": 3}'])
    assert [falso.completar_estruturado(MSGS, Saida).dados.n for _ in range(3)] == [1, 2, 3]
    assert falso.chamadas[0].formato is Saida


def test_estruturado_invalido_vira_erro_llm_com_registro():
    registrador = RegistradorMemoria()
    falso = ClienteFalso([{"n": "texto"}], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        falso.completar_estruturado(MSGS, Saida)
    assert exc.value.tipo == "SaidaInvalida" and not registrador.registros[0].sucesso


def test_excecao_no_roteiro_vira_erro_llm():
    falso = ClienteFalso([TimeoutError()])
    with pytest.raises(ErroLLM) as exc:
        falso.completar(MSGS)
    assert exc.value.tipo == "TimeoutError" and exc.value.registro.erro_tipo == "TimeoutError"


def test_streaming_emite_pedacos_e_registro_no_fim():
    falso = ClienteFalso(["um dois três"])
    fluxo = falso.transmitir(MSGS, prompt_versao="p@1.0.0")
    assert fluxo.registro is None
    assert list(fluxo) == ["um ", "dois ", "três"]
    assert "".join(["um ", "dois ", "três"]) == "um dois três"
    assert fluxo.registro.primeiro_token_ms == 0 and fluxo.registro.operacao == "transmitir"


def test_streaming_com_erro_e_interrupcao():
    falso = ClienteFalso([RuntimeError(), "a b c"])
    fluxo = falso.transmitir(MSGS)
    with pytest.raises(ErroLLM):
        list(fluxo)
    assert fluxo.registro.erro_tipo == "RuntimeError"
    fluxo2 = falso.transmitir(MSGS)
    it = iter(fluxo2)
    next(it)
    it.close()
    assert fluxo2.registro.erro_tipo == "StreamInterrompido"


def test_embeddings_deterministicos_e_distintos():
    falso = ClienteFalso()
    a = falso.embeddings(["x", "y"])
    b = falso.embeddings(["x"])
    assert a.vetores[0] == b.vetores[0] != a.vetores[1]
    assert len(a.vetores[0]) == 8 and all(0 <= v <= 1 for v in a.vetores[0])
    assert falso.chamadas[0].textos == ("x", "y")


def test_prompt_versao_invalido_tambem_falha_no_falso():
    with pytest.raises(ValueError):
        ClienteFalso(["a"]).completar(MSGS, prompt_versao="ruim")


# ------------------------------------------------------------------ RegistroExecucao


def test_registro_usa_correlation_id_do_core():
    token = correlation_id_atual.set("11111111-2222-3333-4444-555555555555")
    try:
        r = RegistroExecucao(operacao="completar", modelo="m")
    finally:
        correlation_id_atual.reset(token)
    assert r.correlation_id == "11111111-2222-3333-4444-555555555555"
    assert RegistroExecucao(operacao="completar", modelo="m").correlation_id is None


def test_registro_valida_coerencia():
    with pytest.raises(ValueError):
        RegistroExecucao(operacao="completar", modelo="m", prompt_nome="p")
    with pytest.raises(ValueError):
        RegistroExecucao(operacao="completar", modelo="m", erro_tipo="X")


def test_registro_nao_tem_campo_de_conteudo():
    campos = set(RegistroExecucao.model_fields)
    assert not campos & {"prompt", "texto", "resposta", "mensagens", "conteudo", "entrada", "saida"}


# ---------------------------------------------------------------- lacunas encontradas pelo QA (#16)


def test_streaming_sem_espacos_e_texto_vazio():
    falso = ClienteFalso(["palavra", ""])
    assert list(falso.transmitir(MSGS)) == ["palavra"]
    assert list(falso.transmitir(MSGS)) == [""]


def test_streaming_registra_no_registrador_e_com_prompt_versao():
    registrador = RegistradorMemoria()
    falso = ClienteFalso(["a b"], registrador=registrador)
    fluxo = falso.transmitir(MSGS, prompt_versao="persona@0.1.0")
    list(fluxo)
    assert registrador.registros == [fluxo.registro]
    assert fluxo.registro.prompt_versao_completa == "persona@0.1.0" and fluxo.registro.sucesso


@pytest.mark.parametrize("item", ["não é json", '{"n": "x"}', "[]", {"outro": 1}, 42])
def test_estruturado_invalido_em_varias_formas_vira_erro_llm(item):
    registrador = RegistradorMemoria()
    falso = ClienteFalso([item], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        falso.completar_estruturado(MSGS, Saida)
    assert exc.value.tipo == "SaidaInvalida" and registrador.registros[0].erro_tipo == "SaidaInvalida"


def test_erro_do_roteiro_nao_vaza_conteudo_na_mensagem():
    registrador = RegistradorMemoria()
    falso = ClienteFalso([RuntimeError("CPF 111.222.333-44 vazou")], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        falso.completar(MSGS)
    assert "111.222.333-44" not in str(exc.value) + repr(registrador.registros)


def test_estruturado_invalido_nao_inclui_o_texto_recebido_no_erro():
    falso = ClienteFalso(['{"n": "SEGREDO-XYZ"}'])
    with pytest.raises(ErroLLM) as exc:
        falso.completar_estruturado(MSGS, Saida)
    assert "SEGREDO-XYZ" not in str(exc.value) + repr(exc.value.registro)
    assert exc.value.__cause__ is None


def test_funcao_de_roteiro_decide_pela_operacao_e_pelo_conteudo():
    falso = ClienteFalso(lambda c: "stream" if c.operacao == "transmitir" else Saida(n=len(c.mensagens)))
    assert list(falso.transmitir(MSGS)) == ["stream"]
    assert falso.completar_estruturado(MSGS, Saida).dados.n == len(MSGS)


def test_embeddings_vazio_e_registrador():
    registrador = RegistradorMemoria()
    falso = ClienteFalso(registrador=registrador)
    resp = falso.embeddings([])
    # #150: lista vazia não chama nada e não deixa linha fantasma na auditoria
    assert resp.vetores == [] and registrador.registros == [] and falso.chamadas == []


def test_embeddings_aceitam_excecao_no_roteiro_sem_consumir_texto():
    registrador = RegistradorMemoria()
    falso = ClienteFalso([TimeoutError(), "texto"], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        falso.embeddings(["x"])
    assert exc.value.tipo == "TimeoutError" and not registrador.registros[0].sucesso
    # a exceção foi consumida; o texto do roteiro continua para o completar
    assert falso.embeddings(["x"]).vetores
    assert falso.completar(MSGS).texto == "texto"


def test_embeddings_com_roteiro_por_funcao_pode_falhar():
    falso = ClienteFalso(lambda c: RuntimeError() if c.operacao == "embeddings" else "ok")
    with pytest.raises(ErroLLM):
        falso.embeddings(["x"])
    assert falso.completar(MSGS).texto == "ok"
