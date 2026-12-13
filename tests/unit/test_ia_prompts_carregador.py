"""Carregador de prompts versionados (#16)."""

from pathlib import Path

import pytest

from seplag_ia.ia.prompts import ErroPrompt, carregar_prompt, listar_versoes
from seplag_ia.ia.prompts.carregador import analisar_cabecalho


def _escrever(
    pasta: Path,
    nome: str,
    versao: str,
    corpo: str = "Olá {{quem}}.",
    variaveis: str = "[quem]",
    extra: str = "",
    arquivo: str | None = None,
) -> Path:
    caminho = pasta / (arquivo or f"{nome}@{versao}.md")
    caminho.write_text(
        f"---\nnome: {nome}\nversao: {versao}\ndescricao: teste\nmodelo_sugerido: gpt-x\n"
        f"variaveis: {variaveis}\n{extra}---\n{corpo}\n",
        encoding="utf-8",
    )
    return caminho


def test_prompt_real_persona_carrega_e_identifica_o_assistente():
    prompt = carregar_prompt("persona_assistente")
    assert prompt.prompt_versao == "persona_assistente@0.1.0"
    assert prompt.modelo_sugerido == "gpt-5.6-luna"
    texto = prompt.renderizar()
    assert "assistente" in texto.lower()
    assert "protótipo acadêmico" in texto
    assert "não encontrei" in texto
    assert "{{" not in texto


def test_escolhe_versao_mais_recente_por_semver_e_nao_por_texto(tmp_path):
    for v in ("0.9.0", "0.10.0", "1.2.0", "1.10.1", "1.9.9"):
        _escrever(tmp_path, "p", v)
    assert listar_versoes("p", tmp_path) == ["0.9.0", "0.10.0", "1.2.0", "1.9.9", "1.10.1"]
    assert carregar_prompt("p", diretorio=tmp_path).versao == "1.10.1"


def test_versao_especifica_e_inexistente(tmp_path):
    _escrever(tmp_path, "p", "1.0.0")
    _escrever(tmp_path, "p", "2.0.0")
    assert carregar_prompt("p", "1.0.0", diretorio=tmp_path).prompt_versao == "p@1.0.0"
    with pytest.raises(ErroPrompt, match=r"não tem a versão 3\.0\.0"):
        carregar_prompt("p", "3.0.0", diretorio=tmp_path)
    with pytest.raises(ErroPrompt, match="não encontrado"):
        carregar_prompt("outro", diretorio=tmp_path)


@pytest.mark.parametrize("nome", ["../segredo", "a/b", "A", "p@1.0.0", "", "p*"])
def test_nome_invalido_nao_vira_caminho(tmp_path, nome):
    with pytest.raises(ErroPrompt):
        carregar_prompt(nome, diretorio=tmp_path)


def test_versao_invalida(tmp_path):
    with pytest.raises(ErroPrompt, match="versão inválida"):
        carregar_prompt("p", "1.0", diretorio=tmp_path)


@pytest.mark.parametrize(
    "conteudo",
    [
        "sem cabecalho\n",
        "---\nnome: p\nversao: 1.0.0\n",  # sem fechamento
        "---\nnome: p\nversao: 1.0.0\ndescricao: x\n---\ncorpo",  # falta modelo_sugerido
        "---\nnome: p\nversao: 1.0\ndescricao: x\nmodelo_sugerido: m\n---\ncorpo",  # semver ruim
        "---\nnome: p\nversao: 1.0.0\ndescricao: x\nmodelo_sugerido: m\nextra: 1\n---\ncorpo",  # chave extra
        "---\nnome: p\nnome: q\nversao: 1.0.0\ndescricao: x\nmodelo_sugerido: m\n---\ncorpo",  # repetida
        "---\nnome: P\nversao: 1.0.0\ndescricao: x\nmodelo_sugerido: m\n---\ncorpo",  # nome ruim
    ],
)
def test_cabecalho_invalido(tmp_path, conteudo):
    (tmp_path / "p@1.0.0.md").write_text(conteudo, encoding="utf-8")
    with pytest.raises(ErroPrompt):
        carregar_prompt("p", "1.0.0", diretorio=tmp_path)


def test_nome_do_arquivo_deve_bater_com_o_cabecalho(tmp_path):
    _escrever(tmp_path, "p", "1.0.0", arquivo="p@2.0.0.md")
    with pytest.raises(ErroPrompt, match="difere"):
        carregar_prompt("p", "2.0.0", diretorio=tmp_path)


def test_variaveis_do_corpo_e_do_cabecalho_devem_coincidir(tmp_path):
    _escrever(tmp_path, "p", "1.0.0", corpo="Olá {{quem}} e {{outro}}.")
    with pytest.raises(ErroPrompt, match="divergem: outro"):
        carregar_prompt("p", diretorio=tmp_path)
    _escrever(tmp_path, "q", "1.0.0", corpo="Sem variável.")
    with pytest.raises(ErroPrompt, match="divergem: quem"):
        carregar_prompt("q", diretorio=tmp_path)


def test_placeholder_malformado_e_erro(tmp_path):
    _escrever(tmp_path, "p", "1.0.0", corpo="Olá {{ quem }}.")
    with pytest.raises(ErroPrompt, match="malformado"):
        carregar_prompt("p", diretorio=tmp_path)


def test_renderiza_variaveis(tmp_path):
    _escrever(tmp_path, "p", "1.0.0", corpo="Olá {{quem}}, {{quem}}!", extra="")
    assert carregar_prompt("p", diretorio=tmp_path).renderizar(quem="Ana") == "Olá Ana, Ana!"


def test_variavel_faltando_e_extra_sao_erros(tmp_path):
    _escrever(tmp_path, "p", "1.0.0")
    prompt = carregar_prompt("p", diretorio=tmp_path)
    with pytest.raises(ErroPrompt, match=r"faltando.*quem"):
        prompt.renderizar()
    with pytest.raises(ErroPrompt, match=r"não declaradas.*extra"):
        prompt.renderizar(quem="a", extra="b")
    with pytest.raises(ErroPrompt, match="devem ser str"):
        prompt.renderizar(quem=42)  # type: ignore[arg-type]


@pytest.mark.parametrize("valor", ["{quem}", "{{quem}}", "{0}", "{__class__}", "%(quem)s", "$quem", "{{}}"])
def test_valor_com_marcadores_nao_e_expandido(tmp_path, valor):
    """O conteúdo de variáveis (dado de usuário) é literal: nada de str.format/reinterpretação."""
    _escrever(tmp_path, "p", "1.0.0", corpo="[{{quem}}] e [{{outra}}]", variaveis="[quem, outra]")
    prompt = carregar_prompt("p", diretorio=tmp_path)
    assert prompt.renderizar(quem=valor, outra="ok") == f"[{valor}] e [ok]"
    # a ordem inversa também não contamina o outro placeholder
    assert prompt.renderizar(quem="ok", outra=valor) == f"[ok] e [{valor}]"


def test_chaves_simples_no_corpo_sao_texto(tmp_path):
    _escrever(tmp_path, "p", "1.0.0", corpo='JSON: {"a": 1} {x} {{quem}}')
    assert carregar_prompt("p", diretorio=tmp_path).renderizar(quem="Q") == 'JSON: {"a": 1} {x} Q'


def test_crlf_e_bom_sao_aceitos(tmp_path):
    caminho = _escrever(tmp_path, "p", "1.0.0")
    caminho.write_bytes(b"\xef\xbb\xbf" + caminho.read_bytes().replace(b"\n", b"\r\n"))
    assert carregar_prompt("p", diretorio=tmp_path).renderizar(quem="x") == "Olá x."


def test_analisador_listas_e_aspas():
    cab = analisar_cabecalho(
        "# comentário\nnome: p\n\nvariaveis: [a, 'b', \"c\"]\n"
        'changelog:\n  - "1.0.0: ok"\n  - segundo\nvazio: []'
    )
    assert cab == {
        "nome": "p",
        "variaveis": ["a", "b", "c"],
        "changelog": ["1.0.0: ok", "segundo"],
        "vazio": [],
    }


@pytest.mark.parametrize(
    "texto", ["- solto", "  indentado: 1", "sem dois pontos", "Chave: x", "lista: [a, b"]
)
def test_analisador_rejeita_fora_do_subconjunto(texto):
    with pytest.raises(ErroPrompt):
        analisar_cabecalho(texto)


def test_mensagem_de_erro_nao_vaza_valor_do_cabecalho(tmp_path):
    (tmp_path / "p@1.0.0.md").write_text(
        "---\nnome: p\nversao: SEGREDO-123\ndescricao: x\nmodelo_sugerido: m\n---\ncorpo", encoding="utf-8"
    )
    with pytest.raises(ErroPrompt) as erro:
        carregar_prompt("p", "1.0.0", diretorio=tmp_path)
    assert "SEGREDO-123" not in str(erro.value)
