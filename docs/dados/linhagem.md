# Linhagem dos dados

De onde vem cada número do painel e do relatório. Esta página descreve o que **está nas migrações e no pipeline**; o plano original está em [`docs/02`](../02-arquitetura-e-fluxogramas.md) §12, e as diferenças, no fim. Colunas e descrições: [dicionário de dados](dicionario.md).

## Visão geral

```mermaid
flowchart LR
    subgraph FONTES["Fontes"]
        G["Lotes do Gemini<br/>data/acervo/gemini"]
        D["Documentos oficiais<br/>PDF, HTML, DOCX, XLSX"]
        U["Uso do sistema<br/>chat, solicitações, revisões"]
        C["Catálogos<br/>config/dominio"]
    end
    subgraph BRONZE["bronze: como chegou"]
        BL["acervo_catalogo_raw"]
        BA["arquivo"]
    end
    subgraph OPERACAO["app e audit: operação"]
        AP["app.*"]
        AU["audit.*"]
    end
    subgraph SILVER["silver: conferido"]
        SD["documento, documento_versao,<br/>documento_pagina, fato"]
        SP["revisor_pseudonimo"]
    end
    QR["quarentena.registro"]
    subgraph GOLD["gold: análise"]
        DI["6 dimensões"]
        FA["5 fatos"]
        FN["funções kpi_*, tab_*,<br/>indicadores"]
        SN["snapshot_indicadores"]
    end
    QA["qualidade.resultado<br/>vw_t5"]
    RG["rag.chunk (#152)"]
    PN["Painel<br/>G1 a G6, T1 a T6"]
    RL["Relatório gerencial"]

    G --> BL --> SD
    D --> BA --> SD
    U --> AP & AU
    U -- anexos --> BA
    BL & BA -. falhas .-> QR
    AP --> SP --> DI & FA
    AP & AU --> FA
    SD --> DI
    C -- migração --> DI
    DI & FA --> FN --> PN
    FN --> SN --> RL
    AP & AU & SD & QR --> QA --> PN
    SD -. previsto .-> RG
```

## Quem move os dados

| Etapa | Código | Quando roda |
|---|---|---|
| Pesquisa e arquivos → `bronze`, `silver`, `quarentena` | `scripts/ingerir_acervo.py` | À mão, quando chega um lote |
| Autorização de documentos | Tela de curadoria (#78) | Ainda não existe |
| `app`, `audit` e `silver` → `gold` | `gold.carregar()` | Uma vez por dia. **Depende do Núcleo:** hoje nada chama |
| Regras de qualidade | `qualidade.avaliar()` | Uma vez por dia. **Depende do Núcleo:** hoje nada chama |
| Uso do sistema → `app`, `audit` e anexos em `bronze` | API do Núcleo e agente do Squad IA | A cada ação. **Em construção:** a API ainda não grava no banco |
| Painel | API, com `gold.kpi_*`, `gold.tab_*` e `qualidade.vw_t5` | A cada consulta. **Ainda não existe** |
| Perguntas sem resposta para o curador | API, direto de `app.mensagem`, com o texto mascarado na leitura (#105) | A cada consulta. Nada é gravado |
| Relatório | API, com `gold.snapshot_indicadores()` | Ao gerar a minuta. O snapshot usado fica guardado em `app.relatorio_versao`. **Ainda não existe** |

Cada carga concluída da gold e cada execução do pipeline do acervo ficam em `silver.execucao_pipeline`; as de qualidade, em `qualidade.execucao`.

## Acervo: da pesquisa ao documento citável

```mermaid
flowchart LR
    L["Lote JSON"] --> R["bronze.acervo_catalogo_raw"]
    R --> DOC["silver.documento"]
    R --> FT["silver.fato"]
    DOC -- URL --> B["bronze.arquivo"]
    B --> V["silver.documento_versao"]
    V --> P["silver.documento_pagina"]
    P -- confere o trecho --> FT
    R & B & P -. falhas .-> Q["quarentena.registro"]
    V --> A{"Curador autoriza<br/>esta versão?"}
    A -- sim --> OK["Pode ser usado na busca<br/>(revogado, só com aviso)"]
```

Para conferir um fato citado, siga o caminho inverso: `silver.fato` → `silver.documento` → `silver.documento_versao` → `bronze.arquivo`, que guarda o original e o seu SHA-256.

## Da operação para a gold

| Tabela | Vem de |
|---|---|
| `gold.dim_tempo`, `gold.dim_servico`, `gold.dim_situacao`, `gold.dim_canal` | Gravadas pela própria migração. Serviços e situações seguem o catálogo e o `docs/01` §10 |
| `gold.dim_documento` | `silver.documento`, `silver.documento_versao` |
| `gold.dim_revisor` | `silver.revisor_pseudonimo`, que vem de `app.revisao` e `app.solicitacao` |
| `gold.fato_solicitacao` | `app.solicitacao`, `app.historico_situacao`, `silver.revisor_pseudonimo`; custo de `audit.execucao_agente` e `audit.chamada_llm` |
| `gold.fato_transicao` | `app.historico_situacao`, `app.solicitacao` |
| `gold.fato_revisao` | `app.revisao`, `app.dicionario_resposta`, `app.solicitacao`, `silver.revisor_pseudonimo` |
| `gold.fato_interacao_chat` | `app.mensagem`, `app.conversa`, `app.feedback`, `app.solicitacao`; custo de `audit.execucao_agente` e `audit.chamada_llm` |
| `gold.fato_citacao` | `app.citacao`, `app.mensagem` |

**Onde o dado pessoal para:** o texto das mensagens e das solicitações, o CPF e o nome não entram na gold. O único texto do chat que chega à equipe é o das perguntas sem resposta: mascarado, sem autor e só quando 2 ou mais pessoas perguntaram o mesmo. O revisor vira pseudônimo em `silver.revisor_pseudonimo`, que a API não lê.

## Da gold para o painel

| Item | Função | Fatos | Dimensões |
|---|---|---|---|
| G1 Solicitações por dia | `gold.kpi_g1` | `gold.fato_solicitacao` | `gold.dim_tempo` |
| G2 Por serviço | `gold.kpi_g2` | `gold.fato_solicitacao` | `gold.dim_servico` |
| G3 Situação por semana | `gold.kpi_g3` | `gold.fato_solicitacao` | `gold.dim_situacao`, `gold.dim_tempo` |
| G4 Tempo de processamento | `gold.kpi_g4` | `gold.fato_solicitacao` | `gold.dim_servico` |
| G5 Aprovação × reprovação | `gold.kpi_g5` | `gold.fato_revisao`, `gold.fato_solicitacao` | `gold.dim_tempo` |
| G6 Perguntas sem evidência | `gold.kpi_g6` | `gold.fato_interacao_chat` | `gold.dim_servico` |
| T1 Pendências abertas | `gold.tab_t1` | `gold.fato_solicitacao` | `gold.dim_revisor`, `gold.dim_servico`, `gold.dim_situacao` |
| T2 Resumo por serviço | `gold.tab_t2` | `gold.fato_revisao`, `gold.fato_solicitacao` | `gold.dim_servico`, `gold.dim_situacao` |
| T3 Fila por revisor | `gold.tab_t3` | `gold.fato_solicitacao` | `gold.dim_revisor`, `gold.dim_tempo` |
| T4 Perguntas sem resposta | `gold.tab_t4` | `gold.fato_interacao_chat` | `gold.dim_servico` |
| T6 Fontes mais citadas | `gold.tab_t6` | `gold.fato_citacao`, `gold.fato_interacao_chat` | `gold.dim_documento` |
| Indicadores do topo | `gold.indicadores` | `gold.fato_interacao_chat`, `gold.fato_revisao`, `gold.fato_solicitacao`, `gold.fato_transicao` | `gold.dim_documento`, `gold.dim_servico`, `gold.dim_situacao` |

A data de referência e o indicador `chamadas_sem_custo` vêm do registro da última carga, em `silver.execucao_pipeline`.

A **T5 não passa pela gold:** `qualidade.avaliar()` lê `app`, `audit`, `silver` e `quarentena`, aplica `qualidade.regra` com os limites de `qualidade.parametro` e grava em `qualidade.resultado`. A view `qualidade.vw_t5` mostra a última execução.

Fórmulas e filtros: [`metricas.md`](metricas.md). Regras DQ: [`qualidade.md`](qualidade.md).

## Exemplo: conferir um número do painel

A G2 mostra 12 solicitações de licença. Para chegar até elas:

1. Rode `gold.kpi_g2` com os mesmos filtros da tela.
2. Liste os protocolos em `gold.fato_solicitacao` com `servico_codigo = 'SEP07'` o mesmo período em `data_recebimento` e a mesma situação, se houver esse filtro.
3. Compare com `app.solicitacao` pelo protocolo. Diferença costuma ser solicitação criada depois da última carga: veja `gold.data_referencia()`.

## O que difere do plano em `docs/02` §12

| Plano | Hoje | Motivo |
|---|---|---|
| Eventos copiados por trigger para `bronze` | A gold lê `app` e `audit` direto | Está tudo no mesmo banco; a cópia repetiria dado pessoal ([`gold.md`](gold.md)) |
| `solicitacao_normalizada`, `dado_extraido` e `interacao_chat` em `silver` | Não existem | Mesmo motivo |
| Views materializadas `vw_kpi_*` | Funções com filtros | Mediana e percentuais precisam ser calculados com o filtro aplicado ([`metricas.md`](metricas.md)) |
| `rag.chunk` alimenta a citação | A citação vem de `app.citacao` | A tabela existe (#152), mas a IA ainda não grava nela: o índice fica em memória |
| Regras DQ também sobre a gold | Só sobre a origem | A gold é conferida por testes que comparam com a origem |
