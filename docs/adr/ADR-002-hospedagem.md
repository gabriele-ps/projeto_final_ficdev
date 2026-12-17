# ADR-002 — Hospedagem gratuita: Vercel (API) + Streamlit Community Cloud (web) + Neon (Postgres)

**Status:** **substituído pelo ADR-009** em 15/12/2026 (a entrega roda localmente, sem hospedagem). Antes: aceito (hospedagem dividida pendente de confirmação com o professor); limites **conferidos em 12/12/2026, exceto** as cotas mensais da Vercel Hobby e os limites do Neon contratado pela Vercel Marketplace (ver "não conferido" na tabela) · **Decisão:** liderança técnica (Squad Núcleo)

## Contexto
A equipe quer a Vercel (gratuita, integrada ao GitHub). A Vercel executa funções serverless; o Streamlit precisa de servidor contínuo com WebSocket e **não roda na Vercel**.

## Decisão
- **API FastAPI na Vercel** (runtime Python, entrada `api/index.py`, preview por branch, Cron diário).
- **Web Streamlit no Streamlit Community Cloud** (gratuito, deploy automático do GitHub, `secrets` próprios).
- **Postgres no Neon** pela integração da Vercel Marketplace (suporta pgvector e pgcrypto).

## Restrições que viram regra de código
Corpo da requisição ≤ 4,5 MB (upload ≤ 4 MB) · sem disco persistente (arquivos em `bytea`) · duração máxima por função (etapas idempotentes e retomáveis) · pacote ≤ 250 MB (nada de torch) · Cron do plano Hobby com frequência diária. Os números conferidos estão na tabela abaixo.

## Limites conferidos (documentação oficial, acesso em 12/12/2026)

| Provedor | Limite | Valor conferido | Fonte | Conferido |
|---|---|---|---|---|
| Vercel (Hobby) | Corpo da requisição de função | **4,5 MB** (padrão). 20 MiB só em beta e exige memória de 4 GB, disponível só no Pro/Enterprise. Acima do limite → `413 FUNCTION_PAYLOAD_TOO_LARGE` | https://vercel.com/docs/functions/limitations (seção *Request body size*) | sim |
| Vercel (Hobby) | Corpo da resposta | **4,5 MB**, exceto respostas em streaming (acima → 500 `FUNCTION_RESPONSE_PAYLOAD_TOO_LARGE`) | https://vercel.com/docs/functions/limitations (seção *Response body size*) | sim |
| Vercel (Hobby) | Duração máxima por invocação (Fluid compute) | **300 s** (padrão e máximo; inclui o tempo de streaming da resposta). Estouro → 504 `FUNCTION_INVOCATION_TIMEOUT` | https://vercel.com/docs/functions/limitations (seção *Max duration*) | sim |
| Vercel (Hobby) | Memória / CPU por função | **2 GB / 1 vCPU** (padrão e máximo) | https://vercel.com/docs/functions/limitations (seção *Memory size limits*) | sim |
| Vercel | Tamanho do pacote da função (descompactado) | **250 MB** em geral; **500 MB para Python**; "large functions" até 5 GB em beta | https://vercel.com/docs/functions/limitations (seção *Bundle size limits*) e https://vercel.com/docs/functions/runtimes/python | sim |
| Vercel | Versões de Python | **3.12 (padrão)**, 3.13, 3.14; ASGI (FastAPI) suportado; streaming suportado | https://vercel.com/docs/functions/runtimes/python | sim |
| Vercel (Hobby) | Cron: frequência | **1 vez por dia** (expressão mais frequente falha no deploy); até 100 cron jobs por projeto | https://vercel.com/docs/cron-jobs/usage-and-pricing | sim |
| Vercel (Hobby) | Cron: precisão | **por hora (±59 min)**: `0 11 * * *` pode rodar entre 11:00 e 11:59 | https://vercel.com/docs/cron-jobs/usage-and-pricing e https://vercel.com/docs/cron-jobs/manage-cron-jobs | sim |
| Vercel | Cron: chamada e segurança | Chamado com **GET** no caminho configurado; `CRON_SECRET` chega em `Authorization: Bearer <CRON_SECRET>`; **sem retentativa** em falha; entrega "best effort", pode faltar ou **duplicar** execução; roda só na produção | https://vercel.com/docs/cron-jobs/manage-cron-jobs | sim (o método GET aparece nos exemplos oficiais) |
| Vercel (Hobby) | Cotas mensais (invocações, CPU ativa, transferência) | — | https://vercel.com/docs/limits (a página não trouxe esses números na leitura) | **não conferido** |
| Neon (Free) | Armazenamento | **1 GB por projeto** (20 GB somados entre projetos Free) | https://neon.com/docs/introduction/plans | sim |
| Neon (Free) | Compute | **100 CU-hora por projeto por mês** (≈ 400 h a 0,25 CU); autoscaling até **2 CU (8 GB RAM)** | https://neon.com/docs/introduction/plans | sim |
| Neon (Free) | Suspensão | Compute suspende após **5 min** sem atividade (não dá para desligar no Free) | https://neon.com/docs/introduction/plans | sim |
| Neon (Free) | Projetos / branches | 100 projetos; 10 branches por projeto | https://neon.com/docs/introduction/plans | sim |
| Neon | Extensões | `vector` 0.8.7, `pgcrypto` 1.3, `unaccent` 1.1, `pg_trgm` 1.6 disponíveis | https://neon.com/docs/extensions/pg-extensions | sim |
| Neon via Vercel Marketplace | Se os limites são os mesmos do Free direto | — | — | **não conferido** |
| Streamlit Community Cloud | CPU / memória / disco por app | CPU 0,078 a 2 núcleos; memória 690 MB a **2,7 GB**; disco até 50 GB. A própria página diz que os valores são aproximados ("as of February 2024") e podem mudar sem aviso | https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app | sim (com a ressalva da própria fonte) |
| Streamlit Community Cloud | Hibernação | App sem tráfego por **12 h** entra em hibernação; qualquer visitante com acesso a acorda | https://docs.streamlit.io/deploy/streamlit-community-cloud/manage-your-app | sim |

## Efeitos no código e no contrato (já refletidos em `contracts/openapi.yaml`)
- Upload limitado a **4 MB** (4 194 304 bytes) por arquivo → `413` no contrato; arquivos maiores ficam fora do escopo do protótipo.
- O chat usa **streaming SSE**, que não sofre o limite de 4,5 MB da resposta; exportações (PDF/MD do relatório) devem ficar bem abaixo de 4,5 MB.
- Toda etapa do Workflow e o job diário cabem em **300 s** por invocação; o que passar disso é dividido em etapas idempotentes com checkpoint.
- `/internal/jobs/diario` aceita **GET** (Vercel Cron) e **POST** (disparo manual), sempre com `Authorization: Bearer <CRON_SECRET>` (decisão do Squad Núcleo, 12/12/2026). Como não há retentativa e pode haver duplicidade, cada tarefa reconcilia tudo que ficou pendente desde a última execução bem-sucedida.
- Cron `0 11 * * *` (a Vercel agenda em UTC) = **07:00 em Cuiabá** (`America/Cuiaba`, UTC−4, fuso do projeto; 08:00 em Brasília). No Hobby a execução pode ocorrer até 59 min depois. Prazos, D-2 e decurso são calculados em `America/Cuiaba`.
- Neon suspende após 5 min ociosos: a primeira requisição depois disso tem *cold start* do banco; o `/health` informa `banco` separado de `status`.

## Plano B
Render (citado na Aula 17 de Python): API e web como serviços Docker gratuitos. Eles hibernam por inatividade, o que é aceitável para demonstração.

## Consequências
Dois domínios (CORS configurado), três painéis de deploy e segredos em três lugares (documentar em `docs/infra.md`).

## Pontos para a decisora (registrados na revisão de 12/12/2026)
1. **Armazenamento do Neon (1 GB) é o limite mais apertado.** Originais em `bytea` (bronze) + texto por página + `vector(1536)` dos chunks + auditoria disputam 1 GB. Sugestão (sem mudar a decisão): o Squad Dados estimar o tamanho do acervo e definir política de retenção dos originais antes da F2.
2. **Pacote Python:** a Vercel aceita 500 MB para Python; mantemos a regra interna de **250 MB** como margem (mais restritiva, não conflita). O Squad Núcleo pode relaxar se precisar.
3. **Vercel Cron Jobs** aparece na documentação como recurso *legacy*, a ser migrado para "Schedules". Funciona hoje; acompanhar se a migração muda o método, o cabeçalho ou o limite diário do Hobby.
4. ~~`docs/02-arquitetura-e-fluxogramas.md` §14 fala em `POST /internal/jobs/diario`; a Vercel chama com **GET**.~~ Resolvido na #8: GET (Cron) e POST (manual), ambos com `CRON_SECRET`; diagrama do §14 corrigido.
