# ADR-005 — Validação formal do contrato OpenAPI no CI

**Status:** proposto — aguarda aprovação da Gabriele · **Proponente:** Squad Núcleo (arquiteta), issue #8

## Contexto
`contracts/openapi.yaml` é o contrato consumido pelos Squads Experiência e IA. O CI hoje valida só os JSON Schemas (`scripts/validar_contratos.py`, com `jsonschema`). Para o OpenAPI, a issue #8 entregou um teste estrutural por texto (`tests/unit/test_contrato_openapi.py`): ele confere versão, tags, caminhos obrigatórios, `x-permissao` em toda operação, segurança das rotas públicas e do cron, `operationId` únicos, refs internas existentes, estados do §10, perfis do §5, erros RFC 7807, protocolo, idempotência, limite de upload e dados fictícios nos exemplos.

O teste por texto **não** garante que o documento seja OpenAPI 3.1 válido (tipos de campo, objetos obrigatórios, schemas bem formados). Um erro de sintaxe passaria despercebido até a web gerar o mock.

## Decisão proposta
Adicionar ao grupo `dev` do `pyproject.toml` **somente para o CI e testes**:
- `openapi-spec-validator` (valida OpenAPI 3.0/3.1 contra a especificação oficial).
- Ele depende de `PyYAML` para ler o YAML. O `PyYAML` já é instalado hoje de forma transitiva (exigido por `agno`, `pymupdf` e `pre-commit`), mas o projeto não o usa diretamente.

Uso: `scripts/validar_contratos.py` passaria a validar também `contracts/openapi.yaml`, e o teste estrutural continua para as regras do projeto (`x-permissao`, estados, perfis).

## Alternativas
1. **Manter só o teste por texto** (situação atual): sem dependência nova, cobre as regras do projeto, mas não valida a especificação.
2. **Comparar com o OpenAPI gerado pelo FastAPI** (`app.openapi()`) quando a API existir (issue #9): valida a implementação contra o contrato sem lib nova; não valida o YAML em si e só funciona depois da #9. Pode ser combinado com a decisão proposta.
3. **Escrever o contrato em JSON** e validar só com `jsonschema` contra o meta-schema do OpenAPI 3.1: dispensa PyYAML, mas o YAML é mais legível para revisão em PR e é o formato pedido na issue.

## Consequências
- A favor: erros de especificação pegos no PR de contrato, antes de chegarem aos consumidores.
- Contra: uma lib de engenharia nova (fora do produto, como `ruff` e `jsonschema`), a confirmar com o professor junto com as demais ferramentas de engenharia (ADR-001).
