# Workflow `ProcessarSolicitacao` (#57): RF11, RF12

Código: `src/seplag_ia/ia/workflow/`. Decisão: ADR-003 (veja "Resultado do spike").

## Etapas

| Etapa | O que faz | Checkpoint |
|---|---|---|
| `extrair` | T4/T5 (#56) em cada anexo. O conteúdo vem de `PortaSolicitacao.conteudo_anexo`, que só devolve anexo da própria solicitação. Falha → `marcar_extracao(erro)` e segue | por anexo (`extraidos`, `anexos_com_erro`) |
| `gerar_dicionario` | T1 (`buscar_fontes`) + `gerar_dicionario` (#58); grava pela porta | `dicionario` |
| `encaminhar` | `transicionar(em_processamento → aguardando_revisao)` pelo domínio | `etapas_concluidas` |

Antes das etapas, `recebida → em_processamento`. Se houver erro definitivo, `em_processamento → erro_processamento`. Uma solicitação em outra situação é **ignorada** (idempotência).

## Garantias

- **Estado persistido e retomada:** `session_state` do Agno no `db` (`session_id = processar-<id>`). Uma execução interrompida (prazo ou limite de chamadas) fica `em_processamento` e retoma sem refazer etapas nem anexos.
- **Novas tentativas:** só em falha transitória (`FALHA_EXTERNA`, `TEMPO_ESGOTADO`, `ErroLLM` na busca), com backoff de 0,5 s, 1 s... (`tentativas_extras = 2`).
- **Limites:** `prazo_total_s = 240` e `max_chamadas = 20` por execução.
- **Auditoria:** `PortaSolicitacao.registrar_execucao` recebe a linha de `audit.execucao_agente` (etapas, status, latência, chamadas, custo; sem conteúdo). As chamadas de LLM têm o próprio `RegistroExecucao`.
- **O LLM não muda estado:** toda transição é pedida ao domínio pela porta (`Ator.sistema()`), que pode recusar. A recusa vira erro da etapa.

## O que o Núcleo implementa

`PortaSolicitacao` (`portas.py`): `carregar`, `conteudo_anexo` (filtro de dono no SQL), `marcar_extracao`, `salvar_dicionario`, `transicionar` (sobre `MaquinaEstados`) e `registrar_execucao`. O disparo vem do `POST` da solicitação, do job diário e do reprocessamento.
