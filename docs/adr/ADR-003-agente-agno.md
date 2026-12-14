# ADR-003 — Agno para o agente (Agent no chat, Workflow na solicitação)

**Status:** aceito; parâmetros finais após o spike da F0 (Squad IA) · **Decisor:** Gabriele · **Revisado:** 12/12/2026 na issue #8 (sem mudança de decisão)

## Contexto
O PDF exige um agente coordenador com ferramentas documentadas e testáveis, auditoria e limites (RF11, RF12), e que o LLM nunca aprove nem libere resposta sozinho. A API roda em funções serverless da Vercel com no máximo 300 s por invocação no plano Hobby (ADR-002).

## Decisão
- **Chat:** `agno.Agent` com `gpt-5.6-luna`, ferramentas `buscar_acervo`, `consultar_servico`, `consultar_andamento`; teto de 8 chamadas de ferramenta; chamadas paralelas desligadas (lição do Desafio 01: o único erro observado ocorreu com elas ligadas); memória = histórico com janela + resumo, isolada por conversa.
- **Solicitação:** Agno Workflow com etapas determinísticas e checkpoint no banco; o LLM atua só em classificação, extração e redação.
- **Controle:** estados, permissões, cálculos e liberação ficam em `dominio/`; o agente não tem ferramentas de decisão.
- **Sessões:** `PostgresDb` do Agno no mesmo Postgres (schema `agno`).

## Alternativas
LangChain (Agentes Aulas 02–03) e CrewAI (Aulas 04–05): equipes multiagente não são necessárias para um fluxo com etapas conhecidas e aumentariam custo e latência.

## Consequências
- **Limites de execução** (RF12, arquitetura §9): máximo de 8 chamadas de ferramenta por execução, timeout de 30 s no chat, 2 novas tentativas com backoff, idempotência por chave. Cada etapa do Workflow precisa caber com folga em uma invocação de 300 s; a retomada é feita pelo job diário ou pelo `POST /v1/revisao/{protocolo}/reprocessamento`.
- **Fronteira com a API** (`contracts/openapi.yaml`): o serviço de chat do Squad IA é consumido por `POST /v1/conversas/{conversa_id}/mensagens`, que devolve eventos SSE `inicio`, `delta`, `citacoes`, `fim` (ou `erro`). Os campos `teve_evidencia` e `oferta_solicitacao` vêm do agente; as citações passam pelo filtro de saída (citação ∈ trechos recuperados). A interface Python das ferramentas e do serviço fica em `docs/ia/ferramentas.md` (Squad IA, ainda não publicado).
- **Menor privilégio:** nenhuma ferramenta aprova, reprova, publica, muda papel ou lê dados de outro usuário. Essas ações só existem em endpoints humanos com `x-permissao` (`minuta:aprovar`, `relatorio:aprovar`, `admin:gerenciar`). `encaminhar_revisao` e `verificar_requisitos` chamam serviços de `dominio/`, que validam a transição.
- **Auditoria:** cada execução grava `audit.execucao_agente`, `audit.chamada_ferramenta` e `audit.chamada_llm` (modelo, versão do prompt, tokens, custo, latência).

## Resultado do spike (#17, 14/12/2026, Agno 3.3.3)
- **Workflow com checkpoint funciona:** etapas como funções (`Step(executor=...)`) recebem `run_context.session_state`, persistido no `db` do Workflow por `session_id` (`processar-<solicitacao_id>`). Uma nova execução com o mesmo `session_id` lê o estado e pula o que já foi feito (testado com `InMemoryDb` em `tests/unit/test_ia_workflow_processar.py`). Implementação: `src/seplag_ia/ia/workflow/` (#57).
- **Cuidado 1:** o Agno **engole** a exceção de uma etapa e devolve `RunStatus.completed` ("Step skipped due to error"). Recomendação: etapas que nunca levantam, gravam `erro` no estado e deixam o Workflow decidir a transição (`erro_processamento`) pelo domínio. Use `max_retries=0` no `Step`: a retentativa com backoff é nossa, contada e auditada (RF12).
- **Cuidado 2:** `update_session_state` mescla chaves. Para "apagar" uma chave, grave `None`.
- **Cuidado 3 (dependência):** `agno.db.postgres.PostgresDb` não importa sem `greenlet` (extra `sqlalchemy[asyncio]`), que não está no `pyproject`. Até a decisão (issue `tipo:adr`), o Workflow recebe qualquer `BaseDb`. Em produção, o `PostgresDb(db_url=..., db_schema="agno")` entra quando a dependência for aprovada. Nos testes e na demo local, `InMemoryDb` (sem retomada entre processos).
- **Chat:** o serviço da #54 usa um motor determinístico (`MotorRag`) atrás da interface `MotorAgente`. Recomendação para o MVP: **mantê-lo**, porque o `agno.Agent` não passa pelo `ClienteLLM` (mascaramento, custo e auditoria do #103) e exigiria um adaptador. O teto de 8 chamadas de ferramenta e o timeout de 30 s continuam valendo para o `Agent` quando ele entrar.
- **Custo medido:** a medição com a chave real fica com o Adriano (a chave não é lida pelo Claude). Cada chamada já gera `RegistroExecucao` com tokens e custo, e a auditoria do Workflow soma o custo por execução.
