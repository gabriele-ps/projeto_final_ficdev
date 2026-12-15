"""Mapa página × permissão × perfil (fluxos §3.2, D1, D4) — lógica pura de `componentes.navegacao`.

A tabela esperada fica em `mapa_fluxos.py`, copiada à mão do documento.
"""

from pathlib import Path

import pytest
from cliente_api import PERFIS
from componentes.navegacao import (
    PAGINAS,
    POR_URL,
    ROTULO_ATENDIMENTO_EQUIPE,
    acesso,
    menu,
    pagina_inicial,
)
from mapa_fluxos import PAGINA_INICIAL_D4, menu_esperado, permissoes_do_mock

PASTA_WEB = Path(__file__).resolve().parents[3] / "web"


@pytest.mark.parametrize("perfil", PERFIS)
def test_menu_por_permissoes_bate_com_fluxos(perfil):
    obtido = {
        secao: [p.titulo for p in paginas] for secao, paginas in menu(permissoes_do_mock(perfil)).items()
    }
    assert obtido == menu_esperado(perfil)
    assert list(obtido) == list(menu_esperado(perfil))  # ordem das seções (D5; equipe primeiro, #124)


def test_menu_da_equipe_poe_o_trabalho_primeiro_e_renomeia_o_atendimento():
    secoes = list(menu(permissoes_do_mock("gestor")))
    assert secoes == ["Equipe SEPLAG", ROTULO_ATENDIMENTO_EQUIPE]
    assert list(menu(permissoes_do_mock("solicitante"))) == ["Atendimento"]


def test_menu_antes_do_login_e_so_o_publico():
    assert [p.titulo for p in menu(None)[""]] == ["Boas-vindas", "Entrar", "Criar conta"]


def test_menu_depende_da_permissao_e_nao_do_papel():
    # D1: um "solicitante" que ganhasse auditoria:ver passaria a ver a Auditoria, sem mudar o papel.
    permissoes = [*permissoes_do_mock("solicitante"), "auditoria:ver"]
    assert [p.titulo for p in menu(permissoes)["Gestão"]] == ["Auditoria"]


@pytest.mark.parametrize("perfil", PERFIS)
def test_pagina_inicial_d4(perfil):
    assert pagina_inicial(permissoes_do_mock(perfil)).titulo == PAGINA_INICIAL_D4[perfil]


def test_pagina_inicial_sem_login_e_boas_vindas():
    assert pagina_inicial(None).titulo == "Boas-vindas"


@pytest.mark.parametrize(
    ("permissoes", "titulo"),
    [
        ([], "Assistente virtual"),
        (["conta:propria"], "Assistente virtual"),
        (["solicitacao:propria"], "Minhas solicitações"),
        (["dashboard:ver"], "Dashboard"),
    ],
)
def test_pagina_inicial_sem_as_permissoes_do_d4_nao_quebra(permissoes, titulo):
    """Regressão (#201): o caso final apontava para "meus-dados", que saiu da interface."""
    assert pagina_inicial(permissoes).titulo == titulo


def test_toda_chave_de_por_url_usada_na_navegacao_existe():
    import re

    from componentes import navegacao

    fonte = Path(navegacao.__file__).read_text(encoding="utf-8")
    chaves = set(re.findall(r'POR_URL\["([^"]+)"\]', fonte))
    chaves |= set(re.findall(r'\("[a-z:]+", "([a-z-]+)"\)', fonte))
    assert chaves
    assert chaves <= set(navegacao.POR_URL)


def test_acesso_estados():
    fila, entrar = POR_URL["fila"], POR_URL["entrar"]
    solicitante = permissoes_do_mock("solicitante")
    assert acesso(fila, None) == "precisa_entrar"
    assert acesso(fila, solicitante) == "sem_permissao"
    assert acesso(fila, permissoes_do_mock("auditor")) == "permitido"
    assert acesso(entrar, None) == "permitido"
    assert acesso(entrar, solicitante) == "ja_conectado"


def test_todo_arquivo_registrado_existe_e_toda_pagina_esta_registrada():
    registrados = {p.arquivo for p in PAGINAS}
    no_disco = {f"paginas/{a.name}" for a in (PASTA_WEB / "paginas").glob("*.py")}
    assert registrados == no_disco


def test_titulos_e_urls_unicos():
    assert len({p.titulo for p in PAGINAS}) == len(PAGINAS)
    assert len({p.url_path for p in PAGINAS}) == len(PAGINAS)
    assert POR_URL["fila"].titulo_aba == "Fila de atendimento — Assistente SEPLAG-MT"


def test_dashboard_so_na_gestao():
    painel = POR_URL["painel"]
    assert acesso(painel, permissoes_do_mock("gestor")) == "permitido"
    for analista in ("atendente", "revisor"):  # a "Analista" da interface: sem `dashboard:ver` (#132)
        assert acesso(painel, permissoes_do_mock(analista)) == "sem_permissao"
