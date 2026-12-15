# Relatório gerencial (#34): RF08, RF09, RN09

Código: `src/seplag_ia/dominio/relatorios*.py` (domínio, memória e Postgres) e `src/seplag_ia/api/relatorios.py` (rotas `/v1/relatorios` do contrato, sem rota nova).

## Fluxo

1. **Gerar** (`POST /v1/relatorios`, `relatorio:gerar`, `Idempotency-Key`): o domínio pede o snapshot à porta `FonteSnapshot` e a minuta à porta `RedatorMinuta`, que recebe **só** o snapshot (números já calculados). Grava período, filtros, `versao_dados`, indicadores usados, alertas, modelo e versão do prompt. Situação inicial: `aguardando_revisao`. Mesma chave com os mesmos filtros devolve o relatório já gerado (200, `Idempotency-Replayed: true`) sem chamar a IA; com outros filtros, 409; enquanto a primeira chamada roda, 409 `em-andamento` com `Retry-After`. Se a geração falhar, a reserva da chave é desfeita.
2. **Fila do gestor** (`GET /v1/relatorios`, `GET /v1/relatorios/{id}`): texto, snapshot (dados, gráficos e fontes), alertas do validador, versões e diff (`/versoes`, `/diff`).
3. **Editar** (`POST /v1/relatorios/{id}/versoes`): cria a versão N+1, roda o validador de números de novo e leva `em_correcao` a `aguardando_revisao`. `aprovado` e `reprovado` → 409.
4. **Decidir** (`POST /v1/relatorios/{id}/decisao`, `relatorio:aprovar`): aprovar, reprovar ou pedir correção, só de `aguardando_revisao` e sobre a versão atual. Registra revisor, data, justificativa (mascarada) e versão em `app.revisao`, e o evento em `audit.evento`. Reprovar impede exportar e permite regerar.
5. **Regerar** (`POST /v1/relatorios/{id}/regeracao`): de `reprovado` ou `em_correcao`, nova versão da IA com o **mesmo** snapshot; a justificativa da última decisão vai como orientação (dado não confiável).
6. **Exportar** (`GET /v1/relatorios/{id}/exportacao?formato=md`): só o aprovado. PDF fica fora do MVP (`docs/05`) e responde 422.

## Regras impostas pelo domínio

- Só pessoa muda a situação, e só pelo `ServicoRelatorios`, com a tabela `TRANSICOES_RELATORIO` (a mesma de `app.transicao_relatorio_permitida`) e a permissão do ator, cujo `id` vem do token. O redator nunca muda situação.
- **Minuta bloqueada (RF08):** versão com o alerta `numero_fora_do_snapshot` não pode ser aprovada (409 `transicao-invalida`). O gestor edita o texto, regera ou reprova.
- `aprovado` é final: nenhuma versão nova (domínio, memória e *trigger* `app.validar_versao_relatorio`).
- Aprovar o relatório não aprova solicitações (RN09): o serviço não toca em `app.solicitacao`.
- Persistência: a mesma das solicitações (memória sem `DATABASE_URL`, Postgres com ela).

## Portas reais (#234)

`criar_servico_relatorios` (`src/seplag_ia/api/relatorios.py`) liga as duas portas na API:

- **Snapshot:** `FonteSnapshotPostgres` (`dominio/dashboard_postgres.py`) roda `gold.snapshot_indicadores(filtros)` na mesma transação `REPEATABLE READ READ ONLY` do painel, então o relatório e o dashboard mostram o mesmo `versao_dados`. Filtro recusado pelo banco vira 422. Só existe com Postgres: em memória não há gold, e gerar responde 503.
- **Minuta:** `RedatorMinutaIA` (`ia/relatorio/redator.py`) chama `gerar_minuta_gerencial` com o snapshot e os filtros e copia texto, alertas, indicadores usados, modelo e versão do prompt. O cliente da OpenAI é montado na primeira geração. Na edição humana, `validar` roda o validador de números sem chamar o LLM e ignora a seção `## Metadados`, que o código escreve (hash, datas e nome do modelo).
- **Sem `OPENAI_API_KEY`** (ou com `LLM_*` inválida), não há redator: gerar, regerar e editar respondem 503 com "A geração do relatório ainda não está disponível neste ambiente", e o log registra `relatorio_sem_redator`. Fila, consulta, decisão e exportação continuam funcionando.

Os testes do domínio usam as portas falsas de `tests/unit/apoio_relatorios.py`. As portas reais têm testes em `tests/unit/test_relatorio_portas_reais.py` e `tests/integration/test_relatorio_portas_reais_postgres.py` (gold real e LLM falso).
