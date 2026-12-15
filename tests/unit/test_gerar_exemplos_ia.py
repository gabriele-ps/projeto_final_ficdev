"""Issue #64: ``scripts/gerar_exemplos_ia.py`` com o ``ClienteFalso`` (sem rede, sem custo)."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from seplag_ia.dominio.contratos import DicionarioResposta, SituacaoSolicitacao
from seplag_ia.ia.extracao import Extrator
from seplag_ia.ia.llm import ClienteFalso, RegistradorMemoria
from seplag_ia.ia.llm.falso import ChamadaFalsa
from seplag_ia.ia.llm.precos import TABELA_PADRAO

RAIZ = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("gerar_exemplos_ia", RAIZ / "scripts" / "gerar_exemplos_ia.py")
assert _spec is not None and _spec.loader is not None
script: Any = importlib.util.module_from_spec(_spec)
sys.modules["gerar_exemplos_ia"] = script  # os dataclasses do módulo precisam dele em sys.modules
_spec.loader.exec_module(script)

ARQUIVOS = {
    "01-chat-com-citacao.md",
    "02-chat-recusa.md",
    "03-chat-guardrails.md",
    "04-solicitacao-pdf.md",
    "04-solicitacao-pdf.json",
    "07-minuta-gerencial.md",
}
AGORA = datetime(2026, 12, 15, 18, 0, tzinfo=UTC)


def _contexto(destino: Path, roteiro: Any = None, modelo: str = "falso") -> Any:
    registrador = RegistradorMemoria()
    cliente = ClienteFalso(
        roteiro or script.roteiro_falso, registrador=registrador, modelo=modelo, tabela_precos=TABELA_PADRAO
    )
    return script.Contexto(cliente, registrador, destino, False, AGORA)


@pytest.fixture(scope="module")
def gerados(tmp_path_factory: pytest.TempPathFactory) -> tuple[Any, dict[str, str]]:
    """Todos os exemplos, com o modelo padrão na tabela de preços (custo calculado)."""
    destino = tmp_path_factory.mktemp("exemplos")
    ctx = _contexto(destino, modelo="gpt-5.6-luna")
    assert script.gerar(ctx, list(script.EXEMPLOS)) == []
    return ctx, {p.name: p.read_text(encoding="utf-8") for p in destino.iterdir()}


def test_gera_todos_os_arquivos_com_data_prompt_modelo_e_custo(gerados: Any) -> None:
    _, textos = gerados
    assert set(textos) == ARQUIVOS
    for nome, texto in textos.items():
        assert "2026-12-15T14:00:00-04:00" in texto, nome
        if nome.endswith(".md"):
            assert all(f"| {campo} | " in texto for campo in ("Gerado em", "Prompt", "Modelo", "Custo")), nome
            assert "ENSAIO" not in texto
    assert "`rag_resposta@" in textos["01-chat-com-citacao.md"]
    assert "`minuta_gerencial@" in textos["07-minuta-gerencial.md"]


def test_custo_de_cada_exemplo_soma_tudo_menos_a_indexacao(gerados: Any) -> None:
    ctx, textos = gerados
    meta = json.loads(textos["04-solicitacao-pdf.json"])["exemplo"]
    assert meta["custo_usd"] > 0 and {p.split("@")[0] for p in meta["prompts"]} == {
        "classificacao_solicitacao",
        "minuta_individual",
    }
    indexacao = ctx.registrador.registros[0]
    assert indexacao.operacao == "embeddings"
    maior = max(r.tokens_entrada for r in ctx.registrador.registros if r.operacao == "embeddings")
    assert f"| {maior} / " not in textos["01-chat-com-citacao.md"]  # o lote da indexação fica de fora


def test_chat_cita_recusa_e_bloqueia(gerados: Any) -> None:
    _, textos = gerados
    citado = textos["01-chat-com-citacao.md"]
    assert "## SEP04" in citado and "## SEP07" in citado and citado.count("**[1] ") == 2
    recusa = textos["02-chat-recusa.md"]
    assert "Não encontrei essa informação no acervo" in recusa and "Fontes citadas" not in recusa
    assert "Serviço sugerido para a solicitação: `SEP06`" in recusa
    guardrails = textos["03-chat-guardrails.md"]
    for codigo in ("injecao_prompt", "dado_de_terceiro", "fora_do_escopo"):
        assert f"`{codigo}`" in guardrails
    assert guardrails.count("nenhum (sem LLM)") == 2 and "| Custo | US$ 0,000000 |" in guardrails


def test_solicitacao_para_na_revisao_humana_e_o_dicionario_segue_o_contrato(gerados: Any) -> None:
    _, textos = gerados
    d = DicionarioResposta.model_validate(json.loads(textos["04-solicitacao-pdf.json"])["dicionario"])
    assert d.situacao is SituacaoSolicitacao.AGUARDANDO_REVISAO and d.fontes and not d.pendencias
    matricula = d.dados_extraidos["matricula"]
    assert matricula.valor == "123456" and matricula.origem is not None and matricula.origem.pagina == 1
    assert "| matricula | 123456 | `atestado_ficticio.pdf`, página 1 |" in textos["04-solicitacao-pdf.md"]


def test_pdf_ficticio_tem_todo_o_texto() -> None:
    from uuid import uuid4

    extraido = Extrator().extrair_arquivo(uuid4(), script.pdf_ficticio(), "application/pdf")
    texto = " ".join(" ".join(p.texto for p in extraido.partes).split())
    assert texto == " ".join(script.TEXTO_ATESTADO.split())


def test_minuta_gerencial_confere_os_numeros(gerados: Any) -> None:
    _, textos = gerados
    texto = textos["07-minuta-gerencial.md"]
    assert "Fora do snapshot: 0." in texto and "| 52,5 | sim |" in texto


def test_numero_inventado_aparece_na_conferencia_e_gera_aviso(tmp_path: Path) -> None:
    def inventa(chamada: ChamadaFalsa) -> Any:
        return script.roteiro_falso(chamada).replace("60 solicitações", "9.999 solicitações")

    (aviso,) = script.gerar(_contexto(tmp_path, inventa), ["07"])
    assert "numero_fora_do_snapshot" in aviso
    assert "| 9.999 | **não** |" in (tmp_path / "07-minuta-gerencial.md").read_text(encoding="utf-8")


def test_resposta_fora_do_esperado_e_gravada_com_aviso(tmp_path: Path) -> None:
    def nunca_encontra(chamada: ChamadaFalsa) -> Any:
        return None if chamada.operacao == "embeddings" else "NAO_ENCONTREI"

    avisos = script.gerar(_contexto(tmp_path, nunca_encontra), ["01"])
    assert [a.split(": ")[1] for a in avisos] == ["SEP04 saiu sem citação", "SEP07 saiu sem citação"]
    assert (tmp_path / "01-chat-com-citacao.md").exists()


def test_sem_dado_pessoal_real(gerados: Any) -> None:
    _, textos = gerados
    for nome, texto in textos.items():
        assert not re.search(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b", texto), nome


# ------------------------------------------------------------------ linha de comando
def test_ensaio_marca_os_arquivos_e_nao_grava_na_pasta_de_evidencias(tmp_path: Path) -> None:
    assert script.main(["--falso", "--apenas", "07", "--destino", str(tmp_path)]) == 0
    assert "ENSAIO, NÃO É EVIDÊNCIA" in (tmp_path / "07-minuta-gerencial.md").read_text(encoding="utf-8")
    assert script.main(["--falso"]) == 2


def test_sem_chave_so_os_guardrails_rodam(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert script.main(["--destino", str(tmp_path)]) == 2
    assert list(tmp_path.iterdir()) == []
    assert script.main(["--apenas", "03", "--destino", str(tmp_path)]) == 0
    assert [p.name for p in tmp_path.iterdir()] == ["03-chat-guardrails.md"]


def test_openai_fora_sai_com_mensagem_sem_traceback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(script, "roteiro_falso", lambda chamada: TimeoutError("detalhe interno"))
    assert script.main(["--falso", "--apenas", "01", "--destino", str(tmp_path)]) == 2
    erro = capsys.readouterr().err
    assert "TimeoutError" in erro and "detalhe interno" not in erro
