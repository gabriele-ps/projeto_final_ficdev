# Desempenho do banco

Medição das consultas críticas com volume e os ajustes que ela motivou (#50).

```bash
docker compose -f infra/docker-compose.yml up -d --wait db
python scripts/medir_desempenho.py                 # cerca de 1 minuto
python scripts/medir_desempenho.py --planos planos # grava também o EXPLAIN de cada consulta
```

O script cria um banco temporário, enche com dados inventados, mede com `EXPLAIN (ANALYZE, BUFFERS)` no papel `seplag_app` e apaga o banco. Termina com erro se algo passar do limite. O `EXPLAIN` não mostra o que uma função faz por dentro, então a coluna "Tabelas lidas inteiras" diz "não visível" nesses casos.

**Cenário:** 50 mil solicitações (10% abertas), 25 mil conversas, 100 mil mensagens e 200 documentos. Uma conta concentra 1% de tudo. É muito mais do que o protótipo terá. Ficaram de fora anexos, arquivos, códigos por e-mail e eventos de auditoria: a retenção, a exclusão e a regra DQ10 da qualidade não medem essas partes.

## Resultado

Medido em 13/12/2026, com Postgres 16 no Docker de um notebook. Cada tela e painel é a mediana de 5 execuções, já com os dados em memória; rotinas e exclusão são uma execução só.

| Consulta | Antes (ms) | Depois (ms) | Limite (ms) |
|---|---:|---:|---:|
| Fila de revisão, primeira página | 4 | 3 | 200 |
| Fila, atribuídas a mim | 2 | 2 | 200 |
| Fila, total de itens | 0,3 | 0,3 | 200 |
| Minhas solicitações, conversas, mensagens, histórico e avisos | 0,1 | 0,1 | 200 |
| Execuções do agente, por alvo | 6 | 0,1 | 200 |
| Excluir uma conversa | 25 | 9 | 200 |
| **Indicadores, sem filtro** | **843** | **81** | 3000 |
| **Indicadores, 30 dias** | **805** | **50** | 3000 |
| **T2, sem filtro** | **326** | **53** | 3000 |
| T6, sem filtro | 52 | 53 | 3000 |
| **Snapshot do relatório, sem filtro** | **1458** | **361** | 3000 |
| **Snapshot do relatório, 30 dias** | **1207** | **133** | 3000 |
| Carga da gold | 5823 | 5448 | 60000 |
| Qualidade dos dados | 903 | 953 | 60000 |
| Retenção, com metade das conversas vencida | 3204 | 2800 | 60000 |

A coluna "antes" é o mesmo cenário sem a migração `V202612131400`. Diferenças pequenas, como as das rotinas, são variação da máquina.

Os limites são da equipe. O `docs/01` só define tempo para o chat (RNF-UX-07: primeiro token em até 3 s), que depende do modelo de IA e da busca no acervo. Nada aqui passou do limite, nem antes dos ajustes.

## O que mudou

| Ajuste | Motivo |
|---|---|
| Compilação (JIT) desligada em `gold.indicadores`, `gold.tab_t2` e `gold.snapshot_indicadores` | O Postgres compilava a consulta a cada chamada. Nos indicadores, isso era 90% do tempo |
| `audit.ix_execucao_alvo` passa de `(alvo, alvo_id)` para `(alvo_id, alvo)` | A exclusão de conversa e de conta procura só pelo identificador e lia a tabela inteira |

Os ajustes estão em `V202612131400__dados_desempenho.sql`.

## O que não mudou, e por quê

- **Fila:** o índice `(situacao, prazo_sla)` já serve. O banco ordena as abertas a cada página, o que custa 3 ms com 2.500 itens.
- **Outras funções do painel:** numa medição avulsa, levaram até 60 ms e quase não ganharam sem a compilação. `gold.tab_t6` foi de 2 a 3 vezes mais lenta, porque a configuração impede o Postgres de abrir a função e planejar melhor.
- **`gold.fato_citacao.documento_id` sem índice:** a carga da gold apaga e refaz `dim_documento`, e conferir essa chave leva cerca de 0,8 s com 200 documentos (0,1 s com índice). Não criamos o índice porque o ganho é de uns 5% numa rotina que roda uma vez por dia. O custo cresce com documentos × citações: se a carga se aproximar do limite, comece por aqui.
- **Outras chaves estrangeiras sem índice** (por exemplo, em `gold.fato_transicao`): só custam quando se apaga a linha de destino, o que não acontece nas rotinas com volume.
- **Views materializadas:** o plano previa, mas os indicadores são funções com filtro, e a mediana e os percentuais precisam ser calculados com o filtro aplicado ([`metricas.md`](metricas.md)). Por isso **não há `REFRESH CONCURRENTLY`**. O efeito desejado existe: durante `gold.carregar()`, quem lê vê os números anteriores, sem esperar (`test_painel_continua_respondendo_durante_a_carga`).

## Pendências

- **Busca no acervo (RAG):** as tabelas `rag.*` existem desde a #152, mas a busca ainda não foi medida. Acrescente a consulta híbrida em `CONSULTAS`, no script, com volume em `VOLUME`. Filtros por serviço e autorização merecem atenção, porque o índice HNSW busca os vizinhos antes de filtrar.
- **Neon:** nada foi medido lá. A rede, o plano gratuito e a primeira chamada depois de um tempo parado acrescentam espera.
- **Texto cifrado:** o custo de decifrar depende do ADR da #37.
