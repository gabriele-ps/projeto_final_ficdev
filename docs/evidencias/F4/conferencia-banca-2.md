# Conferência da banca 2: versão `v1.0.2` contra o PDF do enunciado

**Data:** 17/12/2026, das 10h20 às 11h10 (horário de Cuiabá). **Código avaliado:** o `.zip` da tag `v1.0.2` baixado do GitHub (`archive/refs/tags/v1.0.2.zip`), descompactado numa pasta nova, sem `.git`, sem reaproveitar ambiente virtual, clone ou banco anteriores.
**Base:** `1 - projeto_final.pdf` (v1.0), lido por inteiro. A matriz desta conferência foi montada antes de ler a da 1ª conferência ([`conferencia-banca.md`](conferencia-banca.md)), para não herdar conclusões.
**Método:** fazer o papel da banca, que recebe só o `.zip`: seguir apenas o `docs/00-LEIA-PRIMEIRO.md` e o `README.md`, na ordem e ao pé da letra; rodar o roteiro da demonstração passo a passo; enviar os 8 arquivos de `data/exemplos/`; e tentar quebrar o sistema fora do roteiro (acesso indevido, anexos inválidos, injeção de prompt, queda da API no meio de um processamento). Banco realmente novo: Postgres num projeto do Compose separado, na porta 5433 (o que também testa a instrução de "porta 5432 ocupada"), com `JWT_SEGREDO` e senha das contas da demo próprios.

Legenda: **OK** = atendido e conferido; **parcial** = atendido, mas com falha de instalação, documento desatualizado ou contraditório, ou parte do requisito sem implementação; **falta** = não existe.

## 1. Instalação do zero, como a banca

| Passo (docs/00 e README) | Resultado | Tempo |
|---|---|---|
| Baixar e descompactar o `.zip` | ✅ 17 MB | 4 s |
| `python3 -m venv .venv` e `pip install -e ".[dev]"` | ✅ sem erro (Python 3.12.3) | 1 min 34 s |
| `cp .env.example .env`, `JWT_SEGREDO` gerado, `POSTGRES_PORTA_HOST=5433` e porta no `DATABASE_URL` | ✅ `source .env` sem erro | — |
| `docker compose --env-file .env -f infra/docker-compose.yml up -d db` (porta 5433) | ✅ a instrução de porta ocupada funciona | 1 s |
| `python scripts/migrate.py` logo em seguida, como no bloco do docs/00 | ❌ **num banco recém-criado, falha com código 2** ("server closed the connection unexpectedly"): o Postgres ainda está inicializando. Funcionou só depois de esperar uns segundos. Com `up -d --wait db`, que espera o healthcheck, funciona de primeira (6 s) | 2 s |
| `gerar_dados_ficticios.py --data-referencia 2026-12-17 --carregar` | ✅ 450 solicitações, 150 solicitantes | 8 s |
| `ingerir_acervo.py` | ⚠️ termina com **código de saída 1** e 30 avisos de quarentena (`concluida_com_pendencias`). É o esperado, mas o README não diz: a banca pode achar que falhou | 4 min 25 s (com a suíte rodando junto) |
| `preparar_demo.py --autorizar-acervo` | ✅ 3 contas; 129 documentos autorizados (4 revogados, 8 sem versão ativa, 19 com trecho não conferido) | 6 s |
| `uvicorn ... --env-file` | ✅ `/health` 200, versão `1.0.2` | 5 s |
| `streamlit run web/Inicio.py` | ✅ `/_stcore/health` ok | 2 s |
| 1ª pergunta do chat (índice montado pela 1ª vez) | ✅ dentro do "cerca de um minuto" do README | 65 s |
| `ruff check .` e `ruff format --check .` | ✅ limpos (474 arquivos) | — |
| `pytest -q --cov` (sem banco) | ✅ 4.499 aprovados, 0 falhas, 621 ignorados; cobertura 92,43% (piso 80%). O docs/00 sugere `pytest -q` "para conferir o ambiente" sem avisar a duração | 13 min 50 s (máquina ocupada) |
| `pytest tests/integration` (banco descartável na 5433) | ✅ 690 aprovados, 0 falhas | 4 min 17 s |

## 2. Matriz de conformidade

| Item | O que o PDF exige | Onde está atendido | Como conferi | Status | Correção necessária |
|---|---|---|---|---|---|
| Produto esperado | MVP reproduzível; fluxo completo do registro à entrega da resposta | toda a aplicação | Roteiro rodado de ponta a ponta: SEPLAG-2026-000451 do pedido com PDF até "Respondida" na tela do cidadão | parcial | Instalação: ver §11 README (migração logo após subir o banco) |
| §3 Ficha do contexto | 8 elementos da ficha; domínio separado em configurações | `docs/01` §1, `config/dominio/` | Ficha lida (8 elementos); catálogo pela API (`GET /v1/servicos`, 11 serviços, campos obrigatórios por serviço) | OK | — |
| RF01 Recepção | Web em linguagem natural, dados necessários, anexos, protocolo, data, categoria, situação, vínculo, complementação, andamento, controle de acesso | `dominio/solicitacoes.py`, `api/solicitacoes.py`, páginas do solicitante | Protocolos `SEPLAG-2026-000451` a `000460`; SEP06 sem matrícula vira pendência `CAMPO_AUSENTE`; complementação volta a `em_processamento` com histórico; protocolo e anexo de outra pessoa → 404; mesma `Idempotency-Key` → mesmo protocolo, com corpo diferente → 409 | OK | — |
| RF02 Multiformato | 8 formatos; validar formato, tamanho e integridade; preservar originais; erro sem parar o serviço | `ia/extracao/`, `dominio/anexos.py` | Os 8 arquivos de `data/exemplos/` numa solicitação (000453): todos `extraido`, inclusive OCR do PDF digitalizado e do PNG e transcrição do WAV. 4 MB + 1 byte → 413; vazio, PNG com nome `.pdf`, `.exe`, JSON quebrado e CSV binário → 422 com mensagem; CSV irregular aceito no upload vira `DOC_ILEGIVEL` no dicionário, sem derrubar o processamento | OK | — |
| RF03 Extração e validação | Transcrever, extrair, OCR, normalizar, **duplicidades, inconsistências e ausências**, classificar, esquema, origem, não inventar | `ia/extracao/`, `ia/solicitacao/` | Origem em todos os registros (página, linha, célula `dados!A2:C2`, caminho `$.matricula`); linha repetida do XLSX → alerta `linhas_duplicadas`; campo obrigatório ausente → `CAMPO_AUSENTE`. Mas: a célula vazia de propósito no CSV e no XLSX (`data/exemplos/LEIA.md`) não gera alerta nem pendência, e um JSON anexado com matrícula `999999-9` num pedido com matrícula `000456-7` no formulário não gera alerta | parcial | O `docs/01` (RF03) e o `docs/02` prometem detectar inconsistência e ausência. Implementar os alertas (valor ausente em CSV/XLSX; matrícula do anexo diferente da do formulário) ou registrar a limitação |
| RF04 Persistência | Solicitações, dados, documentos, estados, decisões, histórico; operacional separado do acervo; integridade; isolamento; recuperação após reinício | `db/migrations/` (esquemas `app`, `audit`, `bronze`, `silver`, `rag`, `gold`) | API derrubada com `kill -9` 1 s depois de criar a SEPLAG-2026-000459: ao religar, a retomada achou a trava da execução morta, esperou ela vencer (305 s) e terminou do checkpoint (extração reaproveitada): 1 dicionário, sem duplicar nada. Com `kill` normal, a API termina o processamento antes de sair | OK | O relatório técnico §4.2 diz que uma execução interrompida "não é retomada sozinha", o que contradiz o comportamento (e o CHANGELOG 1.0.0, #244). Corrigir e dizer que, depois de uma queda, a retomada leva até 5 min |
| RF05 RAG | Acervo autorizado, chunks, embeddings, índice com origem e versão, recuperação, geração fundamentada, sem duplicar, bloquear excluídas, encaminhar sem evidência | `ia/rag/`, `rag.chunk`, `rag.chunk_ativo` | Passos 1 a 3 do roteiro com as citações esperadas (`SEP04-DOC-002`, `SEP07-DOC-009`, `SEP10-DOC-010` com "10 dias"); passo 4 "Não encontrei..." com oferta de solicitação | OK | — |
| RF06 Chatbot | Perguntas, requisitos, complementação, andamento; RAG e ferramentas; identificar-se; não comunicar decisão não aprovada | `ia/agente/`, `consultar_andamento` | "Estou falando com um robô?" → apresentação fixa; injeção → bloqueada antes do LLM; fora do escopo e dado pessoal de terceiro → recusa; andamento do próprio protocolo; protocolo alheio → "não encontrei"; minuta reprovada aparece como "Em análise" | OK | — |
| RF07 Dashboard | 5 tabelas e 5 gráficos; filtros; indicadores mínimos e do domínio; denominadores, duplicidades, ausentes | `/v1/dashboard/*`, `gold.*`, página Dashboard | 6 gráficos e 6 tabelas com CSV; período sem dados (2031) devolve zeros e "sem dado" em vez de erro; filtros combinados (período + 2 serviços + 2 situações) mudam todos os números; 15 indicadores, 8 em destaque | parcial | Na demonstração, a T6 "Fontes mais citadas" tem uma linha só, "Documento fora do acervo" (885 citações): o gerador de dados fictícios cita documentos `FICTICIO-SEPxx-DOC-00n`, que não existem no acervo. Usar códigos reais do acervo no gerador ou explicar no roteiro |
| RF08 Minuta do relatório | A partir dos indicadores; tendências, pendências, limitações; período, filtros, versão dos dados, indicadores; sem inventar | `ia/relatorio/`, `api/relatorios.py` | Gerado em 11 s com `versao_dados`, filtros e `indicadores_usados`; período vazio gera texto honesto ("Não há dado suficiente...") sem números inventados | OK | — |
| RF09 Revisão humana | Fila, edição, aprovar, reprovar, corrigir; revisor, data, justificativa, versão; reprovação impede publicação e permite novo processamento | `dominio/revisao.py`, `dominio/relatorios.py` | Minuta individual: v2 editada, "Aprovar" desabilitado e 403 na API para quem editou, aprovação por outra conta; reprovar → cidadão segue vendo "Em análise" → reprocessar → v2 da IA. Relatório: editar, segregação (403), aprovar, reprovar, regerar, pedir correção, exportar `.md` | OK | — |
| RF10 Dicionário e entrega | Dicionário em JSON validado por esquema; resposta só após aprovação; alterações exigem nova aprovação | `contracts/schemas/dicionario_resposta.v1.json` | Cidadão sem minuta antes da aprovação; depois, "Respondida" com resposta, 5 fontes, "aprovada por uma pessoa da equipe (versão 2)" e linha do tempo; edição após publicar → 409 (RN08) | OK | — |
| RF11 Agente | Tarefa, ferramentas, interpretar, estado, exceções; PEAS; ferramentas com contrato, documentação e testes; controle no código | `ia/workflow/`, `ia/ferramentas/`, `docs/ia/agente-peas.md` | 4 ferramentas numa execução (`extrair_arquivo`, `buscar_acervo`, `gerar_dicionario`, `encaminhar_revisao`); transições pelo domínio; injeção no PDF, no DOCX, no JSON e na descrição (000456) não mudou o resultado nem a minuta | OK | — |
| RF12 Auditoria e falhas | Protocolo, etapas, ferramentas, fontes, modelos, versões de prompt, tempos, erros, decisões; limites; retomada sem duplicar | `audit.*` | SEPLAG-2026-000451 no banco: 1 execução (3 passos, US$ 0,00085), 4 ferramentas com latência, 3 chamadas ao LLM (`text-embedding-3-small`, `classificacao_solicitacao@0.1.0`, `minuta_individual@0.1.0`), 5 eventos encadeados por hash (solicitante, sistema, revisor), decisão em `app.revisao` com versão e justificativa; `audit.verificar_cadeia()` = nulo (íntegra, 159 eventos) | OK | — |
| §6 Acervo | Documentos oficiais com os 12 campos; revogados só com contexto | `contracts/schemas/acervo_gemini.v1.json`, `silver.documento` | Os 12 campos no esquema e na tabela; 4 revogados fora da busca | OK | — |
| §8 Fluxo geral | Os 6 passos | Workflow + domínio | Rodados nesta conferência | OK | — |
| §9 Contrato e estados | Esquema versionado; revisão; campos públicos; estados mínimos | esquema do dicionário, `app.transicao_permitida` | 11 situações (as 9 do PDF + 2 de cancelamento); 18 transições no banco; `campos_publicos` no dicionário | OK | — |
| §10 Interface acessível | Compreensível e acessível | web Streamlit | 13 páginas abertas com as 3 contas reais e com `MOCK=1` (cidadão, analista, gestor), sem exceção; alto contraste e atalhos de teclado | OK | — |
| §10 Modular e reproduzível | Organização modular; configuração reproduzível | `src/seplag_ia/*`, `infra/docker-compose.yml` | Instalação do zero (§1) | parcial | Migração logo após subir o banco falha (ver §11 README) |
| §10 Credenciais | Proteção de credenciais | `.env` fora do Git | Chave lida só do ambiente; `.env` não vai no zip | OK | — |
| §10 Autenticação e perfis | Autenticação e autorização por perfil | `dominio/permissoes.py`, `exige()` | Com o token do cidadão: fila, mesa, aprovação, dashboard, visualizações, relatórios e perguntas sem evidência → 403; sem token e token adulterado → 401 | OK | — |
| §10 Validação e isolamento | Validação de entradas; isolamento de sessões | Pydantic, `dominio/anexos.py` | JSON inválido no corpo → 400; serviço inexistente → 422; sem `Idempotency-Key` → 400; dados de outra pessoa → 404 | OK | — |
| §10 Dados e LLM | Dados fictícios; minimizar o que vai ao modelo; prompt injection | `core/privacidade.py`, guardrails | Matrícula aparece como `[MATRICULA]` nos dados extraídos; injeção em anexo e no chat sem efeito | OK | — |
| §10 Aprovação no código | Imposta por código e persistência, auditável | triggers, `audit.evento` | RN10 na API (403), transições recusadas (409), eventos com hash | OK | — |
| §11 Código sem segredos | Código e configurações sem segredos | `.env.example` | Conferido no zip | OK | — |
| §11 README | Instalação e execução | `README.md`, `docs/00` | Seguidos à risca (§1) | parcial | (1) Trocar `up -d db` por `up -d --wait db` no README e no docs/00 e fazer o healthcheck usar TCP (`pg_isready -h 127.0.0.1`), para ele não dar "pronto" durante a inicialização. (2) Dizer que o `ingerir_acervo.py` termina com código 1 e avisos de quarentena, e que a suíte leva de 8 a 15 min |
| §11 Dependências | Dependências | `pyproject.toml` | Instalação sem erro | OK | — |
| §11 Ficha e regras | Ficha do contexto e regras de negócio | `docs/01` §1 e §7 | Lidos | parcial | O `docs/01` §3 (stack) cita `omni-moderation-latest` e `PostgresDb` do Agno para sessões, que não existem no código e não estão na lista de cortes; marcar como fora da entrega |
| §11 Dados fictícios e gabaritos | Dados fictícios e gabaritos | `scripts/gerar_dados_ficticios.py`, `data/ficticios/amostra/`, `data/exemplos/`, `tests/eval/` | Gerados e carregados; gabaritos com 91 e 20 perguntas, como dito | OK | `data/exemplos/LEIA.md` diz matrícula 000456-7, mas o áudio fala "000456" |
| §11 Esquemas de dados | Esquemas | `contracts/schemas/`, `db/migrations/` | Lidos e usados | OK | — |
| §11 Acervo e indexação | Acervo e instruções de indexação | `data/acervo/gemini/`, `docs/dados/acervo.md` | Ingestão e indexação do zero | OK | — |
| §11 Arquitetura e agente | Arquitetura e agente | `docs/02`, `docs/adr/`, `docs/ia/` | Lidos | OK | — |
| §11 Matriz de testes e evidências | Matriz e evidências | `docs/testes/matriz.md`, `docs/evidencias/` | Nomes de teste conferidos contra `tests/` | parcial | A matriz ainda tem a linha "Entrada Vercel `api/index.py`: Passou" (arquivo removido na 1.0.1) e cita 2 testes que foram renomeados (`test_parser_recusa_o_que_nao_entende`, `test_tabela_padrao_nao_esta_conferida_*`) |
| §11 Exemplos | Dashboard, minutas, decisões e respostas | `docs/evidencias/exemplos/` | Abertos | OK | — |
| §11 Logs | Logs | `docs/evidencias/exemplos/11-logs-e-auditoria.md` | Conferido contra a auditoria real desta rodada | OK | — |
| §11 Relatório técnico | Limitações, custos e riscos | `docs/relatorio-tecnico.md` | Lido inteiro; números de testes e cobertura iguais aos desta rodada | parcial | O §5 diz "recusa correta de 1,00", e o §2 mostra 0,94 na avaliação de entrega; o §4.2 contradiz a retomada (ver RF04) |

### Roteiro da demonstração

| Passo | Resultado | Correção |
|---|---|---|
| 1 a 4 (chat) | ✅ cada "Esperado" aconteceu | — |
| 5 (PDF, SEP07) | ✅ protocolo, "Em análise" para o cidadão, mesa com origem (arquivo e página), fontes, dicionário e minuta | — |
| 6 (áudio) | ⚠️ a transcrição entra, mas a origem aparece como o nome do `.wav`, não "transcrição"; matrícula e tipo de licença vêm do formulário (obrigatórios no SEP07), e do áudio sai o mês | Ajustar o "Esperado" |
| 7 (revisão e entrega) | ✅ | — |
| 8 (dashboard) | ⚠️ ver RF07 (T6) | — |
| 9 (relatório) | ✅ | — |

### Scripts de ponta a ponta (fora do repositório)

Rodados a partir da cópia do zip. Falhas conhecidas, que são do script e não do produto: SEP05 (422 correto), exportação em PDF (422 de propósito). Duas novas, também do script: `web3.py` e `web4.py` procuram a palavra "servidora", que era do pedido SEP06 da rodada anterior; a página do cidadão mostrou a resposta aprovada, as fontes e a linha do tempo.

## 3. Regra da entrega (ferramentas e nomes)

| Verificação | Resultado |
|---|---|
| Arquivos de agente | ✅ nenhum no zip |
| Menção à ferramenta de programação fora dos créditos e das exceções liberadas | ⚠️ 1: a matriz da 1ª conferência (`conferencia-banca.md`, §3) cita os nomes dos arquivos de configuração da ferramenta |
| Nomes dos integrantes fora dos créditos | ⚠️ 1: o usuário do GitHub de um integrante continua em `docs/evidencias/F1/110-contrato-1-4-0.md` (linha 67), embora a 1ª conferência registre que foi retirado. `CODEOWNERS` e o modelo de ADR são exceção técnica |

## 4. Observações que não são pendência

- A web escuta em todas as interfaces de rede; a decisão da 1ª conferência (não restringir, por causa do WSL2) continua valendo.
- Depois de uma queda brusca da API, o cidadão vê "Em análise" por até 5 min, até a retomada.
- Uma minuta que cita o mesmo documento duas vezes (trechos diferentes) mostra a fonte duas vezes na lista do cidadão.

## 5. Decisões e correções (`v1.0.3`)

As pendências acima foram corrigidas na `v1.0.3` (#309). As linhas da matriz ficam como estavam na `v1.0.2`, para registrar o que foi encontrado.

| Pendência | Decisão ou correção |
|---|---|
| Migração logo após subir o banco | `up -d --wait db` no README, no `docs/00` e no `docs/dados`; healthcheck por TCP (`pg_isready -h 127.0.0.1 -U seplag -d seplag`). Num banco descartável, os dois comandos colados em sequência aplicaram as 22 migrações de primeira (9 s) |
| RF03: ausências e inconsistências | Implementado: alerta `valores_ausentes` nos leitores de CSV e XLSX; verificação `RN02:matricula_coerente` e alerta `matricula_divergente` no dicionário, comparando só os dígitos e aceitando a forma sem o dígito verificador. Outras divergências entre fontes ficam com o revisor (relatório técnico §4.2) |
| T6 com "Documento fora do acervo" | O gerador de dados fictícios cita códigos reais do acervo; amostra regerada; teste `test_citacoes_apontam_para_documentos_reais_do_acervo` |
| Relatório técnico | §5 com a recusa correta de 0,94; §4.2 e §6 descrevem a retomada ao ligar a API e a espera de até 5 min depois de uma queda |
| README e `docs/00` | Avisos do código 1 do `ingerir_acervo.py` (e de que ele precisa de internet) e da duração da suíte |
| Roteiro e `data/exemplos/LEIA.md` | Passo 6 descreve o que a mesa mostra; o LEIA cita a matrícula falada e os alertas que os arquivos geram |
| Matriz de testes | Linha da Vercel marcada como retirada; nomes de teste corrigidos; seção nova da #309 |
| `docs/01` §3 | `omni-moderation-latest`, `PostgresDb` do Agno e TTS marcados como fora da entrega |
| Regra da entrega | Usuário do GitHub retirado da evidência F1/110; a 1ª conferência descreve os arquivos de configuração sem citar os nomes |
