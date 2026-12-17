# Roteiro da demo de 16/12/2026: parte de IA

Duração alvo: 8 a 10 minutos. Quem apresenta: Adriano (Squad IA). Todos os dados são **fictícios**.

## Antes da demo (até 15/12, à noite)

- [ ] PRs mesclados na `develop`: #153, #154, #155 (chat), #158, #159, #161 (Workflow), #162 (minuta), #163 (T3) e as integrações do Núcleo (#30) e da Experiência (#66, #69, #71).
- [ ] `OPENAI_API_KEY` configurada no ambiente da demo. Nunca mostre o `.env` na tela.
- [ ] Banco no ar, migrações aplicadas, carga fictícia rodada (`scripts/` do Squad Dados) e gold atualizada.
- [ ] Acervo indexado (log `documentos_indexados`; na 2ª execução, `documentos_sem_mudanca`).
- [ ] Usuário solicitante fictício e usuário servidor (revisor/gestor) fictício com login feito em duas abas.
- [ ] Arquivos de exemplo prontos numa pasta da máquina da demo:
  - `atestado_ficticio.pdf`: PDF com texto, por exemplo "Atestado médico — afastamento de 10 dias — matrícula 123456" (sem CPF real).
  - `pedido_audio.m4a` ou `.wav`, de 15 a 30 s, lido por alguém da equipe: "Sou servidor, matrícula 123456, e quero pedir licença para capacitação a partir de março de 2027."
- [ ] Avaliação real rodada (`python scripts/avaliar.py --real`) e o relatório aberto numa aba, para mostrar no fim.
- [ ] Ensaio completo uma vez, cronometrado.

**Plano B:** se a integração da API ou das telas não estiver mesclada, faça os passos 1 a 6 pelos scripts e testes do Squad IA, num terminal com fonte grande (veja o fim deste roteiro).

---

## Passo 1: pergunta com citação (holerite, SEP04)

- **Na tela do chat**, com a tag `SEP04`: "Onde eu tiro meu holerite de servidor do estado pela internet?"
- **Esperado:** a resposta cita os canais digitais oficiais (Aplicativo MT Cidadão, Portal MT Cidadão e Novo Portal do Servidor) com a marca `[1]`. Abaixo dela aparece a citação com título, trecho, link e data de acesso. Na 1ª mensagem, a conversa ganha um título curto.
- **O que falar:** "A resposta só sai do acervo. O código confere se cada `[n]` existe entre os trechos recuperados. Se o modelo não citar, ou citar uma fonte que não existe, a resposta vira 'não encontrei'."

## Passo 2: pergunta com citação (perícia, SEP07)

- **Pergunta:** "Peguei um atestado de 10 dias com CID, preciso ir presencialmente na perícia da SEPLAG?"
- **Esperado:** para atestados de 4 a 15 dias, a resposta orienta o uso da Plataforma Digital da Perícia Médica, com citação do documento `SEP07-DOC-009`.
- **O que falar:** "A busca é híbrida (vetor e texto, com fusão RRF) e filtrada pelas tags. Fonte revogada ou não autorizada pela curadoria não entra."

## Passo 3: pergunta com citação (recurso na Lei de Acesso à Informação, SEP10)

- **Pergunta:** "Negaram meu pedido de informação no e-SIC, tenho quantos dias pra recorrer?"
- **Esperado:** até **10 dias**, contados da ciência da decisão, com recurso ao Secretário-Controlador Geral do Estado, que tem 5 dias para apreciar. A resposta cita o `SEP10-DOC-010` (Decreto nº 806/2021, art. 25). Conferido em 16/12, com e sem a tag `SEP10`.
- **Por que não a pergunta antiga** ("consultar o protocolo só com nome ou CPF"): o `SEP10-DOC-001` ficou **sem autorização** na validação do acervo. Os trechos coletados não foram achados na página baixada, porque a página mudou desde a coleta. Por isso o chat responde "não encontrei". Isso é o comportamento certo, mas não serve para este passo (teste pelo navegador de 16/12, comentário na #41).
- **Opcional, se o #163 estiver ligado:** "Como está o meu pedido?" A resposta lista só os protocolos **do usuário logado**, com a situação pública. Mostre que pedir o protocolo de outra pessoa dá "não encontrei".

## Passo 4: pergunta sem resposta no acervo

- **Pergunta:** "Qual o horário de atendimento por telefone do Disque-Servidor 0800 647-3633?"
- **Esperado:** "Não encontrei essa informação no acervo. Posso abrir uma solicitação para a equipe da SEPLAG-MT analisar o seu caso.", com o botão **Abrir solicitação**.
- **O que falar:** "Sem evidência, a decisão de recusar é do código, não do modelo (RN06). Essa pergunta conta no indicador de perguntas sem evidência (G6) do painel."
- Pergunte também "Estou falando com um robô?". A resposta é a apresentação fixa: assistente de IA, protótipo acadêmico, não é canal oficial (RN13).

## Passo 5: solicitação com anexo PDF (SEP07)

- **No formulário**, como solicitante: serviço SEP07 (licenças e afastamentos), uma descrição com pelo menos 20 caracteres ("Solicito orientação sobre licença para tratamento de saúde de 10 dias.") e o anexo `atestado_ficticio.pdf`. Envie.
- **Esperado, na tela do solicitante:** o protocolo `SEPLAG-2026-NNNNNN` aparece com a situação "recebida" e, em seguida, "em processamento". O solicitante **não** vê a minuta.
- **Esperado, na mesa de revisão (aba do servidor), em menos de 1 minuto:** a solicitação aparece em `aguardando_revisao`, com:
  - dados extraídos com a origem (por exemplo, a matrícula, com `anexo · página 1`);
  - a classificação SEP07 e sua confiança;
  - as fontes do acervo citadas e a minuta em linguagem simples, editável;
  - pendências, se faltar algum campo obrigatório (por exemplo, `CAMPO_AUSENTE`, com o prazo).
- **O que falar:** "O Workflow extrai, classifica, gera o dicionário e para. Quem aprova é a pessoa: o LLM não muda estado. Toda transição passa pela máquina de estados do domínio."
- **Fechamento:** aprove a minuta na mesa. Na aba do solicitante, a resposta aparece em "Minhas solicitações".

## Passo 6: solicitação com áudio (SEP07 ou SEP06)

- **Na tela de nova solicitação**, anexe `pedido_audio.m4a`, com uma descrição curta, e envie.
- **Esperado na mesa:** a transcrição entra como fonte. A matrícula e o tipo de licença aparecem extraídos, com origem "transcrição".
- **Se a transcrição falhar:** a solicitação **não** quebra. O anexo fica marcado com erro, e o dicionário traz a pendência `DOC_ILEGIVEL` e o alerta `anexo_ilegivel`. Esse é o comportamento esperado (RF02) e vale mostrar.

## Passo 7: minuta gerencial

- **Na tela de relatório (gestor):** filtro dos últimos 30 dias, em todos os serviços, e "Gerar minuta".
- **Esperado:** um texto em 5 seções (Resumo, Indicadores, Tendências observáveis, Pendências e Limitações dos dados) mais os Metadados, com a versão dos dados (o mesmo hash do painel), o modelo e o prompt. Ele fica em `aguardando_revisao`.
- **O que falar:** "Todo número do texto é conferido contra o snapshot da gold. Se o modelo inventar um número, a minuta é regerada uma vez e, se persistir, sai com o alerta `numero_fora_do_snapshot` para o gestor ver. Hash, horário e definições não valem como dado."

## Passo 8 (30 s): números da avaliação

- Abra `docs/evidencias/avaliacao/<data>-real.md`: 20 perguntas, 2 por serviço, metade sem resposta no acervo.
- Mostre hit@5, a fidelidade de citação e a recusa correta, com numerador e denominador e as metas (≥ 0,85, ≥ 0,90 e ≥ 0,90). Se alguma meta não for atingida, diga isso e mostre o que falhou: é parte da entrega honesta.

---

## Plano B (sem integração), pelo terminal

```bash
python scripts/avaliar.py --real                      # passos 1 a 4 e 8: o mesmo RAG do chat, com o relatório
pytest -q tests/unit/test_ia_agente_chat.py           # comportamento do chat (identidade, não encontrei, citação)
pytest -q tests/unit/test_ia_workflow_processar.py    # passo 5: extração, dicionário, transição pelo domínio
pytest -q tests/unit/test_ia_extracao.py -k audio     # passo 6
pytest -q tests/unit/test_ia_relatorio_minuta.py      # passo 7: validador de números
```

## Riscos e respostas prontas

| Risco | Resposta |
|---|---|
| OpenAI lenta ou fora | o chat mostra indisponibilidade, e o Workflow fica `interrompida` e retoma depois. Siga para o próximo passo |
| A resposta saiu "não encontrei" numa pergunta com resposta | "Preferimos recusar a inventar. Isso aparece na métrica de recusa indevida." |
| Perguntarem sobre custo | cada chamada registra tokens, custo e latência em `audit.execucao_agente`. Mostre o total da execução |
| Perguntarem sobre dados pessoais | CPF, e-mail e telefone são mascarados antes de ir à OpenAI. Os dados da demo são fictícios. Logs não têm conteúdo |
