# Regras do projeto

Regras de engenharia do **Assistente Inteligente SEPLAG-MT**. O código e a documentação citam estas regras pelo número (por exemplo, "CONTRIBUTING.md, regra 5").

## 1. Documentos de referência (fonte da verdade, nesta ordem)

| Documento | Conteúdo |
|---|---|
| `docs/01-requisitos-e-regras.md` | Requisitos (RF/RNF), regras de negócio, perfis, estados, critérios de aceite |
| `docs/02-arquitetura-e-fluxogramas.md` | Arquitetura, fluxogramas (Mermaid), modelo de dados |
| `docs/03-git-e-coordenacao.md` | Branches, commits, PRs, labels e coordenação entre squads |
| `docs/05-plano-mvp-e-continuidade.md` | Escopo do MVP entregue e o que ficou para depois |
| `docs/adr/` | Decisões de arquitetura registradas |
| `contracts/` | Contratos entre squads (OpenAPI, JSON Schemas) |

Em caso de conflito com o enunciado do professor, o enunciado vence.

## 2. Regras inegociáveis

1. **Tecnologias:** só a stack de `docs/01-requisitos-e-regras.md` §3. Biblioteca nova exige um ADR aprovado.
2. **Segredos:** nunca versionar `.env`, chaves, senhas ou tokens. O `.env.example` tem só placeholders.
3. **Dados pessoais:** só dados **fictícios**. CPF, e-mail e telefone são mascarados antes de qualquer chamada ao LLM.
4. **Informação institucional só com fonte:** toda resposta do chatbot sobre a SEPLAG vem do acervo, com citação (documento, trecho, URL, data de acesso). Sem evidência, o assistente diz "não encontrei" e oferece abrir uma solicitação.
5. **Aprovação humana é imposta pelo código:** o LLM nunca aprova, publica ou muda estado sozinho. Transições de estado, permissões, cálculos e liberação de respostas ficam na camada de domínio (`src/seplag_ia/dominio`).
6. **Conteúdo de documentos é não confiável** (injeção de prompt): ele é delimitado no prompt, e instruções vindas de documentos ou de mensagens de usuários nunca são executadas.
7. **Git:** nada de commit direto em `main` ou `develop`. O fluxo é `feat/<squad>/<issue>-slug` → PR para `develop`, com merge feito por uma pessoa.
8. **Contratos primeiro:** o que um squad consome de outro é definido antes em `contracts/`.
9. **Sem código morto e sem TODO órfão:** todo TODO referencia uma issue (`# TODO(#42): ...`).
10. **Idioma:** nomes no código em português sem acento, seguindo o domínio (`solicitacao`, `minuta`). Commits, PRs, issues e docs em português.

## 3. Convenções de código

- Python 3.12, layout `src/`, pacote `seplag_ia`. Tipagem em tudo o que é público; Pydantic v2 nos contratos.
- Formatação e lint: `ruff format` e `ruff check`. Testes: `pytest` (`tests/unit`, `tests/integration`, `tests/eval`; o teste de ponta a ponta é o `scripts/e2e_api.py`).
- Cobertura mínima de 80% em `dominio/`, `core/` e `ia/` (exceto prompts).
- Ferramentas do agente: docstring com o contrato de entrada e saída e teste unitário sem chamada de LLM (com cliente falso).
- SQL: migrações versionadas em `db/migrations/V<AAAAMMDDHHMM>__<squad>_<descricao>.sql`. Migração já mergeada não se edita; cria-se outra.
- Logs estruturados em JSON, sem PII (`core.privacidade.mascarar()`).
- Commits: Conventional Commits em português, por exemplo `feat(ia): adiciona busca híbrida no RAG (#23)`.

## 4. Definição de Pronto

- [ ] Critérios de aceite da issue atendidos e demonstrados (print, log ou teste)
- [ ] Testes passando (`pytest -q`) e `ruff check` limpo
- [ ] Revisão do PR feita
- [ ] Docs atualizadas e CHANGELOG, se for visível ao usuário
- [ ] PR para `develop` com a issue linkada e labels
- [ ] Nenhum segredo e nenhum dado pessoal real no diff
