"""Cria as issues do backlog (scripts/github/backlog.json) no GitHub, sem duplicar.

Uso:
    python scripts/github/criar_backlog.py --squad ia            # só um squad
    python scripts/github/criar_backlog.py --fase F0             # só uma fase
    python scripts/github/criar_backlog.py --dry-run             # mostra sem criar
Requer `gh auth login` e `configurar_repo.py` já executado (labels e milestones).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

MILESTONE = {
    "F0": "F0 — Fundação",
    "F1": "F1 — Fatia vertical",
    "F2": "F2 — Funcionalidades completas",
    "F3": "F3 — Endurecimento",
    "F4": "F4 — Entrega",
}
TIPO_POR_PREFIXO = {
    "Documentação": "tipo:tarefa",
    "Configurar": "tipo:tarefa",
    "Deploy": "tipo:tarefa",
    "Contrato": "tipo:contrato",
    "Migrações": "tipo:contrato",
}


def gh(*args: str) -> str:
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"gh {' '.join(args[:3])}… falhou: {r.stderr.strip()}")
    return r.stdout


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--squad")
    ap.add_argument("--fase")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    itens = json.loads((Path(__file__).parent / "backlog.json").read_text(encoding="utf-8"))
    itens = [
        i for i in itens if (not a.squad or i["squad"] == a.squad) and (not a.fase or i["fase"] == a.fase)
    ]
    existentes: set[str] = set()
    if not a.dry_run:
        lista = gh("issue", "list", "--state", "all", "--limit", "500", "--json", "title")
        existentes = {i["title"] for i in json.loads(lista)}
    for it in itens:
        titulo = f"[{it['fase']}] {it['titulo']}"
        if titulo in existentes:
            print("já existe:", titulo)
            continue
        tipo = next((v for k, v in TIPO_POR_PREFIXO.items() if it["titulo"].startswith(k)), "tipo:feat")
        prio = "prio:alta" if it["fase"] in ("F0", "F1") else "prio:media"
        labels = [f"squad:{it['squad']}", f"fase:{it['fase']}", tipo, prio]
        if tipo == "tipo:contrato":
            labels.append("contrato")
        corpo = (
            f"## Objetivo\n{it['titulo']}\n\n## Critérios de aceite\n"
            + "\n".join(f"- [ ] {c.strip()}" for c in it["criterios"].split(";") if c.strip())
            + f"\n- [ ] Definição de Pronto do `CONTRIBUTING.md` §4 atendida\n\n"
            f"## Rastreabilidade\nAtende: {it['requisitos']}\n\n"
            f"## Agente principal sugerido\n`{it['agente']}`\n\n"
            f"## Dependências\n_(liste aqui as issues que precisam estar prontas antes)_\n"
        )
        if a.dry_run:
            print("[dry-run]", titulo, labels)
            continue
        url = gh(
            "issue",
            "create",
            "--title",
            titulo,
            "--body",
            corpo,
            "--label",
            ",".join(labels),
            "--milestone",
            MILESTONE[it["fase"]],
        ).strip()
        print("criada:", url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
