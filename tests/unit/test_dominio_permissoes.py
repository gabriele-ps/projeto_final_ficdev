"""Issue #27: a matriz papel → permissões do domínio contra o §5, o contrato e a seed do banco."""

import re
from pathlib import Path

import pytest
import yaml

from seplag_ia.dominio.permissoes import (
    PERMISSOES_COMUNS,
    PERMISSOES_DE_POSSE,
    PERMISSOES_FORA_DE_PAPEL,
    PERMISSOES_POR_PAPEL,
    Papel,
    Permissao,
    faltante,
    permissoes_dos_papeis,
)

RAIZ = Path(__file__).resolve().parents[2]
CONTRATO = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
METODOS = {"get", "post", "put", "patch", "delete"}

# Linha do §5 (prefixo do rótulo) → permissões do contrato que ela concede.
# A 1ª linha também cobre `conta:propria` ("todos os perfis autenticados", info do contrato).
LINHAS_DO_PARAGRAFO_5 = {
    "Usar chat": {"conta:propria", "chat:usar", "solicitacao:propria"},
    "Ver fila": {"fila:ver"},
    "Ver conteúdo": {"solicitacao:ver_conteudo"},
    "Editar minuta": {"minuta:editar"},
    "**Aprovar ou reprovar": {"minuta:aprovar"},
    "Ver dashboard": {"dashboard:ver"},
    "Gerar minuta": {"relatorio:gerar"},
    "**Aprovar relatório": {"relatorio:aprovar"},
    "Gerenciar acervo": {"acervo:gerenciar"},
    "Ver auditoria": {"auditoria:ver"},
    "Gerenciar usuários": {"admin:gerenciar"},
    "Ver CPF completo": {"cpf:ver_completo"},
}


def matriz_do_paragrafo_5() -> set[tuple[str, str]]:
    """Pares (papel, permissão) marcados com ✅ na tabela do §5 de docs/01."""
    texto = (RAIZ / "docs" / "01-requisitos-e-regras.md").read_text(encoding="utf-8")
    secao = texto.split("## 5. Perfis")[1].split("## 6.")[0]
    tabela = [
        [c.strip() for c in linha.strip().strip("|").split("|")]
        for linha in secao.splitlines()
        if linha.startswith("|")
    ]
    papeis, linhas = tabela[0][1:], tabela[2:]
    assert len(linhas) == len(LINHAS_DO_PARAGRAFO_5), "linha nova no §5: mapeie-a em LINHAS_DO_PARAGRAFO_5"
    pares: set[tuple[str, str]] = set()
    for linha in linhas:
        (permissoes,) = [p for prefixo, p in LINHAS_DO_PARAGRAFO_5.items() if linha[0].startswith(prefixo)]
        for papel, marca in zip(papeis, linha[1:], strict=True):
            if "✅" in marca:
                pares |= {(papel, p) for p in permissoes}
    return pares


def pares_do_catalogo() -> set[tuple[str, str]]:
    return {(str(papel), str(p)) for papel, perms in PERMISSOES_POR_PAPEL.items() for p in perms}


def test_catalogo_igual_a_matriz_do_paragrafo_5() -> None:
    assert pares_do_catalogo() == matriz_do_paragrafo_5()


def test_catalogo_cobre_os_7_papeis_do_contrato() -> None:
    assert set(PERMISSOES_POR_PAPEL) == set(Papel)
    assert [str(p) for p in Papel] == CONTRATO["components"]["schemas"]["Papel"]["enum"]
    assert [str(p) for p in Permissao] == CONTRATO["components"]["schemas"]["Permissao"]["enum"]


def test_x_permissao_do_contrato_existe_no_enum_e_todo_valor_e_usado_ou_justificado() -> None:
    usadas = {
        op["x-permissao"]
        for metodos in CONTRATO["paths"].values()
        for metodo, op in metodos.items()
        if metodo in METODOS
    }
    assert usadas <= {str(p) for p in Permissao}
    # Desde o contrato 1.3.0 (#84) toda permissão tem ao menos uma operação: acervo:gerenciar
    # entrou com GET /v1/acervo/perguntas-sem-evidencia (as demais rotas do acervo vêm na #78).
    assert {str(p) for p in Permissao} - usadas == set()


def test_permissoes_fora_de_papel_e_de_posse() -> None:
    concedidas = {p for perms in PERMISSOES_POR_PAPEL.values() for p in perms}
    assert concedidas == set(Permissao) - PERMISSOES_FORA_DE_PAPEL
    assert all(perms >= PERMISSOES_COMUNS for perms in PERMISSOES_POR_PAPEL.values())
    assert {
        Permissao.CONTA_PROPRIA,
        Permissao.CHAT_USAR,
        Permissao.SOLICITACAO_PROPRIA,
    } == PERMISSOES_DE_POSSE


def test_catalogo_e_imutavel() -> None:
    with pytest.raises(TypeError):
        PERMISSOES_POR_PAPEL[Papel.SOLICITANTE] = frozenset(Permissao)  # type: ignore[index]
    assert all(isinstance(perms, frozenset) for perms in PERMISSOES_POR_PAPEL.values())


def test_permissoes_dos_papeis_soma_em_ordem_e_ignora_desconhecidos() -> None:
    assert permissoes_dos_papeis([]) == ()
    assert permissoes_dos_papeis(["sistema", "papel-antigo"]) == ()
    assert permissoes_dos_papeis(["solicitante"]) == (
        Permissao.CONTA_PROPRIA,
        Permissao.CHAT_USAR,
        Permissao.SOLICITACAO_PROPRIA,
    )
    soma = permissoes_dos_papeis(["gestor", "revisor", "gestor"])
    assert len(soma) == len(set(soma))
    assert list(soma) == [p for p in Permissao if p in soma]
    assert set(soma) == PERMISSOES_POR_PAPEL[Papel.GESTOR] | PERMISSOES_POR_PAPEL[Papel.REVISOR]


def test_faltante_modo_todas_e_alguma() -> None:
    tem = {"fila:ver", "dashboard:ver"}
    assert faltante(tem, [Permissao.FILA_VER]) is None
    assert faltante(tem, [Permissao.FILA_VER, Permissao.MINUTA_APROVAR]) == Permissao.MINUTA_APROVAR
    assert faltante(tem, [Permissao.MINUTA_APROVAR, Permissao.FILA_VER], "alguma") is None
    assert (
        faltante(tem, [Permissao.MINUTA_APROVAR, Permissao.CPF_VER_COMPLETO], "alguma")
        == Permissao.MINUTA_APROVAR
    )
    assert faltante(set(), [Permissao.FILA_VER]) == Permissao.FILA_VER


def test_faltante_recusa_lista_vazia_e_modo_desconhecido() -> None:
    with pytest.raises(ValueError, match="ao menos uma"):
        faltante({"fila:ver"}, [])
    with pytest.raises(ValueError, match="Modo"):
        faltante({"fila:ver"}, [Permissao.FILA_VER], "nenhuma")  # type: ignore[arg-type]


# ------------------------------------------------------------------ seed do banco (PR #86)
_SEED = sorted((RAIZ / "db" / "migrations").glob("V*__dados_papeis_permissoes.sql"))


def pares_da_seed(sql: str) -> set[tuple[str, str]]:
    """Pares (papel, permissão) inseridos em ``app.papel_permissao`` pela migração de seed.

    Entende as duas formas usadas: o ``CROSS JOIN (VALUES ...)`` das permissões comuns a todos os
    papéis de ``app.papel`` e a lista explícita ``('papel', 'permissao')``.
    """
    papeis = re.findall(r"\('([a-z_]+)',\s*'[^']*'\)", sql.split("INSERT INTO app.papel_permissao")[0])
    pares: set[tuple[str, str]] = set()
    for bloco in sql.split("INSERT INTO app.papel_permissao")[1:]:
        if "CROSS JOIN" in bloco:
            comuns = re.findall(r"\('([a-z_]+:[a-z_]+)'\)", bloco.split("ON CONFLICT")[0])
            pares |= {(papel, p) for papel in papeis for p in comuns}
        else:
            pares |= set(re.findall(r"\('([a-z_]+)',\s*'([a-z_]+:[a-z_]+)'\)", bloco))
    return pares


def test_parser_da_seed_entende_as_duas_formas() -> None:
    sql = """
    INSERT INTO app.papel (codigo, descricao) VALUES ('solicitante', 'x'), ('admin', 'y');
    INSERT INTO app.papel_permissao (papel, permissao)
    SELECT p.codigo, c.permissao FROM app.papel p CROSS JOIN (VALUES ('chat:usar')) AS c (permissao)
    ON CONFLICT DO NOTHING;
    INSERT INTO app.papel_permissao (papel, permissao) VALUES ('admin', 'admin:gerenciar')
    ON CONFLICT DO NOTHING;
    """
    assert pares_da_seed(sql) == {
        ("solicitante", "chat:usar"),
        ("admin", "chat:usar"),
        ("admin", "admin:gerenciar"),
    }


# TODO(#27): o teste abaixo passa a rodar quando o PR #86 (seed de app.papel_permissao) for mergeado.
@pytest.mark.skipif(not _SEED, reason="seed de app.papel_permissao ainda não está na develop (PR #86)")
def test_catalogo_igual_a_seed_do_banco() -> None:
    assert pares_da_seed(_SEED[-1].read_text(encoding="utf-8")) == pares_do_catalogo()


def test_parser_do_paragrafo_5_le_cabecalho_e_nao_fica_vazio() -> None:
    """Se a tabela do §5 mudar de formato, o teste da matriz quebra alto em vez de comparar vazio."""
    pares = matriz_do_paragrafo_5()
    assert len(pares) >= 40
    assert {papel for papel, _ in pares} == {str(p) for p in Papel}
    texto = (RAIZ / "docs" / "01-requisitos-e-regras.md").read_text(encoding="utf-8")
    cabecalho = next(
        linha for linha in texto.split("## 5. Perfis")[1].splitlines() if linha.startswith("| Permissão")
    )
    assert [c.strip() for c in cabecalho.strip("|").split("|")][1:] == [str(p) for p in Papel]


def test_dashboard_so_na_gestao() -> None:
    """#132: o dashboard (RF07) é da etapa "Gestão"; atendente e revisor não o veem."""
    com_dashboard = {p for p, perms in PERMISSOES_POR_PAPEL.items() if Permissao.DASHBOARD_VER in perms}
    assert com_dashboard == {Papel.GESTOR, Papel.AUDITOR, Papel.ADMIN}
