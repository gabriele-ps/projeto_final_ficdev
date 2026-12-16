# Prompts versionados (`seplag_ia.ia.prompts` e `seplag_ia.ia.carregador_prompts`)

Cada prompt é um arquivo `src/seplag_ia/ia/prompts/<nome>@<MAJOR.MINOR.PATCH>.md`; a pasta `ia/prompts/` tem só os textos (#98). O carregador fica em `seplag_ia.ia.carregador_prompts`. Uma mudança de texto cria **outro arquivo** com a versão nova (SemVer) e uma linha no `changelog`; versões antigas ficam para comparação e auditoria. Antes do PR, rode a avaliação (`tests/eval`) com a versão nova. Texto ainda não avaliado (como a `0.1.0` da persona) pode ser editado sem subir a versão; depois da primeira avaliação, mudou o texto, sobe a versão.

```markdown
---
nome: persona_assistente
versao: 0.1.0
descricao: Persona base do assistente virtual.
modelo_sugerido: gpt-5.6-luna
variaveis: [pergunta, trechos]
changelog:
  - "0.1.0: versão inicial."
---
Corpo do prompt com {{pergunta}} e {{trechos}}.
```

## Cabeçalho

Campos obrigatórios: `nome` (`snake_case`, igual ao do arquivo), `versao` (SemVer, igual ao do arquivo), `descricao`, `modelo_sugerido`. Opcionais: `variaveis` (padrão vazio), `changelog`. Qualquer outra chave é recusada.

O cabeçalho é **YAML**, lido com `yaml.safe_load` (`pyyaml` é dependência de produção desde o [ADR-010](../adr/ADR-010-pyyaml-producao.md), #101) e com uma regra a mais: **chave repetida é erro** (o YAML padrão ficaria com a última). Valem `chave: valor`, `chave: [a, b]` (ou `[]`), `chave:` seguida de linhas `  - item`, comentários `#` e aspas simples ou duplas. Os campos e os tipos são conferidos depois: valor que o YAML converte em número, booleano ou nulo (`versao: 1.0`, `descricao: 2024`, `descricao: ~`) é recusado com o nome do campo. Texto com `: ` (dois pontos e espaço) ou que começa com `[`, `{`, `&`, `*`, `!` ou `#` precisa de aspas (ex.: `descricao: "Regra: prazo"`); itens do `changelog` como `0.1.0: texto` também (sem aspas viram um mapeamento). YAML inválido, cabeçalho que não é mapeamento, arquivo que não é UTF-8, maior que 256 KB ou que é diretório viram `ErroPrompt`; a mensagem cita a linha ou o campo, nunca o valor.

## Placeholders e renderização

- Placeholder: `{{variavel}}` (sem espaços). As variáveis do corpo e as de `variaveis` precisam ser as mesmas; `{{ x }}` ou `{{` solto é erro de carga.
- `prompt.renderizar(a="...", b="...")`: variável faltando, variável não declarada ou valor que não é `str` lançam `ErroPrompt`.
- A substituição é **literal e de passada única**: o valor de uma variável nunca é reinterpretado (`{{x}}`, `{x}`, `%(x)s` entram como texto). Chaves simples no corpo (JSON de exemplo) são texto normal. Conteúdo não confiável (documentos, mensagens) **nunca** é delimitado à mão no corpo (ex.: `<documento_nao_confiavel>{{trecho}}</documento_nao_confiavel>`): um documento com `</documento_nao_confiavel>` fecharia o bloco antes da hora. Passe o valor por `seplag_ia.ia.delimitador.delimitar_nao_confiavel(texto, fonte)`, que gera o bloco com `id` (nonce) e neutraliza tags embutidas, ou use `TrechoAcervo` nas mensagens do `ClienteLLM` (RNF-SEG-08, regra 6).

## Uso e auditoria

```python
prompt = carregar_prompt("persona_assistente")  # mais recente
prompt = carregar_prompt("persona_assistente", "0.1.0")  # versão fixa
prompt.prompt_versao  # "persona_assistente@0.1.0" -> audit.chamada_llm
```

Prompts não contêm segredo nem dado pessoal real. Prompts atuais:

| Nome | Versão | Descrição |
|---|---|---|
| `persona_assistente` | 0.1.0 | Identidade (assistente virtual, protótipo acadêmico, não é canal oficial), tom simples, só com fonte, "não encontrei", recusa fora do escopo (RN06, RN12, RN13). Nome do assistente a definir com a Experiência. |
| `rag_resposta` | 0.2.0 | Responder só com os trechos numerados do acervo, de forma direta ou parcial, citar cada informação com `[n]`, dizer o que a fonte não cobre, sinalizar norma revogada e responder `NAO_ENCONTREI` quando nenhum trecho traz o ponto central da pergunta; as citações são conferidas por código (#53). A 0.2.0 calibra a recusa indevida medida na avaliação real (#61); a 0.1.0 continua no repositório para comparação. |
| `titulo_conversa` | 0.1.0 | Título de 3 a 6 palavras para a 1ª pergunta, sem dados pessoais (#54). |
| `resumo_conversa` | 0.1.0 | Resumo da conversa para a memória (até 8 frases), sem dados pessoais e sem inventar (#54). |
