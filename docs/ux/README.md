# docs/ux — Experiência do usuário

> Squad Experiência · Assistente Inteligente SEPLAG-MT
> Protótipo acadêmico — **não é canal oficial da SEPLAG-MT**.

Documentos de interação e interface do projeto. Leia nesta ordem:

| Arquivo | O que tem | Quando usar |
|---|---|---|
| [`fluxos.md`](fluxos.md) | Decisões de navegação (D1–D8), mapa de páginas × permissão × perfil, fluxos em Mermaid, rótulos de situação e prazo, tratamento de erros, estados de cada tela, pendências (P1–P5) e lacunas de contrato (L01–L12). | Antes de criar ou mudar uma página, o menu ou uma mensagem de erro. **É a fonte principal.** |
| [`wireframes.md`](wireframes.md) | Um wireframe por tela (30 telas), com componentes Streamlit, microtextos, ordem de leitura e foco, endpoint e RF; tabela tela × RF × endpoint; lacunas novas (L13–L18). | Ao implementar ou revisar uma tela. |

Documentos previstos (ainda não existem): `microtextos.md` (guia de tom de voz e textos de e-mail, com o Squad IA) e `acessibilidade.md` (checklist eMAG/WCAG, do `exp-acessibilidade`).

## Códigos de tela

Cada tela tem um código fixo, igual nos dois arquivos, nos testes e nas issues:

- **`Sxx` — telas do solicitante** (público externo e uso pessoal da equipe): `S01`–`S07` entrada (boas-vindas, cadastro, login, 2FA, recuperar senha, aceite dos termos); `S08`–`S12` assistente (chat, resposta, áudio e anexos, sem evidência, gerenciar conversas); `S13`–`S17` solicitações (nova, protocolo, lista, detalhe, complementação); `S18`–`S20` conta (notificações, meus dados, acessibilidade).
- **`Exx` — telas da equipe SEPLAG** (usuários convidados): `E01` aceitar convite; `E02`–`E04` fila, mesa de revisão e decisões; `E05` painel de indicadores; `E06`–`E07` relatório gerencial; `E08` acervo; `E09` auditoria; `E10` administração.

Uma página do Streamlit pode reunir várias telas (por exemplo, "Minhas solicitações" tem S15, S16 e S17), porque o detalhe abre na mesma página da lista (decisão D2). O que aparece no menu depende das **permissões** da pessoa, não do nome do papel (decisão D1).

## Outros códigos usados

| Código | Significado | Onde |
|---|---|---|
| `D1`–`D8` | Decisões de navegação | fluxos §2 |
| `P1`–`P5` | Itens pendentes (professor ou outra issue) | fluxos §9 |
| `L01`–`L18` | Lacunas no contrato OpenAPI | fluxos §10 (L01–L12) e wireframes §5.2 (L13–L18, propostas) |
| `RFxx`, `RNxx`, `RNF-*` | Requisitos e regras | `docs/01-requisitos-e-regras.md` |
