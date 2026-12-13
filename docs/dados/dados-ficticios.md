# Dados fictícios

`scripts/gerar_dados_ficticios.py` cria usuários, conversas e solicitações inventados para o dashboard e os testes.

```bash
python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-12              # só arquivos
python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-12 --carregar   # arquivos e banco local
```

O padrão é 90 dias, 150 solicitantes, 450 solicitações e 900 conversas, com seed 43. O último dia com dados é a véspera da data de referência, que vai de 2003-01-01 a 2100-01-01. Os mesmos parâmetros geram arquivos idênticos.

## Arquivos

Ficam em `data/ficticios/` (fora do Git): um `.jsonl` por entidade e o `manifesto.json`, com parâmetros, contagens e SHA-256. Para ler: `pandas.read_json("data/ficticios/solicitacoes.jsonl", lines=True)`.

Nos testes, gere direto em memória: `gerar(Parametros(data_referencia=date(2026, 12, 12)))`, de `seplag_ia.dados.ficticios`.

## Como reconhecer um dado fictício

| Dado | Marca |
|---|---|
| CPF | Dígitos verificadores válidos e início `999`. Não há garantia de que o número não exista: não o consulte em serviço externo |
| Nome, descrição da solicitação, respostas do assistente e títulos | `[FICTÍCIO]` |
| E-mail e links | Domínio `ficticio.invalid`, que nunca recebe mensagem |
| Telefone | DDD `00`, que não existe |
| Execuções da IA (só no banco) | `correlation_id` com início `ficticio:` |

**Sem marca própria:** perguntas do usuário, justificativas, motivos do histórico, pendências e protocolos. Eles só se reconhecem pelo usuário ou pela solicitação a que pertencem. Cuidado com telas e tabelas que os mostram sozinhos, como a T4 (perguntas sem resposta): ali parecem dados reais.

As distribuições (demanda por dia e hora, serviços, prazos, reprovações) são hipóteses nossas, em `src/seplag_ia/dados/ficticios/parametros.py`. Não vêm de estatística da SEPLAG. Feriados não são considerados.

## Números do lote padrão

Com `--data-referencia 2026-12-12`:

| Indicador | Valor |
|---|---|
| Solicitações por serviço | SEP07 150, SEP09 131, SEP06 105, SEP01 64 |
| Solicitações por situação | 373 respondidas, 16 aguardando revisão, 12 aguardando complementação, 1 em correção, 1 em processamento, 28 canceladas por decurso, 19 canceladas |
| Decisões de revisão | 373 aprovações, 48 reprovações, 61 pedidos de correção |
| Revisões dentro do SLA | 87% |
| Tempo até a resposta | mediana de 92 h, p90 de 243 h |

- **Serviços:** só SEP01, SEP06, SEP07 e SEP09 geram solicitação, como em `aceita_solicitacao_formal` no catálogo (#12). Os demais aparecem só nas conversas.
- **SLA (hipótese):** 5 dias úteis a partir do recebimento, com nova contagem quando o solicitante complementa o pedido.
- **Lotes pequenos:** podem não ter todas as situações. Com poucas dezenas de solicitações, a fila de revisão pode ficar vazia.

## Carga no banco

- Exige as migrações base da #11, `DATABASE_URL` no ambiente, banco local e `AMBIENTE` `desenvolvimento` ou `teste`.
- Não use com um túnel aberto em localhost para um banco remoto: a carga o trataria como local.
- Não rode a rotina diária (job) em banco com dados fictícios: ela pode criar notificações e reprocessar os pedidos.
- Repetir o mesmo lote não altera nada. Parâmetros diferentes somam outro lote; para trocar, use um banco novo.
- As contas entram como `pendente`, sem senha, e não permitem login. CPF, e-mail e telefone não são gravados: a cifra depende da #26. Telas que mostram o CPF mascarado não terão o que mostrar.
- O texto das mensagens e a descrição dos pedidos são fictícios e entram **sem cifra** nas colunas `conteudo_cifrado` e `descricao_cifrado`, com o prefixo `ficticio:sem-cifra:`. A forma de cifrar ainda depende do ADR de criptografia. Até lá, telas e API não conseguem decifrar essas linhas.
- `app.notificacao` e `audit.evento` ficam vazios: a primeira dispararia e-mails, a segunda não aceita exclusão.
- Use `app.historico_situacao.ocorrido_em` para as datas do andamento. `app.solicitacao.atualizado_em` mostra a hora da carga.
- O protocolo é numerado pelo banco. Ele só coincide com o dos arquivos se o banco não tinha solicitações.
- Anexos e relatórios gerenciais não são gerados.

### Custo da IA

A carga grava execuções em `audit.execucao_agente` e `audit.chamada_llm`. Nenhum modelo foi chamado: tokens e custo são inventados. Para somar só o custo real:

```sql
SELECT sum(l.custo_usd)
FROM audit.chamada_llm l
LEFT JOIN audit.execucao_agente e ON e.id = l.execucao_id
WHERE coalesce(e.correlation_id, '') NOT LIKE 'ficticio:%';
```

O valor completo é `ficticio:<lote_id>`, com o `lote_id` do `manifesto.json`.
