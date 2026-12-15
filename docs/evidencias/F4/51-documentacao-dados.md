# Evidências da issue #51: documentação final de dados

Branch: `docs/dados/51-documentacao-final` · Windows 11, Python 3.13.1, PostgreSQL 16 no Docker.

Esta página reúne medições de dias diferentes:

| Parte | Medida em |
|---|---|
| Conferência dos indicadores e qualidade do lote fictício | 14/12/2026, depois da #208 (`aaa69e7`) |
| Acervo real: downloads, trechos, cobertura e regras, menos a DQ14 | 13/12/2026 |
| DQ14 do acervo real | 14/12/2026, em outra ingestão |
| Testes | 15/12/2026 |

Pessoas, conversas e solicitações são fictícias. Os documentos do acervo são públicos e reais. Cada medição usou um banco criado só para ela e apagado depois.

## Matriz critério → evidência

| Critério | Evidência | Resultado |
|---|---|---|
| `docs/dados/acervo.md` com instruções de indexação | [Como indexar o acervo](../../dados/acervo.md#como-indexar-o-acervo) | Passos 1 a 6 documentados. Passo 7 **parcial**: o SQL de gravação e busca na `rag.chunk` está documentado e testado (#152), mas o indexador (#52) ainda não grava nela |
| Exemplos de KPIs | [`exemplos-kpis.md`](../../dados/exemplos-kpis.md) e a conferência abaixo | Feito |
| Evidências de qualidade | Lote fictício, com e sem falhas plantadas, e acervo real, abaixo | Feito para 13 das 14 regras, 5 delas numa simulação de autorização. A DQ10 tem só os testes automáticos |

## Como repetir

Use um banco novo e local. `DATABASE_URL` aponta para ele (a carga só aceita os hosts `localhost` e `db`), e `AMBIENTE` é `desenvolvimento` ou `teste`. **A data de referência deve ser a de hoje em America/Cuiaba** (aqui, 2026-12-14). Com uma data anterior, o relógio real já andou e a DQ13 pode acusar como presas as solicitações em processamento (veja a nota em [`qualidade.md`](../../dados/qualidade.md)).

```bash
python scripts/migrate.py
python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-14 --carregar
```

```sql
SELECT gold.carregar();
SELECT * FROM gold.indicadores();
SELECT qualidade.avaliar();
SELECT * FROM qualidade.vw_t5;
```

O lote gerado foi o `ed2473fd-169a-5bda-a72a-7a4b7ff5dd35`, e o mesmo comando gera sempre o mesmo lote. A carga da gold levou 0,13 a 0,18 s. Os números que mudam conforme o dia estão avisados em [`exemplos-kpis.md`](../../dados/exemplos-kpis.md), que mostra o lote anterior (`3636cf3c...`, gerado com 2026-12-12): o gerador atual, com essa mesma data, produz outro lote (`4e6a9cf6-b976-5b6f-8a2a-83708974370a`), então os números dos dois documentos não coincidem.

## Conferência dos indicadores

Medida em 14/12/2026.

Os números foram recalculados em pandas direto dos arquivos do gerador, sem passar pelo banco:

| Número | Arquivos (pandas) | Banco (gold) |
|---|---|---|
| Solicitações por serviço (SEP01, SEP06, SEP07, SEP09) | 74, 104, 131, 141 | 74, 104, 131, 141 |
| Respondidas por serviço, na mesma ordem | 64, 85, 105, 114 | 64, 85, 105, 114 |
| Mediana geral até a resposta | 87,94 h | 87,94 h |
| Mediana por serviço | 56,79 · 70,93 · 117,01 · 87,31 | 56,79 · 70,93 · 117,01 · 87,31 |
| p90 por serviço | 170,18 · 289,96 · 303,92 · 282,24 | 170,18 · 289,96 · 303,92 · 282,24 |
| Aprovações e reprovações | 368 e 47 | 368 e 47 |
| Solicitações com complementação | 133 | 133 |
| Avaliações positivas e total | 456 de 583 | 456 de 583 |
| Perguntas sem evidência | 279 | 279 |

SLA, resolução sem escalonamento e custo não entraram nesta conferência. Eles são comparados com pandas em `tests/integration/test_kpis.py`, com outros dados.

## Qualidade dos dados

Medida em 14/12/2026.

### Lote como foi gerado

| Regra | Gravidade | Avaliados | Falhas | Conformidade |
|---|---|---|---|---|
| DQ01 Aprovação sem revisão registrada | alta | 368 | 0 | 100,00% |
| DQ02 Resposta com evidência sem citação | alta | 1.642 | 0 | 100,00% |
| DQ08 Histórico diferente da situação atual | alta | 450 | 0 | 100,00% |
| DQ11 Minuta parada além do SLA | média | 29 | 11 | 62,06% |
| DQ03, DQ04, DQ05, DQ06, DQ07, DQ09, DQ10, DQ12, DQ13 e DQ14 | | 0 | 0 | sem dados |

- **As falhas da DQ11 são esperadas.** Das 29 solicitações aguardando revisão, 11 têm `prazo_sla` anterior a 14/12/2026 (os prazos vão de 04/12 a 18/12). Quem repetir em outro dia verá mais falhas nesta regra, porque outros prazos terão vencido. Elas também aparecem como vencidas na T3.
- **"Sem dados" não é 100%.** Oito dessas regras avaliam o acervo e a quarentena, que este lote não preenche; elas foram medidas com o [acervo real](#acervo-real). A DQ10 avalia `audit.evento`, que o gerador não preenche.
- **A DQ13 está "sem dados" porque o lote não tem solicitação em `em_processamento`.** Ela avalia só essas solicitações (e não mais `audit.execucao_agente`, como na medição de 13/12). Com a data de referência do dia, não há falso preso.
- **Com data de referência antiga, a DQ13 acusa falso preso.** Um lote gerado com `--data-referencia 2026-12-12` e medido em 14/12 teve 1 solicitação avaliada e 1 falha (0,00%): o relógio real andou e o lote ficou parado.

### Lote com quatro falhas plantadas

Para mostrar que as regras acusam erro, e não só que dão 100%, quatro registros foram estragados de propósito. **Use só em banco descartável.** Rode tudo na mesma sessão, com um superusuário (o `seplag` do Docker Compose é):

```sql
SET session_replication_role = replica;  -- desliga gatilhos e chaves só nesta sessão
-- DQ01: apaga a aprovação de uma solicitação respondida
DELETE FROM app.revisao WHERE decisao = 'aprovar' AND alvo_id IN
  (SELECT d.id FROM app.dicionario_resposta d JOIN app.solicitacao s ON s.id = d.solicitacao_id
   WHERE s.protocolo = 'SEPLAG-2026-000001');
-- DQ02: apaga as citações de uma resposta
DELETE FROM app.citacao WHERE mensagem_id = (SELECT min(mensagem_id::text)::uuid FROM app.citacao);
-- DQ08: muda a situação sem passar pelo histórico
UPDATE app.solicitacao SET situacao = 'recebida' WHERE protocolo = 'SEPLAG-2026-000002';
-- DQ13: deixa uma solicitação em processamento com a trava vencida há 2 horas
-- (o histórico recebe a transição, para a DQ08 não acusar esta também)
INSERT INTO app.historico_situacao (solicitacao_id, de, para, ator_papel, automatica, ocorrido_em)
  SELECT id, situacao, 'em_processamento', 'sistema', true, now() - interval '3 hours'
  FROM app.solicitacao WHERE protocolo = 'SEPLAG-2026-000018';
UPDATE app.solicitacao SET situacao = 'em_processamento',
  processando_ate = now() - interval '2 hours', processando_execucao_id = gen_random_uuid()
 WHERE protocolo = 'SEPLAG-2026-000018';  -- o CHECK exige a execução junto com a trava
RESET session_replication_role;
SELECT qualidade.avaliar();
SELECT * FROM qualidade.vw_t5;
SELECT regra_codigo, amostra FROM qualidade.resultado
 WHERE falhas > 0 AND execucao_id = (SELECT id FROM qualidade.execucao ORDER BY iniciada_em DESC LIMIT 1);
```

A solicitação 000018 estava `cancelada`, então a troca não mexe nas outras regras.

| Regra | Avaliados | Falhas | Conformidade | Amostra devolvida |
|---|---|---|---|---|
| DQ01 | 367 | 1 | 99,72% | `SEPLAG-2026-000001` |
| DQ02 | 1.642 | 1 | 99,93% | `007be5b2-0b4c-570a-8081-28170de1fdfe` |
| DQ08 | 450 | 1 | 99,77% | `SEPLAG-2026-000002` |
| DQ11 | 29 | 11 | 62,06% | 10 das 11 de antes (a amostra tem no máximo 10) |
| DQ13 | 1 | 1 | 0,00% | `SEPLAG-2026-000018` |

As quatro falhas foram encontradas, cada uma na regra certa e com o registro certo na amostra. A DQ01 avalia 367, e não 368, porque a solicitação 000002 deixou de estar respondida. A DQ13 avalia só 1 porque é a única solicitação em `em_processamento`: a conformidade de 0,00% não é um problema do lote, e sim a consequência de plantar a única.

## Acervo real

Medido em 13/12/2026, salvo onde indicado.

Os 11 lotes do Gemini (#130) foram ingeridos em 13/12/2026, em cerca de 4 minutos:

```bash
python scripts/validar_acervo.py    # acervo ok: 11 lote(s), 0 erro(s), 1 aviso(s)
python scripts/ingerir_acervo.py    # saída 1: concluida_com_pendencias
```

O resultado depende dos sites no momento do acesso.

| Documentos | Quantidade |
|---|---|
| Nos lotes | 154 |
| Com texto extraído | 114 |
| Destes, com menos de 300 caracteres (menu, formulário, capa ou "em construção") | 20 |
| **Com conteúdo aproveitável** | **94** |
| Sem texto (2 digitalizados, 4 páginas vazias) | 6 |
| Não baixados | 34 |

| Motivo de não baixar | Documentos | Sites |
|---|---|---|
| Conexão encerrada pelo site | 20 | `planalto.gov.br` (19), `app1.sefaz.mt.gov.br` (1) |
| Certificado que não pôde ser conferido | 10 | `normativa.mt.gov.br` (6), `www.sema.mt.gov.br` (3), `ns1.jucemat.mt.gov.br` (1) |
| Erro 502 do site | 4 | `diariooficial.al.mt.gov.br` |

**Trechos citados pelo Gemini.** Dos 340 fatos, 275 puderam ser conferidos e 192 foram confirmados (69,81%). Os 65 restantes são de documentos sem texto. Dos 83 não confirmados, 66 vêm das 20 páginas quase vazias. Nos documentos com conteúdo, foram confirmados 190 de 207 (91,8%), e sobram 17 para o curador ler.

**Depois da correção no pipeline (#42).** Página HTML com menos de 100 letras e números agora vai para a quarentena como `pouco_texto`. Os lotes foram ingeridos de novo no mesmo dia:

| Medida | Antes | Depois |
|---|---|---|
| Documentos com texto extraído | 114 | 96 |
| Páginas recusadas por pouco texto | 0 | 18 |
| Fatos conferidos | 275 | 213 |
| Fatos confirmados | 192 (69,81%) | 192 (90,14%) |

Nenhum fato confirmado se perdeu. Dos 20 documentos curtos, dois continuam com texto: o `SEP10-DOC-001`, que tem dois fatos confirmados, e o `GERAL-DOC-011`, um PDF só com a capa, que o curador deve recusar. Dos dois PDFs contados como digitalizados, só o `SEP10-DOC-012` é imagem: o `SEP05-DOC-004` tem uma fonte que impede a leitura do texto. **As demais tabelas desta seção (Acervo real) são da primeira ingestão, de 13/12, exceto a linha da DQ14.**

**Regras de qualidade.** No banco, nenhum documento está autorizado, porque isso cabe ao curador. (O assistente do MVP não lê essa autorização: usa os trechos dos lotes, tratados como autorizados.) Sem autorização, só três regras têm o que medir. Para ver as outras, os 114 documentos com texto foram autorizados numa transação desfeita em seguida. **É uma simulação, não uma curadoria.**

| Regra | Avaliados | Falhas | Conformidade | Como foi medida |
|---|---|---|---|---|
| DQ04 Fatos repetidos | 192 | 0 | 100,00% | Real |
| DQ06 Fato do acervo não verificado | 275 | 83 | 69,81% | Real |
| DQ14 Item da quarentena sem tratamento | 75 | 0 | 100,00% | Real, medida em 14/12 (veja a nota abaixo) |
| DQ03 Mesmo arquivo em documentos diferentes | 114 | 38 | 66,66% | Simulação |
| DQ05 Documento vigente com vigência encerrada | 72 | 0 | 100,00% | Simulação |
| DQ07 Datas do documento impossíveis | 114 | 0 | 100,00% | Simulação |
| DQ09 Autorizado com versão diferente da ativa | 114 | 0 | 100,00% | Simulação |
| DQ12 Documento com data de acesso antiga | 114 | 0 | 100,00% | Simulação |

- **DQ14 mudou de significado.** Desde a #208 ela avalia só itens da quarentena **não resolvidos** (antes, 123 itens, resolvidos ou não). Para medi-la de novo, o acervo foi ingerido do zero em 14/12/2026, num banco novo, com o pipeline já corrigido (#42): 154 documentos, 340 fatos, 222 conferidos, 201 verificados, 75 pendências abertas, saída 1 (`concluida_com_pendencias`), em 3 min 35 s. Os sites responderam de forma um pouco diferente de 13/12, e por isso esses números não coincidem com os das tabelas desta seção. Nessa ingestão a DQ04 deu 201 avaliados e 0 falhas (100,00%), e a DQ06, 222 avaliados e 21 falhas (90,54%). As demais linhas da tabela são de 13/12 e não foram refeitas. Os itens são do mesmo dia, por isso nenhum passou do prazo (`dias_quarentena`) e a DQ14 não tem falhas.
- **DQ03:** 10 arquivos se repetem em mais de um documento. Parte é a mesma lei em vários lotes, o que é aceitável; parte é a página quase vazia do portal, igual em todos.
- **Nenhuma regra acusa página quase vazia.** Ela só aparecia de forma indireta, na DQ06 e na DQ03. Desde a correção, o pipeline a recusa antes.

**Cobertura por serviço** (documentos com 300 caracteres ou mais / documentos que citam o serviço):

| GERAL | SEP01 | SEP02 | SEP03 | SEP04 | SEP05 | SEP06 | SEP07 | SEP08 | SEP09 | SEP10 |
|---|---|---|---|---|---|---|---|---|---|---|
| 24/52 | 12/14 | 19/22 | 15/20 | 13/25 | 10/16 | 9/17 | 13/20 | 10/16 | 9/21 | 7/18 |

Todos os serviços passam do mínimo de 3 documentos. O indicador `cobertura_acervo` deu 100% (10/10) na simulação, mas conta também as páginas quase vazias. Ele segue em 0% até a curadoria.

## Testes

Execução de 15/12/2026, com a `develop` do dia:

```
$ python -m pytest -q tests/integration/test_qualidade.py tests/integration/test_qualidade_revisao.py tests/integration/test_qualidade_limites.py tests/integration/test_kpis.py tests/integration/test_acervo_carga.py
169 passed in 43.88s
```

São 87 testes de qualidade (56 das regras, 17 das correções da #208 e 14 de limites), 30 de indicadores e 52 do acervo. Os do acervo rodam a ingestão de ponta a ponta com documentos fictícios e executam os 6 comandos SQL do guia.

## O que falta

| Pendência | Depende de |
|---|---|
| Ligar o indexador à `rag.chunk` e testar o passo 7 de ponta a ponta | Squad IA, depois da entrega |
| Autorizar documentos e medir a cobertura sem simulação | Curadoria (#14); a rota e a tela (#78) ficaram fora do MVP |
| Trocar a fonte das 18 páginas recusadas por pouco texto | Curadoria (#14) |
| Fontes do Planalto e dos sites com certificado recusado | Curadoria (#14): baixar à mão ou trocar a fonte |
| Medir a busca do assistente no banco (#50) | Busca ligada à `rag.chunk` (Squad IA) |
| Rodar no Neon | Núcleo |
