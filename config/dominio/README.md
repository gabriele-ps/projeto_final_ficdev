# Configuração de domínio

Arquivos de regras e catálogos do domínio, mantidos pelo Squad Dados. São **contrato** entre squads: toda mudança vai em PR com a label `contrato`.

## `servicos.json`

Catálogo SEP01–SEP10 + GERAL (`docs/01-requisitos-e-regras.md` §2). Schema: [`contracts/schemas/servicos.v1.json`](../../contracts/schemas/servicos.v1.json). Os nomes dos campos são os de `Servico` e `ServicoAdmin` em `contracts/openapi.yaml`; a mais, só `descricao` e a `fonte` de cada canal oficial.

| Campo | Observação |
|---|---|
| `descricao` | Texto curto em linguagem simples para os cartões de serviço. |
| `aceita_solicitacao_formal` | `true` só onde o §2 prevê solicitação: SEP01, SEP06, SEP07 e SEP09. |
| `perguntas_exemplo` | Sugestões da tela de boas-vindas e do chat vazio (RF29). Opcional, até 5, de 10 a 200 caracteres. **Vazia até a curadoria da #14.** Veja abaixo como preencher. |
| `prazo_complementacao_dias` | Dias corridos. Padrão 10 (RN02). |
| `sla_revisao_dias_uteis` | Dias úteis. Padrão 5 (RN04). |
| `prazo_interno_simulacao` | `true` enquanto os prazos não tiverem fonte. Com `false`, `fonte_prazo` é obrigatória. |
| `campos_obrigatorios`, `anexos_obrigatorios`, `canais_oficiais` | **Lista vazia significa "ainda não levantado"**, e não "nada é exigido". Serão preenchidos com fonte na #44, a partir do acervo curado na #14. |

Nenhum canal, campo, anexo ou prazo legal entra sem documento do acervo que o sustente. O schema já exige a fonte de canais e prazos; onde registrar a de campos e anexos será definido na #44.

`prazo_interno_simulacao` e `fonte_prazo` valem para os dois prazos ao mesmo tempo, como no OpenAPI.

### Como preencher `perguntas_exemplo`

Copie a pergunta, sem mudar o texto, de `perguntas_exemplo` no lote do mesmo serviço em `data/acervo/gemini/`. Ela precisa ter `respondivel: true` e pelo menos um fato em `fatos_ids`, existente no lote. O validador confere isso e recusa pergunta com CPF, e-mail ou telefone, ou com quebra de linha. Se um lote estiver ilegível, o validador acusa o erro e não confere as perguntas daquele serviço. Cabe ao curador conferir que esses fatos foram verificados e que os documentos estão autorizados: o arquivo do lote não traz essa informação.

Para validar: `python scripts/validar_contratos.py` (também roda no CI).
