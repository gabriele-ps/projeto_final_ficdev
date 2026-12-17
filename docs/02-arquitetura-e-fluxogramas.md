# 02 — Arquitetura e Fluxogramas

> Todos os diagramas estão em Mermaid (o GitHub renderiza). Para exportar imagem, use https://mermaid.live.
> **Escopo entregue (v1.0.5):** os diagramas mostram o desenho completo. Ficaram fora do MVP e **não existem na entrega**: confirmação de e-mail, 2FA e recuperação de senha (§3 e §5), "ouvir" a resposta (TTS, §3), envio de e-mail e notificações (§3 e §14), o job diário (a API retoma as solicitações paradas ao ligar, e a equipe pede reprocessamento na mesa) e o deploy. O efeito de cada corte está no `docs/relatorio-tecnico.md` §4.1.
> Índice: 1 Visão geral · 2 Componentes e pastas · 3 Navegação do solicitante · 4 Navegação da equipe SEPLAG · 5 Autenticação · 6 Estados da solicitação · 7 Fluxo ponta a ponta da solicitação · 8 Chat com RAG · 9 Agente e ferramentas · 10 Revisão humana · 11 Relatório gerencial · 12 Pipeline de dados (medalhão) · 13 Indexação do acervo · 14 Notificações · 15 Modelo de dados · 16 CI/CD e Git · 17 Coordenação das equipes

---

## 1. Visão geral (contêineres)

```mermaid
flowchart LR
    subgraph Usuarios["Usuários"]
        CID["Solicitante<br/>(cidadão, servidor interessado,<br/>aposentado, estudante...)"]
        EQ["Equipe SEPLAG<br/>(atendente, revisor, gestor,<br/>curador, auditor, admin)"]
    end

    subgraph STC["Web local :8501 (streamlit run)"]
        WEB["Web Streamlit<br/>boas-vindas · chat · minhas solicitações<br/>fila de minutas · dashboards · admin"]
    end

    subgraph VER["API local :8000 (uvicorn)"]
        API["API FastAPI<br/>auth · RBAC · domínio · máquina de estados"]
        AG["Agno<br/>Agent (chat) + Workflow (solicitação)"]
        JOBS["/internal/jobs<br/>(disparo manual por POST)"]
    end

    subgraph NEON["Docker Compose (Postgres 16 + pgvector)"]
        DB[("PostgreSQL<br/>app · rag(pgvector) · bronze · silver · gold · audit")]
    end

    subgraph EXT["Serviços externos"]
        OAI["OpenAI<br/>luna/terra · embeddings · STT/TTS · moderação"]
        SMTP["Gmail SMTP"]
        FONTES["Portais oficiais<br/>(mt.gov.br, IOMAT, ALMT...)"]
    end

    GEM["Gemini Pro<br/>(pesquisa de fontes, offline)"] -. JSON .-> REPO["data/acervo/gemini/*.json"]
    REPO -. ingestão .-> DB

    CID --> WEB
    EQ --> WEB
    WEB -- "HTTPS + JWT" --> API
    API --> AG
    API --> DB
    AG --> DB
    AG --> OAI
    JOBS --> DB
    JOBS --> SMTP
    API --> SMTP
    DB -. download de documentos .- FONTES
```

**Princípios:** (1) o LLM sugere e o código decide; (2) contratos primeiro; (3) um banco, vários schemas; (4) etapas idempotentes e retomáveis; (5) tudo auditável.

## 2. Componentes e estrutura de pastas

```mermaid
flowchart TB
    subgraph web["web/ — Streamlit (Squad Experiência)"]
        W1["Inicio.py (navegação)"]
        W2["paginas/ cidadao_* , equipe_* , admin_*"]
        W3["componentes/ chat, sidebar, cartoes, graficos, acessibilidade"]
        W4["cliente_api.py (único ponto que fala com a API)"]
        W5["estilo/ tema, design tokens"]
    end
    subgraph src["src/seplag_ia/"]
        A["api/ routers + deps (Núcleo)"]
        C["core/ config, seguranca, db, auditoria, privacidade (Núcleo)"]
        D["dominio/ estados, regras, contratos, servicos (Núcleo + Dados analista)"]
        I["ia/ rag, agente, extracao, prompts, guardrails, avaliacao (IA)"]
        DA["dados/ pipelines bronze/silver/gold, qualidade, geradores (Dados)"]
        N["notificacoes/ email, templates, jobs (Núcleo)"]
    end
    W4 --> A
    A --> D
    A --> I
    I --> D
    D --> C
    I --> C
    DA --> C
    N --> C
```

Regra de dependência: `api → dominio/ia → core`. `dominio` não importa `api`. `ia` não muda estado: chama serviços de `dominio`. `web` só conhece `cliente_api.py` e os contratos.

```
projeto_final_ficdev/
├── src/seplag_ia/{api,core,dominio,ia,dados,notificacoes}/
├── web/                         # Streamlit (Inicio.py, paginas/, componentes/, mock/)
├── db/migrations/               # V<timestamp>__<squad>_<desc>.sql
├── contracts/openapi.yaml, contracts/schemas/*.json
├── config/dominio/              # servicos.json, prazos.json, tags.json
├── data/acervo/gemini/          # saída do Gemini (entrada da ingestão)
├── data/ficticios/              # gerados por script (não versionar grandes)
├── tests/{unit,integration,eval}/
├── infra/docker-compose.yml     # Postgres 16 + pgvector local (ADR-009)
├── scripts/                     # migrate.py, gerar_dados_ficticios.py, ingerir_acervo.py, preparar_demo.py, e2e_api.py, avaliar.py
└── docs/                        # este e os demais documentos
```

## 3. Navegação do solicitante (cidadão)

```mermaid
flowchart TD
    A([Acessa o site]) --> B["Boas-vindas<br/>o que faço · cartões SEP01–10<br/>aviso protótipo acadêmico"]
    B --> C{Tem conta?}
    C -- não --> D["Cadastro<br/>nome · CPF · e-mail · senha forte · aceite LGPD"]
    D --> E["Confirmar e-mail<br/>código de 6 dígitos"]
    E --> F
    C -- sim --> F["Login<br/>CPF/e-mail + senha"]
    F --> G["2FA: código por e-mail"]
    G --> H["Área do solicitante"]

    subgraph SB["Barra lateral"]
        S1["+ Nova conversa"]
        S2["Histórico de conversas<br/>(renomear · fixar · arquivar · excluir)"]
        S3["Minhas solicitações<br/>(status · prazos · respostas aprovadas)"]
        S4["Serviços disponíveis"]
        S5["🔔 Notificações"]
        S6["Acessibilidade<br/>(fonte · contraste · leitura em voz)"]
        S7["Meus dados (LGPD) · Sair"]
    end
    H --> SB

    S1 --> CH["Chat<br/>tags de assunto no topo (pílulas)<br/>perguntas de exemplo no chat vazio<br/>texto · 🎤 áudio · 📎 anexo"]
    S2 --> CH
    CH --> R["Resposta com citações<br/>🔊 ouvir · 👍👎 · copiar"]
    R --> Q{Precisa de<br/>pedido formal?}
    Q -- não --> CH
    Q -- sim --> NS["Abrir solicitação<br/>formulário pré-preenchido pelo chat<br/>+ anexos"]
    NS --> P["Protocolo SEPLAG-AAAA-NNNNNN<br/>+ e-mail de confirmação"]
    P --> S3
    S3 --> DET["Detalhe do protocolo<br/>linha do tempo · pendências · complementar · resposta aprovada"]
```

## 4. Navegação da equipe SEPLAG (por perfil)

```mermaid
flowchart TD
    L["Login + 2FA"] --> R{Papéis do usuário}
    R --> AT["Atendente"]
    R --> RV["Revisor"]
    R --> GE["Gestor"]
    R --> CU["Curador do acervo"]
    R --> AU["Auditor"]
    R --> AD["Admin"]

    AT --> F1["Fila de solicitações<br/>SLA por cor · filtros · atribuição"]
    RV --> F1
    F1 --> M1["Mesa de revisão<br/>dicionário · fontes · anexos · minuta editável · diff de versões"]
    M1 --> DEC{"Decisão<br/>(minuta:aprovar — revisor/gestor)"}
    DEC --> AP["Aprovar<br/>(≠ último editor)"]
    DEC --> RP["Reprovar + justificativa"]
    DEC --> CO["Pedir correção"]
    M1 --> CP["Pedir complementação ao cidadão<br/>(minuta:editar — atendente/revisor)"]

    GE --> DB1["Dashboard<br/>5 gráficos + 5 tabelas · filtros"]
    AU --> DB1
    AD --> DB1
    GE --> RG["Gerar minuta do relatório gerencial"]
    RG --> RR["Revisão do relatório<br/>aprovar · reprovar · corrigir"]
    RR --> EXP["Relatório aprovado<br/>exportar MD/PDF"]

    CU --> AC["Acervo<br/>documentos · versões · vigência · autorizar · reindexar<br/>perguntas sem evidência"]
    AU --> AUD["Auditoria<br/>execuções do agente · chamadas LLM · decisões · acessos a CPF"]
    AD --> ADM["Administração<br/>convidar usuários · papéis · serviços/tags · prazos · retenção"]
```

Na v1 (contrato 1.3.0, #84 L09), tags e retenção ficam versionadas em `config/dominio/` e aparecem **só para leitura** na administração; o admin edita prazos e ativação dos serviços, convites e papéis.

## 5. Autenticação, cadastro e 2FA

> Na entrega, o login é só com e-mail ou CPF e senha forte, com JWT e refresh rotativo. O envio do código por e-mail e o 2FA ficaram fora do MVP; as contas da demonstração são criadas já ativas por `scripts/preparar_demo.py`.

```mermaid
sequenceDiagram
    autonumber
    actor U as Usuário
    participant W as Web (Streamlit)
    participant A as API (FastAPI)
    participant DB as Postgres
    participant M as SMTP

    rect rgb(235,245,255)
    note over U,M: Cadastro
    U->>W: nome, CPF, e-mail, senha, aceite
    W->>W: valida formato e força da senha (feedback imediato)
    W->>A: POST /v1/auth/cadastro
    A->>A: valida CPF (dígitos), política de senha, rate limit
    A->>DB: existe cpf_hmac ou email_hmac?
    A->>DB: INSERT usuario (dados com pgp_sym_encrypt, senha com scrypt, status=pendente)
    A->>DB: INSERT consentimento (versão do termo)
    A->>DB: INSERT otp (hmac do código, expira em 10 min)
    A->>M: e-mail com código
    U->>W: digita o código
    W->>A: POST /v1/auth/confirmar-email
    A->>DB: confere hmac, tentativas e validade → status=ativo
    end

    rect rgb(240,255,240)
    note over U,M: Login com 2FA
    U->>W: CPF/e-mail + senha
    W->>A: POST /v1/auth/login
    A->>DB: busca por hmac, verifica scrypt (tempo constante), checa bloqueio
    alt senha inválida
        A->>DB: falhas++ (bloqueio progressivo)
        A-->>W: 401 genérico
    else senha válida
        A->>DB: cria desafio OTP
        A->>M: código por e-mail
        A-->>W: 200 {desafio_id}
        U->>W: código
        W->>A: POST /v1/auth/2fa
        A->>DB: valida OTP (uso único)
        A->>DB: cria sessão (refresh hash)
        A-->>W: access JWT (15 min) + refresh (7 dias)
    end
    end

    note over W,A: Toda chamada envia Bearer JWT. Em 401, o cliente usa o refresh (com rotação). Logout revoga a sessão.
```

## 6. Estados da solicitação

```mermaid
stateDiagram-v2
    [*] --> recebida: protocolo gerado
    recebida --> em_processamento: Workflow inicia
    recebida --> cancelada: solicitante cancela
    em_processamento --> aguardando_revisao: dicionário + minuta prontos
    em_processamento --> aguardando_complementacao: faltam dados/anexos (RN02)
    em_processamento --> erro_processamento: falha técnica
    erro_processamento --> em_processamento: retentativa (cron/manual)
    aguardando_complementacao --> em_processamento: solicitante complementa
    aguardando_complementacao --> cancelada_por_decurso: prazo vencido (RN03)
    aguardando_complementacao --> cancelada: solicitante cancela
    aguardando_revisao --> aprovada: revisor aprova (≠ último editor)
    aguardando_revisao --> reprovada: revisor reprova + justificativa
    aguardando_revisao --> em_correcao: revisor pede correção
    aguardando_revisao --> aguardando_complementacao: revisor pede dados ao cidadão
    reprovada --> em_correcao: automático, na mesma transação
    em_correcao --> em_processamento: regerar com IA
    em_correcao --> aguardando_revisao: edição manual concluída
    aprovada --> respondida: sistema publica versão aprovada + e-mail
    aprovada --> aguardando_revisao: edição após aprovação (RN08)
    respondida --> [*]
    cancelada --> [*]
    cancelada_por_decurso --> [*]
```

As transições são validadas em `dominio/estados.py` **e** por *trigger* no banco (`app.transicao_permitida`). Cada transição grava `app.historico_situacao` e `audit.evento`.

**O solicitante vê só a situação pública** (contrato 1.3.0, ADR-006). Antes de responder nas rotas `solicitacoes_*` e na ferramenta de andamento do chat, o domínio converte o estado acima pelo mapeamento de `docs/01` §10.2: tudo o que ainda está com a equipe ou com a IA (`aguardando_revisao`, `aprovada`, `reprovada`, `em_correcao`, `erro_processamento`) aparece como `em_processamento`, e eventos seguidos com a mesma situação pública viram um só na linha do tempo.

```mermaid
flowchart LR
    H["app.historico_situacao<br/>(estado interno)"] --> M["Domínio converte<br/>(tabela docs/01 §10.2)"]
    M --> C["Colapsa eventos seguidos<br/>com a mesma situação pública"]
    C --> S["SolicitacaoDetalhe / SolicitacaoResumo<br/>(SituacaoPublica)"]
    C --> A["Ferramenta de andamento do chat (RN11)"]
    H --> R["Mesa de revisão (equipe)<br/>estado interno"]
```

## 7. Fluxo ponta a ponta da solicitação (PDF §8)

```mermaid
flowchart TD
    subgraph E1["1 · Recepção e validação"]
        A1["Solicitante envia texto/áudio/anexos"] --> A2["API valida tipo, magic bytes,<br/>tamanho ≤4MB, rate limit"]
        A2 --> A3["Gera protocolo (sequence)<br/>salva originais em bronze.arquivo (sha256)"]
        A3 --> A4["Estado: recebida<br/>e-mail de confirmação"]
    end
    subgraph E2["2 · Extração e persistência"]
        B1["Extrator por formato<br/>PDF textual · OCR visão · DOCX · XLSX · CSV · JSON · STT"]
        B2["Mascara PII → classifica serviço<br/>extrai campos (saída estruturada)"]
        B3["Valida JSON Schema · normaliza<br/>duplicidade · inconsistência · ausência"]
        B1 --> B2 --> B3
    end
    subgraph E3["3 · Recuperação e análise"]
        C1["RAG híbrido filtrado pelo serviço"]
        C2["Regras de negócio em código<br/>(RN02, RN05, RN06, RN07)"]
        C1 --> C2
    end
    subgraph E4["4 · Produção de resultados"]
        D1["DicionarioResposta v1<br/>verificações · fontes · pendências"]
        D2["Minuta individual em linguagem simples"]
        D1 --> D2
    end
    subgraph E5["5 · Revisão humana"]
        R1{"Revisor decide"}
    end
    subgraph E6["6 · Correção ou liberação"]
        F1["Publica só campos públicos<br/>da versão aprovada"]
        F2["Estado: respondida<br/>e-mail ao solicitante"]
        F3["Correção → volta ao processamento<br/>com histórico"]
    end
    A4 --> B1
    B3 -- "faltou dado" --> P1["aguardando_complementacao<br/>e-mail com prazo"]
    P1 -- complementou --> B1
    B3 --> C1
    C2 --> D1
    D2 --> R1
    R1 -- aprovar --> F1 --> F2
    R1 -- reprovar/corrigir --> F3 --> B1
    B1 -. "falha técnica" .-> ER["erro_processamento<br/>estado preservado → retentativa idempotente"]
    ER -.-> B1
```

## 8. Chat com RAG (sequência)

```mermaid
sequenceDiagram
    autonumber
    actor U as Solicitante
    participant W as Web
    participant A as API /chat
    participant G as Guardrails
    participant AG as Agno Agent
    participant R as RAG (Postgres)
    participant O as OpenAI

    U->>W: pergunta (texto ou 🎤) + tags selecionadas
    opt áudio
        W->>A: POST /v1/audio/transcricao
        A->>O: gpt-4o-mini-transcribe
        A-->>W: texto (usuário confirma/edita)
    end
    W->>A: POST /v1/conversas/{conversa_id}/mensagens {texto, tags}
    A->>G: moderação + detector de injeção + mascarar PII
    alt bloqueado
        G-->>W: resposta segura padrão + registro
    else ok
        A->>AG: executar(conversa, tags, memória: janela + resumo)
        AG->>R: buscar_acervo(consulta reescrita, serviço, vigente, autorizado)
        R->>O: embedding da consulta
        R-->>AG: top-k (vetor + full-text, RRF) com metadados
        alt evidência insuficiente
            AG-->>A: "não encontrei" + oferta de solicitação formal
        else
            AG->>O: gpt-5.6-luna (contexto delimitado, citação obrigatória)
            AG-->>A: resposta + citações [n]
        end
        A->>G: filtro de saída (PII, citação ∈ recuperados, escopo)
        A-->>W: stream da resposta + fontes
    end
    A->>A: grava mensagem, interação, chamada LLM, custo (audit)
    U->>W: 🔊 ouvir (TTS) · 👍/👎
```

## 9. Agente: Workflow, ferramentas e guardrails (RF11/RF12)

```mermaid
flowchart LR
    subgraph AGT["Agno"]
        CHAT["Agent 'Assistente' (chat)<br/>modelo: gpt-5.6-luna<br/>máx 8 tool calls · timeout 30s"]
        WF["Workflow 'ProcessarSolicitacao'<br/>etapas idempotentes com checkpoint"]
    end

    subgraph TOOLS["Ferramentas (contrato Pydantic + teste)"]
        T1["buscar_acervo(consulta, servicos, k)"]
        T2["consultar_servico(codigo) → requisitos, canais, prazos"]
        T3["consultar_andamento(protocolo) — só do usuário do token"]
        T4["extrair_arquivo(arquivo_id) → texto + origem"]
        T5["transcrever_audio(arquivo_id)"]
        T6["classificar_solicitacao(texto) → SEP + confiança"]
        T7["verificar_requisitos(servico, dados) → verificações (código)"]
        T8["montar_dicionario(...) → DicionarioResposta"]
        T9["gerar_minuta_individual(dicionario)"]
        T10["calcular_indicadores(filtros) → JSON das views gold"]
        T11["gerar_minuta_gerencial(indicadores)"]
        T12["encaminhar_revisao(protocolo) → chama dominio (não decide)"]
    end

    CHAT --> T1 & T2 & T3
    WF --> T4 & T5 & T6 & T1 & T7 & T8 & T9 & T12
    WF -. sob demanda do gestor .-> T10 --> T11

    subgraph GUARD["Guardrails (defesa em profundidade)"]
        G1["Entrada: moderação · injeção · PII"]
        G2["Ferramenta: valida argumentos<br/>(barreira de argumentos sem fundamento)"]
        G3["Saída: schema · citações · PII · escopo"]
    end
    G1 --> CHAT
    G1 --> WF
    TOOLS --> G2
    CHAT --> G3
    WF --> G3

    DOM["dominio/ (código)<br/>estados · permissões · cálculos · liberação"]
    T12 --> DOM
    T7 --> DOM
    AUD[("audit.*<br/>execução · ferramenta · LLM · decisão")]
    CHAT --> AUD
    WF --> AUD
```

**Fora do alcance do agente (de propósito):** aprovar, reprovar, publicar, alterar papéis, ler dados de outro usuário. Isso só existe em endpoints humanos com RBAC.

**PEAS** (detalhado em `docs/ia/agente-peas.md`):

| | |
|---|---|
| Medida de desempenho | hit@5, fidelidade, recusa correta sem fonte, % minutas aprovadas sem edição, custo por atendimento, latência |
| Ambiente | Acervo autorizado, catálogo de serviços, solicitações e anexos, histórico da conversa, regras de negócio |
| Atuadores | Mensagens do chat, DicionarioResposta, minutas, encaminhamento à fila (via domínio) |
| Sensores | Texto, transcrições, arquivos extraídos, resultados das ferramentas, estado da solicitação |

## 10. Revisão humana da minuta individual (RF09/RF10)

```mermaid
sequenceDiagram
    autonumber
    actor RV as Revisor
    participant W as Mesa de revisão
    participant A as API
    participant D as dominio
    participant DB as Postgres
    participant M as SMTP

    RV->>W: abre item da fila (SLA)
    W->>A: GET /v1/revisao/{protocolo}
    A-->>W: dicionário vN, fontes, anexos, alertas, diff
    RV->>W: edita a minuta (opcional)
    W->>A: POST /v1/revisao/{protocolo}/versoes → cria versão N+1
    alt Aprovar / Reprovar / Corrigir (minuta:aprovar)
        W->>A: POST /v1/revisao/{protocolo}/decisao {decisao, justificativa, versao}
        A->>D: valida permissão, versão atual, segregação (só em aprovar: ≠ último editor), transição
        D->>DB: grava revisao + historico_situacao + audit.evento (hash)
        alt aprovar (uma transação)
            D->>DB: aprovada → publica campos públicos da versão aprovada → respondida
            D->>DB: e-mail "sua resposta está disponível" na outbox (app.notificacao)
        else reprovar / corrigir
            D->>DB: (reprovada →) em_correcao → regerar (POST .../reprocessamento) ou editar
        end
    else Complementar (minuta:editar)
        W->>A: POST /v1/revisao/{protocolo}/complementacao {pendencias, versao}
        D->>DB: aguardando_complementacao + prazo (America/Cuiaba)
        D->>M: e-mail ao solicitante (via outbox)
    end
```

## 11. Relatório gerencial (RF07–RF09)

```mermaid
flowchart LR
    F["Gestor escolhe período/filtros"] --> V["Views gold calculam KPIs<br/>(SQL, denominadores explícitos)"]
    V --> S["Snapshot JSON + versao_dados (hash)"]
    S --> L["gpt-5.6-terra redige a minuta<br/>(só números do snapshot)"]
    L --> VAL{"Validador de números<br/>texto ⊆ snapshot?"}
    VAL -- não --> L2["regerar 1x → senão alerta ao gestor"]
    VAL -- sim --> Q["Fila do gestor"]
    L2 --> Q
    Q --> DEC{Decisão}
    DEC -- aprovar --> P["Relatório aprovado<br/>versão congelada + exportação"]
    DEC -- reprovar/corrigir --> L
```

## 12. Pipeline de dados — arquitetura medalhão no Postgres

```mermaid
flowchart LR
    subgraph SRC["Fontes"]
        S1["JSON do Gemini<br/>(catálogo de fontes)"]
        S2["Documentos oficiais<br/>(PDF/HTML/DOCX/XLSX)"]
        S3["Anexos das solicitações"]
        S4["Eventos operacionais<br/>(schema app)"]
    end
    subgraph BR["bronze (bruto, imutável)"]
        B1["acervo_catalogo_raw (jsonb)"]
        B2["arquivo (bytea, sha256, mime, origem)"]
        B3["evento_raw (CDC simples por trigger)"]
    end
    subgraph QR["quarentena"]
        Q1["registros rejeitados + motivo"]
    end
    subgraph SI["silver (limpo, tipado, validado)"]
        SV1["documento · documento_versao<br/>(metadados PDF §6 + vigência)"]
        SV2["documento_pagina (texto normalizado, OCR flag)"]
        SV3["solicitacao_normalizada · dado_extraido (com origem)"]
        SV4["interacao_chat (pseudonimizada)"]
    end
    subgraph RG["rag"]
        R1["chunk (texto, tsvector pt, embedding vector(1536),<br/>serviços, vigente, autorizado, versão)"]
    end
    subgraph GO["gold (modelo dimensional)"]
        D1["dim_tempo · dim_servico · dim_situacao<br/>dim_canal · dim_documento · dim_revisor (pseudônimo)"]
        F1["fato_solicitacao · fato_transicao<br/>fato_revisao · fato_interacao_chat · fato_citacao"]
        V1["vw_kpi_* (materializadas) → dashboard e relatório"]
    end
    S1 --> B1
    S2 --> B2
    S3 --> B2
    S4 --> B3
    B1 & B2 --> SV1 & SV2
    B1 -. inválidos .-> Q1
    B3 --> SV3 & SV4
    SV2 --> R1
    SV1 & SV3 & SV4 --> D1 & F1
    R1 --> F1
    F1 --> V1
    subgraph QA["qualidade"]
        DQ["regras DQ (completude, unicidade, validade,<br/>consistência, atualidade) → resultado"]
    end
    SI --> DQ
    GO --> DQ
```

**ETL na ingestão (Python), ELT no banco (SQL):** a extração e a validação ficam em Python (`src/seplag_ia/dados/pipelines`); silver→gold são procedures e views SQL versionadas. Todo lote grava `id_execucao`, `origem_dado` e `data_ingestao` (padrão do Desafio de Dados 2). As cargas são idempotentes (`ON CONFLICT` por chave natural e hash).

## 13. Indexação do acervo (preparação e manutenção, PDF §8)

```mermaid
flowchart TD
    G["Gemini gera data/acervo/gemini/SEPxx.json"] --> V{"Valida contra<br/>acervo_gemini.v1.json"}
    V -- inválido --> QZ["quarentena + relatório"]
    V -- válido --> DL["Baixa URL · sha256 · guarda em bronze.arquivo"]
    DL --> DUP{"sha256 já indexado<br/>com mesmo chunker+modelo?"}
    DUP -- sim --> SKIP["pula (sem duplicar)"]
    DUP -- não --> EX["Extrai texto por página<br/>(pymupdf / visão p/ digitalizado / html)"]
    EX --> VER["Verifica trechos literais do Gemini<br/>no texto (pg_trgm ≥ 0,8)"]
    VER --> CUR{"Curador autoriza?"}
    CUR -- não --> PEND["autorizado=false<br/>não recuperável"]
    CUR -- sim --> CK["Chunking estrutural<br/>(Art./§/inciso · seções) ~800 tokens, overlap 15%"]
    CK --> EMB["Embeddings em lote<br/>text-embedding-3-small (cache por hash)"]
    EMB --> IDX["rag.chunk + HNSW + GIN(tsvector)<br/>versão anterior → inativa"]
    IDX --> EV["Avaliação automática (gabarito)<br/>hit@5, fidelidade"]
```

## 14. Notificações

> Fora do MVP: a aprovação grava o aviso em `app.notificacao` (outbox), mas o protótipo não envia e-mail. O solicitante vê a resposta em "Minhas solicitações".

```mermaid
flowchart LR
    subgraph EV["Eventos síncronos (API)"]
        E1["OTP / confirmação"]
        E2["Solicitação recebida"]
        E3["Complementação pedida"]
        E4["Resposta aprovada"]
        E5["Relatório pronto p/ revisão"]
    end
    subgraph CR["Rotina diária /internal/jobs/diario (Bearer CRON_SECRET)<br/>GET: Vercel Cron 0 11 * * * UTC = 07:00 Cuiabá · POST: disparo manual"]
        J1["Minutas D-2 e vencidas → revisor (+gestor)"]
        J2["Complementação D-2 → solicitante"]
        J3["Decurso de prazo → cancelada_por_decurso"]
        J4["Reprocessar erro_processamento (backoff)"]
        J8["Retomar paradas: recebida, em_processamento, aprovada"]
        J5["Refresh das views gold"]
        J6["Retenção LGPD (anonimizar vencidos)"]
        J7["Reenviar e-mails com falha"]
    end
    EV --> OUT[("app.notificacao<br/>(outbox: pendente→enviada/falhou)")]
    CR --> OUT
    OUT --> SMTP["smtplib → Gmail SMTP<br/>(dev: backend 'console')"]
    OUT --> SINO["🔔 na aplicação"]
```

## 15. Modelo de dados (schema `app` e `audit`, simplificado)

```mermaid
erDiagram
    USUARIO ||--o{ USUARIO_PAPEL : tem
    PAPEL ||--o{ USUARIO_PAPEL : ""
    PAPEL ||--o{ PAPEL_PERMISSAO : ""
    USUARIO ||--o{ SESSAO : abre
    USUARIO ||--o{ CONSENTIMENTO : registra
    USUARIO ||--o{ CONVITE : envia
    USUARIO ||--o{ PREFERENCIA_NOTIFICACAO : escolhe
    USUARIO ||--o| PREFERENCIA_ACESSIBILIDADE : escolhe
    USUARIO ||--o{ CONVERSA : possui
    CONVERSA ||--o{ MENSAGEM : contem
    MENSAGEM ||--o{ CITACAO : cita
    USUARIO ||--o{ SOLICITACAO : abre
    SOLICITACAO ||--o{ ANEXO : tem
    SOLICITACAO ||--o{ HISTORICO_SITUACAO : registra
    SOLICITACAO ||--o{ PEDIDO_COMPLEMENTACAO : pede
    SOLICITACAO ||--o{ PROCESSAMENTO_ETAPA : processa
    SOLICITACAO ||--o{ DICIONARIO_RESPOSTA : versoes
    DICIONARIO_RESPOSTA ||--o{ REVISAO : recebe
    SOLICITACAO ||--o{ NOTIFICACAO : gera
    RELATORIO_GERENCIAL ||--o{ REVISAO : recebe
    EXECUCAO_AGENTE ||--o{ CHAMADA_FERRAMENTA : faz
    EXECUCAO_AGENTE ||--o{ CHAMADA_LLM : faz

    USUARIO {
        uuid id PK
        bytea cpf_cifrado
        text cpf_hmac UK
        bytea email_cifrado
        text email_hmac UK
        text nome_exibicao
        text senha_hash
        text status
        int falhas_login
        timestamptz bloqueado_ate
    }
    SOLICITACAO {
        uuid id PK
        text protocolo UK
        uuid usuario_id FK
        text servico_codigo
        bytea descricao_cifrado
        text situacao
        date prazo
        uuid protocolo_origem FK
        text idempotency_key UK
        timestamptz criado_em
    }
    DICIONARIO_RESPOSTA {
        uuid id PK
        uuid solicitacao_id FK
        int versao
        jsonb conteudo
        uuid editado_por
        text situacao
    }
    REVISAO {
        uuid id PK
        text alvo_tipo
        uuid alvo_id
        int versao
        text decisao
        uuid revisor_id
        text justificativa
        timestamptz decidido_em
    }
    MENSAGEM {
        uuid id PK
        uuid conversa_id FK
        text papel
        bytea conteudo_cifrado
        text[] tags
        bool teve_evidencia
        bool resposta_do_sistema
    }
    EXECUCAO_AGENTE {
        uuid id PK
        text alvo
        text status
        int passos
        numeric custo_usd
    }
    CHAMADA_LLM {
        uuid id PK
        uuid execucao_id FK
        text operacao
        text modelo
        text prompt_versao
        int tokens_entrada
        int tokens_saida
        numeric custo_usd
        int latencia_ms
    }
```

O modelo completo, com tipos e comentários, fica nas migrações e é documentado em `docs/dados/dicionario.md` (gerado de `COMMENT ON`).

## 16. CI/CD e fluxo Git

```mermaid
gitGraph
    commit id: "chore: bootstrap"
    branch develop
    checkout develop
    branch feat/dados/12-migracoes-base
    commit id: "feat(dados): schemas"
    checkout develop
    merge feat/dados/12-migracoes-base tag: "PR #13 ✔ CI"
    branch feat/ia/20-rag-hibrido
    commit id: "feat(ia): busca híbrida"
    commit id: "test(ia): gabarito"
    checkout develop
    branch feat/experiencia/25-chat
    commit id: "feat(web): chat"
    checkout develop
    merge feat/ia/20-rag-hibrido
    merge feat/experiencia/25-chat
    checkout main
    merge develop tag: "v0.1.0"
```

```mermaid
flowchart LR
    PR["PR → develop"] --> CI["GitHub Actions<br/>ruff · pytest · checagem de segredos · migrações num Postgres efêmero · validação dos contratos"]
    CI --> REV["Revisor do squad (agente) + CODEOWNERS (humano)"]
    REV --> MRG["Merge (humano)"]
    MRG --> REL["Release: develop → main (Squad Núcleo)<br/>tag vX.Y.Z + CHANGELOG"]
    REL --> LOC["Execução local: docker compose + migrate + API + web (ADR-009, sem hospedagem)"]
```

## 17. Coordenação das equipes

```mermaid
flowchart TB
    subgraph GH["GitHub — fonte da verdade"]
        IS["Issues (labels squad/tipo/fase)"]
        PJ["Project board<br/>Backlog → Pronto → Em andamento → Em revisão → Feito"]
        PRS["Pull Requests"]
        MS["Milestones F0–F4"]
        ST["Issue fixada 'Status diário' por squad"]
    end
    subgraph N["Squad Núcleo"]
        N0["Plataforma, API, domínio, segurança, DevOps"]
    end
    subgraph D["Squad Dados"]
        D0["Banco, acervo, KPIs, governança, LGPD"]
    end
    subgraph I["Squad IA"]
        I0["RAG, agente, documentos, prompts, avaliação"]
    end
    subgraph E["Squad Experiência"]
        E0["Telas, UX, acessibilidade"]
    end
    N0 <--> GH
    D0 <--> GH
    I0 <--> GH
    E0 <--> GH
```
