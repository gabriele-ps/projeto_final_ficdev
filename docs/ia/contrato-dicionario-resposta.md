# Contrato DicionarioResposta v1

## Para que serve?

O dicionário de resposta é o resultado estruturado que a IA entrega ao Núcleo para cada solicitação (RF10, `docs/01-requisitos-e-regras.md` §11). Ele junta dados extraídos, verificações, fontes, pendências e a minuta. A IA só **propõe**: quem aprova e publica é o revisor humano, via domínio (CONTRIBUTING.md, regra 5).

## Onde estão as peças?

| Peça | Caminho |
|---|---|
| Modelo Pydantic v2 (fonte única) | `src/seplag_ia/dominio/contratos.py` (`DicionarioResposta`) |
| JSON Schema (gerado, não edite à mão) | `contracts/schemas/dicionario_resposta.v1.json` |
| Gerador e verificador | `scripts/gerar_schemas.py` |
| Validador de contratos e exemplos | `scripts/validar_contratos.py` |
| Exemplo SEP07, `aguardando_revisao` | `contracts/exemplos/dicionario_resposta.v1.exemplo.json` |
| Exemplo SEP09, `respondida`, com `pendencias` publicada | `contracts/exemplos/dicionario_resposta.v1.exemplo-pendencias.json` |

Os exemplos são fictícios.

## Como regenerar e verificar?

```bash
.venv/Scripts/python.exe scripts/gerar_schemas.py              # reescreve o schema
.venv/Scripts/python.exe scripts/gerar_schemas.py --verificar  # sai com 1 se divergir do modelo
.venv/Scripts/python.exe scripts/validar_contratos.py          # metaschema 2020-12 + exemplos
```

Saída real da verificação:

```text
schemas ok
contratos ok
```

Mudou o modelo? Rode o gerador e commite o schema junto.

## Qual é a regra da lista de permissão?

O solicitante só recebe campos que estejam **ao mesmo tempo** em:

1. `CAMPOS_PUBLICOS_PERMITIDOS`: `protocolo`, `categoria`, `minuta_resposta`, `fontes`, `pendencias`;
2. `campos_publicos` da versão aprovada do dicionário.

`CAMPOS_PUBLICOS_OBRIGATORIOS` (`protocolo`, `categoria`, `minuta_resposta`, `fontes`) sempre precisam estar em `campos_publicos`. É lista de permissão: nada fora dela sai, mesmo que alguém o inclua em `campos_publicos`. Dados extraídos, verificações, alertas, revisão, execução e `situacao` (estado interno) nunca vão ao solicitante.

**Pendências:** dentro de `pendencias`, só saem os códigos de `CODIGOS_PENDENCIA_PUBLICOS` (todos menos `FUNDAMENTACAO_INSUFICIENTE`, que é interna da minuta, RN06 e RF19; igual a `PendenciaPublica` do OpenAPI 1.3.0). Também é lista de permissão.

**Exibição:** os textos públicos (`minuta_resposta`, `descricao`, `trecho`) são exibidos como texto escapado (regra 6), e o guardrail #55 confere PII de terceiros antes de publicar.

## Como o Núcleo usa?

- Em Python: `projetar_publico(dicionario)` (aceita o modelo ou um `dict`). Valida o contrato, devolve só os campos permitidos presentes em `campos_publicos`, na ordem da lista de permissão. Revalida sempre, inclusive instâncias (um modelo de `model_construct` ou mutado depois é rejeitado), e lança `pydantic.ValidationError` se a entrada for inválida. As mensagens de erro não trazem os valores recebidos (`hide_input_in_errors`), para não levar PII a logs.
- Fora do Python: a lista está no schema em `x-campos-publicos-permitidos` (e `x-campos-publicos-obrigatorios`).

```python
from seplag_ia.dominio.contratos import projetar_publico

publico = projetar_publico(dicionario_aprovado)
# {"protocolo": ..., "categoria": ..., "minuta_resposta": ..., "fontes": [...]}
```

`projetar_publico` **não** decide se pode publicar (versão aprovada, situação) e **não** acrescenta `versao` nem `publicada_em`. O Núcleo confere a aprovação e monta a `RespostaPublicada` somando `versao` e `publicada_em` à projeção.

## Que decisões divergem do rascunho de docs/01 §11 e do OpenAPI?

| Ponto | Decisão |
|---|---|
| `Citacao.revogado` | Novo campo, default `false`, como no OpenAPI |
| `fontes[].chunk_id` | Obrigatório |
| `revisao.decisao` | `aprovada\|reprovada\|correcao` (registro). `DecisaoEntrada` da API usa `aprovar\|reprovar\|corrigir` (comando) |
| `Origem` | Aceita `linha` e `celula`; `arquivo_id` pode ser `null` |
| `Pendencia.codigo` | Enum `CodigoPendencia`, igual ao do OpenAPI 1.3.0 (teste de igualdade) |
| `Pendencia.prazo`, `fonte_prazo`, `prazo_interno_simulacao` | Preenchidos **só pelo domínio** (ADR-007); a IA emite a pendência sem prazo. Com `prazo`, exige exatamente um: `fonte_prazo` ou `prazo_interno_simulacao = true` (RN02). Schema e Pydantic impõem |
| Citações (regra 4, RN06) | `fontes[].indice` único e todo `[n]` da `minuta_resposta` existente em `fontes` (só o Pydantic impõe); `resultado_proposto = orientacao_fornecida` exige ao menos uma fonte com `revogado = false` (schema e Pydantic) |
| `Execucao.prompt_versao` | Formato `nome@semver`; `tokens_entrada`, `tokens_saida`, `custo_usd` e `latencia_ms` opcionais |
| `dados_extraidos`, `alertas` | Opcionais, default vazio |
| Campos extras | Proibidos (`additionalProperties: false`) |
| `dados_extraidos.*.valor` | Escalar ou lista de escalares (planilhas, dependentes) |
| Datas (`fontes[].data_acesso`, `pendencias[].prazo`) | Só `AAAA-MM-DD`; o Pydantic recusa hora e timestamp numérico, como o schema |
| `revisao.data` | Exige fuso horário (`date-time`) |
| `revisao.justificativa` | `reprovada`/`correcao` exigem 5+ caracteres sem contar espaços nas pontas (como o `btrim` do banco). O schema só expressa `minLength: 5` sobre o texto bruto |
| `fontes[].url` | `http(s)://` seguido de host (rejeita `http://`) |

## Como evoluir o contrato?

- Mudança compatível (campo opcional novo): altere o modelo, regenere o schema, atualize os exemplos e abra PR com o label `contrato`, marcando o Núcleo.
- Mudança incompatível (remover ou renomear campo, apertar enum, tornar obrigatório): crie `v2` (novo modelo, `dicionario_resposta.v2.json` e exemplos) e mantenha a v1 até o Núcleo migrar. PR com label `contrato`.
- Atualize também este documento e o `CHANGELOG.md`.
