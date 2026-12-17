# Workflow `ProcessarSolicitacao` (#57): RF11, RF12

Código: `src/seplag_ia/ia/workflow/`. Decisão: ADR-003 (veja "Resultado do spike"). Contrato: `docs/ia/ferramentas.md` §8.

## Etapas

| Etapa | O que faz | Checkpoint (`app.processamento_etapa`) |
|---|---|---|
| `extrair` | T4/T5 (#56) em cada anexo. O conteúdo vem de `PortaSolicitacao.conteudo_anexo`, que só devolve anexo da própria solicitação. Falha → `marcar_extracao(erro)` e segue | uma linha por anexo; chave = sha256 do arquivo |
| `gerar_dicionario` | T1 (`buscar_fontes`) + `gerar_dicionario` (#58); grava pela porta. A consulta de T1 (`montar_consulta`, em `fontes.py`, #268) junta a descrição, as complementações, o tipo de licença, a consignatária ou o concurso extraídos e até 400 caracteres do texto dos anexos. Ela passa por `mascarar()`, tem no máximo 1.000 caracteres e recebe os sinônimos do acervo (`expandir_consulta`) | chave = sha256 de descrição, campos, extrações e anexos com erro |
| `encaminhar` | `transicionar(em_processamento → aguardando_revisao)` pelo domínio | chave = sha256 do dicionário |

Antes das etapas, `recebida → em_processamento`. Se houver erro definitivo, `em_processamento → erro_processamento`. Uma solicitação em outra situação é **ignorada** (idempotência).

## Disparo: `executar(solicitacao_id, motivo=...)`

| `motivo` | Quem chama | Rodada |
|---|---|---|
| `criacao` | API, depois de criar a solicitação | a última (1 na primeira vez) |
| `complementacao` | API, depois de `aguardando_complementacao → em_processamento` | **nova** |
| `reprocessamento` | API, depois de `em_correcao → em_processamento` | **nova** |
| `retentativa` | API ou job, depois de `erro_processamento → em_processamento` | **nova** |
| `retomada` (padrão) | a API, ao ligar, para solicitação parada em `recebida` ou `em_processamento` (#244, #312) | a última |

Numa rodada nova, tudo é refeito com os dados atuais, menos a extração de anexos já lidos (mesmo sha256): sem novo OCR nem transcrição. Dentro da rodada, etapa `concluida` com a mesma chave é reaproveitada, e etapa com `erro` **sempre** é refeita. Duas proteções evitam que o Workflow fique parado num checkpoint antigo, mesmo se o motivo vier errado:
- se a última rodada já encaminhou e a solicitação voltou a `em_processamento`, abre-se rodada nova;
- mudou a entrada (descrição, campos, anexos), mudou a chave, e a etapa é refeita.

## Garantias

- **Uma execução por solicitação:** a trava (`processando_ate`, #148) é pega antes de tudo, dura `prazo_total_s + 60 s` e é liberada no fim, mesmo com exceção. Com a trava de outra execução, o resultado é `em_andamento_por_outro`, sem fazer nada. Se a execução morrer, a trava vence sozinha.
- **LGPD do checkpoint:** a saída das etapas pode ter texto de anexo. Ela vai **cifrada** pelo `Cifrador` para `app.processamento_etapa` (`CheckpointPostgres`), nunca para o `session_state` do Agno, que aqui vive só durante a execução (`InMemoryDb`). No fim da rodada, as saídas são apagadas, menos a da extração. O banco apaga todas quando a solicitação chega a uma situação final. Erro grava só o código, sem saída.
- **Novas tentativas:** só em falha transitória (`FALHA_EXTERNA`, `TEMPO_ESGOTADO`, `ErroLLM` levantado por `buscar_fontes`), com backoff de 0,5 s, 1 s... (`tentativas_extras = 2`). A busca do acervo (`fontes_do_acervo`, #217) não levanta: ali valem só as retentativas do `ClienteLLM`, e depois o pedido segue sem fontes.
- **Limites:** `prazo_total_s = 240` e `max_chamadas = 20` por execução. `max_chamadas` conta as chamadas externas feitas pelas etapas, **uma por tentativa**: a extração de cada anexo (com as novas tentativas em falha transitória), a busca de fontes e a geração do dicionário. Não são chamadas decididas pelo modelo: a ordem das etapas é fixa. Por isso o teto do RF12 para o chat (8 chamadas de ferramenta por mensagem) não serve aqui: uma solicitação com 10 anexos já faz 12 chamadas sem nenhuma retentativa. Estourou → `interrompida`, a solicitação continua em `em_processamento` e a próxima execução retoma dos checkpoints (o que já foi extraído não é refeito).
- **Auditoria:** `PortaSolicitacao.registrar_execucao` é chamada duas vezes com o mesmo id: `em_andamento` antes da primeira chamada ao LLM, para `audit.chamada_llm` apontar para a execução (#218), e o resultado no fim. Se o processo morrer no meio, a linha fica `em_andamento` até a próxima execução da mesma solicitação, que a marca `interrompida`. Recebe uma `ExecucaoAgente`, com as colunas e os CHECKs de `audit.execucao_agente`: `alvo = "processar_solicitacao"`, `passos` = etapas executadas (as reaproveitadas não contam), `erro` no formato `etapa.codigo` em minúsculas. O `ExecucaoAgente` recusa o que o banco recusaria. Os detalhes por etapa (status, latência, chamadas) vão para o log `execucao_workflow`, sem conteúdo.
- **O LLM não muda estado:** toda transição é pedida ao domínio pela porta (`Ator.sistema()`), que pode recusar. A recusa vira erro da etapa.

## O que o Núcleo implementa e liga

Implementado na #179.

- **`PortaSolicitacao`**: `dominio/processamento.py` (`PortaSolicitacaoDominio`), sobre o `ServicoRevisao` e a `MaquinaEstados`:
  - `carregar`: descrição e campos **decifrados**, anexos vinculados e a situação no enum do contrato. Solicitação inexistente → `LookupError`.
  - `complementacoes` (#188): texto das respostas aos pedidos de complementação, **decifrado**, do pedido mais antigo para o mais novo (só os respondidos). O Núcleo o preenche a partir de `app.pedido_complementacao.resposta_cifrado` (`RepositorioSolicitacoes.textos_complementacao`); as complementações só com campos ou anexos ficam fora.
  - `conteudo_anexo`: no Postgres, o filtro de dono está no próprio `SELECT` (`a.id = %s AND a.solicitacao_id = %s`). Anexo de outra solicitação, ou ainda não vinculado, → `None`.
  - `marcar_extracao`: `concluida` é gravada como `extraido` (valor do banco e do contrato) e `erro` como `erro`.
  - `salvar_dicionario`: `ServicoRevisao.registrar_minuta_ia`, que grava a versão da IA e leva `em_processamento → aguardando_revisao` **na mesma transação**. É idempotente: se a solicitação já está em `aguardando_revisao` com uma versão da IA de mesmo conteúdo, nada é gravado.
  - `transicionar`: as transições do sistema (`recebida → em_processamento`, `em_processamento → erro_processamento`...) vão para a `MaquinaEstados` com `Ator.sistema()`. `em_processamento → aguardando_revisao` só **confirma** o que `salvar_dicionario` já fez: se a solicitação já está em `aguardando_revisao`, nada acontece (encaminhar de novo não dá erro nem duplica a versão); em outra situação, `TransicaoInvalida`. Assim, sem minuta gravada ninguém chega à revisão.
  - `registrar_execucao`: `INSERT` coluna a coluna em `audit.execucao_agente`, com o `correlation_id` da requisição. Com `ON CONFLICT (id) DO UPDATE`, o fim da execução fecha a linha aberta como `em_andamento`; linha encerrada não muda. Ao abrir, as que ficaram abertas para a mesma solicitação viram `interrompida`.
  - Armazenamento: `ProcessamentoPostgres` (`dominio/processamento_postgres.py`) ou `ProcessamentoEmMemoria` (`dominio/processamento_memoria.py`), o mesmo backend das solicitações.
- **Checkpoint**: `CheckpointPostgres(banco, cifrador)` com o cifrador das solicitações (em `preview`/`producao`, o de teste já deixa as rotas em 503). Sem banco, `CheckpointMemoria`.
- **Disparo**: `api/processamento.py` (`DisparoProcessamento`), montado em `criar_app` sobre a mesma persistência. O `POST /v1/solicitacoes` agenda `motivo="criacao"` com `BackgroundTasks` do FastAPI: a resposta sai antes e o Workflow roda depois, na mesma instância, levando o `correlation_id`. A repetição com a mesma `Idempotency-Key` também agenda: se o primeiro disparo se perdeu, este retoma; se não, o Workflow ignora ou encontra a trava. Falha inesperada vira log `processamento_falhou` só com o tipo do erro.
- **Workflow**: montado no primeiro disparo. Com `OPENAI_API_KEY`, OCR, transcrição e LLM da OpenAI; sem ela, só as regras determinísticas (sem OCR nem transcrição). A busca de fontes (T1) é a mesma do chat (#217): `fontes_do_acervo` traz até 5 trechos vigentes do serviço da solicitação (`GERAL` busca em todo o acervo), e a minuta cita `[n]`. O índice em memória é um só para o chat e o Workflow (`AcervoCompartilhado`), montado no primeiro uso. Sem evidência ou sem a chave, não há fontes: sem pendência pública, o resultado é `encaminhar_humano` (RN06). Se o LLM não citar nenhuma fonte, vale a mesma regra: os trechos não respondem ao pedido. Se a busca falhar (OpenAI fora, acervo ilegível), o pedido também segue sem fontes para a revisão, com o log `falha_busca_fontes`. É um desvio de `ferramentas.md` §8.5, que mandaria para `erro_processamento`: no MVP não há retentativa, e o pedido ficaria parado.
- **Complementação** (#114): o `POST /v1/solicitacoes/{protocolo}/complementacao` leva a solicitação de `aguardando_complementacao` de volta para `em_processamento` (ator solicitante) e agenda `motivo="complementacao"` pelo mesmo `DisparoProcessamento.agendar`. O Workflow abre uma rodada nova: os anexos já extraídos são reaproveitados, e o dicionário é refeito com os campos e anexos novos e com o texto da resposta (`DadosSolicitacao.complementacoes`, #188).
- **Outros motivos**: `reprocessamento` e `retentativa` vêm de `POST /v1/revisao/{protocolo}/reprocessamento` (#256). `retomada` roda ao ligar a API (`DisparoProcessamento.retomar_parados`, no `lifespan`, #244): o `BackgroundTasks` morre com o processo, e a solicitação que estava sendo processada ficaria parada (em `recebida`, se a queda veio antes da transição, #312). Se a trava ainda está com a execução morta, a retomada espera ela vencer (cerca de 5 min) e tenta mais uma vez.

