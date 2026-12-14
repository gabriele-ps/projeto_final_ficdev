"""A tabela de perfis do contrato (info.description) é igual a PERMISSOES_POR_PAPEL (#132)."""

import re
from pathlib import Path

import yaml

from seplag_ia.dominio.permissoes import PERMISSOES_FORA_DE_PAPEL, PERMISSOES_POR_PAPEL, Papel, Permissao

CONTRATO = Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml"
LINHA = re.compile(r"^\s*\| `(?P<permissao>[a-z_:]+)` \| (?P<perfis>[^|]+) \|", re.MULTILINE)
TODOS = {"todos", "todos os perfis autenticados"}


def _tabela() -> dict[Permissao, set[Papel]]:
    descricao = yaml.safe_load(CONTRATO.read_text(encoding="utf-8"))["info"]["description"]
    tabela: dict[Permissao, set[Papel]] = {}
    for m in LINHA.finditer(descricao):
        permissao = Permissao(m["permissao"])
        if permissao in PERMISSOES_FORA_DE_PAPEL:
            continue
        perfis = m["perfis"].strip()
        if perfis in TODOS:
            tabela[permissao] = set(Papel)
            continue
        nomes = {re.sub(r"\s*\(.*\)$", "", p.strip()) for p in perfis.split(",")}
        tabela[permissao] = {Papel(n) for n in nomes}
    return tabela


def _matriz() -> dict[Permissao, set[Papel]]:
    matriz: dict[Permissao, set[Papel]] = {}
    for papel, permissoes in PERMISSOES_POR_PAPEL.items():
        for permissao in permissoes:
            matriz.setdefault(permissao, set()).add(papel)
    return matriz


def test_tabela_de_perfis_do_contrato_igual_a_matriz() -> None:
    assert _tabela() == _matriz()


def test_dashboard_so_na_gestao_no_contrato() -> None:
    assert _tabela()[Permissao.DASHBOARD_VER] == {Papel.GESTOR, Papel.AUDITOR, Papel.ADMIN}
