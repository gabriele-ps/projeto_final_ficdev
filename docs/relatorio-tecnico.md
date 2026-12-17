# Relatório técnico — Assistente Inteligente SEPLAG-MT

> Protótipo acadêmico do projeto final FIC Dev IA. **Não é um canal oficial da SEPLAG-MT.** Todos os dados pessoais são fictícios.
> Entregável do PDF §11: logs e relatório técnico (limitações, custos e riscos). Consolidado pelo Squad Núcleo (#41).
> Situação na versão de entrega `v1.0.5` (17/12/2026). O teste de aceitação numa instalação do zero está em [`evidencias/F4/41-teste-banca.md`](evidencias/F4/41-teste-banca.md), e as conferências item a item contra o PDF, em [`evidencias/F4/conferencia-banca.md`](evidencias/F4/conferencia-banca.md), [`evidencias/F4/conferencia-banca-2.md`](evidencias/F4/conferencia-banca-2.md) e [`evidencias/F4/conferencia-banca-3.md`](evidencias/F4/conferencia-banca-3.md) (as duas últimas a partir do `.zip` da tag).

## 1. Escopo entregue

O escopo segue o plano do MVP (`docs/05-plano-mvp-e-continuidade.md`): tudo o que o PDF exige fica, e o que a equipe acrescentou saiu ou ficou na versão mais simples.

Fluxo demonstrado de ponta a ponta:

> cidadão entra → pergunta no chat → resposta com citação (ou "não encontrei") → abre solicitação com anexo → o agente extrai, classifica e gera a minuta e o dicionário de resposta → o revisor aprova → o cidadão vê a resposta aprovada → o gestor vê o dashboard → gera a minuta do relatório gerencial → revisa e aprova.

Rastreabilidade de cada requisito até a evidência: `docs/testes/matriz.md`.

| Camada | Tecnologia | Decisão |
|---|---|---|
| API | FastAPI + Pydantic v2 | ADR-001, ADR-005 |
| Web | Streamlit (multipage) | ADR-001, ADR-008 |
| Agente | Agno (Workflow `ProcessarSolicitacao`) + motor RAG determinístico no chat | ADR-003 |
| LLM | OpenAI `gpt-5.6-luna` (padrão) e `gpt-5.6-terra` (minuta gerencial) | ADR-001 |
| Banco | PostgreSQL 16 + pgvector (operacional `app`/`audit`, acervo `rag`, analítico `gold`) | ADR-001, ADR-004 |
| Execução | Docker Compose local (o deploy não é exigido pelo PDF) | ADR-009 (substitui o ADR-002) |
| Prompts versionados | Arquivos `.md` com cabeçalho YAML (`pyyaml`, `yaml.safe_load`) | ADR-010 |

### 1.1 Acervo: como as fontes foram levantadas

O chatbot só responde sobre a SEPLAG com trecho de documento oficial e citação. O acervo cobre 11 lotes (`GERAL` e `SEP01` a `SEP10`) e foi montado em três etapas:

1. **Pesquisa (Gemini, modelo Hydrogen, com Deep Research).** Uma sessão por lote, para evitar respostas cortadas ou misturadas. Cada sessão gerou um relatório de pesquisa com as fontes oficiais do serviço (leis, decretos, instruções normativas, portais e cartas de serviço), com link, vigência e trechos. Os relatórios estão em `docs/referencias/pesquisa-gemini/`.
2. **Estruturação (Gemini, modelo Neon).** Cada relatório virou um JSON no formato do contrato `contracts/schemas/acervo_gemini.v1.json`, com o prompt de `docs/prompts/gemini-pesquisa-fontes.md`. Para cada documento, o JSON traz título, órgão, tipo, URL, data de acesso e vigência. Para cada fato, traz o `trecho_literal` e onde ele está (artigo, seção ou página). O resultado fica em `data/acervo/gemini/<LOTE>.json`.
3. **Conferência automática e curadoria.** O Gemini pode inventar link ou trecho, então nada entra só porque ele disse. O `scripts/validar_acervo.py` roda no CI e confere o formato e os IDs (11 lotes, 0 erros). O pipeline de ingestão baixa cada documento, guarda o hash e extrai o texto. Depois procura cada `trecho_literal` no texto baixado. O fato só fica verificado com semelhança `pg_trgm` ≥ 0,8 e com os mesmos números (prazos e valores) do documento (`docs/dados/acervo.md`). Os links que não baixavam foram trocados na curadoria de 15/12/2026 (`docs/dados/curadoria-fontes.md`).

| Situação em 15/12/2026 | Resultado |
|---|---|
| Documentos com texto extraído | 150 de 160 |
| Trechos encontrados no documento oficial | 305 de 340 (90%) |
| Norma revogada retirada das respostas | 1 (`SEP06-DOC-008`, LC 66/1999) |

**Limites.** O chat busca nos trechos literais dos lotes. Com banco, ele usa só os documentos que o curador autorizou e que não foram revogados (§4.2); na demonstração, a autorização em lote libera só os documentos com todos os trechos conferidos. Sem banco, todos os documentos valem como autorizados, e então um dos 35 trechos não confirmados pode aparecer numa resposta, sempre com a citação da fonte. A lista desses trechos, com o motivo e a prioridade de cada um, está em `docs/dados/lacunas-acervo.md`, junto com um pedido de complemento pronto para rodar no Gemini. A conferência automática ajuda o curador, mas não substitui a leitura dele: ela não percebe, por exemplo, uma negação perdida. As fontes da SEFAZ-MT e da Câmara servem para consulta, e só o Diário Oficial tem valor legal.

## 2. Qualidade e testes

| Medida | Resultado | Meta |
|---|---|---|
| Testes automatizados (`v1.0.4`, 17/12/2026) | `pytest -q`: 4.507 aprovados, 0 falhas (622 ignorados, os que precisam de banco); `pytest tests/integration` no Postgres: 691 aprovados, 0 falhas | CI verde |
| Cobertura de `dominio/`, `core/` e `ia/` | 92% (9.047 linhas, 684 sem cobertura; medida em 17/12/2026) | ≥ 80% |
| Lint (`ruff check`) e verificador de segredos | sem erros no CI | — |

Avaliação do RAG com o gabarito reduzido (20 perguntas, 2 por serviço SEP01–SEP10, metade sem resposta no acervo), rodadas reais de 14/12/2026 (`docs/evidencias/avaliacao/2026-12-14-real-v0.2.0.md`, atual, e `2026-12-14-real.md`, prompt anterior):

| Métrica | Resultado, prompt 0.2.0 | Meta | Atingiu | Antes, prompt 0.1.0 |
|---|---|---|---|---|
| hit@5 | 0,90 (9/10) | ≥ 0,85 | sim | 0,90 (9/10) |
| Fidelidade de citação | 1,00 (8/8) | ≥ 0,90 | sim | 1,00 (6/6) |
| Recusa correta (sem fonte → "não encontrei") | 1,00 (10/10) | ≥ 0,90 | sim | 1,00 (10/10) |
| Recusa indevida (informativa) | 0,20 (2/10) | — | — | 0,40 (4/10) |
| Erros técnicos | 0/20 | — | — | 0/20 |

**Gabarito completo (#61, 16/12/2026):** o gabarito cresceu para 91 perguntas (`tests/eval/gabarito.json`: 55 respondíveis, 5 por serviço SEP01–SEP10 e GERAL, só com documentos autorizados; 22 que parecem do escopo mas o acervo não cobre; 14 fora do escopo, como "previsão do tempo em Cuiabá" e variações com palavras do acervo). A política de "não encontrei" foi endurecida (v2): a cobertura de termos só conta junto com similaridade mínima de 0,30 e 2 termos distintos. No modo sem custo (embeddings lexicais, sem rede), a pergunta do tempo passou de respondida para recusada, com recusa correta 0,75 → 0,78 e recusa indevida 0,29 → 0,31 (`docs/evidencias/avaliacao/2026-12-16-completo-falso-v1.md` e `-v2.md`). Esse modo mede a política, não a qualidade do modelo. Os números de entrega com o gabarito completo vêm da rodada real no Postgres, abaixo.

**Avaliação de entrega (gabarito completo, modo real no Postgres, política v2, 16/12/2026):** `docs/evidencias/avaliacao/2026-12-16-completo-real-postgres-v2.md`, com embeddings reais, `gpt-5.6-luna` e a busca no Postgres usada pelo chat.

| Métrica | Resultado | IC 95% (Wilson) | Meta | Atingiu |
|---|---|---|---|---|
| hit@5 | 0,95 (52/55) | 0,85 a 0,98 | ≥ 0,85 | sim |
| Fidelidade de citação | 1,00 (51/51) | 0,93 a 1,00 | ≥ 0,90 | sim |
| Recusa correta | 0,94 (34/36) | 0,82 a 0,98 | ≥ 0,90 | sim |
| Recusa indevida (informativa) | 0,11 (6/55) | 0,05 a 0,22 | — | — |
| Erros técnicos | 0/91 | — | — | — |

Latência do chat: mediana de 1,9 s e máxima de 4,2 s. Duas perguntas sem resposta no acervo foram respondidas (recusa correta de 0,94, não 1,00): é o ponto a acompanhar na política de evidência.

**Leitura honesta:** o assistente nunca inventou resposta sem fonte. Com o prompt 0.1.0 ele recusou 4 das 10 perguntas que tinham resposta no acervo; o prompt `rag_resposta@0.2.0` (#187) passou a responder de forma direta ou parcial, sempre citando, e a recusa indevida caiu para 2 de 10, sem perder recusa correta nem fidelidade. As 2 que restam (SEP01-Q1 e SEP06-Q1) vêm de fontes específicas demais para a pergunta, e o sistema erra para o lado seguro (regra "sem fonte, sem resposta"). Vinte perguntas servem para detectar regressão, não para conclusões estatísticas.

## 3. Custos

**Como o custo é medido.** Cada chamada ao LLM grava em `audit.chamada_llm` os tokens de entrada, saída e cache, a latência, o tempo até o primeiro token e o custo calculado, e aponta para a sua execução (a mensagem do chat ou a solicitação processada). É desse vínculo que o painel tira o custo por atendimento. A indexação do acervo entra como chamada avulsa. Sem banco, ou se a gravação falhar, o mesmo registro vai para o log (#218). O custo vem de uma tabela de preços versionada (`ia/llm/precos.py`), conferida na tabela oficial da OpenAI em 13/12/2026. Custo desconhecido fica `NULL`, nunca zero. Detalhes em `docs/ia/cliente-llm.md`.

| Modelo | Uso | US$ por 1 M de tokens (entrada / saída / cache) |
|---|---|---|
| `gpt-5.6-luna` | chat, classificação, extração, minuta individual | 0,20 / 1,20 / 0,02 |
| `gpt-5.6-terra` | minuta gerencial | 2,00 / 12,00 / — |
| `text-embedding-3-small` | indexação do acervo e da pergunta | 0,02 / — / — |
| `gpt-4o-mini-transcribe` | áudio | cobrado por minuto; fora da tabela (custo `NULL`) |

**Controles de custo:**

- modelo barato por padrão; o modelo caro só na minuta gerencial;
- embeddings em cache por trecho, em `rag.embedding_cache` (#282): reiniciar a API ou reindexar o mesmo texto não paga de novo;
- limite de chamadas, timeout por tentativa (30 s), prazo total (60 s) e no máximo 2 retentativas por chamada;
- o LLM da minuta gerencial recebe só os números já calculados, nunca as tabelas inteiras.

**Metas (RNF-QUA-04):** até US$ 0,005 por pergunta de chat e até US$ 0,03 por solicitação processada. No ensaio de 15/12, com a API real, o custo médio foi de US$ 0,0004 por pergunta (5 perguntas), e a única solicitação processada, com PDF, custou US$ 0,0008. Preparar o acervo custou US$ 0,0004; com banco, esse custo só se repete quando o texto do acervo muda (#282). Na conferência da banca de 16/12 (instalação do zero, `docs/evidencias/F4/conferencia-banca.md`), o custo gravado em `audit.chamada_llm` foi de US$ 0,0188 em 13 mensagens do chat (US$ 0,0015 por pergunta, latência média de 2,9 s por chamada ao LLM) e de US$ 0,0080 em 7 processamentos de solicitação, com 8 formatos de anexo, OCR e reprocessamento (US$ 0,0012 por solicitação). Os dois ficaram abaixo das metas. A transcrição de áudio entra sem custo (`NULL`), porque é cobrada por minuto e não está na tabela de preços. A avaliação real com 91 perguntas custou US$ 0,05.

**Hospedagem:** zero. A entrega roda localmente com Docker Compose; o deploy (Vercel + Neon + Streamlit Cloud) ficou fora do escopo (#10, ADR-009).

## 4. Limitações conhecidas

### 4.1 Cortadas do MVP (decisão de 14/12/2026, `docs/05` §4)

Eram requisitos da equipe [EQUIPE], não do PDF. As issues cortadas foram fechadas com o comentário "fora do MVP" e podem ser retomadas, exceto #10, #72 e #75, que seguem abertas com escopo reduzido.

| Item | Efeito no protótipo | Issues |
|---|---|---|
| 2FA por e-mail e recuperação de senha | login só com senha forte (scrypt) + JWT com refresh rotativo | #36, #115, #144 |
| Envio de e-mail (SMTP), outbox e cron | **o protótipo não envia e-mail.** O notificador de console registra só "código enviado", sem o código e sem o endereço. A conta criada pela web fica `pendente`; para a demonstração, `scripts/preparar_demo.py` cria contas fictícias já ativas (#229) | #32, #33 |
| Criptografia de dados pessoais (pgcrypto) e RLS | CPF e e-mail são gravados com o `CifradorDeTeste`, um embaralhamento reversível que **não é criptografia**. A busca usa HMAC-SHA256. O isolamento entre usuários é garantido pelo filtro de `usuario_id` do token no código, sem RLS | #37, #38 |
| Rate limiting | sem limite de requisições por usuário | #38 |
| Direitos do titular e retenção automática | sem telas de LGPD nem job de anonimização | #39, #74, #127 |
| Administração e curadoria por tela | usuários da equipe e serviços vêm do seed e de `config/dominio/` | #35, #73, #78 |
| Voz no chat, TTS, notificações, feedback | o áudio entra só como anexo da solicitação (RF02) | #72, #74 |
| Teste de usabilidade (SUS) e auditoria completa de acessibilidade | só o checklist básico de acessibilidade | #75, #76 |
| Deploy público | roda só localmente | #10, ADR-009 |

Por causa das duas primeiras linhas, a API recusa subir a autenticação em `preview` e `producao`: responde 503 até existirem SMTP e cifragem real. **A entrega roda no ambiente `desenvolvimento`.**

### 4.2 Limitações técnicas

- **Acervo:** só o que foi levantado em `data/acervo/gemini/`. O chat usa os documentos que têm trecho literal e, com banco, só os que o curador autorizou e não foram revogados (#282). A autorização documento a documento existe no banco, mas a tela de curadoria ficou fora do MVP (RF24, #78). Para a demonstração, `preparar_demo.py --autorizar-acervo` autoriza em lote, pela conta `equipe.demo` e com registro na auditoria, **sem leitura documento a documento** (#245). Entram só os documentos com versão ativa, não revogados e com todos os trechos conferidos: 129 de 160 em 15/12/2026. A cobertura de 100% no relatório gerencial quer dizer que cada serviço tem 3 ou mais documentos em vigor autorizados, e não que o chat responde tudo. Desde a #282, o chat lê essa autorização na hora de cada pergunta: no banco de desenvolvimento de 16/12, 147 documentos foram indexados (10 sem versão ativa ficaram de fora) e 128 estão liberados para a busca. No chat, cada documento entra só com os trechos literais, não com o texto inteiro. Perguntas sobre normas não indexadas recebem "não encontrei", e isso é intencional.
- **Índice do RAG:** com banco, o índice fica no Postgres (#282): `rag.chunk` com pgvector (HNSW, cosseno) e texto em português (GIN), presos à versão ativa de cada documento, e os vetores em `rag.embedding_cache`. Reindexar com o mesmo texto, chunker e modelo não grava nem paga nada; texto ou versão nova desativa os trechos antigos sem duplicar. A busca lê a view `rag.chunk_ativo`, que filtra no SQL o que o curador autorizou e o que foi revogado, na hora de cada pergunta. O chat e o Workflow compartilham esse índice (#217); a API o confere em segundo plano ao ligar (#244). Limite: o texto indexado ainda são os trechos literais do Gemini, não o texto integral das páginas do silver, e um trecho que a conferência do pipeline não achou no arquivo oficial entraria se o curador autorizasse o documento assim mesmo (a autorização em lote da demonstração só libera documentos com todos os trechos conferidos). Sem banco, o índice continua em memória, com todos os documentos tratados como autorizados.
- **Minuta individual:** cita as fontes do acervo encontradas para a descrição do pedido (#217). Sem fonte que responda, com a busca fora do ar ou sem `OPENAI_API_KEY`, sai um texto fixo e o pedido vai para análise humana. Se só a redação falhar ou citar fonte inexistente, o texto fixo traz o trecho da primeira fonte.
- **Retomada do Workflow:** com banco, o checkpoint fica cifrado em `app.processamento_etapa`; sem banco, em memória. A API dispara o Workflow ao criar ou complementar a solicitação e quando a equipe pede reprocessamento na mesa (`POST /v1/revisao/{protocolo}/reprocessamento`, #256): um pedido em `erro_processamento` volta a `em_processamento` e o Workflow roda de novo numa rodada nova, sem duplicar a solicitação nem as versões anteriores. **Ao ligar, a API retoma** em segundo plano as solicitações paradas em `recebida` ou `em_processamento` (#244, #312), do último checkpoint: na conferência da banca 2, a API foi derrubada com `kill -9` no meio de um processamento e, ao religar, terminou o pedido reaproveitando a extração, com um dicionário só. Depois de uma queda brusca, a trava da execução que morreu precisa vencer antes, então a retomada leva até 5 min (nesse tempo o cidadão vê "Em análise"). Não há job diário: uma execução interrompida pelo limite de tempo com a API no ar continua em `em_processamento` até o próximo início da API.
- **Mesa de revisão:** a API não tem as rotas de atribuição (`PUT .../atribuicao`) e diff (`GET .../diff`) do contrato. A web calcula o diff entre duas versões por conta própria e esconde "Atribuir a mim". A rota de reprocessamento existe na API (#256), sem o campo `orientacao` (a IA ainda não recebe instrução do revisor). Na mesa, com `minuta:editar`, a web mostra "Regerar com IA" (`em_correcao`) e "Tentar processar de novo" (`erro_processamento`), sem campo de orientação (#257); depois do pedido a mesa fica em "Em processamento" com o botão "Atualizar" e a nova versão chega em segundos. Uma minuta com pedido de correção também pode ser editada na mesa, e quem editou não pode aprovar (RN10, segregação de funções).
- **Avaliação do RAG:** a fidelidade é checada por código (a citação precisa estar no texto do documento citado), não por um juiz LLM, então não detecta uma resposta que cita certo e interpreta errado. As perguntas "sem resposta" foram rotuladas pelo Gemini e podem ter erro. A política de evidência (similaridade 0,35, piso 0,30, cobertura 0,6, 2 termos) foi calibrada no gabarito com embeddings lexicais e precisa ser confirmada com os reais (`--real --calibrar`).
- **Chat:** usa o `MotorRag` determinístico, não o `agno.Agent` com ferramentas (spike #17 concluído; a troca fica para depois da entrega). O andamento dos pedidos do próprio usuário é respondido pela ferramenta `consultar_andamento` (#219), acionada por regra de código: uma frase fora dos padrões previstos vai para a busca no acervo, e o usuário pode escrever o número do protocolo. A resposta chega inteira, sem streaming token a token.
- **OCR e transcrição:** a qualidade depende do arquivo. Documentos com mais de 20 páginas sem texto geram o alerta `paginas_nao_processadas` para o revisor. Na mesa de revisão, o conteúdo de cada anexo aparece em "Dados extraídos" com o arquivo e a página, linha ou célula de origem, mas resumido: até 20 trechos de até 200 caracteres por anexo, mascarados (RF03, #281). O texto inteiro fica só no checkpoint cifrado da etapa `extrair`.
- **Duplicidades, ausências e inconsistências (RF03):** o código marca para o revisor, sem inventar nem corrigir nada: linha repetida em CSV ou XLSX (`linhas_duplicadas`), célula vazia numa coluna com cabeçalho (`valores_ausentes`), campo obrigatório que não aparece no pedido nem nos anexos (verificação `nao_atende` e pendência `CAMPO_AUSENTE`) e matrícula de um anexo diferente da informada no formulário (verificação `RN02:matricula_coerente` e alerta `matricula_divergente`; a forma sem o dígito verificador conta como igual). Só a matrícula é comparada entre fontes; outras divergências, como um endereço diferente em dois anexos, ficam para a leitura do revisor.
- **Classificação:** com baixa confiança, vale o serviço escolhido pelo cidadão, e a divergência vira alerta para o revisor.
- **Upload:** até 4 MB por arquivo, limite herdado do desenho para a Vercel.

## 5. Riscos e mitigações

| Risco | Probabilidade | Impacto | Mitigação no protótipo |
|---|---|---|---|
| Resposta inventada (alucinação) sobre a SEPLAG | média | alto | só responde com trecho do acervo e citação verificada; sem fonte, "não encontrei" e oferta de abrir solicitação. Recusa correta de 0,94 (34/36) e fidelidade de citação de 1,00 na avaliação de entrega (§2) |
| Prompt injection em documento ou mensagem | média | alto | conteúdo delimitado como não confiável, com nonce; guardrails de entrada (#181); o código, não o modelo, decide citações, transições e números |
| LLM aprovar ou publicar sozinho | baixa | alto | a máquina de estados fica em `dominio/`; o agente não tem ferramenta de aprovação; só a versão aprovada por um revisor chega ao cidadão |
| Vazamento de dado pessoal para o LLM | média | alto | `core.privacidade.mascarar()` antes de toda chamada externa (CPF, e-mail, telefone, matrícula e nomes de terceiros); logs só com metadados |
| Vazamento entre usuários | baixa | alto | `usuario_id` sempre do token, nunca do corpo; testes de isolamento; RLS seria a segunda camada (cortada, #38) |
| Dado pessoal em repouso legível | alta, se fosse produção | alto | só dados fictícios; a API bloqueia `producao` enquanto o cifrador for o de teste (#37) |
| Números errados na minuta gerencial | média | médio | o validador confere que todo número do texto existe no snapshot; se falhar, regera uma vez e depois segue com alerta para o revisor |
| API da OpenAI fora do ar ou sem cota | baixa | médio | timeout e retentativas; o chat avisa e oferece abrir solicitação; o erro conta como falha na avaliação, nunca como recusa |
| Custo acima do previsto | baixa | baixo | modelo barato por padrão, cache de embeddings, auditoria de custo por chamada |
| Acervo desatualizado (norma revogada) | média | médio | documentos revogados saem da busca; cada citação traz a data de acesso |

## 6. Logs e auditoria (RF12)

| Registro | Onde | Conteúdo |
|---|---|---|
| Log técnico | saída padrão, JSON | evento, nível, `correlation_id`; PII mascarada |
| Execução do agente | `audit.execucao_agente` | uma linha por mensagem do chat ou por execução do Workflow: etapas (passos), status e custo total. Abre como `em_andamento` e fecha no fim |
| Ferramenta acionada | `audit.chamada_ferramenta` | uma linha por chamada, inclusive a que falhou, ligada à execução: `ferramenta` (no Workflow: `extrair_arquivo` ou `transcrever_audio` por anexo e por tentativa, `buscar_acervo`, `gerar_dicionario`, `encaminhar_revisao`; no chat: `buscar_acervo` e `consultar_andamento`), `status` (`ok`, `erro`, `timeout`), `tentativa`, `latencia_ms`. `entrada` e `saida` só com metadados (etapa, rodada, ids, contagens, códigos de erro), **nunca** o texto da pergunta, do anexo, do trecho ou da minuta (#280). Falha ao gravar vai para o log e não derruba o atendimento |
| Chamada ao LLM | `audit.chamada_llm` | modelo, `prompt_versao`, tokens, custo, latência, tentativas; **sem o conteúdo** |
| Trilha de decisões | `audit.evento` (encadeada por hash; conferida por `audit.verificar_cadeia`) | quem fez o quê e quando: transições de estado, revisões, aprovações |

**Limites de execução (RF12).** No chat, até 8 chamadas de ferramenta por mensagem e 30 s (o motor atual faz 1 busca e 1 redação). No Workflow, `max_chamadas = 20` por execução e 240 s: o número conta cada tentativa de extração de anexo, a busca de fontes e a geração do dicionário. Uma solicitação com 10 anexos já faz 12 chamadas, então o teto de 8 do chat cortaria solicitações normais; os 20 deixam folga para as novas tentativas. Se estourar, a execução para como `interrompida`, e a retomada seguinte, ao ligar a API, continua dos checkpoints. Toda chamada ao LLM tem timeout por tentativa, prazo total e 2 novas tentativas com backoff e jitter; respeita o `Retry-After` do servidor e não retenta 429 de cota esgotada.

Exemplos de execução estão em `docs/evidencias/`.

## 7. Próximos passos (depois da entrega)

1. Cifragem real com pgcrypto, RLS e rate limiting (#37, #38): pré-requisito para qualquer uso fora do ambiente de desenvolvimento.
2. SMTP, 2FA e recuperação de senha (#32, #36).
3. Deploy (#10) e teste de usabilidade com SUS (#76).
4. `MotorAgno` no chat, com streaming (spike #17), e job diário de retomada do Workflow (execuções interrompidas em `em_processamento`).
5. Rodar a avaliação real com o gabarito completo (`python scripts/avaliar.py --real --postgres --calibrar`) e registrar os números em `docs/evidencias/avaliacao/`; conferir por uma pessoa uma amostra das respostas (não há juiz LLM).
