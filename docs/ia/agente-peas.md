# Quadro PEAS dos agentes (RF11, #64)

PEAS = **P**erformance (medida de desempenho), **E**nvironment (ambiente), **A**ctuators (atuadores) e **S**ensors (sensores). Detalha o resumo de [`docs/02` §9](../02-arquitetura-e-fluxogramas.md#9-agente-workflow-ferramentas-e-guardrails-rf11rf12). Descreve o que está na `develop` em 15/12/2026; o que ainda não está ligado aparece marcado e reunido em [Diferenças entre o desenho e o código](#diferenças-entre-o-desenho-e-o-código).

## Os dois agentes

| | Workflow `ProcessarSolicitacao` | Agent do chat (Assistente) |
|---|---|---|
| Objetivo | Transformar uma solicitação em dicionário e minuta, prontos para a revisão humana | Responder dúvidas com base no acervo, com citação, ou dizer "não encontrei" e oferecer uma solicitação |
| Implementação | `agno.workflow.Workflow` com 3 etapas: `extrair` → `gerar_dicionario` → `encaminhar` | `ServicoChat` com o `MotorRag`, determinístico. O `agno.Agent` do ADR-003 entra pela mesma interface (`MotorAgente`) depois da entrega |
| Código | [`processar_solicitacao.py`](../../src/seplag_ia/ia/workflow/processar_solicitacao.py) | [`assistente.py`](../../src/seplag_ia/ia/agente/assistente.py) |
| Quem dispara | API, em segundo plano ([`api/processamento.py`](../../src/seplag_ia/api/processamento.py)) | API, a cada mensagem ([`api/conversas.py`](../../src/seplag_ia/api/conversas.py)) |
| Papel do LLM | Classificar, ler imagem e áudio e redigir a minuta [D1] | Redigir a resposta, o título e o resumo da conversa |
| Documentação | [workflow.md](workflow.md) | [agente-chat.md](agente-chat.md) |

Nos dois, o fluxo, os limites e as decisões são do código. O LLM só produz texto ou uma classificação, que o código confere antes de usar. As marcas [D1] a [D8] indicam o que ainda não está ligado ou difere do desenho.

## Quadro resumido

| | Workflow `ProcessarSolicitacao` | Agent do chat |
|---|---|---|
| **Performance** | Solicitação entregue à revisão sem erro, minuta sem fonte inventada, execução auditada. Metas e limites: custo ≤ US$ 0,03 por solicitação, 240 s por execução | Avaliação real com 91 perguntas (16/12): hit@5 **0,95**, fidelidade **1,00**, recusa correta **0,94**, recusa indevida **0,11**. Custo medido: US$ 0,0015 por pergunta (meta ≤ US$ 0,005). Latência: mediana 1,9 s e máxima 4,2 s (meta p95 ≤ 12 s) |
| **Environment** | Solicitação, campos, anexos, complementações, regras por serviço, banco, OpenAI | Acervo autorizado, catálogo de serviços, conversa do usuário, OpenAI |
| **Actuators** | Gravar a extração, o dicionário e a minuta; pedir transições ao domínio; registrar a execução | Resposta com citações, "não encontrei" com oferta de solicitação, bloqueio, título e resumo |
| **Sensors** | Descrição, formulário, textos extraídos, transcrições, situação, checkpoint e erros das ferramentas | Mensagem, tags, histórico e resumo, trechos recuperados com score, nome e tipo dos anexos [D6] |

## P: medida de desempenho

### Qualidade das respostas (RAG do chat)

Rodada real de 14/12/2026, prompt `rag_resposta@0.2.0`, gabarito de 20 perguntas (10 com resposta no acervo e 10 sem). Evidência: [2026-12-14-real-v0.2.0.md](../evidencias/avaliacao/2026-12-14-real-v0.2.0.md).

| Métrica | O que mede | Resultado | Meta |
|---|---|---|---|
| hit@5 | O documento esperado está entre os 5 primeiros recuperados | **0,90** (9/10) | ≥ 0,85 |
| Fidelidade de citação | Toda citação está no texto do documento citado. Confere que o trecho existe, não que a resposta decorre dele | **1,00** (8/8) | ≥ 0,90 |
| Recusa correta | Sem resposta no acervo, o sistema recusou | **1,00** (10/10) | ≥ 0,90 |
| Recusa indevida | Havia resposta no acervo e o sistema recusou (quanto menor, melhor) | **0,20** (2/10) | informativa |

A recusa indevida é o preço da prudência: entre inventar e recusar, o agente recusa. Vinte perguntas servem para detectar regressão, não para conclusões estatísticas. Definições e calibração: [avaliacao.md](avaliacao.md).

Essas métricas são do chat. **O Workflow ainda não tem avaliação com gabarito** (acerto da classificação e dos campos); o que garante o comportamento dele são os testes citados abaixo.

### Custo, latência e auditoria

| Medida | Meta ou limite | Como é medida | Situação |
|---|---|---|---|
| Custo | ≤ US$ 0,005 por pergunta e ≤ US$ 0,03 por solicitação (RNF-QUA-04) | Tokens × tabela de preços versionada ([`precos.py`](../../src/seplag_ia/ia/llm/precos.py)). Custo desconhecido fica nulo, nunca zero | Medido na conferência da banca de 16/12: US$ 0,0015 por pergunta e US$ 0,0012 por solicitação processada (relatório técnico §3). Uma execução com transcrição de áudio fica com custo nulo, porque a transcrição é cobrada por minuto e não está na tabela |
| Latência do chat | Resposta completa p95 ≤ 12 s (RNF-UX-07) | `latencia_ms` de cada chamada ao LLM | Avaliação real (88 respostas do chat): mediana 1,9 s e máxima 4,2 s. O p95 não foi calculado, mas a máxima já fica abaixo da meta |
| Duração do Workflow | 240 s e 20 chamadas por execução | Log `execucao_workflow`, por etapa e no total | Conferido pelo código antes de cada chamada; uma chamada em curso não é interrompida |
| Auditoria | Toda execução que chega a processar é registrada, sem conteúdo (RF12) | `audit.execucao_agente`: status, passos, custo, erro e horários | Ligada no Workflow. Se a gravação falhar, fica um aviso no log. O `custo_usd` soma a classificação e a minuta [D1]; OCR e transcrição também têm linha própria em `audit.chamada_llm` (exemplo: `docs/evidencias/exemplos/11-logs-e-auditoria.md`) |
| Minutas aprovadas sem edição | Sem meta definida | Comparação entre a versão da IA e a versão aprovada | Os dados existem (versões do dicionário); o indicador ainda não. O painel traz a taxa de aprovação |

Testes: `test_ia_avaliacao.py` (métricas), `test_ia_llm_openai.py` (custo e latência), `test_ia_workflow_processar.py::test_limite_de_chamadas` e `test_processamento_workflow.py::test_auditoria_da_execucao_so_com_metadados`.

## E: ambiente

### Tipo de ambiente

| Propriedade | Workflow | Chat | Por quê |
|---|---|---|---|
| Observável | Parcialmente | Parcialmente | O anexo pode estar ilegível e o acervo não cobre tudo. O agente não vê o que falta, então recusa ou gera pendência |
| Determinístico | Não | Não | O texto do LLM varia. O fluxo e as validações em volta dele são determinísticos |
| Episódico ou sequencial | Sequencial | Sequencial | No Workflow, cada etapa usa a anterior. No chat, a memória influencia a próxima resposta |
| Estático ou dinâmico | Dinâmico | Dinâmico | A situação da solicitação pode mudar por fora do agente. O acervo também, mas a mudança só chega ao chat quando a API reinicia [D8] |
| Discreto ou contínuo | Discreto | Discreto | Mensagens, etapas e situações são finitas e enumeradas |
| Agentes | Um agente, com humanos | Um agente, com humanos | Os dois agentes não conversam entre si. O solicitante e o revisor participam do processo |
| Confiável | Não | Não | Mensagens, anexos e documentos podem trazer injeção de prompt (CONTRIBUTING.md, regra 6) |

### O que o ambiente contém

| Elemento | Workflow | Chat | Onde está |
|---|---|---|---|
| Acervo autorizado (trechos, URL, data de acesso, vigência) | previsto [D1] | sim | `data/acervo/gemini/`, [rag.md](rag.md) |
| Catálogo SEP01–SEP10 e GERAL | só o código do serviço | sim | `config/dominio/servicos.json` |
| Campos esperados por serviço e palavras-chave | sim | não | `ia/solicitacao/regras.py` (parâmetro interno da simulação) |
| Solicitação, anexos e complementações | sim, só a da execução | não | `app.*`, pela `PortaSolicitacao` |
| Histórico da conversa | não | sim, só a do usuário | `app.mensagem`, entregue pela API |
| Pessoas | solicitante e revisor | solicitante | mesa de revisão e telas |
| Serviços externos | OpenAI (texto, visão e áudio) | OpenAI (texto e embeddings) | [cliente-llm.md](cliente-llm.md) |

## A: atuadores

### Workflow `ProcessarSolicitacao`

| Ação | Ferramenta | O que muda | Teste |
|---|---|---|---|
| Extrair anexos e transcrever áudio | T4, T5 | `situacao_extracao` do anexo e checkpoint cifrado | `test_ia_extracao.py`, `test_audio_e_transcrito` |
| Classificar, extrair campos, conferir requisitos e montar o dicionário | T6, T7, T8 (dentro de `gerar_dicionario`) | Propõe serviço, pendências, alertas e `resultado_proposto` | `test_ia_solicitacao_dicionario.py` |
| Redigir a minuta individual [D1] | T9 (dentro de `gerar_dicionario`) | Texto com `[n]` conferido. Citação inexistente → modelo de texto fixo | `test_minuta_do_llm_com_fonte_inventada_e_descartada` |
| Gravar a versão da IA e **pedir** o envio à revisão | T12 (`salvar_dicionario` e `transicionar`) | O domínio valida e pode recusar | `test_dominio_recusa_transicao_vira_erro` |
| Registrar a execução | `registrar_execucao` | Uma linha em `audit.execucao_agente` | `test_auditoria_da_execucao_so_com_metadados` |

### Agent do chat

| Ação | Como | Teste |
|---|---|---|
| Responder com citações | Busca no acervo (T1) e redação; o código confere cada `[n]` | `test_resposta_com_citacao_valida` |
| Dizer "não encontrei" e oferecer uma solicitação | O código recusa sem evidência ou sem citação válida (RN06). O modelo também pode sinalizar `NAO_ENCONTREI`, e o código aplica o texto fixo: foi o caso das 12 recusas da rodada de 14/12 | `test_resposta_sem_citacao_valida_vira_nao_encontrei`, `test_sem_evidencia_nao_chama_o_modelo_de_chat` |
| Sugerir o serviço da solicitação | T2 `consultar_servico`, sem LLM | `test_sem_evidencia_nao_sugere_servico_que_nao_aceita_solicitacao` |
| Bloquear injeção, dado de terceiro e tema fora do escopo | Guardrail G1, antes de qualquer chamada ao LLM | `test_servico_bloqueia_sem_chamar_o_llm` |
| Identificar-se como assistente de IA | Texto fixo (RN13) | `test_identifica_se_como_assistente_virtual_sem_chamar_llm` |
| Avisar que não abre anexos [D6] | Texto fixo, com o nome mascarado | `test_um_anexo_cita_o_nome_nao_diz_que_leu_e_oferta_solicitacao`, `test_nome_com_cpf_nao_vaza` |
| Propor título e resumo da conversa | LLM; quem grava é a API | `test_titulo_limpo_curto_e_mascarado`, `test_gera_resumo_mascarado_na_11a_mensagem` |
| Informar o andamento dos próprios protocolos | T3 `consultar_andamento` [D2] | `test_protocolo_de_outro_usuario_e_igual_a_inexistente` |

A minuta do relatório gerencial (T10 e T11) não é atuador destes agentes: é um serviço à parte, pedido pelo gestor ([relatorio.md](relatorio.md)).

### O que fica só no domínio

Nenhum dos dois agentes tem ferramenta para estas ações. Elas ficam em `src/seplag_ia/dominio/`, com permissão conferida pelo código (CONTRIBUTING.md, regra 5).

| Ação | Quem faz | Onde | Teste |
|---|---|---|---|
| Aprovar, reprovar ou pedir correção | Pessoa com `minuta:aprovar` | `maquina_estados.py`, `estados.py` | `test_sistema_nunca_aprova_reprova_nem_pede_correcao` |
| Impedir que o último editor aprove (RN10) | Domínio | `maquina_estados.py` | `test_segregacao_ultimo_editor_nao_aprova` |
| Publicar a resposta ao solicitante | Domínio, depois da aprovação humana | `maquina_estados.py` | `test_aprovar_publica_e_vai_para_respondida_numa_transacao` |
| Validar e gravar toda mudança de situação | Domínio. O Workflow só pode pedir as transições dele | `processamento.py` | `test_porta_recusa_transicao_que_nao_e_do_workflow` |
| Definir papéis e permissões | Domínio | `permissoes.py` | `test_dominio_permissoes.py` |
| Limitar a leitura aos dados do próprio usuário | API e domínio, pelo usuário do token | `conversas.py`, `solicitacoes.py` | `test_isolamento_entre_usuarios_em_todas_as_rotas`, `test_detalhe_so_do_dono_404_para_os_outros` |

## S: sensores

### Workflow `ProcessarSolicitacao`

| Entrada | De onde vem | Cuidado | Teste |
|---|---|---|---|
| Descrição e campos do formulário | `PortaSolicitacao.carregar` | A descrição vai ao LLM mascarada e delimitada como não confiável. Dos campos, só os nomes podem ir, nunca os valores | `test_classifica_por_llm_com_texto_delimitado_e_mascarado` |
| Anexos: PDF, imagem, DOCX, XLSX, CSV, JSON, texto e áudio | `conteudo_anexo`, só os da própria solicitação | Imagem e áudio vão à OpenAI **sem mascarar** (risco aceito, só dados fictícios: D16 de [ferramentas.md](ferramentas.md)); o texto extraído é mascarado antes do LLM seguinte. Falha vira pendência `DOC_ILEGIVEL` | `test_anexo_de_outra_solicitacao_nunca_e_lido`, `test_anexo_ilegivel_ou_de_outra_solicitacao_nao_derruba` |
| Respostas aos pedidos de complementação | `DadosSolicitacao.complementacoes` | O texto mais recente vence a descrição e as complementações anteriores. Campo do formulário e anexo estruturado (JSON, CSV, XLSX) têm prioridade sobre ele | `test_complementacao_mais_nova_vence_a_antiga_e_a_descricao` |
| Fontes do acervo | `buscar_fontes` (T1) [D1] | Sem fonte vigente e sem pendência → `encaminhar_humano` | `test_sem_fonte_vigente_encaminha_humano_sem_publicar_motivo` |
| Situação da solicitação e motivo do disparo | Domínio e API | Fora do processamento, a execução é ignorada | `test_fora_do_processamento_e_ignorada` |
| Trava e checkpoint | `PortaCheckpoint` | Uma execução por vez; a retomada não refaz etapas, mas ainda não tem gatilho [D7] | `test_outra_execucao_com_a_trava_nao_faz_nada`, `test_retomada_pelo_checkpoint_nao_refaz_etapas` |
| Erros, relógio e número de chamadas | Ferramentas e o próprio Workflow | Nova tentativa só em falha transitória | `test_falha_transitoria_tem_nova_tentativa_com_backoff` |

### Agent do chat

| Entrada | De onde vem | Cuidado | Teste |
|---|---|---|---|
| Texto da mensagem | API (até 4.000 caracteres) | Passa pelo G1 e é mascarado antes do LLM | `test_ia_guardrails.py`, `test_pergunta_com_cpf_e_mascarada_antes_do_embedding` |
| Tags de serviço (até 3) | API | Filtram a busca. Não há seletor na tela (#156); o serviço do cartão de origem vai como tag | `test_tags_filtram_a_busca` |
| Últimas 6 mensagens e resumo | API, da conversa do usuário | Mascarados; contexto, nunca fonte. Trocas bloqueadas ficam de fora | `test_memoria_vai_no_prompt_mascarada_e_sem_ser_fonte`, `test_troca_bloqueada_nao_volta_ao_llm_nem_no_rag_nem_no_resumo` |
| Trechos do acervo, com score e vigência | Busca híbrida (T1) | Só autorizados [D8] e não revogados; abaixo do limiar não há resposta | `test_filtros_autorizacao_vigencia_e_servico`, `test_sem_evidencia_devolve_vazio` |
| Nome e tipo dos anexos [D6] | API | O conteúdo nunca chega ao chat, e o nome nunca vai ao LLM | `test_nome_com_injecao_nao_e_obedecido_nem_vai_ao_llm` |

## Diferenças entre o desenho e o código

O resumo de `docs/02` §9 bate com este quadro nas quatro linhas. O diagrama da mesma seção mostra o desenho completo; na `develop` de 15/12/2026, estas partes ainda não estão ligadas ou diferem dele:

| # | Desenho | Hoje | Efeito |
|---|---|---|---|
| D1 | O Workflow busca fontes no acervo (T1) | A API o monta sem `buscar_fontes` (padrão `sem_fontes`) | O dicionário sai sem fontes e a minuta é o modelo de texto fixo, sem LLM. Sem pendências, o resultado é `encaminhar_humano` |
| D2 | O chat consulta o andamento (T3) | A ferramenta existe e tem testes, mas o `ServicoChat` não a chama | O andamento é visto em "Minhas solicitações" |
| D3 | O chat é um `agno.Agent` que escolhe ferramentas (até 8 chamadas, 30 s) | `MotorRag`: uma busca e uma redação por pergunta, em ordem fixa | O modelo não escolhe ferramentas. Motivo no [ADR-003](../adr/ADR-003-agente-agno.md), resultado do spike |
| D4 | Toda chamada ao LLM vai para `audit.chamada_llm`, e toda chamada de ferramenta, para `audit.chamada_ferramenta` | Resolvida: chamadas ao LLM no banco desde a #218; ferramentas acionadas do chat e do Workflow em `audit.chamada_ferramenta` desde a #280, só com metadados. Sem banco, as duas vão para o log JSON | — |
| D5 | Guardrail de entrada também no Workflow, moderação e filtro de PII na saída do chat | O G1 roda só no chat, por regras. No Workflow, o conteúdo é delimitado e a minuta é mascarada | Limites em [guardrails.md](guardrails.md) |
| D6 | A API passa ao chat o nome e o tipo dos anexos, e a resposta traz o aviso de que o chat não abre arquivos | O `ServicoChat` aceita os anexos e tem testes, mas a API não os repassa | Com anexo, a resposta só liga a oferta de solicitação, sem o aviso |
| D7 | Job diário retoma execuções paradas, e a equipe pode pedir reprocessamento ou nova tentativa | O Workflow aceita esses motivos e tem testes, mas a API só dispara `criacao` e `complementacao` | Uma execução interrompida pelos limites fica em `em_processamento`, e uma com erro, em `erro_processamento`, sem retomada automática |
| D8 | A busca usa só o que a curadoria autorizou, no índice do banco | A API marca todo o acervo do Gemini como autorizado (`autorizar=True`) e monta o índice em memória na 1ª mensagem | O filtro de autorização existe e tem teste, mas hoje não exclui nada. Mudança no acervo só vale depois de reiniciar a API |

Nenhuma dessas diferenças dá ao agente poder de decisão: a aprovação e a publicação continuam humanas.
