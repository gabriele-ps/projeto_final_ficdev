"""Teste de ponta a ponta pela API, com as contas da demonstração (#41).

Uso (API, banco e acervo no ar, depois de `scripts/preparar_demo.py --autorizar-acervo`):
    python scripts/e2e_api.py                         # pede a senha das contas de demo, sem mostrar
    API_URL=http://localhost:8001 python scripts/e2e_api.py

Fluxo: chat com citação -> "não encontrei" com oferta -> solicitação SEP07 -> processamento pela IA
-> RN11 (o solicitante não vê o estado interno) -> RBAC na fila -> mesa de revisão (dicionário e minuta)
-> edição (RN08) -> RN10 (quem editou não aprova) -> aprovação por outra pessoa -> resposta ao
solicitante -> dashboard -> relatório gerencial (gerar, aprovar, exportar md; pdf fica fora do MVP).

Chama o LLM de verdade (custa alguns centavos) e cria dados fictícios no banco. Nunca imprime a senha
nem os tokens. Sai com código 1 se algum passo falhar. Evidência: docs/evidencias/F4/41-e2e-api.md.
"""

import getpass
import json
import os
import sys
import time
import uuid
from datetime import date, timedelta

import httpx

B = os.environ.get("API_URL", "http://localhost:8001") + "/v1"
SENHA = os.environ.get("SENHA_DEMO") or getpass.getpass("Senha das contas de demo: ")


def _idempotencia(req: httpx.Request) -> None:
    if req.method == "POST" and "Idempotency-Key" not in req.headers:
        req.headers["Idempotency-Key"] = str(uuid.uuid4())


C = httpx.Client(timeout=120, event_hooks={"request": [_idempotencia]})
falhas: list[str] = []


def passo(nome: str, ok: bool, detalhe: str = "") -> None:
    print(f"{'✅' if ok else '❌'} {nome}" + (f" | {detalhe}" if detalhe else ""), flush=True)
    if not ok:
        falhas.append(nome)


def login(email: str) -> dict:
    r = C.post(f"{B}/auth/login", json={"login": email, "senha": SENHA})
    passo(f"login {email.split('@')[0]}", r.status_code == 200, f"HTTP {r.status_code}")
    if r.status_code != 200:
        sys.exit("login falhou; confira a senha")
    return {"Authorization": f"Bearer {r.json()['tokens']['access_token']}"}


def curto(x: object, n: int = 220) -> str:
    return json.dumps(x, ensure_ascii=False)[:n]


t0 = time.time()
cid = login("cidadao.demo@exemplo.invalid")
eq = login("equipe.demo@exemplo.invalid")
apr = login("aprovacao.demo@exemplo.invalid")

# 1. Chat com citação (RF07, regra 4)
conv = C.post(f"{B}/conversas", headers=cid, json={}).json()
t = time.time()
r = C.post(
    f"{B}/conversas/{conv['id']}/mensagens",
    headers=cid,
    json={"texto": "Peguei um atestado de 10 dias. Preciso passar pela perícia médica?", "tags": []},
)
resp = r.json() if r.status_code == 200 else {}
passo(
    "chat responde com citação",
    r.status_code == 200 and resp.get("teve_evidencia") and len(resp.get("citacoes", [])) > 0,
    f"HTTP {r.status_code}, {len(resp.get('citacoes', []))} citações, {time.time() - t:.0f}s, "
    f"oferta_solicitacao={resp.get('oferta_solicitacao')}, sugerido={resp.get('servico_sugerido')}",
)
if resp.get("citacoes"):
    print("   1ª citação:", curto(resp["citacoes"][0], 300))

# 2. Pergunta sem evidência -> "não encontrei" + oferta (regra 4)
r = C.post(
    f"{B}/conversas/{conv['id']}/mensagens",
    headers=cid,
    json={"texto": "Qual o horário de atendimento do Disque-Servidor?", "tags": []},
)
resp2 = r.json() if r.status_code == 200 else {}
passo(
    "sem evidência: não inventa e oferece solicitação",
    r.status_code == 200 and not resp2.get("teve_evidencia") and resp2.get("oferta_solicitacao"),
    f"HTTP {r.status_code}, texto: {resp2.get('texto', '')[:90]!r}",
)

# 3. Abre a solicitação SEP07
r = C.post(
    f"{B}/solicitacoes",
    headers=cid,
    json={
        "servico": "SEP07",
        "descricao": (
            "Recebi atestado médico de 10 dias e quero saber como solicitar a licença "
            "e se preciso de perícia."
        ),
        "campos": {"matricula": "999001", "tipo_licenca": "tratamento da própria saúde"},
        "conversa_id": conv["id"],
    },
)
sol = r.json()
protocolo = sol.get("protocolo")
passo(
    "solicitação aberta",
    r.status_code in (200, 201) and bool(protocolo),
    f"HTTP {r.status_code}, {protocolo}, {sol.get('situacao')}",
)
if not protocolo:
    print(curto(sol, 600))
    sys.exit(1)

# 4. Processamento pela IA até aguardar revisão (RF08)
situacao = sol.get("situacao")
t = time.time()
while situacao in (None, "recebida", "em_processamento") and time.time() - t < 300:
    time.sleep(3)
    # estado interno: só a equipe vê (o solicitante vê "em_processamento", RN11)
    rr = C.get(f"{B}/revisao/{protocolo}", headers=eq)
    situacao = rr.json().get("solicitacao", {}).get("situacao") if rr.status_code == 200 else None
publica = C.get(f"{B}/solicitacoes/{protocolo}", headers=cid).json().get("situacao")
passo(
    "IA processa e para em aguardando_revisao",
    situacao == "aguardando_revisao",
    f"{situacao} em {time.time() - t:.0f}s",
)
passo(
    "solicitante não vê o estado interno (RN11)",
    publica == "em_processamento",
    f"situação pública: {publica}",
)

# 5. Solicitante não acessa a mesa de revisão (RBAC)
r = C.get(f"{B}/revisao/fila", headers=cid)
passo("solicitante barrado na fila de revisão", r.status_code == 403, f"HTTP {r.status_code}")

# 6. Atendente vê na fila
fila = C.get(f"{B}/revisao/fila", headers=eq, params={"por_pagina": 100}).json()
na_fila = any(protocolo in curto(i, 2000) for i in fila.get("itens", []))
passo("aparece na fila da equipe", na_fila, f"total na fila: {fila.get('total')}")

# 7. Mesa de revisão: dicionário + minuta
item = C.get(f"{B}/revisao/{protocolo}", headers=eq).json()
versoes = item.get("versoes", [])
ultima = max((v.get("versao", 0) for v in versoes), default=0)
minuta = (item.get("dicionario") or {}).get("minuta_resposta") or ""
fontes = (item.get("dicionario") or {}).get("fontes") or []
print(f"   minuta da IA ({len(minuta)} caracteres, {len(fontes)} fontes): {minuta[:300]!r}")
passo(
    "mesa mostra dicionário e minuta",
    bool(minuta) and ultima >= 1,
    f"versão {ultima}, minuta: {minuta[:120]!r}",
)

# 8. Revisor edita (RN08: nova versão)
r = C.post(
    f"{B}/revisao/{protocolo}/versoes",
    headers=eq,
    json={
        "versao_base": ultima,
        "minuta_resposta": minuta + "\n\nRevisado pela equipe (teste e2e).",
        "comentario": "teste e2e",
    },
)
nova = r.json().get("versao", ultima + 1) if r.status_code in (200, 201) else ultima
passo(
    "edição cria versão N+1",
    r.status_code in (200, 201) and nova == ultima + 1,
    f"HTTP {r.status_code}, versão {nova}",
)

# 9. RN10: quem editou não aprova
r = C.post(f"{B}/revisao/{protocolo}/decisao", headers=eq, json={"decisao": "aprovar", "versao": nova})
passo(
    "RN10: editor não aprova a própria edição",
    r.status_code in (403, 409, 422),
    f"HTTP {r.status_code}, {r.text[:140]}",
)

# 10. Outra pessoa aprova
r = C.post(f"{B}/revisao/{protocolo}/decisao", headers=apr, json={"decisao": "aprovar", "versao": nova})
passo("aprovação por outra pessoa", r.status_code == 200, f"HTTP {r.status_code}, {r.text[:140]}")

# 11. Solicitante vê a resposta e a linha do tempo
det = C.get(f"{B}/solicitacoes/{protocolo}", headers=cid).json()
linha = [e.get("situacao") or e.get("evento") for e in det.get("linha_do_tempo", [])]
passo(
    "solicitante vê a resposta aprovada",
    det.get("situacao") in ("aprovada", "respondida") and bool(det.get("resposta")),
    f"{det.get('situacao')}, linha do tempo: {linha}, resposta: {curto(det.get('resposta'), 200)}",
)

# 12. Dashboard
r = C.get(f"{B}/dashboard/resumo", headers=eq)
passo(
    "dashboard responde", r.status_code == 200, curto(r.json(), 200) if r.status_code == 200 else r.text[:140]
)

# 13. Relatório gerencial: gerar, aprovar (outra pessoa), exportar
hoje = date.today()
r = C.post(f"{B}/relatorios", headers=eq, json={"inicio": str(hoje - timedelta(days=30)), "fim": str(hoje)})
rel = r.json() if r.status_code in (200, 201, 202) else {}
rid = rel.get("id") or rel.get("relatorio_id")
passo("relatório gerencial gerado", bool(rid), f"HTTP {r.status_code}, situação {rel.get('situacao')}")
if rid:
    vers = C.get(f"{B}/relatorios/{rid}/versoes", headers=eq).json()
    lst = vers if isinstance(vers, list) else vers.get("itens", vers.get("versoes", []))
    v = max((x.get("versao", 1) for x in lst), default=1)
    r = C.post(f"{B}/relatorios/{rid}/decisao", headers=apr, json={"decisao": "aprovar", "versao": v})
    passo("relatório aprovado pelo gestor", r.status_code == 200, f"HTTP {r.status_code}, {r.text[:140]}")
    for fmt, esperado in (("md", 200), ("pdf", 422)):  # pdf fora do MVP (docs/05)
        r = C.get(f"{B}/relatorios/{rid}/exportacao", headers=eq, params={"formato": fmt})
        passo(
            f"exportação {fmt} -> HTTP {esperado}",
            r.status_code == esperado,
            f"HTTP {r.status_code}, {r.headers.get('content-type')}, {len(r.content)} bytes",
        )
        if fmt == "md" and r.status_code == 200:
            print("   início do relatório:", repr(r.text[:250]))

print(f"\nProtocolo: {protocolo} | duração total: {time.time() - t0:.0f}s | falhas: {len(falhas)} {falhas}")
sys.exit(1 if falhas else 0)
