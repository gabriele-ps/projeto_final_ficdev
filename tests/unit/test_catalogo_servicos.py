"""Testes do catálogo de serviços (config/dominio/servicos.json) e do seu schema (#12)."""

from __future__ import annotations

import copy
import importlib.util
import json
import re
import shutil
from collections.abc import Callable
from pathlib import Path
from types import ModuleType

import jsonschema
import pytest
import yaml

from seplag_ia.ia.solicitacao.regras import CAMPOS_ESPERADOS

RAIZ = Path(__file__).resolve().parents[2]
CATALOGO = RAIZ / "config" / "dominio" / "servicos.json"
ESQUEMA = RAIZ / "contracts" / "schemas" / "servicos.v1.json"
FONTE = {"documento_id": "SEP07-DOC-001", "trecho": "trecho fictício de teste"}


@pytest.fixture
def catalogo() -> dict:
    return json.loads(CATALOGO.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def esquema() -> jsonschema.Draft202012Validator:
    conteudo = json.loads(ESQUEMA.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(conteudo)
    return jsonschema.Draft202012Validator(conteudo)


@pytest.fixture(scope="module")
def openapi() -> dict:
    return yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "validar_contratos", RAIZ / "scripts" / "validar_contratos.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_catalogo_valido(catalogo: dict, esquema: jsonschema.Draft202012Validator) -> None:
    assert [e.message for e in esquema.iter_errors(catalogo)] == []


def test_catalogo_igual_a_tabela_dos_requisitos(catalogo: dict) -> None:
    """Código, nome, tag e tipo de atendimento batem com docs/01 §2."""
    texto = (RAIZ / "docs" / "01-requisitos-e-regras.md").read_text(encoding="utf-8")
    linhas = re.findall(r"^\| (SEP\d{2}|GERAL) \| ([^|]+) \| `([^`]+)` \| ([^|]+) \|$", texto, re.M)
    esperado = [(c, n.strip(), t, a.strip().replace("**", "")) for c, n, t, a in linhas]
    assert len(esperado) == 11
    obtido = [(s["codigo"], s["nome"], s["tag"], s["tipo_atendimento"]) for s in catalogo["servicos"]]
    assert obtido == esperado


def test_solicitacao_formal_so_onde_o_tipo_de_atendimento_preve(catalogo: dict) -> None:
    for s in catalogo["servicos"]:
        assert s["aceita_solicitacao_formal"] == ("solicitação" in s["tipo_atendimento"].lower()), s["codigo"]


def test_prazos_sem_fonte_sao_simulacao(catalogo: dict) -> None:
    for s in catalogo["servicos"]:
        assert s["prazo_interno_simulacao"] is (s["fonte_prazo"] is None), s["codigo"]


def test_compativel_com_a_api(catalogo: dict, openapi: dict) -> None:
    """Todo serviço do catálogo atende ao schema ServicoAdmin do contrato OpenAPI."""
    validador = jsonschema.Draft202012Validator(
        {"$ref": "#/components/schemas/ServicoAdmin", "components": openapi["components"]}
    )
    for s in catalogo["servicos"]:
        assert [e.message for e in validador.iter_errors(s)] == [], s["codigo"]


def _duplicar_codigo(c: dict) -> None:
    c["servicos"][1]["codigo"] = "SEP01"


def _remover_servico(c: dict) -> None:
    c["servicos"].pop()


def _prazo_legal_sem_fonte(c: dict) -> None:
    c["servicos"][0]["prazo_interno_simulacao"] = False


def _simulacao_com_fonte(c: dict) -> None:
    c["servicos"][0]["fonte_prazo"] = FONTE


def _canal_sem_fonte(c: dict) -> None:
    c["servicos"][0]["canais_oficiais"] = [{"nome": "Canal fictício", "url": "https://exemplo.gov.br"}]


def _opcao_sem_opcoes(c: dict) -> None:
    c["servicos"][0]["campos_obrigatorios"] = [
        {"nome": "tipo", "rotulo": "Tipo", "tipo": "opcao", "parametro_interno_simulacao": True}
    ]


def _campo_sem_origem(c: dict) -> None:
    del c["servicos"][0]["campos_obrigatorios"][0]["parametro_interno_simulacao"]


def _campo_oficial_sem_fonte(c: dict) -> None:
    c["servicos"][0]["campos_obrigatorios"][0]["parametro_interno_simulacao"] = False


def _campo_simulado_com_fonte(c: dict) -> None:
    c["servicos"][0]["campos_obrigatorios"][0]["fonte"] = FONTE


def _documento_sem_fonte(c: dict) -> None:
    c["servicos"][0]["documentos"] = [{"nome": "Documento fictício"}]


def _prazo_zero(c: dict) -> None:
    c["servicos"][0]["prazo_complementacao_dias"] = 0


def _campo_desconhecido(c: dict) -> None:
    c["servicos"][0]["extra"] = 1


def _opcoes_em_campo_texto(c: dict) -> None:
    c["servicos"][0]["campos_obrigatorios"] = [
        {"nome": "tipo", "rotulo": "Tipo", "tipo": "texto", "opcoes": ["A"]}
        | {"parametro_interno_simulacao": True}
    ]


def _nome_em_branco(c: dict) -> None:
    c["servicos"][0]["nome"] = "   "


def _url_com_espacos(c: dict) -> None:
    c["servicos"][0]["canais_oficiais"] = [{"nome": "Canal", "url": "https:// nao e url", "fonte": FONTE}]


def _seis_perguntas(c: dict) -> None:
    c["servicos"][0]["perguntas_exemplo"] = [f"Pergunta fictícia {n}?" for n in range(6)]


def _pergunta_curta(c: dict) -> None:
    c["servicos"][0]["perguntas_exemplo"] = ["Curta?"]


def _pergunta_repetida(c: dict) -> None:
    c["servicos"][0]["perguntas_exemplo"] = ["Pergunta fictícia?"] * 2


@pytest.mark.parametrize(
    "estragar",
    [
        _duplicar_codigo,
        _remover_servico,
        _prazo_legal_sem_fonte,
        _simulacao_com_fonte,
        _canal_sem_fonte,
        _opcao_sem_opcoes,
        _campo_sem_origem,
        _campo_oficial_sem_fonte,
        _campo_simulado_com_fonte,
        _documento_sem_fonte,
        _prazo_zero,
        _campo_desconhecido,
        _opcoes_em_campo_texto,
        _nome_em_branco,
        _url_com_espacos,
        _seis_perguntas,
        _pergunta_curta,
        _pergunta_repetida,
    ],
)
def test_schema_rejeita(
    catalogo: dict, esquema: jsonschema.Draft202012Validator, estragar: Callable[[dict], None]
) -> None:
    alterado = copy.deepcopy(catalogo)
    estragar(alterado)
    assert not esquema.is_valid(alterado)


def test_servico_preenchido_atende_ao_schema_e_a_api(
    catalogo: dict, esquema: jsonschema.Draft202012Validator, openapi: dict
) -> None:
    catalogo["servicos"][0].update(
        prazo_interno_simulacao=False,
        perguntas_exemplo=["Pergunta fictícia de teste?"],
        fonte_prazo=FONTE,
        canais_oficiais=[{"nome": "Canal fictício", "url": "https://exemplo.gov.br", "fonte": FONTE}],
        campos_obrigatorios=[
            {"nome": "tipo", "rotulo": "Tipo", "tipo": "opcao", "opcoes": ["A"]}
            | {"parametro_interno_simulacao": False, "fonte": FONTE}
        ],
        anexos_obrigatorios=["Documento fictício"],
        documentos=[
            {"nome": "Documento fictício", "fonte": FONTE},
            {"nome": "Outro documento", "quando": "Caso fictício", "fonte": FONTE},
        ],
    )
    assert esquema.is_valid(catalogo)
    api = {"$ref": "#/components/schemas/ServicoAdmin", "components": openapi["components"]}
    assert jsonschema.Draft202012Validator(api).is_valid(catalogo["servicos"][0])


def test_script_aceita_o_catalogo_do_repositorio(script: ModuleType) -> None:
    assert script._validar_config_dominio(CATALOGO, ESQUEMA) == 0


@pytest.mark.parametrize(
    ("conteudo", "mensagem"),
    [(None, "arquivo ausente"), ("{", "ERRO"), ('{"schema_version": "1.0"}', "servicos")],
)
def test_script_acusa_catalogo_ruim(
    script: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture, conteudo: str | None, mensagem: str
) -> None:
    arquivo = tmp_path / "servicos.json"
    if conteudo is not None:
        arquivo.write_text(conteudo, encoding="utf-8")
    assert script._validar_config_dominio(arquivo, ESQUEMA) == 1
    assert mensagem in capsys.readouterr().out


@pytest.mark.parametrize("conteudo", [None, "{", '{"type": "inexistente"}'])
def test_script_acusa_schema_ruim(
    script: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture, conteudo: str | None
) -> None:
    esquema_ruim = tmp_path / "servicos.v1.json"
    if conteudo is not None:
        esquema_ruim.write_text(conteudo, encoding="utf-8")
    assert script._validar_config_dominio(CATALOGO, esquema_ruim) == 1
    assert "servicos.v1.json" in capsys.readouterr().out


def test_perguntas_de_exemplo_sao_opcionais(catalogo: dict, esquema: jsonschema.Draft202012Validator) -> None:
    del catalogo["servicos"][0]["perguntas_exemplo"]
    assert esquema.is_valid(catalogo)


@pytest.mark.parametrize(
    ("lote", "mudanca", "erros"),
    [
        ("SEP01", {}, 0),
        ("SEP01", {"respondivel": False}, 1),
        ("SEP01", {"fatos_ids": []}, 1),
        ("SEP01", {"fatos_ids": ["SEP01-FATO-999"]}, 1),
        ("SEP01", {"pergunta": "Outra pergunta fictícia?"}, 1),
        ("SEP02", {}, 1),
        (None, {}, 1),  # sem curadoria não há pergunta
    ],
)
def test_pergunta_de_exemplo_precisa_ter_resposta_no_acervo(
    script: ModuleType,
    catalogo: dict,
    tmp_path: Path,
    capsys: pytest.CaptureFixture,
    lote: str | None,
    mudanca: dict,
    erros: int,
) -> None:
    pergunta = "Pergunta fictícia de teste?"
    _sem_perguntas(catalogo)
    catalogo["servicos"][0]["perguntas_exemplo"] = [pergunta]
    arquivo = tmp_path / "servicos.json"
    arquivo.write_text(json.dumps(catalogo), encoding="utf-8")
    lotes = []
    if lote:
        item = {"pergunta": pergunta, "respondivel": True, "fatos_ids": ["SEP01-FATO-001"]} | mudanca
        lotes = [tmp_path / "lote.json"]
        lotes[0].write_text(
            json.dumps({"lote": lote, "fatos": [{"id": "SEP01-FATO-001"}], "perguntas_exemplo": [item]}),
            encoding="utf-8",
        )
    assert script._validar_perguntas(arquivo, lotes) == erros
    assert (pergunta in capsys.readouterr().out) == bool(erros)


def _sem_perguntas(catalogo: dict) -> None:
    """Tira as perguntas reais, para o teste conferir só as que ele põe."""
    for servico in catalogo["servicos"]:
        servico["perguntas_exemplo"] = []


def _gravar_catalogo(pasta: Path, catalogo: dict, perguntas: dict[int, list[str]]) -> Path:
    _sem_perguntas(catalogo)
    for indice, textos in perguntas.items():
        catalogo["servicos"][indice]["perguntas_exemplo"] = textos
    arquivo = pasta / "servicos.json"
    arquivo.write_text(json.dumps(catalogo), encoding="utf-8")
    return arquivo


def _gravar_lote(pasta: Path, codigo: str, *perguntas: str) -> Path:
    fato = f"{codigo}-FATO-001"
    itens = [{"pergunta": p, "respondivel": True, "fatos_ids": [fato]} for p in perguntas]
    arquivo = pasta / f"{codigo}.json"
    dados = {"lote": codigo, "fatos": [{"id": fato}], "perguntas_exemplo": itens}
    arquivo.write_text(json.dumps(dados), encoding="utf-8")
    return arquivo


@pytest.mark.parametrize("caractere", ["\n", "\r", "\t", "\x00", "\x1b", "\x7f", "\x85", "\u2028"])
@pytest.mark.parametrize(
    "modelo", ["Qual o{}prazo fictício?", "{}Qual o prazo fictício?", "Qual o prazo fictício?{}"]
)
def test_pergunta_com_caractere_de_controle_e_recusada(
    catalogo: dict, esquema: jsonschema.Draft202012Validator, modelo: str, caractere: str
) -> None:
    catalogo["servicos"][0]["perguntas_exemplo"] = [modelo.format(" ")]
    assert esquema.is_valid(catalogo)
    catalogo["servicos"][0]["perguntas_exemplo"] = [modelo.format(caractere)]
    assert not esquema.is_valid(catalogo)


def test_pergunta_nao_injeta_comando_no_log(
    script: ModuleType, catalogo: dict, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    arquivo = _gravar_catalogo(tmp_path, catalogo, {0: ["Qual o prazo?\n::error title=x::injetado"]})
    assert script._validar_perguntas(arquivo, []) == 1
    linhas = capsys.readouterr().out.splitlines()
    assert len(linhas) == 1
    assert linhas[0].startswith("ERRO ") and "injetado" in linhas[0]


@pytest.mark.parametrize("dado", ["999.982.247-99", "pessoa@exemplo.com", "(65) 99999-9999"])
def test_pergunta_com_dado_pessoal_e_recusada_e_nao_vai_para_o_log(
    script: ModuleType, catalogo: dict, tmp_path: Path, capsys: pytest.CaptureFixture, dado: str
) -> None:
    """Mesmo que o lote traga a pergunta igual."""
    pergunta = f"Meu dado é {dado}, qual o prazo?"
    arquivo = _gravar_catalogo(tmp_path, catalogo, {0: [pergunta]})
    assert script._validar_perguntas(arquivo, [_gravar_lote(tmp_path, "SEP01", pergunta)]) == 1
    saida = capsys.readouterr().out
    assert "CPF, e-mail ou telefone" in saida
    assert dado not in saida


@pytest.mark.parametrize(
    "conteudo", [b"{ruim", b"\xff", b"[]", b"{}", b'{"lote": "SEP02", "fatos": [1]}', None]
)
def test_lote_ilegivel_conta_um_erro_e_nao_esconde_os_outros(
    script: ModuleType, catalogo: dict, tmp_path: Path, capsys: pytest.CaptureFixture, conteudo: bytes | None
) -> None:
    boa, sem_lote = "Pergunta fictícia de teste?", "Pergunta fictícia sem resposta?"
    ruim = tmp_path / "SEP02.json"
    if conteudo is not None:
        ruim.write_bytes(conteudo)
    lotes = [ruim, _gravar_lote(tmp_path, "SEP01", boa)]
    arquivo = _gravar_catalogo(tmp_path, catalogo, {0: [boa], 1: ["Pergunta não conferida?"]})
    assert script._validar_perguntas(arquivo, lotes) == 1
    assert "SEP02.json: lote ilegível" in capsys.readouterr().out
    # O lote ruim não impede de acusar a pergunta errada de outro serviço.
    arquivo = _gravar_catalogo(tmp_path, catalogo, {0: [boa, sem_lote]})
    assert script._validar_perguntas(arquivo, lotes) == 2
    assert sem_lote in capsys.readouterr().out


@pytest.mark.parametrize("conteudo", ["{", "[]", "{}", '{"servicos": [{}]}'])
def test_catalogo_invalido_nao_quebra_o_script(
    script: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, conteudo: str
) -> None:
    """As perguntas só são conferidas num catálogo que passou pelo schema."""
    shutil.copytree(RAIZ / "contracts", tmp_path / "contracts")
    (tmp_path / "config" / "dominio").mkdir(parents=True)
    (tmp_path / "config" / "dominio" / "servicos.json").write_text(conteudo, encoding="utf-8")
    monkeypatch.setattr(script, "RAIZ", tmp_path)
    assert script.main() == 1


def test_script_confere_as_perguntas(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    """O comando do CI chama a conferência e falha com ela."""
    monkeypatch.setattr(script, "_validar_perguntas", lambda catalogo, lotes: 1)
    assert script.main() == 1


def test_limites_das_perguntas(catalogo: dict, esquema: jsonschema.Draft202012Validator) -> None:
    catalogo["servicos"][0]["perguntas_exemplo"] = ["a" * 10, "a" * 200, "b" * 10, "c" * 10, "d" * 10]
    assert esquema.is_valid(catalogo)
    for ruim in ("a" * 9, "a" * 201, " " * 10):
        catalogo["servicos"][0]["perguntas_exemplo"] = [ruim]
        assert not esquema.is_valid(catalogo), ruim


def test_perguntas_do_repositorio_vem_do_acervo(script: ModuleType) -> None:
    assert script._validar_perguntas(CATALOGO, sorted(RAIZ.glob("data/acervo/gemini/*.json"))) == 0


# --- exigências com fonte (#44) ---
LOTES = sorted(RAIZ.glob("data/acervo/gemini/*.json"))


def test_exigencias_do_repositorio_tem_fonte_no_acervo(script: ModuleType) -> None:
    assert script._validar_fontes(CATALOGO, LOTES) == 0


def test_fonte_com_trecho_mudado_e_recusada(
    script: ModuleType, catalogo: dict, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    sep07 = next(s for s in catalogo["servicos"] if s["codigo"] == "SEP07")
    sep07["documentos"][0]["fonte"]["trecho"] += " mudado"
    arquivo = _gravar_catalogo(tmp_path, catalogo, {})
    assert script._validar_fontes(arquivo, LOTES) == 1
    assert "SEP07" in capsys.readouterr().out


def test_lote_ilegivel_nao_sustenta_fonte(script: ModuleType, tmp_path: Path) -> None:
    ruim = tmp_path / "SEP07.json"
    ruim.write_text("{", encoding="utf-8")
    documentos = sum(
        len(s.get("documentos", [])) for s in json.loads(CATALOGO.read_text(encoding="utf-8"))["servicos"]
    )
    assert script._validar_fontes(CATALOGO, [ruim]) == documentos > 0


def test_anexo_obrigatorio_e_so_o_documento_sem_condicao(
    script: ModuleType, catalogo: dict, tmp_path: Path
) -> None:
    """Documento que depende do caso não pode ser cobrado de todos."""
    sep07 = next(s for s in catalogo["servicos"] if s["codigo"] == "SEP07")
    sep07["anexos_obrigatorios"] = [sep07["documentos"][0]["nome"]]
    assert script._validar_fontes(_gravar_catalogo(tmp_path, catalogo, {}), LOTES) == 1
    del sep07["documentos"][0]["quando"]
    assert script._validar_fontes(_gravar_catalogo(tmp_path, catalogo, {}), LOTES) == 0


def test_script_confere_as_fontes(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(script, "_validar_fontes", lambda catalogo, lotes: 1)
    assert script.main() == 1


def test_campos_do_catalogo_sao_os_que_a_ia_procura(catalogo: dict) -> None:
    """Se divergirem, o formulário pede uma coisa e a IA cobra outra."""
    for servico in catalogo["servicos"]:
        nomes = tuple(c["nome"] for c in servico["campos_obrigatorios"])
        formal = servico["aceita_solicitacao_formal"]
        assert nomes == (CAMPOS_ESPERADOS[servico["codigo"]] if formal else ()), servico["codigo"]


def test_catalogo_so_usa_trecho_conferido_e_vigente(catalogo: dict) -> None:
    """Nada do catálogo se apoia em trecho da lista de lacunas nem em documento revogado (#105)."""
    lacunas = (RAIZ / "docs" / "dados" / "lacunas-acervo.md").read_text(encoding="utf-8")
    a_conferir = set(re.findall(r"^\| ((?:SEP\d{2}|GERAL)-FATO-\d{3}) \|", lacunas, re.M))
    assert a_conferir
    for servico in catalogo["servicos"]:
        lote = json.loads(
            (RAIZ / "data" / "acervo" / "gemini" / f"{servico['codigo']}.json").read_text(encoding="utf-8")
        )
        usados = {
            fato
            for q in lote["perguntas_exemplo"]
            if q["pergunta"] in servico["perguntas_exemplo"]
            for fato in q["fatos_ids"]
        }
        trechos = {(d["fonte"]["documento_id"], d["fonte"]["trecho"]) for d in servico.get("documentos", [])}
        usados |= {f["id"] for f in lote["fatos"] if (f["documento_id"], f.get("trecho_literal")) in trechos}
        assert len(servico["perguntas_exemplo"]) == 2 and not usados & a_conferir, servico["codigo"]
        revogados = {d["id"] for d in lote["documentos"] if d["vigencia"]["situacao"] == "revogado"}
        assert not {f["documento_id"] for f in lote["fatos"] if f["id"] in usados} & revogados
