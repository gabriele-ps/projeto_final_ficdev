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

## Carga no banco

- Exige as migrações base da #11, `DATABASE_URL` no ambiente, banco local e `AMBIENTE` `desenvolvimento` ou `teste`.
- Repetir o mesmo lote não altera nada. Parâmetros diferentes somam outro lote; para trocar, use um banco novo.
- As contas entram como `pendente`, sem senha, e não permitem login. CPF, e-mail e telefone não são gravados: a cifra depende da #26. Telas que mostram o CPF mascarado não terão o que mostrar.
- `app.notificacao` e `audit.evento` ficam vazios: a primeira dispararia e-mails, a segunda não aceita exclusão.
- Use `app.historico_situacao.ocorrido_em` para as datas do andamento. `app.solicitacao.atualizado_em` mostra a hora da carga.
- Anexos e relatórios gerenciais não são gerados.
