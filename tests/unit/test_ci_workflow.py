"""Valida a estrutura do workflow de CI (#6) como texto, sem executá-lo e sem PyYAML.

O teste de gatilhos exige a lista inline de branches (`branches: [develop, main]`).
As regex exigem um caractere não-espaço após a indentação para evitar backtracking
catastrófico (ReDoS) quando o job é renomeado ou o arquivo muda de forma.
"""

import re
import time
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
CI = RAIZ / ".github" / "workflows" / "ci.yml"

RE_GATILHO = re.compile(r"^on:\n(?:[ ]+\S.*\n)*?[ ]+pull_request:\n[ ]+branches:\s*\[([^\]]*)\]", re.M)
RE_JOB_CI = re.compile(r"^jobs:\n(?:[ ]+\S.*\n|\n)*?[ ]{2}ci:\s*$", re.M)


def _texto() -> str:
    return CI.read_text(encoding="utf-8")


def test_ci_dispara_em_pull_request_para_develop_e_main():
    m = RE_GATILHO.search(_texto())
    assert m, "gatilho pull_request com branches não encontrado"
    assert {b.strip(" '\"") for b in m.group(1).split(",")} == {"develop", "main"}


def test_ci_tem_job_chamado_ci():
    assert RE_JOB_CI.search(_texto())


def test_ci_tem_timeout_no_job():
    assert re.search(r"^    timeout-minutes: \d+\s*$", _texto(), re.M)


def test_regex_do_workflow_nao_tem_backtracking_catastrofico():
    linhas = "".join(f"    chave{i}: valor\n" for i in range(40))
    sintetico_jobs = f"jobs:\n  outro:\n{linhas}  fim: 1\n"
    sintetico_on = f"on:\n  push:\n{linhas}"
    inicio = time.perf_counter()
    assert RE_JOB_CI.search(sintetico_jobs) is None
    assert RE_GATILHO.search(sintetico_on) is None
    assert time.perf_counter() - inicio < 1


def test_ci_tem_permissao_minima_de_leitura():
    assert re.search(r"^permissions:\n[ ]+contents: read\s*$", _texto(), re.M)


def test_ci_executa_verificacoes_na_ordem_esperada():
    texto = _texto()
    ordem = [
        "verificar_segredos.py",
        "ruff check",
        "ruff format --check",
        "validar_contratos.py",
        "pytest",
        "coverage report",
    ]
    pos = texto.index("steps:")
    posicoes = []
    for item in ordem:
        # só linhas de comando: "run: <cmd>" ou linhas do bloco "run: |" (10 espaços)
        padrao = rf"^(?:[ ]+run: |[ ]{{10}}(?=[^ #\-])).*{re.escape(item)}"
        achado = re.compile(padrao, re.M).search(texto, pos)
        assert achado, f"passo ausente ou fora de ordem: {item}"
        posicoes.append(achado.start())
        pos = achado.end()
    assert posicoes == sorted(posicoes)


def test_readme_tem_badge_do_ci():
    readme = (RAIZ / "README.md").read_text(encoding="utf-8")
    assert "actions/workflows/ci.yml/badge.svg" in readme


def test_ci_tem_passo_do_piso_de_cobertura_de_80():
    m = re.search(r"^\s+run: coverage report --fail-under=(\d+) --skip-empty\s*$", _texto(), re.M)
    assert m, "passo do piso de cobertura (coverage report --fail-under) ausente"
    assert m.group(1) == "80"
    assert "continue-on-error" not in _texto()


def test_pyproject_impoe_piso_de_80_so_nos_pacotes_do_contributing():
    texto = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r"^fail_under = 80\s*$", texto, re.M)
    assert 'source = ["seplag_ia.dominio", "seplag_ia.core", "seplag_ia.ia"]' in texto
    assert "TODO(#22)" not in texto
    assert "disable_warnings" not in texto
    assert 'omit = ["*/ia/prompts/*"]' in texto
    secao = texto.split("[tool.coverage.report]", 1)[1].split("\n[", 1)[0]
    assert re.search(r"^fail_under = 80\s*$", secao, re.M)


def test_pyproject_exige_streamlit_168_no_extra_web():
    texto = (RAIZ / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r'^web = \["streamlit>=1\.68", "altair>=5"\]\s*$', texto, re.M)
