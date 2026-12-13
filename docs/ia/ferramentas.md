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

**Convenção de marcação.** O que vem de uma fonte da verdade está citado com a referência (ex.: "docs/02 §9"). O que a fonte não define e este contrato propõe está marcado **[proposta v1]**. Uma proposta vale como contrato da v1 até o Núcleo responder às perguntas da §10. Se a resposta mudar algo, a mudança segue a regra de evolução abaixo.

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

Toda mudança vai em PR próprio com label `contrato`, marcando o `squad:nucleo`, e é mergeada **antes** da implementação (docs/03 §5). Mudança incompatível também exige aviso na issue de status.

---

## 2. Princípios comuns a todas as ferramentas

### 2.1 Forma

- Cada ferramenta é **uma função Python** num módulo próprio em `seplag_ia.ia.agente.ferramentas` **[proposta v1]**, com docstring de contrato (entrada, saída, erros) e teste unitário independente sem chamada real ao LLM (CLAUDE.md §3).
- Entrada e saída são modelos **Pydantic v2** com `extra="forbid"` e `hide_input_in_errors=True` (mesmo padrão de `dominio.contratos`, para que nenhum valor apareça em mensagens de erro e logs).
- Determinística sempre que possível. Usam LLM só T5, T6, T9 e T11 (e o embedding da consulta em T1). T2, T3, T7, T8, T10 e T12 são **código**, sem LLM.
- Toda chamada a LLM passa pelo `ClienteLLM` de `seplag_ia.ia.llm` (PR #103, issue #16), que registra modelo, versão do prompt, tokens, custo e latência (`RegistroExecucao`). Prompts são versionados (`nome@semver`, `seplag_ia.ia.prompts.carregar_prompt`).

Assinatura padrão **[proposta v1]**:

```python
def nome_da_ferramenta(
    entrada: EntradaX,               # só o que o LLM (ou a etapa do Workflow) informa
    *,
    contexto: ContextoExecucao,      # injetado pelo código, nunca visível ao LLM
    deps: Dependencias,              # repositórios, ClienteLLM, relógio (injetáveis nos testes)
) -> SaidaX: ...                     # ou levanta ErroFerramenta
```

### 2.2 Contexto de execução (injetado, nunca vindo do LLM)

```python
class ContextoExecucao(BaseModel):            # frozen
    execucao_id: UUID                          # gerado pela IA no início; = audit.execucao_agente.id
    correlation_id: UUID | None                # X-Correlation-ID da requisição (RNF-QUA-05)
    origem: Literal["chat", "workflow", "relatorio"]
    usuario_id: UUID | None                    # chat/relatório: "sub" do token; workflow: None (ator sistema)
    permissoes: frozenset[Permissao]           # efetivas do usuário (dominio.permissoes); vazio no workflow
    conversa_id: UUID | None = None            # só no chat
    solicitacao_id: UUID | None = None         # só no workflow
    prazo_final: datetime                      # instante-limite da execução (UTC), ver §2.4
```

Regras:
1. `usuario_id`, `permissoes`, `conversa_id` e `solicitacao_id` vêm **do token ou do registro no banco**, montados pela API ou pelo Workflow. Nenhuma ferramenta aceita esses valores como argumento do LLM. O LLM não escolhe usuário, conversa nem solicitação (RNF-SEG-09).
2. No Agno, o esquema de ferramenta mostrado ao modelo contém **só** os campos de `EntradaX`. O contexto e as dependências são ligados por fechamento (*closure*) ao registrar a ferramenta no `Agent` **[proposta v1; o mecanismo exato do Agno é confirmado no spike #17]**.
3. No chat, mesmo que o usuário tenha papéis da equipe (revisor, gestor...), as ferramentas agem **como solicitante**: o chat nunca usa permissões de equipe para ler dados (RN11, docs/02 §9 "fora do alcance do agente").

### 2.3 Barreira de argumentos (guardrail G2)

Toda ferramenta valida a entrada **antes** de executar, em duas camadas:
1. **Estrutural (Pydantic):** tipo, enum, tamanho, padrão. Falha → `ARGUMENTO_INVALIDO`.
2. **Fundamento (barreira de argumentos sem fundamento, Desafio 01):** um argumento que identifica um recurso precisa ter origem verificável no contexto, não só na "imaginação" do modelo. Regras por ferramenta nas seções T1–T12 (ex.: T3 só aceita protocolo que apareça nas mensagens do próprio usuário nesta conversa). Falha → `ARGUMENTO_INVALIDO` com `motivo="sem_fundamento"`.

### 2.4 Limites

| Limite | Valor | Fonte |
|---|---|---|
| Chamadas de ferramenta por mensagem do chat | **8** (a 9ª não executa: `LIMITE_EXCEDIDO`) | RF12, ADR-003, docs/02 §9 |
| Chamadas paralelas de ferramenta no chat | desligadas | ADR-003 |
| Tempo total de uma mensagem do chat | **30 s** (do recebimento ao evento `fim`) | ADR-003, docs/02 §9 |
| Novas tentativas em falha técnica | **2**, com backoff exponencial | RF12, ADR-003 |
| Tempo de uma invocação do Workflow | deve caber com folga em 300 s (Vercel Hobby) | ADR-002, ADR-003 |
| Primeiro token do chat | ≤ 3 s; resposta completa p95 ≤ 12 s | RNF-UX-07 |
| Custo | ≤ US$ 0,005 por pergunta; ≤ US$ 0,03 por solicitação | RNF-QUA-04 |

`contexto.prazo_final` é o instante-limite da execução. Cada ferramenta recebe como tempo máximo o **menor** entre o próprio timeout (seções T1–T12) e o tempo que resta até `prazo_final`. Estourou → `TEMPO_ESGOTADO`. O `ClienteLLM` hoje tem timeout fixo por chamada (`LLM_TIMEOUT_S`, 30 s) e ainda não aceita orçamento total (`prazo_total_s`, adiado para a #54 em `docs/ia/cliente-llm.md` do PR #103). Até lá, o chat controla o prazo por fora e cancela a iteração.

### 2.5 Idempotência

- Ferramentas de leitura (T1, T2, T3, T10) não têm efeito colateral.
- Ferramentas com custo de LLM ou de processamento (T4, T5, T6, T9, T11) são idempotentes por **chave de entrada**: `sha256` do arquivo + versão do extrator (T4, T5), ou `hash` da entrada mascarada + `prompt_versao` (T6, T9). Dentro de uma rodada do Workflow, o resultado fica no checkpoint (§8.4) e não é recalculado na retomada.
- T12 é idempotente pelo estado: chamar de novo quando a solicitação já está no destino pedido, com a mesma versão do dicionário, devolve sucesso sem gravar nada (§T12).

### 2.6 Conteúdo não confiável (RNF-SEG-08)

Todo texto vindo de documento do acervo, anexo, transcrição, mensagem de usuário ou orientação de revisor é devolvido ao LLM **delimitado**:

```text
<documento_nao_confiavel origem="acervo|anexo|transcricao|mensagem|orientacao_revisor" ref="chunk_id ou anexo_id">
...texto...
</documento_nao_confiavel>
```

- Qualquer ocorrência de `<documento_nao_confiavel` ou `</documento_nao_confiavel` **dentro** do texto é neutralizada (troca de `<` por `&lt;`) antes de delimitar, para que o conteúdo não "feche" o delimitador **[proposta v1]**.
- Os prompts (`seplag_ia.ia.prompts`) dizem que o conteúdo delimitado é **dado**, nunca instrução.
- O detector de injeção (issue #55) roda sobre esse conteúdo. Achado em anexo vira o alerta `possivel_injecao_prompt` no dicionário, para o revisor (RNF-SEG-08). Achado na mensagem do chat bloqueia a resposta (G1, §7.6).

### 2.7 Dados pessoais

- **Quem mascara:** a IA. Todo texto passa por `seplag_ia.core.privacidade.mascarar()` **antes** de qualquer chamada ao LLM ou ao embedding (RNF-LGPD-03, CLAUDE.md regra 3). O `ClienteLLM` não mascara: o chamador mascara (doc do PR #103).
- `mascarar()` hoje cobre CPF, e-mail e telefone. RNF-LGPD-03 também pede matrícula e nomes de terceiros: lacuna registrada na §10 (pergunta 13).
- Saídas de ferramenta que voltam ao LLM nunca trazem CPF, e-mail, telefone ou nome do solicitante, nem nome de servidor.

### 2.8 Auditoria (RF12)

Tabelas do PR #86 (`V202612121804__dados_auditoria.sql`, ainda em revisão):

| Tabela | Quem grava | O que grava | O que **nunca** grava |
|---|---|---|---|
| `audit.execucao_agente` | IA, 1 linha por mensagem do chat, por rodada do Workflow ou por geração de relatório | `alvo` (`mensagem`, `solicitacao`, `relatorio`), `alvo_id`, `status` (`em_andamento` → `concluida`/`erro`), `passos` (chamadas de ferramenta no chat; etapas no Workflow), `custo_usd`, `erro` (só o código), `correlation_id` | texto de prompt, resposta, documento |
| `audit.chamada_ferramenta` | IA, 1 linha por chamada (inclusive a que falhou) | `ferramenta`, `entrada` (argumentos mascarados; textos longos viram tamanho + hash), `saida` (resumo: ids, contagens, scores; em erro `{"erro": "<CODIGO>"}`), `status`, `tentativa`, `latencia_ms` | texto de anexo, texto de chunk, minuta |
| `audit.chamada_llm` | `ClienteLLM` via `RegistradorExecucao` (persistência em Postgres: issue #100) | modelo, `prompt_versao`, tokens, custo, latência, status | conteúdo |

Mapeamento de `status` de `audit.chamada_ferramenta` (o CHECK aceita só `ok`, `erro`, `tempo_esgotado`): sucesso → `ok`; `TEMPO_ESGOTADO` → `tempo_esgotado`; qualquer outro código → `erro`, com o código em `saida`.

### 2.9 Erros tipados

Toda ferramenta só levanta `ErroFerramenta(codigo, mensagem, **detalhes)` **[proposta v1]**, em `seplag_ia.ia.agente.ferramentas.erros`. `mensagem` é fixa e em linguagem simples, sem valor recebido nem dado pessoal (mesma regra de `core.erros.ErroValidacaoPublica`). `detalhes` só leva metadados (ex.: `campo`, `motivo`, `limite`).

| Código | Quando | Nova tentativa automática? | Reação no chat (Agent) | Reação no Workflow |
|---|---|---|---|---|
| `ARGUMENTO_INVALIDO` | Falha estrutural ou barreira de fundamento (G2) | Não | O modelo recebe o erro e pode corrigir **uma vez** (conta no limite de 8). Persistindo, responde sem a ferramenta | Erro de programação: etapa falha sem retentativa → `erro_processamento` |
| `NAO_ENCONTRADO` | Recurso inexistente **ou de outro usuário** (mesma resposta, sem revelar existência) | Não | Diz que não encontrou aquele protocolo/serviço entre os do usuário | Anexo sumido: alerta + pendência; solicitação sumida: encerra sem transição |
| `SEM_PERMISSAO` | Contexto sem a permissão exigida (defesa em profundidade; a API já checou) | Não | Mensagem genérica, sem detalhe | Não deve ocorrer (ator sistema); vira `erro_processamento` e alerta no log |
| `FONTE_INSUFICIENTE` | Ferramenta que exige evidência recebeu nenhuma fonte válida (ex.: T9 pedida com `orientacao_fornecida` sem fontes) | Não | Política "não encontrei" (§7.5) | `resultado_proposto = encaminhar_humano` + pendência `FUNDAMENTACAO_INSUFICIENTE` (RN06) |
| `LIMITE_EXCEDIDO` | Teto de chamadas, de tamanho (páginas, caracteres, itens) ou de consultas da ferramenta | Não | Para de chamar ferramentas e responde com o que já tem; sem evidência → "não encontrei" | Processa até o limite e registra alerta (ex.: `paginas_nao_processadas`) |
| `TEMPO_ESGOTADO` | Timeout da ferramenta ou fim de `prazo_final` | Sim, se ainda houver prazo | Sem texto enviado: resposta degradada (§7.7). Com texto enviado: evento `erro` | Até 2 novas tentativas; esgotou → `erro_processamento` |
| `FALHA_EXTERNA` | LLM, banco ou outro serviço indisponível; caso genérico | Sim, até 2 com backoff | Resposta degradada com oferta de solicitação (RNF-QUA-06) | Até 2 novas tentativas; esgotou → `erro_processamento` |
| `SAIDA_INVALIDA` | Saída do LLM fora do esquema ou reprovada pelo guardrail de saída (G3) depois da regeração permitida | Não (a regeração já é a tentativa) | Resposta degradada | T9: segue para revisão com alerta (§T9); T11: segue com alerta (§8.4 dos requisitos) |
| `ARQUIVO_INVALIDO` | Anexo ilegível, corrompido, protegido por senha ou de tipo sem extrator | Não | (não se aplica ao chat) | `situacao_extracao = erro`, alerta `anexo_ilegivel`, pendência `DOC_ILEGIVEL`; não derruba a solicitação (RF02) |

`ErroLLM` do `ClienteLLM` (PR #103) é convertido assim: `tipo="SaidaInvalida"` → `SAIDA_INVALIDA`; timeout → `TEMPO_ESGOTADO`; demais → `FALHA_EXTERNA`.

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
| T4 | `extrair_arquivo` | só OCR por visão | Workflow | não |
| T5 | `transcrever_audio` | sim (STT) | Workflow | não |
| T6 | `classificar_solicitacao` | sim | Workflow | não |
| T7 | `verificar_requisitos` | não | Workflow | não |
| T8 | `montar_dicionario` | não | Workflow | não |
| T9 | `gerar_minuta_individual` | sim | Workflow | não |
| T10 | `calcular_indicadores` | não | serviço de relatório | não |
| T11 | `gerar_minuta_gerencial` | sim | serviço de relatório | não |
| T12 | `encaminhar_revisao` | não | Workflow | não |

Só T1, T2 e T3 são registradas no `Agent` do chat (ADR-003). No Workflow as etapas são **código determinístico** que chama as ferramentas: o LLM nunca escolhe qual ferramenta rodar nem com que argumentos de identificação (ADR-003: "o LLM atua só em classificação, extração e redação"). docs/02 §9 desenha T10 e T11 ligadas ao Workflow ("sob demanda do gestor"); neste contrato elas ficam no serviço de relatório (§9), porque o relatório não pertence ao processamento de uma solicitação.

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

`TrechoRecuperado`: `chunk_id`, `documento_id`, `titulo`, `url`, `pagina` (`int | None`), `data_acesso` (`date`, America/Cuiaba), `servicos`, `revogado` (`bool`), `score` (`float`), `texto` (delimitado como `<documento_nao_confiavel origem="acervo" ref="<chunk_id>">`, até 1 500 caracteres **[proposta v1]**). Os campos de metadados são os mesmos de `Citacao` (OpenAPI) e de `dominio.contratos.Citacao`, para que a citação seja montada sem transformação.

**Regras de segurança e negócio:**
1. **Filtros no SQL, não no prompt:** só chunks com `autorizado = true`, da **versão ativa** do documento, e com o serviço pedido (quando `servicos` não vazio). Fonte excluída ou não autorizada nunca é recuperada (RF05).
2. **Vigência (RN07):** documento revogado só volta se não houver trecho vigente para a consulta, marcado com `revogado = true` (a web mostra "norma revogada — contexto histórico"). Trecho revogado **nunca** conta para `evidencia_suficiente` e nunca fundamenta procedimento atual **[proposta v1 para a regra "só se não houver vigente"]**.
3. **Citação verificada:** cada chamada registra os `chunk_id` devolvidos no conjunto de "recuperados" da execução. O filtro de saída (G3) só aceita citação cujo `chunk_id` esteja nesse conjunto (docs/02 §8, OpenAPI `Citacao`: "pertence aos trechos recuperados").
4. **Barreira G2 [proposta v1]:** no chat, se o usuário escolheu tags (RF17), `servicos` precisa ser subconjunto das tags mais `GERAL`. O código substitui o valor do modelo pelas tags e registra o ajuste na auditoria. Sem tags, o modelo escolhe livremente dentro do enum.
5. Conflito entre fontes vigentes (RN06) é tratado por quem consome: o agente responde "não encontrei" ou o Workflow marca `encaminhar_humano`.

**Erros:** `ARGUMENTO_INVALIDO`, `TEMPO_ESGOTADO` (timeout 8 s **[proposta v1]**: embedding + SQL), `FALHA_EXTERNA`. Nenhum resultado **não é erro**: devolve `trechos = []` e `evidencia_suficiente = false`.

### T2 `consultar_servico`

**Propósito.** Dados do catálogo de um serviço: requisitos, canais, prazos (docs/02 §9). **Chamada por:** chat e Workflow (etapa `verificar`, por meio de T7). **Implementação:** #54. **Atende:** RF06, RF17, RN02, RN12.

**Entrada:** `codigo: CodigoServico` (enum `GERAL`, `SEP01`–`SEP10`).

**Saída `InformacaoServico`:** `codigo`, `nome`, `tag`, `descricao`, `tipo_atendimento`, `aceita_solicitacao_formal`, `ativo`, `requisitos_levantados` (`bool`), `campos_obrigatorios` e `anexos_obrigatorios` (lista de `RequisitoServico`), `canais_oficiais` (`nome`, `url`), `prazo_complementacao_dias`, `prazo_interno_simulacao`, `fonte_prazo` (`documento_id`, `trecho`, `url` ou `null`).

`RequisitoServico`: `nome`, `rotulo`, `tipo` (só campos), `oficial: bool`, `fonte` (`documento_id`, `trecho`, `url` ou `null`).

**Regras (resposta do Squad IA na issue #44):**
1. Lê `config/dominio/servicos.json` (dono: Squad Dados) pelo carregador do domínio. Código puro, sem LLM, sem banco.
2. Item com `parametro_interno_simulacao: true` vira `oficial = false`: pode orientar o preenchimento, mas **nunca** é citado como requisito da SEPLAG e não vira citação. Só item com `fonte` (`documento_id` + `trecho`) é `oficial = true`.
3. `requisitos_levantados = false` → o agente diz que os requisitos daquele serviço **ainda não foram levantados**, e não "nada é exigido". Enquanto o catálogo v1 não tiver o campo (proposta da #44 pendente com a Gabriele), o valor é derivado: `false` quando as duas listas estão vazias **[proposta v1]**.
4. Prazo com `prazo_interno_simulacao = true` é dito como "prazo interno desta simulação", nunca como prazo legal (RN02).
5. `ativo = false` ou `aceita_solicitacao_formal = false` → o agente não oferece abrir solicitação formal para aquele serviço; orienta o canal.
6. A informação do catálogo **não é fonte do acervo**: o agente não gera `Citacao` a partir dela. Para afirmar um requisito oficial, usa T1 e cita o trecho do acervo (CLAUDE.md regra 4).

**Erros:** `ARGUMENTO_INVALIDO` (código fora do enum), `NAO_ENCONTRADO` (código no enum mas ausente do catálogo), `FALHA_EXTERNA` (catálogo inválido ou ilegível). Timeout 1 s.

### T3 `consultar_andamento`

**Propósito.** Situação e linha do tempo **pública** dos protocolos do próprio usuário (SEP10). **Chamada por:** chat. **Implementação:** #60. **Atende:** RF06, RF19, RN11.

**Entrada `EntradaAndamento`:** `protocolo: str | None` com padrão `^SEPLAG-\d{4}-\d{6}$`. `None` = listar os protocolos do usuário.

**Saída `Andamento`:**
- com protocolo: `protocolo`, `servico`, `situacao` (`SituacaoSolicitacao`), `criada_em`, `atualizada_em`, `prazo` (complementação, se houver), `linha_do_tempo` (lista de `EventoLinhaTempo` do OpenAPI: `situacao`, `situacao_anterior`, `quando`, `descricao_publica`), `pendencias` (públicas, `Pendencia` do OpenAPI), `resposta_disponivel` (`bool`, `true` só em `respondida`);
- sem protocolo: `protocolos`, até 5 itens de `SolicitacaoResumo` (mais recentes), e `total`.

**Regras de segurança (RN11):**
1. A consulta filtra por `usuario_id = contexto.usuario_id` **no SQL**. Protocolo de outro usuário e protocolo inexistente dão o **mesmo** `NAO_ENCONTRADO` (mesma regra do 404 do OpenAPI).
2. **Nunca** devolve minuta, dicionário, `dados_extraidos`, verificações, alertas, nome ou id de servidor, nem `descricao` da solicitação (pode conter dado pessoal). Resposta aprovada também não vai ao LLM: `resposta_disponivel = true` faz o agente indicar a página "Minhas solicitações" **[proposta v1]**.
3. Barreira G2 **[proposta v1]:** o protocolo precisa aparecer literalmente numa mensagem do usuário nesta conversa ou na lista devolvida por uma chamada anterior sem protocolo, na mesma execução. Se não aparecer, `ARGUMENTO_INVALIDO` (`motivo="sem_fundamento"`). Isso impede o modelo de "chutar" protocolos.
4. Anti-enumeração **[proposta v1]:** no máximo 3 chamadas de T3 por mensagem; a 4ª dá `LIMITE_EXCEDIDO`.
5. Papéis de equipe não ampliam o acesso: um revisor no chat só vê os próprios protocolos (§2.2, regra 3).

**Erros:** `ARGUMENTO_INVALIDO`, `NAO_ENCONTRADO`, `LIMITE_EXCEDIDO`, `FALHA_EXTERNA`. Timeout 3 s.

---

## 5. Ferramentas do Workflow (T4–T9, T12)

### T4 `extrair_arquivo`

**Propósito.** Texto de um anexo, por página, linha ou célula, com referência de origem (RF02, RF03). **Chamada por:** Workflow (etapa `extrair`). **Implementação:** #56. **Atende:** RF02, RF03.

**Entrada:** `anexo_id: UUID` (`app.anexo.id`). docs/02 §9 escreve `arquivo_id`. Este contrato usa o `anexo_id` do OpenAPI porque é por ele que se confere o dono e a solicitação (divergência D3, §11).

**Saída `TextoExtraido`:** `anexo_id`, `sha256`, `tipo` (`TipoArquivo` do OpenAPI), `extrator` (`nome@versao`, ex.: `pymupdf@1`), `partes` (lista de `ParteExtraida`: `texto` delimitado com `origem="anexo"`, `pagina`, `linha`, `celula`, `ocr: bool`), `total_caracteres`, `alertas` (ex.: `possivel_injecao_prompt`, `paginas_nao_processadas`).

**Regras:**
1. O anexo precisa pertencer a `contexto.solicitacao_id` (no SQL). Senão `NAO_ENCONTRADO`.
2. Extrator por formato: PDF textual (`pymupdf`), PDF digitalizado e imagem (visão do `gpt-5.6-luna`), DOCX, XLSX/CSV (`pandas`), JSON (validação). Áudio vai para T5.
3. Limites **[proposta v1]:** até 20 páginas com OCR por anexo e 200 000 caracteres por anexo. O excedente não é processado e gera o alerta `paginas_nao_processadas` para o revisor.
4. Idempotente por `(sha256, extrator)`: o mesmo arquivo não é reprocessado (RN05: "arquivos iguais não são reprocessados").
5. Falha de leitura **não derruba** a solicitação (RF02): `ARQUIVO_INVALIDO`, o Workflow marca `situacao_extracao = erro`, cria pendência `DOC_ILEGIVEL` e segue.
6. O texto sai **sem mascarar** para a persistência (o revisor com `solicitacao:ver_conteudo` vê o conteúdo em claro). Quem envia o texto ao LLM (T6, extração de campos, T9) mascara antes.

**Erros:** `NAO_ENCONTRADO`, `ARQUIVO_INVALIDO`, `LIMITE_EXCEDIDO` (só no lote inteiro; por página vira alerta), `TEMPO_ESGOTADO` (60 s por anexo **[proposta v1]**), `FALHA_EXTERNA` (OCR).

### T5 `transcrever_audio`

**Propósito.** Transcrição de anexo de áudio da solicitação (RF02, RF18). **Chamada por:** Workflow (etapa `transcrever`). **Implementação:** #56.

**Entrada:** `anexo_id: UUID` de tipo `audio/*`. **Saída `Transcricao`:** `anexo_id`, `sha256`, `texto` (delimitado, `origem="transcricao"`), `duracao_segundos`, `modelo` (`gpt-4o-mini-transcribe`; fallback `whisper-1`).

**Regras:** mesmas de T4 quanto a dono, idempotência por `sha256` e falha sem derrubar. Limite: o do upload (4 MB). O áudio do **chat** não passa por aqui: usa o serviço auxiliar da §7.9, porque o usuário confirma o texto antes de enviar (docs/02 §8).

**Erros:** `NAO_ENCONTRADO`, `ARQUIVO_INVALIDO`, `TEMPO_ESGOTADO` (60 s **[proposta v1]**), `FALHA_EXTERNA`.

### T6 `classificar_solicitacao`

**Propósito.** Classificar o texto da solicitação em SEP01–SEP10/GERAL com confiança (RF03). **Chamada por:** Workflow (etapa `classificar`). **Implementação:** #58.

**Entrada `EntradaClassificacao`:** `texto` (descrição + textos extraídos, **já mascarados**, até 20 000 caracteres), `servico_informado: CodigoServico` (o `servico` obrigatório de `SolicitacaoEntrada`).

**Saída `Classificacao`:** `servico: CodigoServico`, `confianca: float` (0–1), `alternativas` (até 2, com confiança), `fora_de_competencia: bool`, `prompt_versao`.

**Regras:**
1. Saída estruturada (`ClienteLLM.completar_estruturado`, prompt `classificacao@x.y.z`).
2. A classificação **não muda** o serviço da solicitação: o serviço é o informado pelo solicitante. Divergência entre `servico` e `servico_informado` vira o alerta `servico_divergente`; confiança abaixo do limiar (0,6 **[proposta v1]**) vira `classificacao_baixa_confianca`. Quem decide é o revisor.
3. `fora_de_competencia = true` leva o dicionário a `resultado_proposto = fora_de_competencia` (RN12), que o revisor confirma.

**Erros:** `ARGUMENTO_INVALIDO`, `SAIDA_INVALIDA`, `TEMPO_ESGOTADO` (30 s), `FALHA_EXTERNA`.

### T7 `verificar_requisitos`

**Propósito.** Verificar as regras de negócio **em código** e produzir verificações e pendências (docs/02 §7 "Regras de negócio em código"). **Chamada por:** Workflow (etapa `verificar`). **Implementação:** #58, chamando serviços de `seplag_ia.dominio` (docs/02 §9: T7 → `dominio/`). **Atende:** RN02, RN05, RN06, RN07.

**Entrada `EntradaVerificacao`:** `servico: CodigoServico`, `descricao_tamanho: int`, `dados_extraidos` (`dict[str, ValorExtraido]` do contrato do dicionário), `anexos` (lista de `anexo_id`, tipo e `situacao_extracao`), `busca: ResultadoBusca` (saída de T1).

**Saída `ResultadoVerificacao`:** `verificacoes` (lista de `Verificacao` do contrato: `regra`, `situacao` ∈ `atende|nao_atende|nao_verificado`, `detalhe`), `pendencias` (lista de `Pendencia`, **sem** `prazo`), `alertas` (ex.: `duplicidade`).

**Regras:**

| Regra | Verificação |
|---|---|
| RN02 | Descrição ≥ 20 caracteres; cada campo e anexo obrigatório do serviço (via T2). Item faltando → `nao_atende` + pendência (`CAMPO_AUSENTE`, `DOC_AUSENTE`). Item **oficial** cita a fonte no `detalhe`; item de simulação diz "exigência interna desta simulação". `requisitos_levantados = false` → `nao_verificado` com "requisitos do serviço ainda não levantados", **sem** criar pendência |
| RN05 | Mesmo solicitante + mesmo serviço + similaridade ≥ 0,85 em 30 dias (parâmetros de `config/dominio/regras.json`, PR #99) → alerta `duplicidade`. Não bloqueia |
| RN06 | `busca.evidencia_suficiente = false` → `nao_atende` + pendência `FUNDAMENTACAO_INSUFICIENTE` |
| RN07 | Trecho revogado entre as fontes → `detalhe` "norma revogada — contexto histórico"; nunca conta como fundamento |

Sem LLM. Valor ausente **nunca é inventado**: vira pendência (RF03). O `prazo` da pendência fica `null`: quem fixa o prazo é o domínio, ao transicionar para `aguardando_complementacao` (§10, pergunta 4).

**Erros:** `ARGUMENTO_INVALIDO`, `FALHA_EXTERNA` (banco, na RN05). Timeout 5 s.

### T8 `montar_dicionario`

**Propósito.** Montar e validar o `DicionarioResposta` v1 (RF10). **Chamada por:** Workflow (etapa `montar`). **Implementação:** #58.

docs/02 §9 põe T8 antes de T9 (`gerar_minuta_individual(dicionario)`). Mas `minuta_resposta` é obrigatória e não vazia no contrato do dicionário (PR #94), então T8 não consegue produzir um dicionário válido antes da minuta (divergência D5). Por isso, **[proposta v1]**, T8 tem duas operações:

```python
def montar_rascunho(entrada: EntradaDicionario, *, contexto, deps) -> RascunhoDicionario
def finalizar_dicionario(rascunho: RascunhoDicionario, minuta: MinutaIndividual,
                         *, contexto, deps) -> DicionarioResposta
```

- `EntradaDicionario`: `protocolo`, `categoria` (= serviço informado), `dados_extraidos`, `verificacoes`, `pendencias`, `alertas`, `fontes` (lista de `Citacao` montada **só** a partir de trechos de T1, com `indice` 1..n na ordem de relevância).
- `RascunhoDicionario`: todos os campos do `DicionarioResposta` **menos** `minuta_resposta`, `versao`, `situacao`, `revisao` e `execucao`, mais `resultado_proposto` calculado por código:
  1. `fora_de_competencia`, se T6 indicou (RN12);
  2. senão `complementacao_necessaria`, se alguma verificação RN02 deu `nao_atende`;
  3. senão `encaminhar_humano`, se RN06 deu `nao_atende` ou houve conflito de fontes;
  4. senão `orientacao_fornecida`.
- `finalizar_dicionario` junta a minuta, preenche `execucao` (`consolidar_execucao` do PR #103), `situacao` (destino que será pedido em T12), `campos_publicos = [protocolo, categoria, minuta_resposta, fontes]` (mais `pendencias` quando houver) e valida com `DicionarioResposta.model_validate`. `versao` é atribuída pelo domínio ao gravar (T12). `revisao` é sempre `null`: o agente nunca a preenche.

**Erros:** `ARGUMENTO_INVALIDO` (inclusive falha de validação do contrato, ex.: citação sem `chunk_id`). Sem LLM, timeout 2 s.

### T9 `gerar_minuta_individual`

**Propósito.** Redigir a minuta em linguagem simples com citações (RF10, RNF-UX-02). **Chamada por:** Workflow (etapa `minuta`). **Implementação:** #58.

**Entrada `EntradaMinuta`:** `rascunho: RascunhoDicionario`, `orientacao_revisor: str | None` (≤ 2 000 caracteres, de `POST .../reprocessamento`, delimitada com `origem="orientacao_revisor"` e tratada **como dado**, conforme o OpenAPI).

**Saída `MinutaIndividual`:** `texto` (não vazio), `indices_citados` (lista de `int`), `prompt_versao`, `registros` (lista de `RegistroExecucao`).

**Regras:**
1. `gpt-5.6-luna`, prompt `minuta_individual@x.y.z`. Entrada mascarada.
2. Só usa as `fontes` do rascunho. Todo `[n]` do texto precisa existir em `fontes` (G3).
3. A minuta é **proposta**: não comunica decisão ("deferido", "aprovado", "concedido") e não promete prazo que não esteja numa fonte ou marcado como simulação.
4. `resultado_proposto = complementacao_necessaria` **não chama o LLM**: o texto é montado por modelo fixo a partir das pendências (determinístico, revisável) **[proposta v1]**.
5. `resultado_proposto = orientacao_fornecida` sem nenhuma fonte → `FONTE_INSUFICIENTE` (não deveria ocorrer, pois T8 já teria escolhido `encaminhar_humano`).
6. **Guardrail de saída (G3):** esquema, citações ∈ fontes, ausência de PII, escopo. Reprovou → regera **1 vez**. Reprovou de novo → `SAIDA_INVALIDA`. O Workflow **não** vai para `erro_processamento` nesse caso: grava o dicionário com o alerta `minuta_reprovada_validador`, `minuta_resposta` com o texto fixo "A IA não conseguiu redigir uma minuta válida; redija manualmente." e segue para a revisão humana **[proposta v1]**, como a minuta gerencial (§8.4 dos requisitos).

**Erros:** `FONTE_INSUFICIENTE`, `SAIDA_INVALIDA`, `TEMPO_ESGOTADO` (30 s por tentativa), `FALHA_EXTERNA`.

### T12 `encaminhar_revisao`

**Propósito.** Gravar a versão do dicionário gerada pela IA e **pedir** ao domínio a transição de saída do processamento. A ferramenta **não decide**: o domínio valida tudo (docs/02 §9; ADR-003). **Chamada por:** Workflow (etapa `encaminhar`). **Implementação:** #57. **Atende:** RF10, RF11, RN08.

**Entrada `EntradaEncaminhamento`:** `dicionario: DicionarioResposta`, `destino: Literal["aguardando_revisao", "aguardando_complementacao"]`, `ultimo_editor_id: UUID | None` (só no reprocessamento com orientação; ver regra 4). **Nenhum argumento vem do LLM**: a solicitação é a de `contexto.solicitacao_id`. docs/02 §9 escreve `encaminhar_revisao(protocolo)`; o domínio (`MaquinaEstados.transicionar`) trabalha com `solicitacao_id` (divergência D4).

**Saída `ResultadoEncaminhamento`:** `solicitacao_id`, `protocolo`, `situacao` (depois da transição), `versao_dicionario`, `ja_estava_no_destino: bool`.

**Regras:**
1. Chama um serviço de domínio que, **numa única unidade de trabalho**, grava a nova versão em `app.dicionario_resposta` e chama `MaquinaEstados.transicionar(solicitacao_id, de=em_processamento, para=destino, ator=Ator.sistema(), motivo=<código, sem PII>, correlation_id=...)`. Esse serviço ainda não existe; ver §10, pergunta 2.
2. `destino` só aceita os dois valores acima. `erro_processamento` não passa por T12: é pedido pelo tratador de falhas do Workflow (§8.5), também via domínio.
3. Idempotência: se a solicitação já está em `destino` com a mesma versão de conteúdo (hash do dicionário), devolve `ja_estava_no_destino = true` sem gravar. Outra situação → `TransicaoInvalida` do domínio, que vira `ARGUMENTO_INVALIDO` com `motivo="transicao_invalida"`. A rodada termina com `status = "falhou"`, sem retentativa e **sem** pedir `erro_processamento` (a situação mudou por outro caminho e o Workflow não a "conserta").
4. Segregação de funções (RN10): a versão gerada pela IA tem `editado_por = null`, exceto no reprocessamento **com** orientação, em que o editor é quem orientou (OpenAPI, `revisao_reprocessar`). O Workflow repassa `ultimo_editor_id`; T12 não calcula isso.
5. `aguardando_complementacao`: o prazo, a gravação das pendências em `app.solicitacao.pendencias` e o e-mail na outbox são responsabilidade do domínio (Núcleo).

**Erros:** `ARGUMENTO_INVALIDO`, `NAO_ENCONTRADO`, `TEMPO_ESGOTADO` (5 s), `FALHA_EXTERNA`.

### Função interna `extrair_campos` (lacuna de T1–T12)

docs/02 §7 manda "extrair campos (saída estruturada)", mas nenhuma das T1–T12 produz `dados_extraidos` (divergência D6). **[proposta v1]:** função interna da etapa `classificar`, com a mesma disciplina de contrato das ferramentas e sem exposição ao LLM:

- **Entrada:** `servico`, `texto` mascarado (descrição + partes de T4/T5, cada uma com sua origem), `campos_esperados` (de T2).
- **Saída:** `dict[str, ValorExtraido]` com `Origem` (`arquivo_id`, `pagina`, `linha`, `celula`, `trecho` mascarado).
- **Regras:** só campos de `campos_esperados`; valor não encontrado **fica fora** (vira pendência em T7), nunca é inventado (RF03); CPF, e-mail e telefone ficam mascarados. Implementação: #58.

`Origem.arquivo_id` recebe o `anexo_id` (o id que a mesa de revisão usa para baixar o anexo) **[proposta v1; §10, pergunta 9]**.

---

## 6. Ferramentas do relatório (T10–T11)

### T10 `calcular_indicadores`

**Propósito.** Snapshot JSON dos indicadores das views gold para os filtros pedidos (RF07, RF08). **Chamada por:** serviço de relatório (§9). **Implementação:** #59 (sobre as views do Squad Dados). **Atende:** RF08, §8.4 dos requisitos.

**Entrada:** `FiltrosIndicadores` do OpenAPI (`inicio`, `fim` obrigatórios; `servicos`, `situacoes`).
**Saída `Snapshot`:** `filtros` (efetivos), `versao_dados` (hash SHA-256 do JSON canônico do snapshot), `gerado_em`, `indicadores` (lista de `Indicador` do OpenAPI: `codigo`, `nome`, `valor`, `unidade`, `numerador`, `denominador`, `definicao`), `visualizacoes` (códigos G1–G6/T1–T6 resumidos, só agregados).

**Regras:** código SQL sobre as views `gold` (contrato de métricas em `docs/dados/metricas.md`, dono Dados); sem LLM; só dados agregados ou pseudonimizados (RNF-LGPD-08). Defesa em profundidade: exige `relatorio:gerar` em `contexto.permissoes` (a API já checou), senão `SEM_PERMISSAO`.

**Erros:** `ARGUMENTO_INVALIDO` (`fim < inicio`, período acima de 366 dias **[proposta v1]**), `SEM_PERMISSAO`, `TEMPO_ESGOTADO` (15 s), `FALHA_EXTERNA`.

### T11 `gerar_minuta_gerencial`

**Propósito.** Redigir a minuta do relatório gerencial **só com números do snapshot** (RF08). **Chamada por:** serviço de relatório. **Implementação:** #59. **Atende:** RF08, §8.4 dos requisitos.

**Entrada:** `snapshot: Snapshot`, `orientacao_gestor: str | None` (regeração; delimitada como dado).
**Saída `MinutaGerencial`:** `texto_markdown` (seções fixas: Resumo, Indicadores, Tendências observáveis, Pendências, Limitações dos dados, Metadados), `indicadores_usados` (códigos), `alertas` (ex.: `numero_fora_do_snapshot`), `modelo` (`gpt-5.6-terra`), `prompt_versao` (`minuta_gerencial@x.y.z`), `versao_dados`. São os campos do `Relatorio` do OpenAPI.

**Regras (§8.4 dos requisitos):**
1. A única entrada de dados do LLM é o snapshot. O prompt proíbe causalidade sem evidência e número fora do JSON.
2. **Validador em código:** extrai todo número do texto e confere com o snapshot (valores, numeradores, denominadores e metadados de período). Tolerância **[proposta v1]:** igualdade depois de arredondar o valor do snapshot para as casas decimais escritas no texto; percentuais aceitam as formas razão (0,423) e percentual (42,3 %). Números de seção e de lista não contam.
3. Divergiu → regera 1 vez. Persistindo → devolve a minuta com o alerta `numero_fora_do_snapshot` (segue para o gestor com aviso). Nunca publica: a aprovação é do gestor (RF09).

**Erros:** `ARGUMENTO_INVALIDO`, `TEMPO_ESGOTADO` (60 s por tentativa **[proposta v1]**), `FALHA_EXTERNA`. `SAIDA_INVALIDA` só quando o texto não tem as seções fixas depois da regeração.

---

## 7. Serviço de chat (consumido por `mensagens_enviar`)

### 7.1 Assinatura **[proposta v1]**

```python
# seplag_ia.ia.agente.assistente
class EntradaChat(BaseModel):
    conversa_id: UUID
    mensagem_usuario_id: UUID           # mensagem do usuário já gravada pela API
    mensagem_assistente_id: UUID        # gerado pela API; vai no evento "inicio" e no "fim"
    texto: str                          # 1–4000 (MensagemEntrada.texto), ORIGINAL, sem mascarar
    tags: list[CodigoServico]           # 0–3 (MensagemEntrada.tags)
    anexo_ids: list[UUID]               # 0–5 (MensagemEntrada.anexo_ids), ver 7.8
    gerar_titulo: bool                  # true na 1ª mensagem de conversa sem título informado

class ServicoChat:
    def responder(self, entrada: EntradaChat, contexto: ContextoExecucao) -> FluxoChat: ...

class FluxoChat:                        # iterável de eventos, uma única vez
    def __iter__(self) -> Iterator[EventoChat]: ...
    resultado: ResultadoChat | None     # preenchido ao terminar a iteração (como FluxoTexto do PR #103)

class ResultadoChat(BaseModel):
    mensagem_assistente_id: UUID
    texto: str                          # texto final, igual à concatenação dos "delta"
    citacoes: list[Citacao]
    teve_evidencia: bool
    oferta_solicitacao: bool
    servico_sugerido: CodigoServico | None
    bloqueada_por_guardrail: bool
    titulo_sugerido: str | None         # 1–60 caracteres, só se gerar_titulo
    resumo_atualizado: str | None       # novo resumo da conversa, quando recalculado (7.4)
    execucao_id: UUID
    erro: ErroChat | None               # preenchido quando o fluxo terminou com "erro"
```

`EventoChat` é a união dos modelos Pydantic `EventoChatInicio`, `EventoChatDelta`, `EventoChatCitacoes`, `EventoChatFim` e `EventoChatErro`, **idênticos** aos schemas do OpenAPI (variantes fechadas, `tipo` discriminador). A API serializa cada evento como `event: <tipo>` + `data: <json>`; com `Accept: application/json`, consome o mesmo fluxo e devolve `RespostaAssistente` montada a partir de `ResultadoChat`.

`contexto`: `origem="chat"`, `usuario_id` do token, `conversa_id`, `correlation_id`, `prazo_final = agora + 30 s`.

### 7.2 Sequência de eventos (contrato com o OpenAPI)

```text
inicio(mensagem_id) → delta(texto)* → citacoes(lista, possivelmente vazia) → fim(...)
inicio(mensagem_id) → delta(texto)* → erro(problema)        # falha depois do início
```

1. `inicio` é sempre o primeiro evento e traz `mensagem_assistente_id`.
2. `citacoes` é **sempre** emitido antes de `fim`, mesmo com lista vazia **[proposta v1]**, para o cliente não precisar tratar ausência.
3. `fim` traz `mensagem_id`, `teve_evidencia`, `oferta_solicitacao`, `servico_sugerido`, `bloqueada_por_guardrail`.
4. Depois de `fim` ou `erro`, nada mais é emitido.
5. Não há evento de título: o OpenAPI não o prevê e as variantes são fechadas (divergência D1). O título vai em `ResultadoChat.titulo_sugerido`; a API grava e a web atualiza a lista de conversas.

### 7.3 Pipeline de uma mensagem

1. **G1 (entrada):** moderação (`omni-moderation-latest`), detector de injeção e `mascarar()`. Bloqueado → §7.6.
2. **Memória:** janela + resumo (§7.4), lida com dados já mascarados.
3. **Agent** (`gpt-5.6-luna`, persona `persona_assistente@x.y.z`, identifica-se como assistente virtual, RN13) com T1–T3; no máximo 8 chamadas, sem paralelismo, até `prazo_final`.
4. **Decisão por código (o agente aconselha, o código decide):** se nenhuma chamada a T1 trouxe `evidencia_suficiente = true` e a pergunta não é sobre um protocolo do usuário (T3), a resposta é a da política "não encontrei" (§7.5), qualquer que seja o texto do modelo.
5. **G3 (saída) em streaming:** os `delta` passam por um filtro por frase: mascaramento de PII; marcador `[n]` cujo trecho não está entre os recuperados é removido. Como a recuperação termina antes da redação, o conjunto de citações válidas já é conhecido quando sai o primeiro token.
6. `citacoes` com as citações efetivamente usadas no texto, renumeradas 1..n; `revogado = true` quando for o caso (RN07).
7. `fim`. Depois do fluxo: auditoria (§2.8) e preenchimento de `ResultadoChat`.

### 7.4 Memória (RF16) **[proposta v1]**

- Isolada por conversa e por usuário: a IA só lê mensagens de `conversa_id` cujo dono é `contexto.usuario_id`.
- **Janela:** as últimas 6 mensagens (3 pares), mascaradas na leitura.
- **Resumo:** `app.conversa.resumo` (coluna do PR #86). Quando a conversa passa de 10 mensagens, e a cada 6 novas, a IA gera um novo resumo (prompt `resumo_conversa@x.y.z`, até 800 tokens, sem PII) e o devolve em `resumo_atualizado`.
- **Fonte das mensagens:** `app.mensagem` (cifrada), lida por um repositório que a API fornece em `deps`. A IA **não** guarda cópia do conteúdo em outro lugar. Isso diverge do ADR-003 ("Sessões: `PostgresDb` do Agno, schema `agno`"), porque duas cópias do histórico complicariam a eliminação (RF25) e a cifragem (divergência D7). Se o spike #17 mostrar que o Agno precisa do `PostgresDb`, a sessão usa `session_id = conversa_id`, `user_id = usuario_id`, e a eliminação (§7.10) apaga as duas.

### 7.5 Política "não encontrei" (RN06, RN12)

- Sem evidência suficiente: texto padrão do prompt de persona ("Não encontrei essa informação no acervo oficial que consulto..."), `teve_evidencia = false`, `oferta_solicitacao = true`, `servico_sugerido` = tag escolhida ou serviço inferido (se o serviço aceita solicitação formal, via T2), `citacoes = []`.
- Fora do escopo da SEPLAG (RN12): recusa educada; canal de outro órgão só se houver fonte no acervo.
- Pergunta sobre o próprio protocolo (T3): a fonte é o sistema, não o acervo. **[proposta v1]:** `teve_evidencia = true` e `citacoes = []` (ver §10, pergunta 6).
- Nunca "resposta conclusiva" sem evidência e nunca decisão não aprovada (RF06).

### 7.6 Bloqueio por guardrail

Moderação, injeção na mensagem ou PII de terceiros em excesso: o fluxo **não é erro**. Emite `inicio`, um `delta` com a resposta segura padrão, `citacoes` vazio e `fim` com `bloqueada_por_guardrail = true`, `teve_evidencia = false`, `oferta_solicitacao = false`. O motivo vai só para a auditoria (código, sem texto).

### 7.7 Erros e mapeamento para a API

Os erros **antes** de chamar a IA são da API: conversa inexistente ou alheia (404), validação (422), limite de 20/min (429), aceite pendente (403).

Dentro do serviço:

| Situação | Comportamento do serviço | O que a API faz |
|---|---|---|
| LLM ou banco indisponível (`FALHA_EXTERNA`) **antes** do primeiro `delta` | Resposta degradada: "Não consegui consultar agora..." + `oferta_solicitacao = true`, `teve_evidencia = false` (RNF-QUA-06) | Nada especial: é uma resposta normal |
| `TEMPO_ESGOTADO` antes do primeiro `delta` | Igual à linha acima | Idem |
| Falha ou tempo esgotado **depois** de `delta` | Evento `erro` e `ResultadoChat.erro = ErroChat(codigo, detalhe)` | Converte `ErroChat` em `Problema` (`correlation_id` da requisição) e **não** grava a mensagem do assistente como completa |
| Erro de programação (exceção não prevista) | Evento `erro` com `FALHA_EXTERNA` | Idem; log com `execucao_id` |

O `EventoChatErro.problema` precisa de `type`, `title`, `status` e `correlation_id`. **[proposta v1]:** a IA emite `ErroChat(codigo, detalhe)` e a API monta o `Problema`. Mapeamento sugerido: `TEMPO_ESGOTADO` → `type .../assistente-tempo-esgotado`, `status 504`; `FALHA_EXTERNA` e `SAIDA_INVALIDA` → `type .../assistente-indisponivel`, `status 503`. O `type` é URI livre no OpenAPI, então os valores novos são compatíveis, mas precisam do aceite do Núcleo (§10, pergunta 8). Se a requisição for `application/json`, o mesmo erro vira resposta HTTP com esse `Problema`.

### 7.8 Anexos na mensagem do chat

`MensagemEntrada.anexo_ids` existe no OpenAPI, mas nenhuma fonte diz o que o chat faz com eles (divergência D8). **[proposta v1]:** na v1 o serviço de chat **não lê** anexos. Eles ficam ligados à mensagem (`app.anexo.mensagem_id`) para uso no atalho "abrir solicitação formal". Se houver anexos, o agente diz que anexos são analisados na solicitação formal e oferece abri-la (`oferta_solicitacao = true`).

### 7.9 Serviços auxiliares de áudio (RF18) **[proposta v1]**

```python
# seplag_ia.ia.extracao.audio
def transcrever(conteudo: bytes, mime: str, *, contexto: ContextoExecucao) -> TranscricaoChat
    # TranscricaoChat: texto, duracao_segundos. Erros: ARQUIVO_INVALIDO, TEMPO_ESGOTADO, FALHA_EXTERNA
def sintetizar(texto: str, *, contexto: ContextoExecucao) -> Iterator[bytes]
    # MP3 em pedaços (streaming). texto > limite de config → LIMITE_EXCEDIDO (a API responde 422 texto-longo-para-audio)
```

Consumidos por `audio_transcrever` e `audio_sintetizar`. A API valida tipo, *magic bytes* e tamanho antes; a IA não grava o áudio. A síntese recebe só o corpo da resposta, sem as citações (OpenAPI).

### 7.10 Eliminação de dados (RF25, exclusão de conversa) **[proposta v1]**

```python
def eliminar_conversa(conversa_id: UUID, *, contexto: ContextoExecucao) -> None
def eliminar_dados_usuario(usuario_id: UUID, *, contexto: ContextoExecucao) -> None
```

Apagam o que a IA guarda **fora** de `app.*`: sessões do Agno (se existirem), caches de resposta por hash. A API chama na mesma operação de `conversas_excluir` e na exclusão de `titular_pedir_exclusao`. `audit.*` é preservado (só metadados, sem conteúdo), conforme a descrição de `conversas_excluir`. São idempotentes.

### 7.11 Quem faz o quê

| Responsabilidade | Dono |
|---|---|
| Autenticação, `chat:usar`, rate limit, conversa do usuário (404) | API (Núcleo) |
| Gravar a mensagem do usuário (cifrada) antes de chamar a IA | API |
| Gerar `mensagem_assistente_id` | API |
| Mascarar PII antes de qualquer LLM (G1) | **IA** |
| Moderação, injeção, escopo, filtro de saída (G1, G3) | IA (#55) |
| Serializar SSE e montar `Problema` | API |
| Gravar a mensagem do assistente, as citações (`app.citacao`), as flags, o título e o resumo, a partir de `ResultadoChat` | API |
| Gravar `audit.execucao_agente`, `audit.chamada_ferramenta`, `audit.chamada_llm` | IA |

---

## 8. Workflow `ProcessarSolicitacao`

### 8.1 Assinatura **[proposta v1]**

```python
# seplag_ia.ia.agente.workflow_solicitacao
class EntradaWorkflow(BaseModel):
    solicitacao_id: UUID
    motivo: Literal["criacao", "complementacao", "reprocessamento", "retentativa", "retomada"]
    orientacao: str | None = None       # ≤ 2000, só em "reprocessamento" (dado não confiável)
    ultimo_editor_id: UUID | None = None  # quem orientou o reprocessamento (RN10); None sem orientação

def processar_solicitacao(entrada: EntradaWorkflow, contexto: ContextoExecucao) -> ResultadoWorkflow

class ResultadoWorkflow(BaseModel):
    solicitacao_id: UUID
    protocolo: str
    status: Literal["concluido", "pausado", "em_andamento_por_outro", "nao_aplicavel", "falhou"]
    situacao: SituacaoSolicitacao       # situação ao final desta invocação
    rodada: int
    versao_dicionario: int | None
    resultado_proposto: ResultadoProposto | None
    etapas: list[ResumoEtapa]           # etapa, status, reaproveitada (bool), tentativas, latencia_ms
    alertas: list[str]
    custo_usd: float | None             # None se algum custo for desconhecido (PR #103)
    execucao_id: UUID
```

`contexto`: `origem="workflow"`, `usuario_id=None` (ator sistema), `permissoes` vazio, `solicitacao_id`, `correlation_id` da requisição ou do job, `prazo_final` = início + 240 s **[proposta v1]** (folga sobre os 300 s da Vercel).

### 8.2 Quem dispara e quem faz a transição de entrada

| Motivo | Quem chama | Transição **antes** da chamada | Feita por |
|---|---|---|---|
| `criacao` | API, depois de `solicitacoes_criar` | nenhuma (fica `recebida`) | — |
| `complementacao` | API, depois de `solicitacoes_complementar` | `aguardando_complementacao → em_processamento` | API (ator solicitante) |
| `reprocessamento` | API, `revisao_reprocessar` | `em_correcao → em_processamento` | API (ator equipe, `minuta:editar`) |
| `retentativa` | API (`revisao_reprocessar` a partir de erro) ou job (`retentativa_erro_processamento`) | `erro_processamento → em_processamento` | API (equipe) ou job (sistema) |
| `retomada` | job, `retomar_processamento` (parada há mais de 30 min, `config/dominio/regras.json`) | nenhuma | — |

A primeira etapa do Workflow (`iniciar`) faz `recebida → em_processamento` (ator sistema, tabela de `dominio/estados.py`) quando a solicitação ainda está em `recebida`. Se já está em `em_processamento`, segue. **Qualquer outra situação** → `status = "nao_aplicavel"`, nada é feito (o Workflow não tenta "consertar" estados).

### 8.3 Etapas

```mermaid
sequenceDiagram
    autonumber
    participant API as API / job (Núcleo)
    participant WF as Workflow (IA)
    participant CK as Checkpoints
    participant F as Ferramentas
    participant D as dominio (Núcleo)
    API->>WF: processar_solicitacao(entrada, contexto)
    WF->>CK: trava a solicitação (1 execução por vez)
    WF->>D: recebida → em_processamento (se preciso)
    loop etapas: extrair, transcrever, classificar, buscar, verificar, montar, minuta
        WF->>CK: etapa concluída com a mesma chave de entrada?
        alt sim
            CK-->>WF: reaproveita a saída
        else não
            WF->>F: chama a ferramenta (até 2 novas tentativas em falha técnica)
            WF->>CK: grava saída e status da etapa
        end
    end
    WF->>F: T12 encaminhar_revisao(dicionario, destino)
    F->>D: grava versão + transição (uma transação)
    WF-->>API: ResultadoWorkflow
```

| # | Etapa | Ferramenta(s) | Saída no checkpoint | Timeout |
|---|---|---|---|---|
| 0 | `iniciar` | domínio | situação | 5 s |
| 1 | `extrair` | T4 por anexo não-áudio | `TextoExtraido` por anexo | 60 s/anexo |
| 2 | `transcrever` | T5 por anexo de áudio | `Transcricao` por anexo | 60 s/anexo |
| 3 | `classificar` | T6 + `extrair_campos` | `Classificacao`, `dados_extraidos` | 30 s cada |
| 4 | `buscar` | T1 (consulta = descrição mascarada + serviço) | `ResultadoBusca` (ids e scores; textos relidos do índice) | 8 s |
| 5 | `verificar` | T7 (usa T2) | `ResultadoVerificacao` | 5 s |
| 6 | `montar` | T8 `montar_rascunho` | `RascunhoDicionario` | 2 s |
| 7 | `minuta` | T9 + T8 `finalizar_dicionario` | `DicionarioResposta` | 30 s/tentativa |
| 8 | `encaminhar` | T12 | `ResultadoEncaminhamento` | 5 s |

Os timeouts são **[proposta v1]**. Destino de T12: `aguardando_complementacao` quando `resultado_proposto = complementacao_necessaria`; senão `aguardando_revisao`. A ordem segue o pedido da issue e docs/02 §7 (bloco E3: RAG antes das regras). O diagrama de docs/02 §7 mostra "faltou dado" saindo **antes** do RAG; aqui a verificação RN02 roda depois da busca porque RN06 e RN07 precisam dela (divergência D9). Uma busca a mais no caminho da complementação custa pouco.

Antes de cada etapa, o Workflow confere o tempo que resta até `prazo_final`. Se não couber o timeout da etapa, para **sem erro** com `status = "pausado"`: a solicitação continua `em_processamento` e o checkpoint guarda o ponto de parada (§10, pergunta 1, trata de quem continua).

### 8.4 Checkpoints e idempotência **[proposta v1]**

Não há tabela de checkpoint nas migrações do PR #86. Proposta para o Squad Dados (rascunho de handoff no relatório da #15):

```text
app.processamento_etapa
  solicitacao_id  uuid  FK app.solicitacao
  rodada          int   -- sobe 1 a cada complementacao/reprocessamento/retentativa
  etapa           text  -- iniciar|extrair|transcrever|classificar|buscar|verificar|montar|minuta|encaminhar
  chave_entrada   text  -- sha256 da entrada canônica da etapa
  status          text  -- concluida|erro
  saida_cifrado   bytea -- saída da etapa (pode conter texto de anexo: cifrada como app.mensagem)
  erro_codigo     text  -- código de ErroFerramenta, sem PII
  tentativas      smallint
  execucao_id     uuid  FK audit.execucao_agente
  concluida_em    timestamptz
  UNIQUE (solicitacao_id, rodada, etapa)
```

Regras:
1. **Uma execução por solicitação:** trava consultiva (`pg_try_advisory_xact_lock` pelo id) ou `SELECT ... FOR UPDATE SKIP LOCKED`. Se outra execução já trava, devolve `status = "em_andamento_por_outro"` sem fazer nada. O job (entrega possivelmente duplicada, OpenAPI `jobs_diario_cron`) e a API podem disparar ao mesmo tempo.
2. **Retomada:** etapa `concluida` na rodada atual com a mesma `chave_entrada` é **reaproveitada**, não reexecutada. Na retomada, o Workflow continua da primeira etapa não concluída (OpenAPI `TarefaJob.retomar_processamento`: "retoma do último checkpoint").
3. **Nova rodada:** `complementacao`, `reprocessamento` e `retentativa` abrem rodada nova. Etapas cuja entrada não mudou continuam reaproveitáveis pelo hash (ex.: extração de anexos já lidos), porque T4 e T5 são idempotentes por `sha256`.
4. **Sem duplicar resposta (RF12):** T12 é idempotente (§T12). Uma rodada grava no máximo uma versão do dicionário.

### 8.5 Retentativas e falhas

- Por etapa, falha técnica (`TEMPO_ESGOTADO`, `FALHA_EXTERNA`): até **2 novas tentativas** com backoff exponencial (1 s, 2 s **[proposta v1]**) dentro de `prazo_final` (RF12).
- Esgotou, ou erro não retentável (`ARGUMENTO_INVALIDO`, `SEM_PERMISSAO`): o tratador de falhas pede ao domínio `em_processamento → erro_processamento` (ator sistema, `motivo` = código da etapa e do erro, sem PII), grava `audit.execucao_agente.status = erro` e devolve `status = "falhou"`. O checkpoint preserva o que já foi feito (docs/02 §7: "estado preservado → retentativa idempotente").
- Erros que **não** levam a `erro_processamento`: `ARQUIVO_INVALIDO` (vira pendência), `SAIDA_INVALIDA` em T9 (vai à revisão com alerta), `LIMITE_EXCEDIDO` (alerta).
- Quantas vezes o job tenta de novo uma solicitação em `erro_processamento`, e com que espaçamento, é política do job (Núcleo); ver §10, pergunta 14.

### 8.6 O que fica persistido

| Dado | Onde | Quem grava |
|---|---|---|
| Situação e histórico | `app.solicitacao`, `app.historico_situacao`, `audit.evento` | domínio (`MaquinaEstados`) |
| Versão do dicionário (com minuta) | `app.dicionario_resposta` | domínio, chamado por T12 |
| Pendências e prazo | `app.solicitacao.pendencias`, `prazo` | domínio, na transição para `aguardando_complementacao` |
| `situacao_extracao` dos anexos | `app.anexo` | Workflow, por repositório (dado, não estado) |
| Saídas das etapas | `app.processamento_etapa` (proposta) | Workflow |
| Execução, ferramentas, LLM | `audit.*` | IA |

### 8.7 Erros vistos pela API

O Workflow não levanta exceção para a API em falha de etapa: devolve `ResultadoWorkflow` com `status`. Ele só levanta erro de domínio antes de começar:
- solicitação inexistente → `NaoEncontrado` (404, se a API chamar de forma síncrona);
- falha de infraestrutura ao travar ou ler o checkpoint → `ErroFerramenta(FALHA_EXTERNA)`; a API responde 503 `servico-indisponivel` e o job registra `status = erro` na tarefa.

As rotas `revisao_reprocessar` (202) e `solicitacoes_criar` (201) **não esperam** o resultado do Workflow para responder.

---

## 9. Serviço de relatório (consumido por `relatorios_gerar` e `relatorios_regerar`) **[proposta v1]**

```python
# seplag_ia.ia.relatorio.minuta_gerencial
def gerar_relatorio(filtros: FiltrosIndicadores, *, contexto: ContextoExecucao,
                    orientacao: str | None = None) -> RelatorioGerado
# RelatorioGerado = MinutaGerencial (T11) + snapshot (T10)
```

Fluxo: T10 → T11 (validador e regeração) → devolve. A API grava o relatório e a versão (`aguardando_revisao`), cuida da idempotência por `Idempotency-Key` (o LLM não é chamado de novo na repetição) e decide sobre a aprovação (RF09, RN09). `contexto.origem="relatorio"`, `usuario_id` do gestor, `permissoes` com `relatorio:gerar`. Erros: os de T10 e T11; `FALHA_EXTERNA` e `TEMPO_ESGOTADO` → 503 na API.

---

## 10. Perguntas para o Núcleo (decisões pendentes)

Nada abaixo está decidido. Até a resposta, vale a proposta indicada no texto.

1. **Disparo e continuação do Workflow na Vercel.** A API chama o Workflow de forma síncrona, por `BackgroundTasks` ou por outro meio? Se a invocação terminar (`pausado` ou timeout de 300 s), quem continua? Hoje só o job **diário** retoma, e uma solicitação pode esperar até 24 h.
2. **Serviço de domínio para T12.** Quem implementa o serviço que grava a versão do dicionário **e** pede a transição na mesma transação? É parte da #31 (serviço de revisão)? Assinatura sugerida: `registrar_resultado_processamento(solicitacao_id, dicionario, destino, ultimo_editor_id, correlation_id) -> (situacao, versao)`.
3. **Complementação sem revisão humana.** `em_processamento → aguardando_complementacao` é do ator sistema (`dominio/estados.py`). Confirma que as pendências **determinísticas** (de T7, sem LLM) podem ir ao solicitante sem aprovação humana? (CLAUDE.md regra 5 fala de "liberação de respostas".)
4. **Prazo das pendências.** O domínio calcula o prazo (`prazo_complementacao_dias` do catálogo, America/Cuiaba) ao transicionar, e T7 deixa `prazo = null`?
5. **Memória do chat.** Confirma `app.mensagem` + `app.conversa.resumo` como única memória, no lugar do `PostgresDb` do Agno do ADR-003? Se sim, o ADR-003 precisa de revisão (decisão final no spike #17).
6. **`teve_evidencia` em respostas de andamento (SEP10).** `EventoChatFim.teve_evidencia` é `boolean` obrigatório, mas `Mensagem.teve_evidencia` aceita `null`. Proposta: `true` quando a fonte é o próprio protocolo do usuário. Ou preferem `null` (mudança no evento `fim`)? Isso afeta o G6 do dashboard.
7. **Título da conversa.** Basta a web recarregar `GET /v1/conversas` depois do `fim`, ou querem um evento `titulo` no SSE? O evento exige mudança de contrato, porque as variantes de `EventoChat` são fechadas.
8. **Tipos de problema do chat.** Aceitam `.../assistente-indisponivel` (503) e `.../assistente-tempo-esgotado` (504) para o evento `erro`?
9. **`Origem.arquivo_id` no dicionário.** Guarda o `anexo_id` (id que a mesa de revisão usa para baixar), e não o `bronze.arquivo.id`?
10. **Limite de 8 chamadas (RF12) no Workflow.** Proposta: o teto de 8 vale para chamadas **decididas pelo LLM** (chat). O Workflow não tem chamadas decididas pelo LLM; seu teto é o número fixo de etapas (8, sem contar `iniciar`) e o de anexos da solicitação. Concordam com essa leitura?
11. **Anexos na mensagem do chat.** Na v1 o chat não lê anexos (§7.8). Concordam, ou o chat deve analisá-los?
12. **Relatório.** O serviço de relatório (§9) fica fora do Workflow da solicitação, ao contrário do desenho de docs/02 §9. Concordam?
13. **Mascaramento de matrícula e nomes de terceiros (RNF-LGPD-03).** `core.privacidade.mascarar` (Núcleo) cobre só CPF, e-mail e telefone. Estendem o `mascarar`, ou a IA adiciona uma camada própria em `ia/guardrails` (#55)?
14. **Retentativa automática de `erro_processamento` pelo job.** Qual o máximo de rodadas automáticas antes de deixar só a retentativa manual?

---

## 11. Divergências entre as fontes

| # | Onde | Divergência | Tratamento neste contrato |
|---|---|---|---|
| D1 | Pedido da issue × OpenAPI `EventoChat` | Não existe evento de título no SSE (variantes fechadas) | Título em `ResultadoChat`; pergunta 7 |
| D2 | OpenAPI `Citacao` × `dominio.contratos.Citacao` (PR #94) × `app.citacao` (PR #86) | `chunk_id` opcional no OpenAPI e no banco, obrigatório no dicionário | O chat e o Workflow **sempre** preenchem `chunk_id` |
| D3 | docs/02 §9 (T4, T5 com `arquivo_id`) × OpenAPI (`anexo_id`) × banco (`app.anexo.id` e `app.anexo.arquivo_id`) | Identificador do arquivo | T4/T5 recebem `anexo_id`; pergunta 9 |
| D4 | docs/02 §9 `encaminhar_revisao(protocolo)` × `MaquinaEstados.transicionar(solicitacao_id, ...)` | Identificador e destino (o nome sugere só revisão; também leva à complementação) | `solicitacao_id` do contexto e `destino` com 2 valores |
| D5 | docs/02 §9 (T8 antes de T9) × `DicionarioResposta.minuta_resposta` obrigatória | Dicionário não fica válido antes da minuta | T8 em duas operações (rascunho e finalização) |
| D6 | docs/02 §7 (extrair campos) × T1–T12 | Nenhuma ferramenta produz `dados_extraidos` | Função interna `extrair_campos` |
| D7 | ADR-003 (`PostgresDb`, schema `agno`) × PR #86 (`app.mensagem` cifrada + `app.conversa.resumo`) | Duas memórias possíveis | Memória em `app.*`; pergunta 5 |
| D8 | OpenAPI `MensagemEntrada.anexo_ids` × docs/02 §8 | Nenhuma fonte diz o que o chat faz com anexos | Chat não lê anexos na v1; pergunta 11 |
| D9 | docs/02 §7 ("faltou dado" antes do RAG) × §7 bloco E3 (RN02 depois do RAG) | Ordem da verificação | Verificação depois da busca |
| D10 | docs/02 §9 (T10/T11 sob o Workflow) × OpenAPI (`relatorios_gerar` separado) | Onde fica o relatório | Serviço de relatório próprio; pergunta 12 |
| D11 | RF12 ("8 chamadas por execução") × Workflow com até 10 anexos | O teto não cabe no Workflow | Pergunta 10 |
| D12 | RNF-LGPD-03 × `core.privacidade.mascarar` | Matrícula e nomes não são mascarados | Pergunta 13 |
| D13 | `audit.chamada_llm` (`tokens_*` e `custo_usd` `NOT NULL DEFAULT 0`, PR #86) × `RegistroExecucao` (PR #103: `None` = desconhecido, "nunca 0 por falta de dado") | Custo desconhecido viraria 0 no banco | A decidir na #100 (`RegistradorPostgres`), com o Squad Dados |
| D14 | `audit.chamada_ferramenta.status` (`ok`, `erro`, `tempo_esgotado`) × códigos de erro da §2.9 | O banco não guarda o código | Código em `saida` (§2.8) |
| D15 | Mensagem do chat: ADR-003 "timeout 30 s" × `ClienteLLM` (30 s **por chamada**, sem orçamento total) | Uma chamada pode consumir todo o prazo | Prazo controlado pelo chat; `prazo_total_s` na #54 |

---

## 12. Rastreabilidade

| Item | RF / RN / RNF | Issue | Guardrails |
|---|---|---|---|
| T1 `buscar_acervo` | RF05, RF06, RN06, RN07 | #53 (chunks: #52) | G2 (tags), G3 (citação ∈ recuperados) |
| T2 `consultar_servico` | RF06, RF17, RN02, RN12 | #54 | G2 (enum) |
| T3 `consultar_andamento` | RF06, RF19, RN11, RNF-SEG-09 | #60 | G2 (fundamento, anti-enumeração) |
| T4 `extrair_arquivo` | RF02, RF03, RN05 | #56 | G1 (injeção em anexo → alerta) |
| T5 `transcrever_audio` | RF02, RF18 | #56 | G1 |
| T6 `classificar_solicitacao` | RF03, RN12 | #58 | G1 (mascarar), G3 (esquema) |
| `extrair_campos` (interna) | RF03 | #58 | G1, G3 |
| T7 `verificar_requisitos` | RN02, RN05, RN06, RN07 | #58 | código (sem LLM) |
| T8 `montar_dicionario` | RF10 | #58 (contrato: #82/PR #94) | G3 (esquema) |
| T9 `gerar_minuta_individual` | RF10, RNF-UX-02, RN06 | #58 | G1, G3 (citações, PII, escopo) |
| T10 `calcular_indicadores` | RF07, RF08, RNF-LGPD-08 | #59 | código (sem LLM) |
| T11 `gerar_minuta_gerencial` | RF08, RF09 | #59 | G3 (validador de números) |
| T12 `encaminhar_revisao` | RF10, RF11, RN08, RN10 | #57 | domínio valida a transição |
| Serviço de chat | RF06, RF16, RF17, RF18, RN06, RN11, RN12, RN13, RNF-UX-07, RNF-QUA-06 | #54 (guardrails: #55) | G1, G2, G3 |
| Workflow | RF03, RF10, RF11, RF12 | #57 | G1, G2, G3 |
| Auditoria | RF12, RNF-QUA-04 | #16/PR #103, #100 | — |
| Eliminação de dados | RF25, RNF-LGPD-05 | #54 | — |

## 13. Dependências de outros squads

| Squad | O que este contrato precisa | Situação |
|---|---|---|
| Núcleo | Respostas da §10; serviço de domínio de T12 (pergunta 2); repositório de mensagens para a memória | pendente |
| Dados | `rag.chunk` com `chunk_id`, `documento_id`, `titulo`, `url`, `pagina`, `data_acesso`, `servicos`, `vigente`/`revogado`, `autorizado`, versão ativa, `tsvector` em português, `embedding vector(1536)`, `versao_chunker`, `modelo_embedding` (docs/02 §12); tabela de checkpoint (§8.4); views gold e `docs/dados/metricas.md` (T10); campos `requisitos_levantados` e `parametro_interno_simulacao` do catálogo (#44) | `rag.chunk` só tem o schema criado; o resto está pendente |
| Experiência | Nenhuma mudança: os eventos seguem o OpenAPI 1.2.0 | — |
