# Workflow `ProcessarSolicitacao` (#57): RF11, RF12

Código: `src/seplag_ia/ia/workflow/`. Decisão: ADR-003 (veja "Resultado do spike"). Contrato: `docs/ia/ferramentas.md` §8.

## Etapas

| Etapa | O que faz | Checkpoint (`app.processamento_etapa`) |
|---|---|---|
| `extrair` | T4/T5 (#56) em cada anexo. O conteúdo vem de `PortaSolicitacao.conteudo_anexo`, que só devolve anexo da própria solicitação. Falha → `marcar_extracao(erro)` e segue | uma linha por anexo; chave = sha256 do arquivo |
| `gerar_dicionario` | T1 (`buscar_fontes`) + `gerar_dicionario` (#58); grava pela porta | chave = sha256 de descrição, campos, extrações e anexos com erro |
| `encaminhar` | `transicionar(em_processamento → aguardando_revisao)` pelo domínio | chave = sha256 do dicionário |

Antes das etapas, `recebida → em_processamento`. Se houver erro definitivo, `em_processamento → erro_processamento`. Uma solicitação em outra situação é **ignorada** (idempotência).

## Disparo: `executar(solicitacao_id, motivo=...)`

| `motivo` | Quem chama | Rodada |
|---|---|---|
| `criacao` | API, depois de criar a solicitação | a última (1 na primeira vez) |
| `complementacao` | API, depois de `aguardando_complementacao → em_processamento` | **nova** |
| `reprocessamento` | API, depois de `em_correcao → em_processamento` | **nova** |
| `retentativa` | API ou job, depois de `erro_processamento → em_processamento` | **nova** |
| `retomada` (padrão) | job, para solicitação parada em `em_processamento` | a última |

Numa rodada nova, tudo é refeito com os dados atuais, menos a extração de anexos já lidos (mesmo sha256): sem novo OCR nem transcrição. Dentro da rodada, etapa `concluida` com a mesma chave é reaproveitada, e etapa com `erro` **sempre** é refeita. Duas proteções evitam que o Workflow fique parado num checkpoint antigo, mesmo se o motivo vier errado:
- se a última rodada já encaminhou e a solicitação voltou a `em_processamento`, abre-se rodada nova;
- mudou a entrada (descrição, campos, anexos), mudou a chave, e a etapa é refeita.

## Garantias

- **Uma execução por solicitação:** a trava (`processando_ate`, #148) é pega antes de tudo, dura `prazo_total_s + 60 s` e é liberada no fim, mesmo com exceção. Com a trava de outra execução, o resultado é `em_andamento_por_outro`, sem fazer nada. Se a execução morrer, a trava vence sozinha.
- **LGPD do checkpoint:** a saída das etapas pode ter texto de anexo. Ela vai **cifrada** pelo `Cifrador` para `app.processamento_etapa` (`CheckpointPostgres`), nunca para o `session_state` do Agno, que aqui vive só durante a execução (`InMemoryDb`). No fim da rodada, as saídas são apagadas, menos a da extração. O banco apaga todas quando a solicitação chega a uma situação final. Erro grava só o código, sem saída.
- **Novas tentativas:** só em falha transitória (`FALHA_EXTERNA`, `TEMPO_ESGOTADO`, `ErroLLM` na busca), com backoff de 0,5 s, 1 s... (`tentativas_extras = 2`).
- **Limites:** `prazo_total_s = 240` e `max_chamadas = 20` por execução. Estourou → `interrompida`, a solicitação continua em `em_processamento` e a próxima execução retoma.
- **Auditoria:** `PortaSolicitacao.registrar_execucao` recebe uma `ExecucaoAgente`, com as colunas e os CHECKs de `audit.execucao_agente`: `alvo = "processar_solicitacao"`, `passos` = etapas executadas (as reaproveitadas não contam), `erro` no formato `etapa.codigo` em minúsculas. O `ExecucaoAgente` recusa o que o banco recusaria. Os detalhes por etapa (status, latência, chamadas) vão para o log `execucao_workflow`, sem conteúdo.
- **O LLM não muda estado:** toda transição é pedida ao domínio pela porta (`Ator.sistema()`), que pode recusar. A recusa vira erro da etapa.

## O que o Núcleo implementa e liga

- `PortaSolicitacao` (`portas.py`): `carregar`, `conteudo_anexo` (filtro de dono no SQL), `marcar_extracao`, `salvar_dicionario`, `transicionar` (sobre `MaquinaEstados`) e `registrar_execucao` (`INSERT` coluna a coluna em `audit.execucao_agente`).
- `checkpoint = CheckpointPostgres(banco, cifrador)` com o cifrador real (#37). Nos testes e na demo local, `CheckpointMemoria`.
- O disparo vem do `POST` da solicitação, do job diário e do reprocessamento, cada um com o seu `motivo`.
