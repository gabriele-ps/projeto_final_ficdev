# Configuração de domínio

Arquivos de regras e catálogos do domínio, mantidos pelo Squad Dados. São **contrato** entre squads: toda mudança vai em PR com a label `contrato`.

## `servicos.json`

Catálogo SEP01–SEP10 + GERAL (`docs/01-requisitos-e-regras.md` §2). Schema: [`contracts/schemas/servicos.v1.json`](../../contracts/schemas/servicos.v1.json). Os nomes dos campos são os de `Servico` e `ServicoAdmin` em `contracts/openapi.yaml`; a mais, só `descricao` e a `fonte` de cada canal oficial.

| Campo | Observação |
|---|---|
| `descricao` | Texto curto em linguagem simples para os cartões de serviço. |
| `aceita_solicitacao_formal` | `true` só onde o §2 prevê solicitação: SEP01, SEP06, SEP07 e SEP09. |
| `prazo_complementacao_dias` | Dias corridos. Padrão 10 (RN02). |
| `sla_revisao_dias_uteis` | Dias úteis. Padrão 5 (RN04). |
| `prazo_interno_simulacao` | `true` enquanto os prazos não tiverem fonte. Com `false`, `fonte_prazo` é obrigatória. |
| `campos_obrigatorios`, `anexos_obrigatorios`, `canais_oficiais` | **Lista vazia significa "ainda não levantado"**, e não "nada é exigido". Serão preenchidos com fonte na #44, a partir do acervo curado na #14. |

Nenhum canal, campo, anexo ou prazo legal entra sem documento do acervo que o sustente. O schema já exige a fonte de canais e prazos; onde registrar a de campos e anexos será definido na #44.

`prazo_interno_simulacao` e `fonte_prazo` valem para os dois prazos ao mesmo tempo, como no OpenAPI.

Para validar: `python scripts/validar_contratos.py` (também roda no CI).

## `retencao.json`

Por quanto tempo cada categoria de dado é guardada (RNF-LGPD-06). Schema: [`contracts/schemas/retencao.v1.json`](../../contracts/schemas/retencao.v1.json). O job `retencao_lgpd` aplica as regras por `seplag_ia.dados.retencao.aplicar_retencao()`, e `GET /v1/admin/retencao` mostra as mesmas (`RegraRetencao`). Ninguém edita prazo pela tela: a mudança vai em PR.

| Categoria | O que apaga |
|---|---|
| `conversas` | Conversa sem mensagem nova no prazo, com mensagens, citações, avaliações e anexos que não foram para uma solicitação |
| `otp` | Códigos por e-mail |
| `logs_tecnicos` | Sessões encerradas, contadores de limite, chaves de idempotência e o texto das chamadas de ferramenta e dos erros do agente |
| `auditoria` | Nada ainda: só conta o que venceu (ver [`modelo-operacional.md`](../../docs/dados/modelo-operacional.md#retenção-lgpd)) |

O prazo mínimo é de 30 dias, para que um erro de digitação não apague dados recentes.
