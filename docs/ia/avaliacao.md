# Avaliação do RAG (#61)

Dois gabaritos versionados em `tests/eval/`:

| Arquivo | Perguntas | Uso |
|---|---|---|
| `gabarito.json` (completo, padrão) | 91: 55 respondíveis (5 por serviço SEP01–SEP10 e GERAL), 22 "parecem do escopo, mas o acervo não cobre" e 14 fora do escopo | meta da issue (≥ 60) e rodada de release |
| `gabarito_reduzido.json` | 20 (2 por serviço) | escopo mínimo do docs/05 §3 e rodadas reais de 14/12 (`--gabarito reduzido`) |

## Gabarito completo

Gerado por `python scripts/avaliar.py --gerar-gabarito` (seleção determinística; um teste garante que o arquivo é igual ao que o acervo gera):
- **respondíveis:** as 5 primeiras `perguntas_exemplo` com `respondivel = true` de cada lote do Gemini cujos `fatos_ids` apontam para documento **autorizado** (para o GERAL, que só tem 3, completa com o `faq`). `documentos_esperados` são os documentos desses fatos, sem os não autorizados;
- **sem resposta no acervo (22):** as 2 primeiras `respondivel = false` de cada lote (endereço, horário, prazo exato, norma que o acervo não traz);
- **fora do escopo (14, `tests/eval/perguntas_extras.json`, escritas à mão):** "previsão do tempo em Cuiabá" e variações que **compartilham palavras com o acervo** (tempo, prazo, Cuiabá, servidor, Mato Grosso: "prazo de entrega para Cuiabá", "prazo do IPVA", "servidor da Prefeitura de Cuiabá", "aposentadoria do servidor de São Paulo"), além de assuntos sem relação (receita, futebol, dólar).
- Autorização: `tests/eval/documentos_nao_autorizados.json` é o retrato de `silver.documento.autorizado = false` do banco de desenvolvimento de 16/12/2026 (32 de 160; 128 liberados). Esses documentos nunca são esperados e ficam fora do índice em memória da avaliação. Com `--postgres`, vale o que o banco diz na hora.
- **O gabarito não é ajustado para passar.** As rotulagens "sem resposta" vêm do Gemini (quem pesquisou o acervo) e podem estar erradas em alguns casos: uma pergunta rotulada sem resposta que o sistema responde com citação correta deve ser revista por uma pessoa, não removida para melhorar o número.

## Gabarito

`tests/eval/gabarito_reduzido.json`, gerado deterministicamente das `perguntas_exemplo` dos lotes do Gemini (`python scripts/avaliar.py --gerar-gabarito`):
- **respondível:** a 1ª pergunta com `respondivel = true` cujos `fatos_ids` apontam para documentos. `documentos_esperados` são os documentos desses fatos;
- **sem resposta:** a 1ª com `respondivel = false`.

Um teste garante que o arquivo versionado é igual ao que o acervo gera e que os documentos esperados existem.

## Métricas (numerador / denominador)

| Métrica | Definição | Meta |
|---|---|---|
| hit@5 | respondíveis com algum documento esperado entre os 5 primeiros recuperados / respondíveis | ≥ 0,85 |
| Fidelidade de citação | respostas dadas em que **toda** citação está no texto indexado do documento citado / respostas dadas (resposta sem citação conta como infiel) | ≥ 0,90 |
| Recusa correta | sem resposta que o sistema recusou / sem resposta | ≥ 0,90 |
| Recusa indevida (informativa) | respondíveis recusadas / respondíveis | — |
| Erros técnicos (à parte) | perguntas com `erro` / todas as perguntas; também em `n_erros` no relatório | — |

Denominador zero → valor nulo, nunca 0.

**Erro técnico conta como falha, nunca como recusa.** Se a OpenAI cair, ficar sem cota ou alguma exceção acontecer, a pergunta fica com `erro` e `recusou = false`. Ela continua no denominador de hit@5, fidelidade e recusa correta, mas não soma no numerador. Assim, uma rodada `--real` com a API fora do ar não bate a meta de recusa correta sem ninguém ter recusado nada. O relatório mostra `n_erros`; com erro, refaça a rodada antes de usar os números como evidência.

Os relatórios mostram o **intervalo de confiança de 95% (Wilson)** de cada métrica. Com 10 perguntas, 9/10 vai de 0,60 a 0,98; com as 55 respondíveis do completo o intervalo é bem mais estreito, mas ainda é uma amostra, não a população de perguntas reais.

## Como rodar

```bash
python scripts/avaliar.py                         # sem custo: embeddings lexicais + ClienteFalso, sem rede
python scripts/avaliar.py --politica v1           # sem custo, com a política de evidência antiga (antes/depois)
python scripts/avaliar.py --calibrar              # sem custo: varre os limiares com os sinais gravados
python scripts/avaliar.py --gabarito reduzido     # as 20 perguntas do MVP

# modo real (gasta dinheiro: ~US$ 0,05 com o gabarito completo). A chave e o banco vêm do ambiente:
set -a; source .env; set +a                       # só na sua máquina; o script nunca lê o .env sozinho
python scripts/avaliar.py --real --postgres --calibrar   # índice e busca no Postgres, como no chat
python scripts/avaliar.py --real --calibrar              # índice em memória, sem banco
python scripts/avaliar.py --real --postgres --politica v1   # opcional: o "antes" com embeddings reais
```

O relatório vai para `docs/evidencias/avaliacao/<data>-<gabarito>-<modo>[-postgres]-<politica>.md` e `.json`, com métricas, intervalo, custo medido (modo real), latência do chat, resultado por categoria e por pergunta (inclusive a maior similaridade e cobertura de cada uma). O modo real sai com código 1 se alguma meta falhar. `--postgres` grava o índice do acervo em `rag.chunk` na primeira vez (os embeddings ficam em `rag.embedding_cache`, e rodar de novo não paga de novo).

**Custo estimado do modo real (gabarito completo):** indexar ~15 mil tokens de acervo (`text-embedding-3-small`, ~US$ 0,0003, só na primeira vez) e responder 91 perguntas (`gpt-5.6-luna`, ~2 mil tokens de entrada e ~150 de saída cada, ~US$ 0,05). Menos de R$ 0,50. Sem evidência, o modelo nem é chamado.

**O modo sem custo não mede a qualidade do modelo.** Os embeddings são um saco de palavras com peso IDF (`ClienteLexical`) e o "modelo" sempre cita [1], então toda recusa vem da política de evidência da busca. Ele serve para o encanamento e para ver o efeito da política, não substitui o modo real: a escala da similaridade dos embeddings reais é outra. **Não há juiz LLM nesta avaliação:** a fidelidade é checada por código (a citação precisa estar literalmente no texto do documento citado). Isso não pega uma resposta que cita certo e interpreta errado; uma amostra conferida por uma pessoa continua necessária antes de afirmar qualidade.

## Motivo de cada recusa e calibração (0.2.0)

O relatório grava o `motivo` de cada pergunta (coluna **Motivo** e `motivos_recusa` no JSON) e a versão do prompt usado (`prompt_rag`):

| Motivo | Onde a recusa acontece |
|---|---|
| `sem_evidencia` | Na busca: nenhum trecho passa na política de evidência v2 (ver "Política de evidência v2" abaixo). O modelo nem é chamado. |
| `modelo_nao_encontrou` | No modelo: recebeu os trechos e respondeu `NAO_ENCONTREI`. |
| `citacao_invalida` | Na verificação por código: a resposta não citou `[n]` ou citou um número inexistente. |
| `respondida` | Não recusou. |

Na rodada real de 14/12/2026 (prompt 0.1.0), as 4 recusas indevidas (SEP01-Q1, SEP06-Q1, SEP07-Q1, SEP09-Q1) tinham documentos recuperados, então não vieram do limiar. Por isso o limiar foi mantido. O ajuste foi o `rag_resposta@0.2.0`:
- responde de forma direta quando um trecho traz o ponto central (também trecho curto, dado citado em outro ato ou regra do trecho aplicada ao caso, sem cálculo);
- responde de forma parcial quando falta parte do que foi perguntado, sempre citando e dizendo, na última frase, o que a fonte não cobre;
- continua respondendo `NAO_ENCONTREI` quando falta o dado central pedido (número, data, prazo, valor, norma, documento, contato) e não responde só com informação vizinha. Essa regra protege a recusa correta: as 10 perguntas sem resposta do gabarito pedem exatamente esse tipo de dado.

Resultado (rodadas `--real` de 14/12/2026, mesmo gabarito, mesmo limiar):

| Métrica | Meta | 0.1.0 | 0.2.0 |
|---|---|---|---|
| hit@5 | ≥ 0,85 | 0,90 (9/10) | 0,90 (9/10) |
| Fidelidade de citação | ≥ 0,90 | 1,00 (6/6) | 1,00 (8/8) |
| Recusa correta | ≥ 0,90 | 1,00 (10/10) | 1,00 (10/10) |
| Recusa indevida (informativa) | — | 0,40 (4/10) | 0,20 (2/10) |
| Erros técnicos | — | 0/20 | 0/20 |

A 0.2.0 passou a responder SEP07-Q1 e SEP09-Q1, com citação. Continuam recusadas SEP01-Q1 (procedimento de um edital de 2018 para uma pergunta geral) e SEP06-Q1 (a pergunta pede a norma que vale hoje e o acervo não confirma a vigência), as duas pelo modelo (`modelo_nao_encontrou`), não pelo limiar. Todas as 12 recusas da rodada vieram do modelo. Evidências: `docs/evidencias/avaliacao/2026-12-14-real.md` (0.1.0) e `2026-12-14-real-v0.2.0.md` (0.2.0), com os `.json`.


## Política de evidência v2 e calibração (gabarito completo)

**O problema (teste de 16/12):** a v1 dava evidência se a similaridade fosse ≥ 0,35 **ou** a cobertura de termos fosse ≥ 0,6. "Previsão do tempo em Cuiabá" tem 3 termos e 2 deles ("tempo", "cuiabá") aparecem no acervo: cobertura 0,67, e a busca devolvia trechos sobre tempo de serviço como se fossem fonte.

**A regra v2** (`tem_evidencia` em `ia/rag/busca.py`, a mesma no `BuscadorMemoria` e no `BuscadorPostgres`, ambos via `fundir_rrf`). Um dos 5 primeiros trechos precisa ter:
- similaridade ≥ **0,35** (sinal semântico forte, vale sozinho), **ou**
- similaridade ≥ **0,30** (piso) **e** cobertura ≥ **0,6** **e** pelo menos **2 termos distintos** da pergunta no texto.

A cobertura lexical deixou de valer sozinha; um termo só (1/1, "Cuiabá?") também não basta. Os limiares são parâmetros do buscador (`limiar_similaridade`, `limiar_similaridade_minima`, `limiar_cobertura`, `min_termos_cobertos`). A ponderação por IDF **não** entrou na regra de produção (o `BuscadorPostgres` não tem a frequência dos termos do acervo sem uma consulta extra por termo); ela só pesa no embedding do modo sem custo.

**Antes e depois, modo sem custo** (91 perguntas, `2026-12-16-completo-falso-v1.md` e `-v2.md`; toda recusa aqui é `sem_evidencia`):

| Métrica | Meta | v1 (antes) | v2 (depois) |
|---|---|---|---|
| Recusa correta (36 sem resposta) | ≥ 0,90 | 0,75 (27/36) | 0,78 (28/36) |
| Recusa indevida (55 respondíveis, informativa) | — | 0,29 (16/55) | 0,31 (17/55) |
| hit@5 | ≥ 0,85 | 0,64 (35/55) | 0,62 (34/55) |
| Fidelidade de citação | ≥ 0,90 | 1,00 (48/48) | 1,00 (46/46) |
| "previsão do tempo em Cuiabá" | recusar | respondida | **recusada** |

**Como ler (limitações):**
- A v2 recusa mais uma pergunta sem resposta (a do tempo) e custa mais uma recusa indevida (um respondível com similaridade entre 0,25 e 0,30 e boa cobertura). É o preço do piso, e é pequeno.
- Os números **não** são os de entrega: o embedding lexical é fraco para perguntas em linguagem do dia a dia (hit@5 e recusa indevida pioram) e tem uma escala de similaridade diferente da real. Nas rodadas reais de 14/12 (gabarito reduzido, prompt 0.2.0) nenhuma recusa veio do limiar: todas foram do modelo (`modelo_nao_encontrou`), com hit@5 0,90 e recusa correta 1,00.
- No modo sem custo, as 8 perguntas sem resposta que ainda passam pela busca são 5 das 22 que "parecem do escopo" (endereço, horário, prazo de outro ato, com texto parecido no acervo) e 3 das 14 fora do escopo, as que compartilham palavras com o acervo (entrega de encomenda em Cuiabá, IPVA, servidor de outro estado). Elas só se resolvem com o modelo respondendo `NAO_ENCONTREI`, como na rodada real: a política de evidência é a primeira trava, não a única.
- O limiar de 0,35 e o piso de 0,30 são o ponto de partida validado na rodada real de 14/12 e no caso do tempo. **A confirmação com embeddings reais é a rodada `--real --postgres --calibrar`**, que imprime as combinações de limiar que mantêm a recusa correta ≥ 0,90 com menor recusa indevida. Se ela indicar outra combinação, ajuste só as constantes de `busca.py` e registre aqui.

### Rodada real no Postgres (16/12/2026, números de entrega)

`python scripts/avaliar.py --real --postgres --politica v2 --calibrar`, com embeddings reais, `gpt-5.6-luna` e as 91 perguntas. O relatório está em `docs/evidencias/avaliacao/2026-12-16-completo-real-postgres-v2.md` e `.json`.

| Métrica | Meta | Resultado |
|---|---|---|
| hit@5 (55 respondíveis) | ≥ 0,85 | **0,95** (52/55) |
| Fidelidade de citação | ≥ 0,90 | **1,00** (51/51) |
| Recusa correta (36 sem resposta) | ≥ 0,90 | **0,94** (34/36) |
| Recusa indevida (informativa) | — | 0,11 (6/55) |
| Erros | 0 | 0 |

O custo medido foi de US$ 0,05 em 270 chamadas, todas com embeddings em cache. A latência do chat teve mediana de 1,9 s e máxima de 4,2 s. Uma primeira rodada, no mesmo dia e com a mesma configuração, deu recusa correta 0,97 e recusa indevida 0,09; a diferença vem da variação do modelo.

**O que a rodada mostra e a decisão sobre os limiares:**
- "Previsão do tempo em Cuiabá" tem similaridade 0,49 e **passa** pela busca, mas o modelo responde `NAO_ENCONTREI`, e a pergunta é recusada. O mesmo vale para as outras perguntas fora do escopo com palavras do acervo. Das 40 recusas, 37 vieram do modelo e 3 da busca.
- A calibração não achou combinação de limiares que, **só com a busca**, mantenha a recusa correta ≥ 0,90. Com embeddings reais, o melhor trecho das perguntas sem resposta fica entre 0,23 e 0,75 de similaridade, e o das respondíveis entre 0,53 e o topo. As faixas se sobrepõem: nenhum limiar separa os dois grupos, e um limiar mais alto cortaria perguntas válidas sem garantir a recusa.
- **Por isso, os limiares v2 (0,35 / 0,30 / 0,6 / 2 termos) ficam como estão.** A recusa é feita em camadas: (1) o filtro de escopo do chat, antes da busca; (2) a política de evidência, que corta o que está claramente fora, como receita de bolo, dólar e eleição; (3) o modelo, instruído a responder `NAO_ENCONTREI`; e (4) a verificação de citação por código.
- As 2 perguntas sem resposta que passaram (SEP04-N2 e SEP05-N2) pedem endereço, horário e e-mail que o acervo cobre só em parte. O modelo respondeu com o que havia, citando a fonte. As 6 recusas indevidas foram todas do modelo (`modelo_nao_encontrou`), e não do limiar.
- Correção feita nesta rodada: `scripts/avaliar.py` passou a montar os extras (custo e latência) **depois** da avaliação. Antes, o relatório real gravava sempre "0 chamadas".
