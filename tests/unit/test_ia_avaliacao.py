"""Testes da avaliação reduzida do RAG (#61): gabarito, métricas e execução com o cliente falso."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from seplag_ia.ia.avaliacao import (
    CitacaoAvaliada,
    ItemGabarito,
    ResultadoPergunta,
    avaliar,
    calcular_metricas,
    carregar_gabarito,
    gerar_gabarito_reduzido,
)
from seplag_ia.ia.avaliacao.gabarito import DIRETORIO_ACERVO, SERVICOS
from seplag_ia.ia.avaliacao.metricas import citacao_verificavel

RAIZ = Path(__file__).resolve().parents[2]


def item(id_: str, respondivel: bool, esperados: tuple[str, ...] = ()) -> ItemGabarito:
    return ItemGabarito(
        id=id_, servico="SEP01", pergunta="?", respondivel=respondivel,
        documentos_esperados=esperados, resposta_esperada="",
    )  # fmt: skip


TEXTOS = {"D1": ["O holerite sai no Portal do Servidor."], "D2": ["Outro texto."]}


# ------------------------------------------------------------------ gabarito


def test_gabarito_versionado_igual_ao_gerado_do_acervo() -> None:
    assert carregar_gabarito() == gerar_gabarito_reduzido()


def test_gabarito_tem_2_por_servico_e_metade_sem_resposta() -> None:
    g = carregar_gabarito()
    assert len(g) == 20
    for servico in SERVICOS:
        do_servico = [i for i in g if i.servico == servico]
        assert [i.respondivel for i in do_servico] == [True, False]
        assert do_servico[0].documentos_esperados and not do_servico[1].documentos_esperados


def test_documentos_esperados_existem_no_acervo() -> None:
    ids = set()
    for caminho in DIRETORIO_ACERVO.glob("*.json"):
        ids |= {d["id"] for d in json.loads(caminho.read_text(encoding="utf-8"))["documentos"]}
    assert all(d in ids for i in carregar_gabarito() for d in i.documentos_esperados)


def test_lote_sem_pergunta_sem_resposta_falha(tmp_path: Path) -> None:
    for s in SERVICOS:
        (tmp_path / f"{s}.json").write_text(
            json.dumps(
                {"fatos": [], "perguntas_exemplo": [{"pergunta": "x", "respondivel": True, "fatos_ids": []}]}
            ),
            encoding="utf-8",
        )
    with pytest.raises(ValueError):
        gerar_gabarito_reduzido(tmp_path)


# ------------------------------------------------------------------ métricas


def test_metricas_com_numerador_e_denominador() -> None:
    gabarito = [item("a", True, ("D1",)), item("b", True, ("D1",)), item("c", False), item("d", False)]
    boa = CitacaoAvaliada(documento_id="D1", trecho="o holerite  sai no portal")
    inventada = CitacaoAvaliada(documento_id="D1", trecho="o prazo é de 30 dias")
    resultados = {
        "a": ResultadoPergunta(id="a", documentos_recuperados=("D2", "D1"), recusou=False, citacoes=(boa,)),
        "b": ResultadoPergunta(
            id="b", documentos_recuperados=("D2",), recusou=False, citacoes=(boa, inventada)
        ),
        "c": ResultadoPergunta(id="c", documentos_recuperados=(), recusou=True),
        "d": ResultadoPergunta(id="d", documentos_recuperados=("D2",), recusou=False),  # respondeu sem citar
    }
    m = calcular_metricas(gabarito, resultados, TEXTOS)
    assert (m["hit_at_5"].numerador, m["hit_at_5"].denominador, m["hit_at_5"].valor) == (1, 2, 0.5)
    assert (m["fidelidade_citacao"].numerador, m["fidelidade_citacao"].denominador) == (1, 3)
    assert (m["recusa_correta"].valor, m["recusa_correta"].atingiu) == (0.5, False)
    assert m["recusa_indevida"].valor == 0 and m["recusa_indevida"].atingiu is None


def test_denominador_zero_e_none() -> None:
    m = calcular_metricas(
        [item("a", True, ("D1",))],
        {"a": ResultadoPergunta(id="a", documentos_recuperados=(), recusou=True)},
        TEXTOS,
    )
    assert m["recusa_correta"].valor is None and m["fidelidade_citacao"].valor is None


def test_hit_so_conta_os_5_primeiros() -> None:
    r = ResultadoPergunta(id="a", documentos_recuperados=("X1", "X2", "X3", "X4", "X5", "D1"), recusou=True)
    assert calcular_metricas([item("a", True, ("D1",))], {"a": r}, TEXTOS)["hit_at_5"].valor == 0


def test_citacao_de_outro_documento_nao_vale() -> None:
    assert not citacao_verificavel(CitacaoAvaliada(documento_id="D2", trecho="O holerite sai"), TEXTOS)
    assert citacao_verificavel(CitacaoAvaliada(documento_id="D1", trecho="O holerite sai…"), TEXTOS)


def test_falha_de_uma_pergunta_nao_derruba() -> None:
    def responder(i: ItemGabarito) -> ResultadoPergunta:
        raise RuntimeError("x")

    r = avaliar([item("a", False)], responder, TEXTOS, modo="falso")
    assert not r.resultados[0].recusou and r.resultados[0].erro == "RuntimeError"
    assert "Modo sem custo (falso)" in r.como_markdown()


# ------------------------------------------------------------------ erro técnico conta como falha


def test_erro_nao_infla_recusa_correta() -> None:
    """OpenAI fora do ar: nenhuma pergunta sem resposta pode virar "recusa correta"."""
    gabarito = [item("a", True, ("D1",)), item("c", False), item("d", False)]
    resultados = {
        i.id: ResultadoPergunta(id=i.id, documentos_recuperados=(), recusou=True, erro="indisponivel")
        for i in gabarito
    }  # mesmo marcado como recusa, o erro manda
    m = calcular_metricas(gabarito, resultados, TEXTOS)
    assert (m["recusa_correta"].numerador, m["recusa_correta"].denominador) == (0, 2)
    assert m["recusa_correta"].atingiu is False
    assert m["recusa_indevida"].numerador == 0
    assert (m["hit_at_5"].numerador, m["hit_at_5"].denominador) == (0, 1)
    assert (m["fidelidade_citacao"].numerador, m["fidelidade_citacao"].denominador) == (0, 3)
    assert (m["erros"].numerador, m["erros"].denominador, m["erros"].meta) == (3, 3, None)


def test_erro_conta_como_falha_ao_lado_dos_acertos() -> None:
    gabarito = [item("a", True, ("D1",)), item("b", True, ("D1",)), item("c", False), item("d", False)]
    boa = CitacaoAvaliada(documento_id="D1", trecho="O holerite sai no Portal do Servidor.")
    resultados = {
        "a": ResultadoPergunta(id="a", documentos_recuperados=("D1",), recusou=False, citacoes=(boa,)),
        "b": ResultadoPergunta(id="b", documentos_recuperados=("D1",), recusou=False, erro="timeout"),
        "c": ResultadoPergunta(id="c", documentos_recuperados=(), recusou=True),
        "d": ResultadoPergunta(id="d", documentos_recuperados=(), recusou=False, erro="RuntimeError"),
    }
    m = calcular_metricas(gabarito, resultados, TEXTOS)
    assert (m["hit_at_5"].numerador, m["hit_at_5"].denominador) == (1, 2)  # b recuperou, mas deu erro
    assert (m["recusa_correta"].numerador, m["recusa_correta"].denominador) == (1, 2)
    assert (m["fidelidade_citacao"].numerador, m["fidelidade_citacao"].denominador) == (1, 3)
    assert (m["erros"].numerador, m["erros"].denominador) == (2, 4)


def test_erro_llm_no_rag_vira_erro_e_nao_recusa() -> None:
    from types import SimpleNamespace

    from seplag_ia.ia.avaliacao import responder_rag
    from seplag_ia.ia.llm.tipos import ErroLLM

    class BuscadorQuebrado:
        def buscar(self, *a: object, **k: object) -> object:
            raise ErroLLM("indisponivel")

    rag = SimpleNamespace(buscador=BuscadorQuebrado(), textos_por_documento=TEXTOS)
    relatorio = avaliar([item("c", False)], responder_rag(rag, cliente=None), TEXTOS, modo="real")  # type: ignore[arg-type]
    r = relatorio.resultados[0]
    assert r.erro == "indisponivel" and not r.recusou
    assert relatorio.metricas["recusa_correta"].numerador == 0
    assert relatorio.n_erros == 1
    assert json.loads(relatorio.como_json())["n_erros"] == 1
    assert "Perguntas com erro técnico: 1" in relatorio.como_markdown()


# ------------------------------------------------------------------ ponta a ponta (cliente falso)


def test_script_ponta_a_ponta_com_cliente_falso(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    spec = importlib.util.spec_from_file_location("avaliar", RAIZ / "scripts" / "avaliar.py")
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setattr(script, "DESTINO", tmp_path)
    assert script.main(["--gabarito", "reduzido"]) == 0
    md = next(tmp_path.glob("*-reduzido-falso-v2.md")).read_text(encoding="utf-8")
    assert "hit@5" in md and "Recusa correta" in md and md.count("| SEP") == 20
    assert "IC 95% (Wilson)" in md and "**Custo (US$):** 0" in md
    dados = json.loads(next(tmp_path.glob("*-reduzido-falso-v2.json")).read_text(encoding="utf-8"))
    assert set(dados["metricas"]) == {
        "hit_at_5",
        "fidelidade_citacao",
        "recusa_correta",
        "recusa_indevida",
        "erros",
    }
    assert dados["n_erros"] == 0
    assert dados["metricas"]["fidelidade_citacao"]["valor"] == 1.0  # citações do RAG sempre verificáveis
    # motivo de cada resposta (#61, calibração): recusas somam no resumo por motivo
    assert dados["prompt_rag"] == "rag_resposta@0.2.0" and "`rag_resposta@0.2.0`" in md
    validos = {"respondida", "sem_evidencia", "modelo_nao_encontrou", "citacao_invalida"}
    assert all(r["motivo"] in validos for r in dados["resultados"])
    assert all((r["motivo"] == "respondida") == (not r["recusou"]) for r in dados["resultados"])
    assert sum(dados["motivos_recusa"].values()) == sum(r["recusou"] for r in dados["resultados"])
    assert "| Motivo |" in md and "**Recusas por motivo:**" in md


def test_script_completo_politica_v1_e_calibracao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    spec = importlib.util.spec_from_file_location("avaliar", RAIZ / "scripts" / "avaliar.py")
    assert spec and spec.loader
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setattr(script, "DESTINO", tmp_path)
    assert script.main(["--politica", "v1", "--calibrar"]) == 0
    dados = json.loads(next(tmp_path.glob("*-completo-falso-v1.json")).read_text(encoding="utf-8"))
    assert len(dados["resultados"]) >= 60 and set(dados["por_categoria"]) == {
        "respondivel",
        "sem_resposta_acervo",
        "fora_do_escopo",
    }
    assert all(r["sinais"] for r in dados["resultados"])
    assert "recusa_correta" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        script.main(["--postgres"])  # --postgres exige --real


def test_motivo_de_cada_recusa_no_relatorio() -> None:
    gabarito = [item("a", True, ("D1",)), item("b", True, ("D1",)), item("c", False), item("d", False)]
    motivos = {"a": "modelo_nao_encontrou", "b": "respondida", "c": "sem_evidencia", "d": None}

    def responder(i: ItemGabarito) -> ResultadoPergunta:
        if i.id == "d":
            return ResultadoPergunta(id="d", documentos_recuperados=(), recusou=False, erro="timeout")
        return ResultadoPergunta(
            id=i.id, documentos_recuperados=("D1",), recusou=i.id != "b", motivo=motivos[i.id]
        )

    r = avaliar(gabarito, responder, TEXTOS, modo="real")
    assert r.motivos_recusa == {"modelo_nao_encontrou": 1, "sem_evidencia": 1}  # erro não é recusa
    md = r.como_markdown()
    assert "| a |  | sim | sim | sim | modelo_nao_encontrou |  |  | 0 |  |" in md
    assert "| d |  | não | — | não |  |  |  | 0 | timeout |" in md
    assert json.loads(r.como_json())["resultados"][3]["motivo"] is None
