"""Cria labels, milestones (F0–F4) e as issues fixadas de status no GitHub.

Uso (uma vez, pela Gabriele, com `gh auth login` feito):
    python scripts/github/configurar_repo.py
Idempotente: o que já existe é mantido.
"""

from __future__ import annotations

import json
import subprocess
import sys

LABELS = {
    # squads
    "squad:nucleo": ("1d76db", "Squad Núcleo (Gabriele)"),
    "squad:dados": ("0e8a16", "Squad Dados (Leandro)"),
    "squad:ia": ("5319e7", "Squad IA (Adriano)"),
    "squad:experiencia": ("d93f0b", "Squad Experiência (Maria Luiza)"),
    # tipos
    "tipo:feat": ("a2eeef", "Funcionalidade"),
    "tipo:bug": ("d73a4a", "Defeito"),
    "tipo:tarefa": ("c5def5", "Tarefa técnica"),
    "tipo:duvida": ("d876e3", "Dúvida de requisito"),
    "tipo:adr": ("fbca04", "Decisão de arquitetura"),
    "tipo:contrato": ("b60205", "Mudança de contrato entre squads"),
    "tipo:handoff": ("f9d0c4", "Pedido/entrega entre squads"),
    "contrato": ("b60205", "Toca contracts/, migrações ou config/dominio"),
    # fases
    "fase:F0": ("ededed", "Fundação"),
    "fase:F1": ("ededed", "Fatia vertical"),
    "fase:F2": ("ededed", "Funcionalidades completas"),
    "fase:F3": ("ededed", "Endurecimento"),
    "fase:F4": ("ededed", "Entrega"),
    # prioridade / estado
    "prio:alta": ("b60205", ""),
    "prio:media": ("fbca04", ""),
    "prio:baixa": ("0e8a16", ""),
    "bloqueado": ("000000", "Aguardando outra issue/squad"),
    "precisa:nucleo": ("1d76db", ""),
    "precisa:dados": ("0e8a16", ""),
    "precisa:ia": ("5319e7", ""),
    "precisa:experiencia": ("d93f0b", ""),
    "seguranca": ("b60205", "Revisão do nucleo-seguranca"),
    "lgpd": ("b60205", "Dados pessoais"),
    "a11y": ("006b75", "Acessibilidade"),
    "status": ("bfdadc", "Issue fixada de status do squad"),
}
MILESTONES = {
    "F0 — Fundação": "Repo, CI, Docker, contratos v1, migrações base, wireframes, ADRs, acervo pesquisado",
    "F1 — Fatia vertical": "Login, chat com RAG e citação, abrir solicitação, fila simples",
    "F2 — Funcionalidades completas": (
        "Multiformato, workflow do agente, revisão, notificações, dashboard 5+5, minuta gerencial"
    ),
    "F3 — Endurecimento": "2FA, criptografia, RLS, LGPD, acessibilidade, avaliação do RAG, e2e, produção",
    "F4 — Entrega": "Documentação final, relatório técnico, apresentação, v1.0.0",
}
CORPO_STATUS = (
    "Issue fixada de status diário. O Claude líder do squad comenta aqui ao fim de cada sessão "
    "(modelo em docs/03-git-e-coordenacao.md §6)."
)
SQUADS = {"nucleo": "Núcleo", "dados": "Dados", "ia": "IA", "experiencia": "Experiência"}


def gh(*args: str, check: bool = True) -> str:
    r = subprocess.run(["gh", *args], capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit(f"gh {' '.join(args)} falhou: {r.stderr.strip()}")
    return r.stdout


def main() -> int:
    existentes = {lb["name"] for lb in json.loads(gh("label", "list", "--limit", "200", "--json", "name"))}
    for nome, (cor, desc) in LABELS.items():
        if nome not in existentes:
            gh("label", "create", nome, "--color", cor, "--description", desc)
            print("label criada:", nome)
    repo = json.loads(gh("repo", "view", "--json", "nameWithOwner"))["nameWithOwner"]
    ms = {m["title"] for m in json.loads(gh("api", f"repos/{repo}/milestones?state=all", "--paginate"))}
    for titulo, desc in MILESTONES.items():
        if titulo not in ms:
            gh("api", f"repos/{repo}/milestones", "-f", f"title={titulo}", "-f", f"description={desc}")
            print("milestone criado:", titulo)
    lista = gh("issue", "list", "--label", "status", "--state", "all", "--json", "title")
    abertas = {i["title"] for i in json.loads(lista)}
    for cod, nome in SQUADS.items():
        titulo = f"Status — Squad {nome}"
        if titulo not in abertas:
            url = gh(
                "issue", "create", "--title", titulo, "--label", f"status,squad:{cod}", "--body", CORPO_STATUS
            ).strip()
            gh("issue", "pin", url, check=False)
            print("issue de status:", url)
    print("Pronto. Falta (manual): proteção de branches e Project board — ver docs/03 §9.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
