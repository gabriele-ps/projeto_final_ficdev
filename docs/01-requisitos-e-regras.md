# 01 — Documento de Requisitos, Regras e Especificação

**Projeto:** Assistente Inteligente SEPLAG-MT — Plataforma de atendimento e processamento de solicitações
**Curso:** FIC Dev — Programador de Sistemas com IA (Projeto Final, 60 h, equipe de 4)
**Versão do documento:** 1.0 — 12/12/2026 — mantido pelo Squad Núcleo
**Base normativa:** `1 - projeto_final.pdf` (requisitos gerais RF01–RF12) e `SEPLAG_situacao_problema.pdf` (catálogo SEP01–SEP10). Os PDFs não são versionados; como obtê-los está em `docs/referencias/README.md`.

> **Escopo entregue (v1.0.5):** este documento é a especificação completa. Tudo o que é **[PDF]** foi entregue; parte do que é **[EQUIPE]** ficou fora do MVP (2FA e recuperação de senha, envio de e-mail, TTS, job diário, cifragem com pgcrypto, RLS, rate limiting, telas de LGPD e de administração, deploy). A lista, com o efeito de cada corte, está no `docs/05-plano-mvp-e-continuidade.md` §4 e no `docs/relatorio-tecnico.md` §4.1.

> Regra de leitura: requisitos marcados **[PDF]** são obrigatórios do professor e não podem ser cortados. Os marcados **[EQUIPE]** são decisões nossas para deixar o produto profissional. Prioridade MoSCoW: **M** = must, **S** = should, **C** = could.

---

## 1. Ficha do contexto de aplicação (exigida no PDF §3)

| Elemento | Definição |
|---|---|
| **Secretaria / órgão** | Secretaria de Estado de Planejamento e Gestão de Mato Grosso (SEPLAG-MT). Setores simulados: atendimento ao servidor e gestão de pessoas. |
| **Situação-problema** | Cidadãos e servidores procuram informação sobre concursos, posse, remuneração, holerite, rendimentos, progressão, licenças, consignação, cadastro e andamento de requerimentos. Ela está espalhada em leis, decretos, portarias, manuais e portais. O atendimento humano repete respostas, não rastreia as fontes e demora a dar retorno. A aplicação centraliza a orientação fundamentada (RAG com citação), registra solicitações formais com protocolo, prepara minutas de resposta para revisão humana e gera indicadores gerenciais. |
| **Serviços atendidos** | SEP01–SEP10 (tabela §2). **Limite de competência:** a aplicação **orienta** e **registra pedidos de informação/orientação**. Ela **não** emite holerite, comprovante, margem consignável, não altera cadastro funcional, não concede licença nem progressão. Para isso, indica o canal oficial citado na fonte. Assuntos previdenciários de aposentados e pensionistas cuja competência seja do MTPrev são **encaminhados** com a fonte que indica o órgão competente. |
| **Dados e documentos** | Entradas: texto, áudio, PDF (textual e digitalizado), DOCX, JSON, XLSX, CSV (RF02). Acervo: somente documentos oficiais com metadados completos (§9), levantados pelo prompt do Gemini (`docs/prompts/gemini-pesquisa-fontes.md`). Dados pessoais 100% fictícios. |
| **Regras de negócio** | §7 deste documento, configuráveis em `config/dominio/`. |
| **Responsável humano** | Perfis `revisor` (respostas individuais) e `gestor` (relatórios gerenciais). Ver §5. |
| **Indicadores específicos** | §8.3 (cobertura do acervo, taxa de resolução sem escalonamento, perguntas sem evidência, cumprimento de prazo etc.). |
| **Resposta esperada** | Chat: resposta em linguagem simples, com citações clicáveis (título, trecho, link e data de acesso da fonte) ou "não encontrei" com a oferta de abrir solicitação. Solicitação formal: resposta aprovada por uma pessoa da equipe e publicada ao solicitante na área "Minhas solicitações", só com os campos públicos. Relatório gerencial: documento aprovado e exportável em Markdown para o gestor. Na entrega, o protótipo não envia e-mail nem lê a resposta em voz alta (TTS): os dois ficaram fora do MVP (`docs/05` §4). |

## 2. Catálogo de serviços (tags de assunto do chat)

| Código | Serviço | Tag no chat | Tipo de atendimento |
|---|---|---|---|
| SEP01 | Concursos públicos | `Concursos` | Orientação (RAG) + solicitação de informação |
| SEP02 | Posse em cargo público | `Posse` | Orientação + checklist de documentos |
| SEP03 | Remuneração | `Remuneração` | Orientação + consulta a tabelas remuneratórias do acervo |
| SEP04 | Holerite | `Holerite` | Orientação de canal (não emite holerite) |
| SEP05 | Rendimentos | `Rendimentos` | Orientação de canal |
| SEP06 | Progressão funcional | `Progressão` | Orientação + solicitação formal de análise |
| SEP07 | Licenças | `Licenças` | Orientação + solicitação formal (com anexos) |
| SEP08 | Consignação | `Consignação` | Orientação de canal |
| SEP09 | Atualização cadastral | `Cadastro` | Solicitação formal (com anexos) |
| SEP10 | Andamento de requerimentos | `Andamento` | Ferramenta que consulta os protocolos **do próprio usuário** |
| GERAL | Sobre a SEPLAG, canais, LGPD | `Geral` | Orientação |

A lista final de serviços com solicitação formal depende do que o acervo sustentar: **sem fonte, sem serviço**. Fica em `config/dominio/servicos.json`, mantido pelo Squad Dados (analista) e validado pelo Squad Núcleo.

## 3. Stack tecnológica (limitada ao conteúdo do curso)

| Camada | Tecnologia escolhida | Módulo/aula do curso | Alternativa do curso descartada (motivo) |
|---|---|---|---|
| Linguagem | Python 3.12 + venv | Python p/ IA, Aula 01 | — |
| Backend/API | **FastAPI** + Pydantic v2 + Uvicorn | Python Aulas 12 e 17 | — |
| Frontend | **Streamlit** (multipage `st.navigation`, `st.chat_input` com áudio e arquivos, tema próprio) | Python 17; IA Gen 13–15; Agentes 06 | HTML/JS puro (não visto no curso) |
| Agente | **Agno** (Workflow `ProcessarSolicitacao`, tools Python, saída estruturada). Na entrega, o histórico do chat fica nas tabelas próprias (`app.conversa`, `app.mensagem`), não no `PostgresDb` do Agno, e os guardrails são do próprio projeto (`ia/guardrails/`) | Agentes 06, 07 e Desafio 01 | LangChain/CrewAI (mais pesados no serverless); LangFlow/n8n (exigem servidor próprio, sem hospedagem grátis) |
| LLM | OpenAI: `gpt-5.6-luna` (padrão), `gpt-5.6-terra` (minuta gerencial e casos difíceis) | IA Gen Aula 04 | Groq/Gemini via API compatível (fallback opcional) |
| Embeddings | `text-embedding-3-small` (1536 dim) | IA Gen 11 | modelos locais (pesados demais para serverless) |
| Áudio | `gpt-4o-mini-transcribe` (STT); `gpt-4o-mini-tts` (TTS) ficou fora do MVP (`docs/05` §4) | IA Gen 05 | `whisper-1` (fallback) |
| OCR/Visão | Visão do `gpt-5.6-luna` para PDF digitalizado e imagens; `pymupdf` para PDF textual | IA Gen 06 e 13 | Tesseract (binário indisponível no serverless; fallback local) |
| Moderação | Guardrails do projeto (`ia/guardrails/`: injeção de prompt, fora do escopo, dados de terceiros), antes de chamar o modelo. O `omni-moderation-latest` previsto no desenho não foi usado na entrega | IA Gen 10 | — |
| Banco | **PostgreSQL 16** + `pgvector` + `pgcrypto` + `unaccent` + `pg_trgm` | Dados 03 e 04; IA Gen 11 | ChromaDB/FAISS (um banco só resolve OLTP, vetores e analítico) |
| Acesso ao banco | SQLAlchemy 2 + psycopg 3 | Python 11; Dados 16 | — |
| Prompts versionados | Arquivos `.md` com cabeçalho YAML lido por `pyyaml` (`yaml.safe_load`; ADR-010) | IA Gen (engenharia de prompt) | Parser próprio restrito (substituído pelo ADR-010) |
| ETL/ELT | Python (pandas) + SQL no próprio Postgres, arquitetura medalhão | Dados 16–18 | Apache Hop (ver ADR-004: mesma lógica em código versionado e testável, roda no serverless) |
| BI | Dashboard em Streamlit (gráficos nativos/Altair) lendo views `gold` | Dados 09–11 e 15 | Superset (opcional em perfil Docker `bi` para o SQL Lab; não há hospedagem grátis) |
| Governança | Dicionário de dados gerado de `COMMENT ON`, glossário, linhagem e regras de qualidade em SQL | Dados 22–25 | OpenMetadata (pesado; documentado como evolução) |
| E-mail | `smtplib` (stdlib) com Gmail SMTP e senha de app | Agentes 14–15 (Gmail/SMTP) | n8n (sem hospedagem grátis) |
| Agendamento | Endpoint protegido `/internal/jobs/*` disparado por POST manual (sem Vercel Cron, ADR-009) | Agentes 15 (rotinas) | — |
| Contêineres | Docker + Docker Compose (dev local idêntico para Linux/WSL) | Dados 11 e 22; Agentes 08 e 13 | — |
| Testes | `pytest`, `fastapi.testclient`, `streamlit.testing.v1.AppTest` | Python 07 e 17; Agentes Desafio 01 | — |
| Versionamento | Git + GitHub (Conventional Commits, branches, tags SemVer) | Python 17 | — |
| Execução | **Local**: Postgres + pgvector no Docker Compose, API em `:8000` e web em `:8501` (ADR-009). Não há hospedagem na entrega | PDF: "configuração reproduzível" | Vercel + Neon + Streamlit Cloud (ADR-002, substituído) |

**Ferramentas de engenharia (não fazem parte do produto):** `ruff`, `pre-commit`, GitHub Actions (CI), `gh` CLI e assistentes de programação com IA (Claude Code). O professor liberou o uso (`docs/perguntas-professor.md`), e a decisão fica registrada em `docs/adr/ADR-001-stack.md`.

> **Desde 15/12/2026 (ADR-009) a entrega não é hospedada.** Os dois parágrafos abaixo explicam a origem de restrições que continuam no código.

**Por que não tudo na Vercel:** a Vercel executa funções serverless e o Streamlit precisa de um servidor contínuo com WebSocket. Por isso a API (FastAPI) fica na Vercel e a interface fica no Streamlit Community Cloud, ambos gratuitos e com deploy automático a cada push no GitHub.

**Restrições da Vercel que moldam o código:**
- Corpo de requisição de no máximo **4,5 MB**, então o upload é limitado a **4 MB por arquivo**.
- Sem disco persistente: os arquivos originais ficam no Postgres (`bytea`, camada bronze).
- Duração máxima por função: o processamento é dividido em **etapas idempotentes** (máquina de estados), retomáveis pelo job de cron.
- Pacote de até 250 MB: nada de `torch` ou `sentence-transformers` na API.
- O Cron do plano Hobby roda **1 vez por dia**: as notificações de prazo são diárias. O Squad Núcleo confirma os limites atuais da Vercel e do Neon na Fase 0 e atualiza o ADR-002.

## 4. Requisitos funcionais

### 4.1 Requisitos do professor (rastreabilidade obrigatória)

| ID | Requisito | Como atendemos | Squad dono | Prio |
|---|---|---|---|---|
| **RF01 [PDF]** | Recepção de solicitações | Página "Nova solicitação" e atalho no chat ("abrir solicitação formal"). O protocolo único `SEPLAG-AAAA-NNNNNN` é gerado por sequência no banco. Registra data, categoria, situação e solicitante. Permite complementar e consultar andamento, sempre com controle de acesso. | Núcleo (API) + Experiência (UI) | M |
| **RF02 [PDF]** | Entrada multiformato | Texto, áudio (gravar ou enviar), PDF textual e digitalizado, DOCX, JSON, XLSX, CSV. Validação de extensão, *magic bytes*, tamanho (≤4 MB) e integridade. O original fica preservado em `bronze.arquivo`. Erros de leitura são registrados sem derrubar o serviço. | IA (extração) + Dados (bronze) | M |
| **RF03 [PDF]** | Extração, transformação, validação | Extrator por formato com referência de origem (arquivo, página, linha, célula, trecho). Classificação SEP01–SEP10. Normalização, detecção de duplicidade, inconsistência e ausência. Saída validada por JSON Schema. **Nunca inventar dado ausente**: o campo vira pendência. | IA + Dados | M |
| **RF04 [PDF]** | Persistência | Postgres com schemas separados: `app` (operacional), `rag` (acervo de conhecimento), `bronze`/`silver`/`gold` (medalhão), `audit`. Isolamento por usuário (filtro obrigatório + RLS na Fase 3). Recuperação após reinício pelos estados persistidos. | Dados + Núcleo | M |
| **RF05 [PDF]** | RAG | Ingestão do acervo autorizado, chunking por estrutura (artigos de lei, seções), embeddings e índice HNSW + full-text em português. Busca híbrida com fusão RRF e filtro por serviço, vigência e autorização. Resposta só com trechos recuperados e citação obrigatória. Atualização sem duplicação (chave: hash do conteúdo + versão do chunker + modelo de embedding). Fontes excluídas ou não autorizadas nunca são recuperadas. Sem evidência ou com conflito: "não encontrei" + encaminhamento à revisão. | IA (RAG) + Dados (ingestão) | M |
| **RF06 [PDF]** | Chatbot | Chat estilo assistente de IA com várias conversas, histórico na barra lateral, tags de assunto, áudio de entrada, TTS de saída e citações. Identifica-se como assistente virtual. Consulta andamento **só dos protocolos do usuário**. Nunca comunica decisão não aprovada. | IA (agente) + Experiência (UI) | M |
| **RF07 [PDF]** | Dashboard | **5 tabelas + 5 gráficos** (especificados no §8), com filtros de período, categoria e situação. Valores calculados por SQL (views `gold`), com denominadores explícitos e tratamento documentado de duplicidade e nulos. | Dados (gold) + Experiência (UI) | M |
| **RF08 [PDF]** | Minuta do relatório gerencial | O LLM recebe **apenas os números já calculados** (JSON das views) e redige a síntese, as tendências, as pendências e as limitações. Registra período, filtros, versão dos dados e indicadores usados. Validador pós-geração: todo número do texto precisa existir no JSON de entrada; se não existir, a minuta é bloqueada. Geração sob demanda. | IA + Dados | M |
| **RF09 [PDF]** | Revisão humana do relatório | Fila de trabalho do gestor: vê dados, gráficos e fontes, edita, aprova, reprova ou pede correção. Registra revisor, data, justificativa e versão (diff). Reprovação impede publicação e permite regerar. | Núcleo (fluxo) + Experiência (UI) | M |
| **RF10 [PDF]** | Dicionário de resposta e entrega | Para cada solicitação, um `DicionarioResposta` (Pydantic → JSON Schema versionado em `contracts/schemas/dicionario_resposta.v1.json`). Mostrado ao revisor; **só a versão aprovada** é publicada ao solicitante (campos públicos apenas). Qualquer edição após aprovação gera nova versão e exige nova aprovação. | Núcleo + IA | M |
| **RF11 [PDF]** | Agente coordenador | Agno Workflow (pipeline da solicitação) + Agno Agent (chat), com ferramentas que têm contrato, documentação e teste independente. Quadro PEAS em `docs/ia/agente-peas.md`. Estado, permissões, cálculos e liberação ficam no código de domínio. | IA | M |
| **RF12 [PDF]** | Auditoria e falhas | `audit.execucao_agente`, `audit.chamada_ferramenta`, `audit.chamada_llm` (modelo, versão do prompt, tokens, custo, latência), `audit.evento` (cadeia de hash). Limites (o que cada teto conta está em `docs/ia/workflow.md` e `docs/ia/agente-chat.md`): **no chat**, até 8 chamadas de ferramenta decididas pelo modelo por mensagem (o `MotorRag` atual faz no máximo 1 busca e 1 redação; o andamento consulta até 3 protocolos) e prazo de 30 s; **no Workflow**, `max_chamadas = 20` chamadas externas por execução, contando **cada tentativa** de extração de anexo, a busca de fontes e a geração do dicionário (uma solicitação com 10 anexos já usa 12, sem nova tentativa; os 20 dão folga para as retentativas sem cortar solicitações com vários anexos), e prazo de 240 s. Estourou no Workflow → execução `interrompida`, a solicitação fica em `em_processamento` e a próxima execução retoma dos checkpoints. Em toda chamada ao LLM: timeout por tentativa, 2 novas tentativas com backoff (com jitter e respeitando `Retry-After`; cota esgotada não é retentada). Idempotência por chave para não duplicar solicitações nem respostas. | IA + Núcleo | M |

### 4.2 Requisitos da equipe

| ID | Requisito | Detalhe | Squad | Prio |
|---|---|---|---|---|
| RF13 | Cadastro de cidadão | Nome, CPF (dígitos verificadores + unicidade), e-mail, senha forte, aceite do termo de uso e da política de privacidade (versão registrada). Conta só ativa após confirmar o e-mail com código. | Núcleo + Experiência | M |
| RF14 | Login com 2FA por e-mail | CPF ou e-mail + senha, seguido de código de 6 dígitos por e-mail (validade de 10 min, 5 tentativas, reenvio após 60 s). Bloqueio progressivo após falhas. | Núcleo | M |
| RF15 | Recuperação de senha | Código por e-mail e nova senha forte. Invalida todas as sessões. | Núcleo | S |
| RF16 | Conversas múltiplas | Criar, renomear (título automático pelo LLM a partir da 1ª mensagem), fixar, arquivar e excluir conversas. Contexto isolado por conversa. Memória: janela deslizante + resumo (IA Gen 15). | IA + Experiência | M |
| RF17 | Tags de assunto | Chips/pílulas no topo do chat (no lugar do seletor de modelo). Filtram a recuperação RAG pelo serviço e orientam o agente. Sem tag, o classificador infere. | Experiência + IA | M |
| RF18 | Voz | Entrada por áudio (`st.audio_input`/`chat_input` com áudio) transcrita. Botão "Ouvir resposta" (TTS). | IA + Experiência | M |
| RF19 | Acompanhamento de solicitações (solicitante) | "Minhas solicitações": lista com protocolo, serviço, situação, prazo e linha do tempo. Complementar quando pedido. Ver a resposta aprovada. **Nunca vê minuta não aprovada.** | Experiência + Núcleo | M |
| RF20 | Fila de minutas (equipe SEPLAG) | Fila com SLA (cores e ordenação por prazo), atribuição, editor de minuta com painel de fontes e dicionário, diff entre versões, ações aprovar/reprovar/pedir correção/pedir complementação ao cidadão. | Experiência + Núcleo | M |
| RF21 | Notificações por e-mail | Eventos: código 2FA; solicitação recebida; complementação pedida (com prazo); prazo de complementação em D-2; resposta aprovada; minuta perto do SLA (D-2) e vencida para o revisor (cópia ao gestor); relatório pronto para revisão. Preferências por usuário. Log em `app.notificacao`. | Núcleo | M |
| RF22 | Notificações na aplicação | Sino na barra lateral com não lidas. | Experiência | S |
| RF23 | Administração | Convite de usuários da equipe SEPLAG (não há autocadastro de servidor interno), atribuição de papéis, ativar/desativar contas, gerenciar serviços/tags e prazos, ver auditoria. | Núcleo + Experiência | M |
| RF24 | Curadoria do acervo | O curador vê documentos, versões, vigência e chunks; autoriza ou desautoriza a fonte; dispara a reindexação. Mostra as "perguntas sem evidência" para guiar novas buscas de fontes. | Dados + IA + Experiência | M |
| RF25 | Direitos do titular (LGPD) | "Meus dados": exportar (JSON), corrigir, pedir exclusão/anonimização, revogar consentimentos, ver histórico de acesso. | Núcleo + Dados | M |
| RF26 | Feedback | 👍/👎 com motivo em cada resposta do chat. Alimenta o indicador de qualidade. | Experiência + Dados | S |
| RF27 | Acessibilidade | Seletor de tamanho de fonte, alto contraste, linguagem simples, TTS, navegação por teclado, textos alternativos. Ver §6.3. | Experiência | M |
| RF28 | Exportação | Relatório gerencial aprovado em Markdown/PDF e resposta individual aprovada em PDF. | Núcleo | C |
| RF29 | Página de boas-vindas | Saudação, o que o assistente faz e não faz, cartões de serviços (SEP01–10), aviso "protótipo acadêmico" e links de privacidade. As perguntas de exemplo ficam no assistente (S08, #66), como no protótipo aprovado (#133). | Experiência | M |

## 5. Perfis de usuário e permissões (RBAC)

Duas famílias de usuário:
- **Solicitante** (público externo): cidadão, candidato, servidor estadual como interessado, aposentado, pensionista, estudante, responsável legal.
- **Equipe SEPLAG** (usuários internos convidados pelo administrador).

Um servidor estadual que pergunta do próprio holerite é **solicitante**.

| Permissão \ Perfil | solicitante | atendente | revisor | gestor | curador_acervo | auditor | admin |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| Usar chat / abrir e acompanhar as **próprias** solicitações | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Ver fila de solicitações (dados mascarados) | | ✅ | ✅ | ✅ | | ✅ (leitura) | ✅ |
| Ver conteúdo da solicitação em claro (dados extraídos e anexos originais; CPF, e-mail e telefone seguem mascarados) | | ✅ | ✅ | ✅ | | | |
| Editar minuta individual / pedir complementação | | ✅ | ✅ | | | | |
| **Aprovar ou reprovar resposta individual** | | | ✅ | ✅ | | | |
| Ver dashboard operacional | | | | ✅ | | ✅ | ✅ |
| Gerar minuta de relatório gerencial | | | | ✅ | | | |
| **Aprovar relatório gerencial** | | | | ✅ | | | |
| Gerenciar acervo / autorizar fontes / reindexar | | | | | ✅ | | ✅ |
| Ver auditoria completa e logs | | | | | | ✅ | ✅ |
| Gerenciar usuários, papéis e configurações | | | | | | | ✅ |
| Ver CPF completo de solicitante | | | ✅ (com registro de acesso) | | | | |

Regras:
- **Segregação de funções:** quem editou a minuta por último não pode aprová-la. O sistema exige outro revisor ou o gestor.
- **Ver conteúdo em claro** corresponde à permissão `solicitacao:ver_conteudo` do contrato (`contracts/openapi.yaml`). Mesmo com ela, CPF, e-mail e telefone em `dados_extraidos` vêm mascarados; o CPF completo só com a permissão "Ver CPF completo". Anexos originais podem conter dados pessoais em claro (risco aceito, mitigado pela auditoria de cada download).
- **"Pedir correção"** (citado no RF20) não aparece na matriz: o contrato o trata como decisão de revisão (revisor e gestor, junto com aprovar e reprovar), **pendente de confirmação com o professor** (`docs/perguntas-professor.md`, item 1).
- Um usuário pode ter vários papéis. As permissões ficam em `app.papel_permissao`, não no código. A checagem é feita na API por dependência `exige("minuta:aprovar")`.
- **Dashboard só na gestão (#132):** o PDF põe o dashboard (RF07) na etapa "Gestão", e o protótipo aprovado não o mostra ao analista. Por isso atendente e revisor não têm `dashboard:ver`; o auditor mantém a leitura para fins de auditoria.
- Toda visualização de CPF completo gera evento em `audit.evento` (LGPD: princípio da responsabilização).

## 6. Requisitos não funcionais

### 6.1 Segurança [PDF §10 + EQUIPE]

| ID | Requisito |
|---|---|
| RNF-SEG-01 | **Senha forte:** ≥ 8 caracteres, com letra maiúscula, número e caractere especial (regra simplificada na #259; o PDF pede só proteção de credenciais). Medidor de força na UI. |
| RNF-SEG-02 | **Hash de senha** com `hashlib.scrypt` (stdlib; n=2¹⁴, r=8, p=1, salt de 16 bytes) e comparação em tempo constante (`hmac.compare_digest`). |
| RNF-SEG-03 | **2FA por e-mail** obrigatório em todo login. Código gerado com `secrets`, armazenado como HMAC, uso único. |
| RNF-SEG-04 | **Sessão:** JWT de acesso (15 min, HS256) + refresh token opaco (7 dias, rotação a cada uso, guardado como hash, revogável). Logout revoga. O token fica só em `st.session_state` (nunca na URL). |
| RNF-SEG-05 | **Criptografia em repouso:** CPF, e-mail, telefone e nome completo com `pgcrypto` (`pgp_sym_encrypt`, chave só em variável de ambiente). Busca por `*_hmac` (HMAC-SHA256 com *pepper*). TLS em trânsito (Vercel, Neon e Streamlit Cloud já forçam HTTPS). |
| RNF-SEG-06 | **Rate limiting** (tabela no Postgres, porque o serverless não guarda memória): login 5/min, OTP 5/código, chat 20/min, upload 10/h por usuário. |
| RNF-SEG-07 | **Validação de entrada** com Pydantic em toda borda; uploads com lista permitida de tipos, *magic bytes* e tamanho; nomes de arquivo sanitizados; nenhum arquivo é executado. |
| RNF-SEG-08 | **Prompt injection:** conteúdo de documentos e usuários vai delimitado (`<documento_nao_confiavel>`). Detector (regras + classificador barato) marca alerta para o revisor. O agente não tem ferramenta que aprove, publique ou leia dados de outro usuário (menor privilégio). |
| RNF-SEG-09 | **Isolamento:** toda consulta de solicitante filtra por `usuario_id` vindo do token (nunca do corpo). RLS no Postgres como defesa em profundidade (Fase 3). |
| RNF-SEG-10 | CORS restrito ao domínio do Streamlit, cabeçalhos de segurança, endpoints internos com `CRON_SECRET`. |
| RNF-SEG-11 | **Segredos** só em variáveis de ambiente (`.env` local ignorado pelo Git). Verificador de segredos no pre-commit e no CI. |
| RNF-SEG-12 | Auditoria *append-only* com cadeia de hash (`hash = sha256(hash_anterior ‖ payload)`). `UPDATE` e `DELETE` revogados na tabela. |

### 6.2 LGPD (Lei 13.709/2018)

| ID | Requisito |
|---|---|
| RNF-LGPD-01 | **Dados fictícios** em todo ambiente (PDF §6 e §10). O gerador cria CPFs válidos marcados como fictícios. |
| RNF-LGPD-02 | **Finalidade e minimização:** coletar só o necessário por serviço (definido em `config/dominio/servicos.json`). |
| RNF-LGPD-03 | **Minimização no LLM:** CPF, e-mail, telefone, matrícula e nomes de terceiros são mascarados antes de qualquer chamada externa (`core.privacidade.mascarar`), com reidentificação local só quando necessária. |
| RNF-LGPD-04 | Termo de uso e política de privacidade versionados, com aceite registrado (`app.consentimento`). |
| RNF-LGPD-05 | Direitos do titular (RF25): acesso, correção, portabilidade (JSON), eliminação/anonimização, revogação. |
| RNF-LGPD-06 | **Retenção:** conversas 180 dias, OTP e logs técnicos 90 dias, auditoria 5 anos (configurável). Job diário anonimiza o que venceu. |
| RNF-LGPD-07 | Inventário de dados pessoais + RIPD simplificado em `docs/lgpd/`. Encarregado fictício na política. |
| RNF-LGPD-08 | Camada `gold` só com dados pseudonimizados (HMAC) ou agregados. Nenhum dado pessoal direto no dashboard. |

### 6.3 Usabilidade, IHC e acessibilidade

| ID | Requisito |
|---|---|
| RNF-UX-01 | Conformidade com **eMAG 3.1** (Modelo de Acessibilidade em Governo Eletrônico) e **WCAG 2.2 nível AA** no que o Streamlit permite: contraste ≥ 4,5:1, foco visível, rótulos em todos os campos, ordem de tabulação lógica, sem informação transmitida só por cor (status com ícone + texto). |
| RNF-UX-02 | **Linguagem simples** (padrão de Linguagem Simples): frases curtas, sem juridiquês na resposta ao cidadão (o artigo vai na citação). Nível de leitura validado pelo revisor de UX. |
| RNF-UX-03 | **Heurísticas de Nielsen** como checklist de revisão de toda tela (status visível, prevenção de erro, reconhecimento em vez de memorização, etc.). |
| RNF-UX-04 | Interface "bonita, simples e intuitiva": no máximo 3 cliques para qualquer ação principal, um design system (cores, tipografia, espaçamento) em `web/estilo/`, estados vazios explicativos, mensagens de erro acionáveis. |
| RNF-UX-05 | Responsiva (desktop e celular). |
| RNF-UX-06 | Teste de usabilidade com 5 participantes por perfil (cidadão, revisor) e questionário **SUS**. Meta: SUS ≥ 75. Evidências em `docs/evidencias/usabilidade/`. |
| RNF-UX-07 | Tempo até o primeiro token do chat ≤ 3 s (com *streaming*). Resposta completa p95 ≤ 12 s. |

### 6.4 Qualidade, operação e custo

| ID | Requisito |
|---|---|
| RNF-QUA-01 | Configuração reproduzível: `docker compose up` sobe tudo localmente; `scripts/gerar_dados_ficticios.py` e `scripts/preparar_demo.py` populam dados fictícios; README com passo a passo para Linux e Windows (WSL2). |
| RNF-QUA-02 | Cobertura de testes ≥ 80% em `dominio`, `core` e `ia` (exceto prompts). CI verde é obrigatório para merge. |
| RNF-QUA-03 | **Avaliação do RAG** com conjunto-gabarito (≥ 60 perguntas, ≥ 5 por serviço, incluindo perguntas sem resposta). Metas: hit@5 ≥ 0,85, fidelidade (juiz LLM) ≥ 0,90, recusa correta quando não há fonte ≥ 0,90. |
| RNF-QUA-04 | Custo de LLM medido por interação e por solicitação (`audit.chamada_llm`). Meta: ≤ US$ 0,005 por pergunta de chat e ≤ US$ 0,03 por solicitação processada. |
| RNF-QUA-05 | Logs estruturados com `correlation_id` do front até o banco. |
| RNF-QUA-06 | Disponibilidade: degradação graciosa. Se o LLM cair, o chat avisa e oferece abrir solicitação; se o e-mail cair, a fila de reenvio guarda as mensagens. |

## 7. Regras de negócio (configuráveis em `config/dominio/`)

| ID | Regra |
|---|---|
| RN01 | Protocolo `SEPLAG-AAAA-NNNNNN`, sequencial por ano, gerado no banco (sem colisão). |
| RN02 | Toda solicitação formal precisa de: serviço (SEP), descrição ≥ 20 caracteres e os campos e anexos obrigatórios do serviço. Se faltar algo, o Workflow registra a pendência no dicionário e leva a solicitação para `aguardando_revisao`. É o revisor que, na mesa, pede a complementação com as pendências sugeridas. Assim, ela vai ao cidadão como pedido humano, com a lista do que falta (decisão da #126). A solicitação vai para `aguardando_complementacao` com prazo de **N dias** (padrão 10, configurável **somente com fonte** que o justifique; senão é marcado "prazo interno da simulação"). |
| RN03 | Prazo de complementação vencido → `cancelada_por_decurso` com aviso por e-mail (o cidadão pode reabrir citando o protocolo). |
| RN04 | **SLA da minuta individual:** revisão em até 5 dias úteis (configurável; prazos legais citados com fonte, ex. Lei de Acesso à Informação, Lei 12.527/2011, art. 11: 20 dias, prorrogáveis por mais 10). Alertas em D-2 e no vencimento. |
| RN05 | **Duplicidade:** mesmo solicitante + mesmo serviço + similaridade de texto ≥ 0,85 em 30 dias → alerta ao atendente (não bloqueia). Arquivos iguais (mesmo SHA-256) não são reprocessados. |
| RN06 | **Sem evidência no acervo** (score abaixo do limiar ou conflito entre fontes) → resultado proposto `encaminhar_humano` e a pendência "fundamentação insuficiente". Nunca resposta conclusiva. |
| RN07 | Documento revogado só aparece com o aviso "norma revogada — contexto histórico" e nunca fundamenta procedimento atual (PDF §6). |
| RN08 | Resposta ao solicitante só sai de `aprovada` para `respondida`, e só pela ação do sistema após a aprovação humana registrada. Aprovar e publicar acontecem na mesma transação, então a resposta publicada (`respondida`) é imutável: editar a minuta depois disso é recusado (409). Uma correção posterior vira uma nova solicitação, que passa por nova revisão e nova aprovação. A transição `aprovada → aguardando_revisao` (edição cria nova versão) fica na tabela só por defesa, para uma solicitação que tenha ficado em `aprovada` sem publicar. |
| RN09 | Aprovação do relatório gerencial **não** aprova solicitações individuais (PDF RF09). |
| RN10 | Segregação de funções (§5). |
| RN11 | SEP10 (andamento): o chat só informa a situação e a linha do tempo públicas dos protocolos **do próprio usuário autenticado**. |
| RN12 | Perguntas fora do escopo da SEPLAG → recusa educada + canais oficiais de outros órgãos (quando houver fonte). |
| RN13 | Ao ser perguntado, o assistente sempre se identifica como "assistente virtual" e nunca se passa por servidor humano. |

**RN02 e RN03 no contrato (1.3.0, #84):** O prazo de cada pendência é **calculado pelo domínio** (data do pedido + prazo de complementação do serviço) e vai ao solicitante com a fonte ou com a marca "prazo interno da simulação"; o atendente não digita prazo. Cada prazo do serviço (complementação e SLA de revisão) pode ter fonte própria. A reabertura cria um protocolo novo com `protocolo_origem`. Decisão: `docs/adr/ADR-007-prazo-da-pendencia.md`.

## 8. Dashboard (RF07) e relatório (RF08)

Filtros globais: **período** (data inicial e final), **categoria/serviço** e **situação**. Todas as métricas vêm de views em `gold`, com definição documentada em `docs/dados/metricas.md` (fórmula, numerador, denominador, tratamento de nulos e duplicidades).

### 8.1 Cinco gráficos (mínimo)

| # | Gráfico | Tipo | Métrica |
|---|---|---|---|
| G1 | Solicitações recebidas por dia | Linha | contagem distinta de protocolo por `data_recebimento` |
| G2 | Distribuição por serviço | Barras horizontais | contagem e % sobre o total do filtro |
| G3 | Distribuição por situação | Barras empilhadas por semana | contagem por situação atual |
| G4 | Tempo de processamento (mediana e p90) por serviço | Barras + marcador | horas entre `recebida` e `respondida` (só concluídas) |
| G5 | Aprovação × reprovação de minutas por semana | Linha dupla | taxa = aprovadas / (aprovadas + reprovadas) |
| G6+ | Perguntas do chat sem evidência por tema (específico do domínio) | Barras | contagem de interações com `teve_evidencia = false` |

### 8.2 Cinco tabelas (mínimo)

| # | Tabela | Colunas principais |
|---|---|---|
| T1 | Pendências abertas | protocolo, serviço, situação, dias em aberto, prazo, responsável |
| T2 | Resumo por serviço | qtd, %, aprovadas, reprovadas, pendentes, tempo mediano |
| T3 | Fila por revisor | revisor (pseudônimo), em análise, vencendo (D-2), vencidas |
| T4 | Perguntas sem resposta/baixa confiança | pergunta (mascarada), tag, frequência, última ocorrência |
| T5 | Qualidade dos dados | regra DQ, registros avaliados, falhas, % conformidade |
| T6+ | Fontes mais citadas | documento, vigência, citações, última atualização |

### 8.3 Indicadores específicos do domínio

- **Taxa de resolução sem escalonamento** = conversas encerradas sem abrir solicitação e com feedback não negativo / total de conversas.
- **Cobertura do acervo** = serviços SEP com ≥ 3 documentos vigentes autorizados / 10.
- **Taxa de complementação** = solicitações que passaram por `aguardando_complementacao` / solicitações recebidas.
- **Cumprimento de SLA** = minutas revisadas dentro do prazo / minutas revisadas.
- **Satisfação** = 👍 / (👍 + 👎).
- **Custo médio por atendimento** (US$), a partir de `audit.chamada_llm`.

### 8.4 Minuta gerencial — regras anti-alucinação

1. Entrada do LLM = JSON com os números das views e os metadados (período, filtros, `versao_dados` = hash do *snapshot*).
2. Prompt proíbe causalidade sem evidência e números fora do JSON.
3. **Validador em código:** extrai os números do texto e confere com o JSON (tolerância de arredondamento). Se divergir, a minuta é regerada uma vez. Se o número inválido persistir, a versão é gravada com o alerta `numero_fora_do_snapshot` e fica **bloqueada**: o gestor a vê com o alerta, mas o domínio não deixa aprová-la (`ALERTAS_QUE_BLOQUEIAM`). Ela só é liberada quando o gestor edita o texto (que passa de novo pelo validador) ou pede uma nova geração. Decisão da #149: o PDF diz que "o modelo de linguagem não deverá inventar números" (RF08).
4. Seções fixas: Resumo, Indicadores, Tendências observáveis, Pendências, Limitações dos dados, Metadados.

## 9. Acervo documental (PDF §6)

Metadados obrigatórios por documento: identificador, título, órgão, tipo, formato, URL, data de publicação, data de acesso, versão, vigência, serviços relacionados e finalidade. Adicionamos hash do arquivo, situação (vigente/revogado/alterado), autorizado (bool, decidido pelo curador) e confiabilidade.

Fluxo: o prompt do Gemini (`docs/prompts/gemini-pesquisa-fontes.md`) gera um JSON por serviço, que vai para `data/acervo/gemini/*.json`. Depois: validação contra `contracts/schemas/acervo_gemini.v1.json` → download e hash → bronze → extração → **verificação de que cada `trecho_literal` informado pelo Gemini existe no texto baixado** (similaridade `pg_trgm` ≥ 0,8). O que não for verificado fica não autorizado até o curador revisar. Depois: chunking, embeddings e publicação no índice.

## 10. Estados da solicitação (PDF §9)

```
recebida → em_processamento → aguardando_revisao → aprovada → respondida
em_processamento → aguardando_complementacao → (complementada) → em_processamento
em_processamento → erro_processamento → (retentativa) → em_processamento
aguardando_revisao → reprovada → em_correcao → em_processamento
aguardando_revisao → em_correcao (pedido de correção) → aguardando_revisao
aguardando_revisao → aguardando_complementacao (equipe pede dados ao solicitante)
aprovada → aguardando_revisao (edição antes da publicação, por defesa; RN08)
aguardando_complementacao → cancelada_por_decurso
recebida|aguardando_complementacao → cancelada (pelo solicitante)
```

Transições permitidas ficam na tabela `app.transicao_permitida`. Uma *trigger* recusa transição inválida e cada mudança grava `app.historico_situacao` (quem, quando, motivo). O diagrama está em `docs/02-arquitetura-e-fluxogramas.md` §6; as operações da API que disparam cada transição estão em `contracts/openapi.yaml`.

Definições (contrato v1, issue #8):
- **`reprovada → em_correcao` é automática.** Ao reprovar, o domínio grava `reprovada` no histórico (com a justificativa obrigatória) e, na mesma transação, passa para `em_correcao`. A solicitação nunca fica parada em `reprovada`; dali segue por edição manual (`em_correcao → aguardando_revisao`) ou regeração com IA (`em_correcao → em_processamento`).
- **`aguardando_revisao → aprovada → respondida` numa única transação.** Aprovar, publicar os campos públicos da versão aprovada e gravar o aviso na outbox (`app.notificacao`) acontecem juntos; se algo falhar, nada é gravado e a solicitação continua em `aguardando_revisao` (RN08). Na entrega, o aviso fica só na outbox: o envio de e-mail (SMTP) ficou fora do MVP.
- **Solicitações paradas** (`recebida`, `em_processamento` e, por defesa, `aprovada`) há mais que o limite configurado seriam retomadas pela tarefa `retomar_processamento` de um job diário, que ficou fora do MVP. Na entrega, a API retoma do último checkpoint, ao ligar, as solicitações em `em_processamento` (#244), e a equipe pede reprocessamento na mesa (`em_correcao` e `erro_processamento`, #256). O Workflow é idempotente.
- **Segregação de funções (RN10)** vale só para aprovar. Contam como edição: criar versão da minuta e pedir regeração com orientação.

### 10.1 Situações do relatório gerencial (RF08, RF09)

```
(geração) → aguardando_revisao
aguardando_revisao → aprovado (gestor aprova; versão congelada, exportação liberada)
aguardando_revisao → reprovado (justificativa) → aguardando_revisao (regeração)
aguardando_revisao → em_correcao (pedido de correção) → aguardando_revisao (edição ou regeração)
aguardando_revisao → aguardando_revisao (edição pelo gestor; nova versão)
```

`aprovado` é final. Aprovar o relatório não aprova solicitações individuais (RN09).

### 10.2 Situação pública da solicitação (visão do solicitante)

O solicitante nunca recebe o estado interno (RF06, RF19, RN11). O **domínio** converte cada estado do §10 na situação pública abaixo antes de qualquer resposta das rotas `solicitacoes_*`, da ferramenta de andamento do chat (SEP10) e dos 409 dessas rotas (`situacao_atual`). A web não faz esse mapeamento. Contrato: enum `SituacaoPublica` em `contracts/openapi.yaml` (1.3.0); decisão em `docs/adr/ADR-006-situacao-publica.md`.

| Estado interno | Situação pública |
|---|---|
| `recebida` | `recebida` |
| `em_processamento` | `em_processamento` |
| `aguardando_revisao` | `em_processamento` |
| `aprovada` | `em_processamento` |
| `reprovada` | `em_processamento` |
| `em_correcao` | `em_processamento` |
| `erro_processamento` | `em_processamento` |
| `aguardando_complementacao` | `aguardando_complementacao` |
| `respondida` | `respondida` |
| `cancelada` | `cancelada` |
| `cancelada_por_decurso` | `cancelada_por_decurso` |

Regras:
- **Linha do tempo:** eventos seguidos com a mesma situação pública viram um só (vale o primeiro horário). Assim, `aguardando_revisao → reprovada → em_correcao → aguardando_revisao` aparece como um único "em análise", e a quantidade de eventos não revela uma reprovação.
- **Textos:** `descricao_publica` vem de uma lista fixa do domínio; nunca da justificativa da revisão, da minuta ou do nome de servidor. A única exceção é a mensagem do pedido de complementação, escrita para o solicitante (`mensagem_complementacao`).
- **`aprovada`** aparece como `em_processamento` porque aprovar e publicar são uma transação só; se a solicitação ficar parada em `aprovada`, a resposta ainda não foi publicada.
- **`atualizada_em`** nas rotas do solicitante é o horário do último evento público (mudança de situação pública ou de dado visível a ele), para que o horário não revele movimento interno.
- **Pendências:** o solicitante vê só as do último pedido de complementação feito pela equipe, e só em `aguardando_complementacao`; `FUNDAMENTACAO_INSUFICIENTE` (RN06) nunca vai a ele.
- **409:** `situacao_atual` e `detail` usam só a situação pública.
- As rotas da equipe (`revisao_*`, dashboard) continuam com o estado interno.

## 11. Contrato do dicionário de resposta (PDF §9 / RF10)

Arquivo: `contracts/schemas/dicionario_resposta.v1.json`, gerado do modelo Pydantic `seplag_ia.dominio.contratos.DicionarioResposta` (guia e decisões: `docs/ia/contrato-dicionario-resposta.md`). Campos:

```json
{
  "schema_version": "1.0",
  "protocolo": "SEPLAG-2026-000123",
  "categoria": "SEP07",
  "dados_extraidos": {"campo": {"valor": "...", "origem": {"arquivo_id": "...", "pagina": 2, "trecho": "..."}}},
  "verificacoes": [{"regra": "RN02", "situacao": "atende|nao_atende|nao_verificado", "detalhe": "..."}],
  "fontes": [{"documento_id": "...", "chunk_id": "...", "titulo": "...", "url": "...", "trecho": "...", "data_acesso": "..."}],
  "pendencias": [{"codigo": "DOC_AUSENTE", "descricao": "...", "prazo": "2026-12-20"}],
  "alertas": ["possivel_injecao_prompt", "duplicidade"],
  "resultado_proposto": "orientacao_fornecida|complementacao_necessaria|encaminhar_humano|fora_de_competencia",
  "minuta_resposta": "texto em linguagem simples",
  "campos_publicos": ["protocolo", "categoria", "minuta_resposta", "fontes"],
  "versao": 1,
  "situacao": "aguardando_revisao",
  "revisao": {"decisao": "aprovada|reprovada|correcao", "revisor_id": "...", "data": "...", "justificativa": "...", "versao_aprovada": 1},
  "execucao": {"execucao_id": "...", "modelo": "gpt-5.6-luna", "prompt_versao": "minuta_individual@1.2.0"}
}
```

## 12. Entregáveis (PDF §11) → onde ficam

| Entregável | Local | Squad |
|---|---|---|
| Código-fonte e configurações sem segredos | repo + `.env.example` | todos |
| README com instalação e execução | `README.md` | Núcleo |
| Dependências | `pyproject.toml` | Núcleo |
| Ficha de contexto e regras de negócio | este documento §1 e §7, `config/dominio/` | Dados (analista) |
| Dados fictícios e gabaritos | `scripts/gerar_dados_ficticios.py` (amostra em `data/ficticios/amostra/`), anexos de exemplo em `data/exemplos/`, `tests/eval/gabarito.json` e `gabarito_reduzido.json` | Dados + IA |
| Esquemas de dados | `contracts/schemas/`, `db/migrations/`, `docs/dados/dicionario.md` | Dados |
| Acervo e instruções de indexação | `data/acervo/`, `docs/dados/acervo.md` | Dados + IA |
| Arquitetura e agente (PEAS) | `docs/02-*.md`, `docs/ia/agente-peas.md` | Núcleo + IA |
| Matriz de testes e evidências | `docs/testes/matriz.md`, `docs/evidencias/` | QAs de todos |
| Exemplos de dashboard, minutas, decisões e respostas | `docs/evidencias/exemplos/` | Experiência + IA |
| Logs e relatório técnico (limitações, custos, riscos) | `docs/relatorio-tecnico.md` | Núcleo (consolida) |

## 13. Fases e marcos (milestones do GitHub)

| Fase | Objetivo | Saída verificável |
|---|---|---|
| **F0 — Fundação** | Repo, CI, Docker, contratos v1, migrações base, wireframes, ADRs, acervo pesquisado pelo Gemini | `docker compose up` funciona; contratos mergeados; JSONs do acervo validados |
| **F1 — Fatia vertical** | Cadastro/login (sem 2FA ainda), chat com RAG sobre o acervo inicial, abrir solicitação, fila simples | Demo: pergunta → resposta com citação; protocolo criado e visto na fila |
| **F2 — Funcionalidades completas** | Multiformato, Workflow do agente, dicionário, minuta, revisão completa, notificações, dashboard 5+5, minuta gerencial | Fluxo completo do PDF §8 demonstrado de ponta a ponta |
| **F3 — Endurecimento** | 2FA, criptografia, RLS, LGPD, acessibilidade, avaliação do RAG, testes e2e (deploy fora do escopo, ADR-009) | Metas dos RNF atingidas e evidências salvas |
| **F4 — Entrega** | Documentação final, relatório técnico, demonstração do fluxo completo (sem slides, decisão de 15/12 na #41), tag `v1.0.0` | Checklist §12 completo |

Datas: definidas pelo Squad Núcleo no milestone do GitHub assim que o calendário de entrega do curso for confirmado.

## 14. Riscos principais

| Risco | Mitigação |
|---|---|
| Poucas fontes oficiais para algum SEP | "Sem fonte, sem serviço": o serviço fica só com orientação de canal; registrar a lacuna no relatório |
| Gemini inventar URL ou trecho | Verificação automática do trecho literal no documento baixado (§9) |
| Limites do plano gratuito (Vercel, Neon, Streamlit Cloud) | Etapas idempotentes, upload ≤ 4 MB, cron diário, plano B Render (ADR-002) |
| Custo de API | Modelo `luna` por padrão, cache de embeddings por hash, limites por usuário, painel de custo |
| Conflito entre squads | Contratos primeiro, CODEOWNERS, PRs pequenos, integração contínua em `develop` |
| Interrupção do trabalho de um integrante | Comentário de handoff na issue antes de parar (feito, falta, branch) |
