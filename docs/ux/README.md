# docs/ux — Experiência do usuário

> Squad Experiência · Assistente Inteligente SEPLAG-MT
> Protótipo acadêmico — **não é canal oficial da SEPLAG-MT**.

Documentos de interação e interface do projeto. Leia nesta ordem:

| Arquivo | O que tem | Quando usar |
|---|---|---|
| [`fluxos.md`](fluxos.md) | Decisões de navegação (D1–D9), mapa de páginas × permissão × perfil, fluxos em Mermaid, rótulos de situação e prazo, tratamento de erros, estados de cada tela, pendências (P1–P5) e lacunas de contrato (L01–L22), com a decisão do Núcleo sobre cada uma. Alinhado ao contrato **1.3.0** (issue #84, ADR-006 e ADR-007). | Antes de criar ou mudar uma página, o menu ou uma mensagem de erro. **É a fonte principal.** |
| [`wireframes.md`](wireframes.md) | Um wireframe por tela (31 telas), com componentes Streamlit, microtextos, ordem de leitura e foco, endpoint e RF; tabela tela × RF × endpoint. | Ao implementar ou revisar uma tela. |

Também nesta pasta: [`acessibilidade.md`](acessibilidade.md) (checklist eMAG/WCAG), [`design-system.md`](design-system.md) (cores, fontes e componentes) e o protótipo visual em [`prototipo/`](prototipo/SEPLAG_Inteligente_Prototipo.html). O guia de microtextos (`microtextos.md`) não foi criado: os textos de cada tela estão nos wireframes.

## Códigos de tela

Cada tela tem um código fixo, igual nos dois arquivos, nos testes e nas issues:

- **`Sxx` — telas do solicitante** (público externo e uso pessoal da equipe): `S01`–`S07` entrada (boas-vindas, cadastro, login, 2FA, recuperar senha, aceite dos termos); `S08`–`S12` assistente (chat, resposta, áudio e anexos, sem evidência, gerenciar conversas); `S13`–`S17` solicitações (nova, protocolo, lista, detalhe, complementação); `S18`–`S20` conta (notificações, meus dados, acessibilidade); `S21` Ajuda (pública, todos os perfis). S18, S19 e S21 saíram da interface por decisão da #201 (não são requisito dos PDFs do professor).
- **`Exx` — telas da equipe SEPLAG** (usuários convidados): `E01` aceitar convite; `E02`–`E04` fila, mesa de revisão e decisões; `E05` painel de indicadores; `E06`–`E07` relatório gerencial; `E08` acervo; `E09` auditoria; `E10` administração.

Cada tela indica o arquivo real do esqueleto da issue #20 (`web/paginas/publico_*`, `cidadao_*`, `equipe_*`, `gestao_*`; os `conta_*` e `ajuda.py` saíram na #201). A S20 não é página: é o painel `web/componentes/acessibilidade.py`, na barra lateral de todas as páginas.

Uma página do Streamlit pode reunir várias telas (por exemplo, "Minhas solicitações" tem S15, S16 e S17), porque o detalhe abre na mesma página da lista (decisão D2). O que aparece no menu depende das **permissões** da pessoa, não do nome do papel (decisão D1).

## Outros códigos usados

| Código | Significado | Onde |
|---|---|---|
| `D1`–`D9` | Decisões de navegação | fluxos §2 |
| `P1`–`P5` | Itens pendentes (professor ou outra issue) | fluxos §9 |
| `L01`–`L22` | Lacunas no contrato OpenAPI e decisão do Núcleo (resolvida na 1.3.0, fora da v1 ou pendente) | fluxos §10 |
| `RFxx`, `RNxx`, `RNF-*` | Requisitos e regras | `docs/01-requisitos-e-regras.md` |
