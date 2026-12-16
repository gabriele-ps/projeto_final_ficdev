# Configuração de domínio

Arquivos de regras e catálogos do domínio, mantidos pelo Squad Dados. São **contrato** entre squads: toda mudança vai em PR com a label `contrato`.

## `servicos.json`

Catálogo SEP01–SEP10 + GERAL (`docs/01-requisitos-e-regras.md` §2). Schema: [`contracts/schemas/servicos.v1.json`](../../contracts/schemas/servicos.v1.json). Os nomes dos campos são os de `Servico` e `ServicoAdmin` em `contracts/openapi.yaml`; a mais, só `descricao` e a `fonte` de cada canal oficial.

| Campo | Observação |
|---|---|
| `descricao` | Texto curto em linguagem simples para os cartões de serviço. |
| `aceita_solicitacao_formal` | `true` só onde o §2 prevê solicitação: SEP01, SEP06, SEP07 e SEP09. |
| `perguntas_exemplo` | Sugestões da tela de boas-vindas e do chat vazio (RF29). Opcional, até 5, de 10 a 200 caracteres. Duas por serviço. Veja abaixo como preencher. |
| `prazo_complementacao_dias` | Dias corridos. Padrão 10 (RN02). |
| `sla_revisao_dias_uteis` | Dias úteis. Padrão 5 (RN04). |
| `prazo_interno_simulacao` | `true` enquanto os prazos não tiverem fonte. Com `false`, `fonte_prazo` é obrigatória. |
| `campos_obrigatorios` | Dados pedidos no formulário. Cada um tem `fonte` ou `parametro_interno_simulacao: true`. Hoje todos são da simulação: nenhum documento do acervo os exige. São os mesmos que a IA procura (`CAMPOS_ESPERADOS`). |
| `documentos` | Documentos que o acervo exige nos pedidos que o sistema recebe, sempre com `fonte`. `quando` diz em que caso valem. |
| `anexos_obrigatorios` | Nomes dos `documentos` sem `quando`, ou seja, exigidos em todo pedido. Hoje vazia: todos os encontrados dependem do caso. |
| `canais_oficiais` | Vazia: ainda não levantado. |

**Lista vazia significa "nada registrado no catálogo"**. Não quer dizer que nada é exigido, nem que o acervo não trate do assunto. Nenhum canal, documento ou prazo legal entra sem trecho do acervo que o sustente, e o que é da simulação nunca pode ser citado como requisito da SEPLAG.

A `fonte` repete, sem mudar, o `documento_id` e o `trecho_literal` de um fato em `data/acervo/gemini/`. `scripts/validar_contratos.py` confere isso.

`documentos` cobre só os serviços com solicitação formal, e neles só o que acompanha o pedido. O acervo cita outros documentos, que o chat responde com a fonte: os da inscrição em concurso e da posse (SEP01, SEP02), os do atendimento presencial (SEP04, GERAL) e o formato dos arquivos do Censo do MTPrev (SEP09).

Dois pontos a saber na SEP07. O SEP07-DOC-013 (comprovante de parentesco e CASS) é uma cartilha antiga, marcada como `alterado` no acervo. Ela segue como única fonte encontrada para os dois. E, nesses dois, o caso em `quando` vem da seção da cartilha registrada no fato, e não do trecho literal.

`prazo_interno_simulacao` e `fonte_prazo` valem para os dois prazos ao mesmo tempo, como nos campos comuns do OpenAPI; o formato `prazos` da 1.3.0 entra quando um prazo ganhar fonte (#105).

## `regras.json`

Parâmetros configuráveis das regras de negócio (`docs/01-requisitos-e-regras.md` §7 e §10, e RF21 no §4 para o D-2 da complementação). Schema: [`contracts/schemas/regras.v1.json`](../../contracts/schemas/regras.v1.json).

- **`parametros`**: cada um traz a regra (RN, ou `null` quando não vem de uma RN), o valor, a unidade e a `referencia` (onde o projeto o define; não é fonte oficial). Hoje todos têm `parametro_interno_simulacao: true`. Com `false`, `fonte` é obrigatória.
- **`prazos_legais`**: ainda não existe no arquivo. O schema só o aceita com `verificacao: "verificada"` e `fonte`. O prazo da Lei de Acesso à Informação (RN04) entra quando o texto da lei estiver conferido no acervo (#14).

O que **não** está aqui, de propósito:

| Item | Onde fica |
|---|---|
| Prazo de complementação (RN02) e SLA de revisão (RN04) | Só em `servicos.json`, por serviço. O schema recusa repeti-los em `regras.json`. |
| Limiar de evidência do RAG (RN06) | Sem valor nos requisitos. O Squad IA calibra na avaliação; só então entra aqui. |
| RN01, RN07 a RN13, estados e transições (§10) | Invariantes do domínio, garantidos por código e banco. Aprovação humana e segregação de funções não podem ser desligadas por configuração. |

`descricao_minima_caracteres` precisa ser igual ao `minLength` de `SolicitacaoEntrada.descricao` no OpenAPI (há teste). A unidade dos alertas D-2 acompanha a do prazo correspondente: dias corridos na complementação e dias úteis na revisão.

## Validação

### Como preencher `perguntas_exemplo`

Copie a pergunta, sem mudar o texto, de `perguntas_exemplo` no lote do mesmo serviço em `data/acervo/gemini/`. Ela precisa ter `respondivel: true` e pelo menos um fato em `fatos_ids`, existente no lote. O validador confere isso e recusa pergunta com CPF, e-mail ou telefone, ou com quebra de linha. Se um lote estiver ilegível, o validador acusa o erro e não confere as perguntas daquele serviço. Os fatos também não podem estar na lista de trechos a conferir de [`lacunas-acervo.md`](../../docs/dados/lacunas-acervo.md), nem vir de documento revogado (há teste). Cabe ao curador conferir que os documentos estão autorizados: o arquivo do lote não traz essa informação.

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
