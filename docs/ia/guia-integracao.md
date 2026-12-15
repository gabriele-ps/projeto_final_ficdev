# Guia de integração da IA (para o Núcleo e a Experiência)

Este guia mostra como a API da #30 (Núcleo) e as telas da #66 (Experiência) chamam as três peças de IA: o serviço de chat, o Workflow `ProcessarSolicitacao` e a ferramenta `consultar_andamento`.

> **Estado em 14/12/2026:** o código está nos PRs abertos #155 (chat, pilha #153 → #154 → #155), #161 (Workflow, pilha #158 → #159 → #161) e #163 (`consultar_andamento`). Os nomes abaixo são os desses PRs. Se algo mudar na revisão, este guia é atualizado no mesmo PR.

Regras que valem para as três peças:
- **Quem é o usuário vem do token** (`ContextoRequisicao`), nunca do texto nem do LLM.
- **O LLM não muda estado.** Toda transição passa pelo domínio (`MaquinaEstados`), com `Ator.sistema()`.
- **Nada de conteúdo em log.** As chamadas de LLM devolvem `RegistroExecucao`, só com metadados (modelo, prompt, tokens, custo e latência), para gravar em `audit.execucao_agente`.
- **Dados pessoais:** o cliente LLM mascara CPF, e-mail e telefone antes de enviar à OpenAI. Quem chama não precisa mascarar, mas também não deve logar o texto.

---

## 1. Serviço de chat (`seplag_ia.ia.agente`, PR #155)

Atende RF06, RF16, RN06 e RN13. É o que o `POST /v1/conversas/{conversa_id}/mensagens` chama.

### Montagem (uma vez, no startup da API)

```python
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.ia.agente import MotorRag, ServicoChat
from seplag_ia.ia.llm import ClienteOpenAI, carregar_configuracao_llm
from seplag_ia.ia.rag import (
    MAX_TOKENS_ACERVO_GEMINI,
    BuscadorMemoria,
    Indexador,
    RepositorioChunksMemoria,
    carregar_acervo_gemini,
)

cliente = ClienteOpenAI(carregar_configuracao_llm())  # lê OPENAI_API_KEY do ambiente
repo = RepositorioChunksMemoria()  # rag.chunk no Postgres: #152
Indexador(cliente, repo, max_tokens=MAX_TOKENS_ACERVO_GEMINI).indexar(carregar_acervo_gemini(autorizar=True))
servico_chat = ServicoChat(MotorRag(BuscadorMemoria(repo, cliente), cliente), cliente, carregar_catalogo())
```

A indexação é idempotente: rodar de novo com o mesmo acervo não chama o LLM. Se a curadoria revogar ou desautorizar um documento, a reindexação tira esse documento da busca sem recalcular embeddings.

### Por mensagem

**Entrada** (`EntradaChat`):

| Campo | Tipo | Regra |
|---|---|---|
| `conversa_id` | UUID | da rota |
| `texto` | str, 1 a 4000 | texto original do usuário (o cliente mascara antes de enviar) |
| `tags` | lista de `SEP01`…`SEP10`, até 3 | as pílulas do topo do chat; filtram a busca |
| `historico` | lista de `MensagemConversa(papel, texto)` | últimas mensagens da conversa |
| `resumo` | str ou None | o `resumo_atualizado` gravado antes |
| `gerar_titulo` | bool | `True` na 1ª mensagem da conversa |
| `anexos` | lista de `AnexoChat(nome_arquivo, tipo)`, até 10 | anexos já validados pela API (#177): **só nome e tipo**, nunca o conteúdo. Com anexo, a resposta ganha um aviso fixo que cita o nome mascarado, não diz que leu o arquivo e convida a abrir a solicitação formal; `oferta_solicitacao = true`. O nome não vai ao LLM. Detalhes em `docs/ia/ferramentas.md` §7.8. |

```python
from seplag_ia.ia.agente import AnexoChat, EntradaChat
from seplag_ia.ia.extracao.modelos import TipoArquivo

r = servico_chat.responder(
    EntradaChat(
        conversa_id=conversa_id,
        texto="Onde eu tiro meu holerite de servidor do estado pela internet?",
        tags=["SEP04"],
        historico=[],
        resumo=None,
        gerar_titulo=True,
        anexos=[AnexoChat(nome_arquivo="holerite-marco.pdf", tipo=TipoArquivo.PDF)],  # opcional
    )
)
```

**Saída** (`ResultadoChat`), exemplo com evidência:

```json
{
  "texto": "Você pode tirar o holerite pelo Aplicativo MT Cidadão, pelo Portal MT Cidadão ou pelo Novo Portal do Servidor [1].",
  "citacoes": [{
    "indice": 1, "documento_id": "SEP04-DOC-001", "chunk_id": "SEP04-DOC-001-c0001",
    "titulo": "…", "url": "https://…", "trecho": "…", "pagina": null,
    "data_acesso": "2026-12-…", "revogado": false
  }],
  "teve_evidencia": true,
  "oferta_solicitacao": false,
  "servico_sugerido": null,
  "titulo_sugerido": "Holerite pela internet",
  "resumo_atualizado": null,
  "execucao_id": "…",
  "registros": ["RegistroExecucao…"]
}
```

Exemplo **sem evidência** (RN06): a decisão é do código, não do modelo.

```json
{
  "texto": "Não encontrei essa informação no acervo. Posso abrir uma solicitação para a equipe da SEPLAG-MT analisar o seu caso.",
  "citacoes": [], "teve_evidencia": false, "oferta_solicitacao": true,
  "servico_sugerido": "SEP07"
}
```

`servico_sugerido` só aparece quando uma tag é de um serviço ativo que aceita solicitação formal (SEP01, SEP06, SEP07 ou SEP09). A pergunta "quem é você?" recebe a apresentação fixa (RN13), sem chamar o LLM.

**O que a API faz com a saída**
1. Grava a mensagem do assistente com `texto`, `citacoes` e `teve_evidencia`. O `teve_evidencia` alimenta o G6 e a T4 da gold.
2. Se vier `titulo_sugerido`, grava como título da conversa. Se vier `resumo_atualizado`, grava como resumo (já vem mascarado).
3. Com banco, abre e fecha uma linha em `audit.execucao_agente` por resposta. Cada chamada ao LLM vai para `audit.chamada_llm` pelo `RegistradorPostgres`, ligada a ela (#218). Não é preciso gravar `registros`.
4. Envia ao front os eventos SSE `inicio`, `delta` (o `texto`; por enquanto inteiro, num só delta), `citacoes` e `fim`.

**Erros**

| Situação | O que acontece | O que a API devolve |
|---|---|---|
| Busca ou redação falham na OpenAI (rede, limite, prazo de 60 s) | `ErroLLM(tipo, registro)` | evento SSE `erro` com mensagem de indisponibilidade; grava o `erro.registro` |
| Título ou resumo falham | nada: a resposta segue, sem título e sem resumo | normal |
| Texto vazio, mais de 4000 caracteres ou mais de 3 tags | `ValidationError` do Pydantic | 422 (valide antes, pelo contrato) |
| Modelo não cita, ou cita uma fonte que não existe | vira "não encontrei" com oferta | normal |

**O que a Experiência mostra (#66)**
- Cada citação com título, trecho, link (`url`) e data de acesso. Se `revogado` for verdadeiro, mostre o aviso "norma revogada".
- Com `oferta_solicitacao`, mostre o botão "Abrir solicitação", com o serviço já escolhido quando houver `servico_sugerido`.
- Indique sempre que é um assistente de IA e um protótipo, não um canal oficial.

---

## 2. Workflow `ProcessarSolicitacao` (`seplag_ia.ia.workflow`, PR #161)

Atende RF02, RF03, RF10, RF11 e RF12. Processa uma solicitação recebida: extrai os anexos, classifica, gera o `DicionarioResposta` com a minuta e encaminha para revisão humana.

### O que o Núcleo implementa: `PortaSolicitacao`

| Método | Contrato |
|---|---|
| `carregar(solicitacao_id) -> DadosSolicitacao` | protocolo, serviço, **descrição já decifrada**, situação, campos, anexos (`anexo_id`, `tipo` MIME, `nome_arquivo`), campos obrigatórios. `LookupError` se não existir |
| `conteudo_anexo(solicitacao_id, anexo_id) -> bytes \| None` | bytes **só se** o anexo for desta solicitação (filtro no SQL); senão `None` |
| `marcar_extracao(anexo_id, "concluida" \| "erro")` | grava `app.anexo.situacao_extracao` |
| `salvar_dicionario(solicitacao_id, dicionario)` | grava a versão; idempotente por `protocolo` + `versao` |
| `transicionar(solicitacao_id, de, para, motivo)` | chama a `MaquinaEstados` com `Ator.sistema()`; pode recusar (levantar) |
| `registrar_execucao(execucao: dict)` | grava a linha de `audit.execucao_agente` (só metadados) |

### Disparo

```python
from seplag_ia.ia.extracao import Extrator, TranscritorOpenAI, VisaoOpenAI
from seplag_ia.ia.workflow import ProcessarSolicitacao

workflow = ProcessarSolicitacao(
    porta,  # do Núcleo
    Extrator(
        visao=VisaoOpenAI(sdk_openai), transcritor=TranscritorOpenAI(sdk_openai)
    ),  # sdk_openai = openai.OpenAI()
    cliente=cliente,  # ClienteLLM
    buscar_fontes=buscar_fontes,  # T1 do RAG; sem ela, dicionário sai encaminhar_humano
)
resultado = workflow.executar(solicitacao_id)
```

Dispare depois do `POST /v1/solicitacoes` (em segundo plano, fora da requisição), no job diário (para as que ficaram `em_processamento`) e no reprocessamento. Pode chamar de novo à vontade: uma solicitação fora de `recebida` ou `em_processamento` é ignorada, e uma execução interrompida retoma de onde parou.

**Saída** (`ResultadoWorkflow`):

```json
{
  "execucao_id": "…",
  "status": "concluida",
  "situacao_final": "aguardando_revisao",
  "etapas": [
    {"etapa": "extrair", "status": "concluida", "latencia_ms": 8120},
    {"etapa": "gerar_dicionario", "status": "concluida", "latencia_ms": 5340},
    {"etapa": "encaminhar", "status": "concluida", "latencia_ms": 12}
  ],
  "erro": null,
  "dicionario": {"versao": 1, "situacao": "aguardando_revisao", "resultado": "orientacao_fornecida", "…": "…"}
}
```

| `status` | `situacao_final` | Significado |
|---|---|---|
| `concluida` | `aguardando_revisao` | dicionário gravado; vai para a fila de revisão |
| `interrompida` | `em_processamento` | bateu o prazo (240 s) ou o limite (20 chamadas); o próximo disparo retoma |
| `erro` | `erro_processamento` | falha definitiva; `erro` traz o código, sem conteúdo |
| `ignorada` | a atual | já não estava em `recebida` nem em `em_processamento` |

**Erros e como aparecem**
- **Anexo ilegível ou de formato inválido:** não derruba nada. O anexo fica `situacao_extracao = erro`, e o dicionário ganha a pendência `DOC_ILEGIVEL` e o alerta interno `anexo_ilegivel`.
- **Falha transitória na extração** (OpenAI fora, tempo esgotado): até 2 novas tentativas, com espera de 0,5 s e depois 1 s. Se quem falhar for a busca no acervo, o pedido segue sem fontes para a revisão (#217).
- **Faltou dado obrigatório:** pendência `CAMPO_AUSENTE`, com o resultado `complementacao_necessaria`.
- **Descrição curta (menos de 20 caracteres):** pendência `DESCRICAO_INSUFICIENTE`.
- **Sem fonte no acervo:** resultado `encaminhar_humano`, com a pendência interna `FUNDAMENTACAO_INSUFICIENTE` (o solicitante não a vê).
- **O domínio recusa a transição:** vira erro da etapa (`status = erro`).
- **Exceção vinda da sua porta em `carregar`:** propaga (`LookupError`). Trate como 404 no reprocessamento.

**Formatos aceitos** (até 4 MiB por anexo): PDF (com OCR por visão nas páginas sem texto, até 20 páginas), PNG e JPEG (OCR), DOCX, XLSX, CSV, JSON, TXT e áudio (MP3, WAV, M4A, OGG e WEBM, por transcrição). Cada dado extraído guarda a origem (anexo, página, linha ou célula).

**O que a Experiência mostra (#69, mesa de revisão):** o `DicionarioResposta` com os dados extraídos e suas origens, as pendências, as fontes citadas, a minuta editável e os alertas internos (`classificacao_divergente`, `anexo_ilegivel`, `linhas_duplicadas`, `paginas_nao_processadas`). O solicitante só vê a resposta depois da aprovação humana.

O checkpoint do Workflow fica em `app.processamento_etapa` (`CheckpointPostgres`) quando a API tem banco, e em memória (`CheckpointMemoria`) nos testes e na demo local. A ligação com a API está em `docs/ia/workflow.md`, seção "O que o Núcleo implementa e liga" (#179).

---

## 3. `consultar_andamento`: ferramenta T3 (`seplag_ia.ia.ferramentas`, PR #163)

Atende RF06, RF19 e RN11. O chat responde "como está meu pedido?" com a **situação pública**, só dos protocolos do próprio usuário.

### Montagem (uma instância por mensagem do chat)

```python
from seplag_ia.ia.ferramentas.andamento import ConsultarAndamento

t3 = ConsultarAndamento(
    servico_solicitacoes,  # dominio: ServicoSolicitacoes (obter / listar_minhas)
    usuario_id=contexto.usuario_id,  # do TOKEN
    mensagens_usuario=[m.texto for m in mensagens_do_usuario_na_conversa],  # inclui a atual
)
```

### Chamada

```python
t3("SEPLAG-2026-000123")  # um protocolo citado pelo usuário -> Andamento
t3()  # sem protocolo -> ListaAndamento (até 5 mais recentes)
t3.como_json("SEPLAG-2026-000123")  # versão para o LLM: nunca levanta; erro vira {"erro": ...}
```

**Saída com protocolo** (`Andamento`):

```json
{
  "tipo": "andamento",
  "protocolo": "SEPLAG-2026-000123", "servico": "SEP07", "situacao": "aguardando_complementacao",
  "criada_em": "2026-12-10T14:02:00-04:00", "atualizada_em": "2026-12-11T09:30:00-04:00",
  "prazo": "2026-12-21",
  "linha_do_tempo": [{"situacao": "recebida", "quando": "…", "descricao_publica": "Solicitação recebida"}],
  "pendencias": [{"codigo": "CAMPO_AUSENTE", "descricao": "Informe a matrícula", "prazo": "2026-12-21"}],
  "resposta_disponivel": false
}
```

**Saída sem protocolo** (`ListaAndamento`): `{"tipo": "lista", "protocolos": [ResumoAndamento…], "total": 7}`.

A ferramenta nunca devolve minuta (nem a aprovada), dicionário, descrição, anexos, mensagem do revisor nem nome de servidor. A situação é a pública (ADR-006). Com `resposta_disponivel`, o chat indica a página "Minhas solicitações".

**Erros** (`ErroFerramenta.codigo`):

| Código | Quando | Mensagem ao usuário |
|---|---|---|
| `ARGUMENTO_INVALIDO` (`formato`) | o protocolo não segue `SEPLAG-AAAA-NNNNNN` | peça o número no formato certo |
| `ARGUMENTO_INVALIDO` (`sem_fundamento`) | o protocolo não foi escrito pelo usuário nesta conversa nem listado antes (barreira G2) | peça que o usuário informe o protocolo |
| `NAO_ENCONTRADO` | não existe **ou** é de outro usuário (a mesma resposta, contra enumeração) | "não encontrei esse protocolo entre os seus" |
| `LIMITE_EXCEDIDO` | mais de 3 consultas na mesma mensagem | "consulte um protocolo por vez" |
| `FALHA_EXTERNA` | o domínio ou o banco falharam | indisponibilidade temporária |

**Ligação no chat (#219):** feita. `AssistenteChat` (`api/conversas.py`) cria a T3 a cada mensagem, com o `ServicoSolicitacoes` e o `usuario_id` do token, e a passa em `EntradaChat.andamento`. O `ServicoChat` decide por regra quando usá-la e monta o texto por código (`docs/ia/agente-chat.md`).

---

## 4. Relatório gerencial (referência rápida, PR #162)

`gerar_minuta_gerencial(snapshot, cliente, filtros=..., orientacao=...)` recebe o JSON de `gold.snapshot_indicadores` (#112) e devolve `MinutaGerencial`: `texto_markdown`, `versao_dados` (o mesmo do snapshot), `alertas`, `modelo`, `prompt_versao`, `tentativas` e `registros`. Ela nunca levanta por falha do LLM: sem modelo, sai um texto padrão com o alerta `minuta_sem_llm`. O Núcleo grava o resultado como `aguardando_revisao`. A Experiência (#71) mostra os alertas `numero_fora_do_snapshot`, `secao_ausente` e `minuta_sem_llm`.
