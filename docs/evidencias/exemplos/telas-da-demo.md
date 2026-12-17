# Telas da demonstração (16/12/2026)

Prints da web local (`streamlit run web/Inicio.py` com a API e o Postgres locais), tirados em 16/12/2026 com as contas fictícias de `scripts/preparar_demo.py`. Todos os dados são fictícios. Nas telas da equipe, o solicitante aparece mascarado (`C***`).

Atende ao item "Exemplos de dashboard, minutas, decisões e respostas" do PDF §11 (ver `docs/checklist-entrega.md`).

## Dashboard (equipe.demo)

| Print | O que mostra |
|---|---|
| [`05-dashboard.png`](05-dashboard.png) | Filtros (período, serviço, situação), cartões de indicadores e os primeiros gráficos (G1 por dia, G2 por serviço e o início do G3 por situação e semana). Cada gráfico traz um resumo em texto, a tabela de dados e como é calculado. |
| [`05-dashboard-tabelas.png`](05-dashboard-tabelas.png) | Aba **Tabelas**: T1 Pendências abertas, com o responsável em pseudônimo e a exportação em CSV. |
| [`06-fila-sla.png`](06-fila-sla.png) | Fila de atendimento ordenada pelo prazo de revisão, com selo de SLA ("Prazo vencido", "Vence em até 2 dias", "No prazo"), filtros e solicitante mascarado. |

## Revisão e decisão (RF/RN da aprovação humana)

Fluxo completo da **SEPLAG-2026-001357** (licença para qualificação profissional, pedido por áudio):

| Print | Conta | O que mostra |
|---|---|---|
| [`08-mesa-revisao.png`](08-mesa-revisao.png) | equipe.demo | Mesa de revisão: pedido, dados extraídos do áudio com a origem de cada campo, verificações das regras, anexo e a minuta gerada pela IA (versão 1). |
| [`08b-mesa-fontes.png`](08b-mesa-fontes.png) | equipe.demo | Aba **Fontes**: as citações da minuta, com link e data de acesso. |
| [`09b-rn10-bloqueia.png`](09b-rn10-bloqueia.png) | equipe.demo | Depois de editar a minuta (versão 2, "Edição humana"), o **Aprovar fica bloqueado** para quem editou: "Você editou a última versão. Peça a outro revisor ou ao gestor para aprovar." (RN10, imposta pela camada de domínio). |
| [`09-decisao-aprovar.png`](09-decisao-aprovar.png) | aprovacao.demo | Outra pessoa da equipe aprova a versão 2 e confirma em "Aprovar e publicar". |
| [`10-cidadao-resposta.png`](10-cidadao-resposta.png) | cidadao.demo | O solicitante vê a resposta publicada com as fontes, o aviso de que a resposta foi aprovada por uma pessoa da equipe (versão 2) e a linha do tempo (recebida → em análise → respondida). |

## Como refazer

1. `python scripts/preparar_demo.py` (contas e números do painel).
2. Suba a API e a web (ver o README, seção "Rodar o protótipo completo") e entre com as contas acima.
3. Para a RN10, a mesma minuta tem de ser editada por uma conta e aprovada por outra.
