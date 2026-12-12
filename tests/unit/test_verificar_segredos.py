"""Testes do verificador de segredos (scripts/verificar_segredos.py). Só dados sintéticos."""

import importlib.util
import secrets
import string
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def verificador():
    spec = importlib.util.spec_from_file_location(
        "verificar_segredos", RAIZ / "scripts" / "verificar_segredos.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _aleatorio(tamanho: int) -> str:
    alfabeto = string.ascii_letters + string.digits
    return "".join(secrets.choice(alfabeto) for _ in range(tamanho))


def _rodar(verificador, arquivo: Path) -> int:
    return verificador.main(["verificar_segredos.py", str(arquivo)])


def test_detecta_chave_openai_falsa(verificador, tmp_path, capsys):
    arquivo = tmp_path / "config.txt"
    arquivo.write_text(f"OPENAI_API_KEY=sk-{_aleatorio(48)}\n", encoding="utf-8")
    assert _rodar(verificador, arquivo) == 1
    assert "chave OpenAI" in capsys.readouterr().out


def test_detecta_chave_openai_proj_falsa(verificador, tmp_path):
    arquivo = tmp_path / "config.txt"
    arquivo.write_text(f"k = 'sk-proj-{_aleatorio(40)}'\n", encoding="utf-8")
    assert _rodar(verificador, arquivo) == 1


def test_detecta_token_github_falso(verificador, tmp_path, capsys):
    arquivo = tmp_path / "gh.txt"
    arquivo.write_text("GH_TOKEN=" + "ghp" + "_" + _aleatorio(36) + "\n", encoding="utf-8")
    assert _rodar(verificador, arquivo) == 1
    assert "token GitHub" in capsys.readouterr().out


def test_detecta_chave_aws_falsa(verificador, tmp_path):
    arquivo = tmp_path / "aws.txt"
    arquivo.write_text("AKIA" + "ABCDEFGHIJKLMNOP\n", encoding="utf-8")
    assert _rodar(verificador, arquivo) == 1


def test_detecta_chave_privada(verificador, tmp_path):
    arquivo = tmp_path / "chave.pem"
    arquivo.write_text("-----BEGIN " + "RSA PRIVATE KEY-----\nabc\n", encoding="utf-8")
    assert _rodar(verificador, arquivo) == 1


def test_detecta_url_de_banco_com_senha_remota(verificador, tmp_path):
    arquivo = tmp_path / "db.txt"
    arquivo.write_text("postgresql://usuario:" + _aleatorio(12) + "@host.exemplo.com/db\n", encoding="utf-8")
    assert _rodar(verificador, arquivo) == 1


def test_informa_numero_da_linha(verificador, tmp_path, capsys):
    arquivo = tmp_path / "multi.txt"
    arquivo.write_text(f"ok\nok\nsk-{_aleatorio(40)}\n", encoding="utf-8")
    _rodar(verificador, arquivo)
    assert f"{arquivo}:3:" in capsys.readouterr().out


@pytest.mark.parametrize(
    "linha",
    [
        "OPENAI_API_KEY=sk-...",
        "OPENAI_API_KEY=sk-teste-nao-usada",
        "OPENAI_API_KEY=",
        "DATABASE_URL=postgresql+psycopg://seplag:seplag@localhost:5432/seplag_test",
        "DATABASE_URL=postgresql+psycopg://seplag:${DB_SENHA}@db:5432/seplag",
    ],
)
def test_aceita_placeholders_e_urls_locais(verificador, tmp_path, linha):
    arquivo = tmp_path / "exemplo.txt"
    arquivo.write_text(linha + "\n", encoding="utf-8")
    assert _rodar(verificador, arquivo) == 0


@pytest.mark.parametrize("nome", [".env", "whatsapp.local.json", "perfil.local.json", "secrets.toml"])
def test_bloqueia_arquivos_proibidos_mesmo_vazios(verificador, tmp_path, nome):
    arquivo = tmp_path / nome
    arquivo.write_text("", encoding="utf-8")
    assert _rodar(verificador, arquivo) == 1


def test_ignora_arquivo_binario(verificador, tmp_path):
    arquivo = tmp_path / "bin.dat"
    arquivo.write_bytes(b"\xff\xfe\x00\x80" * 10)
    assert _rodar(verificador, arquivo) == 0
