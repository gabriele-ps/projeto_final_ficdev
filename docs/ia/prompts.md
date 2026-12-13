# Prompts versionados (`seplag_ia.ia.prompts`)

Cada prompt é um arquivo `src/seplag_ia/ia/prompts/<nome>@<MAJOR.MINOR.PATCH>.md`. Uma mudança de texto cria **outro arquivo** com a versão nova (SemVer) e uma linha no `changelog`; versões antigas ficam para comparação e auditoria. Antes do PR, rode a avaliação (`tests/eval`) com a versão nova.

```markdown
---
nome: persona_assistente
versao: 0.1.0
descricao: Persona base do assistente virtual.
modelo_sugerido: gpt-5.6-luna
variaveis: [pergunta, trechos]      # ou lista em bloco ("- item"); [] se não houver
changelog:
  - "0.1.0: versão inicial."
---
Corpo do prompt com {{pergunta}} e {{trechos}}.
```

## Cabeçalho

Campos obrigatórios: `nome` (`snake_case`, igual ao do arquivo), `versao` (SemVer, igual ao do arquivo), `descricao`, `modelo_sugerido`. Opcionais: `variaveis` (padrão vazio), `changelog`. Qualquer outra chave é recusada.

O cabeçalho é um **subconjunto mínimo de YAML**, lido por parser próprio: `chave: valor`, `chave: [a, b]`, ou `chave:` seguida de linhas `  - item`; comentários `#` de linha inteira; aspas simples ou duplas opcionais. `pyyaml` está só no grupo `dev` (ADR-005); promovê-lo à produção exigiria um ADR.

## Placeholders e renderização

- Placeholder: `{{variavel}}` (sem espaços). As variáveis do corpo e as de `variaveis` precisam ser as mesmas; `{{ x }}` ou `{{` solto é erro de carga.
- `prompt.renderizar(a="...", b="...")`: variável faltando, variável não declarada ou valor que não é `str` lançam `ErroPrompt`.
- A substituição é **literal e de passada única**: o valor de uma variável nunca é reinterpretado (`{{x}}`, `{x}`, `%(x)s` entram como texto). Chaves simples no corpo (JSON de exemplo) são texto normal. Conteúdo não confiável (documentos, mensagens) deve ir dentro de delimitadores no corpo, ex.: `<documento_nao_confiavel>{{trecho}}</documento_nao_confiavel>` (RNF-SEG-08).

## Uso e auditoria

```python
prompt = carregar_prompt("persona_assistente")            # mais recente
prompt = carregar_prompt("persona_assistente", "0.1.0")   # versão fixa
prompt.prompt_versao                                      # "persona_assistente@0.1.0" -> audit.chamada_llm
```

Prompts não contêm segredo nem dado pessoal real. Prompts atuais:

| Nome | Versão | Descrição |
|---|---|---|
| `persona_assistente` | 0.1.0 | Identidade (assistente virtual, protótipo acadêmico, não é canal oficial), tom simples, só com fonte, "não encontrei", recusa fora do escopo (RN06, RN12, RN13). Nome do assistente a definir com a Experiência. |
