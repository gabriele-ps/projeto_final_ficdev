"""Testes de scripts/validar_acervo.py (#13). Todo o conteúdo dos lotes aqui é fictício."""

from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

RAIZ = Path(__file__).resolve().parents[2]
SCRIPT = RAIZ / "scripts" / "validar_acervo.py"
TRECHO = "Trecho fictício criado apenas para teste."

Lote = dict[str, Any]
Rodar = Callable[..., tuple[int, str]]


@pytest.fixture(scope="module")
def validador() -> ModuleType:
    spec = importlib.util.spec_from_file_location("validar_acervo", SCRIPT)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


@pytest.fixture
def lote() -> Lote:
    """Lote fictício completo, sem erros nem avisos."""
    doc, fato = "SEP07-DOC-001", "SEP07-FATO-001"
    return {
        "schema_version": "1.0",
        "lote": "SEP07",
        "data_pesquisa": "2026-01-15",
        "pesquisador": "teste",
        "documentos": [
            {
                "id": doc,
                "titulo": "Documento fictício de teste",
                "orgao": "Órgão Fictício",
                "tipo": "manual",
                "formato": "PDF",
                "url": "https://exemplo.invalid/manual",
                "url_arquivo": None,
                "data_publicacao": None,
                "data_acesso": "2026-01-15",
                "vigencia": {"situacao": "desconhecida", "inicio": None, "fim": None},
                "servicos_relacionados": ["SEP07"],
                "finalidade": "Servir de exemplo nos testes.",
                "confiabilidade": "nao_oficial",
            }
        ],
        "fatos": [
            {
                "id": fato,
                "servico": "SEP07",
                "tipo_fato": "definicao",
                "afirmacao": "Afirmação fictícia de teste.",
                "trecho_literal": TRECHO,
                "documento_id": doc,
                "localizacao": {"pagina": 1},
                "confianca": "baixa",
            }
        ],
        "regras_negocio_candidatas": [
            {
                "id": "SEP07-RN-001",
                "servico": "SEP07",
                "descricao": "SE teste ENTÃO teste",
                "condicao": "teste",
                "consequencia": "teste",
                "documento_id": doc,
                "trecho_literal": TRECHO,
            }
        ],
        "campos_solicitacao_sugeridos": [
            {
                "servico": "SEP07",
                "campo": "campo_teste",
                "obrigatorio": False,
                "descricao": "x",
                "documento_id": doc,
            },
            {"servico": "SEP07", "campo": "sem_documento", "obrigatorio": True, "descricao": "x"},
        ],
        "faq": [{"pergunta": "Teste?", "resposta_curta": "Teste.", "fatos_ids": [fato]}],
        "perguntas_exemplo": [
            {"pergunta": "A?", "respondivel": True, "fatos_ids": [fato], "resposta_esperada": "x"},
            {"pergunta": "B?", "respondivel": False, "fatos_ids": [], "resposta_esperada": "x"},
            {"pergunta": "C?", "respondivel": False, "fatos_ids": [], "resposta_esperada": "x"},
        ],
        "canais_atendimento": [
            {
                "nome": "Canal fictício",
                "tipo": "portal",
                "endereco_ou_url": "https://exemplo.invalid",
                "documento_id": None,
            }
        ],
        "lacunas": [],
    }


@pytest.fixture
def rodar(validador: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture) -> Rodar:
    """Grava o conteúdo em um arquivo temporário e devolve (código de saída, saída)."""

    def _rodar(conteudo: Any, nome: str = "SEP07.json") -> tuple[int, str]:
        if isinstance(conteudo, dict):
            conteudo = json.dumps(conteudo, ensure_ascii=False)
        if isinstance(conteudo, str):
            conteudo = conteudo.encode("utf-8")
        arquivo = tmp_path / nome
        arquivo.write_bytes(conteudo)
        codigo = validador.main([str(arquivo)])
        return codigo, capsys.readouterr().out

    return _rodar


def test_lote_valido_passa_sem_avisos(rodar: Rodar, lote: Lote) -> None:
    codigo, saida = rodar(lote)
    assert (codigo, saida) == (0, "acervo ok: 1 lote(s), 0 erro(s), 0 aviso(s)\n")


# --- leitura do arquivo ---


@pytest.mark.parametrize(
    ("conteudo", "esperado"),
    [
        ('{\n  "lote": "SEP07",\n}', "JSON malformado na linha"),
        ('{"lote": "SEP07"', "JSON malformado na linha 1"),
        ("", "está vazio"),
        ("```json\n{}\n```", "marcação markdown"),
        (b"\xef\xbb\xbf{}", "sem BOM"),
        ('{"lote": "Ó"}'.encode("latin-1"), "não está em UTF-8"),
        ('{"lote": NaN}', "NaN não existe em JSON"),
        ("[" * 200_000, "JSON malformado"),
        ("null", "esperado objeto, recebido null"),
        ("[]", "esperado objeto, recebido []"),
    ],
    ids=["virgula", "truncado", "vazio", "markdown", "bom", "latin1", "nan", "aninhado", "null", "lista"],
)
def test_arquivo_ilegivel_e_erro_claro(rodar: Rodar, conteudo: str | bytes, esperado: str) -> None:
    codigo, saida = rodar(conteudo)
    assert codigo == 1
    assert esperado in saida


def test_chave_repetida_e_erro(rodar: Rodar, lote: Lote) -> None:
    codigo, saida = rodar(json.dumps(lote)[:-1] + ', "lacunas": []}')
    assert codigo == 1
    assert 'chave "lacunas" repetida' in saida
    assert "1 erro(s)" in saida


def test_arquivo_inexistente_e_erro(
    validador: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    assert validador.main([str(tmp_path / "SEP01.json")]) == 1
    assert "não foi possível ler o arquivo" in capsys.readouterr().out


# --- schema: caminho do campo e mensagem ---


@pytest.mark.parametrize(
    ("caminho", "valor", "esperado"),
    [
        (["extra"], 1, 'campo não previsto no contrato: "extra"'),
        (["schema_version"], "2.0", 'schema_version: deve ser "1.0", recebido "2.0"'),
        (["documentos"], [], "documentos: lista com 0 item(ns); mínimo de 1"),
        (
            ["documentos", 0, "tipo"],
            "blog",
            'documentos[0].tipo: valor "blog" não permitido; use um de: lei,',
        ),
        (
            ["documentos", 0, "data_publicacao"],
            "N/A",
            'valor "N/A" fora do formato esperado (ex.: 2026-12-31)',
        ),
        (["documentos", 0, "url_arquivo"], "ftp://x", "(ex.: https://exemplo.org/pagina), ou use null"),
        (
            ["fatos", 0, "id"],
            "FATO-1",
            'fatos[0].id: valor "FATO-1" fora do formato esperado (ex.: SEP07-FATO',
        ),
        (["fatos", 0, "localizacao", "pagina"], "1", "esperado número inteiro ou null, recebido"),
        (["fatos", 0, "afirmacao"], "curta", "texto com 5 caracteres; mínimo de 10"),
        (["fatos", 0, "trecho_literal"], "x" * 801, "texto com 801 caracteres; máximo de 800"),
        (["data_pesquisa"], "2026-02-30", 'data_pesquisa: a data "2026-02-30" não existe'),
        (["documentos", 0, "vigencia", "fim"], "2026-13-01", "documentos[0].vigencia.fim: a data"),
    ],
)
def test_violacao_de_contrato(
    rodar: Rodar, lote: Lote, caminho: list[str | int], valor: Any, esperado: str
) -> None:
    alvo: Any = lote
    for parte in caminho[:-1]:
        alvo = alvo[parte]
    alvo[caminho[-1]] = valor
    codigo, saida = rodar(lote)
    assert codigo == 1
    assert esperado in saida
    assert re.search(r"^ERRO .*SEP07\.json: ", saida, re.M)


def test_cada_campo_obrigatorio_ausente_e_nomeado(rodar: Rodar, lote: Lote) -> None:
    del lote["lacunas"], lote["documentos"][0]["orgao"], lote["documentos"][0]["url"]
    codigo, saida = rodar(lote)
    assert codigo == 1
    assert "SEP07.json: campo obrigatório ausente: lacunas\n" in saida
    assert "documentos[0]: campo obrigatório ausente: orgao\n" in saida
    assert "documentos[0]: campo obrigatório ausente: url\n" in saida


# --- integridade dos IDs ---


def test_lote_diverge_do_nome_do_arquivo(rodar: Rodar, lote: Lote) -> None:
    codigo, saida = rodar(lote, nome="SEP08.json")
    assert codigo == 1
    assert 'lote: "SEP07" diverge do nome do arquivo; para este lote, use "SEP07.json"' in saida


@pytest.mark.parametrize("colecao", ["documentos", "fatos", "regras_negocio_candidatas"])
def test_id_duplicado(rodar: Rodar, lote: Lote, colecao: str) -> None:
    lote[colecao].append(dict(lote[colecao][0]))
    codigo, saida = rodar(lote)
    assert codigo == 1
    assert f"{colecao}[1].id: ID" in saida
    assert f"duplicado; já usado em {colecao}[0]" in saida


def test_id_com_prefixo_de_outro_lote(rodar: Rodar, lote: Lote) -> None:
    lote["regras_negocio_candidatas"][0]["id"] = "SEP08-RN-001"
    codigo, saida = rodar(lote)
    assert codigo == 1
    assert 'regras_negocio_candidatas[0].id: ID "SEP08-RN-001" deve começar com o lote: "SEP07-"' in saida


@pytest.mark.parametrize(
    "colecao",
    ["fatos", "regras_negocio_candidatas", "campos_solicitacao_sugeridos", "canais_atendimento"],
)
def test_documento_id_orfao(rodar: Rodar, lote: Lote, colecao: str) -> None:
    lote[colecao][0]["documento_id"] = "SEP07-DOC-099"
    codigo, saida = rodar(lote)
    assert codigo == 1
    assert f'{colecao}[0].documento_id: "SEP07-DOC-099" não existe em documentos' in saida
    assert "1 erro(s)" in saida


@pytest.mark.parametrize("colecao", ["faq", "perguntas_exemplo"])
def test_fatos_ids_orfao_e_repetido(rodar: Rodar, lote: Lote, colecao: str) -> None:
    lote[colecao][0]["fatos_ids"] = ["SEP07-FATO-001", "SEP07-FATO-099", "SEP07-FATO-001"]
    codigo, saida = rodar(lote)
    assert codigo == 1
    assert f'{colecao}[0].fatos_ids[1]: "SEP07-FATO-099" não existe em fatos' in saida
    assert f'{colecao}[0].fatos_ids[2]: "SEP07-FATO-001" repetido' in saida
    assert "2 erro(s)" in saida


def test_mostra_erros_de_schema_e_de_integridade_juntos(rodar: Rodar, lote: Lote) -> None:
    del lote["lacunas"]
    lote["faq"][0]["fatos_ids"] = ["SEP07-FATO-099"]
    _, saida = rodar(lote)
    assert "campo obrigatório ausente" in saida
    assert "não existe em fatos" in saida


def test_colecao_de_tipo_errado_nao_gera_orfaos_em_cascata(rodar: Rodar, lote: Lote) -> None:
    lote["documentos"] = "x"
    codigo, saida = rodar(lote)
    assert codigo == 1
    assert "documentos: esperado lista" in saida
    assert "não existe em documentos" not in saida


@pytest.mark.parametrize("lixo", [None, 1, "x", [], {}, [None], [[1]], [{"id": []}]], ids=repr)
def test_tipos_errados_nunca_quebram_o_script(rodar: Rodar, lote: Lote, lixo: Any) -> None:
    # Alguns casos são válidos (ex.: faq = []); o que importa é não levantar exceção.
    for chave in lote:
        assert rodar(lote | {chave: lixo})[0] in (0, 1)
    for colecao in ("documentos", "fatos", "perguntas_exemplo", "canais_atendimento"):
        item = lote[colecao][0]
        for campo in item:
            assert rodar(lote | {colecao: [item | {campo: lixo}]})[0] in (0, 1)


# --- avisos não reprovam ---


def test_regras_so_do_prompt_viram_aviso(rodar: Rodar, lote: Lote) -> None:
    lote["fatos"][0]["trecho_literal"] = "x" * 601
    lote["fatos"][0]["localizacao"] = {"pagina": None}
    lote["perguntas_exemplo"][0]["fatos_ids"] = []
    lote["perguntas_exemplo"][1]["fatos_ids"] = ["SEP07-FATO-001"]
    del lote["perguntas_exemplo"][2]
    codigo, saida = rodar(lote)
    assert codigo == 0
    assert "0 erro(s), 5 aviso(s)" in saida
    for parte in ("pede até 600", "sem artigo", "sem fatos_ids", "cita fatos_ids", "pede ao menos 2"):
        assert parte in saida


# --- modo padrão (o que o CI executa) ---


def test_pasta_vazia_passa_com_mensagem(
    validador: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture
) -> None:
    (tmp_path / ".gitkeep").touch()
    monkeypatch.setattr(validador, "PASTA_LOTES", tmp_path)
    assert validador.main([]) == 0
    assert "nenhum lote" in capsys.readouterr().out


def test_pasta_ou_schema_ausente_e_erro_de_ambiente(
    validador: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(validador, "PASTA_LOTES", tmp_path / "nao_existe")
    assert validador.main([]) == 2
    monkeypatch.setattr(validador, "SCHEMA", tmp_path / "nao_existe.json")
    assert validador.main([str(tmp_path / "SEP07.json")]) == 2


def test_valida_todos_os_lotes_da_pasta(
    validador: ModuleType,
    lote: Lote,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture,
) -> None:
    (tmp_path / "SEP01.json").write_text("{", encoding="utf-8")
    (tmp_path / "SEP07.json").write_text(json.dumps(lote), encoding="utf-8")
    (tmp_path / "SEP08.JSON").write_text(json.dumps(lote), encoding="utf-8")
    monkeypatch.setattr(validador, "PASTA_LOTES", tmp_path)
    assert validador.main([]) == 1
    saida = capsys.readouterr().out
    assert "SEP01.json: JSON malformado" in saida
    assert 'SEP08.JSON: lote: "SEP07" diverge' in saida
    assert "3 lote(s), 2 erro(s)" in saida


def test_execucao_real_em_console_sem_unicode(lote: Lote, tmp_path: Path) -> None:
    lote["documentos"][0]["tipo"] = "→ 日本"
    arquivo = tmp_path / "SEP07.json"
    arquivo.write_text(json.dumps(lote), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(SCRIPT), str(arquivo)],
        capture_output=True,
        env=os.environ | {"PYTHONIOENCODING": "cp1252"},
    )
    assert proc.returncode == 1, proc.stderr
    assert b"documentos[0].tipo" in proc.stdout


def test_ci_valida_o_acervo_antes_dos_contratos() -> None:
    """validar_contratos.py também lê os lotes e termina em traceback se o JSON for malformado."""
    texto = (RAIZ / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    acervo = re.search(r"^ +run: python scripts/validar_acervo\.py$", texto, re.M)
    contratos = re.search(r"^ +run: python scripts/validar_contratos\.py$", texto, re.M)
    assert acervo
    assert contratos
    assert acervo.start() < contratos.start()


# --- lacunas encontradas no QA (#13) ---


def test_lote_minimo_so_com_campos_obrigatorios_passa(rodar: Rodar) -> None:
    """Só o que o schema exige, no lote GERAL: nenhum campo opcional e nenhum aviso de formato."""
    minimo: Lote = {
        "schema_version": "1.0",
        "lote": "GERAL",
        "data_pesquisa": "2026-01-15",
        "documentos": [
            {
                "id": "GERAL-DOC-001",
                "titulo": "Doc",
                "orgao": "x",
                "tipo": "pagina_web",
                "formato": "HTML",
                "url": "https://exemplo.invalid",
                "data_acesso": "2026-01-15",
                "vigencia": {"situacao": "vigente"},
                "servicos_relacionados": ["GERAL"],
                "finalidade": "x",
                "confiabilidade": "oficial_primaria",
            }
        ],
        "fatos": [],
        "perguntas_exemplo": [
            {"pergunta": "a", "respondivel": False, "fatos_ids": [], "resposta_esperada": "x"},
            {"pergunta": "b", "respondivel": False, "fatos_ids": [], "resposta_esperada": "x"},
        ],
        "lacunas": [],
    }
    codigo, saida = rodar(minimo, nome="GERAL.json")
    assert (codigo, saida) == (0, "acervo ok: 1 lote(s), 0 erro(s), 0 aviso(s)\n")


@pytest.mark.parametrize(
    "caminho",
    [
        ["documentos", 0, "data_publicacao"],
        ["documentos", 0, "data_acesso"],
        ["documentos", 0, "vigencia", "inicio"],
    ],
    ids=["data_publicacao", "data_acesso", "vigencia_inicio"],
)
def test_data_inexistente_em_cada_campo_de_data_do_documento(
    rodar: Rodar, lote: Lote, caminho: list[str | int]
) -> None:
    alvo: Any = lote
    for parte in caminho[:-1]:
        alvo = alvo[parte]
    alvo[caminho[-1]] = "2026-02-30"
    codigo, saida = rodar(lote)
    assert codigo == 1
    campo = ".".join(map(str, caminho)).replace(".0.", "[0].")
    assert f'{campo}: a data "2026-02-30" não existe' in saida


def test_trecho_longo_de_regra_de_negocio_vira_aviso(rodar: Rodar, lote: Lote) -> None:
    lote["regras_negocio_candidatas"][0]["trecho_literal"] = "x" * 601
    codigo, saida = rodar(lote)
    assert codigo == 0
    assert "regras_negocio_candidatas[0].trecho_literal: 601 caracteres" in saida


# --- ajustes da revisão (#13) ---


@pytest.mark.parametrize(
    ("bruto", "seguro"),
    [
        ("a\n::error::b", "a\\n::error::b"),
        ("a\r::error::b", "a\\r::error::b"),
        ("x ##[error]y", "x # #[error]y"),
        ("###[error]y", "## #[error]y"),
        ("a\u2028b\x85c", "a\\u2028b\\x85c"),
        ("a\x1b[31mb\x00", "a\\x1b[31mb\\x00"),
        ("\ud800", "\\ud800"),
        ("Órgão não é ação → 日本", "Órgão não é ação → 日本"),
    ],
)
def test_seguro_neutraliza_comandos_e_preserva_acentos(
    validador: ModuleType, bruto: str, seguro: str
) -> None:
    assert validador._seguro(bruto) == seguro


ATAQUE = "\n::error::a ##[error]b \u2028::error::c \x1b[31m"


def _sem_comandos(saida: str) -> None:
    assert "##[" not in saida
    assert all(c.isprintable() for c in saida.replace("\n", ""))
    assert all(linha.startswith(("ERRO ", "AVISO ", "acervo ")) for linha in saida.splitlines())


def test_conteudo_do_lote_nao_injeta_comando_no_log(rodar: Rodar, lote: Lote) -> None:
    lote[ATAQUE] = 1
    lote["lote"] = ATAQUE
    lote["documentos"][0]["tipo"] = ATAQUE
    lote["fatos"][0]["documento_id"] = ATAQUE
    lote["faq"][0]["fatos_ids"] = [ATAQUE]
    codigo, saida = rodar(lote)
    assert codigo == 1
    _sem_comandos(saida)


def test_nome_do_arquivo_nao_injeta_comando_no_log(
    validador: ModuleType, rodar: Rodar, lote: Lote, capsys: pytest.CaptureFixture
) -> None:
    codigo, saida = rodar(lote, nome="##[error]\u2028x.json")
    assert codigo == 1
    assert "# #[error]\\u2028x.json: lote" in saida
    _sem_comandos(saida)
    # Nome com quebra de linha não pode ser criado no Windows; basta informá-lo.
    assert validador.main([ATAQUE]) == 1
    _sem_comandos(capsys.readouterr().out)


def test_erro_de_uso_nao_injeta_comando_no_log(validador: ModuleType, capsys: pytest.CaptureFixture) -> None:
    with pytest.raises(SystemExit) as saiu:
        # Sem espaços: com eles, o argparse trata o texto como arquivo, e não como opção.
        validador.main([f"--x{ATAQUE}".replace(" ", "")])
    assert saiu.value.code == 2
    erro = capsys.readouterr().err
    assert "--x" in erro
    assert "##[" not in erro
    assert "\n::error::" not in erro
    assert "\u2028" not in erro


@pytest.mark.parametrize("colecao", ["documentos", "fatos", "regras_negocio_candidatas"])
@pytest.mark.parametrize(("final", "codigo_char"), [("001\n", "U+000A"), ("00\u0661", "U+0661")])
def test_id_com_caractere_fora_de_ascii_e_erro(
    rodar: Rodar, lote: Lote, colecao: str, final: str, codigo_char: str
) -> None:
    # As referências usam o mesmo ID, para que o único erro seja o do caractere.
    antigo = lote[colecao][0]["id"]
    novo = antigo[:-3] + final
    texto = json.dumps(lote).replace(json.dumps(antigo), json.dumps(novo))
    codigo, saida = rodar(texto)
    assert codigo == 1
    assert f"{colecao}[0].id: ID" in saida
    assert f"tem caractere não permitido ({codigo_char})" in saida
    assert "1 erro(s)" in saida


@pytest.mark.parametrize(
    ("inicio", "fim", "avisos"),
    [
        ("2026-01-02", "2026-01-01", 1),
        ("2026-01-01", "2026-01-01", 0),
        ("2026-01-01", "2026-01-02", 0),
        (None, "2026-01-01", 0),
        ("2026-01-01", None, 0),
    ],
)
def test_vigencia_invertida_vira_aviso(
    rodar: Rodar, lote: Lote, inicio: str | None, fim: str | None, avisos: int
) -> None:
    lote["documentos"][0]["vigencia"] |= {"inicio": inicio, "fim": fim}
    codigo, saida = rodar(lote)
    assert codigo == 0
    assert f"0 erro(s), {avisos} aviso(s)" in saida
    esperado = "documentos[0].vigencia: fim (2026-01-01) anterior ao início (2026-01-02)"
    assert (esperado in saida) == bool(avisos)


def test_valor_longo_e_cortado_em_80_caracteres(rodar: Rodar, lote: Lote) -> None:
    # 78 caracteres + 2 aspas = 80: cabe inteiro; com 79, corta.
    lote["documentos"][0]["tipo"] = "x" * 78
    lote["documentos"][0]["formato"] = "y" * 79
    _, saida = rodar(lote)
    assert f'valor "{"x" * 78}" não permitido' in saida
    assert f'valor "{"y" * 76}... não permitido' in saida


def test_trecho_de_exatamente_600_caracteres_nao_gera_aviso(rodar: Rodar, lote: Lote) -> None:
    lote["fatos"][0]["trecho_literal"] = "x" * 600
    lote["regras_negocio_candidatas"][0]["trecho_literal"] = "x" * 600
    codigo, saida = rodar(lote)
    assert codigo == 0
    assert "0 aviso(s)" in saida
