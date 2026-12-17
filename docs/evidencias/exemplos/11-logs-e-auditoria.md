# Logs e auditoria de uma solicitação (RF12)

Registro real da solicitação **SEPLAG-2026-000454**, criada na conferência da banca de 16/12/2026 (instalação do zero, `docs/evidencias/F4/conferencia-banca.md`). Todos os dados são fictícios. O pedido foi de licença para capacitação (SEP07) com um áudio WAV. A equipe reprovou a 1ª minuta e pediu "Regerar com IA", e o Workflow gerou a versão 2.

Atende ao item "logs" do PDF §11. As tabelas estão descritas no `docs/relatorio-tecnico.md` §6. Nenhum registro guarda o texto do pedido, do anexo, da transcrição ou da minuta: só metadados.

## 1. Log técnico da API (saída padrão, JSON)

Linhas da 1ª execução (criação), ligadas pelo `correlation_id`. As linhas de acesso HTTP foram omitidas.

```json
{"ts": "2026-12-17T03:13:07.137236+00:00", "nivel": "INFO", "logger": "seplag_ia.dominio.solicitacoes", "mensagem": "solicitacao_criada", "correlation_id": "51924a07-ce63-41d2-90d8-2ed93bbdb1f7", "protocolo": "SEPLAG-2026-000454", "servico": "SEP07", "repetida": false, "anexos": 1, "reabertura": false}
{"ts": "2026-12-17T03:13:07.589289+00:00", "nivel": "INFO", "logger": "seplag_ia.dominio.maquina_estados", "mensagem": "transicao", "correlation_id": "51924a07-ce63-41d2-90d8-2ed93bbdb1f7", "solicitacao_id": "55c87e8e-61ae-4488-875e-9c5c0bb0db4e", "de": "recebida", "para": "em_processamento", "automatica": false, "ator_papel": "sistema"}
{"ts": "2026-12-17T03:13:16.512908+00:00", "nivel": "INFO", "logger": "seplag_ia.ia.solicitacao", "mensagem": "minuta_sem_citacao", "correlation_id": "51924a07-ce63-41d2-90d8-2ed93bbdb1f7", "fontes": 5}
{"ts": "2026-12-17T03:13:16.649302+00:00", "nivel": "INFO", "logger": "seplag_ia.dominio.maquina_estados", "mensagem": "transicao", "correlation_id": "51924a07-ce63-41d2-90d8-2ed93bbdb1f7", "solicitacao_id": "55c87e8e-61ae-4488-875e-9c5c0bb0db4e", "de": "em_processamento", "para": "aguardando_revisao", "automatica": false, "ator_papel": "sistema"}
{"ts": "2026-12-17T03:13:16.899528+00:00", "nivel": "INFO", "logger": "seplag_ia.ia.workflow", "mensagem": "execucao_workflow", "correlation_id": "51924a07-ce63-41d2-90d8-2ed93bbdb1f7", "execucao_id": "349e63a7-58c8-4936-abff-107debef467c", "motivo": "criacao", "rodada": 1, "status": "concluida", "etapas": [{"etapa": "extrair", "status": "concluida", "latencia_ms": 2675}, {"etapa": "gerar_dicionario", "status": "concluida", "latencia_ms": 6349}, {"etapa": "encaminhar", "status": "concluida", "latencia_ms": 176}], "chamadas_ferramenta": 3, "chamadas_llm": 2, "latencia_ms": 9521}
{"ts": "2026-12-17T03:13:16.972325+00:00", "nivel": "INFO", "logger": "seplag_ia.api.processamento", "mensagem": "processamento_executado", "correlation_id": "51924a07-ce63-41d2-90d8-2ed93bbdb1f7", "solicitacao_id": "55c87e8e-61ae-4488-875e-9c5c0bb0db4e", "motivo": "criacao", "execucao_id": "349e63a7-58c8-4936-abff-107debef467c", "status": "concluida", "situacao_final": "aguardando_revisao", "erro": null}
```

Linhas do reprocessamento pedido pela equipe (2ª execução). A extração do áudio foi reaproveitada do checkpoint, sem nova transcrição:

```json
{"ts": "2026-12-17T03:14:20.526487+00:00", "nivel": "INFO", "logger": "seplag_ia.dominio.maquina_estados", "mensagem": "transicao", "correlation_id": "545d70f5-7998-4a8b-9c55-c9a74e1eb023", "solicitacao_id": "55c87e8e-61ae-4488-875e-9c5c0bb0db4e", "de": "em_correcao", "para": "em_processamento", "automatica": false, "ator_papel": "revisor"}
{"ts": "2026-12-17T03:14:28.377878+00:00", "nivel": "INFO", "logger": "seplag_ia.ia.workflow", "mensagem": "execucao_workflow", "correlation_id": "545d70f5-7998-4a8b-9c55-c9a74e1eb023", "execucao_id": "c8495e44-a045-4183-9375-275a75c0363f", "motivo": "reprocessamento", "rodada": 2, "status": "concluida", "etapas": [{"etapa": "extrair", "status": "reaproveitada", "latencia_ms": 169}, {"etapa": "gerar_dicionario", "status": "concluida", "latencia_ms": 7267}, {"etapa": "encaminhar", "status": "concluida", "latencia_ms": 120}], "chamadas_ferramenta": 2, "chamadas_llm": 2, "latencia_ms": 7780}
{"ts": "2026-12-17T03:14:28.459514+00:00", "nivel": "INFO", "logger": "seplag_ia.api.processamento", "mensagem": "processamento_executado", "correlation_id": "545d70f5-7998-4a8b-9c55-c9a74e1eb023", "solicitacao_id": "55c87e8e-61ae-4488-875e-9c5c0bb0db4e", "motivo": "reprocessamento", "execucao_id": "c8495e44-a045-4183-9375-275a75c0363f", "status": "concluida", "situacao_final": "aguardando_revisao", "erro": null}
```

`minuta_sem_citacao` indica que o modelo redigiu sem marcar `[n]` nas 5 fontes encontradas. Nesse caso, o código descarta a redação e as fontes, propõe encaminhar a uma pessoa, registra a pendência de fundamentação e usa o texto fixo de encaminhamento (`ia/solicitacao/dicionario.py`). Sem citação, nada do modelo chega à minuta.

## 2. Execuções do agente (`audit.execucao_agente`)

| Execução | Status | Passos | Custo (US$) | Início (UTC) | Fim (UTC) |
|---|---|---|---|---|---|
| criação | concluida | 3 | `NULL` (a transcrição não tem preço na tabela) | 03:13:07 | 03:13:17 |
| reprocessamento | concluida | 2 | 0,00066 | 03:14:21 | 03:14:28 |

## 3. Ferramentas acionadas (`audit.chamada_ferramenta`)

| Ferramenta | Status | Tentativa | Latência (ms) |
|---|---|---|---|
| `transcrever_audio` | ok | 1 | 2.438 |
| `buscar_acervo` | ok | 1 | 1.378 |
| `gerar_dicionario` | ok | 1 | 4.705 |
| `encaminhar_revisao` | ok | 1 | 38 |
| `buscar_acervo` | ok | 1 | 1.077 |
| `gerar_dicionario` | ok | 1 | 5.874 |
| `encaminhar_revisao` | ok | 1 | 29 |

## 4. Chamadas ao LLM (`audit.chamada_llm`)

| Operação | Modelo | Versão do prompt | Tokens entrada / saída | Custo (US$) | Latência (ms) | Tentativas |
|---|---|---|---|---|---|---|
| transcrição | `gpt-4o-mini-transcribe` | — | 111 / 30 | `NULL` | 2.384 | 1 |
| embeddings | `text-embedding-3-small` | — | 80 / 0 | 0,000002 | 1.147 | 1 |
| classificação | `gpt-5.6-luna` | `classificacao_solicitacao@0.1.0` | 599 / 47 | 0,000176 | 2.106 | 1 |
| minuta | `gpt-5.6-luna` | `minuta_individual@0.1.0` | 1.411 / 152 | 0,000465 | 2.503 | 1 |
| embeddings | `text-embedding-3-small` | — | 80 / 0 | 0,000002 | 971 | 1 |
| classificação | `gpt-5.6-luna` | `classificacao_solicitacao@0.1.0` | 595 / 48 | 0,000177 | 2.120 | 1 |
| minuta | `gpt-5.6-luna` | `minuta_individual@0.1.0` | 1.411 / 166 | 0,000481 | 3.653 | 1 |

## 5. Trilha de decisões (`audit.evento`, encadeada por hash)

Cada evento guarda o hash do anterior, e `audit.verificar_cadeia()` devolve a primeira sequência adulterada, ou nulo se a cadeia está íntegra. Na conferência, ela devolveu nulo. A sequência não é contínua porque a cadeia é uma só para todo o sistema.

| Sequência | Tipo | Ator | Horário (UTC) | Hash | Hash anterior |
|---|---|---|---|---|---|
| 148 | `solicitacao.transicao` | solicitante | 03:13:07 | `25da329aabe9…` | `e0ec62d449e2…` |
| 149 | `solicitacao.transicao` | sistema | 03:13:08 | `dc5efe0a2dd0…` | `25da329aabe9…` |
| 152 | `solicitacao.transicao` | sistema | 03:13:17 | `ff843cf0dba6…` | `126cfffcac0c…` |
| 155 | `solicitacao.transicao` | revisor | 03:14:19 | `e7ae9d5c3aff…` | `2c005c8a33e0…` |
| 156 | `solicitacao.transicao` | sistema | 03:14:19 | `46ef9d93a9b5…` | `e7ae9d5c3aff…` |
| 157 | `solicitacao.transicao` | revisor | 03:14:20 | `6f03b62bbe07…` | `46ef9d93a9b5…` |
| 158 | `solicitacao.transicao` | sistema | 03:14:28 | `214ca9e1270b…` | `6f03b62bbe07…` |

Os eventos 155 e 156 são a reprovação: o revisor reprova (`reprovada`) e o sistema passa a solicitação a `em_correcao` na mesma transação. O 157 é o pedido de reprocessamento.

## Como reproduzir

Com a API ligada ao banco local, abra uma solicitação com anexo e consulte (troque o protocolo):

```sql
SELECT e.status, e.passos, e.custo_usd, f.ferramenta, f.status, f.tentativa, f.latencia_ms
FROM audit.execucao_agente e JOIN audit.chamada_ferramenta f ON f.execucao_id = e.id
WHERE e.alvo_id = (SELECT id FROM app.solicitacao WHERE protocolo = 'SEPLAG-2026-000454');

SELECT operacao, modelo, prompt_versao, tokens_entrada, tokens_saida, custo_usd, latencia_ms
FROM audit.chamada_llm WHERE execucao_id IN
  (SELECT id FROM audit.execucao_agente
   WHERE alvo_id = (SELECT id FROM app.solicitacao WHERE protocolo = 'SEPLAG-2026-000454'));
```
