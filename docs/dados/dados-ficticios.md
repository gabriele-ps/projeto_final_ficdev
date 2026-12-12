# Dados fictícios

`scripts/gerar_dados_ficticios.py` cria usuários, conversas e solicitações inventados para o dashboard e os testes.

```bash
python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-12              # só arquivos
python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-12 --carregar   # arquivos e banco local
```

O padrão é 90 dias, 150 solicitantes, 450 solicitações e 900 conversas, com seed 43. O último dia com dados é a véspera da data de referência. Os mesmos parâmetros geram arquivos idênticos.

## Arquivos

Ficam em `data/ficticios/` (fora do Git): um `.jsonl` por entidade e o `manifesto.json`, com parâmetros, contagens e SHA-256. Para ler: `pandas.read_json("data/ficticios/solicitacoes.jsonl", lines=True)`.

Nos testes, gere direto em memória: `gerar(Parametros(data_referencia=date(2026, 12, 12)))`, de `seplag_ia.dados.ficticios`.

## Como reconhecer um dado fictício

| Dado | Marca |
|---|---|
| CPF | Dígitos verificadores válidos e início `999`. Não há garantia de que o número não exista: não o consulte em serviço externo |
| Nome, descrição, respostas e títulos | `[FICTÍCIO]` |
| E-mail e links | Domínio `ficticio.invalid`, que nunca recebe mensagem |
| Telefone | DDD `00`, que não existe |

As distribuições (demanda por dia e hora, serviços, prazos, reprovações) são hipóteses nossas, em `src/seplag_ia/dados/ficticios/parametros.py`. Não vêm de estatística da SEPLAG. Feriados não são considerados.

## Números do lote padrão

Com `--data-referencia 2026-12-12`:

| Indicador | Valor |
|---|---|
| Solicitações por serviço | SEP07 143, SEP09 130, SEP06 101, SEP01 76 |
| Solicitações por situação | 378 respondidas, 20 aguardando revisão, 10 aguardando complementação, 1 em correção, 1 com erro, 26 canceladas por decurso, 14 canceladas |
| Decisões de revisão | 378 aprovações, 37 reprovações, 51 pedidos de correção |
| Revisões dentro do SLA | 89% |
| Tempo até a resposta | mediana de 91 h, p90 de 235 h |

- **Serviços:** só SEP01, SEP06, SEP07 e SEP09 geram solicitação, como em `aceita_solicitacao_formal` no catálogo (#12). Os demais aparecem só nas conversas.
- **SLA (hipótese):** 5 dias úteis a partir do recebimento, com nova contagem quando o solicitante complementa o pedido.
- **Lotes pequenos:** podem não ter todas as situações. Com 50 solicitações, por exemplo, a fila de revisão pode ficar vazia.

## Carga no banco

- Exige as migrações base da #11, `DATABASE_URL` no ambiente, banco local e `AMBIENTE` `desenvolvimento` ou `teste`.
- Repetir o mesmo lote não altera nada. Parâmetros diferentes somam outro lote; para trocar, use um banco novo.
- As contas entram como `pendente`, sem senha, e não permitem login. CPF, e-mail e telefone não são gravados: a cifra depende da #26. Telas que mostram o CPF mascarado não terão o que mostrar.
- `app.notificacao` e `audit.evento` ficam vazios: a primeira dispararia e-mails, a segunda não aceita exclusão.
- Use `app.historico_situacao.ocorrido_em` para as datas do andamento. `app.solicitacao.atualizado_em` mostra a hora da carga.
- Anexos e relatórios gerenciais não são gerados.
