"""Leitura e escrita de texto sempre com ``encoding`` explícito (#102, #116).

No Windows sem WSL o padrão do Python é cp1252, e arquivos do repositório em UTF-8
(ex.: ``contracts/openapi.yaml``) quebram a coleta dos testes. Este teste percorre o
código e recusa ``read_text``/``write_text``/``open`` em modo texto sem ``encoding``.
"""

import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
PASTAS = ("src", "tests", "scripts", "web", "api")
METODOS_TEXTO = {"read_text", "write_text"}


def _modo_binario(chamada: ast.Call) -> bool:
    modo = chamada.args[1] if len(chamada.args) > 1 else None
    for kw in chamada.keywords:
        if kw.arg == "mode":
            modo = kw.value
    return isinstance(modo, ast.Constant) and isinstance(modo.value, str) and "b" in modo.value


def _sem_encoding(chamada: ast.Call) -> bool:
    if any(kw.arg == "encoding" or kw.arg is None for kw in chamada.keywords):
        return False
    funcao = chamada.func
    if isinstance(funcao, ast.Attribute) and funcao.attr in METODOS_TEXTO:
        return True
    eh_open = (isinstance(funcao, ast.Name) and funcao.id == "open") or (
        isinstance(funcao, ast.Attribute) and funcao.attr == "open"
    )
    return eh_open and not _modo_binario(chamada)


def _ocorrencias() -> list[str]:
    achados = []
    for pasta in PASTAS:
        for arquivo in sorted((RAIZ / pasta).rglob("*.py")) if (RAIZ / pasta).is_dir() else []:
            arvore = ast.parse(arquivo.read_text(encoding="utf-8"), filename=str(arquivo))
            for no in ast.walk(arvore):
                if isinstance(no, ast.Call) and _sem_encoding(no):
                    achados.append(f"{arquivo.relative_to(RAIZ)}:{no.lineno}")
    return achados


def test_nenhuma_leitura_ou_escrita_de_texto_sem_encoding() -> None:
    assert _ocorrencias() == []


def test_detector_pega_os_casos_que_quebravam_no_windows() -> None:
    def casos(codigo: str) -> list[bool]:
        return [_sem_encoding(n) for n in ast.walk(ast.parse(codigo)) if isinstance(n, ast.Call)]

    assert casos("p.read_text()") == [True]
    assert casos("p.write_text('x')") == [True]
    assert casos("open('a')") == [True]
    assert casos("p.open('r')") == [True]
    assert casos("p.read_text(encoding='utf-8')") == [False]
    assert casos("open('a', 'rb')") == [False]
    assert casos("p.open(mode='wb')") == [False]
