# Extração multiformato (T4 e T5): RF02, RF03, RF18

Código: `src/seplag_ia/ia/extracao/`. Contrato: `docs/ia/ferramentas.md` §5 (T4 `extrair_arquivo`, T5 `transcrever_audio`). Issue #56.

## Formatos

| Formato (RF02) | Tipo | Extrator | Origem preservada |
|---|---|---|---|
| Texto | `text/plain` | `texto@1` | `linha` |
| PDF textual | `application/pdf` | `pymupdf@1` | `pagina` |
| PDF digitalizado | `application/pdf` (página sem texto) | `pymupdf@1` + visão `gpt-5.6-luna` | `pagina`, `ocr=true` |
| Imagem de documento | `image/png`, `image/jpeg` | `visao@1` | `ocr=true` |
| DOCX | `...wordprocessingml.document` | `docx_xml@1` (biblioteca padrão) | `linha` (parágrafo); `celula=tabela N` |
| XLSX | `...spreadsheetml.sheet` | `openpyxl@1` | `linha`, `celula=Aba!A2:D2` |
| CSV | `text/csv` (UTF-8) | `pandas_csv@1` | `linha` do arquivo (1 = cabeçalho) |
| JSON | `application/json` | `json@1` | `celula` = caminho (`$.servidor.matricula`) |
| Áudio | `audio/*` | `gpt-4o-mini-transcribe`, reserva `whisper-1` | `duracao_segundos` |

## Regras

- **Erro não derruba (RF02):** só sai `ErroExtracao` (`ARQUIVO_INVALIDO`, `TEMPO_ESGOTADO`, `FALHA_EXTERNA`). O Workflow marca `situacao_extracao = erro`, cria a pendência `DOC_ILEGIVEL` e segue. A mensagem e o log levam só o tipo do erro, nunca conteúdo.
- **Idempotência (RN05):** por `(sha256, extrator)`. O mesmo arquivo não volta ao OCR nem ao STT.
- **Limites:** 4 MiB por arquivo, 20 páginas com OCR, 200 000 caracteres e 60 s por anexo. O excedente vira o alerta `paginas_nao_processadas`.
- **Alertas para o revisor:** `paginas_nao_processadas`, `ocr_indisponivel`, `linhas_duplicadas` (CSV/XLSX) e `sem_texto`.
- **Texto cru:** a saída não é mascarada (T4, regra 7). Quem manda o texto a um LLM (`extrair_campos`, T6, T9) mascara antes. A imagem e o áudio vão ao modelo sem mascarar (D16: dados fictícios).
- **Segurança de arquivo:** DOCX/XLSX com mais de 50 MB descompactados são recusados (bomba de zip). DOCX com DTD (`<!DOCTYPE`/`<!ENTITY`) é recusado (XXE e billion laughs), porque o `defusedxml` não está na stack. PDF com senha é `ARQUIVO_INVALIDO`.
- **Auditoria (RF12):** cada chamada de OCR e de STT gera um `RegistroExecucao` (`operacao` = `ocr` ou `transcricao`) com modelo, tokens, custo e latência, sem conteúdo. O custo do STT fica `None` (desconhecido) enquanto o modelo não estiver na tabela de preços.

## Fora desta entrega

- **TTS** (`gpt-4o-mini-tts`): cortado do MVP (docs/05 §4, #72).
- **Busca do anexo e conferência de dono no SQL:** ficam no Workflow (#57), que chama o `Extrator` com os bytes.
- **Detector de injeção** no texto extraído (`possivel_injecao_prompt`): depende do guardrail #55.
