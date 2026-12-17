# Perguntas para o professor

> Pontos em aberto que dependem da confirmação do professor. Cada item traz a **pergunta**, o **que fizemos por enquanto** e **o que muda conforme a resposta**.
> Depois da conversa, registre a resposta e a data em cada item e abra as issues de ajuste que forem necessárias.

| # | Assunto | Situação |
|---|---|---|
| 1 | Quem pode pedir correção e complementação na revisão | ⏳ aguardando resposta (conversa prevista para 14/12/2026) |
| 2 | Ferramentas e bibliotecas de engenharia fora da tabela de stack | ✅ respondido em 2026-12-12 |
| 3 | Hospedagem dividida (Vercel + Streamlit Cloud + Neon) | ➖ não é mais necessária: entrega local (ADR-009, 15/12/2026) |
| 4 | Data de entrega e marcos intermediários | ✅ respondido em 2026-12-12 |

---

## 1. Revisão da minuta: quem pode pedir correção e quem pode pedir complementação?

**Pergunta:**
> "Na revisão da resposta ao cidadão, quem pode pedir **complementação** ao cidadão e quem pode **pedir correção** da minuta? Pela nossa matriz de perfis, atendente e revisor editam a minuta e pedem complementação, e só revisor e gestor aprovam ou reprovam. Pedir correção não aparece na matriz. Podemos tratar 'pedir correção' como uma decisão de revisão (revisor e gestor), igual a aprovar e reprovar?"

**Por que perguntar:** a lista de ações da fila (RF20) traz "aprovar / reprovar / pedir correção / pedir complementação", mas a matriz de perfis (`docs/01-requisitos-e-regras.md` §5) só define quem pode "editar minuta / pedir complementação" (atendente e revisor) e "aprovar ou reprovar" (revisor e gestor). "Pedir correção" fica sem dono.

**O que fizemos por enquanto (opção "misto"):**

| Ação | Quem pode | Permissão no contrato | Base |
|---|---|---|---|
| Editar minuta | atendente, revisor | `minuta:editar` | §5 |
| Pedir complementação ao cidadão | atendente, revisor | `minuta:editar` | §5 |
| Pedir correção da minuta | revisor, gestor | `minuta:aprovar` | tratada como decisão de revisão, junto com aprovar e reprovar |
| Aprovar / reprovar | revisor, gestor | `minuta:aprovar` | §5 |

Continua valendo a segregação de funções: quem editou a minuta por último não pode aprová-la.

**O que muda conforme a resposta:**
- **Professor concorda:** nada muda; marcar o item como resolvido.
- **"Atendente também pode pedir correção":** mudar a permissão da operação `POST /v1/revisao/{protocolo}/decisao` para separar "corrigir" em uma operação própria com `minuta:editar` (mudança compatível no contrato, versão 1.x).
- **"Só revisor e gestor podem pedir complementação":** mudar a permissão de `POST /v1/revisao/{protocolo}/complementacao` para `minuta:aprovar` e atualizar a matriz do §5.

Onde está no código: `contracts/openapi.yaml` (campos `x-permissao` das operações de revisão) e, a partir da F1, o seed de papéis e permissões.

**Resposta do professor:** _(preencher)_ · **Data:** _(preencher)_

---

## 2. Ferramentas e bibliotecas de engenharia fora da tabela de stack

**Pergunta:**
> "Além da stack das aulas, podemos usar ferramentas que só ajudam no desenvolvimento e não fazem parte do produto entregue? São: ruff (padronização do código), pre-commit, GitHub Actions (testes automáticos a cada PR), Claude Code, jsonschema e, se o senhor permitir, openapi-spec-validator. E também bibliotecas auxiliares no produto: PyJWT (login), httpx (chamadas HTTP), python-dotenv (configuração), openpyxl (ler planilhas) e pytest-cov (cobertura de testes)."

**Por que perguntar:** a regra do projeto é usar só a stack vista no curso. Essas ferramentas e bibliotecas não estão na tabela de `docs/01-requisitos-e-regras.md` §3. As ferramentas de engenharia já estão em uso; as bibliotecas auxiliares estão previstas no `pyproject.toml`.

**Sobre o openapi-spec-validator (ADR-005):** antes da resposta, o contrato da API (`contracts/openapi.yaml`) era conferido por um teste que lia o arquivo como texto e procurava os itens obrigatórios. Isso pega esquecimentos (uma rota sem permissão, um estado faltando), mas não garante que o arquivo segue a especificação OpenAPI. O `openapi-spec-validator` faz essa validação completa no CI. Ele é usado só no CI e nos testes, nunca em produção. Decisão em `docs/adr/ADR-005-validacao-openapi.md` (aceito após a resposta abaixo).

**O que fizemos antes da resposta:** usamos as ferramentas de engenharia; o openapi-spec-validator não estava instalado.

**O que muda conforme a resposta:**
- **Pode usar tudo:** aprovar o ADR-005 e adicionar o validador ao grupo `dev`; registrar no ADR-001.
- **Ferramentas sim, validador não:** ADR-005 fica "rejeitado"; seguimos com o teste por texto.
- **Bibliotecas auxiliares não:** abrir issue para trocar cada uma por equivalente da stack (ex.: JWT com a biblioteca padrão) e avaliar o impacto no prazo.
- **Ferramentas de engenharia não:** desligar o CI e o pre-commit (e registrar no ADR-001).

**Resposta do professor:** "pode usar todas ou quais forem necessárias". · **Data:** 2026-12-12

**O que foi feito (issue #8):** ADR-005 passou a **aceito**; `openapi-spec-validator` (e `pyyaml`, importado pelos testes) entrou no grupo `dev` do `pyproject.toml`; `scripts/validar_contratos.py` e `tests/unit/test_contrato_openapi.py` validam o contrato contra a especificação OpenAPI 3.1, e as regras do projeto passaram a ser verificadas sobre o YAML carregado (sem regex); a liberação das ferramentas e bibliotecas auxiliares está registrada no ADR-001.

---

## 3. Hospedagem dividida em três serviços gratuitos

**Pergunta:**
> "Podemos hospedar o projeto dividido em três serviços gratuitos: a API na Vercel, a interface web no Streamlit Community Cloud e o banco no Neon? O Streamlit não roda na Vercel, por isso a divisão."

**O que fizemos por enquanto:** a decisão está no `docs/adr/ADR-002-hospedagem.md`, com os limites de cada serviço conferidos na documentação oficial (acesso em 2026-12-12). Plano B: Render, com API e web em Docker.

**O que muda conforme a resposta:**
- **Aceito:** seguir com a issue #10 (deploy inicial).
- **Prefere um serviço só, ou o Render:** adaptar o ADR-002 e a issue #10 antes de qualquer deploy.

**Resposta do professor:** não foi preciso perguntar. O PDF pede um produto "reproduzível" e um "README com instalação e execução", não hospedagem. A equipe decidiu entregar com execução local (ADR-009, 15/12/2026) e fechou a #10.

---

## 4. Data de entrega

**Pergunta:**
> "Qual é a data de entrega final do projeto? Há entregas parciais ou apresentações intermediárias?"

**Por que perguntar:** os milestones do GitHub (F0 a F4) estão sem data. Com a data final, distribuímos as fases e priorizamos o que é obrigatório pelo PDF.

**O que muda conforme a resposta:** definir as datas dos milestones e, se o prazo for curto, cortar itens **[EQUIPE]** de prioridade S/C (nunca os **[PDF]**).

**Resposta do professor:** entrega final em **17/12/2026, até 23:59**. · **Data:** 2026-12-12

**O que muda:** os milestones (F0 a F4) serão datados pelo planejamento do squad (gerente de projeto do Squad Núcleo), a partir do prazo final de 17/12/2026; com o prazo curto, vale a regra de cortar primeiro os itens **[EQUIPE]** de prioridade S/C, nunca os **[PDF]**.

---

## Decisões já tomadas pelo Squad Núcleo (não precisam do professor)

| Decisão | Escolha | Data |
|---|---|---|
| Fuso dos filtros de data (dashboard, SLA, relatórios) | `America/Cuiaba`; o banco guarda em UTC | 2026-12-12 |
| Método do job diário | GET (Cron da Vercel) e POST (disparo manual), ambos com `CRON_SECRET`; diagrama do §14 corrigido na #8 | 2026-12-12 |
