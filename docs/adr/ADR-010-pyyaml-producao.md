# ADR-010: `pyyaml` como dependência de produção (cabeçalho dos prompts)

**Status:** aceito (16/12/2026). Altera o ADR-005 no item `pyyaml`.
**Proponente:** Squad IA (#101) · **Decisão:** liderança técnica (Squad Núcleo) (aprovada em 16/12/2026, #101)

## Contexto
Os prompts versionados (`src/seplag_ia/ia/prompts/<nome>@<semver>.md`, #16) têm um cabeçalho YAML com `nome`, `versao`, `descricao`, `modelo_sugerido`, `variaveis` e `changelog`. Como `pyyaml` estava só no grupo `dev` (ADR-005: "somente para CI e testes"), o carregador `seplag_ia.ia.carregador_prompts` tinha um **parser próprio** de um subconjunto mínimo de YAML, que recusava o que não entendia (comentário na mesma linha, `''` dentro de aspas, vírgula entre aspas em lista inline).

A revisão da #16 apontou que:
- `pyyaml` **já é instalado em produção** como dependência transitiva (`pip show pyyaml` no venv, 16/12/2026: versão 6.0.4, *Required-by* `agno`, `pymupdf`, `jsonschema-path`, `pre_commit`);
- manter um parser próprio cria o risco de ele divergir do YAML que qualquer pessoa espera ao editar o arquivo, e é código a mais para testar e manter.

## Decisão
- Declarar `pyyaml>=6` nas **dependências de produção** do `pyproject.toml` (sai do grupo `dev`; o `dev` continua tendo o pacote, porque instala `seplag-ia[web]`).
- O carregador lê o cabeçalho com o `yaml.SafeLoader` (a mesma coisa que `yaml.safe_load`: nenhuma tag `!!python/*` constrói objeto), com **uma regra a mais**: chave repetida é erro (`ErroPrompt` com a linha), porque o YAML padrão ficaria silenciosamente com a última.
- As validações continuam as mesmas: campos obrigatórios e tipos pelo modelo Pydantic `CabecalhoPrompt` (`extra="forbid"`), `nome@versao` igual ao nome do arquivo, placeholders do corpo iguais a `variaveis`, limite de 256 KB e UTF-8. Mensagens de erro citam a linha ou o campo, nunca o valor.
- O parser restrito foi removido.

## Consequências
- Os 9 prompts do pacote carregam com os **mesmos metadados e o mesmo corpo** de antes. O teste `test_metadados_dos_prompts_iguais_aos_do_parser_restrito` compara com um retrato gerado pelo parser antigo (`tests/unit/dados/prompts_metadados_antes_adr010.json`).
- Passam a ser aceitos, como em qualquer YAML: comentário no fim da linha, `'it''s'`, vírgula dentro de aspas em lista inline.
- Passam a exigir aspas, como em qualquer YAML: texto com `: ` (ex.: `descricao: "Regra: prazo"`) e itens de `changelog` no formato `0.1.0: texto`. Valores que o YAML converte em número, booleano ou nulo (`versao: 1.0`, `descricao: 2024`, `descricao: ~`) são recusados com o nome do campo. Regras documentadas em `docs/ia/prompts.md`.
- Nenhuma dependência nova entra no ambiente (o pacote já era instalado). A tabela de stack (`docs/01-requisitos-e-regras.md` §3) e o relatório técnico citam este ADR.
