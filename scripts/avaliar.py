"""Avaliação do RAG (#61): gabarito completo (>= 60 perguntas), métricas, custo e calibração.

Uso:
    python scripts/avaliar.py                       # sem custo: embeddings lexicais + ClienteFalso, sem rede
    python scripts/avaliar.py --politica v1         # com a política de evidência antiga (antes/depois)
    python scripts/avaliar.py --calibrar            # sem custo: varre os limiares com os sinais gravados
    python scripts/avaliar.py --real                # OpenAI (OPENAI_API_KEY no ambiente), índice em memória
    python scripts/avaliar.py --real --postgres     # OpenAI + índice e busca no Postgres (DATABASE_URL)
    python scripts/avaliar.py --gabarito reduzido   # as 20 perguntas do MVP (rodadas reais de 14/12)
    python scripts/avaliar.py --gerar-gabarito      # recria tests/eval/gabarito.json e gabarito_reduzido.json

Grava ``docs/evidencias/avaliacao/<AAAA-MM-DD>-<gabarito>-<modo>[-postgres]-<politica>.md`` e ``.json``.
Sai com código 1 se, no modo real, alguma meta não for atingida. Estimativa do modo real com o gabarito
completo: ~US$ 0,05 (indexar ~15 mil tokens de acervo + ~91 respostas do gpt-5.6-luna); o relatório grava o
custo medido. ``--postgres`` grava o índice do acervo em ``rag.chunk`` (embeddings pagos uma vez, cache em
``rag.embedding_cache``) e lê só do ambiente (nunca do ``.env``).
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from seplag_ia.ia.avaliacao import (
    avaliar,
    carregar_gabarito,
    gerar_gabarito_reduzido,
    montar_rag,
    responder_rag,
)
from seplag_ia.ia.avaliacao.calibracao import melhores, varrer
from seplag_ia.ia.avaliacao.executor import ClienteLexical, RagMontado, idf_do_acervo
from seplag_ia.ia.avaliacao.gabarito import (
    ARQUIVO_GABARITO,
    ARQUIVO_GABARITO_COMPLETO,
    gerar_gabarito_completo,
    salvar_gabarito,
)
from seplag_ia.ia.llm import (
    ClienteOpenAI,
    RegistradorMemoria,
    carregar_configuracao_llm,
)
from seplag_ia.ia.llm.falso import ChamadaFalsa
from seplag_ia.ia.rag import (
    AcervoCompartilhado,
    BuscadorPostgres,
    RepositorioChunksPostgres,
)

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "docs" / "evidencias" / "avaliacao"
# Política v1 (antes da #61): similaridade OU cobertura, sem piso e sem mínimo de termos.
POLITICAS = {
    "v1": {"limiar_similaridade_minima": 0.0, "min_termos_cobertos": 0},
    "v2": {},  # os padrões de seplag_ia.ia.rag.busca
}


def roteiro_falso(chamada: ChamadaFalsa) -> str | None:
    """Chat: resposta curta citando o trecho [1] (a recusa vem só da política de evidência)."""
    return "Conforme o trecho do acervo [1], siga a orientação indicada na fonte."


def montar_no_postgres(cliente: ClienteOpenAI, politica: dict[str, float | int]) -> RagMontado:
    """Indexa o acervo no Postgres (sem refazer o que já está lá) e devolve o buscador do banco."""
    from seplag_ia.core.banco import banco_da_configuracao

    banco = banco_da_configuracao(os.environ.get("DATABASE_URL"))
    if banco is None:
        raise SystemExit("--postgres exige DATABASE_URL no ambiente (banco com as migrações aplicadas)")
    AcervoCompartilhado(banco=banco).buscador(cliente)  # indexa na primeira chamada
    textos: dict[str, list[str]] = {}
    for item in RepositorioChunksPostgres(banco).ativos():
        textos.setdefault(item.chunk.documento_id, []).append(item.chunk.texto)
    return RagMontado(BuscadorPostgres(banco, cliente, **politica), textos)


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--real", action="store_true", help="usa a OpenAI (OPENAI_API_KEY)")
    args.add_argument("--postgres", action="store_true", help="índice e busca no Postgres (com --real)")
    args.add_argument("--gabarito", choices=("completo", "reduzido"), default="completo")
    args.add_argument("--politica", choices=tuple(POLITICAS), default="v2", help="política de evidência")
    args.add_argument("--calibrar", action="store_true", help="varre os limiares com os sinais gravados")
    args.add_argument("--gerar-gabarito", action="store_true", help="recria os gabaritos a partir do acervo")
    args.add_argument("--filtrar-servico", action="store_true", help="busca só no serviço da pergunta")
    opcoes = args.parse_args(argv)

    if opcoes.gerar_gabarito:
        salvar_gabarito(gerar_gabarito_reduzido())
        salvar_gabarito(gerar_gabarito_completo(), ARQUIVO_GABARITO_COMPLETO)
        print(f"gabaritos gravados em {ARQUIVO_GABARITO.parent.relative_to(RAIZ)}")
        return 0
    if opcoes.postgres and not opcoes.real:
        raise SystemExit("--postgres só com --real (o índice no banco precisa dos embeddings reais)")

    modo = "real" if opcoes.real else "falso"
    politica = POLITICAS[opcoes.politica]
    registrador = RegistradorMemoria()
    if opcoes.real:
        cliente = ClienteOpenAI(carregar_configuracao_llm(), registrador=registrador)
    else:
        cliente = ClienteLexical(roteiro_falso, idf=idf_do_acervo())
    rag = montar_no_postgres(cliente, politica) if opcoes.postgres else montar_rag(cliente, **politica)
    gabarito = carregar_gabarito(
        ARQUIVO_GABARITO if opcoes.gabarito == "reduzido" else ARQUIVO_GABARITO_COMPLETO
    )
    indexacao = len(registrador.registros)
    relatorio_ini = datetime.now(UTC)
    relatorio = avaliar(
        gabarito,
        responder_rag(rag, cliente, filtrar_servico=opcoes.filtrar_servico),
        rag.textos_por_documento,
        modo=modo,
        agora=relatorio_ini,
        rotulo=f"gabarito {opcoes.gabarito}, modo {modo}"
        + (" no Postgres" if opcoes.postgres else "")
        + f", política {opcoes.politica}",
    )
    # Os extras leem o registrador DEPOIS da avaliação (antes, o custo saía sempre 0).
    relatorio = replace(relatorio, extras=_extras(opcoes, registrador, indexacao, politica))
    sufixo = f"{opcoes.gabarito}-{modo}" + ("-postgres" if opcoes.postgres else "") + f"-{opcoes.politica}"
    DESTINO.mkdir(parents=True, exist_ok=True)
    base = DESTINO / f"{datetime.now(UTC).date().isoformat()}-{sufixo}"
    base.with_suffix(".md").write_text(relatorio.como_markdown(), encoding="utf-8")
    base.with_suffix(".json").write_text(relatorio.como_json() + "\n", encoding="utf-8")
    for nome, m in relatorio.metricas.items():
        print(f"{nome}: {m.valor} ({m.numerador}/{m.denominador})")
    print(f"n_erros: {relatorio.n_erros}")
    print(f"relatório: {base.with_suffix('.md')}")

    if opcoes.calibrar:
        _imprimir_calibracao(gabarito, {r.id: r for r in relatorio.resultados})
    falhou = any(m.atingiu is False for m in relatorio.metricas.values())
    return 1 if (opcoes.real and falhou) else 0


def _extras(
    opcoes: argparse.Namespace,
    registrador: RegistradorMemoria,
    indexacao: int,
    politica: dict[str, float | int],
) -> dict[str, object]:
    extras: dict[str, object] = {
        "Política de evidência": opcoes.politica
        + (" (similaridade OU cobertura)" if opcoes.politica == "v1" else ""),
        "Busca": "Postgres (BuscadorPostgres)" if opcoes.postgres else "memória (BuscadorMemoria)",
    }
    if opcoes.real:
        regs = registrador.registros
        latencias = sorted(
            r.latencia_ms for r in regs if r.operacao != "embeddings" and r.latencia_ms is not None
        )
        extras["Custo medido (US$)"] = (
            f"{registrador.custo_total_usd:.4f} ({len(regs)} chamadas, {indexacao} na indexação)"
        )
        if latencias:
            extras["Latência do chat (ms)"] = (
                f"mediana {latencias[len(latencias) // 2]}, máxima {latencias[-1]}, {len(latencias)} chamadas"
            )
    else:
        extras["Custo (US$)"] = "0 (sem rede)"
    return extras


def _imprimir_calibracao(gabarito, resultados) -> None:  # type: ignore[no-untyped-def]
    combinacoes = melhores(varrer(gabarito, resultados))
    print("\ncalibração (só evidência da busca; menor recusa indevida com recusa correta >= 0,90):")
    print("forte  minima  cob   min_termos  recusa_correta  recusa_indevida")
    for c in combinacoes[:15]:
        print(
            f"{c.limiar_similaridade:.2f}   {c.limiar_similaridade_minima:.2f}    {c.limiar_cobertura:.2f}  "
            f"{c.min_termos_cobertos}           {c.recusa_correta:.2f}            {c.recusa_indevida:.2f}"
        )


if __name__ == "__main__":
    sys.exit(main())
