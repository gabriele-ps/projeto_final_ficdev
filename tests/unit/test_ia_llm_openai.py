"""ClienteOpenAI com o SDK mockado: usage, custo, latência, retentativa, erros e streaming (#16)."""

import io
import json
import logging
from types import SimpleNamespace

import httpx
import openai
import pytest
from pydantic import BaseModel, SecretStr

from seplag_ia.core.logs import FormatadorJson
from seplag_ia.ia.llm import (
    ClienteLLM,
    ClienteOpenAI,
    ConfiguracaoLLM,
    ErroLLM,
    Mensagem,
    PrecoModelo,
    RegistradorLog,
    RegistradorMemoria,
    RegistroExecucao,
    TabelaPrecos,
    carregar_configuracao_llm,
    consolidar_execucao,
)
from seplag_ia.ia.llm.precos import TABELA_PADRAO

PEDIDO = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
MSGS = [Mensagem(papel="system", conteudo="Seja breve."), Mensagem(papel="user", conteudo="Oi, tudo bem?")]
PRECOS = TabelaPrecos(
    modelos={
        "m-teste": PrecoModelo(entrada_por_1m=1.0, saida_por_1m=2.0),
        "e-teste": PrecoModelo(entrada_por_1m=0.5, saida_por_1m=0.0),
    }
)


def _usage(entrada=10, saida=5):
    return SimpleNamespace(prompt_tokens=entrada, completion_tokens=saida)


def _resposta(texto="ola", usage=None, parsed=None, refusal=None):
    mensagem = SimpleNamespace(content=texto, parsed=parsed, refusal=refusal)
    return SimpleNamespace(choices=[SimpleNamespace(message=mensagem)], usage=usage or _usage())


def _pedaco(texto=None, usage=None):
    choices = [SimpleNamespace(delta=SimpleNamespace(content=texto))] if usage is None else []
    return SimpleNamespace(choices=choices, usage=usage)


class SdkFalso:
    """Imita só a superfície usada do ``openai.OpenAI``; cada chamada consome a próxima saída."""

    def __init__(self, saidas):
        self.saidas = list(saidas)
        self.chamadas = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._criar, parse=self._criar))
        self.embeddings = SimpleNamespace(create=self._criar)

    def _criar(self, **kwargs):
        self.chamadas.append(kwargs)
        saida = self.saidas.pop(0)
        if isinstance(saida, Exception):
            raise saida
        return saida


class Relogio:
    def __init__(self, passo=0.25):
        self.t = 0.0
        self.passo = passo

    def __call__(self):
        self.t += self.passo
        return self.t


def _cliente(saidas, *, extras=2, registrador=None, precos=PRECOS, **kw):
    sdk = SdkFalso(saidas)
    esperas = []
    cliente = ClienteOpenAI(
        ConfiguracaoLLM(
            modelo="m-teste", modelo_embedding="e-teste", tentativas_extras=extras, tamanho_lote_embeddings=2
        ),
        registrador=registrador or RegistradorMemoria(),
        tabela_precos=precos,
        cliente_sdk=sdk,
        dormir=esperas.append,
        relogio=kw.pop("relogio", Relogio()),
        aleatorio=kw.pop("aleatorio", lambda: 0.0),  # sem jitter: esperas exatas
        **kw,
    )
    return cliente, sdk, esperas


def _erro_429():
    return openai.RateLimitError("limite", response=httpx.Response(429, request=PEDIDO), body=None)


def _erro_400(msg="prompt secreto do usuario CPF 123.456.789-09"):
    return openai.BadRequestError(msg, response=httpx.Response(400, request=PEDIDO), body=None)


def test_respeita_o_protocolo():
    cliente, *_ = _cliente([])
    assert isinstance(cliente, ClienteLLM)


def test_completar_registra_modelo_prompt_tokens_custo_e_latencia():
    registrador = RegistradorMemoria()
    cliente, sdk, _ = _cliente([_resposta("Olá!", _usage(1000, 500))], registrador=registrador)
    resp = cliente.completar(
        MSGS, prompt_versao="persona_assistente@0.1.0", temperatura=0.2, max_tokens_saida=50
    )

    assert resp.texto == "Olá!"
    r = resp.registro
    assert (r.modelo, r.operacao, r.prompt_nome, r.prompt_versao) == (
        "m-teste",
        "completar",
        "persona_assistente",
        "0.1.0",
    )
    assert (r.tokens_entrada, r.tokens_saida) == (1000, 500)
    assert r.custo_usd == pytest.approx(0.002)  # 1000*1/1e6 + 500*2/1e6
    assert r.latencia_ms == 500 and r.tentativas == 1 and r.sucesso  # relógio: início, prazo, fim
    assert registrador.registros == [r]
    chamada = sdk.chamadas[0]
    assert chamada["model"] == "m-teste" and chamada["temperature"] == 0.2
    assert chamada["max_completion_tokens"] == 50
    assert chamada["messages"][1] == {"role": "user", "content": "Oi, tudo bem?"}
    assert r.tabela_precos_versao == PRECOS.versao and r.custo_conferido is False
    assert r.como_execucao("exec-1") == {
        "execucao_id": "exec-1",
        "modelo": "m-teste",
        "prompt_versao": "persona_assistente@0.1.0",
        "tokens_entrada": 1000,
        "tokens_saida": 500,
        "custo_usd": r.custo_usd,
        "latencia_ms": 500,
    }


def test_parametros_opcionais_nao_sao_enviados_por_padrao():
    cliente, sdk, _ = _cliente([_resposta()])
    cliente.completar(MSGS)
    assert set(sdk.chamadas[0]) == {"model", "messages", "timeout"}


def test_modelo_fora_da_tabela_nao_inventa_custo():
    cliente, *_ = _cliente([_resposta()])
    resp = cliente.completar(MSGS, modelo="modelo-sem-preco")
    assert resp.registro.custo_usd is None
    assert resp.registro.tokens_entrada == 10


def test_como_execucao_exige_prompt_versionado():
    cliente, *_ = _cliente([_resposta()])
    with pytest.raises(ValueError, match="prompt_versao"):
        cliente.completar(MSGS).registro.como_execucao("exec-1")


def test_prompt_versao_mal_formado_e_erro_de_programacao():
    cliente, sdk, _ = _cliente([_resposta()])
    with pytest.raises(ValueError, match="prompt_versao"):
        cliente.completar(MSGS, prompt_versao="sem-versao")
    assert sdk.chamadas == []


def test_erro_transitorio_retenta_com_backoff_e_conta_tentativas():
    cliente, sdk, esperas = _cliente([_erro_429(), openai.APITimeoutError(PEDIDO), _resposta("ok")])
    resp = cliente.completar(MSGS)
    assert resp.texto == "ok"
    assert resp.registro.tentativas == 3 and resp.registro.sucesso
    assert esperas == [0.5, 1.0]
    assert len(sdk.chamadas) == 3


def test_erro_5xx_e_transitorio():
    erro = openai.InternalServerError("x", response=httpx.Response(503, request=PEDIDO), body=None)
    cliente, _, esperas = _cliente([erro, _resposta()])
    assert cliente.completar(MSGS).registro.tentativas == 2
    assert esperas == [0.5]


def test_esgota_retentativas_e_registra_falha_sem_conteudo():
    registrador = RegistradorMemoria()
    cliente, sdk, esperas = _cliente([_erro_429()] * 3, registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        cliente.completar(MSGS, prompt_versao="p@1.0.0")
    assert exc.value.tipo == "RateLimitError"
    assert len(sdk.chamadas) == 3 and esperas == [0.5, 1.0]  # 1 + 2 retentativas (RF12)
    r = registrador.registros[0]
    assert (r.sucesso, r.erro_tipo, r.tentativas) == (False, "RateLimitError", 3)
    assert (r.prompt_versao == "p" and r.prompt_nome == "p") or r.prompt_nome == "p"


def test_erro_definitivo_nao_retenta_e_nao_vaza_conteudo():
    registrador = RegistradorMemoria()
    cliente, sdk, esperas = _cliente([_erro_400()], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        cliente.completar(MSGS)
    assert exc.value.tipo == "BadRequestError"
    assert len(sdk.chamadas) == 1 and esperas == []
    texto = str(exc.value) + repr(exc.value.registro) + repr(registrador.registros)
    assert "123.456.789-09" not in texto and "secreto" not in texto
    assert exc.value.__cause__ is None and exc.value.__suppress_context__


def test_sem_retentativas_configuradas():
    cliente, sdk, _ = _cliente([_erro_429()], extras=0)
    with pytest.raises(ErroLLM):
        cliente.completar(MSGS)
    assert len(sdk.chamadas) == 1


class Saida(BaseModel):
    classe: str
    confianca: float


def test_estruturado_devolve_modelo_pydantic():
    cliente, sdk, _ = _cliente([_resposta(None, parsed=Saida(classe="SEP01", confianca=0.9))])
    resp = cliente.completar_estruturado(MSGS, Saida, prompt_versao="classificar@1.0.0")
    assert resp.dados == Saida(classe="SEP01", confianca=0.9)
    assert resp.registro.operacao == "completar_estruturado"
    assert sdk.chamadas[0]["response_format"] is Saida


@pytest.mark.parametrize(
    "resposta", [_resposta(None, parsed=None, refusal="não posso"), _resposta(None, parsed=None)]
)
def test_estruturado_recusa_ou_sem_parse_vira_saida_invalida(resposta):
    registrador = RegistradorMemoria()
    cliente, sdk, _ = _cliente([resposta], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        cliente.completar_estruturado(MSGS, Saida)
    assert exc.value.tipo == "SaidaInvalida"
    assert len(sdk.chamadas) == 1
    assert registrador.registros[0].erro_tipo == "SaidaInvalida"


def test_estruturado_validacao_pydantic_do_sdk_vira_saida_invalida():
    try:
        Saida.model_validate({"classe": 1})
    except Exception as erro:  # ValidationError real, com o valor de entrada na mensagem
        validacao = erro
    cliente, _, _ = _cliente([validacao])
    with pytest.raises(ErroLLM) as exc:
        cliente.completar_estruturado(MSGS, Saida)
    assert exc.value.tipo == "SaidaInvalida"


def test_streaming_mede_primeiro_token_e_le_usage_final():
    registrador = RegistradorMemoria()
    fluxo_sdk = [_pedaco(None), _pedaco("Olá"), _pedaco(" mundo"), _pedaco(usage=_usage(100, 20))]
    cliente, sdk, _ = _cliente([iter(fluxo_sdk)], registrador=registrador)
    fluxo = cliente.transmitir(MSGS, prompt_versao="persona_assistente@0.1.0")
    assert fluxo.registro is None
    assert list(fluxo) == ["Olá", " mundo"]

    r = fluxo.registro
    assert r is registrador.registros[0]
    assert r.operacao == "transmitir" and r.sucesso
    assert (r.tokens_entrada, r.tokens_saida) == (100, 20)
    assert r.primeiro_token_ms is not None and 0 < r.primeiro_token_ms <= r.latencia_ms
    assert r.custo_usd == pytest.approx(0.00014)
    assert sdk.chamadas[0]["stream"] is True
    assert sdk.chamadas[0]["stream_options"] == {"include_usage": True}


def test_streaming_retenta_so_antes_do_primeiro_pedaco():
    cliente, _, esperas = _cliente([_erro_429(), iter([_pedaco("ok"), _pedaco(usage=_usage())])])
    fluxo = cliente.transmitir(MSGS)
    assert list(fluxo) == ["ok"]
    assert fluxo.registro.tentativas == 2 and esperas == [0.5]


def test_streaming_erro_no_meio_registra_falha_e_levanta():
    def gerador():
        yield _pedaco("parcial")
        raise openai.APIConnectionError(request=PEDIDO)

    registrador = RegistradorMemoria()
    cliente, sdk, _ = _cliente([gerador()], registrador=registrador)
    fluxo = cliente.transmitir(MSGS)
    recebidos = []
    with pytest.raises(ErroLLM) as exc:
        for pedaco in fluxo:
            recebidos.append(pedaco)
    assert recebidos == ["parcial"] and exc.value.tipo == "APIConnectionError"
    r = registrador.registros[0]
    assert not r.sucesso and r.primeiro_token_ms is not None and len(sdk.chamadas) == 1


def test_streaming_interrompido_pelo_consumidor_registra():
    registrador = RegistradorMemoria()
    cliente, *_ = _cliente(
        [iter([_pedaco("a"), _pedaco("b"), _pedaco(usage=_usage())])], registrador=registrador
    )
    fluxo = cliente.transmitir(MSGS)
    iterador = iter(fluxo)
    assert next(iterador) == "a"
    iterador.close()
    assert registrador.registros[0].erro_tipo == "StreamInterrompido"
    assert fluxo.registro is registrador.registros[0]


def test_streaming_falha_definitiva_na_abertura():
    cliente, _, _ = _cliente([_erro_400()])
    fluxo = cliente.transmitir(MSGS)
    with pytest.raises(ErroLLM) as exc:
        list(fluxo)
    assert exc.value.tipo == "BadRequestError" and fluxo.registro.primeiro_token_ms is None


def _emb(vetores, tokens):
    dados = [SimpleNamespace(index=i, embedding=v) for i, v in enumerate(vetores)]
    return SimpleNamespace(data=dados[::-1], usage=SimpleNamespace(prompt_tokens=tokens, total_tokens=tokens))


def test_embeddings_em_lotes_preserva_ordem_e_soma_tokens():
    cliente, sdk, _ = _cliente([_emb([[1.0], [2.0]], 10), _emb([[3.0]], 4)])
    resp = cliente.embeddings(["a", "b", "c"])
    assert resp.vetores == [[1.0], [2.0], [3.0]]
    assert [c["input"] for c in sdk.chamadas] == [["a", "b"], ["c"]]
    assert all(c["model"] == "e-teste" for c in sdk.chamadas)
    r = resp.registro
    assert (r.operacao, r.tokens_entrada, r.tokens_saida) == ("embeddings", 14, 0)
    assert r.custo_usd == pytest.approx(0.000007)
    assert r.tentativas == 2


def test_embeddings_vazio_nao_chama_o_sdk():
    cliente, sdk, _ = _cliente([])
    assert cliente.embeddings([]).vetores == [] and sdk.chamadas == []


def test_embeddings_falha_no_segundo_lote_registra_erro():
    registrador = RegistradorMemoria()
    cliente, _, _ = _cliente([_emb([[1.0], [2.0]], 5), _erro_400()], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        cliente.embeddings(["a", "b", "c"])
    assert exc.value.tipo == "BadRequestError"
    assert registrador.registros[0].sucesso is False


def test_falha_do_registrador_nao_derruba_a_chamada():
    class Quebrado:
        def registrar(self, registro):
            raise RuntimeError("banco fora do ar")

    cliente, *_ = _cliente([_resposta("ok")], registrador=Quebrado())
    assert cliente.completar(MSGS).texto == "ok"


def test_log_json_tem_so_metadados_sem_conteudo_nem_pii():
    fluxo_log = io.StringIO()
    handler = logging.StreamHandler(fluxo_log)
    handler.setFormatter(FormatadorJson())
    logger = logging.getLogger("teste.llm")
    logger.handlers[:] = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False

    pergunta = [Mensagem(papel="user", conteudo="Meu CPF é 123.456.789-09 e meu e-mail é ana@example.com")]
    cliente, *_ = _cliente(
        [_resposta("Resposta com 65 99999-8888", _usage(7, 3))], registrador=RegistradorLog(logger)
    )
    cliente.completar(pergunta, prompt_versao="persona_assistente@0.1.0")

    linha = fluxo_log.getvalue().strip()
    dados = json.loads(linha)
    assert dados["mensagem"] == "chamada_llm"
    assert (dados["modelo"], dados["prompt_nome"], dados["prompt_versao"]) == (
        "m-teste",
        "persona_assistente",
        "0.1.0",
    )
    assert (dados["tokens_entrada"], dados["tokens_saida"], dados["sucesso"]) == (7, 3, True)
    assert dados["tabela_precos_versao"] == PRECOS.versao and dados["custo_conferido"] is False
    assert "chamada_id" in dados and "execucao_id" not in dados
    for proibido in ("123.456.789-09", "ana@example.com", "99999", "Resposta com", "Meu CPF"):
        assert proibido not in linha


def test_log_de_falha_tem_nivel_warning_e_so_o_tipo_do_erro():
    fluxo_log = io.StringIO()
    handler = logging.StreamHandler(fluxo_log)
    handler.setFormatter(FormatadorJson())
    logger = logging.getLogger("teste.llm2")
    logger.handlers[:] = [handler]
    logger.propagate = False
    cliente, *_ = _cliente([_erro_400()], registrador=RegistradorLog(logger))
    with pytest.raises(ErroLLM):
        cliente.completar(MSGS)
    dados = json.loads(fluxo_log.getvalue().strip())
    assert dados["nivel"] == "WARNING" and dados["erro_tipo"] == "BadRequestError"
    assert "123.456" not in fluxo_log.getvalue()


# ------------------------------------------------------------------ preços e configuração


def test_calculo_de_custo_com_decimal():
    tabela = TabelaPrecos(modelos={"m": PrecoModelo(entrada_por_1m=0.15, saida_por_1m=0.60)})
    assert tabela.custo_usd("m", 1_000_000, 1_000_000) == 0.75
    assert tabela.custo_usd("m", 0, 0) == 0.0
    assert tabela.custo_usd("m", 1234, 567) == 0.0005253
    assert tabela.custo_usd("desconhecido", 1, 1) is None


def test_tabela_padrao_conferida_em_13_12_2026():
    luna = TABELA_PADRAO.modelos["gpt-5.6-luna"]
    terra = TABELA_PADRAO.modelos["gpt-5.6-terra"]
    assert (luna.entrada_por_1m, luna.saida_por_1m, luna.entrada_cache_por_1m) == (0.20, 1.20, 0.02)
    assert (terra.entrada_por_1m, terra.saida_por_1m) == (2.0, 12.0)
    assert all(p.conferido for p in TABELA_PADRAO.modelos.values())
    assert "2026-12-13" in TABELA_PADRAO.versao and "2026-07-30" in TABELA_PADRAO.versao
    assert TABELA_PADRAO.custo_usd("gpt-5.6-luna", 1_000_000, 1_000_000) == 1.40
    assert TABELA_PADRAO.custo_usd("gpt-5.6-terra", 1_000_000, 1_000_000) == 14.0


def test_embedding_conferido_e_transcricao_continua_sem_preco():
    preco = TABELA_PADRAO.modelos["text-embedding-3-small"]
    assert (preco.entrada_por_1m, preco.saida_por_1m, preco.conferido) == (0.02, 0.0, True)
    assert TABELA_PADRAO.custo_usd("text-embedding-3-small", 1_000_000, 0) == pytest.approx(0.02)
    assert TABELA_PADRAO.custo_usd("gpt-4o-mini-transcribe", 10, 10) is None


def test_entrada_em_cache_cobrada_ao_preco_de_cache():
    # 1M de entrada, dos quais 400k do cache: 600k x 0,20 + 400k x 0,02 = 0,128
    assert TABELA_PADRAO.custo_usd("gpt-5.6-luna", 1_000_000, 0, 400_000) == 0.128
    # cache maior que a entrada é limitado à entrada; negativo vira 0
    assert TABELA_PADRAO.custo_usd("gpt-5.6-luna", 100, 0, 1_000) == 0.000002
    assert TABELA_PADRAO.custo_usd("gpt-5.6-luna", 100, 0, -5) == 0.00002


def test_sem_preco_de_cache_cobra_preco_de_entrada():
    assert TABELA_PADRAO.custo_usd("gpt-5.6-terra", 1_000_000, 0, 500_000) == 2.0


def test_cliente_le_tokens_em_cache_do_usage():
    uso = SimpleNamespace(
        prompt_tokens=1_000_000,
        completion_tokens=0,
        prompt_tokens_details=SimpleNamespace(cached_tokens=400_000),
    )
    cliente, _, _ = _cliente([_resposta(usage=uso)], precos=TABELA_PADRAO)
    r = cliente.completar(MSGS, modelo="gpt-5.6-luna").registro
    assert (r.tokens_entrada, r.tokens_entrada_cache, r.custo_usd) == (1_000_000, 400_000, 0.128)


def test_configuracao_le_ambiente_sem_expor_a_chave():
    cfg = carregar_configuracao_llm(
        {
            "OPENAI_API_KEY": "sk-teste-nao-real",
            "LLM_MODELO": "x",
            "LLM_TIMEOUT_S": "12",
            "LLM_TENTATIVAS_EXTRAS": "1",
        }
    )
    assert cfg.api_key.get_secret_value() == "sk-teste-nao-real"
    assert "sk-teste-nao-real" not in repr(cfg) and "sk-teste-nao-real" not in str(cfg.model_dump())
    assert (cfg.modelo, cfg.timeout_s, cfg.tentativas_extras) == ("x", 12.0, 1)
    padrao = carregar_configuracao_llm({})
    assert padrao.api_key is None and padrao.modelo == "gpt-5.6-luna" and padrao.timeout_s == 30


def test_cliente_real_exige_chave_e_configura_sdk_sem_retentativa_propria():
    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        ClienteOpenAI(ConfiguracaoLLM())
    cliente = ClienteOpenAI(ConfiguracaoLLM(api_key=SecretStr("sk-teste-nao-real"), timeout_s=7))
    assert cliente._sdk.max_retries == 0
    assert cliente._sdk.timeout == 7


# ---------------------------------------------------------------- lacunas encontradas pelo QA (#16)


def test_resposta_sem_usage_registra_tokens_e_custo_desconhecidos():
    """Sem ``usage`` os tokens e o custo são ``None`` (nunca 0, que pareceria 'grátis')."""
    resposta = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok", refusal=None))])
    cliente, _, _ = _cliente([resposta])
    r = cliente.completar(MSGS, prompt_versao="p@1.0.0").registro
    assert r.sucesso and (r.tokens_entrada, r.tokens_saida, r.custo_usd) == (None, None, None)
    assert r.tabela_precos_versao is None and r.custo_conferido is False
    assert r.como_execucao("e")["custo_usd"] is None


def test_resposta_sem_usage_com_modelo_sem_preco_tem_custo_none():
    resposta = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="ok", refusal=None))])
    cliente, _, _ = _cliente([resposta], precos=TabelaPrecos(modelos={}))
    r = cliente.completar(MSGS).registro
    assert r.custo_usd is None and r.tokens_entrada is None


def test_resposta_sem_choices_vira_erro_llm():
    registrador = RegistradorMemoria()
    resposta = SimpleNamespace(choices=[], usage=_usage())
    cliente, _, _ = _cliente([resposta], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        cliente.completar(MSGS)
    assert exc.value.tipo == "SaidaInvalida"
    r = registrador.registros[0]
    assert (r.sucesso, r.erro_tipo) == (False, "SaidaInvalida")
    assert (r.tokens_entrada, r.tokens_saida) == (10, 5)  # tokens gastos continuam contados


@pytest.mark.parametrize(
    "mensagem",
    [
        SimpleNamespace(content=None, refusal=None),
        SimpleNamespace(content="", refusal=None),
        SimpleNamespace(content="texto", refusal="recusei"),
    ],
)
def test_completar_sem_conteudo_ou_com_recusa_vira_saida_invalida(mensagem):
    registrador = RegistradorMemoria()
    resposta = SimpleNamespace(choices=[SimpleNamespace(message=mensagem)], usage=_usage())
    cliente, sdk, _ = _cliente([resposta], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        cliente.completar(MSGS)
    assert exc.value.tipo == "SaidaInvalida" and len(sdk.chamadas) == 1
    assert registrador.registros[0].sucesso is False


def test_estruturado_sem_choices_vira_saida_invalida():
    cliente, _, _ = _cliente([SimpleNamespace(choices=[], usage=_usage())])
    with pytest.raises(ErroLLM) as exc:
        cliente.completar_estruturado(MSGS, Saida)
    assert exc.value.tipo == "SaidaInvalida"


def test_erro_sem_resposta_deixa_tokens_e_custo_desconhecidos():
    cliente, _, _ = _cliente([_erro_400()])
    with pytest.raises(ErroLLM) as exc:
        cliente.completar(MSGS)
    r = exc.value.registro
    assert (r.tokens_entrada, r.tokens_saida, r.custo_usd) == (None, None, None)


def test_custo_registra_versao_da_tabela_e_se_foi_conferido():
    tabela = TabelaPrecos(
        versao="2027-01-01",
        modelos={"m-teste": PrecoModelo(entrada_por_1m=1.0, saida_por_1m=2.0, conferido=True)},
    )
    cliente, _, _ = _cliente([_resposta()], precos=tabela)
    r = cliente.completar(MSGS).registro
    assert (r.tabela_precos_versao, r.custo_conferido) == ("2027-01-01", True)


def test_tabela_padrao_marca_o_custo_como_conferido():
    cliente, _, _ = _cliente([_resposta()], precos=TABELA_PADRAO)
    r = cliente.completar(MSGS, modelo="gpt-5.6-luna").registro
    assert r.custo_usd is not None and r.custo_usd > 0
    assert r.custo_conferido is True and r.tabela_precos_versao == TABELA_PADRAO.versao
    assert r.tokens_entrada_cache == 0


def test_chamada_id_e_execucao_id_sao_distintos():
    cliente, _, _ = _cliente([_resposta()])
    r = cliente.completar(MSGS, prompt_versao="p@1.0.0").registro
    assert "execucao_id" not in RegistroExecucao.model_fields and r.chamada_id
    assert r.como_execucao("exec-9")["execucao_id"] == "exec-9"


def test_consolidar_execucao_soma_e_propaga_desconhecido():
    cliente, _, _ = _cliente([_resposta(usage=_usage(1000, 0)), _resposta(usage=_usage(0, 1000))])
    a = cliente.completar(MSGS, prompt_versao="p@1.0.0").registro
    b = cliente.completar(MSGS, prompt_versao="p@1.0.0").registro
    total = consolidar_execucao("e1", [a, b])
    assert (total["tokens_entrada"], total["tokens_saida"], total["modelo"]) == (1000, 1000, "m-teste")
    assert total["custo_usd"] == pytest.approx(0.003) and total["prompt_versao"] == "p@1.0.0"
    desconhecido = a.model_copy(update={"tokens_entrada": None, "custo_usd": None})
    parcial = consolidar_execucao("e1", [desconhecido, b])
    assert parcial["tokens_entrada"] is None and parcial["custo_usd"] is None
    with pytest.raises(ValueError):
        consolidar_execucao("e1", [])
    outro = b.model_copy(update={"prompt_nome": "q"})
    with pytest.raises(ValueError, match="prompt_versao"):
        consolidar_execucao("e1", [a, outro])
    assert consolidar_execucao("e1", [a, outro], prompt_versao="p@1.0.0")["prompt_versao"] == "p@1.0.0"


def test_streaming_sem_chunk_de_usage_deixa_tokens_e_custo_desconhecidos():
    registrador = RegistradorMemoria()
    cliente, _, _ = _cliente([iter([_pedaco("a"), _pedaco("b")])], registrador=registrador)
    fluxo = cliente.transmitir(MSGS)
    assert list(fluxo) == ["a", "b"]
    r = fluxo.registro
    assert r.sucesso and (r.tokens_entrada, r.tokens_saida, r.custo_usd) == (None, None, None)


class FluxoSdkFalso:
    """Stream do SDK que registra se ``close()`` foi chamado."""

    def __init__(self, pedacos, erro_no_fim=None):
        self._iter = iter(pedacos)
        self.fechado = 0
        self._erro = erro_no_fim

    def __iter__(self):
        return self

    def __next__(self):
        try:
            return next(self._iter)
        except StopIteration:
            if self._erro:
                raise self._erro from None
            raise

    def close(self):
        self.fechado += 1


def test_stream_do_sdk_e_fechado_ao_terminar_ao_errar_e_ao_interromper():
    ok = FluxoSdkFalso([_pedaco("a"), _pedaco(usage=_usage())])
    cliente, _, _ = _cliente([ok])
    assert list(cliente.transmitir(MSGS)) == ["a"] and ok.fechado == 1

    quebra = FluxoSdkFalso([_pedaco("a")], erro_no_fim=openai.APIConnectionError(request=PEDIDO))
    cliente, _, _ = _cliente([quebra])
    with pytest.raises(ErroLLM):
        list(cliente.transmitir(MSGS))
    assert quebra.fechado == 1

    longo = FluxoSdkFalso([_pedaco("a"), _pedaco("b"), _pedaco(usage=_usage())])
    cliente, _, _ = _cliente([longo])
    fluxo = cliente.transmitir(MSGS)
    iterador = iter(fluxo)
    next(iterador)
    iterador.close()
    assert longo.fechado == 1
    r = fluxo.registro
    assert r.erro_tipo == "StreamInterrompido" and (r.tokens_entrada, r.custo_usd) == (None, None)


def test_falha_ao_fechar_o_stream_nao_mascara_o_resultado():
    class FechaMal(FluxoSdkFalso):
        def close(self):
            raise RuntimeError("boom")

    cliente, _, _ = _cliente([FechaMal([_pedaco("a"), _pedaco(usage=_usage())])])
    assert list(cliente.transmitir(MSGS)) == ["a"]


def test_streaming_interrompido_apos_primeiro_pedaco_nao_retenta():
    def gerador():
        yield _pedaco("parcial")
        raise openai.RateLimitError("limite", response=httpx.Response(429, request=PEDIDO), body=None)

    registrador = RegistradorMemoria()
    cliente, sdk, esperas = _cliente([gerador()], registrador=registrador)
    fluxo = cliente.transmitir(MSGS)
    with pytest.raises(ErroLLM) as exc:
        list(fluxo)
    assert exc.value.tipo == "RateLimitError"
    assert len(sdk.chamadas) == 1 and esperas == []  # sem retentativa depois do 1o pedaco
    r = registrador.registros[0]
    assert (r.sucesso, r.tentativas, r.erro_tipo) == (False, 1, "RateLimitError")
    assert r.primeiro_token_ms is not None


def test_streaming_429_esgota_tentativas_na_abertura():
    cliente, sdk, esperas = _cliente([_erro_429()] * 3)
    fluxo = cliente.transmitir(MSGS)
    with pytest.raises(ErroLLM) as exc:
        list(fluxo)
    assert exc.value.tipo == "RateLimitError" and exc.value.registro is fluxo.registro
    assert len(sdk.chamadas) == 3 and esperas == [0.5, 1.0]
    assert fluxo.registro.tentativas == 3 and fluxo.registro.primeiro_token_ms is None


def test_backoff_respeita_o_teto():
    cliente, _, esperas = _cliente([_erro_429()] * 6, extras=5)
    with pytest.raises(ErroLLM):
        cliente.completar(MSGS)
    assert esperas == [0.5, 1.0, 2.0, 4.0, 8.0]


def test_embeddings_429_esgota_e_registra_tentativas_do_lote():
    registrador = RegistradorMemoria()
    cliente, sdk, esperas = _cliente([_erro_429()] * 3, registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        cliente.embeddings(["a", "b"])
    assert exc.value.tipo == "RateLimitError" and len(sdk.chamadas) == 3 and esperas == [0.5, 1.0]
    assert registrador.registros[0].tentativas == 3 and not registrador.registros[0].sucesso


def test_estruturado_sem_usage_e_erro_definitivo_nao_vazam_conteudo():
    registrador = RegistradorMemoria()
    cliente, _, _ = _cliente([_erro_400("CPF 111.222.333-44 no prompt")], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        cliente.completar_estruturado(MSGS, Saida)
    texto = str(exc.value) + repr(exc.value.registro) + repr(registrador.registros)
    assert "111.222.333-44" not in texto and exc.value.tipo == "BadRequestError"


def test_log_de_erro_em_streaming_nao_vaza_conteudo():
    fluxo_log = io.StringIO()
    manipulador = logging.StreamHandler(fluxo_log)
    manipulador.setFormatter(FormatadorJson())
    logger = logging.getLogger("teste_lacunas_stream")
    logger.handlers = [manipulador]
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    cliente, _, _ = _cliente(
        [_erro_400("email ana@exemplo.gov.br e CPF 111.222.333-44")], registrador=RegistradorLog(logger)
    )
    with pytest.raises(ErroLLM):
        list(cliente.transmitir(MSGS, prompt_versao="p@1.0.0"))
    saida = fluxo_log.getvalue()
    assert "111.222.333-44" not in saida and "ana@exemplo" not in saida and "Oi, tudo bem" not in saida
    assert json.loads(saida.strip().splitlines()[-1])["erro_tipo"] == "BadRequestError"


# ---------------------------------------------------------------- ajustes da revisão do PR #103 (#150)


def _erro_429_com(code=None, cabecalhos=None):
    resposta = httpx.Response(429, request=PEDIDO, headers=cabecalhos or {})
    corpo = {"message": "limite", "code": code} if code else None
    return openai.RateLimitError("limite", response=resposta, body=corpo)


def test_cota_esgotada_nao_e_retentada():
    registrador = RegistradorMemoria()
    cliente, sdk, esperas = _cliente(
        [_erro_429_com("insufficient_quota"), _resposta()], registrador=registrador
    )
    with pytest.raises(ErroLLM) as exc:
        cliente.completar(MSGS)
    assert exc.value.tipo == "CotaEsgotada" and len(sdk.chamadas) == 1 and esperas == []
    assert registrador.registros[0].tentativas == 1 and not registrador.registros[0].sucesso


def test_429_de_taxa_continua_sendo_retentado():
    cliente, _, esperas = _cliente([_erro_429_com("rate_limit_exceeded"), _resposta()])
    assert cliente.completar(MSGS).texto == "ola" and esperas == [0.5]


@pytest.mark.parametrize(
    ("cabecalhos", "espera"),
    [
        ({"retry-after": "3"}, 3.0),
        ({"retry-after-ms": "2500"}, 2.5),
        ({"retry-after": "0.1"}, 0.5),  # menor que o backoff: fica o backoff
        ({"retry-after": "Wed, 21 Oct 2026 07:28:00 GMT"}, 0.5),  # data HTTP: ignora
        ({"retry-after": "-4"}, 0.5),
        ({"retry-after": "nan"}, 0.5),
    ],
)
def test_respeita_retry_after(cabecalhos, espera):
    cliente, _, esperas = _cliente([_erro_429_com(cabecalhos=cabecalhos), _resposta()])
    cliente.completar(MSGS)
    assert esperas == [pytest.approx(espera)]


def test_retry_after_maior_que_o_prazo_vira_prazo_esgotado_sem_dormir():
    cliente, _, esperas = _cliente([_erro_429_com(cabecalhos={"retry-after": "600"}), _resposta()])
    assert cliente.completar(MSGS).texto == "ola"  # Retry-After limitado a 30 s; cabe no prazo de 60 s
    assert esperas == [30.0]
    cfg = ConfiguracaoLLM(modelo="m-teste", prazo_total_s=10)
    sdk2 = SdkFalso([_erro_429_com(cabecalhos={"retry-after": "20"}), _resposta()])
    esperas2: list[float] = []
    curto = ClienteOpenAI(
        cfg, cliente_sdk=sdk2, dormir=esperas2.append, relogio=Relogio(), aleatorio=lambda: 0.0
    )
    with pytest.raises(ErroLLM) as exc2:
        curto.completar(MSGS)
    assert exc2.value.tipo == "PrazoEsgotado" and esperas2 == [] and len(sdk2.chamadas) == 1


def test_jitter_aumenta_a_espera_ate_25_por_cento_sem_passar_do_teto():
    cliente, _, esperas = _cliente([_erro_429()] * 6, extras=5, aleatorio=lambda: 0.999)
    with pytest.raises(ErroLLM):
        cliente.completar(MSGS)
    assert esperas[:4] == [pytest.approx(v * 1.24975) for v in (0.5, 1.0, 2.0, 4.0)]
    assert esperas[4] == 8.0  # teto BACKOFF_MAX_S


def test_erro_de_finish_reason_registra_o_usage_gasto():
    registrador = RegistradorMemoria()
    completion = SimpleNamespace(usage=_usage(100, 50), choices=[])
    erro = openai.LengthFinishReasonError(completion=completion)
    cliente, _, _ = _cliente([erro], registrador=registrador)
    with pytest.raises(ErroLLM) as exc:
        cliente.completar_estruturado(MSGS, BaseModel)
    r = registrador.registros[0]
    assert exc.value.tipo == "SaidaInvalida" and (r.tokens_entrada, r.tokens_saida) == (100, 50)
    assert r.custo_usd == pytest.approx(0.0002)


def test_embeddings_vazio_nao_vai_para_a_auditoria():
    registrador = RegistradorMemoria()
    cliente, _, _ = _cliente([], registrador=registrador)
    resp = cliente.embeddings([])
    assert resp.registro.tokens_entrada == 0 and registrador.registros == []


def test_fluxo_texto_nao_pode_ser_iterado_duas_vezes():
    cliente, sdk, _ = _cliente([iter([_pedaco("oi"), _pedaco(usage=_usage())])])
    fluxo = cliente.transmitir(MSGS)
    assert "".join(fluxo) == "oi"
    with pytest.raises(RuntimeError, match="uma vez"):
        list(fluxo)
    assert len(sdk.chamadas) == 1


def test_max_tokens_saida_padrao_vem_da_configuracao():
    sdk = SdkFalso([_resposta(), _resposta()])
    cliente = ClienteOpenAI(ConfiguracaoLLM(modelo="m-teste", max_tokens_saida=300), cliente_sdk=sdk)
    cliente.completar(MSGS)
    cliente.completar(MSGS, max_tokens_saida=50)  # quem chama ainda manda
    assert [c["max_completion_tokens"] for c in sdk.chamadas] == [300, 50]
    sem_teto, sdk2, _ = _cliente([_resposta()])
    sem_teto.completar(MSGS)
    assert "max_completion_tokens" not in sdk2.chamadas[0]


def test_configuracao_le_llm_max_tokens_saida():
    assert carregar_configuracao_llm({"LLM_MAX_TOKENS_SAIDA": "800"}).max_tokens_saida == 800
    assert carregar_configuracao_llm({}).max_tokens_saida is None
    with pytest.raises(ValueError):
        carregar_configuracao_llm({"LLM_MAX_TOKENS_SAIDA": "0"})


def test_finish_reason_length_marca_resposta_truncada():
    resposta = _resposta("meio texto")
    resposta.choices[0].finish_reason = "length"
    cliente, _, _ = _cliente([resposta, _resposta()])
    assert cliente.completar(MSGS).truncada is True
    assert cliente.completar(MSGS).truncada is False


def test_streaming_com_finish_reason_length_marca_fluxo_truncado():
    final = SimpleNamespace(
        choices=[SimpleNamespace(delta=SimpleNamespace(content=None), finish_reason="length")], usage=None
    )
    cliente, _, _ = _cliente([iter([_pedaco("oi"), final, _pedaco(usage=_usage())])])
    fluxo = cliente.transmitir(MSGS)
    assert "".join(fluxo) == "oi" and fluxo.truncada is True


def test_consolidar_usa_a_duracao_da_execucao_quando_informada():
    cliente, _, _ = _cliente([_resposta(), _resposta()])
    a = cliente.completar(MSGS, prompt_versao="p@1.0.0").registro
    b = cliente.completar(MSGS, prompt_versao="p@1.0.0").registro
    assert consolidar_execucao("e1", [a, b], duracao_ms=9000)["latencia_ms"] == 9000
    assert consolidar_execucao("e1", [a, b])["latencia_ms"] == a.latencia_ms + b.latencia_ms
    nao_medida = a.model_copy(update={"latencia_ms": None})
    assert consolidar_execucao("e1", [nao_medida, b])["latencia_ms"] is None
