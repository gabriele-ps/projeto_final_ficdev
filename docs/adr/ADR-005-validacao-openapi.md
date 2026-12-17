# ADR-005 — Validação formal do contrato OpenAPI no CI

**Status:** aceito (12/12/2026); o item `pyyaml` foi alterado pelo ADR-010 (16/12/2026), que o promove a dependência de produção · **Proponente:** Squad Núcleo (arquiteta), issue #8 · **Decisão:** liderança técnica (Squad Núcleo), com liberação do professor em 12/12/2026 (`docs/perguntas-professor.md`, item 2: "pode usar todas ou quais forem necessárias")

## Contexto
`contracts/openapi.yaml` é o contrato consumido pelos Squads Experiência e IA. O CI validava só os JSON Schemas (`scripts/validar_contratos.py`, com `jsonschema`). Para o OpenAPI, a primeira versão da issue #8 tinha um teste estrutural por texto, com regex sobre a indentação do YAML. Esse teste **não** garantia que o documento fosse OpenAPI 3.1 válido (tipos de campo, objetos obrigatórios, schemas bem formados, `$ref` resolvíveis, parâmetros de caminho declarados). Além disso, as regex de bloco tinham risco de ReDoS, apontado na revisão.

## Decisão
Adicionar ao grupo `dev` do `pyproject.toml`, **somente para CI e testes (nunca em produção)**:
- `openapi-spec-validator` (valida OpenAPI 3.0/3.1 contra a especificação oficial);
- `pyyaml`, declarado explicitamente porque os testes o importam (já vinha de forma transitiva por `agno`, `pymupdf`, `pre-commit` e pelo próprio validador).

Uso:
- `scripts/validar_contratos.py` valida também `contracts/openapi.yaml` (passo "Validar contratos" do CI);
- `tests/unit/test_contrato_openapi.py` carrega o YAML com PyYAML, chama `openapi_spec_validator.validate` e verifica as regras do projeto sobre o documento já carregado (permissões fixadas das operações sensíveis, estados do §10, perfis do §5, LGPD, eventos SSE, erros RFC 7807). Não há mais regex sobre a estrutura do YAML.

### Dependências transitivas
Conferidas nos metadados do PyPI (`requires_dist`, acesso em 12/12/2026) e na instalação do venv. Versão instalada: `openapi-spec-validator` 0.9.0.

| Pacote | Vem de | Já existia no ambiente? |
|---|---|---|
| `openapi-schema-validator` 0.9.0 | openapi-spec-validator | não (novo) |
| `jsonschema-path` 0.5.0 | openapi-spec-validator | não (novo) |
| `pathable` 0.6.0 | jsonschema-path | não (novo) |
| `lazy-object-proxy` 1.13.1 | openapi-spec-validator | não (novo) |
| `rfc3339-validator` 0.1.4 | openapi-schema-validator | não (novo) |
| `six` 1.17.0 | rfc3339-validator | não (novo) |
| `jsonschema`, `jsonschema-specifications`, `referencing` | openapi-spec-validator / openapi-schema-validator | sim (`jsonschema` já está no grupo `dev`) |
| `pydantic`, `pydantic-settings` | openapi-spec-validator / openapi-schema-validator | sim (`pydantic` é do produto; `pydantic-settings` vem do `agno`) |
| `PyYAML`, `attrs` | jsonschema-path | sim |

Nenhuma dessas dependências entra no pacote da Vercel: o deploy instala só as dependências do projeto, sem o grupo `dev`.

## Alternativas
1. **Manter só o teste por texto:** sem dependência nova, mas sem validar a especificação e com regex frágeis (risco de ReDoS). Descartada.
2. **Comparar com o OpenAPI gerado pelo FastAPI** (`app.openapi()`) quando a API existir (issue #9): valida a implementação contra o contrato sem lib nova, mas não valida o YAML e só funciona depois da #9. **Complementar**, não substitui esta decisão.
3. **Escrever o contrato em JSON** e validar com `jsonschema` contra o meta-schema do OpenAPI 3.1: dispensa PyYAML, mas o YAML é mais legível para revisão em PR e é o formato pedido na issue.

## Consequências
- A favor: erros de especificação são pegos no PR de contrato, antes de chegarem aos consumidores; os testes de regra de negócio ficam mais simples e robustos.
- Contra: seis pacotes novos no ambiente de desenvolvimento e CI (lista acima). Liberados pelo professor junto com as demais ferramentas de engenharia (ver ADR-001).
