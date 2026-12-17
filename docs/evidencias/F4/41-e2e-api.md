# Evidência: teste de ponta a ponta pela API (#41)

**Data:** 16/12/2026, à noite (horário de Cuiabá). **Código:** `develop` em `77c7d66`, API 1.0.0.
**Ambiente:** Postgres local (`infra/docker-compose.yml`), acervo ingerido (`ingerir_acervo.py`) e
autorizado (`preparar_demo.py --autorizar-acervo`), API com `--env-file .env`, LLM de verdade.
**Script:** [`scripts/e2e_api.py`](../../../scripts/e2e_api.py), com as três contas fictícias da demonstração.

## Resultado: 20 de 20 passos ✅ (31 s)

| # | Passo | Regra | Resultado |
|---|---|---|---|
| 1 | Login de `cidadao.demo`, `equipe.demo` e `aprovacao.demo` (contas da demo, já ativas; o 2FA não é exercitado) | RF14 | ✅ HTTP 200 (3×) |
| 2 | Chat: "Peguei um atestado de 10 dias. Preciso passar pela perícia médica?" | RF05, RF06, regra 4 | ✅ 2 citações; a 1ª é `SEP07-DOC-009` ("Solicitar Licença para Tratamento da Própria Saúde"), com URL; 7 s |
| 3 | Chat: "Qual o horário de atendimento do Disque-Servidor?" | RF06, regra 4 | ✅ "Não encontrei essa informação no acervo…" e oferta de abrir solicitação |
| 4 | Abre a solicitação SEP07 (matrícula e tipo de licença fictícios) | RF01 | ✅ HTTP 201, `SEPLAG-2026-001364` |
| 5 | A IA processa e para em `aguardando_revisao` | RF11 | ✅ em 10 s |
| 6 | O solicitante vê só a situação pública | RF19, RN11, ADR-006 | ✅ ele vê `em_processamento` |
| 7 | O solicitante tenta abrir a fila de revisão | RBAC | ✅ HTTP 403 |
| 8 | A equipe vê o protocolo na fila | RF20 | ✅ |
| 9 | Mesa de revisão: dicionário com minuta e fontes | RF10 | ✅ minuta de 480 caracteres e 5 fontes; ela diz o que o material **não** esclarece |
| 10 | `equipe.demo` edita a minuta | RF20 | ✅ HTTP 201, versão 2 |
| 11 | `equipe.demo` tenta aprovar a própria edição | RN10 | ✅ HTTP 403 "Segregação de funções" |
| 12 | `aprovacao.demo` aprova a versão 2 | RF10, RN08, regra 5 | ✅ HTTP 200, `respondida`, `publicada: true` |
| 13 | O solicitante vê a resposta | RF10, RF19, RN08 | ✅ `respondida`; linha do tempo `recebida → em_processamento → respondida`; resposta com protocolo, categoria, minuta e fontes |
| 14 | Dashboard (resumo) | RF07 | ✅ HTTP 200 |
| 15 | Relatório gerencial gerado (últimos 30 dias) | RF08 | ✅ HTTP 201, `aguardando_revisao` |
| 16 | `aprovacao.demo` aprova o relatório | RF09, regra 5 | ✅ `aprovado` |
| 17 | Exportação em `md` | RF28 | ✅ 2.395 bytes: "No período de 16/11/2026 a 16/12/2026, foram recebidas 164 solicitações… aprovação de minutas de 89,0%… SLA de 86,3%" |
| 18 | Exportação em `pdf` | corte do MVP (`docs/05`) | ✅ HTTP 422, como esperado |

A tabela junta os três logins numa linha só, por isso tem 18 linhas para os 20 passos. O script verifica
os códigos HTTP e as situações. Alguns detalhes foram lidos na saída da execução, mas não são verificados
por ele: a quantidade de fontes, o texto da minuta, `publicada: true`, a linha do tempo e os números do
relatório.

## Como repetir

```bash
docker compose --env-file .env -f infra/docker-compose.yml up -d db
python scripts/migrate.py
python scripts/ingerir_acervo.py
python scripts/preparar_demo.py --autorizar-acervo
uvicorn seplag_ia.api.main:app --port 8001 --env-file .env   # em outro terminal
API_URL=http://localhost:8001 python scripts/e2e_api.py      # pede a senha das contas de demo
```

O script sai com código 0 se tudo passar. Cada execução cria uma conversa, uma solicitação e um
relatório fictícios.

## O que as rodadas anteriores ensinaram (todas foram ajustes do script, não do sistema)

- `POST /v1/solicitacoes` e `POST /v1/relatorios` exigem o cabeçalho `Idempotency-Key` (contrato).
- O solicitante nunca vê `aguardando_revisao` (RN11). Para saber se a IA terminou, é preciso
  consultar pela conta da equipe (`GET /v1/revisao/{protocolo}`).
- O texto da minuta fica em `dicionario.minuta_resposta`; `versoes` traz só o resumo de cada versão.
- A exportação exige `?formato=md`.

## Achados que continuam valendo (teste pelo navegador, comentário na #41)

- A pergunta 3 do `docs/ia/roteiro-demo.md` (SEP10) responde "não encontrei", porque o documento
  ficou sem autorização na validação do acervo. O sistema agiu certo; o roteiro precisa trocar a pergunta.
- A web mostra `**negrito**` com os asteriscos, porque escapa o Markdown do modelo de propósito.
