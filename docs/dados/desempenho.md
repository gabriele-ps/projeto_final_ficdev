# Desempenho do banco

Medição das consultas críticas com volume e os ajustes que ela motivou (#50).

```bash
docker compose -f infra/docker-compose.yml up -d db
python scripts/medir_desempenho.py                 # cerca de 2 minutos
python scripts/medir_desempenho.py --planos planos # grava também o EXPLAIN de cada consulta
```

O script cria um banco temporário, enche com dados inventados, mede com `EXPLAIN (ANALYZE, BUFFERS)` no papel `seplag_app` e apaga o banco. Termina com erro se algo passar do limite.

**Cenário:** 50 mil solicitações (10% abertas), 25 mil conversas, 100 mil mensagens e 200 documentos. Uma conta concentra 1% de tudo. É muito mais do que o protótipo terá.

## Resultado

Medido em 13/12/2026, com Postgres 16 no Docker de um notebook. Cada tela e painel é a mediana de 5 execuções, já com os dados em memória; rotinas e exclusão são uma execução só.

| Consulta | Antes (ms) | Depois (ms) | Limite (ms) |
|---|---:|---:|---:|
| Fila de revisão, primeira página | 3 | 4 | 200 |
| Fila, atribuídas a mim | 2 | 2 | 200 |
| Fila, total de itens | 0,3 | 0,3 | 200 |
| Minhas solicitações, conversas, mensagens, histórico e avisos | até 0,1 | até 0,2 | 200 |
| Execuções do agente de uma conversa | 6 | 0,1 | 200 |
| Excluir uma conversa | 24 | 11 | 200 |
| **Indicadores, sem filtro** | **863** | **82** | 3000 |
| **Indicadores, 30 dias** | **791** | **51** | 3000 |
| **T2, sem filtro** | **341** | **54** | 3000 |
| T6, sem filtro | 57 | 53 | 3000 |
| **Snapshot do relatório** | **1502** | **379** | 3000 |
| Carga da gold | 5679 | 5620 | 60000 |
| Qualidade dos dados | 904 | 917 | 60000 |
| Retenção, com metade das conversas vencida | 3217 | 3025 | 60000 |

Os limites são da equipe. O `docs/01` só define tempo para o chat (RNF-UX-07: primeiro token em até 3 s), que depende do modelo de IA e da busca no acervo. Nada aqui passou do limite, nem antes dos ajustes.

## O que mudou

| Ajuste | Motivo |
|---|---|
| Compilação (JIT) desligada em `gold.indicadores`, `gold.tab_t2` e `gold.snapshot_indicadores` | O Postgres compilava a consulta a cada chamada. Nos indicadores, isso era 90% do tempo |
| `audit.ix_execucao_alvo` passa de `(alvo, alvo_id)` para `(alvo_id, alvo)` | A exclusão de conversa e de conta procura só pelo identificador e lia a tabela inteira |

Os ajustes estão em `V202612131400__dados_desempenho.sql`.

## O que não mudou, e por quê

- **Fila:** o índice `(situacao, prazo_sla)` já serve. O banco ordena as abertas a cada página, o que custa 4 ms com 2.500 itens.
- **Outras funções do painel:** levam até 60 ms e não ganham sem a compilação. `gold.tab_t6` dobra de tempo, porque a configuração impede o Postgres de abrir a função e planejar melhor.
- **Chaves estrangeiras sem índice** (por exemplo, em `gold.fato_transicao`): só custam quando se apaga a linha de destino, o que não acontece nas rotinas com volume. Um índice a mais deixaria cada gravação mais lenta.
- **Views materializadas:** o plano previa, mas os indicadores são funções com filtro, e a mediana e os percentuais precisam ser calculados com o filtro aplicado ([`metricas.md`](metricas.md)). Por isso **não há `REFRESH CONCURRENTLY`**. O efeito desejado existe: durante `gold.carregar()`, quem lê vê os números anteriores, sem esperar (`test_painel_continua_respondendo_durante_a_carga`).

## Pendências

- **Busca no acervo (RAG):** as tabelas `rag.*` ainda não existem (#52). Quando existirem, acrescente a consulta híbrida em `CONSULTAS`, no script, com volume em `VOLUME`. Filtros por serviço e autorização merecem atenção, porque o índice HNSW busca os vizinhos antes de filtrar.
- **Neon:** nada foi medido lá. A rede, o plano gratuito e a primeira chamada depois de um tempo parado acrescentam espera.
- **Texto cifrado:** o custo de decifrar depende do ADR da #37.
