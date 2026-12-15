# Minuta do relatório gerencial

> Protótipo acadêmico, não é canal oficial da SEPLAG-MT. Pessoas, pedidos e números são **fictícios**; as fontes citadas são documentos públicos do acervo.

| Item | Valor |
|---|---|
| Gerado em | 2026-12-15T11:45:42-04:00 |
| Prompt | `minuta_gerencial@0.1.0` |
| Modelo | `gpt-5.6-terra` |
| Custo | US$ 0,006368 |
| Como gerar | `python scripts/gerar_exemplos_ia.py` |

| Chamada | Modelo | Prompt | Tokens (entrada / saída) | Custo | Latência |
|---|---|---|---|---|---|
| completar | `gpt-5.6-terra` | minuta_gerencial@0.1.0 | 874 / 385 | US$ 0,006368 | 7024 ms |

A minuta só pode usar números do snapshot, e um gestor precisa aprovar (RF08, RF09).

## Minuta

> ## Resumo
> No período de 1 a 30 de novembro de 2026, foram recebidas 60 solicitações.
> Licenças concentrou 24 solicitações, seguido de Atualização cadastral, com 18.
>
> ## Indicadores
> - Tempo mediano de resposta: 52,5 horas.
> - Taxa de aprovação: 90,0% (45 de 50).
> - Cumprimento de SLA: 88,0% (44 de 50).
> - Satisfação: 80,0% (36 de 45).
> - Perguntas sem evidência: 14.
>
> ## Tendências observáveis
> Licenças representou 40,0% das solicitações; Atualização cadastral, 30,0%; Progressão funcional, 20,0%; e Concursos públicos, 10,0%.
> Há 45 solicitações respondidas, 7 aguardando revisão, 6 aguardando complementação e 2 canceladas.
>
> ## Pendências
> Há 7 solicitações aguardando revisão e 6 aguardando complementação.
> O registro aponta 14 perguntas sem evidência, que requerem verificação.
>
> ## Limitações dos dados
> O snapshot não apresenta série histórica para comparação entre períodos.
> Não há detalhamento sobre os motivos das solicitações em revisão, complementação ou canceladas.
>
> ## Metadados
>
> - Versão dos dados (hash do snapshot): `9ecc5aed245025c41b5536c69c80d6013d5bb902b58404c0f5c761951e3f83d7`
> - Filtros: `{"fim": "2026-11-30", "inicio": "2026-11-01"}`
> - Modelo: `gpt-5.6-terra`
> - Prompt: `minuta_gerencial@0.1.0`
> - Gerado em: `2026-12-15T15:45:42+00:00`
> - Minuta gerada por IA a partir de números calculados no banco; depende de revisão do gestor.

## Conferência dos números

Números conferidos: 22. Fora do snapshot: 0. Tentativas do modelo: 1. Alertas: nenhum.

| Número no texto | Existe no snapshot ou nos filtros |
|---|---|
| 1 | sim |
| 30 | sim |
| 2026 | sim |
| 60 | sim |
| 24 | sim |
| 18 | sim |
| 52,5 | sim |
| 90,0% | sim |
| 45 | sim |
| 50 | sim |
| 88,0% | sim |
| 44 | sim |
| 80,0% | sim |
| 36 | sim |
| 14 | sim |
| 40,0% | sim |
| 30,0% | sim |
| 20,0% | sim |
| 10,0% | sim |
| 7 | sim |
| 6 | sim |
| 2 | sim |

## Snapshot (números inventados)

```json
{
  "filtros": {
    "inicio": "2026-11-01",
    "fim": "2026-11-30"
  },
  "data_referencia": "2026-11-30",
  "indicadores": [
    {
      "codigo": "solicitacoes_recebidas",
      "valor": 60,
      "unidade": "contagem"
    },
    {
      "codigo": "tempo_mediano_resposta",
      "valor": 52.5,
      "unidade": "horas"
    },
    {
      "codigo": "taxa_aprovacao",
      "valor": 90.0,
      "unidade": "percentual",
      "numerador": 45,
      "denominador": 50
    },
    {
      "codigo": "cumprimento_sla",
      "valor": 88.0,
      "unidade": "percentual",
      "numerador": 44,
      "denominador": 50
    },
    {
      "codigo": "satisfacao",
      "valor": 80.0,
      "unidade": "percentual",
      "numerador": 36,
      "denominador": 45
    },
    {
      "codigo": "perguntas_sem_evidencia",
      "valor": 14,
      "unidade": "contagem"
    }
  ],
  "visualizacoes": {
    "G2": [
      {
        "servico": "SEP07",
        "nome": "Licenças",
        "quantidade": 24,
        "percentual": 40.0
      },
      {
        "servico": "SEP09",
        "nome": "Atualização cadastral",
        "quantidade": 18,
        "percentual": 30.0
      },
      {
        "servico": "SEP06",
        "nome": "Progressão funcional",
        "quantidade": 12,
        "percentual": 20.0
      },
      {
        "servico": "SEP01",
        "nome": "Concursos públicos",
        "quantidade": 6,
        "percentual": 10.0
      }
    ],
    "G3": [
      {
        "situacao": "respondida",
        "quantidade": 45
      },
      {
        "situacao": "aguardando_revisao",
        "quantidade": 7
      },
      {
        "situacao": "aguardando_complementacao",
        "quantidade": 6
      },
      {
        "situacao": "cancelada",
        "quantidade": 2
      }
    ]
  }
}
```
