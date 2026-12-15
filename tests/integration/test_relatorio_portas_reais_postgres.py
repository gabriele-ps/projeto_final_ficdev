"""#234: relatório gerencial pela API com a gold real (``gold.snapshot_indicadores``) e a minuta da IA.

O LLM é o ``ClienteFalso`` (sem rede); o resto é o caminho da API de verdade: papel ``seplag_app``,
banco descartável com as migrações e gold vazia. Gerar → editar → aprovar por outra gestora (RN10).
"""

from __future__ import annotations

import sys
from datetime import date
from pathlib import Path
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "unit"))
from apoio_auth import entrar_como, servico_teste

from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.core.banco import Banco
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.dominio.dashboard_postgres import FonteDashboardPostgres, FonteSnapshotPostgres
from seplag_ia.dominio.relatorios import ServicoRelatorios
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio
from seplag_ia.dominio.relatorios_postgres import UnidadeDeTrabalhoRelatoriosPostgres
from seplag_ia.ia.llm import ClienteFalso
from seplag_ia.ia.relatorio.redator import RedatorMinutaIA

pytestmark = pytest.mark.integration

REL = PREFIXO_V1 + "/relatorios"
FILTROS = FiltrosRelatorio(date(2026, 11, 1), date(2026, 11, 30), ("SEP07",))
SECOES = ("Resumo", "Indicadores", "Tendências observáveis", "Pendências", "Limitações dos dados")
MINUTA = "\n\n".join(f"## {s}\n\nSem movimento no período." for s in SECOES)


def test_snapshot_do_relatorio_tem_o_hash_do_painel(banco_app: Banco) -> None:
    snapshot = FonteSnapshotPostgres(banco_app).obter(FILTROS)
    assert snapshot.versao_dados == FonteDashboardPostgres(banco_app).resumo(FILTROS).versao_dados
    assert snapshot.conteudo["indicadores"]


def test_gerar_editar_e_aprovar_com_as_portas_reais(banco_app: Banco, dono: psycopg.Connection) -> None:
    cliente = ClienteFalso(padrao=MINUTA)
    servico = ServicoRelatorios(
        lambda: UnidadeDeTrabalhoRelatoriosPostgres(banco_app),
        FonteSnapshotPostgres(banco_app),
        RedatorMinutaIA(lambda: cliente),
    )
    auth = servico_teste()
    cli = TestClient(
        criar_app(carregar_configuracao({"AMBIENTE": "teste"}), autenticacao=auth, servico_relatorios=servico)
    )

    def pessoa(nome: str) -> dict[str, str]:
        usuario_id, token = entrar_como(auth, ["gestor"])
        dono.execute("INSERT INTO app.usuario (id, nome_exibicao) VALUES (%s, %s)", (UUID(usuario_id), nome))
        return {"Authorization": f"Bearer {token}"}

    autora, revisora = pessoa("Gestora Fictícia"), pessoa("Outra Gestora Fictícia")

    gerado = cli.post(
        REL, headers={**autora, "Idempotency-Key": "chave-relatorio-234"}, json=FILTROS.como_json()
    )
    assert gerado.status_code == 201, gerado.text
    rel = gerado.json()
    assert rel["situacao"] == "aguardando_revisao" and rel["alertas"] == []
    assert rel["versao_dados"] == FonteSnapshotPostgres(banco_app).obter(FILTROS).versao_dados
    assert "## Metadados" in rel["texto_markdown"] and len(cliente.chamadas) == 1

    # Edição humana: o texto completo (com Metadados) volta sem alerta.
    editado = cli.post(
        f"{REL}/{rel['id']}/versoes",
        headers=revisora,
        json={"versao_base": 1, "texto_markdown": rel["texto_markdown"]},
    )
    assert editado.status_code == 201, editado.text
    assert editado.json()["alertas"] == []

    aprovado = cli.post(
        f"{REL}/{rel['id']}/decisao", headers=autora, json={"decisao": "aprovar", "versao": 2}
    )
    assert aprovado.status_code == 200, aprovado.text
    assert aprovado.json()["situacao"] == "aprovado"
