# Qualidade de dados (DQ)

O banco já impede muita coisa com `CHECK`, `UNIQUE` e chave estrangeira. As regras abaixo procuram o que ele não impede. Tudo fica no schema `qualidade` (`V202612131000__dados_qualidade.sql`). As regras valem para `app`, `audit`, `silver` e `quarentena`. A gold não tem regras próprias: os testes dela comparam com a origem.

## Regras

Falha de severidade **alta** pede ação no mesmo dia; **média**, na semana; **baixa**, quando houver espaço.

| Código | Nome | Dimensão | Gravidade | Falha quando |
|---|---|---|---|---|
| DQ01 | Aprovação sem revisão registrada | completude | alta | solicitação aprovada ou respondida sem decisão "aprovar" na versão mais recente do dicionário (aprovação de versão antiga não vale) |
| DQ02 | Resposta com evidência sem citação | completude | alta | mensagem do assistente com `teve_evidencia` e nenhuma citação |
| DQ03 | Mesmo arquivo em documentos diferentes | unicidade | baixa | entre documentos autorizados, duas versões ativas de documentos distintos apontam para o mesmo arquivo (a mesma lei pode constar em vários lotes: aceite o caso) |
| DQ04 | Fatos repetidos | unicidade | baixa | fatos verificados: o mesmo documento tem a mesma afirmação duas vezes (conta a segunda em diante) |
| DQ05 | Documento vigente com vigência encerrada | validade | alta | documento autorizado, situação `vigente` e `vigencia_fim` já passou |
| DQ06 | Fato do acervo não verificado | validade | média | o pipeline conferiu o fato (há data de verificação) e `verificado` é falso |
| DQ07 | Datas do documento impossíveis | validade | média | documento autorizado com publicação depois do acesso, acesso no futuro ou fim da vigência antes do início |
| DQ08 | Histórico diferente da situação atual | consistência | alta | último `historico_situacao` diferente de `solicitacao.situacao`, ou sem histórico |
| DQ09 | Autorizado com versão diferente da ativa | consistência | alta | documento autorizado cuja versão autorizada não é a versão ativa |
| DQ10 | Cadeia de auditoria íntegra | consistência | alta | eventos a partir do primeiro adulterado (`audit.verificar_cadeia()`; JSON canônico ilegível também conta); não detecta remoção dos últimos eventos |
| DQ11 | Minuta parada além do SLA | atualidade | média | aguardando revisão com `prazo_sla` anterior a hoje (America/Cuiaba) ou em branco |
| DQ12 | Documento com data de acesso antiga | atualidade | baixa | documento autorizado com `data_acesso` (vem do JSON do lote) mais antiga que `dias_acesso_documento` |
| DQ13 | Execução do agente presa | atualidade | média | em andamento há mais minutos que `minutos_execucao_presa` |
| DQ14 | Item da quarentena sem tratamento | atualidade | baixa | não resolvido e mais antigo que `dias_quarentena` |

A descrição completa e o primeiro passo de correção de cada regra estão em `qualidade.regra` (`descricao`, `como_corrigir`).

## Como medir

```sql
SELECT qualidade.avaliar();                       -- mede tudo e devolve o id da execução
SELECT * FROM qualidade.vw_t5;                    -- tabela T5 da última execução
SELECT regra_codigo, amostra FROM qualidade.resultado WHERE execucao_id = '<id>' AND falhas > 0;
```

- A rotina diária **deverá** chamar `qualidade.avaliar()` com o papel `seplag_app`, mas isso depende do Núcleo: hoje nada a chama. A função é `SECURITY DEFINER` e só `seplag_app` pode executá-la. A API lê `qualidade` e não grava.
- **Percentual:** `conformidade = (avaliados - falhas) / avaliados`, de 0 a 100, com 2 casas, truncado: 100 só quando não há falhas.
- **Sem registros:** se não há nada a avaliar, a situação é `sem_registros` e o percentual é **nulo**, nunca 100%. A T5 deve mostrar "sem dados".
- **Erro:** se uma regra falha ao ser medida, o resultado é `erro` (com o código SQLSTATE), avaliados, falhas e percentual nulos, e a execução termina como `concluida_com_erros`. As outras regras são medidas normalmente. A T5 deve mostrar "erro de medição", nunca 100%.
- **Amostra:** até 10 identificadores técnicos (ids, protocolo, sequência) dos registros com falha. Nunca texto de mensagens ou descrições (são cifrados) nem dado pessoal.
- **Parâmetros:** `qualidade.parametro` é o único lugar dos prazos e limites. Todos estão marcados como `simulacao` (sem fonte oficial). Só o dono do banco os altera, por migração.
- **Datas de negócio** (hoje, SLA, vigência) usam America/Cuiaba, e não o fuso da sessão.

## Quando uma regra falha

1. Abra a amostra do resultado e consulte os registros pelo identificador.
2. Siga `como_corrigir` da regra. Se a causa é código de outro squad, abra uma issue `tipo:handoff` com a regra, o resultado e a amostra, sem copiar dado pessoal.
3. Corrija a origem e rode `qualidade.avaliar()` de novo. Não edite resultados antigos.
4. Falha de severidade alta em DQ01, DQ08 ou DQ10 pode indicar adulteração: avise o Núcleo (Segurança).

## Limitações

- **Itens que saíram do lote:** o pipeline não remove do silver o que deixou de constar no lote de pesquisa. Por isso DQ03, DQ05, DQ07 e DQ12 só medem documentos autorizados, DQ04 só fatos verificados e DQ06 só fatos já conferidos. Efeito: um fato **nunca conferido** (sem data de verificação) fica fora da DQ06.
- **DQ14:** um item da quarentena que é reaberto conta desde a primeira ocorrência (`criado_em` não é renovado). Não altera o pipeline.
- **DQ08:** exige que o domínio grave o histórico inicial (de nulo para `recebida`) ao criar a solicitação, como descrito em `modelo-operacional.md`.
- **Tempo limite:** se `statement_timeout` cancelar a chamada, a execução inteira é desfeita (uma só transação) e nenhum resultado fica gravado.

- Os resultados ainda não têm rotina de retenção.
- Os testes estão em `tests/integration/test_qualidade.py`.
- Resultado medido sobre o lote fictício, com falhas plantadas para conferir a detecção: [evidências da #51](../evidencias/F4/51-documentacao-dados.md#qualidade-dos-dados).
- Se o RLS (#37) for ativado, as funções precisam continuar enxergando todas as linhas (o dono não pode estar sujeito às políticas).
