# Dados fictícios

`scripts/gerar_dados_ficticios.py` cria usuários, conversas e solicitações inventados para o dashboard e os testes.

```bash
python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-12              # só arquivos
python scripts/gerar_dados_ficticios.py --data-referencia 2026-12-12 --carregar   # arquivos e banco local
```

O padrão é 90 dias, 150 solicitantes, 450 solicitações e 900 conversas, com seed 43. O último dia com dados é a véspera da data de referência, que vai de 2003-01-01 a 2100-01-01. Os mesmos parâmetros e o mesmo catálogo (`config/dominio/servicos.json`) geram arquivos idênticos.

## Arquivos

Ficam em `data/ficticios/` (fora do Git): um `.jsonl` por entidade e o `manifesto.json`, com parâmetros, contagens e SHA-256. Para ler: `pandas.read_json("data/ficticios/solicitacoes.jsonl", lines=True)`.

Nos testes, gere direto em memória: `gerar(Parametros(data_referencia=date(2026, 12, 12)))`, de `seplag_ia.dados.ficticios`.

## Como reconhecer um dado fictício

| Dado | Marca |
|---|---|
| CPF (só nos arquivos) | Dígitos verificadores válidos e início `999`. `eh_cpf_ficticio()`, de `seplag_ia.dados.ficticios.cpf`, reconhece um CPF gerado |
| Nome, títulos, perguntas e respostas do chat, descrição da solicitação, pendências e mensagens de complementação | `[FICTÍCIO]` |
| E-mail e links | Domínio `ficticio.invalid`, que nunca recebe mensagem |
| Telefone | DDD `00`, que não existe |
| Execuções da IA (só no banco) | `correlation_id` com início `ficticio:` |

**CPF:** não existe faixa de CPF reservada para testes, então um número gerado pode ser de alguém. O que protege não é o início `999`: é o CPF nunca ir ao banco nem ao LLM e nunca ser combinado com dado real. Não o consulte em serviço externo.

**Sem marca própria:** justificativas da revisão, a maioria dos motivos do histórico e os protocolos. Eles só se reconhecem pela solicitação a que pertencem.

As distribuições (demanda por dia e hora, serviços, tempos de resposta, reprovações) são hipóteses nossas, em `src/seplag_ia/dados/ficticios/parametros.py`. Não vêm de estatística da SEPLAG. Feriados não são considerados.

## Números do lote padrão

Com `--data-referencia 2026-12-12`:

| Indicador | Valor |
|---|---|
| Solicitações por serviço | SEP07 154, SEP09 120, SEP06 113, SEP01 63 |
| Solicitações por situação | 370 respondidas, 21 aguardando revisão, 10 aguardando complementação, 1 em correção, 1 em processamento, 1 recebida, 29 canceladas por decurso, 17 canceladas |
| Decisões de revisão | 370 aprovações, 57 reprovações, 51 pedidos de correção |
| Pedidos de complementação | 129 |
| Revisões dentro do SLA | 87% |
| Tempo até a resposta | mediana de 92 h, p90 de 285 h |

- **Serviços e prazos** vêm do catálogo (`config/dominio/servicos.json`). Só os serviços com `aceita_solicitacao_formal` geram solicitação: hoje, SEP01, SEP06, SEP07 e SEP09. Os demais aparecem só nas conversas. Se o catálogo mudar, o lote muda e ganha outro `lote_id`.
- **Prazo de complementação:** sem fonte no catálogo, a pendência leva `prazo_interno_simulacao: true` e `fonte_prazo: null` (RN02).
- **SLA:** conta do recebimento e recomeça quando o solicitante complementa o pedido. O recomeço é hipótese nossa.
- **Lotes pequenos:** podem não ter todas as situações. Com poucas dezenas de solicitações, a fila de revisão pode ficar vazia.

## Carga no banco

- Exige as migrações base da #11, `DATABASE_URL` no ambiente, banco local e `AMBIENTE` `desenvolvimento` ou `teste`.
- Não use com um túnel aberto em localhost para um banco remoto: a carga o trataria como local.
- Não rode a rotina diária (job) em banco com dados fictícios: ela pode criar notificações e reprocessar os pedidos.
- Repetir o mesmo lote não altera nada. Parâmetros diferentes somam outro lote; para trocar, use um banco novo.
- As contas entram como `pendente`, sem senha, e não permitem login. CPF, e-mail e telefone não são gravados: a cifra depende da #26. Telas que mostram o CPF mascarado não terão o que mostrar.
- Títulos, mensagens, descrições e complementações são fictícios e entram com o cifrador de teste da API (`CifradorDeTeste`), que não dá sigilo. Assim as telas e a API conseguem lê-los (#235). Um banco carregado antes dessa correção precisa ser recriado: repetir o mesmo lote não altera nada. Quando a #37 trouxer o cifrador definitivo, a carga deve passar a usá-lo.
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
