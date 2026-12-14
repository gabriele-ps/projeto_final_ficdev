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

## Como ligar as portas reais

Hoje a API sobe **sem** fonte e sem redator: fila, consulta, decisão e exportação funcionam; gerar, regerar e editar respondem 503. Os testes usam as portas falsas de `tests/unit/apoio_relatorios.py`.

- **Snapshot (#112, Squad Dados):** quando `gold.snapshot_indicadores(jsonb)` estiver na `develop`, criar um adaptador `FonteSnapshot` que roda `SELECT gold.snapshot_indicadores(%s::jsonb) AS s` com `filtros.como_json()` numa transação do `Banco` e devolve `Snapshot(conteudo=s, versao_dados=s["versao_dados"])`. Erro `invalid_parameter_value` vira `DadosInvalidos` (422).
- **Minuta (#162, Squad IA):** adaptador `RedatorMinuta` com `gerar = gerar_minuta_gerencial(snapshot.conteudo, cliente, filtros=filtros.como_json(), orientacao=orientacao)`, copiando `texto_markdown`, `alertas`, `indicadores_usados`, `modelo` e `prompt_versao`; e `validar = numeros_fora_do_snapshot(texto, snapshot.conteudo, filtros.como_json())` → `("numero_fora_do_snapshot",)` se houver número fora.
- Ligar os dois em `criar_servico_relatorios` (`src/seplag_ia/api/relatorios.py`): `ServicoRelatorios(fabrica, fonte, redator)`.
