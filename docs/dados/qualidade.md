# Qualidade de dados (DQ)

O banco já impede muita coisa com `CHECK`, `UNIQUE` e chave estrangeira. As regras abaixo procuram o que ele não impede. Tudo fica no schema `qualidade` (`V202612131000__dados_qualidade.sql`, corrigida por `V202612150100__dados_qualidade_revisao.sql` na #208: DQ13, DQ14, permissões da amostra e retenção; a DQ02 foi ajustada por `V202612150300__dados_origem_resposta.sql` na #222). As regras valem para `app`, `audit`, `bronze`, `silver` e `quarentena`. A gold já existe (#112), mas ainda não tem regras próprias: os testes dela comparam com a origem. Regras da gold ficam para depois.

## Regras

Falha de severidade **alta** pede ação no mesmo dia; **média**, na semana; **baixa**, quando houver espaço.

| Código | Nome | Dimensão | Gravidade | Avaliados | Falha quando |
|---|---|---|---|---|---|
| DQ01 | Aprovação sem revisão registrada | completude | alta | solicitações em `aprovada` ou `respondida` | solicitação aprovada ou respondida sem decisão "aprovar" na versão mais recente do dicionário (aprovação de versão antiga não vale) |
| DQ02 | Resposta com evidência sem citação | completude | alta | mensagens do assistente com `teve_evidencia`, menos as marcadas `resposta_do_sistema` (andamento de protocolo ou apresentação do assistente, #222) | mensagem avaliada sem nenhuma citação |
| DQ03 | Mesmo arquivo em documentos diferentes | unicidade | baixa | versões ativas de documentos autorizados | entre documentos autorizados, duas versões ativas de documentos distintos apontam para o mesmo arquivo (a mesma lei pode constar em vários lotes: aceite o caso) |
| DQ04 | Fatos repetidos | unicidade | baixa | fatos verificados | fatos verificados: o mesmo documento tem a mesma afirmação duas vezes (conta a segunda em diante) |
| DQ05 | Documento vigente com vigência encerrada | validade | alta | documentos autorizados com situação `vigente` | o fim da vigência é anterior a hoje (fim hoje ou depois, ou em branco, está certo) |
| DQ06 | Fato do acervo não verificado | validade | média | fatos com data de verificação | o pipeline conferiu o fato (há data de verificação) e `verificado` é falso |
| DQ07 | Datas do documento impossíveis | validade | média | documentos autorizados | documento autorizado com publicação depois do acesso, acesso no futuro ou fim da vigência antes do início |
| DQ08 | Histórico diferente da situação atual | consistência | alta | todas as solicitações | último `historico_situacao` diferente de `solicitacao.situacao`, ou sem histórico |
| DQ09 | Autorizado com versão diferente da ativa | consistência | alta | documentos autorizados | documento autorizado cuja versão autorizada não é a versão ativa |
| DQ10 | Cadeia de auditoria íntegra | consistência | alta | todos os eventos de auditoria | eventos a partir do primeiro adulterado (`audit.verificar_cadeia()`; JSON canônico ilegível também conta); não detecta remoção dos últimos eventos |
| DQ11 | Minuta parada além do SLA | atualidade | média | solicitações em `aguardando_revisao` | aguardando revisão com `prazo_sla` anterior a hoje (America/Cuiaba) ou em branco |
| DQ12 | Documento com data de acesso antiga | atualidade | baixa | documentos autorizados | documento autorizado com `data_acesso` (vem do JSON do lote) mais antiga que `dias_acesso_documento` |
| DQ13 | Solicitação presa em processamento | atualidade | média | solicitações em `em_processamento` | a trava (`app.solicitacao.processando_ate`) venceu há mais que `minutos_execucao_presa` (30 min), ou não há trava e a solicitação está parada em `em_processamento` há mais que `horas_espera_processamento` (26 h) |
| DQ14 | Item da quarentena sem tratamento | atualidade | baixa | itens da quarentena não resolvidos | mais antigo que `dias_quarentena` |

**Avaliados** é o denominador de cada regra: o que ela examina. Se for zero, a situação é `sem_registros`.

A descrição completa e o primeiro passo de correção de cada regra estão em `qualidade.regra` (`descricao`, `como_corrigir`).

## Como medir

```sql
SELECT qualidade.avaliar();                       -- mede tudo e devolve o id da execução
SELECT * FROM qualidade.vw_t5;                    -- tabela T5 da última execução
-- Como dono do banco (Squad Dados), nunca como seplag_app:
SELECT regra_codigo, amostra FROM qualidade.resultado WHERE execucao_id = '<id>' AND falhas > 0;
```

- A rotina diária **deverá** chamar `qualidade.avaliar()` com o papel `seplag_app`, mas isso depende do Núcleo: hoje nada a chama. A função é `SECURITY DEFINER` e só `seplag_app` pode executá-la. A API lê `qualidade` e não grava.
- **Percentual:** `conformidade = (avaliados - falhas) / avaliados`, de 0 a 100, com 2 casas, truncado: 100 só quando não há falhas.
- **Sem registros:** se não há nada a avaliar, a situação é `sem_registros` e o percentual é **nulo**, nunca 100%. A T5 deve mostrar "sem dados".
- **Erro:** se uma regra falha ao ser medida, o resultado é `erro` (com o código SQLSTATE), avaliados, falhas e percentual nulos, e a execução termina como `concluida_com_erros`. As outras regras são medidas normalmente. A T5 deve mostrar "erro de medição", nunca 100%.
- **Amostra:** até 10 identificadores técnicos (ids, protocolo, sequência) dos registros com falha. Nunca texto de mensagens ou descrições (são cifrados) nem dado pessoal. Protocolo é pseudônimo, e não anonimato: liga a uma solicitação de uma pessoa. Por isso `seplag_app` **não lê** a coluna `amostra` (a permissão é por coluna) e a amostra tem prazo de retenção. Só o dono do banco (Squad Dados) a lê, ao investigar.
- **Quem executou:** `qualidade.execucao.executado_por` guarda o papel efetivo (por exemplo, `seplag_app`), e não o usuário de login.
- **Parâmetros:** `qualidade.parametro` é o único lugar dos prazos e limites. Todos estão marcados como `simulacao` (sem fonte oficial). Só o dono do banco os altera, por migração.
- **Datas de negócio** (hoje, SLA, vigência) usam America/Cuiaba, e não o fuso da sessão. A exceção são DQ13 e DQ14, que medem por instante (`now()`); as demais regras usam a data de hoje em America/Cuiaba.
- **Retenção:** o parâmetro `dias_retencao_qualidade` é 90. No fim, `qualidade.avaliar()` apaga as execuções (e seus resultados) mais antigas que isso, e nunca a última concluída.

## Quando uma regra falha

1. Abra a amostra do resultado (como dono do banco: `seplag_app` não a lê) e consulte os registros pelo identificador.
2. Siga `como_corrigir` da regra. Se a causa é código de outro squad, abra uma issue `tipo:handoff` com a regra, o resultado e a amostra, sem copiar dado pessoal.
3. Corrija a origem e rode `qualidade.avaliar()` de novo. Não edite resultados antigos.
4. Falha de severidade alta em DQ01, DQ08 ou DQ10 pode indicar adulteração: avise o Núcleo (Segurança).

## Limitações

- **Itens que saíram do lote:** o pipeline não remove do silver o que deixou de constar no lote de pesquisa. Por isso DQ03, DQ05, DQ07 e DQ12 só medem documentos autorizados, DQ04 só fatos verificados e DQ06 só fatos já conferidos. Efeito: um fato **nunca conferido** (sem data de verificação) fica fora da DQ06.
- **DQ13:** desde o #148/#179, `audit.execucao_agente` só recebia a linha no fim da execução, e por isso nunca mostrava `em_andamento`. Desde o #218 a linha abre no início, mas a regra continua olhando a solicitação em `em_processamento` e a trava dela. `processando_ate` é o **fim** da trava (início + tempo máximo da execução + margem); o workflow a zera ao terminar. Trava vencida há mais de 30 min quer dizer que a execução morreu sem liberar. Sem trava, a solicitação espera a rotina diária (06:00), então até 24 h é normal; a regra dá 2 h de folga e conta a partir da última entrada em `em_processamento` (ou da criação, se não houver histórico, o que a DQ08 já acusa). **Dados fictícios:** avalie com `--data-referencia` igual ao dia corrente. Um lote congelado num dia anterior aparece como "preso" na DQ13 (e mexe na DQ11), porque o relógio real andou e o lote não.
- **DQ14:** um item da quarentena que é reaberto conta desde a primeira ocorrência (`criado_em` não é renovado). Não altera o pipeline.
- **DQ08:** exige que o domínio grave o histórico inicial (de nulo para `recebida`) ao criar a solicitação, como descrito em `modelo-operacional.md`.
- **Tempo limite:** se `statement_timeout` cancelar a chamada, a execução inteira é desfeita (uma só transação) e nenhum resultado fica gravado.

- **Retenção:** resultados com mais de 90 dias (`dias_retencao_qualidade`) são apagados por `qualidade.avaliar()`. Como nada chama a função ainda, a limpeza só acontece quando a rotina diária existir (Núcleo, #10).
- Os testes estão em `tests/integration/test_qualidade.py`, `test_qualidade_revisao.py` (correções da #208) e `test_qualidade_limites.py` (limites de DQ05, DQ07, DQ10, DQ11 e DQ12).
- Sem o parâmetro `dias_retencao_qualidade`, `avaliar()` inteira falha (a retenção roda fora do tratamento de erro por regra). É de propósito: o parâmetro vem da migração e só o dono mexe.
- Resultado medido sobre o lote fictício, com falhas plantadas para conferir a detecção: [evidências da #51](../evidencias/F4/51-documentacao-dados.md#qualidade-dos-dados).
- Se o RLS (#37) for ativado, as funções precisam continuar enxergando todas as linhas (o dono não pode estar sujeito às políticas).
