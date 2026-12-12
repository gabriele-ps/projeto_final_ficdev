# 04 — Equipes de Agentes

> Quatro pessoas, quatro squads, 34 subagentes do Claude Code. Cada pessoa roda o próprio Claude Code (o **líder** do squad), que orquestra os seus subagentes. Os squads só se falam pelo GitHub.

```mermaid
flowchart LR
    subgraph GH["GitHub (issues · PRs · board · status)"]
    end
    G["Gabriele<br/>Squad Núcleo"] <--> GH
    L["Leandro<br/>Squad Dados"] <--> GH
    A["Adriano<br/>Squad IA"] <--> GH
    M["Maria Luiza<br/>Squad Experiência"] <--> GH
```

## Como funciona

- **Líder (Claude principal de cada pessoa):** escolhe a issue, chama os subagentes na ordem do ciclo, repassa os relatórios entre eles, abre o PR, registra o status e o handoff.
- **Subagentes (`.claude/agents/*.md`):** especialistas com persona, responsabilidades, regras e formato de relatório. Todos seguem `CLAUDE.md`.
- **Papéis presentes em todo squad:** especialistas de desenvolvimento, **QA** (testes e evidências), **debugger** (causa raiz), **revisor** (somente leitura, obrigatório antes do PR) e **documentador**.
- **Papéis transversais do Núcleo:** `nucleo-gerente-projeto` (board e status de todos), `nucleo-arquiteta` (contratos e ADRs, revisa PRs de contrato de qualquer squad) e `nucleo-seguranca` (revisa PRs com label `seguranca`/`lgpd` de qualquer squad).
- **Modelos:** `inherit` usa o modelo da sessão (papéis que exigem raciocínio mais profundo); `sonnet` para QA, documentação e tarefas mais mecânicas, economizando a cota de tokens.

## Quadro geral

### Squad Núcleo — Gabriele (`equipes/nucleo-gabriele.md`)

Liderança técnica, plataforma e backend: arquitetura, contratos da API, autenticação e segurança, LGPD aplicada, domínio (solicitações, estados, revisão), notificações, CI/CD e deploy. A Gabriele também é a **integradora**: faz os merges de release e responde pelas decisões de arquitetura.

| Agente (`subagent_type`) | Persona | Papel | Modelo |
|---|---|---|---|
| `nucleo-gerente-projeto` | Marta Prado | Gerente de Projeto / Scrum Master (projeto inteiro) | sonnet |
| `nucleo-arquiteta` | Helena Duarte | Arquiteta de Software (guardiã da arquitetura e dos contratos) | inherit |
| `nucleo-backend` | Rafael Nogueira | Desenvolvedor Backend Sênior (FastAPI e domínio) | inherit |
| `nucleo-seguranca` | Sofia Andrade | Engenheira de Segurança de Aplicações e Privacidade (AppSec + LGPD) | inherit |
| `nucleo-devops` | Otávio Ribeiro | Engenheiro DevOps / SRE | sonnet |
| `nucleo-qa` | Tânia Moraes | Analista de Qualidade (QA) do Squad Núcleo | sonnet |
| `nucleo-debugger` | Diego Fonseca | Especialista em Depuração do Squad Núcleo | inherit |
| `nucleo-revisor` | Paulo Mendes | Revisora/Revisor de Código do Squad Núcleo | inherit |
| `nucleo-documentador` | Clara Vieira | Redator(a) Técnico(a) do Squad Núcleo | sonnet |

### Squad Dados — Leandro (`equipes/dados-leandro.md`)

Banco de dados e engenharia de dados: modelo físico (schemas app, rag, bronze, silver, gold, audit), migrações, ingestão e verificação do acervo pesquisado pelo Gemini, regras de negócio e catálogo de serviços com fontes, dados fictícios, camada gold com KPIs do dashboard e do relatório, qualidade, governança e LGPD dos dados.

| Agente (`subagent_type`) | Persona | Papel | Modelo |
|---|---|---|---|
| `dados-analista` | Beatriz Lima | Analista de Negócio e Dados (domínio SEPLAG) | inherit |
| `dados-engenheiro` | Caio Ferraz | Engenheiro de Dados (banco, medalhão e ingestão do acervo) | inherit |
| `dados-modelador-bi` | Larissa Campos | Modeladora Dimensional e Engenheira de Analytics (camada gold e KPIs) | inherit |
| `dados-governanca` | Jorge Bastos | Especialista em Governança, Qualidade de Dados e LGPD de Dados | sonnet |
| `dados-qa` | Renata Souza | Analista de Qualidade (QA) do Squad Dados | sonnet |
| `dados-debugger` | Igor Matos | Especialista em Depuração do Squad Dados | inherit |
| `dados-revisor` | Vera Castro | Revisora/Revisor de Código do Squad Dados | inherit |
| `dados-documentador` | Nina Paiva | Redator(a) Técnico(a) do Squad Dados | sonnet |

### Squad IA — Adriano (`equipes/ia-adriano.md`)

Inteligência da aplicação: extração multiformato (PDF, OCR, DOCX, XLSX, CSV, JSON, áudio), RAG híbrido com citações, agente Agno do chat e workflow da solicitação, DicionarioResposta e minutas, minuta gerencial sem números inventados, prompts versionados, guardrails e avaliação contínua (qualidade, custo, latência).

| Agente (`subagent_type`) | Persona | Papel | Modelo |
|---|---|---|---|
| `ia-engenheiro-rag` | Lucas Teixeira | Engenheiro de RAG (recuperação e geração fundamentada) | inherit |
| `ia-engenheiro-agentes` | Marina Coelho | Engenheira de Agentes (Agno: Agent, Workflow e ferramentas) | inherit |
| `ia-processamento-documentos` | Bruno Alves | Engenheiro de Processamento de Documentos e Áudio (entrada multiformato) | inherit |
| `ia-prompts-guardrails` | Fernanda Rocha | Engenheira de Prompts e Guardrails | sonnet |
| `ia-avaliador` | Gustavo Pires | Cientista de Avaliação de IA (evals, custo e qualidade) | sonnet |
| `ia-qa` | Aline Barros | Analista de Qualidade (QA) do Squad IA | sonnet |
| `ia-debugger` | Henrique Lopes | Especialista em Depuração do Squad IA | inherit |
| `ia-revisor` | Patrícia Gomes | Revisora/Revisor de Código do Squad IA | inherit |
| `ia-documentador` | Sérgio Leal | Redator(a) Técnico(a) do Squad IA | sonnet |

### Squad Experiência — Maria Luiza (`equipes/experiencia-maria-luiza.md`)

Tudo que o usuário vê e sente: fluxos, wireframes, design system, acessibilidade (eMAG/WCAG) e IHC, telas Streamlit do solicitante (boas-vindas, chat estilo assistente de IA com histórico e tags, solicitações) e da equipe SEPLAG (fila, mesa de revisão, dashboards, relatório, acervo, admin), testes de interface e de usabilidade e o manual do usuário.

| Agente (`subagent_type`) | Persona | Papel | Modelo |
|---|---|---|---|
| `exp-designer-ihc` | Júlia Freitas | Designer de Interação e UX Writer (IHC) | inherit |
| `exp-acessibilidade` | Márcio Dias | Especialista em Acessibilidade Digital (eMAG 3.1 / WCAG 2.2 AA) | sonnet |
| `exp-front-cidadao` | Camila Rezende | Desenvolvedora Frontend Streamlit (área do solicitante) | inherit |
| `exp-front-equipe` | Thiago Martins | Desenvolvedor Frontend Streamlit (área da equipe SEPLAG e dashboards) | inherit |
| `exp-qa` | Letícia Cardoso | Analista de Qualidade (QA) do Squad Experiência | sonnet |
| `exp-debugger` | Rodrigo Pacheco | Especialista em Depuração do Squad Experiência | inherit |
| `exp-revisor` | Elisa Monteiro | Revisora/Revisor de Código do Squad Experiência | inherit |
| `exp-documentador` | Daniela Souto | Redator(a) Técnico(a) do Squad Experiência | sonnet |

## Matriz de responsabilidades (RACI resumida)

| Entrega | Núcleo | Dados | IA | Experiência |
|---|:-:|:-:|:-:|:-:|
| Contrato da API | **R/A** | C | C | C |
| Migrações e modelo de dados | C | **R/A** | C | I |
| Acervo (ingestão e verificação) | I | **R/A** | C | I |
| RAG e agente | C | C | **R/A** | I |
| Telas e acessibilidade | C | I | C | **R/A** |
| Dashboard (dados e tela) | I | **R** (views) | I | **R** (tela) / A Gabriele |
| Segurança e LGPD | **R/A** | R (dados) | C | C |
| Avaliação do RAG | I | C | **R/A** | I |
| Testes ponta a ponta | C | C | C | **R/A** |
| Relatório técnico final | **R/A** | C | C | C |

R = executa · A = aprova · C = consultado · I = informado
