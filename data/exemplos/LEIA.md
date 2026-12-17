# Arquivos de exemplo para anexar (RF02)

Um arquivo por formato aceito pela solicitação, para testar o upload, a extração e o OCR. **Todos os dados são fictícios** (nome "Joao Exemplo Teste", matrícula 000456-7, "Rua Ficticia 100"; o áudio fala só "000456", sem o dígito verificador). Todos passam na validação de tipo e tamanho do sistema (`seplag_ia.dominio.anexos.validar_arquivo`, até 4 MB).

| Arquivo | Formato (RF02) | Serviço sugerido | O que o sistema faz |
|---|---|---|---|
| `atestado_ficticio.pdf` | PDF textual | SEP07 (licenças) | extrai o texto com a página de origem |
| `comprovante_digitalizado_ficticio.pdf` | PDF digitalizado (só imagem) | SEP09 (cadastro) | OCR da página |
| `comprovante_residencia_ficticio.png` | imagem | SEP09 | OCR |
| `requerimento_ficticio.docx` | DOCX | SEP09 | extrai textos e tabelas |
| `dados_cadastrais_ficticios.json` | JSON | SEP09 | lê e valida os campos |
| `dados_cadastrais_ficticios.xlsx` | XLSX | SEP09 | lê as células (há uma linha duplicada e um valor ausente de propósito: alertas `linhas_duplicadas` e `valores_ausentes`) |
| `dados_cadastrais_ficticios.csv` | CSV | SEP09 | lê os registros (um valor ausente de propósito: alerta `valores_ausentes`) |
| `pedido_licenca_capacitacao_ficticio.wav` | áudio | SEP07 | transcreve e extrai matrícula, tipo de licença e mês |

O texto digitado, o 8º formato, é a própria descrição do pedido.

O áudio é uma fala sintética (TTS da OpenAI) do texto "Sou servidor, matrícula zero zero zero quatro cinco seis, e quero pedir licença para capacitação de trinta dias a partir de março de dois mil e vinte e sete. Dados fictícios.".

Uso no roteiro da demonstração: `docs/ia/roteiro-demo.md`.
