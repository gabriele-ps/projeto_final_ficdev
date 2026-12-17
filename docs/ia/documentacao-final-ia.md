# Documentação final: Inteligência Artificial (#64)

> Situação na versão de entrega (17/12/2026). Os números de entrega da avaliação são os da rodada real com o gabarito completo de 91 perguntas (§4); a rodada de 20 perguntas de 14/12 ficou como histórico da calibração do prompt. Os exemplos de respostas e minutas ficam em `docs/evidencias/exemplos/` e são gerados por `python scripts/gerar_exemplos_ia.py`, com `OPENAI_API_KEY` no ambiente. O ensaio sem custo é `--falso --destino <pasta>`.

## 1. Visão geral

O Assistente Inteligente SEPLAG-MT usa IA em quatro pontos, sempre com **revisão humana** antes de qualquer resposta oficial:

| Ponto | O que a IA faz | O que a IA **não** faz |
|---|---|---|
| Chat (RF06, RF16) | responde dúvidas só com o acervo, com citação verificada; sem evidência, diz "não encontrei" e oferece solicitação | inventar informação institucional; responder sem fonte |
| Processamento de solicitações (RF02, RF03, RF10, RF11) | extrai dados de anexos (8 formatos e áudio), classifica o serviço, gera o `DicionarioResposta` e uma minuta | aprovar, publicar ou mudar o estado da solicitação |
| Andamento pelo chat (RF19) | mostra a situação pública dos protocolos do próprio usuário | mostrar minuta, dados internos ou protocolos de outra pessoa |
| Relatório gerencial (RF08) | redige a minuta a partir do snapshot da gold, com números conferidos por código | calcular números ou publicar o relatório |

## 2. Arquitetura

```mermaid
flowchart LR
  U[Solicitante] -->|pergunta| API[/API FastAPI #30/]
  API --> CHAT[ServicoChat]
  CHAT --> RAG[Busca híbrida<br/>vetor + texto, RRF]
  RAG --> IDX[(Chunks indexados<br/>acervo autorizado)]
  CHAT --> LLM{{ClienteLLM<br/>mascara PII, audita}}
  CHAT --> T3[consultar_andamento<br/>usuario do token]
  T3 --> DOM[Domínio<br/>ServicoSolicitacoes]
  U -->|solicitação + anexos| API
  API -->|dispara| WF[Workflow ProcessarSolicitacao<br/>Agno]
  WF --> EXT[Extratores<br/>PDF, OCR, DOCX, XLSX, CSV, JSON, áudio]
  WF --> DIC[Classificação +<br/>DicionarioResposta + minuta]
  WF -->|transicionar| ME[Máquina de estados<br/>Ator.sistema]
  ME --> REV[Mesa de revisão<br/>humano aprova]
  GOLD[(gold.snapshot_indicadores)] --> MG[Minuta gerencial<br/>+ validador de números]
  MG --> GEST[Gestor revisa]
```

### 2.1 Cliente LLM (`ia/llm`)
- Um só ponto de saída para a OpenAI: o `ClienteLLM`, com texto, saída estruturada, streaming e embeddings.
- **Mascara CPF, e-mail e telefone** antes de qualquer envio. O acervo público entra como `TrechoAcervo`, sem mascarar.
- Conteúdo não confiável (documentos, anexos, mensagens) vai delimitado por `delimitar_nao_confiavel`, com nonce. O modelo é instruído a nunca seguir instruções vindas dali.
- Usa timeout, retentativa com backoff e prazo total de 60 s por chamada.
- Cada chamada gera um `RegistroExecucao` (modelo, `prompt_versao`, tokens, custo, latência e sucesso), **sem conteúdo**. Custo desconhecido fica `None`, nunca zero.
- Modelos (docs/01 §3): `gpt-5.6-luna` para chat, classificação, OCR e minuta individual; `gpt-5.6-terra` para a minuta gerencial; `text-embedding-3-small` para embeddings; `gpt-4o-mini-transcribe` para transcrição, com `whisper-1` de reserva.
- Nos testes, o `ClienteFalso` substitui o real: nenhum teste unitário chama a rede.

### 2.2 RAG (`ia/rag`)
- **Acervo:** os lotes do Gemini (`data/acervo/gemini`), só com os documentos **autorizados**, montados com os trechos literais.
- **Chunking estrutural:** quebra por artigo, parágrafo, inciso e seção, com sobreposição.
- **Indexação idempotente** pela chave `(sha256, chunker, modelo, autorizado, revogado, vigente)`, com cache de embeddings por trecho. Quando a curadoria revoga ou desautoriza uma fonte, ela sai da busca na reindexação seguinte, sem recalcular embeddings.
- **Busca híbrida:** similaridade de vetores mais cobertura de termos em português, com fusão RRF. Filtra por autorização, vigência (RN07) e serviço (as tags do chat).
- **"Não encontrei"**, nesta ordem:
  - abaixo do limiar de similaridade ou de cobertura, sem nem chamar o modelo;
  - se o modelo responder `NAO_ENCONTREI`;
  - se o modelo não citar, ou citar um `[n]` que não existe.

  A decisão é do código (RN06).

### 2.3 Serviço de chat (`ia/agente`)
- Identidade fixa (RN13): a pergunta "quem é você?" recebe a apresentação de assistente de IA, protótipo acadêmico e não canal oficial.
- Memória: resumo mais as últimas 6 mensagens, mascarados, marcados como "não é fonte". O título da conversa é gerado na 1ª mensagem.
- **Motor plugável (ADR-003):** o `MotorRag` é determinístico (1 busca e 1 redação) e é o do MVP. Um `MotorAgno` com as ferramentas T1 a T3 entra pela mesma interface.

### 2.4 Processamento de solicitações (`ia/extracao`, `ia/solicitacao`, `ia/workflow`)
- **Extratores (T4/T5):**
  - Formatos: PDF textual (`pymupdf`), PDF digitalizado e imagens (OCR por visão, até 20 páginas), DOCX (XML direto, sem biblioteca nova), XLSX (`openpyxl`), CSV (`pandas`), JSON, TXT e áudio (transcrição).
  - Todo valor guarda a origem (anexo, página, linha ou célula).
  - Uma falha vira um `ErroExtracao` tipado (`ARQUIVO_INVALIDO`, `TEMPO_ESGOTADO` ou `FALHA_EXTERNA`) e nunca derruba o serviço.
  - Limites: 4 MiB por anexo, 200 mil caracteres e proteção contra zip bomb.
- **Classificação SEP01–SEP10:** pelo LLM, com o texto delimitado. Se o LLM falhar, cai em palavras-chave. Divergir do serviço escolhido pelo usuário gera o alerta interno `classificacao_divergente`.
- **`DicionarioResposta` v1 (#94):**
  - campos extraídos, com prioridade formulário > dado estruturado > texto livre;
  - pendências (`CAMPO_AUSENTE`, `DOC_ILEGIVEL`, `DESCRICAO_INSUFICIENTE` e a interna `FUNDAMENTACAO_INSUFICIENTE`);
  - fontes do acervo;
  - minuta em linguagem simples. Se a minuta citar uma fonte inexistente, é trocada por um modelo determinístico. Se não citar nenhuma, o pedido vai para análise humana, sem fontes.
- **Workflow `ProcessarSolicitacao` (Agno):**
  - Etapas: `extrair` → `gerar_dicionario` → `encaminhar`, com checkpoint cifrado em `app.processamento_etapa`.
  - Limites: prazo de 240 s e até 20 chamadas, com novas tentativas só em falha transitória.
  - Toda transição pede ao domínio pela `PortaSolicitacao`. Sem banco, o checkpoint fica em memória.

### 2.5 Ferramenta `consultar_andamento` (T3)
- O usuário é sempre o do token. Protocolo de outra pessoa e protocolo inexistente recebem o mesmo `NAO_ENCONTRADO`.
- Mostra só a situação pública (ADR-006), sem minuta nem dados internos, e com o texto mascarado.
- O chat da API usa a T3 quando a mensagem traz um protocolo ou pergunta pelos pedidos da própria pessoa (#219). A decisão e o texto são do código, sem LLM.
- Barreira G2: o protocolo precisa ter sido citado pelo usuário. O limite é de 3 consultas por mensagem, contra enumeração.

### 2.6 Minuta gerencial (`ia/relatorio`)
- A única entrada é o `gold.snapshot_indicadores` (#112).
- Seções fixas: Resumo, Indicadores, Tendências observáveis, Pendências e Limitações dos dados. Os Metadados são escritos por código: `versao_dados` (o mesmo do painel), modelo e prompt.
- **Validador de números (§8.4):** todo número do texto precisa existir no snapshot, com tolerância de arredondamento. Os números de `definicao`, `versao_dados` e `gerado_em` não valem. Se falhar, a minuta é regerada uma vez; se persistir, segue com o alerta `numero_fora_do_snapshot`.

## 3. Prompts versionados

Ficam em `src/seplag_ia/ia/prompts/<nome>@<versão>.md`, com cabeçalho YAML restrito e placeholders `{{var}}`. O carregador recusa cabeçalho desconhecido e prompt acima de 256 KB. A `prompt_versao` vai para cada `RegistroExecucao` e para os metadados do dicionário e do relatório. Mudar o texto de um prompt mesclado exige nova versão (veja `docs/ia/prompts.md`).

| Prompt | Uso | Modelo |
|---|---|---|
| `persona_assistente@0.1.0` | identidade e regras do assistente | luna |
| `rag_resposta@0.2.0` | redação direta ou parcial com citação `[n]` e o que a fonte não cobre, ou `NAO_ENCONTREI` | luna |
| `titulo_conversa@0.1.0` | título da conversa (até 60 caracteres) | luna |
| `resumo_conversa@0.1.0` | resumo da memória (mascarado) | luna |
| `ocr_documento@0.1.0` | OCR por visão de página ou imagem | luna |
| `classificacao_solicitacao@0.1.0` | serviço SEP01–SEP10 e confiança (saída estruturada) | luna |
| `minuta_individual@0.1.0` | minuta em linguagem simples, com as pendências | luna |
| `minuta_gerencial@0.1.0` | relatório gerencial em 5 seções | terra |

## 4. Avaliação

Escopo reduzido do MVP (docs/05 §3), em `docs/ia/avaliacao.md`:
- **Resultado de entrega (16/12/2026):** gabarito completo (`tests/eval/gabarito.json`, 91 perguntas: 55 com resposta no acervo, 22 sem resposta e 14 fora do escopo), modo real no Postgres, política de evidência v2: hit@5 **0,95** (52/55), fidelidade de citação **1,00** (51/51), recusa correta **0,94** (34/36), recusa indevida 0,11 (6/55), 0 erros técnicos; latência mediana de 1,9 s. Evidência: `docs/evidencias/avaliacao/2026-12-16-completo-real-postgres-v2.md`. A tabela abaixo é a rodada de calibração do prompt, com o gabarito reduzido.
- **Gabarito:** `tests/eval/gabarito_reduzido.json`, com 20 perguntas, 2 por serviço SEP01–SEP10. Uma tem resposta no acervo e a outra não. Ele é gerado das `perguntas_exemplo` do Gemini, e um teste garante que continua igual ao acervo.
- **Métricas** (numerador/denominador; nulo quando o denominador é zero):

| Métrica | Meta | Resultado real, prompt 0.2.0 | Atingiu | Antes, prompt 0.1.0 |
|---|---|---|---|---|
| hit@5 | ≥ 0,85 | 0,90 (9/10) | sim | 0,90 (9/10) |
| Fidelidade de citação | ≥ 0,90 | 1,00 (8/8) | sim | 1,00 (6/6) |
| Recusa correta | ≥ 0,90 | 1,00 (10/10) | sim | 1,00 (10/10) |
| Recusa indevida (informativa) | — | 0,20 (2/10) | — | 0,40 (4/10) |
| Erros técnicos (contam como falha) | — | 0 (0/20) | — | 0 (0/20) |

- **Leitura dos números:** as duas rodadas reais de 14/12/2026 (`gpt-5.6-luna` e `text-embedding-3-small`, mesmo gabarito e mesmo limiar) batem as três metas, sem erro técnico. A primeira, com `rag_resposta@0.1.0`, recusou 4 das 10 perguntas que têm resposta no acervo, embora o documento esperado estivesse entre os recuperados. O prompt foi calibrado para `rag_resposta@0.2.0`, que responde de forma direta ou parcial, sempre citando e dizendo o que a fonte não cobre. A recusa indevida caiu para 2/10, sem perder recusa correta nem fidelidade. As 2 que restam (SEP01-Q1 e SEP06-Q1) vêm de fontes específicas demais para a pergunta, e o sistema continua errando para o lado seguro. Evidências: `docs/evidencias/avaliacao/2026-12-14-real-v0.2.0.md` (atual) e `2026-12-14-real.md` (0.1.0), com os `.json`.
- **Execução:** `python scripts/avaliar.py --real`, que grava `docs/evidencias/avaliacao/<data>-real.md`. O modo falso (sem rede) só prova o encanamento e roda no CI.
- **Testes:** cada módulo de IA tem testes unitários sem rede (`ClienteFalso`), com cobertura ≥ 80% em `ia/` (a maioria acima de 95%).

## 5. Custos e auditoria

- Cada chamada registra tokens de entrada, saída e cache, além do custo, pela tabela de preços conferida em 13/12/2026 e versionada no registro. Também registra a latência e o tempo até o primeiro token.
- A linha de `audit.execucao_agente` junta as chamadas de uma execução (`consolidar_execucao`), com etapas, status e custo total.
- Os embeddings ficam em cache por trecho, então reindexar não gasta de novo. A mudança só de curadoria não recalcula nada.
- _A preencher após a demo:_ custo médio por mensagem de chat, por solicitação processada e por minuta gerencial.

## 6. Limites conhecidos

- **Acervo:** só o que o Gemini levantou e a curadoria autorizou. Muitos documentos entram só com os trechos literais, não com o texto integral. Perguntas sobre prazos e valores exatos de normas não indexadas recebem "não encontrei", e isso é intencional.
- **RAG em memória no MVP:** a persistência em `rag.chunk` (Postgres) está na #152.
- **Streaming:** o chat devolve a resposta inteira, e a API envia num só `delta`.
- **Agno:** o chat usa o `MotorRag` determinístico. O `MotorAgno`, com as ferramentas registradas, fica para depois do adaptador de custo e auditoria (#17).
- **OCR e transcrição:** a qualidade depende do arquivo. Uma página sem texto além do limite de 20 gera o alerta `paginas_nao_processadas`.
- **Classificação:** com baixa confiança, o serviço escolhido pelo usuário prevalece, e a divergência só vira alerta para o revisor.
- **Avaliação reduzida:** 20 perguntas não bastam para conclusões estatísticas. Servem para detectar regressão.

## 7. LGPD e segurança

- **Minimização:** só vai ao LLM o necessário. CPF, e-mail e telefone são mascarados no cliente antes do envio (mensagens, memória, títulos, resumos e embeddings).
- **Dados fictícios** em todos os testes, demos e gabaritos.
- **Logs sem conteúdo:** os registros têm só metadados, e os erros carregam só o tipo (`ErroLLM.tipo`, `ErroExtracao.codigo`).
- **Prompt injection:** documentos, anexos e mensagens são delimitados como não confiáveis. O código, não o modelo, decide citações, recusas, transições e números.
- **Isolamento por usuário:** a T3 usa o usuário do token e o filtro de dono do domínio. O Workflow só lê os anexos da própria solicitação.
- **Revisão humana obrigatória:** nenhuma minuta (individual ou gerencial) chega ao solicitante ou é publicada sem aprovação de uma pessoa. A pendência `FUNDAMENTACAO_INSUFICIENTE` e os alertas internos nunca aparecem para o solicitante.
- **Fontes:** só documentos autorizados. Os revogados saem da busca, a menos que sejam pedidos explicitamente.
- **Segredos:** a `OPENAI_API_KEY` fica só no ambiente. O `scripts/verificar_segredos.py` roda no pre-commit e no CI.

## 8. Referências

`docs/ia/guia-integracao.md` · `docs/ia/roteiro-demo.md` · `docs/ia/avaliacao.md` · `docs/ia/ferramentas.md` (#147) · `docs/ia/contrato-dicionario-resposta.md` · `docs/ia/cliente-llm.md` · `docs/ia/prompts.md` · ADR-003 (Agno) · ADR-006 (situação pública) · ADR-007 (pendências).
