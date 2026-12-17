# Acervo: ingestão, leitura e curadoria

Guia do pipeline que transforma os JSON do Gemini em texto por página no banco (#42). Fluxo geral: [`docs/02`](../02-arquitetura-e-fluxogramas.md) §12 e §13. Regras do acervo: [`docs/01`](../01-requisitos-e-regras.md) §9, RF05 e RF24. Tabelas e colunas: migração `db/migrations/V202612122000__dados_acervo.sql`.

Etapas, em ordem: validação, download, extração, carga, verificação dos trechos. Cada item que falha vai para a quarentena e os demais seguem.

## Como indexar o acervo?

Indexar é deixar um documento pronto para o assistente pesquisar e citar. São sete passos:

| Passo | Quem faz | Como | Situação em 15/12/2026 |
|---|---|---|---|
| 1. Pesquisar as fontes e salvar o lote | Pessoa, com o Gemini | Item 1 abaixo | 11 lotes entregues (#130); a curadoria continua na #14 |
| 2. Validar o lote | `validar_acervo.py` | Item 2 | Pronto |
| 3. Preparar o banco | `migrate.py` | Item 3 | Pronto |
| 4. Baixar, extrair o texto e conferir os trechos | `ingerir_acervo.py` | Item 4 | Pronto |
| 5. Tratar o que falhou | Squad Dados e curador | [Quarentena](#o-que-fazer-com-a-quarentena) | Pronto |
| 6. Autorizar cada documento | Curador | [Autorização](#como-autorizar-um-documento) | O banco está pronto; a rota da API e a tela ficaram fora do MVP (#78). Na demonstração, a autorização é [em lote](#autorização-em-lote-para-a-demonstração) |
| 7. Dividir em trechos e gerar os vetores da busca | Squad IA | [Gravar e buscar no índice](#como-gravar-e-buscar-no-índice-rag) | Pronto: a API indexa em `rag.chunk` e busca em `rag.chunk_ativo` (#282) |

Com banco, o assistente usa o resultado dos passos 3 a 6 (#282): a API grava em `rag.chunk` os trechos literais dos lotes do Gemini, presos à versão ativa de cada documento, e a busca só vê o que o curador autorizou. Ligar o texto integral do banco à busca fica para depois da entrega ([relatório técnico](../relatorio-tecnico.md), §4.2). Os itens abaixo detalham os passos 1 a 4.

1. Salve o JSON do Gemini em `data/acervo/gemini/<LOTE>.json` (ex.: `SEP03.json`). O prompt está em [`docs/prompts/gemini-pesquisa-fontes.md`](../prompts/gemini-pesquisa-fontes.md).
2. Valide:

   ```bash
   python scripts/validar_acervo.py                                 # todos os lotes
   python scripts/validar_acervo.py data/acervo/gemini/SEP03.json   # só um
   ```

3. Suba o banco, defina `DATABASE_URL` e aplique as migrações. Nunca copie a URL para logs ou issues. O `ingerir_acervo.py` só lê a variável do ambiente, não do `.env`. No Neon, use a URL direta (sem `-pooler`), porque a trava contra execuções simultâneas é de sessão.

   ```bash
   docker compose -f infra/docker-compose.yml up -d --wait db
   python scripts/migrate.py
   ```

4. Ingira:

   ```bash
   python scripts/ingerir_acervo.py                                  # todos os lotes da pasta
   python scripts/ingerir_acervo.py data/acervo/gemini/SEP03.json    # só os informados
   ```

Rodar de novo é seguro: lote com o mesmo SHA-256 não é gravado outra vez, e arquivo com o mesmo conteúdo reaproveita a linha do acervo em `bronze.arquivo`. Um anexo igual fica em outra linha.

**Cuidado com lote incompleto:** o arquivo `<LOTE>.json` vale como a lista completa daquele lote. O documento que sair dele continua no banco, mas perde a autorização; o fato que sair volta a "não verificado". Se o documento voltar ao lote, o curador precisa autorizar de novo. Depois de trocar um lote, confira `documentos_ausentes` e `fatos_ausentes` no `resumo`. Apagar o arquivo inteiro não muda nada no banco.

| Saída | Significado |
|---|---|
| `0` | Execução concluída, sem pendências |
| `1` | Concluída com pendências na quarentena, erro durante a execução, ou outra execução em andamento |
| `2` | Uso incorreto (argumentos) ou ambiente (`DATABASE_URL` ausente, arquivo inexistente, banco inacessível ou migração não aplicada) |

**Confira antes de autorizar:** a saída deve ser `0`. Se for `1`, veja o `status` da execução: só siga com `concluida_com_pendencias` e cada pendência da quarentena entendida. Se for `erro`, ou se outra execução estava em andamento, resolva e rode de novo. Depois da autorização, rode a [consulta de leitura](#como-o-squad-ia-lê-o-texto) sem a linha do filtro por serviço: ela deve devolver as páginas do documento. Se ele não aparecer, não está pronto para a busca.

O resultado fica em `silver.execucao_pipeline` (`status`: `concluida`, `concluida_com_pendencias` ou `erro`; contagens em `resumo`). O `id` da execução aparece como `id_execucao` nas demais tabelas.

## Como o Squad IA lê o texto?

O chunking (#52) parte de `silver.documento_pagina`. Esta consulta traz as páginas da **versão ativa** de documentos **autorizados**, com os metadados para filtro e citação:

```sql
SELECT
    d.id AS documento_id, d.titulo, d.orgao, d.tipo, d.numero_ato,
    d.url, d.url_arquivo, d.data_acesso, d.data_publicacao, d.versao_informada,
    d.situacao, d.vigencia_inicio, d.vigencia_fim, d.servicos, d.confiabilidade,
    (d.situacao = 'revogado') AS exige_aviso_revogado,
    v.id AS versao_id, v.versao, a.sha256 AS arquivo_sha256,
    p.numero AS pagina, p.metodo, p.texto
FROM silver.documento d
JOIN silver.documento_versao v ON v.documento_id = d.id AND v.ativa AND v.status_extracao = 'extraido'
JOIN bronze.arquivo a ON a.id = v.arquivo_id
JOIN silver.documento_pagina p ON p.versao_id = v.id
WHERE d.autorizado
  AND d.versao_autorizada_id = v.id      -- só a versão que o curador leu
  AND d.servicos && ARRAY['SEP07']      -- filtro opcional por serviço: SEP01 a SEP10 ou GERAL
ORDER BY d.id, p.numero;
```

Pontos de atenção:

- **Citação (regra 4 do `CONTRIBUTING.md`):** use `titulo`, `numero_ato`, `pagina`, `url` e `data_acesso`. A página é a de `documento_pagina.numero`; formatos sem página usam 1 e planilhas, uma página por aba.
- **Texto:** vem com as quebras de linha preservadas, para o chunker reconhecer artigos, parágrafos e incisos. Não normalize antes de guardar o chunk.
- **Revogado (RN07):** a consulta devolve documento `revogado` de propósito, com `exige_aviso_revogado = true`. Quem monta a resposta deve exibir "norma revogada — contexto histórico" e nunca usá-lo para fundamentar procedimento atual. Se preferir não indexar, filtre `d.situacao <> 'revogado'`.
- **Vigência:** `vigencia_inicio` e `vigencia_fim` podem ser nulos; trate nulo como desconhecido, não como vigente.
- **Sem texto:** versões com `status_extracao <> 'extraido'` não entram (ver Limitações).

### Como detectar versão nova para reindexar?

Muda o conteúdo do arquivo, muda a versão (página HTML só ganha versão se o texto extraído mudar, porque portais trocam o código a cada acesso): a versão anterior fica com `ativa = false` e só uma é ativa por documento. Guarde no `rag.chunk` o `versao_id` usado no chunking e compare com a consulta abaixo. Diferença significa reindexar; o chunk da versão anterior fica inativo (docs/02 §13).

```sql
SELECT d.id AS documento_id, v.id AS versao_id, v.versao, a.sha256 AS arquivo_sha256
FROM silver.documento d
JOIN silver.documento_versao v ON v.documento_id = d.id AND v.ativa AND v.status_extracao = 'extraido'
JOIN bronze.arquivo a ON a.id = v.arquivo_id
WHERE d.autorizado AND d.versao_autorizada_id = v.id
ORDER BY d.id;
```

Mudança de `autorizado`, de vigência ou de título não pede reindexação: a view `rag.chunk_ativo` lê esses dados do documento na hora.

Consultas testadas em banco descartável, com as migrações aplicadas e dados fictícios. A consulta de leitura devolveu as páginas dos dois documentos fictícios autorizados (um deles revogado) e zero linhas antes da autorização.

## Como gravar e buscar no índice (`rag`)?

`rag.chunk` guarda o trecho, o vetor e o índice de texto. Título, URL, serviços, vigência e autorização ficam em `silver.documento`, e a view **`rag.chunk_ativo`** junta tudo. Busque sempre por ela.

**Gravar** (uma transação por documento; o papel `seplag_app` não altera o texto nem apaga):

```sql
UPDATE rag.chunk SET ativo = false WHERE documento_id = :documento_id AND ativo;
INSERT INTO rag.chunk (chunk_id, documento_id, versao_id, ordem, secao, pagina, texto, tokens_estimados, sha256,
    sha256_documento, versao_chunker, modelo_embedding, embedding)
VALUES (:chunk_id, :documento_id, :versao_id, :ordem, :secao, :pagina, :texto, :tokens_estimados, :sha256,
    :sha256_documento, :versao_chunker, :modelo, :vetor);
```

- A chave da versão indexada é `(versao_id, sha256_documento, versao_chunker, modelo_embedding)` de qualquer trecho ativo do documento. Não deixe o `versao_id` de fora: um PDF republicado com o mesmo texto ganha versão nova, e os trechos presos à antiga somem da busca sem erro. Nesse caso os vetores vêm do cache, sem custo.
- `chunk_id` se repete entre a versão antiga e a nova. A chave da tabela é `id`.
- `versao_id` é obrigatório: é a versão do arquivo de onde saiu o texto. Trecho de versão antiga ou não autorizada fica fora da busca sozinho.
- **Não indexe direto os trechos de `data/acervo/gemini`:** parte deles não foi encontrada no documento oficial. Use o texto de `silver.documento_pagina` (consulta acima) ou, se preferir os trechos curtos, só os de `silver.fato` com `verificado`, com o `versao_id` do próprio fato.
- `rag.embedding_cache` guarda os vetores por texto e modelo: use `ON CONFLICT DO NOTHING`. Nunca grave ali a pergunta do usuário.

**Buscar** (as duas listas da busca híbrida):

```sql
-- Na mesma transação da busca por vetor:
SET LOCAL hnsw.iterative_scan = strict_order;
SELECT chunk_id, 1 - (embedding <=> :vetor) AS similaridade FROM rag.chunk_ativo
WHERE autorizado AND NOT revogado AND modelo_embedding = :modelo AND servicos @> ARRAY['SEP07']
ORDER BY embedding <=> :vetor LIMIT 20;

SELECT chunk_id, ts_rank_cd(tsv, q) AS pontos
FROM rag.chunk_ativo, websearch_to_tsquery('portuguese', public.unaccent(:pergunta)) q
WHERE tsv @@ q AND autorizado AND NOT revogado AND modelo_embedding = :modelo AND servicos @> ARRAY['SEP07']
ORDER BY pontos DESC LIMIT 20;
```

- **O filtro `autorizado` é obrigatório:** a view também mostra o que o curador ainda não liberou.
- **Sem `hnsw.iterative_scan`, a busca por vetor pode voltar vazia com resposta existente:** o índice olha só os 40 vizinhos mais próximos e filtra depois.
- `websearch_to_tsquery` exige **todas** as palavras da pergunta. Para aceitar parte delas, junte os termos com `or`.

## Como o pipeline confere os trechos do Gemini?

Cada fato traz um `trecho_literal`. A função `silver.conferir_trecho(trecho, texto)` compara o trecho com o texto das páginas da versão ativa, ignorando maiúsculas, acentos e pontuação, e junta palavras hifenizadas na quebra de linha. Ela devolve:

- `similaridade`, de 0 a 1 (`pg_trgm`, melhor ponto do texto);
- `numeros_conferem`, que diz se cada número do trecho aparece no texto com a palavra seguinte.

Cada página é conferida sozinha e também junto com a vizinha, para achar trechos que atravessam a quebra de página.

O fato fica `verificado = true` só se **semelhança >= 0,8 e `numeros_conferem`**. O banco recusa `verificado` com semelhança menor (`ck_fato_verificado`).

**Por que a regra dos números?** Trocar um número quase não muda a semelhança. Exemplo fictício, no texto "O prazo para recurso e de 30 dias corridos, contados da ciencia.":

| Trecho | Semelhança | Números conferem |
|---|---|---|
| "O prazo para recurso e de 30 dias corridos" | 1,000 | sim |
| "O prazo para recurso e de 20 dias corridos" | 0,864 | **não** |

Só pela semelhança, "20 dias" passaria. Com a regra, o fato de valor trocado vai para a quarentena (etapa `verificacao`) e o curador decide. Prazos e valores são exatamente o que o chatbot repete ao cidadão.

**Limite da regra:** o número é procurado na página inteira. Um trecho errado ainda passa se o mesmo número, seguido da mesma palavra, aparecer em outro ponto da página. Também passam, com semelhança acima de 0,8: uma negação perdida ("é permitido" onde a norma diz "não é permitido"), uma palavra trocada ("vedado" por "permitido") e número por extenso ("vinte dias" por "trinta dias"). `verificado` ajuda o curador, não substitui a leitura dele.

## Como autorizar um documento?

O pipeline **nunca autoriza**: todo documento entra com `autorizado = false`, e volta para `false` quando ganha versão nova, quando uma versão antiga volta a valer, quando um `aguarda_ocr` passa a ter texto, quando muda o que o chatbot cita ou a vigência (título, órgão, tipo, número do ato, links, situação, datas de vigência, atos que alteraram, serviços, confiabilidade) ou quando sai do lote. Só o curador (RF24, #78) muda para `true`, pela tela de curadoria. A constraint `ck_documento_autorizacao` exige junto `autorizado_por`, `autorizado_em` e `versao_autorizada_id`:

```sql
UPDATE silver.documento
   SET autorizado = true,
       autorizado_por = :id_do_curador,   -- app.usuario.id, vindo da sessão, nunca do formulário
       autorizado_em = now(),
       versao_autorizada_id = :versao_exibida          -- silver.documento_versao.id do texto que ele leu
 WHERE id = :documento_id
   AND versao_autorizada_id IS DISTINCT FROM :versao_exibida
   AND atualizado_em = :atualizado_em_exibido;        -- dos metadados que ele viu
```

Guarde `versao_exibida` e `atualizado_em_exibido` ao abrir a tela. Se o `UPDATE` não alterar nenhuma linha, o documento mudou enquanto o curador lia: recarregue e peça nova leitura. Se só a versão mudou, o `UPDATE` grava, mas a leitura do Squad IA ignora o documento até o curador autorizar a versão ativa.

Antes de autorizar, veja se há pendência de `download` para o documento: se o link mudou e o novo falhou, o texto guardado ainda é o do link antigo.

Para desautorizar, volte os quatro campos juntos:

```sql
UPDATE silver.documento
   SET autorizado = false, autorizado_por = NULL, autorizado_em = NULL,
       versao_autorizada_id = NULL
 WHERE id = :documento_id;
```

O papel `seplag_app`, usado pela API, pode ler o acervo e a quarentena e mudar só esses quatro campos. O pipeline roda com o dono do banco.

Registre as duas ações na auditoria (`audit.evento`, ver [`modelo-operacional.md`](modelo-operacional.md)) e dispare a reindexação depois.

### Autorização em lote para a demonstração

Sem a tela de curadoria, nenhum documento seria autorizado, e a cobertura do acervo ficaria em 0%. `python scripts/preparar_demo.py --autorizar-acervo` (#245) autoriza de uma vez, em nome de `equipe.demo`, que recebe o papel `curador_acervo`. **Não é curadoria: ninguém lê documento por documento.** Só roda em desenvolvimento, com banco local.

| Fica de fora | Documentos em 15/12/2026 |
|---|---:|
| Revogado | 4 |
| Sem versão ativa (o download falhou) | 8 |
| Com algum trecho não conferido na versão ativa, ou sem trecho | 19 |
| **Autorizados** | **129 de 160** |

Cada autorização gera um evento `acervo.fonte_autorizada` na auditoria. Rodar de novo só autoriza o que ainda falta, e nada é desautorizado. Por isso, a contagem dos que ficaram de fora pode incluir um documento autorizado antes, se um trecho dele mudou depois. O comando recusa rodar durante o `ingerir_acervo.py`. Se a carga retirar uma autorização porque o documento mudou, rodar com a opção o autoriza de novo.

Efeito no dashboard: a DQ03 (mesmo arquivo em documentos diferentes) passa a ter o que medir e mostra 40 casos em 129 (68,99% conformes). Em geral é a mesma lei em vários lotes, o que a regra já prevê.

## O que fazer com a quarentena?

`quarentena.registro` guarda o que o pipeline não aproveitou. A mesma falha soma no máximo uma vez por execução em `ocorrencias` (chave: etapa, referência e motivo), o problema que volta reabre o mesmo registro, e `resolvido_em` fica nulo enquanto ela existir.

```sql
-- Pendências
SELECT etapa, motivo, referencia, detalhe, ocorrencias, criado_em, atualizado_em
FROM quarentena.registro
WHERE resolvido_em IS NULL
ORDER BY etapa, referencia;

-- Resumo por etapa e motivo
SELECT etapa, motivo, count(*) AS itens
FROM quarentena.registro
WHERE resolvido_em IS NULL
GROUP BY etapa, motivo
ORDER BY etapa, motivo;
```

| Etapa | `referencia` | O que fazer |
|---|---|---|
| `validacao` | nome do arquivo do lote | Rode `scripts/validar_acervo.py` no arquivo, corrija o JSON e ingira de novo. |
| `download` | id do documento | Confira `url` e `url_arquivo` no navegador. Se mudou, corrija o JSON (versão nova do lote) e reingira. Se já havia versão ativa, ela continua em uso. Se a fonte saiu do ar antes do primeiro download, o documento fica sem texto: avise o Núcleo. |
| `extracao` | id do documento | Abra o arquivo original (`bronze.arquivo`) e veja se tem texto. Imagem sem texto vira `aguarda_ocr` (ver Limitações). Arquivo corrompido: troque a fonte. `pouco_texto`: a página só trouxe menu, formulário ou aviso. Abra no navegador e, se houver conteúdo, aponte `url_arquivo` para um PDF ou outra página oficial com o mesmo texto. |
| `verificacao` | id do fato | Compare `trecho_literal` com o texto da página (`documento_pagina`). Se o trecho está errado, corrija no JSON; se o documento mudou, o curador decide. O fato continua `verificado = false`. |

Os códigos de `motivo` são estáveis e ficam no código, não aqui. Consulte as docstrings de `src/seplag_ia/dados/pipelines/acervo/download.py` e `extracao.py`. A carga acrescenta `lote_invalido`, `erro_gravacao`, `erro_inesperado`, `trecho_nao_encontrado` e `numero_divergente`. O formato geral está em `ErroAcervo` (`modelos.py`). A coluna `detalhe` explica cada caso e nunca traz dado pessoal.

Quando o problema deixa de ocorrer em uma nova execução, o pipeline preenche `resolvido_em`. Não apague registros à mão.

## Limitações

- **Página que só carrega com JavaScript:** o pipeline lê o HTML sem executar scripts. Na primeira ingestão real, 16 páginas de `portal.mt.gov.br` renderam só o texto "Pular para o conteúdo principal", e entraram como `extraido`. Desde a correção da #42, páginas com menos de 100 letras e números vão para a quarentena (`pouco_texto`). Uma página com pouco mais que isso ainda passa: antes de autorizar, o curador deve abrir o texto guardado. Veja os números nas [evidências da #51](../evidencias/F4/51-documentacao-dados.md#acervo-real).
- **PDF digitalizado (sem texto):** a versão fica com `status_extracao = 'aguarda_ocr'` e não tem páginas. Ela não entra na leitura do Squad IA nem na verificação dos fatos, até existir o OCR do Squad IA (#56). Para listar:

  ```sql
  SELECT d.id, d.titulo, v.status_extracao
  FROM silver.documento d
  JOIN silver.documento_versao v ON v.documento_id = d.id AND v.ativa
  WHERE v.status_extracao <> 'extraido';
  ```

  Quando o OCR gravar as páginas, use `metodo = 'ocr'` e mude `status_extracao` para `extraido`. Na mesma transação, retire a autorização (`UPDATE` acima). Só então a próxima execução confere os fatos e resolve a pendência `sem_texto`.
- **HTML sem texto ou com menos de 100 letras e números:** é tratado como página de bloqueio, em manutenção ou montada por JavaScript, que o pipeline não executa. Vai para a quarentena e a versão anterior continua em uso. O original fica em `bronze.arquivo` para análise, uma cópia por conteúdo diferente.
- **Extrator melhorado:** versão já extraída não é relida quando o extrator muda; só quando o arquivo muda.
- **PDF digitalizado com carimbo em texto:** se o carimbo tiver 30 letras ou números, o arquivo passa como legível. O curador deve abrir o texto antes de autorizar.
- **PDF com fonte sem tabela de caracteres:** abre normal na tela, mas o texto não pode ser lido e o arquivo fica em `aguarda_ocr`. Aconteceu com o `SEP05-DOC-004`.
- **PDF só com a capa:** passa, porque a capa tem texto. Aconteceu com a cartilha que ocupava o `GERAL-DOC-011` até a curadoria da #14. O curador deve recusar.
- **JSON com HTML nos textos:** as tags e os códigos como `&ccedil;` são convertidos em texto (`json-texto@2`). Isso só acontece no texto que tem alguma tag comum, como `<p>` ou `<br>`; nos demais, nada muda, nem `a < b` nem `<protocolo>`.
- **PDF com parte das páginas em imagem:** só entram as páginas com texto, e a numeração pula as outras.
- **Numeração automática:** "Art. 1º" ou "I -" gerados por lista do Word, do ODT ou do HTML não estão no texto do arquivo e se perdem na extração.
- **Autorização é manual:** nada do que o pipeline faz libera documento para a busca.
- **Download depende da fonte:** o pipeline não contorna bloqueio, login ou captcha; esses casos vão para a quarentena.
