# Contrato das ferramentas do agente e dos serviços de chat, Workflow e relatório

| | |
|---|---|
| **Versão do contrato** | **1.0** (13/12/2026) |
| **Provedor** | Squad IA (`src/seplag_ia/ia/`) |
| **Consumidor principal** | Squad Núcleo: a API chama o serviço de chat, o Workflow `ProcessarSolicitacao` e o serviço de relatório; o job diário chama a retomada |
| **Consumidores indiretos** | Squad Experiência (eventos do chat, via `contracts/openapi.yaml`); Squad Dados (tabelas `rag`, `audit`, checkpoints) |
| **Issue** | #15 (RF10, RF11). Implementação nas issues #52–#60 |
| **Fontes da verdade** | `docs/01-requisitos-e-regras.md`, `docs/02-arquitetura-e-fluxogramas.md` §7–§9 e §15, `docs/adr/ADR-003-agente-agno.md`, `contracts/openapi.yaml` 1.2.0 |

Este documento é o contrato listado em `docs/03-git-e-coordenacao.md` §5 ("Ferramentas do agente: `docs/ia/ferramentas.md`, dono IA, consumidor Núcleo"). Ele define a **interface Python** entre a IA e o resto do sistema. A interface HTTP continua sendo a do `contracts/openapi.yaml`; quando este documento cita um schema do OpenAPI (`EventoChat`, `Citacao`, `Problema`...), vale o que está lá.

**Convenção de marcação.** O que vem de uma fonte da verdade está citado com a referência (ex.: "docs/02 §9"). O que a fonte não define e este contrato propõe está marcado **[proposta v1]**. Uma proposta vale como contrato da v1 até o Núcleo responder às perguntas da §10.

**Nomes "T1–T6".** Neste documento, T1–T12 são sempre **ferramentas**. As tabelas do dashboard de `docs/01` §8.2 (também chamadas T1–T6) aparecem aqui como "tabelas do dashboard T1–T6 (docs/01 §8.2)".

---

## 1. Escopo, versão e evolução

**Dentro do escopo:**
- as 12 ferramentas T1–T12 de docs/02 §9 (entrada, saída, erros e regras);
- o serviço de chat consumido por `POST /v1/conversas/{conversa_id}/mensagens` (`mensagens_enviar`);
- o Workflow `ProcessarSolicitacao`, consumido pela criação, complementação e reprocessamento de solicitações e pela tarefa `retomar_processamento` do job diário;
- o serviço de relatório consumido por `POST /v1/relatorios` (`relatorios_gerar`) e `.../regeracao`;
- os serviços auxiliares de áudio (`/v1/audio/transcricao`, `/v1/audio/sintese`) e de eliminação de dados (RF25).

**Fora do escopo:** rotas HTTP, RBAC das rotas, persistência de `app.*` (Núcleo); views gold e ingestão do acervo (Dados); telas (Experiência). O `DicionarioResposta` v1 tem contrato próprio: `seplag_ia.dominio.contratos.DicionarioResposta` e `contracts/schemas/dicionario_resposta.v1.json` (PR #94, issue #82, ainda não mergeado). Este documento só o referencia.

**Versão.** Cada módulo público expõe `VERSAO_CONTRATO_FERRAMENTAS = "1.0"` **[proposta v1]**. O número segue `MAJOR.MINOR`:
- **compatível (sobe o MINOR):** nova ferramenta; novo campo **opcional** de entrada com padrão; novo campo na saída; novo código de erro que o consumidor trata pelo caso genérico (`FALHA_EXTERNA`).
- **incompatível (sobe para v2):** remover ou renomear ferramenta, campo ou código de erro; tornar campo obrigatório; mudar tipo, limite para menos ou semântica; mudar a sequência de eventos do chat.
- **Exceção até o fim da F2:** ajustes que vierem das **respostas às perguntas da §10** sobem só o MINOR (1.x), mesmo que mudem uma proposta marcada **[proposta v1]**. As propostas existem justamente para serem confirmadas ou trocadas. Depois da F2, vale só a regra acima.

Toda mudança vai em PR próprio com label `contrato`, marcando o `squad:nucleo`, e é mergeada **antes** da implementação (docs/03 §5). Mudança incompatível também exige aviso na issue de status.

---

## 2. Princípios comuns a todas as ferramentas

### 2.1 Forma

- Cada ferramenta é **uma função Python** num módulo próprio em `seplag_ia.ia.agente.ferramentas` **[proposta v1]**, com docstring de contrato (entrada, saída, erros) e teste unitário independente, sem chamada real ao LLM (CONTRIBUTING.md §3).
- Entrada e saída são modelos **Pydantic v2** com `extra="forbid"` e `hide_input_in_errors=True` (mesmo padrão de `dominio.contratos`, para que nenhum valor apareça em mensagens de erro e logs).
- **Usam LLM:** T1 (só o embedding da consulta), T4 (visão do `gpt-5.6-luna`, só em PDF digitalizado e imagem), T5 (STT), T6, a função interna `extrair_campos`, T9 e T11. **São só código, sem LLM:** T2, T3, T7, T8, T10 e T12.
- Toda chamada a LLM passa pelo `ClienteLLM` de `seplag_ia.ia.llm` (PR #103, issue #16), que registra modelo, versão do prompt, tokens, custo e latência (`RegistroExecucao`). Prompts são versionados (`nome@semver`, `seplag_ia.ia.prompts.carregar_prompt`).
- Os modelos de saída guardam **texto cru**. A delimitação de conteúdo não confiável é feita só no adaptador que monta o prompt (§2.6).

Assinatura padrão **[proposta v1]**:

```python
def nome_da_ferramenta(
    entrada: EntradaX,  # só o que o LLM (ou a etapa do Workflow) informa
    *,
    contexto: ContextoExecucao,  # montado pela IA, nunca visível ao LLM
    deps: Dependencias,  # repositórios, ClienteLLM, relógio (injetáveis nos testes)
) -> SaidaX: ...  # ou levanta ErroFerramenta
```

### 2.2 Contexto (injetado, nunca vindo do LLM) **[proposta v1]**

São dois objetos. A API ou o job passam o `ContextoRequisicao`. A IA monta o `ContextoExecucao` a partir dele, acrescentando o que só ela conhece.

```python
class ContextoRequisicao(BaseModel):  # frozen; montado pela API ou pelo job
    correlation_id: UUID | None  # X-Correlation-ID (RNF-QUA-05)
    usuario_id: UUID | None  # "sub" do token; None no job (ator sistema)
    permissoes: frozenset[Permissao]  # efetivas do usuário (dominio.permissoes); vazio no job
    prazo_final: datetime  # instante-limite (UTC), ver §2.4


class ContextoExecucao(BaseModel):  # frozen; montado pela IA
    requisicao: ContextoRequisicao
    execucao_id: UUID  # gerado pela IA; = audit.execucao_agente.id
    origem: Literal["chat", "workflow", "relatorio"]
    conversa_id: UUID | None = None  # só no chat
    solicitacao_id: UUID | None = None  # só no workflow
    rodada: int | None = None  # só no workflow (§8.4)
```

Regras:
1. `usuario_id`, `permissoes`, `conversa_id` e `solicitacao_id` vêm **do token ou do registro no banco**. Nenhuma ferramenta aceita esses valores como argumento do LLM. O LLM não escolhe usuário, conversa nem solicitação (RNF-SEG-09).
2. No Agno, o esquema de ferramenta mostrado ao modelo contém **só** os campos de `EntradaX`. O contexto e as dependências são ligados por fechamento (*closure*) ao registrar a ferramenta no `Agent`. O mecanismo exato do Agno é confirmado no spike #17.
3. **No chat**, a IA reduz `permissoes` a `{chat:usar, solicitacao:propria}`, quaisquer que sejam os papéis do usuário. Um revisor ou gestor no chat age como solicitante e só lê os próprios dados (RN11; docs/02 §9, "fora do alcance do agente").

### 2.3 Barreira de argumentos (guardrail G2)

Toda ferramenta valida a entrada **antes** de executar, em duas camadas:
1. **Estrutural (Pydantic):** tipo, enum, tamanho, padrão. Falha → `ARGUMENTO_INVALIDO`.
2. **Fundamento (barreira de argumentos sem fundamento, Desafio 01):** um argumento que identifica um recurso precisa ter origem verificável no contexto, e não só na "imaginação" do modelo. As regras de cada ferramenta estão nas seções T1–T12 (ex.: T3 só aceita protocolo que apareça em mensagem do próprio usuário nesta conversa). Falha → `ARGUMENTO_INVALIDO` com `motivo="sem_fundamento"`.

### 2.4 Limites

| Limite | Valor | Fonte |
|---|---|---|
| Chamadas de ferramenta por mensagem do chat | **8** (a 9ª não executa: `LIMITE_EXCEDIDO`) | RF12, ADR-003, docs/02 §9 |
| Chamadas paralelas de ferramenta no chat | desligadas | ADR-003 |
| Tempo total de uma mensagem do chat | **30 s** (do recebimento ao evento `fim`) | ADR-003, docs/02 §9 |
| Novas tentativas em falha transitória de LLM | **2**, com backoff exponencial, **só no `ClienteLLM`** (no chat: 0, ver abaixo) | RF12, ADR-003, PR #103 |
| Tempo de uma invocação do Workflow | 240 s **[proposta v1]**, com folga sobre os 300 s da Vercel Hobby | ADR-002, ADR-003 |
| Tempo de uma geração de relatório | 200 s **[proposta v1]** | ADR-002 |
| Primeiro token do chat | ≤ 3 s; resposta completa p95 ≤ 12 s | RNF-UX-07 |
| Custo | ≤ US$ 0,005 por pergunta; ≤ US$ 0,03 por solicitação | RNF-QUA-04 |

**Uma camada só de retentativa [proposta v1].** Quem retenta erro transitório de LLM (conexão, timeout, 429, 5xx) é o `ClienteLLM` (`tentativas_extras`, padrão 2, backoff de 0,5 s e 1 s, PR #103). Ferramentas e Workflow **não** retentam erro de LLM: quando o `ErroLLM` chega até eles, as tentativas já se esgotaram. No chat, o cliente é usado com `tentativas_extras=0` e com timeout limitado ao tempo que resta até `prazo_final`, porque 3 tentativas de 30 s não cabem em 30 s (D15, D19). Hoje o timeout é da configuração do cliente (`LLM_TIMEOUT_S`); o ajuste por chamada é feito na #54 (`prazo_total_s`, adiado para a #54 em `docs/ia/cliente-llm.md` do PR #103).

`prazo_final` é o instante-limite da execução. Cada ferramenta usa como tempo máximo o **menor** entre o próprio timeout (seções T1–T12) e o tempo que resta até `prazo_final`. Se estourar → `TEMPO_ESGOTADO`.

### 2.5 Idempotência

- Ferramentas de leitura (T1, T2, T3, T10) não têm efeito colateral.
- Ferramentas com custo de LLM ou de processamento (T4, T5, T6, `extrair_campos`, T9, T11) são idempotentes por **chave de entrada**: `sha256` do arquivo + versão do extrator (T4, T5), ou hash da entrada mascarada + `prompt_versao` (demais). No Workflow, o resultado fica no checkpoint (§8.4) e não é recalculado na retomada.
- T12 é idempotente pelo estado (§T12).

### 2.6 Conteúdo não confiável (RNF-SEG-08)

Todo texto vindo de documento do acervo, anexo, transcrição, mensagem de usuário, orientação de revisor ou gestor, pendência e linha do tempo é **dado**, nunca instrução. Ao entrar num prompt, ele vai delimitado:

```text
<documento_nao_confiavel origem="acervo|anexo|transcricao|mensagem|orientacao|sistema" ref="chunk_id ou anexo_id">
...texto...
</documento_nao_confiavel>
```

- **Onde se delimita:** só no adaptador que monta o prompt (o que converte a saída de ferramenta no JSON que vai ao modelo, e os montadores de prompt de T6, `extrair_campos`, T9 e T11). Os modelos Pydantic, o checkpoint e o banco guardam o **texto cru** **[proposta v1]**.
- **Neutralização:** no mesmo adaptador, qualquer `<documento_nao_confiavel` ou `</documento_nao_confiavel` que já esteja dentro do texto é neutralizado (`<` → `&lt;`) antes de delimitar, para que o conteúdo não "feche" o delimitador **[proposta v1]**.
- Os prompts (`seplag_ia.ia.prompts`) dizem que o conteúdo delimitado é dado.
- O detector de injeção (issue #55) roda sobre esse conteúdo. Achado em anexo vira o alerta `possivel_injecao_prompt` no dicionário, para o revisor (RNF-SEG-08). Achado na mensagem do chat bloqueia a resposta (G1, §7.6).

### 2.7 Dados pessoais

- **Quem mascara:** a IA. Todo **texto** passa por `seplag_ia.core.privacidade.mascarar()` **antes** de qualquer chamada ao LLM ou ao embedding (RNF-LGPD-03, CONTRIBUTING.md regra 3). O `ClienteLLM` não mascara: quem chama é que mascara (doc do PR #103). Isso vale também para pendências, `descricao_publica` da linha do tempo, orientações e resumos.
- **Exceção: imagem e áudio.** O OCR por visão (T4) e a transcrição (T5) mandam o **arquivo** ao modelo, e não há como mascarar uma imagem ou um áudio antes. O texto que voltar é mascarado antes de qualquer chamada de LLM seguinte. Risco aceito porque todos os dados do projeto são fictícios (RNF-LGPD-01); ver D16.
- `mascarar()` cobre CPF, e-mail, telefone, matrícula (depois do rótulo "matrícula"/"mat.") e nomes de terceiros (depois de um marcador como "Sr.", "servidor", "meu chefe"). Os limites estão na docstring de `core/privacidade.py` (#107, resolve a D12).
- Saídas de ferramenta que voltam ao LLM nunca trazem CPF, e-mail, telefone ou nome do solicitante, nem nome de servidor.

### 2.8 Auditoria (RF12)

Tabelas do PR #86 (`V202612121804__dados_auditoria.sql`, ainda em revisão):

| Tabela | Quem grava | O que grava | O que **nunca** grava |
|---|---|---|---|
| `audit.execucao_agente` | IA, **1 linha por invocação**: uma mensagem do chat, uma invocação do Workflow, uma geração de relatório | `alvo` (`mensagem`, `solicitacao`, `relatorio`), `alvo_id`, `status` (`em_andamento` → `concluida`/`erro`), `passos` (chamadas de ferramenta no chat; etapas executadas no Workflow), `custo_usd`, `erro` (só o código), `correlation_id` | texto de prompt, resposta ou documento |
| `audit.chamada_ferramenta` | IA, 1 linha por chamada (inclusive a que falhou) | `ferramenta`, `entrada` (argumentos mascarados; no Workflow inclui `rodada` e `etapa`; textos longos viram tamanho + hash), `saida` (resumo: ids, contagens, scores; em erro `{"erro": "<CODIGO>"}`), `status`, `tentativa`, `latencia_ms` | texto de anexo, texto de chunk, minuta |
| `audit.chamada_llm` | `ClienteLLM` via `RegistradorExecucao` (`RegistradorPostgres`, #100) | modelo, `prompt_versao`, tokens, custo, latência, status | conteúdo |

Uma solicitação pode ter várias invocações (retomada, rodadas novas). A rodada fica registrada em `audit.chamada_ferramenta.entrada` e em `alvo_id` + data, sem coluna própria (o PR #86 não tem) **[proposta v1]**.

Mapeamento de `status` de `audit.chamada_ferramenta` (o CHECK aceita só `ok`, `erro`, `timeout`): sucesso → `ok`; `TEMPO_ESGOTADO` (ou prazo do SDK) → `timeout`; qualquer outro código → `erro`, com o código em `saida` (D14).

**Implementação (#280).** `seplag_ia.ia.ferramentas.auditoria`: `chamar_auditada(ferramenta, chamada, entrada=..., resumir=..., tentativa=n)` executa a ferramenta e grava a linha no destino do bloco `auditando_ferramentas(registrador)`, com o `execucao_id` do bloco `na_execucao`. `ChamadaFerramenta` recusa em `entrada`/`saida` qualquer texto que não seja código ou id (LGPD). Destinos: `RegistradorFerramentasPostgres` (API com banco), `RegistradorFerramentasLog` (sem banco) e `RegistradorFerramentasMemoria` (testes). Falha ao gravar vai para o log e nunca derruba o chat nem o Workflow, como em `audit.chamada_llm`. Ligadas hoje: T1 do chat (`BuscadorAuditado` no `MotorRag`), T3 (`ConsultarAndamento`) e, no Workflow, T4/T5 por anexo e por tentativa, T1, `gerar_dicionario` (T6–T9 numa chamada) e T12 `encaminhar_revisao`. Etapa reaproveitada do checkpoint não gera linha.

### 2.9 Erros tipados

Toda ferramenta só levanta `ErroFerramenta(codigo, mensagem, **detalhes)` **[proposta v1]**, de `seplag_ia.ia.agente.ferramentas.erros`. A `mensagem` é fixa e em linguagem simples, sem o valor recebido nem dado pessoal (mesma regra de `core.erros.ErroValidacaoPublica`). Os `detalhes` só levam metadados (ex.: `campo`, `motivo`, `limite`).

| Código | Quando | Retentado? | Reação no chat (Agent) | Reação no Workflow | HTTP (quando a API repassa) |
|---|---|---|---|---|---|
| `ARGUMENTO_INVALIDO` | Falha estrutural ou barreira de fundamento (G2) | Não | O modelo recebe o erro e pode corrigir **uma vez** (conta no limite de 8). Se persistir, responde sem a ferramenta | Erro de programação: a etapa falha → `erro_processamento` | 422 |
| `NAO_ENCONTRADO` | Recurso inexistente **ou de outro usuário** (mesma resposta, sem revelar que existe) | Não | Diz que não encontrou aquele protocolo ou serviço entre os do usuário | Anexo sumido: alerta + pendência; solicitação sumida: encerra sem transição | 404 |
| `SEM_PERMISSAO` | Contexto sem a permissão exigida (defesa em profundidade; a API já checou) | Não | Mensagem genérica, sem detalhe | Não deve ocorrer (ator sistema); vira `erro_processamento` com alerta no log | 403 |
| `CONFLITO_ESTADO` | O domínio recusou a transição (`TransicaoInvalida`): a solicitação mudou de situação por outro caminho | Não | (não se aplica ao chat) | Encerra a invocação (`status="falhou"`) **sem** pedir `erro_processamento` | 409 |
| `FONTE_INSUFICIENTE` | Ferramenta que exige evidência recebeu nenhuma fonte válida (ex.: T9 pedida com `orientacao_fornecida` sem fontes) | Não | Política "não encontrei" (§7.5) | `resultado_proposto = encaminhar_humano` + alerta `fundamentacao_insuficiente` (RN06) | — |
| `LIMITE_EXCEDIDO` | Teto de chamadas, de tamanho (páginas, caracteres, itens) ou de consultas da ferramenta | Não | Para de chamar ferramentas e responde com o que já tem; sem evidência → "não encontrei" | Processa até o limite e registra alerta (ex.: `paginas_nao_processadas`) | 422 |
| `TEMPO_ESGOTADO` | Timeout da ferramenta, fim de `prazo_final` ou `ErroLLM.tipo == "APITimeoutError"` | Só no `ClienteLLM` | Antes de qualquer texto: resposta de contingência (§7.7). Depois: evento `erro` | Etapa falha → `erro_processamento` | 504 |
| `FALHA_EXTERNA` | LLM, banco ou outro serviço indisponível; caso genérico. Vem de `ErroLLM.tipo` ∈ {`APIConnectionError`, `RateLimitError`, `InternalServerError`} ou de qualquer outro tipo não listado | Só no `ClienteLLM` | Resposta de contingência com oferta de solicitação (RNF-QUA-06) | Etapa falha → `erro_processamento` | 503 |
| `SAIDA_INVALIDA` | Saída do LLM fora do esquema ou reprovada pelo guardrail de saída (G3) depois da regeração permitida. Vem de `ErroLLM.tipo` ∈ {`SaidaInvalida`, `LengthFinishReasonError`, `ContentFilterFinishReasonError`, `ValidationError`} | Não (a regeração já é a nova tentativa) | Resposta de contingência | T9: segue para revisão com alerta (§T9); T11: minuta bloqueada (§T11) | 503 |
| `ARQUIVO_INVALIDO` | Anexo ilegível, corrompido, protegido por senha ou de tipo sem extrator | Não | (não se aplica ao chat) | `situacao_extracao = erro`, alerta `anexo_ilegivel`, pendência `DOC_ILEGIVEL`; não derruba a solicitação (RF02) | 422 |

O `ErroLLM` (PR #103) só chega às ferramentas depois que o `ClienteLLM` esgotou as tentativas. Os nomes em `ErroLLM.tipo` são os das classes do SDK `openai` (`APITimeoutError` herda de `APIConnectionError`; o mapeamento confere `APITimeoutError` primeiro).

Uma falha de banco (`FALHA_EXTERNA` fora do LLM) também não é retentada dentro da invocação: no Workflow, a nova tentativa é a rotina de `erro_processamento` (§8.5).

**Como o erro chega ao LLM no chat [proposta v1].** A ferramenta nunca devolve exceção crua ao modelo. O adaptador do Agno converte o resultado em JSON:

```json
{"ok": true, "dados": { "...": "saída da ferramenta" }}
{"ok": false, "erro": {"codigo": "NAO_ENCONTRADO", "mensagem": "Não encontrei esse protocolo entre os seus."}}
```

---

## 3. Visão geral das ferramentas

| # | Ferramenta | Usa LLM? | Chamada por | Exposta ao LLM? |
|---|---|---|---|---|
| T1 | `buscar_acervo` | só embedding | chat, Workflow | sim (chat) |
| T2 | `consultar_servico` | não | chat, Workflow | sim (chat) |
| T3 | `consultar_andamento` | não | chat | sim (chat) |
| T4 | `extrair_arquivo` | só visão (PDF digitalizado e imagem) | Workflow | não |
| T5 | `transcrever_audio` | sim (STT) | Workflow | não |
| T6 | `classificar_solicitacao` | sim | Workflow | não |
| — | `extrair_campos` (interna) | sim | Workflow | não |
| T7 | `verificar_requisitos` | não | Workflow | não |
| T8 | `montar_dicionario` | não | Workflow | não |
| T9 | `gerar_minuta_individual` | sim | Workflow | não |
| T10 | `calcular_indicadores` | não | serviço de relatório | não |
| T11 | `gerar_minuta_gerencial` | sim | serviço de relatório | não |
| T12 | `encaminhar_revisao` | não | Workflow | não |

Só T1, T2 e T3 são registradas no `Agent` do chat (ADR-003). No Workflow, as etapas são **código determinístico** que chama as ferramentas: o LLM nunca escolhe qual ferramenta rodar nem os argumentos de identificação (ADR-003: "o LLM atua só em classificação, extração e redação"). docs/02 §9 desenha T10 e T11 ligadas ao Workflow ("sob demanda do gestor"). Neste contrato elas ficam no serviço de relatório (§9), porque o relatório não pertence ao processamento de uma solicitação (D10).

**Não existe** ferramenta para aprovar, reprovar, publicar, pedir correção, mudar papel, ler dados de outro usuário ou mudar estado diretamente (docs/02 §9, RNF-SEG-08). T12 só **pede** uma transição ao domínio, que a valida (§T12).

---

## 4. Ferramentas do chat (T1–T3)

### T1 `buscar_acervo`

**Propósito.** Busca híbrida no acervo autorizado (pgvector + full-text em português, fusão RRF), com filtros no SQL, para fundamentar respostas com citação (RF05).
**Chamada por:** chat (Agent) e Workflow (etapa `buscar`). **Implementação:** #53 (sobre os chunks da #52). **Atende:** RF05, RF06, RN06, RN07.

**Entrada `EntradaBuscaAcervo`:**

| Campo | Tipo | Limites | Observação |
|---|---|---|---|
| `consulta` | `str` | 3–500 caracteres | Mascarada antes do embedding. O agente pode reescrever a pergunta (docs/02 §8) |
| `servicos` | `list[CodigoServico]` | 0–3 itens, sem repetição | Vazio = sem filtro de serviço |
| `k` | `int` | 1–10, padrão 6 **[proposta v1]** | Número de trechos devolvidos |

**Saída `ResultadoBusca`:**

| Campo | Tipo | Observação |
|---|---|---|
| `trechos` | `list[TrechoRecuperado]` | Ordenados por score RRF decrescente |
| `evidencia_suficiente` | `bool` | `true` se ao menos um trecho **vigente** atinge o limiar de relevância |
| `limiar` | `float` | Limiar usado (configurável; calibrado na avaliação, #53/#61) |
| `versao_indice` | `str` | `versao_chunker` + `modelo_embedding` do índice consultado |

`TrechoRecuperado`: `chunk_id`, `documento_id`, `titulo`, `url`, `pagina` (`int | None`), `data_acesso` (`date`, America/Cuiaba), `servicos`, `revogado` (`bool`), `score` (`float`), `texto` (texto cru, até 1 500 caracteres **[proposta v1]**; o adaptador delimita com `origem="acervo"` ao montar o prompt). Os metadados são os mesmos de `Citacao` (OpenAPI) e de `dominio.contratos.Citacao`, para que a citação seja montada sem transformação.

**Regras de segurança e negócio:**
1. **Filtros no SQL, não no prompt:** só chunks com `autorizado = true`, da **versão ativa** do documento, e com o serviço pedido (quando `servicos` não está vazio). Fonte excluída ou não autorizada nunca é recuperada (RF05).
2. **Vigência (RN07):** documento revogado só volta se não houver trecho vigente para a consulta, marcado com `revogado = true` (a web mostra "norma revogada — contexto histórico"). Trecho revogado **nunca** conta para `evidencia_suficiente` e nunca fundamenta procedimento atual **[proposta v1 para a regra "só se não houver vigente"]**.
3. **Citação verificada:** cada chamada registra os `chunk_id` devolvidos no conjunto de "recuperados" da execução. O filtro de saída (G3) só aceita citação cujo `chunk_id` esteja nesse conjunto (docs/02 §8; OpenAPI `Citacao`: "pertence aos trechos recuperados").
4. **Barreira G2 [proposta v1]:** no chat, se o usuário escolheu tags (RF17), `servicos` precisa ser subconjunto das tags mais `GERAL`. O código substitui o valor do modelo pelas tags e registra o ajuste na auditoria. Sem tags, o modelo escolhe livremente dentro do enum.
5. **Conflito entre fontes (RN06):** T1 só recupera, não julga conflito. Quem detecta é o modelo que redige: T9 no Workflow (campo `conflito_fontes`) e o agente no chat, que responde "não encontrei" quando as fontes se contradizem.

**Erros:** `ARGUMENTO_INVALIDO`, `TEMPO_ESGOTADO` (timeout de 8 s **[proposta v1]**: embedding + SQL), `FALHA_EXTERNA`. Não achar nada **não é erro**: devolve `trechos = []` e `evidencia_suficiente = false`.

### T2 `consultar_servico`

**Propósito.** Dados do catálogo de um serviço: requisitos, canais e prazos (docs/02 §9). **Chamada por:** chat e Workflow (etapa `verificar`, por meio de T7). **Implementação:** #54. **Atende:** RF06, RF17, RN02, RN12.

**Entrada:** `codigo: CodigoServico` (enum `GERAL`, `SEP01`–`SEP10`).

**Saída `InformacaoServico`:** `codigo`, `nome`, `tag`, `descricao`, `tipo_atendimento`, `aceita_solicitacao_formal`, `ativo`, `requisitos_levantados` (`bool`), `campos_obrigatorios` e `anexos_obrigatorios` (lista de `RequisitoServico`), `canais_oficiais` (`nome`, `url`), `prazo_complementacao_dias`, `prazo_interno_simulacao`, `fonte_prazo` (`documento_id`, `trecho`, `url` ou `null`).

`RequisitoServico`: `nome`, `rotulo`, `tipo` (só campos), `oficial: bool`, `fonte` (`documento_id`, `trecho`, `url` ou `null`).

**Comportamento na v1 (catálogo `servicos.v1.json` atual, D21):**
- T2 ainda não lê a `fonte` nem o `parametro_interno_simulacao` de cada requisito, que entraram no catálogo com a #44, e `anexos_obrigatorios` é lista de texto. Por isso, na v1, **todo requisito sai com `oficial = false` e `fonte = null`**, e cada anexo vira `RequisitoServico(nome=<texto>, rotulo=<texto>)`.
- `requisitos_levantados` não existe no catálogo v1. Fica derivado: `false` quando as duas listas estão vazias **[proposta v1]**. Hoje o código devolve sempre `false`, o valor seguro (regra 3).
- A #44 acrescentou ao catálogo, sem quebrar a v1, `parametro_interno_simulacao` e `fonte` em cada campo, e a lista `documentos` (`nome`, `quando`, `fonte`). `requisitos_levantados` não entrou no catálogo. T2 ainda não lê esses campos.
- O carregador do catálogo (leitura e validação de `config/dominio/servicos.json` contra `contracts/schemas/servicos.v1.json`) é criado na #54 ou pelo Squad Dados, o que vier primeiro. T2 não lê o arquivo por conta própria.

**Regras (resposta do Squad IA na issue #44):**
1. Código puro, sem LLM e sem banco.
2. Item com `oficial = false` (simulação, ou qualquer item na v1) pode orientar o preenchimento, mas **nunca** é citado como requisito da SEPLAG e não vira citação. Só item com `fonte` (`documento_id` + `trecho`) é `oficial = true`.
3. `requisitos_levantados = false` → o agente diz que os requisitos daquele serviço **ainda não foram levantados**, e não "nada é exigido".
4. Prazo com `prazo_interno_simulacao = true` é dito como "prazo interno desta simulação", nunca como prazo legal (RN02).
5. `ativo = false` ou `aceita_solicitacao_formal = false` → o agente não oferece solicitação formal para aquele serviço; orienta o canal.
6. A informação do catálogo **não é fonte do acervo**: o agente não gera `Citacao` a partir dela. Para afirmar um requisito oficial, usa T1 e cita o trecho do acervo (CONTRIBUTING.md regra 4).

**Erros:** `ARGUMENTO_INVALIDO` (código fora do enum), `NAO_ENCONTRADO` (código no enum, mas ausente do catálogo), `FALHA_EXTERNA` (catálogo inválido ou ilegível). Timeout 1 s.

### T3 `consultar_andamento`

**Propósito.** Situação e linha do tempo **públicas** dos protocolos do próprio usuário (SEP10). **Chamada por:** chat. **Implementação:** #60. **Atende:** RF06, RF19, RN11.

**Entrada `EntradaAndamento`:** `protocolo: str | None` com padrão `^SEPLAG-\d{4}-\d{6}$`. `None` = listar os protocolos do usuário.

**Saída `Andamento`:**
- com protocolo: `protocolo`, `servico`, `situacao` (`SituacaoSolicitacao`), `criada_em`, `atualizada_em`, `prazo` (complementação, se houver), `linha_do_tempo` (lista de `EventoLinhaTempo` do OpenAPI: `situacao`, `situacao_anterior`, `quando`, `descricao_publica`), `pendencias` (públicas, `Pendencia` do OpenAPI), `resposta_disponivel` (`bool`, `true` só em `respondida`);
- sem protocolo: `protocolos`, com até 5 itens de `SolicitacaoResumo` (os mais recentes), e `total`.

**Regras de segurança (RN11):**
1. **Reutiliza a consulta de `solicitacoes_obter`** (a mesma do `GET /v1/solicitacoes/{protocolo}`, dono Núcleo), com `usuario_id = contexto.requisicao.usuario_id` no SQL. Protocolo de outro usuário e protocolo inexistente dão o **mesmo** `NAO_ENCONTRADO` (mesma regra do 404 do OpenAPI). Não há consulta paralela na IA.
2. **Nunca** devolve minuta, dicionário, `dados_extraidos`, verificações, alertas, nome ou id de servidor, nem a `descricao` da solicitação (pode conter dado pessoal). A resposta aprovada também não vai ao LLM: com `resposta_disponivel = true`, o agente indica a página "Minhas solicitações" **[proposta v1]**.
3. `pendencias[].descricao` e `linha_do_tempo[].descricao_publica` passam por `mascarar()` antes de ir ao LLM (§2.7).
4. **Barreira G2 [proposta v1]:** o protocolo precisa aparecer literalmente na mensagem atual ou em qualquer mensagem do usuário nesta conversa, ou na lista devolvida por uma chamada anterior sem protocolo, na mesma execução. Senão → `ARGUMENTO_INVALIDO` (`motivo="sem_fundamento"`). Isso impede o modelo de "chutar" protocolos.
5. **Anti-enumeração [proposta v1]:** no máximo 3 chamadas de T3 por mensagem; a 4ª dá `LIMITE_EXCEDIDO`.
6. Papéis de equipe não ampliam o acesso (§2.2, regra 3).

**Erros:** `ARGUMENTO_INVALIDO`, `NAO_ENCONTRADO`, `LIMITE_EXCEDIDO`, `FALHA_EXTERNA`. Timeout 3 s.

---

## 5. Ferramentas do Workflow (T4–T9, T12)

### T4 `extrair_arquivo`

**Propósito.** Texto de um anexo, por página, linha ou célula, com referência de origem (RF02, RF03). **Chamada por:** Workflow (etapa `extrair`). **Implementação:** #56. **Atende:** RF02, RF03.

**Entrada:** `anexo_id: UUID` (`app.anexo.id`). docs/02 §9 escreve `arquivo_id`. Este contrato usa o `anexo_id` do OpenAPI, porque é por ele que se confere o dono e a solicitação (D3).

**Saída `TextoExtraido`:** `anexo_id`, `sha256`, `tipo` (`TipoArquivo` do OpenAPI), `extrator` (`nome@versao`, ex.: `pymupdf@1`), `partes` (lista de `ParteExtraida`: `texto` cru, `pagina`, `linha`, `celula`, `ocr: bool`), `total_caracteres`, `alertas` (ex.: `possivel_injecao_prompt`, `paginas_nao_processadas`).

**Regras:**
1. O anexo precisa pertencer a `contexto.solicitacao_id` (no SQL). Senão → `NAO_ENCONTRADO`.
2. Extrator por formato: PDF textual (`pymupdf`), PDF digitalizado e imagem (visão do `gpt-5.6-luna`), DOCX, XLSX e CSV (`pandas`), JSON (validação). Áudio vai para T5.
3. **Stack:** ler DOCX e XLSX exige bibliotecas que **não estão** na tabela de stack de docs/01 §3 (ex.: `python-docx`; `openpyxl`, que o `pandas` usa para XLSX). A #56 precisa de uma issue `tipo:adr` aprovada antes de usá-las (CONTRIBUTING.md regra 1).
4. **Limites [proposta v1]:** até 20 páginas com OCR e 200 000 caracteres por anexo. O excedente não é processado e gera o alerta `paginas_nao_processadas` para o revisor.
5. Idempotente por `(sha256, extrator)`: o mesmo arquivo não é reprocessado (RN05: "arquivos iguais não são reprocessados").
6. Falha de leitura **não derruba** a solicitação (RF02): `ARQUIVO_INVALIDO`; o Workflow marca `situacao_extracao = erro`, cria a pendência `DOC_ILEGIVEL` e segue.
7. O texto sai **sem mascarar**, para o checkpoint e para o revisor com `solicitacao:ver_conteudo`. Quem envia o texto a um LLM (T6, `extrair_campos`, T9) mascara antes. A imagem enviada ao OCR não é mascarada (§2.7, D16).

**Erros:** `NAO_ENCONTRADO`, `ARQUIVO_INVALIDO`, `LIMITE_EXCEDIDO` (só no lote inteiro; por página vira alerta), `TEMPO_ESGOTADO` (60 s por anexo **[proposta v1]**), `FALHA_EXTERNA` (OCR).

### T5 `transcrever_audio`

**Propósito.** Transcrição de anexo de áudio da solicitação (RF02, RF18). **Chamada por:** Workflow (etapa `transcrever`). **Implementação:** #56.

**Entrada:** `anexo_id: UUID` de tipo `audio/*`. **Saída `Transcricao`:** `anexo_id`, `sha256`, `texto` (cru), `duracao_segundos`, `modelo` (`gpt-4o-mini-transcribe`; plano B `whisper-1`).

**Regras:** as mesmas de T4 para dono, idempotência por `sha256` e falha sem derrubar. O limite é o do upload (4 MB). O áudio vai ao modelo sem mascaramento (§2.7, D16). O áudio do **chat** não passa por aqui: usa o serviço auxiliar da §7.9, porque o usuário confirma o texto antes de enviar (docs/02 §8).

**Erros:** `NAO_ENCONTRADO`, `ARQUIVO_INVALIDO`, `TEMPO_ESGOTADO` (60 s **[proposta v1]**), `FALHA_EXTERNA`.

### T6 `classificar_solicitacao`

**Propósito.** Classificar o texto da solicitação em SEP01–SEP10/GERAL com confiança (RF03). **Chamada por:** Workflow (etapa `classificar`). **Implementação:** #58.

**Entrada `EntradaClassificacao`:** `texto` (descrição + textos extraídos, **mascarados**, até 20 000 caracteres), `servico_informado: CodigoServico` (o `servico` obrigatório de `SolicitacaoEntrada`).

**Saída `Classificacao`:** `servico: CodigoServico`, `confianca: float` (0–1), `alternativas` (até 2, com confiança), `fora_de_competencia: bool`, `prompt_versao`.

**Regras:**
1. Saída estruturada (`ClienteLLM.completar_estruturado`, prompt `classificacao@x.y.z`).
2. A classificação **não muda** o serviço da solicitação, que é o informado pelo solicitante. Se `servico` divergir de `servico_informado`, gera o alerta `servico_divergente`; confiança abaixo do limiar (0,6 **[proposta v1]**) gera `classificacao_baixa_confianca`. Quem decide é o revisor.
3. `fora_de_competencia = true` leva a `resultado_proposto = fora_de_competencia` (RN12), que o revisor confirma.

**Erros:** `ARGUMENTO_INVALIDO`, `SAIDA_INVALIDA`, `TEMPO_ESGOTADO` (30 s), `FALHA_EXTERNA`.

### Função interna `extrair_campos` (lacuna de T1–T12)

docs/02 §7 manda "extrair campos (saída estruturada)", mas nenhuma das ferramentas T1–T12 produz `dados_extraidos` (D6). **[proposta v1]:** função interna da etapa `classificar`, com a mesma disciplina de contrato das ferramentas e sem exposição ao LLM.

- **Entrada:** `servico`, `texto` mascarado (descrição + partes de T4/T5, cada uma com sua origem), `campos_esperados` (de T2).
- **Saída:** `dict[str, ValorExtraido]` com `Origem` (`arquivo_id`, `pagina`, `linha`, `celula`, `trecho` mascarado).
- **Regras:** só campos de `campos_esperados`; valor não encontrado **fica de fora**, nunca é inventado (RF03); CPF, e-mail e telefone ficam mascarados. Usa LLM (`completar_estruturado`, prompt `extracao_campos@x.y.z`). Implementação: #58.
- `Origem.arquivo_id` recebe o `anexo_id` (o id que a mesa de revisão usa para baixar o anexo) **[proposta v1; pergunta 9]**.

### T7 `verificar_requisitos`

**Propósito.** Verificar as regras de negócio **em código** e produzir verificações, pendências e alertas (docs/02 §7, "Regras de negócio em código"). **Chamada por:** Workflow (etapa `verificar`). **Implementação:** #58, chamando serviços de `seplag_ia.dominio` (docs/02 §9: T7 → `dominio/`). **Atende:** RN02, RN05, RN06, RN07.

**Entrada `EntradaVerificacao`:** `servico: CodigoServico`, `descricao_tamanho: int`, `campos_formulario` (`SolicitacaoEntrada.campos` mais os de complementações), `dados_extraidos` (de `extrair_campos`), `anexos` (`anexo_id`, `tipo` e `situacao_extracao` de cada um), `busca: ResultadoBusca` (saída de T1).

**Saída `ResultadoVerificacao`:** `verificacoes` (lista de `Verificacao` do contrato: `regra`, `situacao` ∈ `atende|nao_atende|nao_verificado`, `detalhe`), `pendencias` (lista de `Pendencia`, **sem** `prazo`), `alertas`.

**Códigos [proposta v1]:**

| Código | Tipo | Vai para | Quando |
|---|---|---|---|
| `CAMPO_AUSENTE` | pendência **pública** | `pendencias` | Campo obrigatório ausente |
| `DOC_AUSENTE` | pendência **pública** | `pendencias` | Anexo obrigatório ausente (só quando for possível conferir; ver RN02 abaixo) |
| `DOC_ILEGIVEL` | pendência **pública** | `pendencias` | Anexo com `situacao_extracao = erro` |
| `fundamentacao_insuficiente` | alerta **interno** | `alertas` | RN06: sem evidência no acervo |
| `conflito_fontes` | alerta **interno** | `alertas` | RN06: conflito entre fontes (vem de T9) |
| `duplicidade` | alerta **interno** | `alertas` | RN05 |
| `servico_divergente`, `classificacao_baixa_confianca` | alerta **interno** | `alertas` | T6 |
| `possivel_injecao_prompt`, `anexo_ilegivel`, `paginas_nao_processadas` | alerta **interno** | `alertas` | T4/T5 e detector |

Pendências podem ir ao solicitante (`CampoPublico.pendencias`), então **só** os três códigos públicos entram em `pendencias`. Um problema interno nunca entra lá. docs/01 RN06 fala em "pendência 'fundamentação insuficiente'"; aqui ela vira alerta interno, porque não é algo que o solicitante possa completar e porque `pendencias` é pública. Os alertas seguem o padrão `snake_case` de `dominio.contratos` (`PADRAO_IDENTIFICADOR`).

**Regras:**

| Regra | Verificação |
|---|---|
| RN02 (descrição) | ≥ 20 caracteres (`config/dominio/regras.json`, PR #99) |
| RN02 (campos) | Conferência **determinística** pela presença de cada campo obrigatório em `campos_formulario`, sem LLM. Campo ausente → `nao_atende` + `CAMPO_AUSENTE`. `dados_extraidos` só complementa o `detalhe` para o revisor; não supre um campo ausente do formulário **[proposta v1]** |
| RN02 (anexos) | **`nao_verificado` na v1**: os anexos não têm tipo de documento (nada diz que o anexo X é o "documento de identidade" exigido), então não há como conferir sem adivinhar. Detalhe: "conferência de anexos obrigatórios pelo revisor". Pergunta 3 |
| RN02 (catálogo) | `requisitos_levantados = false` → `nao_verificado`, "requisitos do serviço ainda não levantados", **sem** criar pendência. Requisito com `oficial = false` vira pendência com a descrição "exigência interna desta simulação" |
| RN05 | Mesmo solicitante + mesmo serviço + similaridade ≥ 0,85 em 30 dias (PR #99) → alerta `duplicidade`. Não bloqueia. O texto comparado é a **descrição mascarada**, decifrada na aplicação (a descrição fica cifrada em `app.solicitacao.descricao_cifrado`) ou comparada por embedding **[proposta v1]** |
| RN06 | `busca.evidencia_suficiente = false` → `nao_atende` + alerta `fundamentacao_insuficiente`. Conflito entre fontes é decidido depois, em T9/T8 |
| RN07 | Trecho revogado entre as fontes → `detalhe` "norma revogada — contexto histórico"; nunca conta como fundamento |

Sem LLM. Valor ausente **nunca é inventado** (RF03). O `prazo` da pendência fica `null`: quem fixa o prazo é o domínio, ao transicionar para `aguardando_complementacao` (pergunta 4).

**Erros:** `ARGUMENTO_INVALIDO`, `FALHA_EXTERNA` (banco, na RN05). Timeout 5 s.

### T8 `montar_dicionario`

**Propósito.** Montar o conteúdo do `DicionarioResposta` v1 (RF10). **Chamada por:** Workflow (etapas `montar` e `minuta`). **Implementação:** #58.

docs/02 §9 põe T8 antes de T9 (`gerar_minuta_individual(dicionario)`). Mas `minuta_resposta` é obrigatória e não vazia no contrato do dicionário (PR #94), e `versao` só o domínio conhece. Então a IA não consegue produzir sozinha um `DicionarioResposta` válido (D5). Por isso T8 tem duas operações **[proposta v1]**:

```python
def montar_rascunho(entrada: EntradaDicionario, *, contexto, deps) -> RascunhoDicionario
def finalizar_dicionario(rascunho: RascunhoDicionario, minuta: MinutaIndividual,
                         *, contexto, deps) -> DicionarioSemVersao
```

- `EntradaDicionario`: `protocolo`, `categoria` (= serviço informado), `dados_extraidos`, `verificacoes`, `pendencias`, `alertas`, `fontes` (lista de `Citacao` montada **só** a partir de trechos de T1, com `indice` 1..n na ordem de relevância), `fora_de_competencia` (de T6).
- `RascunhoDicionario`: os campos do `DicionarioResposta` **menos** `minuta_resposta`, `versao`, `situacao`, `revisao` e `execucao`, mais um `resultado_proposto` preliminar, calculado por código:
  1. `fora_de_competencia`, se T6 indicou (RN12);
  2. senão `complementacao_necessaria`, se alguma verificação RN02 deu `nao_atende`;
  3. senão `encaminhar_humano`, se RN06 deu `nao_atende`;
  4. senão `orientacao_fornecida`.
- `finalizar_dicionario`:
  - junta a minuta;
  - se `minuta.conflito_fontes = true`, acrescenta o alerta `conflito_fontes` e troca `resultado_proposto` por `encaminhar_humano` (RN06);
  - preenche `execucao` (`consolidar_execucao` do PR #103);
  - fixa `situacao` = destino que será pedido em T12;
  - define `campos_publicos = [protocolo, categoria, minuta_resposta, fontes]`, mais `pendencias` quando houver;
  - **não** preenche `versao` nem `revisao` (que é sempre `null`: o agente nunca a preenche).
- `DicionarioSemVersao` é o rascunho final. Quem atribui `versao`, monta o `DicionarioResposta` v1 e o valida com `DicionarioResposta.model_validate` **é o domínio**, ao gravar (via T12). Se a validação falhar ali, T12 devolve `ARGUMENTO_INVALIDO`.

**Erros:** `ARGUMENTO_INVALIDO` (ex.: citação sem `chunk_id`). Sem LLM, timeout 2 s.

### T9 `gerar_minuta_individual`

**Propósito.** Redigir a minuta em linguagem simples, com citações (RF10, RNF-UX-02). **Chamada por:** Workflow (etapa `minuta`). **Implementação:** #58.

**Entrada `EntradaMinuta`:** `rascunho: RascunhoDicionario`, `orientacao_revisor: str | None` (≤ 2 000 caracteres, de `POST .../reprocessamento`; delimitada com `origem="orientacao"` e tratada **como dado**, conforme o OpenAPI).

**Saída `MinutaIndividual`** (saída estruturada): `texto` (não vazio), `indices_citados` (lista de `int`), `conflito_fontes: bool`, `prompt_versao`, `registros` (lista de `RegistroExecucao`).

**Regras:**
1. `gpt-5.6-luna`, prompt `minuta_individual@x.y.z`. Entrada mascarada.
2. Só usa as `fontes` do rascunho. Todo `[n]` do texto precisa existir em `fontes` (G3).
3. **Conflito entre fontes (RN06):** se as fontes vigentes se contradizem, o modelo marca `conflito_fontes = true` e redige sem tomar partido. Com isso, T8 gera o alerta `conflito_fontes` e muda o resultado para `encaminhar_humano`.
4. A minuta é **proposta**: não comunica decisão ("deferido", "aprovado", "concedido") e não promete prazo que não esteja numa fonte ou marcado como simulação.
5. Com `resultado_proposto = complementacao_necessaria`, **não há chamada ao LLM**: o texto sai de um modelo fixo montado a partir das pendências públicas (determinístico e revisável), com `conflito_fontes = false` **[proposta v1]**.
6. `resultado_proposto = orientacao_fornecida` sem nenhuma fonte → `FONTE_INSUFICIENTE` (não deveria ocorrer, porque T8 já teria escolhido `encaminhar_humano`).
7. **Guardrail de saída (G3):** esquema, citações ∈ fontes, ausência de PII, escopo. Se reprovar, regera **1 vez**. Se reprovar de novo → `SAIDA_INVALIDA`. Nesse caso o Workflow **não** vai para `erro_processamento`: grava o dicionário com o alerta `minuta_reprovada_validador`, com `minuta_resposta` = "A IA não conseguiu redigir uma minuta válida; redija manualmente." e segue para a revisão humana **[proposta v1]**. Se o domínio deve impedir a aprovação dessa versão sem edição humana é a pergunta b.

**Erros:** `FONTE_INSUFICIENTE`, `SAIDA_INVALIDA`, `TEMPO_ESGOTADO` (30 s por tentativa), `FALHA_EXTERNA`.

### T12 `encaminhar_revisao`

**Propósito.** Gravar a versão do dicionário gerada pela IA e **pedir** ao domínio a transição de saída do processamento. A ferramenta **não decide**: o domínio valida tudo (docs/02 §9; ADR-003). **Chamada por:** Workflow (etapa `encaminhar`). **Implementação:** #57. **Atende:** RF10, RF11, RN08, RN10.

**Entrada `EntradaEncaminhamento`:** `dicionario: DicionarioSemVersao`, `destino: Literal["aguardando_revisao", "aguardando_complementacao"]`, `orientado_por: UUID | None`. **Nenhum argumento vem do LLM**: a solicitação é a de `contexto.solicitacao_id`. docs/02 §9 escreve `encaminhar_revisao(protocolo)`, mas o domínio (`MaquinaEstados.transicionar`) trabalha com `solicitacao_id` (D4).

**Saída `ResultadoEncaminhamento`:** `solicitacao_id`, `protocolo`, `situacao` (depois da transição), `versao_dicionario`, `ja_estava_no_destino: bool`.

**Regras:**
1. Chama um serviço de domínio que grava a nova versão em `app.dicionario_resposta` (com `origem = 'ia'`) e faz `em_processamento → destino` pela `MaquinaEstados`, com `Ator.sistema()`, `motivo` = código sem PII e `correlation_id`. O domínio atribui `versao`, monta e valida o `DicionarioResposta` v1 (§T8). Esse serviço ainda não existe. Além disso, `MaquinaEstados.transicionar` hoje abre a **própria** unidade de trabalho (`dominio/maquina_estados.py:293`, `with self._uow() as uow:`), então gravar a versão e transicionar "na mesma transação" exige mudar o domínio (D20, pergunta 2).
2. `destino` só aceita os dois valores acima. `erro_processamento` não passa por T12: quem o pede é o tratador de falhas do Workflow (§8.5), também via domínio.
3. **Idempotência:** se a solicitação já está em `destino` e a última versão tem o mesmo conteúdo (hash do dicionário sem `versao` e `execucao`), devolve `ja_estava_no_destino = true` sem gravar. Em qualquer outra situação, o domínio levanta `TransicaoInvalida`, que vira `CONFLITO_ESTADO`: a invocação termina com `status = "falhou"`, sem retentativa e **sem** pedir `erro_processamento` (a situação mudou por outro caminho e o Workflow não a "conserta").
4. **Último editor (RN10), regra do domínio:**
   - a **primeira** versão de uma solicitação, gerada pela IA, tem `editado_por = null`;
   - reprocessamento **com** orientação (`orientado_por` preenchido): `editado_por = orientado_por` (quem orientou passa a ser o último editor);
   - reprocessamento ou nova rodada **sem** orientação (`orientado_por = null`): o domínio **copia** o `editado_por` da versão anterior. A nova versão da IA mantém o último editor.
   T12 só repassa `orientado_por`. Nunca grava `null` por conta própria nem calcula o editor. Isso segue o OpenAPI (`revisao_reprocessar`: "sem `orientacao`, o último editor não muda") e o PR #86 (`app.dicionario_resposta.editado_por`).
5. Com `aguardando_complementacao`, o prazo, a gravação das pendências em `app.solicitacao.pendencias` e o e-mail na outbox são do domínio (Núcleo).

**Erros:** `ARGUMENTO_INVALIDO` (inclusive dicionário recusado na validação do domínio), `CONFLITO_ESTADO`, `NAO_ENCONTRADO`, `TEMPO_ESGOTADO` (5 s), `FALHA_EXTERNA`.

---

## 6. Ferramentas do relatório (T10–T11)

### T10 `calcular_indicadores`

**Propósito.** Snapshot JSON dos indicadores das views gold para os filtros pedidos (RF07, RF08). **Chamada por:** serviço de relatório (§9). **Implementação:** #59, sobre as views do Squad Dados. **Atende:** RF08, docs/01 §8.4.

**Entrada:** `FiltrosIndicadores` do OpenAPI (`inicio` e `fim` obrigatórios; `servicos`, `situacoes`).
**Saída `Snapshot`:** `filtros` (efetivos), `versao_dados` (SHA-256 do JSON canônico do snapshot), `gerado_em`, `indicadores` (lista de `Indicador` do OpenAPI: `codigo`, `nome`, `valor`, `unidade`, `numerador`, `denominador`, `definicao`), `visualizacoes` (gráficos G1–G6 e tabelas do dashboard T1–T6 de docs/01 §8.1–§8.2, resumidos e só com agregados).

**Regras:** SQL sobre as views `gold` (contrato de métricas em `docs/dados/metricas.md`, dono Dados); sem LLM; só dados agregados ou pseudonimizados (RNF-LGPD-08). Defesa em profundidade: exige `relatorio:gerar` em `contexto.requisicao.permissoes` (a API já checou); senão → `SEM_PERMISSAO`.

**Erros:** `ARGUMENTO_INVALIDO` (`fim < inicio`, período acima de 366 dias **[proposta v1]**), `SEM_PERMISSAO`, `TEMPO_ESGOTADO` (15 s), `FALHA_EXTERNA`.

### T11 `gerar_minuta_gerencial`

**Propósito.** Redigir a minuta do relatório gerencial **só com números do snapshot** (RF08). **Chamada por:** serviço de relatório. **Implementação:** #59. **Atende:** RF08 [PDF], docs/01 §8.4.

**Entrada:** `snapshot: Snapshot`, `orientacao_gestor: str | None` (regeração; delimitada como dado).
**Saída `MinutaGerencial`:** `texto_markdown` (seções fixas: Resumo, Indicadores, Tendências observáveis, Pendências, Limitações dos dados, Metadados), `indicadores_usados` (códigos), `alertas` (ex.: `numero_fora_do_snapshot`), `bloqueada: bool`, `modelo` (`gpt-5.6-terra`), `prompt_versao` (`minuta_gerencial@x.y.z`), `versao_dados`. São os campos do `Relatorio` do OpenAPI, mais `bloqueada`.

**Regras:**
1. A única entrada de dados do LLM é o snapshot. O prompt proíbe causalidade sem evidência e número fora do JSON.
2. **Validador em código:** extrai todo número do texto e confere com o snapshot (valores, numeradores, denominadores e metadados de período). Tolerância **[proposta v1]:** igualdade depois de arredondar o valor do snapshot para as casas decimais escritas no texto; percentuais aceitam as formas razão (0,423) e percentual (42,3 %). Números de seção e de lista não contam.
3. Se divergir, regera 1 vez. Se ainda divergir, a minuta é **bloqueada** (RF08 [PDF]: "se não existir, a minuta é bloqueada"): `bloqueada = true` e alerta `numero_fora_do_snapshot`. O gestor vê a minuta e o alerta, mas o domínio não deixa aprovar nem exportar enquanto o validador não passar sobre uma versão editada **[proposta v1]**. Isso concilia o PDF com o "segue para o gestor com aviso" de docs/01 §8.4, docs/02 §11 e do OpenAPI (D17, pergunta b).
4. Nunca publica: a aprovação é do gestor (RF09).

**Erros:** `ARGUMENTO_INVALIDO`, `TEMPO_ESGOTADO` (60 s por tentativa **[proposta v1]**), `FALHA_EXTERNA`. `SAIDA_INVALIDA` só quando o texto não tem as seções fixas depois da regeração.

---

## 7. Serviço de chat (consumido por `mensagens_enviar`)

### 7.1 Assinatura **[proposta v1]**

```python
# seplag_ia.ia.agente.assistente
class EntradaChat(BaseModel):
    conversa_id: UUID
    mensagem_usuario_id: UUID  # mensagem do usuário já gravada pela API
    mensagem_assistente_id: UUID  # gerado pela API; vai nos eventos "inicio" e "fim"
    texto: str  # 1–4000 (MensagemEntrada.texto), ORIGINAL, sem mascarar
    tags: list[CodigoServico]  # 0–3 (MensagemEntrada.tags)
    gerar_titulo: bool  # true na 1ª mensagem de conversa sem título informado
    anexos: list[AnexoChat] = []  # 0–10; só nome e tipo, nunca o conteúdo (#177), ver 7.8


class AnexoChat(BaseModel):  # [implementado] (#177)
    nome_arquivo: str  # 1–255, dado do usuário (não confiável)
    tipo: TipoArquivo  # o mesmo enum do OpenAPI


class ServicoChat:
    def responder(self, entrada: EntradaChat, requisicao: ContextoRequisicao) -> FluxoChat: ...


class FluxoChat:  # iterável de eventos, uma única vez
    def __iter__(self) -> Iterator[EventoChat]: ...

    resultado: ResultadoChat | None  # preenchido ao terminar a iteração (como FluxoTexto do PR #103)


class ResultadoChat(BaseModel):
    mensagem_assistente_id: UUID
    texto: str  # texto final, igual à concatenação dos "delta"
    citacoes: list[Citacao]
    teve_evidencia: bool
    oferta_solicitacao: bool
    servico_sugerido: CodigoServico | None
    bloqueada_por_guardrail: bool
    titulo_sugerido: str | None  # 1–60 caracteres, só se gerar_titulo
    resumo_atualizado: str | None  # novo resumo, JÁ MASCARADO, quando recalculado (7.4)
    execucao_id: UUID
    erro: ErroChat | None  # preenchido quando o fluxo terminou com "erro"
    resposta_do_sistema: bool = False  # andamento ou apresentação, sem acervo; só é gravada (#222)
```

A API passa o `ContextoRequisicao` com `usuario_id` do token, `correlation_id` e `prazo_final = agora + 30 s`. A IA monta o `ContextoExecucao` (`origem="chat"`, `conversa_id`, `execucao_id`) e reduz as permissões a `{chat:usar, solicitacao:propria}` (§2.2).

`EventoChat` é a união dos modelos Pydantic `EventoChatInicio`, `EventoChatDelta`, `EventoChatCitacoes`, `EventoChatFim` e `EventoChatErro`, **idênticos** aos schemas do OpenAPI (variantes fechadas, `tipo` como discriminador). A API serializa cada evento como `event: <tipo>` + `data: <json>`. Com `Accept: application/json`, a API consome o mesmo fluxo e devolve `RespostaAssistente`, montada a partir de `ResultadoChat`.

**Desconexão do cliente.** Se a API parar de iterar (cliente desconectou; o gerador recebe `GeneratorExit`), o serviço fecha o stream do LLM, grava `audit.execucao_agente.status = erro` com `erro = "CLIENTE_DESCONECTOU"` e deixa `resultado = None`. Com `resultado = None`, a API não grava a mensagem do assistente.

### 7.2 Sequência de eventos (contrato com o OpenAPI)

```text
inicio(mensagem_id) → delta(texto)* → citacoes(lista, possivelmente vazia) → fim(...)
inicio(mensagem_id) → delta(texto)* → erro(problema)        # falha depois do início
```

1. `inicio` é sempre o primeiro evento e traz `mensagem_assistente_id`.
2. `citacoes` é **sempre** emitido antes de `fim`, mesmo com lista vazia **[proposta v1]**, para o cliente não precisar tratar a ausência.
3. `fim` traz `mensagem_id`, `teve_evidencia`, `oferta_solicitacao`, `servico_sugerido` e `bloqueada_por_guardrail`.
4. Depois de `fim` ou `erro`, nada mais é emitido.
5. Não há evento de título: o OpenAPI não o prevê e as variantes são fechadas (D1). O título vai em `ResultadoChat.titulo_sugerido`; a API grava e a web atualiza a lista de conversas.

### 7.3 Pipeline de uma mensagem

1. **G1 (entrada):** moderação (`omni-moderation-latest`), detector de injeção e `mascarar()`. Se bloquear → §7.6.
2. **Memória:** janela + resumo (§7.4), com dados já mascarados.
3. **Fase 1, ferramentas (sem streaming):** o `Agent` (`gpt-5.6-luna`, persona `persona_assistente@x.y.z`, identifica-se como assistente virtual, RN13) decide e chama T1–T3, no máximo 8 chamadas, sem paralelismo, até `prazo_final`. Nada vai ao cliente nesta fase, exceto o `inicio`.
4. **Decisão por código (o agente aconselha, o código decide):** se nenhuma chamada a T1 trouxe `evidencia_suficiente = true` e a pergunta não é sobre um protocolo do usuário (T3), a resposta é a da política "não encontrei" (§7.5), qualquer que seja o texto do modelo.
5. **Fase 2, redação (com streaming e G3):** os `delta` passam por um filtro por frase, que mascara PII e remove marcadores `[n]` cujo trecho não está entre os recuperados. Como a fase 1 já terminou, o conjunto de citações válidas é conhecido antes do primeiro token.
6. **Evidência sem citação:** se havia evidência e a resposta terminou **sem nenhum `[n]` válido**, ela é tratada como "sem evidência". O texto já enviado não é retirado, mas a resposta vira a de contingência da §7.5: um `delta` final com o texto padrão de "não encontrei" e a oferta de abrir solicitação, `citacoes = []`, `teve_evidencia = false`, `oferta_solicitacao = true` **[proposta v1]**.
7. `citacoes` com as citações efetivamente usadas no texto, renumeradas 1..n, com `revogado = true` quando for o caso (RN07).
8. `fim`. Depois do fluxo: auditoria (§2.8) e preenchimento de `ResultadoChat`.

### 7.4 Memória (RF16) **[proposta v1]**

- Isolada por conversa e por usuário: a IA só lê mensagens de `conversa_id` cujo dono é `contexto.requisicao.usuario_id`.
- **Janela:** as últimas 6 mensagens (3 pares), mascaradas na leitura.
- **Resumo:** quando a conversa passa de 10 mensagens, e depois a cada 6 novas, a IA gera um novo resumo (prompt `resumo_conversa@x.y.z`, até 800 tokens). O resumo é **mascarado antes de ser devolvido** em `resumo_atualizado`, e a API o grava. O PR #86 tem `app.conversa.resumo` em texto puro; o pedido ao Squad Dados é trocar por `resumo_cifrado` (bytea, como `app.mensagem.conteudo_cifrado`). Ver o handoff.
- **Fonte das mensagens:** `app.mensagem` (cifrada), lida por um repositório que a API fornece em `deps`, com leitura decifrada e isolada por usuário (pergunta a, **bloqueia F1**). A IA **não** guarda cópia do conteúdo em outro lugar. Isso diverge do ADR-003 ("Sessões: `PostgresDb` do Agno, schema `agno`"), porque duas cópias do histórico complicariam a eliminação (RF25) e a cifragem (D7, pergunta 5). Se o spike #17 mostrar que o Agno precisa do `PostgresDb`, a sessão usa `session_id = conversa_id` e `user_id = usuario_id`, e a eliminação (§7.10) apaga as duas.

### 7.5 Política "não encontrei" (RN06, RN12)

- Sem evidência suficiente: texto padrão do prompt de persona ("Não encontrei essa informação no acervo oficial que consulto..."), `teve_evidencia = false`, `oferta_solicitacao = true`, `servico_sugerido` = tag escolhida ou serviço inferido (só se o serviço aceita solicitação formal, via T2), `citacoes = []`.
- Fontes vigentes em conflito: o mesmo tratamento.
- Fora do escopo da SEPLAG (RN12): recusa educada; canal de outro órgão só se houver fonte no acervo.
- Pergunta sobre o próprio protocolo (T3): a fonte é o sistema, não o acervo. **[proposta v1]:** `teve_evidencia = true` e `citacoes = []` (pergunta 6).
- Nunca há resposta conclusiva sem evidência nem comunicação de decisão não aprovada (RF06).

### 7.6 Bloqueio por guardrail

Moderação, injeção na mensagem ou excesso de dado pessoal de terceiros: o fluxo **não é erro**. Emite `inicio`, um `delta` com a resposta segura padrão, `citacoes` vazio e `fim` com `bloqueada_por_guardrail = true`, `teve_evidencia = false` e `oferta_solicitacao = false`. O motivo vai só para a auditoria (código, sem texto).

### 7.7 Erros e mapeamento para a API

Os erros **antes** de chamar a IA são da API: conversa inexistente ou alheia (404), validação (422), limite de 20/min (429), aceite pendente (403).

Dentro do serviço:

| Situação | Comportamento do serviço | O que a API faz |
|---|---|---|
| `FALHA_EXTERNA` ou `TEMPO_ESGOTADO` **antes** do primeiro `delta` | Resposta de contingência: "Não consegui consultar agora..." + `oferta_solicitacao = true`, `teve_evidencia = false` (RNF-QUA-06) | Nada especial: é uma resposta normal |
| Falha ou tempo esgotado **depois** de algum `delta` | Evento `erro` e `ResultadoChat.erro = ErroChat(codigo, detalhe)` | Converte `ErroChat` em `Problema` (com o `correlation_id` da requisição) e **não** grava a mensagem do assistente como completa |
| Exceção não prevista | Evento `erro` com `FALHA_EXTERNA` | Idem; log com `execucao_id` |
| Cliente desconectou | §7.1 | Não grava a mensagem do assistente |

O `EventoChatErro.problema` exige `type`, `title`, `status` e `correlation_id`. **[proposta v1]:** a IA emite `ErroChat(codigo, detalhe)` e a API monta o `Problema`, com o status HTTP da tabela da §2.9. `TEMPO_ESGOTADO` → `type .../assistente-tempo-esgotado`, `status 504`; `FALHA_EXTERNA` e `SAIDA_INVALIDA` → `type .../assistente-indisponivel`, `status 503`. O `type` é URI livre no OpenAPI, então os valores novos são compatíveis, mas precisam do aceite do Núcleo (pergunta 8). Na requisição `application/json`, o mesmo erro vira a resposta HTTP com esse `Problema`.

### 7.8 Anexos na mensagem do chat

**[implementado] (#177; contrato 1.3.0, #84 L07):** na v1, o serviço de chat **não lê** anexos. A API valida `MensagemEntrada.anexo_ids` (dono, tipo), liga os anexos à mensagem (`app.anexo.mensagem_id`) para o atalho "abrir solicitação formal" e passa ao serviço só `EntradaChat.anexos` = `AnexoChat(nome_arquivo, tipo)`.

Com anexo, a pergunta em texto continua respondida normalmente (acervo, citações), e o **código** acrescenta um aviso fixo (`aviso_anexos`), sem LLM:

> Recebi o arquivo “atestado.pdf” (PDF). Pelo chat eu não abro o conteúdo de arquivos. Para a equipe da SEPLAG-MT conferir a documentação, com revisão humana, abra uma solicitação formal e envie o arquivo nela.

- `oferta_solicitacao = true` (e `servico_sugerido`, se a tag escolhida aceitar solicitação formal). `teve_evidencia` e `citacoes` continuam os da resposta.
- O aviso não diz que leu, analisou ou verificou o arquivo (RF06: nada é comunicado sem revisão humana).
- **O nome nunca vai ao LLM.** No aviso, ele sai mascarado (CPF, e-mail, telefone), sem caracteres de controle, aspas, crases nem `<>`, com até 80 caracteres. Nas mensagens seguintes, a memória da conversa troca o nome por “arquivo” antes de montar o contexto, para que um nome com instrução de injeção não chegue ao modelo pela janela.

### 7.9 Serviços auxiliares de áudio (RF18) **[proposta v1]**

```python
# seplag_ia.ia.extracao.audio
def transcrever(conteudo: bytes, mime: str, *, requisicao: ContextoRequisicao) -> TranscricaoChat
    # TranscricaoChat: texto, duracao_segundos. Erros: ARQUIVO_INVALIDO, TEMPO_ESGOTADO, FALHA_EXTERNA
def sintetizar(texto: str, *, requisicao: ContextoRequisicao) -> Iterator[bytes]
    # MP3 em pedaços (streaming). texto > limite de config → LIMITE_EXCEDIDO (a API responde 422 texto-longo-para-audio)
```

São consumidos por `audio_transcrever` e `audio_sintetizar`. A API valida tipo, *magic bytes* e tamanho antes; a IA não grava o áudio. A síntese recebe só o corpo da resposta, sem as citações (OpenAPI).

### 7.10 Eliminação de dados (RF25, exclusão de conversa) **[proposta v1]**

```python
def eliminar_conversa(conversa_id: UUID, *, requisicao: ContextoRequisicao) -> None
def eliminar_dados_usuario(usuario_id: UUID, *, requisicao: ContextoRequisicao) -> None
```

Apagam o que a IA guarda **fora** de `app.*`: sessões do Agno (se existirem) e caches de resposta por hash. A API chama essas funções na mesma operação de `conversas_excluir` e na exclusão de `titular_pedir_exclusao`. `audit.*` é preservado (só metadados, sem conteúdo), conforme a descrição de `conversas_excluir`. Ambas são idempotentes. Os checkpoints do Workflow são eliminados com a solicitação (§8.4).

### 7.11 Quem faz o quê

| Responsabilidade | Dono |
|---|---|
| Autenticação, `chat:usar`, rate limit, conversa do usuário (404) | API (Núcleo) |
| Gravar a mensagem do usuário (cifrada) antes de chamar a IA | API |
| Gerar `mensagem_assistente_id` | API |
| Repositório de leitura das mensagens e da conversa (decifrada, isolada por usuário) | a definir (pergunta a) |
| Mascarar PII antes de qualquer LLM (G1) | **IA** |
| Moderação, injeção, escopo e filtro de saída (G1, G3) | IA (#55) |
| Serializar o SSE e montar o `Problema` | API |
| Gravar a mensagem do assistente, as citações (`app.citacao`), as flags, o título e o resumo, a partir de `ResultadoChat` | API |
| Gravar `audit.execucao_agente`, `audit.chamada_ferramenta` e `audit.chamada_llm` | IA |

docs/02 §8 desenha a API chamando os guardrails e gravando a auditoria; aqui as duas coisas ficam na IA (D18).

---

## 8. Workflow `ProcessarSolicitacao`

### 8.1 Assinatura **[proposta v1]**

```python
# seplag_ia.ia.agente.workflow_solicitacao
class EntradaWorkflow(BaseModel):
    solicitacao_id: UUID
    motivo: Literal["criacao", "complementacao", "reprocessamento", "retentativa", "retomada"]
    orientacao: str | None = None       # ≤ 2000, só em "reprocessamento" (dado não confiável)
    orientado_por: UUID | None = None   # quem escreveu a orientação; obrigatório se houver orientação,
                                        # proibido sem ela. None = o domínio mantém o editor anterior (RN10)

def processar_solicitacao(entrada: EntradaWorkflow, requisicao: ContextoRequisicao) -> ResultadoWorkflow

class ResultadoWorkflow(BaseModel):
    solicitacao_id: UUID
    protocolo: str
    status: Literal["concluido", "interrompido_por_prazo", "em_andamento_por_outro",
                    "nao_aplicavel", "falhou"]
    situacao: SituacaoSolicitacao       # situação da solicitação ao final desta invocação
    rodada: int
    versao_dicionario: int | None
    resultado_proposto: ResultadoProposto | None
    etapas: list[ResumoEtapa]           # etapa, item, status, reaproveitada (bool), latencia_ms
    alertas: list[str]
    custo_usd: float | None             # None se algum custo for desconhecido (PR #103)
    execucao_id: UUID
```

`status` é o **resultado desta invocação**, e não uma `SituacaoSolicitacao`. Ex.: `interrompido_por_prazo` significa que a invocação parou para não estourar o tempo; a solicitação continua em `em_processamento`.

A API ou o job passam o `ContextoRequisicao` (`usuario_id=None`, `permissoes` vazio, `correlation_id`, `prazo_final` = início + 240 s). A IA monta o `ContextoExecucao` com `origem="workflow"`, `solicitacao_id`, `rodada` e `execucao_id`.

### 8.2 Quem dispara e quem faz a transição de entrada

| Motivo | Quem chama | Transição **antes** da chamada | Feita por |
|---|---|---|---|
| `criacao` | API, depois de `solicitacoes_criar` | nenhuma (fica `recebida`) | — |
| `complementacao` | API, depois de `solicitacoes_complementar` | `aguardando_complementacao → em_processamento` | API (ator solicitante) |
| `reprocessamento` | API, em `revisao_reprocessar` | `em_correcao → em_processamento` | API (ator equipe, `minuta:editar`) |
| `retentativa` | API (`revisao_reprocessar` a partir de erro) ou job (`retentativa_erro_processamento`) | `erro_processamento → em_processamento` | API (equipe) ou job (sistema) |
| `retomada` | job, em `retomar_processamento` (parada há mais de 30 min, `config/dominio/regras.json` do PR #99) | nenhuma | — |

A primeira etapa do Workflow (`iniciar`) faz `recebida → em_processamento` (ator sistema, tabela de `dominio/estados.py`) quando a solicitação ainda está em `recebida`. Se já está em `em_processamento`, segue. Em **qualquer outra situação** → `status = "nao_aplicavel"` e nada é feito (o Workflow não tenta "consertar" estados).

### 8.3 Etapas

```mermaid
sequenceDiagram
    autonumber
    participant API as API / job (Núcleo)
    participant WF as Workflow (IA)
    participant CK as Checkpoints
    participant F as Ferramentas
    participant D as dominio (Núcleo)
    API->>WF: processar_solicitacao(entrada, requisicao)
    WF->>CK: obtém o lease (UPDATE condicional)
    alt lease de outra execução ainda válido
        WF-->>API: em_andamento_por_outro
    end
    WF->>D: recebida → em_processamento (se preciso)
    loop etapas: extrair, transcrever, classificar, buscar, verificar, montar, minuta
        WF->>CK: etapa/item concluída com a mesma chave de entrada?
        alt sim
            CK-->>WF: reaproveita a saída
        else não
            WF->>F: chama a ferramenta (retentativa só dentro do ClienteLLM)
            WF->>CK: grava saída e status da etapa
        end
    end
    WF->>F: T12 encaminhar_revisao(dicionario, destino, orientado_por)
    F->>D: grava versão + transição
    WF->>CK: libera o lease; limpa saídas da rodada
    WF-->>API: ResultadoWorkflow
```

| # | Etapa | `item` | Ferramenta(s) | Saída no checkpoint | Timeout |
|---|---|---|---|---|---|
| 0 | `iniciar` | `-` | domínio | situação | 5 s |
| 1 | `extrair` | `anexo_id` | T4, por anexo que não é áudio | `TextoExtraido` | 60 s/anexo |
| 2 | `transcrever` | `anexo_id` | T5, por anexo de áudio | `Transcricao` | 60 s/anexo |
| 3 | `classificar` | `-` | T6 + `extrair_campos` | `Classificacao`, `dados_extraidos` | 30 s cada |
| 4 | `buscar` | `-` | T1 (consulta = descrição mascarada + serviço) | `ResultadoBusca` (ids e scores; textos relidos do índice) | 8 s |
| 5 | `verificar` | `-` | T7 (usa T2) | `ResultadoVerificacao` | 5 s |
| 6 | `montar` | `-` | T8 `montar_rascunho` | `RascunhoDicionario` | 2 s |
| 7 | `minuta` | `-` | T9 + T8 `finalizar_dicionario` | `DicionarioSemVersao` | 30 s/tentativa |
| 8 | `encaminhar` | `-` | T12 | `ResultadoEncaminhamento` | 5 s |

Os timeouts são **[proposta v1]**. Destino de T12: `aguardando_complementacao` quando `resultado_proposto = complementacao_necessaria`; senão, `aguardando_revisao`. A ordem segue o pedido da issue e docs/02 §7 (bloco E3: RAG antes das regras). O diagrama de docs/02 §7 mostra "faltou dado" saindo **antes** do RAG; aqui a verificação RN02 roda depois da busca, porque RN06 e RN07 precisam dela (D9). Uma busca a mais no caminho da complementação custa pouco.

Antes de cada etapa, o Workflow confere o tempo que resta até `prazo_final`. Se o timeout da etapa não couber, para **sem erro** com `status = "interrompido_por_prazo"`: a solicitação continua `em_processamento`, o lease é liberado e o checkpoint guarda o ponto de parada. Quem continua depende da pergunta 1.

### 8.4 Checkpoints, lease e idempotência **[proposta v1]**

As migrações do PR #86 não têm tabela de checkpoint nem lease. Proposta para o Squad Dados (handoff no relatório da #15):

```text
app.solicitacao (colunas novas)
  processando_ate          timestamptz  -- fim do lease; NULL = livre
  processando_execucao_id  uuid         -- execução que detém o lease

app.processamento_etapa
  solicitacao_id  uuid  FK app.solicitacao
  rodada          int   -- sobe 1 a cada complementacao/reprocessamento/retentativa
  etapa           text  -- iniciar|extrair|transcrever|classificar|buscar|verificar|montar|minuta|encaminhar
  item            text  -- anexo_id nas etapas por anexo; '-' nas demais
  chave_entrada   text  -- sha256 da entrada canônica da etapa/item
  status          text  -- concluida|erro
  saida_cifrado   bytea -- saída (pode conter texto de anexo): cifrada como app.mensagem
  erro_codigo     text  -- código de ErroFerramenta, sem PII
  execucao_id     uuid  FK audit.execucao_agente
  concluida_em    timestamptz
  PRIMARY KEY (solicitacao_id, rodada, etapa, item)
```

Regras:
1. **Uma execução por solicitação (lease):** antes de tudo, `UPDATE app.solicitacao SET processando_ate = now() + <prazo + margem>, processando_execucao_id = :execucao WHERE id = :id AND (processando_ate IS NULL OR processando_ate < now())`. Se nenhuma linha for afetada, outra execução detém o lease → `status = "em_andamento_por_outro"`, sem fazer nada. O job (que pode ter entrega duplicada, conforme OpenAPI `jobs_diario_cron`) e a API podem disparar ao mesmo tempo. Uma invocação morta pela Vercel perde o lease sozinha quando `processando_ate` vence. Ao terminar, a execução libera o lease (`processando_ate = NULL`) só se ainda for a dona (`AND processando_execucao_id = :execucao`). O lease sobrevive a timeouts sem depender de conexão aberta, ao contrário do advisory lock.
2. **Retomada dentro da rodada:** uma etapa/item `concluida` **na rodada atual** com a mesma `chave_entrada` é reaproveitada, sem reexecução. O Workflow continua da primeira etapa/item não concluída (OpenAPI `TarefaJob.retomar_processamento`: "retoma do último checkpoint").
3. **Entre rodadas:** `complementacao`, `reprocessamento` e `retentativa` abrem uma rodada nova. Uma etapa/item da rodada nova é reaproveitada se existir, **em qualquer rodada anterior da mesma solicitação**, uma linha `concluida` com a mesma `(etapa, item, chave_entrada)` e a saída ainda guardada. É o caso típico dos anexos já lidos (T4, T5). A linha é copiada para a rodada nova.
4. **Sem duplicar resposta (RF12):** T12 é idempotente (§T12). Uma rodada grava no máximo uma versão do dicionário.
5. **Retenção e eliminação (RNF-LGPD-06, RF25):**
   - quando a rodada termina em T12, a `saida_cifrado` das etapas da rodada é apagada (`NULL`), **exceto** a de `extrair` e `transcrever`, que serve à regra 3;
   - quando a solicitação chega a uma situação final (`respondida`, `cancelada`, `cancelada_por_decurso`), todas as saídas são apagadas;
   - as linhas (sem saída) seguem a retenção da solicitação, e tudo é eliminado junto com ela na exclusão do titular. `audit.*` fica (só metadados).

### 8.5 Falhas

- **Sem retentativa no Workflow.** Erros de LLM já chegam com as tentativas do `ClienteLLM` esgotadas (§2.4), e falha de banco não é retentada dentro da invocação.
- `TEMPO_ESGOTADO`, `FALHA_EXTERNA`, `ARGUMENTO_INVALIDO` ou `SEM_PERMISSAO` numa etapa: o tratador de falhas pede ao domínio `em_processamento → erro_processamento` (ator sistema, `motivo` = etapa + código, sem PII), grava `audit.execucao_agente.status = erro`, libera o lease e devolve `status = "falhou"`. O checkpoint preserva o que já foi feito (docs/02 §7: "estado preservado → retentativa idempotente"). A nova tentativa é uma rodada `retentativa` disparada pelo job ou manualmente.
- **Exceção: busca de fontes (T1) no MVP (#217).** Se ela falhar, o Workflow segue sem fontes e a solicitação vai para a revisão como `encaminhar_humano`. Ainda não há retentativa de `erro_processamento`, e o pedido ficaria parado.
- **`CONFLITO_ESTADO`** (o domínio recusou a transição): `status = "falhou"`, **sem** pedir `erro_processamento`.
- Erros que **não** levam a `erro_processamento`: `ARQUIVO_INVALIDO` (vira pendência), `SAIDA_INVALIDA` em T9 (vai à revisão com alerta), `LIMITE_EXCEDIDO` (alerta).
- Quantas vezes o job tenta de novo uma solicitação em `erro_processamento`, e com que espaçamento, é política do job (Núcleo): pergunta 14.

### 8.6 O que fica persistido

| Dado | Onde | Quem grava |
|---|---|---|
| Situação e histórico | `app.solicitacao`, `app.historico_situacao`, `audit.evento` | domínio (`MaquinaEstados`) |
| Versão do dicionário (com minuta), `versao`, `editado_por` | `app.dicionario_resposta` | domínio, chamado por T12 |
| Pendências e prazo | `app.solicitacao.pendencias` e `prazo` | domínio, na transição para `aguardando_complementacao` |
| `situacao_extracao` dos anexos | `app.anexo` | Workflow, por repositório (dado, não estado) |
| Lease | `app.solicitacao.processando_ate` e `processando_execucao_id` (proposta) | Workflow |
| Saídas das etapas | `app.processamento_etapa` (proposta) | Workflow |
| Execução, ferramentas, LLM | `audit.*` | IA |

### 8.7 Erros vistos pela API

O Workflow não levanta exceção para a API por falha de etapa: devolve `ResultadoWorkflow` com `status`. Só levanta erro antes de começar:
- solicitação inexistente → `NaoEncontrado` (404, se a API chamar de forma síncrona);
- falha de infraestrutura ao obter o lease ou ler o checkpoint → `ErroFerramenta(FALHA_EXTERNA)`: a API responde 503 `servico-indisponivel`, e o job registra `status = erro` na tarefa.

As rotas `revisao_reprocessar` (202) e `solicitacoes_criar` (201) **não esperam** o resultado do Workflow para responder.

---

### 8.8 Texto das complementações (#188) **[implementado]**

`DadosSolicitacao` (`ia/workflow/portas.py`) tem `complementacoes: Sequence[str] = ()`: o texto que o solicitante escreveu ao responder cada pedido de complementação, **já decifrado pelo Núcleo**, do pedido mais antigo para o mais novo. Campos e anexos novos da complementação continuam chegando por `campos` e `anexos`.

O Workflow repassa o campo a `EntradaDicionario.complementacoes`, e o `gerar_dicionario` o usa em três lugares:

| Onde | Como |
|---|---|
| Extração de campos (`extrair_campos`) | As complementações entram **antes** da descrição, da mais nova para a mais antiga: se o solicitante corrigiu um dado, vale a correção mais recente. O formulário e os anexos estruturados continuam com prioridade. A origem fica sem `arquivo_id`, como a da descrição. |
| Classificação (T6) | O texto entra junto com a descrição e os anexos, e `classificar` delimita o conjunto inteiro como `<documento_nao_confiavel>`. |
| Minuta individual (T9) | Cada complementação vai num bloco `<documento_nao_confiavel fonte="complementacao n">` próprio, depois da descrição. |

Também conta como texto do solicitante na regra de `DESCRICAO_INSUFICIENTE`. O texto é conteúdo não confiável (regra 6): nunca é instrução, o delimitador neutraliza tags de fechamento falsas, e o `ClienteLLM` mascara CPF, e-mail e telefone antes do envio. O texto entra na chave de entrada da etapa `gerar_dicionario`. No checkpoint vai só o hash, então uma resposta nova refaz o dicionário, e a mesma resposta é reaproveitada na retomada.

## 9. Serviço de relatório (consumido por `relatorios_gerar` e `relatorios_regerar`) **[proposta v1]**

```python
# seplag_ia.ia.relatorio.minuta_gerencial
def gerar_relatorio(filtros: FiltrosIndicadores, *, requisicao: ContextoRequisicao,
                    orientacao: str | None = None) -> RelatorioGerado
# RelatorioGerado = MinutaGerencial (T11) + snapshot (T10)
```

Fluxo: T10 → T11 (com validador e regeração) → devolve. Orçamento: `prazo_final` = início + 200 s (T10 até 15 s + T11 até 2 × 60 s, com folga sobre os 300 s da Vercel). A API grava o relatório e a versão (`aguardando_revisao`), cuida da idempotência por `Idempotency-Key` (o LLM não é chamado de novo numa repetição) e respeita `bloqueada` na aprovação e na exportação (§T11, pergunta b). A IA monta `origem="relatorio"`; `usuario_id` é o do gestor, com `relatorio:gerar`. Os erros são os de T10 e T11, com o status HTTP da §2.9.

---

## 10. Perguntas para o Núcleo (decisões pendentes)

Nada abaixo está decidido. Até a resposta, vale a proposta indicada no texto. Respostas que mudem o contrato sobem só o MINOR até o fim da F2 (§1).

**A pergunta 1 precisa ser respondida antes de começar a #57.**

| # | Bloqueia | Pergunta |
|---|---|---|
| 1 | **F2 (antes da #57)** | **Disparo e continuação do Workflow na Vercel.** A API chama o Workflow de forma síncrona, por `BackgroundTasks` ou por outro meio? Se a invocação terminar (`interrompido_por_prazo` ou timeout de 300 s), quem continua? Hoje só o job **diário** retoma, e uma solicitação pode esperar até 24 h. |
| 2 | F2 | **Serviço de domínio para T12.** Quem implementa o serviço que grava a versão do dicionário (atribui `versao`, copia ou define `editado_por`, valida o `DicionarioResposta`) **e** pede a transição? É parte da #31? `MaquinaEstados.transicionar` abre a própria unidade de trabalho (`maquina_estados.py:293`), então fazer as duas coisas na mesma transação exige que ele aceite uma UoW externa ou que o serviço grave a versão dentro dela (D20). Assinatura sugerida: `registrar_resultado_processamento(solicitacao_id, dicionario_sem_versao, destino, orientado_por, correlation_id) -> (situacao, versao)`. |
| 3 | F2 (Núcleo e Dados) | **Quais códigos de pendência são públicos e como conferir anexo?** Proposta: só `CAMPO_AUSENTE`, `DOC_AUSENTE` e `DOC_ILEGIVEL` vão a `pendencias` (e ao solicitante, inclusive no caminho automático para `aguardando_complementacao`, sem revisão humana). Anexo obrigatório fica `nao_verificado` na v1, porque `app.anexo` não diz qual documento exigido cada anexo é. Querem um campo de tipo de documento no upload (OpenAPI + `app.anexo`)? |
| 4 | F2 | **Prazo das pendências.** O domínio calcula o prazo (`prazo_complementacao_dias` do catálogo, America/Cuiaba) ao transicionar, e T7 deixa `prazo = null`? |
| 5 | **F1** | **Memória do chat.** Confirmam `app.mensagem` + resumo da conversa como única memória, no lugar do `PostgresDb` do Agno do ADR-003? Se sim, o ADR-003 precisa ser revisto (decisão final no spike #17). |
| 6 | não bloqueia | **`teve_evidencia` em respostas de andamento (SEP10).** `EventoChatFim.teve_evidencia` é `boolean` obrigatório; o `null` de `Mensagem.teve_evidencia` é para as mensagens **do usuário**. Proposta: `true` quando a fonte é o próprio protocolo do usuário. Isso afeta o gráfico G6 do dashboard. Concordam? **Resolvido na #222:** a mensagem é gravada com `resposta_do_sistema = true` e fica fora do G6, da T4 e da DQ02. |
| 7 | não bloqueia | **Título da conversa.** Basta a web recarregar `GET /v1/conversas` depois do `fim`, ou querem um evento `titulo` no SSE? O evento exige mudança de contrato, porque as variantes de `EventoChat` são fechadas. |
| 8 | não bloqueia | **Tipos de problema do chat.** Aceitam `.../assistente-indisponivel` (503) e `.../assistente-tempo-esgotado` (504) para o evento `erro`? |
| 9 | F2 | **`Origem.arquivo_id` no dicionário.** Ele guarda o `anexo_id` (id que a mesa de revisão usa para baixar), e não o `bronze.arquivo.id`? |
| 10 | F2 | **Limite de 8 chamadas (RF12) no Workflow.** Proposta: o teto de 8 vale para chamadas **decididas pelo LLM** (chat). O Workflow não tem chamadas decididas pelo LLM; seu teto é o número fixo de etapas (8, sem contar `iniciar`) e o de anexos da solicitação. Concordam com essa leitura? |
| 11 | não bloqueia | **Anexos na mensagem do chat.** Na v1 o chat não lê anexos (§7.8). Concordam, ou o chat deve analisá-los? |
| 12 | F2 (#59) | **Relatório.** O serviço de relatório (§9) fica fora do Workflow da solicitação, ao contrário do desenho de docs/02 §9. Concordam? |
| 13 | **F1** | **Mascaramento de matrícula e nomes de terceiros (RNF-LGPD-03).** `core.privacidade.mascarar` (Núcleo) cobre só CPF, e-mail e telefone. Vocês estendem o `mascarar`, ou a IA acrescenta uma camada própria em `ia/guardrails` (#55)? |
| 14 | F2 | **Retentativa automática de `erro_processamento` pelo job.** Qual o máximo de rodadas automáticas antes de restar só a retentativa manual, e com que espaçamento? |
| a | **F1** | **Repositório de mensagens e conversas para a memória do chat.** Quem implementa a leitura decifrada de `app.mensagem` e `app.conversa`, isolada por usuário (só conversa cujo dono é o `usuario_id` do token), e com que interface? Sugestão: `RepositorioConversa.ultimas_mensagens(conversa_id, usuario_id, n) -> list[MensagemMemoria]` e `obter_resumo(conversa_id, usuario_id) -> str | None`. Sem ele, a #54 não tem memória. |
| b | F2 | **Bloqueio de aprovação por alerta de validador.** O domínio deve impedir a aprovação (a) de uma minuta individual com o alerta `minuta_reprovada_validador` enquanto não houver edição humana, e (b) de um relatório com `bloqueada = true` enquanto o validador de números não passar numa versão editada (RF08 [PDF], D17)? |
| c | F2 (Dados) | **Lease e retenção do checkpoint.** Aceitam as colunas `processando_ate`/`processando_execucao_id` em `app.solicitacao` e a tabela `app.processamento_etapa` com a retenção da §8.4? Ver o handoff ao Squad Dados. |

---

## 11. Divergências entre as fontes

| # | Onde | Divergência | Tratamento neste contrato |
|---|---|---|---|
| D1 | Pedido da issue (#54: "título gerado") × OpenAPI `EventoChat` | Não existe evento de título no SSE (variantes fechadas) | Título em `ResultadoChat`; pergunta 7 |
| D2 | OpenAPI `Citacao` × `dominio.contratos.Citacao` (PR #94) × `app.citacao` (PR #86) | `chunk_id` é opcional no OpenAPI e no banco, obrigatório no dicionário | O chat e o Workflow **sempre** preenchem `chunk_id` |
| D3 | docs/02 §9 (T4 e T5 com `arquivo_id`) × OpenAPI (`anexo_id`) × banco (`app.anexo.id` e `app.anexo.arquivo_id`) | Identificador do arquivo | T4 e T5 recebem `anexo_id`; pergunta 9 |
| D4 | docs/02 §9 `encaminhar_revisao(protocolo)` × `MaquinaEstados.transicionar(solicitacao_id, ...)` | Identificador e destino (o nome sugere só revisão, mas também leva à complementação) | `solicitacao_id` do contexto e `destino` com 2 valores |
| D5 | docs/02 §9 (T8 antes de T9) × `DicionarioResposta` (`minuta_resposta` obrigatória; `versao` só o domínio conhece) | A IA não consegue montar sozinha um dicionário válido | T8 em duas operações; T8 e T12 entregam o rascunho final **sem `versao`**; o domínio atribui a versão, monta o `DicionarioResposta` v1 e valida com `model_validate` ao gravar |
| D6 | docs/02 §7 (extrair campos) × T1–T12 | Nenhuma ferramenta produz `dados_extraidos` | Função interna `extrair_campos` |
| D7 | ADR-003 (`PostgresDb`, schema `agno`) × PR #86 (`app.mensagem` cifrada + `app.conversa.resumo`) | Duas memórias possíveis | Memória em `app.*`; perguntas 5 e a |
| D8 | OpenAPI `MensagemEntrada.anexo_ids` × docs/02 §8 | Nenhuma fonte diz o que o chat faz com anexos | Chat não lê anexos na v1; pergunta 11 |
| D9 | docs/02 §7 ("faltou dado" antes do RAG) × §7 bloco E3 (RN02 depois do RAG) | Ordem da verificação | Verificação depois da busca |
| D10 | docs/02 §9 (T10 e T11 sob o Workflow) × OpenAPI (`relatorios_gerar` separado) | Onde fica o relatório | Serviço de relatório próprio; pergunta 12 |
| D11 | RF12 ("8 chamadas por execução") × Workflow com até 10 anexos | O teto não cabe no Workflow | Pergunta 10 |
| D12 | RNF-LGPD-03 × `core.privacidade.mascarar` | Resolvida: o Núcleo estendeu o `mascarar` para matrícula e nomes (#107) | Pergunta 13 |
| D13 | `audit.chamada_llm` (`tokens_*` e `custo_usd` `NOT NULL DEFAULT 0`, PR #86) × `RegistroExecucao` (PR #103: `None` = desconhecido, "nunca 0 por falta de dado") | Custo desconhecido viraria 0 no banco | A decidir na #100 (`RegistradorPostgres`), com o Squad Dados |
| D14 | `audit.chamada_ferramenta.status` (`ok`, `erro`, `tempo_esgotado`) × códigos de erro da §2.9 | O banco não guarda o código | Código em `saida` (§2.8) |
| D15 | ADR-003 (chat com timeout de 30 s) × `ClienteLLM` (30 s **por tentativa**, até 3 tentativas, sem orçamento total) | Uma chamada pode consumir todo o prazo, e as retentativas passam dele | No chat: `tentativas_extras=0` e timeout limitado ao tempo restante (§2.4); `prazo_total_s` na #54 |
| D16 | RNF-LGPD-03 ("mascarar antes de qualquer chamada externa") × OCR por visão (T4) e STT (T5) | Imagem e áudio vão ao modelo sem mascaramento | Risco aceito: dados fictícios (RNF-LGPD-01); o texto extraído é mascarado antes de qualquer LLM seguinte (§2.7) |
| D17 | RF08 [PDF] ("a minuta é bloqueada") × docs/01 §8.4, docs/02 §11 e OpenAPI `relatorios_gerar` ("segue para o gestor com aviso") | Destino da minuta gerencial reprovada pelo validador | **O PDF vence**: `bloqueada = true`; o gestor vê, mas não aprova nem exporta até corrigir (§T11; pergunta b) |
| D18 | docs/02 §8 (a API chama os guardrails e grava a auditoria) × §7.11 deste contrato | Quem chama os guardrails e grava `audit.*` | Na IA (§7.11) |
| D19 | RF12 e ADR-003 ("2 novas tentativas com backoff" por etapa) × camada única no `ClienteLLM` | Onde retentar; no chat são 0 retentativas | Só o `ClienteLLM` retenta erro transitório de LLM; ferramentas e Workflow não; no chat, 0 (§2.4) |
| D20 | §T12 ("grava a versão e transiciona na mesma transação") × `MaquinaEstados.transicionar` (abre a própria UoW, `maquina_estados.py:293`) | O domínio atual não permite uma transação só | Pergunta 2 |
| D21 | Issue #44 (fonte e `parametro_interno_simulacao` por requisito, `requisitos_levantados`, anexos como objeto) × `servicos.v1.json` (a #44 trouxe `fonte`, `parametro_interno_simulacao` e `documentos`; `requisitos_levantados` não entrou, e `anexos_obrigatorios` segue `string[]`) | T2 ainda não lê o que é oficial | v1: todo requisito `oficial = false`, `fonte = null`; anexo vira `nome = rotulo = <texto>` (§T2) |

---

## 12. Rastreabilidade

| Item | RF / RN / RNF | Issue | Guardrails |
|---|---|---|---|
| T1 `buscar_acervo` | RF05, RF06, RN06, RN07 | #53 (chunks: #52) | G2 (tags), G3 (citação ∈ recuperados) |
| T2 `consultar_servico` | RF06, RF17, RN02, RN12 | #54 | G2 (enum) |
| T3 `consultar_andamento` | RF06, RF19, RN11, RNF-SEG-09 | #60 | G2 (fundamento, anti-enumeração) |
| T4 `extrair_arquivo` | RF02, RF03, RN05 | #56 (ADR de bibliotecas) | G1 (injeção em anexo → alerta) |
| T5 `transcrever_audio` | RF02, RF18 | #56 | G1 |
| T6 `classificar_solicitacao` | RF03, RN12 | #58 | G1 (mascarar), G3 (esquema) |
| `extrair_campos` (interna) | RF03 | #58 | G1, G3 |
| T7 `verificar_requisitos` | RN02, RN05, RN06, RN07 | #58 | código (sem LLM) |
| T8 `montar_dicionario` | RF10, RN06 | #58 (contrato: #82/PR #94) | G3 (esquema) |
| T9 `gerar_minuta_individual` | RF10, RNF-UX-02, RN06 | #58 | G1, G3 (citações, PII, escopo) |
| T10 `calcular_indicadores` | RF07, RF08, RNF-LGPD-08 | #59 | código (sem LLM) |
| T11 `gerar_minuta_gerencial` | RF08, RF09 | #59 | G3 (validador de números) |
| T12 `encaminhar_revisao` | RF10, RF11, RN08, RN10 | #57 | o domínio valida a transição |
| Serviço de chat | RF06, RF16, RF17, RF18, RN06, RN11, RN12, RN13, RNF-UX-07, RNF-QUA-06 | #54 (guardrails: #55) | G1, G2, G3 |
| Workflow | RF03, RF10, RF11, RF12 | #57 | G1, G2, G3 |
| Auditoria | RF12, RNF-QUA-04 | #16/PR #103, #100 | — |
| Eliminação de dados | RF25, RNF-LGPD-05, RNF-LGPD-06 | #54, #57 | — |

## 13. Dependências de outros squads

| Squad | O que este contrato precisa | Situação |
|---|---|---|
| Núcleo | Respostas da §10; serviço de domínio de T12 (pergunta 2); repositório de mensagens para a memória (pergunta a); bloqueio de aprovação por alerta (pergunta b) | pendente |
| Dados | `rag.chunk` com `chunk_id`, `documento_id`, `titulo`, `url`, `pagina`, `data_acesso`, `servicos`, `vigente`/`revogado`, `autorizado`, versão ativa, `tsvector` em português, `embedding vector(1536)`, `versao_chunker`, `modelo_embedding` (docs/02 §12); lease e checkpoint (§8.4); `app.conversa.resumo_cifrado`; views gold e `docs/dados/metricas.md` (T10); campos do catálogo da #44; carregador do catálogo (§T2) | `rag.chunk` só tem o schema criado; o resto está pendente |
| Experiência | Nenhuma mudança: os eventos seguem o OpenAPI 1.2.0 | — |
