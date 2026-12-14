# Evidências da issue #51: documentação final de dados

Data: 2026-12-13 · Branch: `docs/dados/51-documentacao-final` (a partir de `feat/dados/50-desempenho`, `09de46d`) · Windows 11, Python 3.13.1, PostgreSQL 16 no Docker.

Pessoas, conversas e solicitações são fictícias. Os documentos do acervo são públicos e reais. Cada medição usou um banco criado só para ela e apagado depois.

## Matriz critério → evidência

| Critério | Evidência | Resultado |
|---|---|---|
| `docs/dados/acervo.md` com instruções de indexação | [Como indexar o acervo](../../dados/acervo.md#como-indexar-o-acervo) | Passos 1 a 6 documentados. O passo 7 (trechos e vetores) depende da #52 e **não foi documentado nem testado** |
| Exemplos de KPIs | [`exemplos-kpis.md`](../../dados/exemplos-kpis.md) e a conferência abaixo | Feito |
| Evidências de qualidade | Lote fictício, com e sem falhas plantadas, e acervo real, abaixo | Feito para 13 das 14 regras, 5 delas numa simulação de autorização. A DQ10 tem só os testes automáticos |

## Como repetir

O gerador de dados fictícios está no PR #88 (#43). Antes do merge dele, junte `origin/feat/dados/43-dados-ficticios` a esta branch numa cópia temporária. Há conflito só em `CHANGELOG.md` e `docs/testes/matriz.md`: mantenha os dois lados.

Use um banco novo e local. `DATABASE_URL` aponta para ele, e `AMBIENTE` é `desenvolvimento` ou `teste`.

```bash
python scripts/migrate.py
python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-12 --carregar
```

```sql
SELECT gold.carregar();
SELECT * FROM gold.indicadores();
SELECT qualidade.avaliar();
SELECT * FROM qualidade.vw_t5;
```

O lote gerado foi o `3636cf3c-a0fb-557d-bf6c-86eb5edd4f1d`, e o mesmo comando gera sempre o mesmo lote. A carga da gold levou cerca de 0,2 s. Os números que mudam conforme o dia estão avisados em [`exemplos-kpis.md`](../../dados/exemplos-kpis.md).

## Conferência dos indicadores

Os números foram recalculados em pandas direto dos arquivos do gerador, sem passar pelo banco:

| Número | Arquivos (pandas) | Banco (gold) |
|---|---|---|
| Solicitações por serviço (SEP01, SEP06, SEP07, SEP09) | 64, 105, 150, 131 | 64, 105, 150, 131 |
| Respondidas por serviço, na mesma ordem | 56, 86, 120, 111 | 56, 86, 120, 111 |
| Mediana geral até a resposta | 92,31 h | 92,31 h |
| Mediana por serviço | 73,67 · 117,16 · 96,21 · 68,58 | 73,67 · 117,16 · 96,21 · 68,58 |
| p90 por serviço | 237,37 · 335,07 · 239,28 · 192,97 | 237,37 · 335,07 · 239,28 · 192,97 |
| Aprovações e reprovações | 373 e 48 | 373 e 48 |
| Solicitações com complementação | 126 | 126 |
| Avaliações positivas e total | 434 de 547 | 434 de 547 |
| Perguntas sem evidência | 296 | 296 |

SLA, resolução sem escalonamento e custo não entraram nesta conferência. Eles são comparados com pandas em `tests/integration/test_kpis.py`, com outros dados.

## Qualidade dos dados

### Lote como foi gerado

| Regra | Gravidade | Avaliados | Falhas | Conformidade |
|---|---|---|---|---|
| DQ01 Aprovação sem revisão registrada | alta | 373 | 0 | 100,00% |
| DQ02 Resposta com evidência sem citação | alta | 1.559 | 0 | 100,00% |
| DQ08 Histórico diferente da situação atual | alta | 450 | 0 | 100,00% |
| DQ11 Minuta parada além do SLA | média | 16 | 1 | 93,75% |
| DQ13 Execução do agente presa | média | 2.478 | 0 | 100,00% |
| DQ03, DQ04, DQ05, DQ06, DQ07, DQ09, DQ10, DQ12 e DQ14 | | 0 | 0 | sem dados |

- **A falha da DQ11 é esperada.** A solicitação `SEPLAG-2026-000391` tinha prazo em 11/12 e a medição foi em 13/12. Quem repetir depois verá mais falhas nesta regra, porque outros prazos terão vencido. Ela também aparece como vencida na T3.
- **"Sem dados" não é 100%.** Oito dessas regras avaliam o acervo e a quarentena, que este lote não preenche; elas foram medidas com o [acervo real](#acervo-real). A DQ10 avalia `audit.evento`, que o gerador não preenche.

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
-- DQ13: deixa uma execução antiga do agente aberta
UPDATE audit.execucao_agente SET status = 'em_andamento', concluido_em = NULL
 WHERE id = (SELECT min(id::text)::uuid FROM audit.execucao_agente);
RESET session_replication_role;
SELECT qualidade.avaliar();
SELECT * FROM qualidade.vw_t5;
SELECT regra_codigo, amostra FROM qualidade.resultado
 WHERE falhas > 0 AND execucao_id = (SELECT id FROM qualidade.execucao ORDER BY iniciada_em DESC LIMIT 1);
```

| Regra | Avaliados | Falhas | Conformidade | Amostra devolvida |
|---|---|---|---|---|
| DQ01 | 372 | 1 | 99,73% | `SEPLAG-2026-000001` |
| DQ02 | 1.559 | 1 | 99,93% | `0040c94a-6bba-520e-ad08-2bc24af8ad5b` |
| DQ08 | 450 | 1 | 99,77% | `SEPLAG-2026-000002` |
| DQ11 | 16 | 1 | 93,75% | `SEPLAG-2026-000391` (a mesma de antes) |
| DQ13 | 2.478 | 1 | 99,95% | `000406df-8e8d-5dcb-ab84-54a5f0e0bc91` |

As quatro falhas foram encontradas, cada uma na regra certa e com o registro certo na amostra. A DQ01 avalia 372, e não 373, porque a solicitação 000002 deixou de estar respondida.

## Acervo real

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

Nenhum fato confirmado se perdeu. Dos 20 documentos curtos, dois continuam com texto: o `SEP10-DOC-001`, que tem dois fatos confirmados, e o `GERAL-DOC-011`, um PDF só com a capa, que o curador deve recusar. Dos dois PDFs contados como digitalizados, só o `SEP10-DOC-012` é imagem: o `SEP05-DOC-004` tem uma fonte que impede a leitura do texto. **As outras tabelas desta página são da primeira ingestão.**

**Regras de qualidade.** Nenhum documento está autorizado, porque isso cabe ao curador. Sem autorização, só três regras têm o que medir. Para ver as outras, os 114 documentos com texto foram autorizados numa transação desfeita em seguida. **É uma simulação, não uma curadoria.**

| Regra | Avaliados | Falhas | Conformidade | Como foi medida |
|---|---|---|---|---|
| DQ04 Fatos repetidos | 192 | 0 | 100,00% | Real |
| DQ06 Fato do acervo não verificado | 275 | 83 | 69,81% | Real |
| DQ14 Item da quarentena sem tratamento | 123 | 0 | 100,00% | Real; os itens são do mesmo dia |
| DQ03 Mesmo arquivo em documentos diferentes | 114 | 38 | 66,66% | Simulação |
| DQ05 Documento vigente com vigência encerrada | 72 | 0 | 100,00% | Simulação |
| DQ07 Datas do documento impossíveis | 114 | 0 | 100,00% | Simulação |
| DQ09 Autorizado com versão diferente da ativa | 114 | 0 | 100,00% | Simulação |
| DQ12 Documento com data de acesso antiga | 114 | 0 | 100,00% | Simulação |

- **DQ03:** 10 arquivos se repetem em mais de um documento. Parte é a mesma lei em vários lotes, o que é aceitável; parte é a página quase vazia do portal, igual em todos.
- **Nenhuma regra acusa página quase vazia.** Ela só aparecia de forma indireta, na DQ06 e na DQ03. Desde a correção, o pipeline a recusa antes.

**Cobertura por serviço** (documentos com 300 caracteres ou mais / documentos que citam o serviço):

| GERAL | SEP01 | SEP02 | SEP03 | SEP04 | SEP05 | SEP06 | SEP07 | SEP08 | SEP09 | SEP10 |
|---|---|---|---|---|---|---|---|---|---|---|
| 24/52 | 12/14 | 19/22 | 15/20 | 13/25 | 10/16 | 9/17 | 13/20 | 10/16 | 9/21 | 7/18 |

Todos os serviços passam do mínimo de 3 documentos. O indicador `cobertura_acervo` deu 100% (10/10) na simulação, mas conta também as páginas quase vazias. Ele segue em 0% até a curadoria.

## Testes

```
$ python -m pytest -q tests/integration/test_qualidade.py tests/integration/test_kpis.py tests/integration/test_acervo_carga.py
136 passed in 348.39s
```

São 56 testes de qualidade, 30 de indicadores e 50 do acervo. Os do acervo rodam a ingestão de ponta a ponta com documentos fictícios e executam os 6 comandos SQL do guia.

## O que falta

| Pendência | Depende de |
|---|---|
| Documentar e testar a geração de trechos e vetores (passo 7) | #52, Squad IA |
| Autorizar documentos e medir a cobertura sem simulação | Curadoria (#14, #78) |
| Trocar a fonte das 18 páginas recusadas por pouco texto | Curadoria (#14) |
| Fontes do Planalto e dos sites com certificado recusado | Curadoria (#14): baixar à mão ou trocar a fonte |
| Medir a busca do assistente (#50) | #52 |
| Rodar no Neon | Núcleo |
