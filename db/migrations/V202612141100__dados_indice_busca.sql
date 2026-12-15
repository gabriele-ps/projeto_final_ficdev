-- Índice da busca do acervo: trechos com vetor e texto, e cache de embeddings (#152; RF05, docs/02 §12).

GRANT USAGE ON SCHEMA rag TO seplag_app;

CREATE FUNCTION rag.vetor_texto(p_texto text) RETURNS tsvector
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    -- unaccent não é IMMUTABLE porque o dicionário pode mudar. Aqui ele é fixo, e a coluna gerada exige IMMUTABLE.
    SELECT to_tsvector('pg_catalog.portuguese', public.unaccent('public.unaccent', p_texto));
$$;
COMMENT ON FUNCTION rag.vetor_texto(text) IS 'Texto sem acentos em tsvector de português. É o que a coluna tsv guarda';

CREATE TABLE rag.chunk (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    chunk_id         text NOT NULL,
    documento_id     text NOT NULL REFERENCES silver.documento,
    versao_id        uuid NOT NULL,
    ordem            integer NOT NULL CHECK (ordem BETWEEN 1 AND 9999),
    secao            text,
    pagina           integer CHECK (pagina >= 1),
    texto            text NOT NULL CHECK (texto ~ '\S'),
    tokens_estimados integer NOT NULL CHECK (tokens_estimados >= 1),
    sha256           text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    sha256_documento text NOT NULL CHECK (sha256_documento ~ '^[0-9a-f]{64}$'),
    versao_chunker   text NOT NULL,
    modelo_embedding text NOT NULL,
    embedding        public.vector(1536) NOT NULL,
    tsv              tsvector NOT NULL GENERATED ALWAYS AS (rag.vetor_texto(texto)) STORED,
    ativo            boolean NOT NULL DEFAULT true,
    criado_em        timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_chunk_id CHECK (chunk_id = documento_id || '-c' || lpad(ordem::text, 4, '0')),
    CONSTRAINT fk_chunk_versao FOREIGN KEY (documento_id, versao_id) REFERENCES silver.documento_versao (documento_id, id)
);
COMMENT ON TABLE rag.chunk IS
    'Trechos do acervo para a busca. Reindexar desativa os antigos e grava novos. Título, URL e autorização vêm de silver.documento';
COMMENT ON COLUMN rag.chunk.id IS 'Identificador da linha. O chunk_id se repete a cada reindexação';
COMMENT ON COLUMN rag.chunk.chunk_id IS 'Documento e ordem (ex.: SEP07-DOC-001-c0001). Único entre os ativos';
COMMENT ON COLUMN rag.chunk.documento_id IS 'Documento de origem';
COMMENT ON COLUMN rag.chunk.versao_id IS
    'Versão do arquivo de onde saiu o texto. O trecho só vai para a busca se ela for a ativa e a que o curador autorizou';
COMMENT ON COLUMN rag.chunk.ordem IS 'Posição no documento, a partir de 1';
COMMENT ON COLUMN rag.chunk.secao IS 'Parte do documento (ex.: Art. 103)';
COMMENT ON COLUMN rag.chunk.pagina IS 'Página em que começa, para a citação. Nula se desconhecida';
COMMENT ON COLUMN rag.chunk.texto IS 'Texto do trecho. Conteúdo não confiável: delimite antes de enviar ao LLM';
COMMENT ON COLUMN rag.chunk.tokens_estimados IS 'Tamanho estimado em tokens';
COMMENT ON COLUMN rag.chunk.sha256 IS 'SHA-256 do texto. Com o modelo, é a chave do cache de embeddings';
COMMENT ON COLUMN rag.chunk.sha256_documento IS 'SHA-256 do texto do documento. Com versao_id, chunker e modelo, diz se é preciso reindexar';
COMMENT ON COLUMN rag.chunk.versao_chunker IS 'Versão e parâmetros do corte (ex.: estrutural@1.0.0:800:0.15)';
COMMENT ON COLUMN rag.chunk.modelo_embedding IS 'Modelo que gerou o vetor. Só compare vetores do mesmo modelo';
COMMENT ON COLUMN rag.chunk.embedding IS 'Vetor do trecho';
COMMENT ON COLUMN rag.chunk.tsv IS 'Índice de texto, gerado pelo banco';
COMMENT ON COLUMN rag.chunk.ativo IS 'Se vale para a busca. Os inativos são o histórico';
COMMENT ON COLUMN rag.chunk.criado_em IS 'Indexação';
CREATE UNIQUE INDEX uq_chunk_ativo ON rag.chunk (documento_id, ordem) WHERE ativo;
CREATE INDEX ix_chunk_embedding ON rag.chunk USING hnsw (embedding public.vector_cosine_ops) WHERE ativo;
CREATE INDEX ix_chunk_tsv ON rag.chunk USING gin (tsv) WHERE ativo;

CREATE TABLE rag.embedding_cache (
    sha256    text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    modelo    text NOT NULL,
    embedding public.vector(1536) NOT NULL,
    criado_em timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (sha256, modelo)
);
COMMENT ON TABLE rag.embedding_cache IS 'Vetores já calculados, para não pagar duas vezes pelo mesmo texto. Só texto do acervo, nunca pergunta de usuário';
COMMENT ON COLUMN rag.embedding_cache.sha256 IS 'SHA-256 do trecho';
COMMENT ON COLUMN rag.embedding_cache.modelo IS 'Modelo que gerou o vetor';
COMMENT ON COLUMN rag.embedding_cache.embedding IS 'Vetor';
COMMENT ON COLUMN rag.embedding_cache.criado_em IS 'Cálculo';

CREATE VIEW rag.chunk_ativo AS
SELECT c.id, c.chunk_id, c.documento_id, c.versao_id, c.ordem, c.secao, c.pagina, c.texto, c.tokens_estimados, c.sha256,
    c.sha256_documento, c.versao_chunker, c.modelo_embedding, c.embedding, c.tsv,
    d.titulo, d.url, d.data_acesso, d.servicos,
    d.situacao <> 'revogado' AS vigente,
    d.situacao = 'revogado' AS revogado,
    d.autorizado AND v.ativa AND d.versao_autorizada_id IS NOT DISTINCT FROM v.id AS autorizado
FROM rag.chunk c
JOIN silver.documento d ON d.id = c.documento_id
JOIN silver.documento_versao v ON v.id = c.versao_id
WHERE c.ativo;
COMMENT ON VIEW rag.chunk_ativo IS
    'Trechos ativos com os dados do documento, sempre atuais. A busca lê daqui e filtra por autorizado, revogado e servicos';
COMMENT ON COLUMN rag.chunk_ativo.id IS 'Identificador da linha. O chunk_id se repete a cada reindexação';
COMMENT ON COLUMN rag.chunk_ativo.chunk_id IS 'Documento e ordem (ex.: SEP07-DOC-001-c0001). Único entre os ativos';
COMMENT ON COLUMN rag.chunk_ativo.documento_id IS 'Documento de origem';
COMMENT ON COLUMN rag.chunk_ativo.versao_id IS
    'Versão do arquivo de onde saiu o texto. O trecho só vai para a busca se ela for a ativa e a que o curador autorizou';
COMMENT ON COLUMN rag.chunk_ativo.ordem IS 'Posição no documento, a partir de 1';
COMMENT ON COLUMN rag.chunk_ativo.secao IS 'Parte do documento (ex.: Art. 103)';
COMMENT ON COLUMN rag.chunk_ativo.pagina IS 'Página em que começa, para a citação. Nula se desconhecida';
COMMENT ON COLUMN rag.chunk_ativo.texto IS 'Texto do trecho. Conteúdo não confiável: delimite antes de enviar ao LLM';
COMMENT ON COLUMN rag.chunk_ativo.tokens_estimados IS 'Tamanho estimado em tokens';
COMMENT ON COLUMN rag.chunk_ativo.sha256 IS 'SHA-256 do texto. Com o modelo, é a chave do cache de embeddings';
COMMENT ON COLUMN rag.chunk_ativo.sha256_documento IS
    'SHA-256 do texto do documento. Com versao_id, chunker e modelo, diz se é preciso reindexar';
COMMENT ON COLUMN rag.chunk_ativo.versao_chunker IS 'Versão e parâmetros do corte (ex.: estrutural@1.0.0:800:0.15)';
COMMENT ON COLUMN rag.chunk_ativo.modelo_embedding IS 'Modelo que gerou o vetor. Só compare vetores do mesmo modelo';
COMMENT ON COLUMN rag.chunk_ativo.embedding IS 'Vetor do trecho';
COMMENT ON COLUMN rag.chunk_ativo.tsv IS 'Índice de texto, gerado pelo banco';
COMMENT ON COLUMN rag.chunk_ativo.titulo IS 'Denominação oficial do documento, para a citação';
COMMENT ON COLUMN rag.chunk_ativo.url IS 'Página da fonte, para a citação';
COMMENT ON COLUMN rag.chunk_ativo.data_acesso IS 'Acesso à fonte, para a citação';
COMMENT ON COLUMN rag.chunk_ativo.servicos IS 'Serviços relacionados ao documento';
COMMENT ON COLUMN rag.chunk_ativo.vigente IS 'Se o documento não foi revogado';
COMMENT ON COLUMN rag.chunk_ativo.revogado IS 'Se o documento foi revogado. Só aparece com aviso (RN07)';
COMMENT ON COLUMN rag.chunk_ativo.autorizado IS
    'Se a busca pode usar: o curador liberou o documento, e o trecho é da versão ativa que ele leu';

-- O texto e o vetor não mudam depois de gravados: a aplicação só desativa.
GRANT SELECT, INSERT ON rag.chunk, rag.embedding_cache TO seplag_app;
GRANT UPDATE (ativo) ON rag.chunk TO seplag_app;
GRANT SELECT ON rag.chunk_ativo TO seplag_app;
