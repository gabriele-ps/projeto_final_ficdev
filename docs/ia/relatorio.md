# Minuta do relatório gerencial (#59): RF08, docs/01 §8.4

Código: `src/seplag_ia/ia/relatorio/`. Consumidor: `relatorios_gerar` e `relatorios_regerar` do OpenAPI (Núcleo, #34).

```python
from seplag_ia.ia.relatorio import gerar_minuta_gerencial

m = gerar_minuta_gerencial(snapshot, cliente, filtros=filtros, orientacao=None)
# m.texto_markdown, m.versao_dados, m.snapshot, m.indicadores_usados, m.alertas, m.modelo, m.prompt_versao
```

- **Só o snapshot:** o LLM (`gpt-5.6-terra`, prompt `minuta_gerencial@0.1.0`) recebe só o JSON de `gold.snapshot_indicadores(filtros)` e os filtros, delimitados como dado não confiável. A `orientacao` do gestor (ao regerar) também vai delimitada.
- **Validador de números:** todo número do texto precisa existir no snapshot ou nos filtros, com tolerância de arredondamento (`12,5` vale para `12.46`; `12,5%` vale para a fração `0.1246`). Os formatos aceitos são `1.234`, `1.234,5`, `3.5` e `dd/mm/aaaa`. Números colados em letras (`SEP04`, hash) não contam.
- **Seções fixas:** Resumo, Indicadores, Tendências observáveis, Pendências e Limitações dos dados, nesta ordem, escritas pelo LLM. A seção **Metadados** (hash, filtros, modelo, prompt, data) é escrita pelo código, fora do validador.
- **Bloqueio e nova geração:** se houver número fora do snapshot ou seção faltando, a minuta é regerada uma vez, com o aviso do que falhou. Se persistir, segue para o gestor com os `alertas` `numero_fora_do_snapshot` e/ou `secao_ausente`. Se o LLM falhar duas vezes, sai um texto mínimo sem números, com o alerta `minuta_sem_llm`.
- **Metadados registrados (RF12):** `versao_dados` (o mesmo que `gold.snapshot_indicadores` devolve, #112; sem ele, SHA-256 do snapshot canônico sem `versao_dados` e `gerado_em`), `modelo`, `prompt_versao`, `tentativas` e um `RegistroExecucao` por chamada.
- O LLM não aprova nada: o Núcleo grava em `app.relatorio_versao` como `aguardando_revisao` e o gestor decide (RF09).

## Compatibilidade com o snapshot da gold (#112)

- O validador **ignora** os números das chaves `definicao` (ex.: "24 horas"), `versao_dados` (hash) e `gerado_em` (horário da consulta). Eles não são dados, e um número citado só a partir deles é bloqueado.
- Percentuais da gold vão de 0 a 100 e são conferidos diretamente (`81,3%` vale para `81.25`). A tolerância `× 100` continua para snapshots com fração.
