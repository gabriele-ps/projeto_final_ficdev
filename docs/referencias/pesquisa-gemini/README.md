# Relatórios de pesquisa do Gemini (acervo do RAG)

Esta pasta guarda os relatórios da **etapa 1** do acervo: um por lote, gerados no Gemini (modelo Hydrogen, com Deep Research). Cada relatório foi depois convertido em JSON (Gemini, modelo Neon) e salvo em `data/acervo/gemini/<LOTE>.json`. O método completo está no [relatório técnico](../../relatorio-tecnico.md), §1.1.

Os relatórios são a evidência da pesquisa: mostram de onde vieram as fontes antes da conferência automática. O que o chatbot usa são os JSONs, não estes arquivos.

## Como salvar

- Um arquivo por lote, com o mesmo nome do JSON: `GERAL.pdf`, `SEP01.pdf`, …, `SEP10.pdf` (exportados do Gemini em PDF).
- Antes do commit, confira que o relatório não tem dado pessoal (nome, CPF, e-mail ou telefone de pessoa) nem link de conversa privada do Gemini. Contato institucional (telefone ou e-mail da SEPLAG) pode ficar.
- O repositório é público: só entra conteúdo de fontes públicas.

| Lote | Relatório | JSON gerado |
|---|---|---|
| GERAL | [`GERAL.pdf`](GERAL.pdf) | [`GERAL.json`](../../../data/acervo/gemini/GERAL.json) |
| SEP01 Concursos públicos | [`SEP01.pdf`](SEP01.pdf) | [`SEP01.json`](../../../data/acervo/gemini/SEP01.json) |
| SEP02 Posse em cargo público | [`SEP02.pdf`](SEP02.pdf) | [`SEP02.json`](../../../data/acervo/gemini/SEP02.json) |
| SEP03 Remuneração | [`SEP03.pdf`](SEP03.pdf) | [`SEP03.json`](../../../data/acervo/gemini/SEP03.json) |
| SEP04 Holerite | [`SEP04.pdf`](SEP04.pdf) | [`SEP04.json`](../../../data/acervo/gemini/SEP04.json) |
| SEP05 Rendimentos | [`SEP05.pdf`](SEP05.pdf) | [`SEP05.json`](../../../data/acervo/gemini/SEP05.json) |
| SEP06 Progressão funcional | [`SEP06.pdf`](SEP06.pdf) | [`SEP06.json`](../../../data/acervo/gemini/SEP06.json) |
| SEP07 Licenças | [`SEP07.pdf`](SEP07.pdf) | [`SEP07.json`](../../../data/acervo/gemini/SEP07.json) |
| SEP08 Consignação | [`SEP08.pdf`](SEP08.pdf) | [`SEP08.json`](../../../data/acervo/gemini/SEP08.json) |
| SEP09 Atualização cadastral | [`SEP09.pdf`](SEP09.pdf) | [`SEP09.json`](../../../data/acervo/gemini/SEP09.json) |
| SEP10 Andamento de requerimentos | [`SEP10.pdf`](SEP10.pdf) | [`SEP10.json`](../../../data/acervo/gemini/SEP10.json) |
