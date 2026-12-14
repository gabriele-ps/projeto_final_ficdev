"""Avaliação do RAG com o gabarito reduzido (#61).

Uso:
    python scripts/avaliar.py                    # modo falso (ClienteFalso, sem rede): encanamento
    python scripts/avaliar.py --real             # modo real (OPENAI_API_KEY no ambiente)
    python scripts/avaliar.py --gerar-gabarito   # recria tests/eval/gabarito_reduzido.json

Grava ``docs/evidencias/avaliacao/<AAAA-MM-DD>-<modo>.md`` e ``.json``. Sai com código 1 se, no
modo real, alguma meta não for atingida.
"""

from __future__ import annotations

import argparse
import sys
from datetime import UTC, datetime
from pathlib import Path

from seplag_ia.ia.avaliacao import (
    avaliar,
    carregar_gabarito,
    gerar_gabarito_reduzido,
    montar_rag,
    responder_rag,
)
from seplag_ia.ia.avaliacao.gabarito import ARQUIVO_GABARITO, salvar_gabarito
from seplag_ia.ia.llm import ClienteFalso, ClienteOpenAI, carregar_configuracao_llm
from seplag_ia.ia.llm.falso import ChamadaFalsa

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "docs" / "evidencias" / "avaliacao"


def roteiro_falso(chamada: ChamadaFalsa) -> str | None:
    """Embeddings: determinísticos (None). Chat: resposta curta citando o trecho [1]."""
    if chamada.operacao == "embeddings":
        return None
    return "Conforme o trecho do acervo [1], siga a orientação indicada na fonte."


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--real", action="store_true", help="usa a OpenAI (OPENAI_API_KEY)")
    args.add_argument("--gerar-gabarito", action="store_true", help="recria o gabarito a partir do acervo")
    args.add_argument("--filtrar-servico", action="store_true", help="busca só no serviço da pergunta")
    opcoes = args.parse_args(argv)

    if opcoes.gerar_gabarito:
        salvar_gabarito(gerar_gabarito_reduzido())
        print(f"gabarito gravado em {ARQUIVO_GABARITO.relative_to(RAIZ)}")
        return 0

    modo = "real" if opcoes.real else "falso"
    cliente = ClienteOpenAI(carregar_configuracao_llm()) if opcoes.real else ClienteFalso(roteiro_falso)
    rag = montar_rag(cliente)
    gabarito = carregar_gabarito()
    relatorio = avaliar(
        gabarito,
        responder_rag(rag, cliente, filtrar_servico=opcoes.filtrar_servico),
        rag.textos_por_documento,
        modo=modo,
    )
    DESTINO.mkdir(parents=True, exist_ok=True)
    base = DESTINO / f"{datetime.now(UTC).date().isoformat()}-{modo}"
    base.with_suffix(".md").write_text(relatorio.como_markdown(), encoding="utf-8")
    base.with_suffix(".json").write_text(relatorio.como_json() + "\n", encoding="utf-8")
    for nome, m in relatorio.metricas.items():
        print(f"{nome}: {m.valor} ({m.numerador}/{m.denominador})")
    print(f"n_erros: {relatorio.n_erros}")
    print(f"relatório: {base.with_suffix('.md')}")
    falhou = any(m.atingiu is False for m in relatorio.metricas.values())
    return 1 if (opcoes.real and falhou) else 0


if __name__ == "__main__":
    sys.exit(main())
