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
| `campos_obrigatorios`, `anexos_obrigatorios`, `canais_oficiais` | **Lista vazia significa "ainda não levantado"**, e não "nada é exigido". O preenchimento depende do acervo curado (#14). |

Nenhum canal, campo, anexo ou prazo legal entra sem documento do acervo que o sustente. O schema já exige a fonte de canais e prazos; campos e anexos ainda não têm onde registrar fonte nem a marca de simulação, por isso **não os preencha** antes da mudança de contrato proposta na #44.

`prazo_interno_simulacao` e `fonte_prazo` valem para os dois prazos ao mesmo tempo, como no OpenAPI.

## `regras.json`

Parâmetros configuráveis das regras de negócio (`docs/01-requisitos-e-regras.md` §7 e §10, e RF21 no §4 para o D-2 da complementação). Schema: [`contracts/schemas/regras.v1.json`](../../contracts/schemas/regras.v1.json).

- **`parametros`**: cada um traz a regra (RN), o valor, a unidade e a `referencia` (onde o projeto o define; não é fonte oficial). Hoje todos têm `parametro_interno_simulacao: true`. Com `false`, `fonte` é obrigatória.
- **`prazos_legais`**: prazo de norma citado nos requisitos. O da Lei de Acesso à Informação está com `verificacao: "pendente"`: o texto da lei ainda não foi conferido no acervo (#14). Enquanto estiver assim, **não use em cálculo nem mostre ao usuário como informação oficial**.

O que **não** está aqui, de propósito:

| Item | Onde fica |
|---|---|
| Prazo de complementação (RN02) e SLA de revisão (RN04) | Só em `servicos.json`, por serviço. O schema recusa repeti-los em `regras.json`. |
| Limiar de evidência do RAG (RN06) | Sem valor nos requisitos. O Squad IA calibra na avaliação; só então entra aqui. |
| RN01, RN07 a RN13, estados e transições (§10) | Invariantes do domínio, garantidos por código e banco. Aprovação humana e segregação de funções não podem ser desligadas por configuração. |

`descricao_minima_caracteres` precisa ser igual ao `minLength` de `SolicitacaoEntrada.descricao` no OpenAPI (há teste). A unidade dos alertas D-2 acompanha a do prazo correspondente: dias corridos na complementação e dias úteis na revisão.

## Validação

Para validar: `python scripts/validar_contratos.py` (também roda no CI).
