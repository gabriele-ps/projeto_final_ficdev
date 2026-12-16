"""Perguntas sem evidência para o curador (#105): agrupamento, privacidade e a rota do contrato."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from uuid import UUID

import pytest
import yaml
from apoio_auth import entrar_como, servico_teste
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from seplag_ia.api import dashboard
from seplag_ia.api.main import criar_app
from seplag_ia.core.config import Configuracao
from seplag_ia.dominio.perguntas_sem_evidencia import MAX_PERGUNTA, PerguntaLida, agrupar

HOJE = date(2026, 12, 15)
CAMINHO = "/v1/acervo/perguntas-sem-evidencia"
RAIZ = Path(__file__).resolve().parents[2]


def _p(pessoa: int, texto: str, servicos: tuple[str, ...] = ("SEP04",), dia: int = 1) -> PerguntaLida:
    return PerguntaLida(UUID(int=pessoa), texto, servicos, date(2026, 12, dia))


# --------------------------------------------------------------------------- domínio
def test_junta_iguais_a_menos_de_acento_caixa_e_pontuacao() -> None:
    linhas = agrupar([_p(1, "Qual é o VALOR?", dia=1), _p(2, "  qual e o valor ", dia=3)])
    assert [(x.frequencia, x.ultima_ocorrencia.day, x.pergunta_mascarada) for x in linhas] == [
        (2, 3, "qual e o valor")
    ]


def test_pergunta_de_uma_pessoa_so_nunca_aparece() -> None:
    assert agrupar([_p(1, "Pergunta minha?"), _p(1, "pergunta minha"), _p(2, "Outra?")]) == []


def test_frequencia_conta_pessoas_e_nao_mensagens() -> None:
    assert [x.frequencia for x in agrupar([_p(1, "Oi?"), _p(1, "Oi?"), _p(2, "Oi?")])] == [2]


def test_texto_sai_mascarado_e_o_corte_vem_depois() -> None:
    """Dados diferentes viram a mesma pergunta; CPF na fronteira dos 300 não sai pela metade."""
    a, b = agrupar(
        [
            _p(1, "Meu CPF 111.444.777-35 está certo?", dia=2),
            _p(2, "Meu CPF 529.982.247-25 está certo?", dia=2),
            _p(1, "a " * 146 + "529.982.247-25"),
            _p(2, "a " * 146 + "111.444.777-35"),
        ]
    )
    assert a.pergunta_mascarada == "Meu CPF [CPF] está certo?"
    assert len(b.pergunta_mascarada) <= MAX_PERGUNTA and not any(c.isdigit() for c in b.pergunta_mascarada)


def test_texto_longo_e_cortado_e_vazio_e_ignorado() -> None:
    (linha,) = agrupar([_p(1, "x" * 500), _p(2, "x" * 500), _p(1, "?!"), _p(2, "...")])
    assert len(linha.pergunta_mascarada) == MAX_PERGUNTA


def test_servico_mais_marcado_ou_nenhum_e_respeita_o_filtro() -> None:
    itens = [_p(1, "Oi?", ("SEP01", "SEP04")), _p(2, "Oi?", ("SEP04",)), _p(3, "Oi?", ())]
    assert agrupar(itens)[0].servico == "SEP04"
    assert agrupar(itens, ("SEP01",))[0].servico == "SEP01"
    assert agrupar([_p(1, "Oi?", ()), _p(2, "Oi?", ())])[0].servico is None


def test_ordena_por_frequencia_e_depois_pela_mais_recente() -> None:
    itens = [_p(i, "três") for i in (1, 2, 3)]
    itens += [_p(i, "antiga", dia=2) for i in (1, 2)] + [_p(i, "nova", dia=5) for i in (1, 2)]
    assert [x.pergunta_mascarada for x in agrupar(itens)] == ["três", "nova", "antiga"]


def test_texto_lido_nao_aparece_no_repr() -> None:
    assert "segredo" not in repr(_p(1, "segredo"))


# --------------------------------------------------------------------------- rota
class FonteFalsa:
    def __init__(self) -> None:
        self.chamadas = []

    def ler(self, filtros):
        self.chamadas.append(filtros)
        return [_p(i, f"Pergunta {n}?") for n in ("um", "dois", "três") for i in (1, 2)]


@pytest.fixture
def svc():
    return servico_teste()


@pytest.fixture
def fonte() -> FonteFalsa:
    return FonteFalsa()


@pytest.fixture
def cliente(svc, fonte, monkeypatch) -> TestClient:
    monkeypatch.setattr(dashboard, "hoje_em_cuiaba", lambda: HOJE)
    return TestClient(criar_app(Configuracao(), autenticacao=svc, fonte_perguntas=fonte))


def _como(svc, papel: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {entrar_como(svc, [papel])[1]}"}


def test_resposta_segue_o_contrato_e_pagina(cliente, svc, fonte) -> None:
    resp = cliente.get(
        CAMINHO,
        headers=_como(svc, "curador_acervo"),
        params={"pagina": 2, "por_pagina": 2, "servico": "SEP04"},
    )
    assert resp.status_code == 200
    corpo = resp.json()
    assert (corpo["total"], corpo["pagina"], corpo["por_pagina"], len(corpo["itens"])) == (3, 2, 2, 1)
    assert corpo["filtros"] == {"inicio": "2026-11-16", "fim": "2026-12-15", "servicos": ["SEP04"]}
    assert fonte.chamadas[0].servicos == ("SEP04",)

    doc = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
    op = doc["paths"][CAMINHO]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    Draft202012Validator({**op, "components": doc["components"]}).validate(corpo)
    assert set(corpo["itens"][0]) == {"pergunta_mascarada", "servico", "frequencia", "ultima_ocorrencia"}


@pytest.mark.parametrize("papel", ["cidadao", "gestor", "analista"])
def test_sem_acervo_gerenciar_da_403(cliente, svc, fonte, papel) -> None:
    assert cliente.get(CAMINHO, headers=_como(svc, papel)).status_code == 403
    assert fonte.chamadas == []


def test_sem_token_da_401(cliente) -> None:
    assert cliente.get(CAMINHO).status_code == 401


@pytest.mark.parametrize(
    "params",
    [{"inicio": "2026-12-10", "fim": "2026-12-01"}, {"servico": "SEP99"}, {"pagina": 0}, {"por_pagina": 101}],
)
def test_parametro_invalido_nao_consulta(cliente, svc, fonte, params) -> None:
    assert cliente.get(CAMINHO, headers=_como(svc, "admin"), params=params).status_code in (400, 422)
    assert fonte.chamadas == []


def test_sem_banco_da_503(svc) -> None:
    sem_banco = TestClient(criar_app(Configuracao(), autenticacao=svc))
    assert sem_banco.get(CAMINHO, headers=_como(svc, "curador_acervo")).status_code == 503
