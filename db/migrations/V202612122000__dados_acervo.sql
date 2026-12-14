-- Acervo: catálogo bruto, quarentena, documentos, versões, páginas e fatos (#42; RF05, docs/01 §9, docs/02 §12 e §13).

CREATE TABLE silver.execucao_pipeline (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    pipeline     text NOT NULL,
    status       text NOT NULL DEFAULT 'em_andamento' CHECK (status IN ('em_andamento', 'concluida', 'concluida_com_pendencias', 'erro')),
    resumo       jsonb NOT NULL DEFAULT '{}',
    iniciado_em  timestamptz NOT NULL DEFAULT now(),
    concluido_em timestamptz
);
COMMENT ON TABLE silver.execucao_pipeline IS 'Execuções dos pipelines de dados. É o id_execucao das demais tabelas';
COMMENT ON COLUMN silver.execucao_pipeline.id IS 'Identificador da execução';
COMMENT ON COLUMN silver.execucao_pipeline.pipeline IS 'Nome do pipeline (ex.: acervo)';
COMMENT ON COLUMN silver.execucao_pipeline.status IS 'Resultado. Com pendências quando algo foi para a quarentena';
COMMENT ON COLUMN silver.execucao_pipeline.resumo IS 'Contagens da execução';
COMMENT ON COLUMN silver.execucao_pipeline.iniciado_em IS 'Início';
COMMENT ON COLUMN silver.execucao_pipeline.concluido_em IS 'Fim';

CREATE TABLE bronze.acervo_catalogo_raw (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    lote          text NOT NULL,
    origem_dado   text NOT NULL,
    sha256        text NOT NULL UNIQUE,
    conteudo      jsonb NOT NULL,
    id_execucao   uuid NOT NULL REFERENCES silver.execucao_pipeline,
    data_ingestao timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE bronze.acervo_catalogo_raw IS 'Lotes de pesquisa de fontes, como foram recebidos (data/acervo/gemini)';
COMMENT ON COLUMN bronze.acervo_catalogo_raw.id IS 'Identificador';
COMMENT ON COLUMN bronze.acervo_catalogo_raw.lote IS 'Lote informado no arquivo (ex.: SEP07)';
COMMENT ON COLUMN bronze.acervo_catalogo_raw.origem_dado IS 'Nome do arquivo de origem';
COMMENT ON COLUMN bronze.acervo_catalogo_raw.sha256 IS 'SHA-256 do arquivo. Lote repetido não é gravado de novo';
COMMENT ON COLUMN bronze.acervo_catalogo_raw.conteudo IS 'Conteúdo do lote';
COMMENT ON COLUMN bronze.acervo_catalogo_raw.id_execucao IS 'Execução que gravou';
COMMENT ON COLUMN bronze.acervo_catalogo_raw.data_ingestao IS 'Gravação';
CREATE TRIGGER tg_imutavel BEFORE UPDATE ON bronze.acervo_catalogo_raw
    FOR EACH ROW EXECUTE FUNCTION audit.bloquear_alteracao();

CREATE TABLE quarentena.registro (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    etapa         text NOT NULL CHECK (etapa IN ('validacao', 'download', 'extracao', 'verificacao')),
    referencia    text NOT NULL,
    motivo        text NOT NULL,
    detalhe       text,
    ocorrencias   integer NOT NULL DEFAULT 1 CHECK (ocorrencias >= 1),
    id_execucao   uuid NOT NULL REFERENCES silver.execucao_pipeline,
    criado_em     timestamptz NOT NULL DEFAULT now(),
    atualizado_em timestamptz NOT NULL DEFAULT now(),
    resolvido_em  timestamptz,
    UNIQUE (etapa, referencia, motivo)
);
COMMENT ON TABLE quarentena.registro IS 'Itens que o pipeline não conseguiu aproveitar, com o motivo';
COMMENT ON COLUMN quarentena.registro.id IS 'Identificador';
COMMENT ON COLUMN quarentena.registro.etapa IS 'Etapa que rejeitou';
COMMENT ON COLUMN quarentena.registro.referencia IS 'O que foi rejeitado (nome do arquivo do lote, id do documento ou do fato)';
COMMENT ON COLUMN quarentena.registro.motivo IS 'Código do motivo (ex.: http_404, sem_texto, trecho_nao_encontrado)';
COMMENT ON COLUMN quarentena.registro.detalhe IS 'Explicação para quem vai corrigir, sem dado pessoal';
COMMENT ON COLUMN quarentena.registro.ocorrencias IS 'Quantas execuções encontraram o mesmo problema';
COMMENT ON COLUMN quarentena.registro.id_execucao IS 'Última execução que encontrou';
COMMENT ON COLUMN quarentena.registro.criado_em IS 'Primeira ocorrência';
COMMENT ON COLUMN quarentena.registro.atualizado_em IS 'Última ocorrência';
COMMENT ON COLUMN quarentena.registro.resolvido_em IS 'Quando deixou de ocorrer. Nulo enquanto pendente';

CREATE TABLE silver.documento (
    id               text PRIMARY KEY CHECK (id ~ '^(GERAL|SEP(0[1-9]|10))-DOC-[0-9]{3}$'),
    titulo           text NOT NULL,
    orgao            text NOT NULL,
    tipo             text NOT NULL,
    numero_ato       text,
    formato          text NOT NULL,
    url              text NOT NULL,
    url_arquivo      text,
    data_publicacao  date,
    data_acesso      date NOT NULL,
    versao_informada text,
    situacao         text NOT NULL CHECK (situacao IN ('vigente', 'revogado', 'alterado', 'desconhecida')),
    vigencia_inicio  date,
    vigencia_fim     date,
    alterado_por     text[] NOT NULL DEFAULT '{}',
    servicos         text[] NOT NULL CHECK (cardinality(servicos) >= 1),
    finalidade       text NOT NULL,
    publico_alvo     text[] NOT NULL DEFAULT '{}',
    confiabilidade   text NOT NULL CHECK (confiabilidade IN ('oficial_primaria', 'oficial_secundaria', 'nao_oficial')),
    autorizado       boolean NOT NULL DEFAULT false,
    autorizado_por   uuid REFERENCES app.usuario,
    autorizado_em    timestamptz,
    versao_autorizada_id uuid,
    id_execucao      uuid NOT NULL REFERENCES silver.execucao_pipeline,
    criado_em        timestamptz NOT NULL DEFAULT now(),
    atualizado_em    timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_documento_autorizacao CHECK (
        autorizado = (autorizado_por IS NOT NULL AND autorizado_em IS NOT NULL AND versao_autorizada_id IS NOT NULL))
);
COMMENT ON TABLE silver.documento IS 'Documentos do acervo, com os metadados de docs/01 §9';
COMMENT ON COLUMN silver.documento.id IS 'Identificador do catálogo (ex.: SEP07-DOC-001)';
COMMENT ON COLUMN silver.documento.titulo IS 'Denominação oficial';
COMMENT ON COLUMN silver.documento.orgao IS 'Órgão que publicou';
COMMENT ON COLUMN silver.documento.tipo IS 'Tipo do documento, conforme acervo_gemini.v1.json';
COMMENT ON COLUMN silver.documento.numero_ato IS 'Número do ato (ex.: LC nº 04/1990)';
COMMENT ON COLUMN silver.documento.formato IS 'Formato informado no catálogo';
COMMENT ON COLUMN silver.documento.url IS 'Página da fonte';
COMMENT ON COLUMN silver.documento.url_arquivo IS 'Endereço direto do arquivo, se houver';
COMMENT ON COLUMN silver.documento.data_publicacao IS 'Publicação';
COMMENT ON COLUMN silver.documento.data_acesso IS 'Acesso à fonte, usado na citação';
COMMENT ON COLUMN silver.documento.versao_informada IS 'Edição ou compilação informada no catálogo';
COMMENT ON COLUMN silver.documento.situacao IS 'Vigência. Revogado só aparece com aviso (RN07)';
COMMENT ON COLUMN silver.documento.vigencia_inicio IS 'Início da vigência';
COMMENT ON COLUMN silver.documento.vigencia_fim IS 'Fim da vigência';
COMMENT ON COLUMN silver.documento.alterado_por IS 'Atos que alteraram ou revogaram';
COMMENT ON COLUMN silver.documento.servicos IS 'Serviços relacionados';
COMMENT ON COLUMN silver.documento.finalidade IS 'Como o assistente deve usar o documento';
COMMENT ON COLUMN silver.documento.publico_alvo IS 'Público a que se destina';
COMMENT ON COLUMN silver.documento.confiabilidade IS 'Confiabilidade da fonte';
COMMENT ON COLUMN silver.documento.autorizado IS 'Se a busca pode usar. Só o curador muda para true; versão nova volta para false';
COMMENT ON COLUMN silver.documento.autorizado_por IS 'Curador que autorizou';
COMMENT ON COLUMN silver.documento.autorizado_em IS 'Quando autorizou';
COMMENT ON COLUMN silver.documento.versao_autorizada_id IS 'Versão que o curador leu. A busca só usa o documento se ela ainda for a ativa';
COMMENT ON COLUMN silver.documento.id_execucao IS 'Última execução que gravou';
COMMENT ON COLUMN silver.documento.criado_em IS 'Primeira carga';
COMMENT ON COLUMN silver.documento.atualizado_em IS 'Última alteração';
CREATE TRIGGER tg_atualizado_em BEFORE UPDATE ON silver.documento
    FOR EACH ROW EXECUTE FUNCTION app.definir_atualizado_em();
CREATE INDEX ix_documento_servicos ON silver.documento USING gin (servicos);

CREATE TABLE silver.documento_versao (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    documento_id    text NOT NULL REFERENCES silver.documento,
    versao          integer NOT NULL CHECK (versao >= 1),
    arquivo_id      uuid NOT NULL REFERENCES bronze.arquivo,
    url_final       text NOT NULL,
    ativa           boolean NOT NULL DEFAULT true,
    status_extracao text NOT NULL CHECK (status_extracao IN ('extraido', 'aguarda_ocr')),
    extrator        text,
    id_execucao     uuid NOT NULL REFERENCES silver.execucao_pipeline,
    baixado_em      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (documento_id, versao),
    UNIQUE (documento_id, arquivo_id),
    UNIQUE (documento_id, id)
);
ALTER TABLE silver.documento ADD CONSTRAINT fk_documento_versao_autorizada
    FOREIGN KEY (id, versao_autorizada_id) REFERENCES silver.documento_versao (documento_id, id);
COMMENT ON TABLE silver.documento_versao IS 'Versões baixadas de cada documento. Muda o conteúdo do arquivo, muda a versão';
COMMENT ON COLUMN silver.documento_versao.id IS 'Identificador';
COMMENT ON COLUMN silver.documento_versao.documento_id IS 'Documento';
COMMENT ON COLUMN silver.documento_versao.versao IS 'Número da versão';
COMMENT ON COLUMN silver.documento_versao.arquivo_id IS 'Arquivo original';
COMMENT ON COLUMN silver.documento_versao.url_final IS 'Endereço depois dos redirecionamentos';
COMMENT ON COLUMN silver.documento_versao.ativa IS 'Se é a versão em uso. Só uma por documento';
COMMENT ON COLUMN silver.documento_versao.status_extracao IS 'Resultado da leitura. aguarda_ocr quando o arquivo é imagem, sem texto';
COMMENT ON COLUMN silver.documento_versao.extrator IS 'Extrator e versão (ex.: pdf-pymupdf@1)';
COMMENT ON COLUMN silver.documento_versao.id_execucao IS 'Execução que gravou';
COMMENT ON COLUMN silver.documento_versao.baixado_em IS 'Download';
CREATE UNIQUE INDEX uq_documento_versao_ativa ON silver.documento_versao (documento_id) WHERE ativa;
CREATE INDEX ix_documento_versao_arquivo ON silver.documento_versao (arquivo_id);

CREATE TABLE silver.documento_pagina (
    versao_id uuid NOT NULL REFERENCES silver.documento_versao ON DELETE CASCADE,
    numero    integer NOT NULL CHECK (numero >= 1),
    texto     text NOT NULL,
    metodo    text NOT NULL DEFAULT 'texto' CHECK (metodo IN ('texto', 'ocr')),
    PRIMARY KEY (versao_id, numero)
);
COMMENT ON TABLE silver.documento_pagina IS 'Texto de cada página. É a entrada do chunking do Squad IA';
COMMENT ON COLUMN silver.documento_pagina.versao_id IS 'Versão do documento';
COMMENT ON COLUMN silver.documento_pagina.numero IS 'Página, a partir de 1. Formatos sem página usam 1; planilhas, uma por aba';
COMMENT ON COLUMN silver.documento_pagina.texto IS 'Texto extraído, com as quebras de linha preservadas';
COMMENT ON COLUMN silver.documento_pagina.metodo IS 'Como o texto foi obtido';

CREATE TABLE silver.fato (
    id                text PRIMARY KEY CHECK (id ~ '^(GERAL|SEP(0[1-9]|10))-FATO-[0-9]{3}$'),
    documento_id      text NOT NULL REFERENCES silver.documento,
    servico_codigo    app.codigo_servico NOT NULL,
    tipo_fato         text NOT NULL,
    afirmacao         text NOT NULL,
    trecho_literal    text NOT NULL,
    localizacao       jsonb NOT NULL DEFAULT '{}',
    confianca         text NOT NULL CHECK (confianca IN ('alta', 'media', 'baixa')),
    verificado        boolean NOT NULL DEFAULT false,
    similaridade      numeric(4,3) CHECK (similaridade BETWEEN 0 AND 1),
    pagina_encontrada integer,
    versao_id         uuid REFERENCES silver.documento_versao ON DELETE SET NULL,
    verificado_em     timestamptz,
    id_execucao       uuid NOT NULL REFERENCES silver.execucao_pipeline,
    CONSTRAINT ck_fato_verificado CHECK (NOT verificado OR (similaridade >= 0.8 AND verificado_em IS NOT NULL))
);
COMMENT ON TABLE silver.fato IS 'Afirmações pesquisadas, com o trecho que as sustenta e o resultado da conferência';
COMMENT ON COLUMN silver.fato.id IS 'Identificador do catálogo (ex.: SEP07-FATO-001)';
COMMENT ON COLUMN silver.fato.documento_id IS 'Documento de origem';
COMMENT ON COLUMN silver.fato.servico_codigo IS 'Serviço';
COMMENT ON COLUMN silver.fato.tipo_fato IS 'Tipo, conforme acervo_gemini.v1.json';
COMMENT ON COLUMN silver.fato.afirmacao IS 'Afirmação em linguagem simples';
COMMENT ON COLUMN silver.fato.trecho_literal IS 'Cópia do trecho que sustenta a afirmação';
COMMENT ON COLUMN silver.fato.localizacao IS 'Página, artigo, parágrafo, inciso ou seção informados';
COMMENT ON COLUMN silver.fato.confianca IS 'Confiança informada na pesquisa';
COMMENT ON COLUMN silver.fato.verificado IS 'Se o trecho foi encontrado na versão ativa do documento';
COMMENT ON COLUMN silver.fato.similaridade IS 'Melhor semelhança encontrada. Nula se ainda não conferido';
COMMENT ON COLUMN silver.fato.pagina_encontrada IS 'Página em que o trecho começa';
COMMENT ON COLUMN silver.fato.versao_id IS 'Versão em que foi conferido';
COMMENT ON COLUMN silver.fato.verificado_em IS 'Quando foi conferido';
COMMENT ON COLUMN silver.fato.id_execucao IS 'Última execução que gravou';
CREATE INDEX ix_fato_documento ON silver.fato (documento_id);

CREATE FUNCTION silver.normalizar_texto(p_texto text) RETURNS text
LANGUAGE sql STABLE STRICT AS $$
    -- Junta palavra hifenizada no fim da linha; ignora maiúsculas, acentos e pontuação.
    SELECT btrim(regexp_replace(
        lower(public.unaccent(regexp_replace(p_texto, '(\w)[-\u00AD]\s*\n\s*(\w)', '\1\2', 'g'))),
        '[^a-z0-9]+', ' ', 'g'));
$$;
COMMENT ON FUNCTION silver.normalizar_texto(text) IS 'Texto em minúsculas, sem acentos nem pontuação, para comparação';

CREATE FUNCTION silver.conferir_trecho(p_trecho text, p_texto text, OUT similaridade numeric, OUT numeros_conferem boolean)
LANGUAGE plpgsql STABLE AS $$
DECLARE
    trecho text := silver.normalizar_texto(p_trecho);
    texto text := silver.normalizar_texto(p_texto);
BEGIN
    IF coalesce(trecho, '') = '' OR coalesce(texto, '') = '' THEN
        similaridade := 0;
        numeros_conferem := false;
    ELSIF position(' ' || trecho || ' ' IN ' ' || texto || ' ') > 0 THEN
        similaridade := 1;
        numeros_conferem := true;
    ELSE
        similaridade := round(public.word_similarity(trecho, texto)::numeric, 3);
        -- A semelhança quase não muda quando só um número muda ("10 dias" e "20 dias"). Por isso cada
        -- número precisa aparecer no texto junto da palavra que o segue.
        SELECT NOT EXISTS (
            SELECT 1 FROM regexp_matches(trecho, '(\m[0-9]+(?: [a-z0-9]+)?)', 'g') m
            WHERE position(' ' || m[1] || ' ' IN ' ' || texto || ' ') = 0
        ) INTO numeros_conferem;
    END IF;
END
$$;
COMMENT ON FUNCTION silver.conferir_trecho(text, text) IS
    'Semelhança de 0 a 1 entre um trecho e o melhor ponto do texto, e se cada número do trecho aparece no texto com a palavra seguinte';

-- A API lê o acervo e grava só a decisão do curador (#78). O pipeline roda com o dono do banco.
GRANT USAGE ON SCHEMA silver, quarentena TO seplag_app;
GRANT SELECT ON silver.execucao_pipeline, silver.documento, silver.documento_versao, silver.documento_pagina,
    silver.fato, quarentena.registro TO seplag_app;
GRANT UPDATE (autorizado, autorizado_por, autorizado_em, versao_autorizada_id) ON silver.documento TO seplag_app;
