-- Camada gold: dimensões, fatos e carga (#45; RF07, RNF-LGPD-08, docs/01 §8, docs/02 §12).
-- Só entram colunas que alguma métrica de docs/01 §8 usa. Guia: docs/dados/gold.md.

-- ---------------------------------------------------------------- dimensões

CREATE TABLE gold.dim_tempo (
    data          date PRIMARY KEY,
    semana_inicio date NOT NULL
);
COMMENT ON TABLE gold.dim_tempo IS 'Calendário de 2020 a 2040, com todos os dias. Permite mostrar dia sem movimento como zero';
COMMENT ON COLUMN gold.dim_tempo.data IS 'Dia (America/Cuiaba)';
COMMENT ON COLUMN gold.dim_tempo.semana_inicio IS 'Segunda-feira da semana do dia';
INSERT INTO gold.dim_tempo (data, semana_inicio)
SELECT d::date, date_trunc('week', d)::date
FROM generate_series(timestamp '2020-01-01', timestamp '2040-12-31', interval '1 day') d;

CREATE TABLE gold.dim_servico (
    codigo text PRIMARY KEY,
    nome   text NOT NULL,
    tag    text NOT NULL
);
COMMENT ON TABLE gold.dim_servico IS 'Serviços de config/dominio/servicos.json, mais NAO_INFORMADO. Mudou o catálogo, crie uma migração';
COMMENT ON COLUMN gold.dim_servico.codigo IS 'Código do serviço. NAO_INFORMADO só aparece em pergunta do chat sem serviço marcado';
COMMENT ON COLUMN gold.dim_servico.nome IS 'Nome';
COMMENT ON COLUMN gold.dim_servico.tag IS 'Rótulo curto';
INSERT INTO gold.dim_servico (codigo, nome, tag) VALUES
    ('SEP01', 'Concursos públicos', 'Concursos'),
    ('SEP02', 'Posse em cargo público', 'Posse'),
    ('SEP03', 'Remuneração', 'Remuneração'),
    ('SEP04', 'Holerite', 'Holerite'),
    ('SEP05', 'Rendimentos', 'Rendimentos'),
    ('SEP06', 'Progressão funcional', 'Progressão'),
    ('SEP07', 'Licenças', 'Licenças'),
    ('SEP08', 'Consignação', 'Consignação'),
    ('SEP09', 'Atualização cadastral', 'Cadastro'),
    ('SEP10', 'Andamento de requerimentos', 'Andamento'),
    ('GERAL', 'Sobre a SEPLAG, canais, LGPD', 'Geral'),
    ('NAO_INFORMADO', 'Não informado', 'Não informado');

CREATE TABLE gold.dim_situacao (
    codigo text PRIMARY KEY,
    nome   text NOT NULL,
    aberta boolean NOT NULL
);
COMMENT ON TABLE gold.dim_situacao IS 'Situações da solicitação (docs/01 §10)';
COMMENT ON COLUMN gold.dim_situacao.codigo IS 'Código, igual a app.situacao_solicitacao';
COMMENT ON COLUMN gold.dim_situacao.nome IS 'Nome para exibição';
COMMENT ON COLUMN gold.dim_situacao.aberta IS 'Se a solicitação ainda está em andamento. Falso nas situações finais';
INSERT INTO gold.dim_situacao (codigo, nome, aberta) VALUES
    ('recebida', 'Recebida', true),
    ('em_processamento', 'Em processamento', true),
    ('aguardando_complementacao', 'Aguardando complementação', true),
    ('erro_processamento', 'Erro de processamento', true),
    ('aguardando_revisao', 'Aguardando revisão', true),
    ('em_correcao', 'Em correção', true),
    ('reprovada', 'Reprovada', true),
    ('aprovada', 'Aprovada', true),
    ('respondida', 'Respondida', false),
    ('cancelada', 'Cancelada', false),
    ('cancelada_por_decurso', 'Cancelada por decurso de prazo', false);

CREATE TABLE gold.dim_canal (
    codigo text PRIMARY KEY,
    nome   text NOT NULL
);
COMMENT ON TABLE gold.dim_canal IS 'Por onde a solicitação foi aberta';
COMMENT ON COLUMN gold.dim_canal.codigo IS 'Código';
COMMENT ON COLUMN gold.dim_canal.nome IS 'Nome para exibição';
INSERT INTO gold.dim_canal (codigo, nome) VALUES ('chat', 'Chat'), ('formulario', 'Formulário');

CREATE TABLE gold.dim_documento (
    id                     text PRIMARY KEY,
    titulo                 text NOT NULL,
    servicos               text[] NOT NULL,
    situacao               text NOT NULL,
    vigencia_inicio        date,
    vigencia_fim           date,
    autorizado             boolean NOT NULL,
    conteudo_atualizado_em date
);
COMMENT ON TABLE gold.dim_documento IS 'Documentos do acervo, no estado atual. Inclui FORA_DO_ACERVO, para citação de documento que não está em silver.documento';
COMMENT ON COLUMN gold.dim_documento.id IS 'Identificador do catálogo (ex.: SEP07-DOC-001)';
COMMENT ON COLUMN gold.dim_documento.titulo IS 'Denominação oficial';
COMMENT ON COLUMN gold.dim_documento.servicos IS 'Serviços relacionados';
COMMENT ON COLUMN gold.dim_documento.situacao IS 'Vigência: vigente, revogado, alterado ou desconhecida';
COMMENT ON COLUMN gold.dim_documento.vigencia_inicio IS 'Início da vigência';
COMMENT ON COLUMN gold.dim_documento.vigencia_fim IS 'Fim da vigência';
COMMENT ON COLUMN gold.dim_documento.autorizado IS 'Se a busca pode usar: o curador autorizou e a versão que ele leu ainda é a ativa';
COMMENT ON COLUMN gold.dim_documento.conteudo_atualizado_em IS 'Download da versão ativa (America/Cuiaba). Nulo se o arquivo nunca foi baixado';

CREATE TABLE silver.revisor_pseudonimo (
    numero     integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id uuid NOT NULL UNIQUE REFERENCES app.usuario ON DELETE CASCADE
);
COMMENT ON TABLE silver.revisor_pseudonimo IS 'Liga o pseudônimo do revisor à conta. Acesso restrito ao dono do banco: não dê GRANT a seplag_app nem copie para gold';
COMMENT ON COLUMN silver.revisor_pseudonimo.numero IS 'Número do pseudônimo. Não muda nem é reaproveitado';
COMMENT ON COLUMN silver.revisor_pseudonimo.usuario_id IS 'Conta. O vínculo some se ela for apagada';

CREATE TABLE gold.dim_revisor (
    id         integer PRIMARY KEY,
    pseudonimo text NOT NULL UNIQUE
);
COMMENT ON TABLE gold.dim_revisor IS 'Servidores que decidem minutas ou respondem por solicitações, só por pseudônimo (RNF-LGPD-08)';
COMMENT ON COLUMN gold.dim_revisor.id IS 'Número do pseudônimo';
COMMENT ON COLUMN gold.dim_revisor.pseudonimo IS 'Nome exibido (ex.: Revisor 01)';

-- ---------------------------------------------------------------- fatos

CREATE TABLE gold.fato_solicitacao (
    protocolo            text PRIMARY KEY,
    servico_codigo       text NOT NULL REFERENCES gold.dim_servico,
    situacao_codigo      text NOT NULL REFERENCES gold.dim_situacao,
    canal_codigo         text NOT NULL REFERENCES gold.dim_canal,
    responsavel_id       integer REFERENCES gold.dim_revisor,
    data_recebimento     date NOT NULL REFERENCES gold.dim_tempo,
    prazo_sla            date,
    prazo_complementacao date,
    horas_ate_resposta   numeric,
    custo_usd            numeric(14,8) NOT NULL
);
COMMENT ON TABLE gold.fato_solicitacao IS 'Uma linha por solicitação, atualizada a cada carga';
COMMENT ON COLUMN gold.fato_solicitacao.protocolo IS 'Protocolo';
COMMENT ON COLUMN gold.fato_solicitacao.servico_codigo IS 'Serviço pedido';
COMMENT ON COLUMN gold.fato_solicitacao.situacao_codigo IS 'Situação atual';
COMMENT ON COLUMN gold.fato_solicitacao.canal_codigo IS 'Canal de abertura. Continua chat mesmo depois que a conversa é apagada';
COMMENT ON COLUMN gold.fato_solicitacao.responsavel_id IS 'Servidor responsável. Nulo se ninguém assumiu';
COMMENT ON COLUMN gold.fato_solicitacao.data_recebimento IS 'Dia do recebimento (America/Cuiaba)';
COMMENT ON COLUMN gold.fato_solicitacao.prazo_sla IS 'Vencimento atual da revisão (RN04)';
COMMENT ON COLUMN gold.fato_solicitacao.prazo_complementacao IS 'Prazo do solicitante para complementar (RN03)';
COMMENT ON COLUMN gold.fato_solicitacao.horas_ate_resposta IS 'Horas corridas do recebimento à situação respondida. Nula se não respondida';
COMMENT ON COLUMN gold.fato_solicitacao.custo_usd IS 'Custo conhecido das chamadas de IA do processamento, em dólares';

CREATE TABLE gold.fato_transicao (
    id        bigint PRIMARY KEY,
    protocolo text NOT NULL REFERENCES gold.fato_solicitacao ON DELETE CASCADE,
    de        text REFERENCES gold.dim_situacao,
    para      text NOT NULL REFERENCES gold.dim_situacao,
    data      date NOT NULL REFERENCES gold.dim_tempo
);
COMMENT ON TABLE gold.fato_transicao IS 'Uma linha por mudança de situação (app.historico_situacao)';
COMMENT ON COLUMN gold.fato_transicao.id IS 'Ordem de gravação na origem';
COMMENT ON COLUMN gold.fato_transicao.protocolo IS 'Solicitação';
COMMENT ON COLUMN gold.fato_transicao.de IS 'Situação anterior. Nula no recebimento';
COMMENT ON COLUMN gold.fato_transicao.para IS 'Nova situação';
COMMENT ON COLUMN gold.fato_transicao.data IS 'Dia da mudança (America/Cuiaba)';

CREATE TABLE gold.fato_revisao (
    id         uuid PRIMARY KEY,
    protocolo  text NOT NULL REFERENCES gold.fato_solicitacao ON DELETE CASCADE,
    revisor_id integer NOT NULL REFERENCES gold.dim_revisor,
    decisao    text NOT NULL,
    data       date NOT NULL REFERENCES gold.dim_tempo,
    prazo_sla  date
);
COMMENT ON TABLE gold.fato_revisao IS 'Uma linha por decisão humana sobre minuta individual. Decisões sobre relatório gerencial não entram';
COMMENT ON COLUMN gold.fato_revisao.id IS 'Decisão (app.revisao)';
COMMENT ON COLUMN gold.fato_revisao.protocolo IS 'Solicitação da minuta';
COMMENT ON COLUMN gold.fato_revisao.revisor_id IS 'Quem decidiu';
COMMENT ON COLUMN gold.fato_revisao.decisao IS 'aprovar, reprovar ou corrigir';
COMMENT ON COLUMN gold.fato_revisao.data IS 'Dia da decisão (America/Cuiaba)';
COMMENT ON COLUMN gold.fato_revisao.prazo_sla IS 'Vencimento da revisão na primeira carga depois da decisão. Não muda se a solicitação ganhar prazo novo';

CREATE TABLE gold.fato_interacao_chat (
    conversa_id              uuid NOT NULL,
    numero                   integer NOT NULL,
    data                     date NOT NULL REFERENCES gold.dim_tempo,
    ocorrida_em              timestamptz NOT NULL,
    servicos                 text[] NOT NULL CHECK (cardinality(servicos) >= 1),
    teve_evidencia           boolean,
    avaliacao                text,
    conversa_com_solicitacao boolean NOT NULL,
    custo_usd                numeric(14,8) NOT NULL,
    PRIMARY KEY (conversa_id, numero)
);
COMMENT ON TABLE gold.fato_interacao_chat IS 'Uma linha por pergunta do chat com a resposta. Mensagens seguidas do usuário contam como uma pergunta. Conversa apagada sai daqui na carga seguinte';
COMMENT ON COLUMN gold.fato_interacao_chat.conversa_id IS 'Conversa, para contar conversas. É pseudônimo: quem lê app.conversa chega à conta';
COMMENT ON COLUMN gold.fato_interacao_chat.numero IS 'Ordem na conversa, a partir de 1';
COMMENT ON COLUMN gold.fato_interacao_chat.data IS 'Dia da última mensagem da interação (America/Cuiaba)';
COMMENT ON COLUMN gold.fato_interacao_chat.ocorrida_em IS 'Horário da última mensagem da interação';
COMMENT ON COLUMN gold.fato_interacao_chat.servicos IS 'Serviços da pergunta; sem eles, os da conversa; sem nenhum, NAO_INFORMADO. Pode ter mais de um: a soma por serviço passa do total';
COMMENT ON COLUMN gold.fato_interacao_chat.teve_evidencia IS 'Se a resposta teve fonte no acervo. Nulo sem resposta ou com resposta bloqueada por guardrail';
COMMENT ON COLUMN gold.fato_interacao_chat.avaliacao IS 'positivo ou negativo. Nula sem feedback';
COMMENT ON COLUMN gold.fato_interacao_chat.conversa_com_solicitacao IS 'Se a conversa gerou solicitação. Repete em todas as linhas da conversa';
COMMENT ON COLUMN gold.fato_interacao_chat.custo_usd IS 'Custo conhecido das chamadas de IA ligadas às mensagens, em dólares';

CREATE TABLE gold.fato_citacao (
    conversa_id  uuid NOT NULL,
    numero       integer NOT NULL,
    indice       integer NOT NULL,
    documento_id text NOT NULL REFERENCES gold.dim_documento,
    data         date NOT NULL REFERENCES gold.dim_tempo,
    PRIMARY KEY (conversa_id, numero, indice),
    FOREIGN KEY (conversa_id, numero) REFERENCES gold.fato_interacao_chat ON DELETE CASCADE
);
COMMENT ON TABLE gold.fato_citacao IS 'Uma linha por citação em resposta do chat';
COMMENT ON COLUMN gold.fato_citacao.conversa_id IS 'Conversa';
COMMENT ON COLUMN gold.fato_citacao.numero IS 'Interação da conversa';
COMMENT ON COLUMN gold.fato_citacao.indice IS 'Número [n] da citação na resposta';
COMMENT ON COLUMN gold.fato_citacao.documento_id IS 'Documento citado';
COMMENT ON COLUMN gold.fato_citacao.data IS 'Dia da resposta (America/Cuiaba)';

-- ---------------------------------------------------------------- carga

-- SECURITY DEFINER: seplag_app dispara a carga sem poder gravar em gold nem ler silver.revisor_pseudonimo.
CREATE FUNCTION gold.carregar() RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    fuso CONSTANT text := 'America/Cuiaba';
    execucao uuid;
    contagens jsonb;
BEGIN
    -- Uma carga por vez: a segunda espera a primeira terminar e refaz o trabalho.
    PERFORM pg_advisory_xact_lock(7300000045);

    -- Revisores. A ordem aleatória evita que o número revele quem entrou antes na mesma carga.
    INSERT INTO silver.revisor_pseudonimo (usuario_id)
    SELECT u.id FROM (
        SELECT revisor_id AS id FROM app.revisao WHERE alvo_tipo = 'dicionario_resposta'
        UNION
        SELECT responsavel_id FROM app.solicitacao WHERE responsavel_id IS NOT NULL
    ) u
    WHERE NOT EXISTS (SELECT 1 FROM silver.revisor_pseudonimo p WHERE p.usuario_id = u.id)
    ORDER BY gen_random_uuid();

    INSERT INTO gold.dim_revisor (id, pseudonimo)
    SELECT numero, 'Revisor ' || lpad(numero::text, greatest(2, length(numero::text)), '0')
    FROM silver.revisor_pseudonimo
    ON CONFLICT DO NOTHING;

    -- Solicitações: atualiza as que mudaram e retira as que sumiram da origem (transições e revisões vão junto).
    INSERT INTO gold.fato_solicitacao AS f (protocolo, servico_codigo, situacao_codigo, canal_codigo, responsavel_id,
        data_recebimento, prazo_sla, prazo_complementacao, horas_ate_resposta, custo_usd)
    SELECT s.protocolo, s.servico_codigo, s.situacao,
           CASE WHEN s.conversa_id IS NULL THEN 'formulario' ELSE 'chat' END,
           p.numero, (s.criado_em AT TIME ZONE fuso)::date, s.prazo_sla, s.prazo,
           round(extract(epoch FROM r.respondida_em - s.criado_em) / 3600, 4), coalesce(c.custo, 0)
    FROM app.solicitacao s
    LEFT JOIN silver.revisor_pseudonimo p ON p.usuario_id = s.responsavel_id
    LEFT JOIN (
        SELECT solicitacao_id, min(ocorrido_em) AS respondida_em
        FROM app.historico_situacao WHERE para = 'respondida' GROUP BY 1
    ) r ON r.solicitacao_id = s.id
    LEFT JOIN (
        SELECT e.alvo_id, sum(l.custo_usd) AS custo
        FROM audit.execucao_agente e JOIN audit.chamada_llm l ON l.execucao_id = e.id
        WHERE e.alvo = 'processar_solicitacao' GROUP BY 1
    ) c ON c.alvo_id = s.id
    ON CONFLICT (protocolo) DO UPDATE SET
        servico_codigo = excluded.servico_codigo,
        situacao_codigo = excluded.situacao_codigo,
        -- Apagar a conversa anula conversa_id na origem; o canal já conhecido é mantido.
        canal_codigo = CASE WHEN f.canal_codigo = 'chat' THEN 'chat' ELSE excluded.canal_codigo END,
        responsavel_id = excluded.responsavel_id,
        data_recebimento = excluded.data_recebimento,
        prazo_sla = excluded.prazo_sla,
        prazo_complementacao = excluded.prazo_complementacao,
        horas_ate_resposta = excluded.horas_ate_resposta,
        custo_usd = excluded.custo_usd;
    DELETE FROM gold.fato_solicitacao f
    WHERE NOT EXISTS (SELECT 1 FROM app.solicitacao s WHERE s.protocolo = f.protocolo);

    -- Transições e revisões não mudam na origem: só entram as novas. O JOIN com fato_solicitacao deixa para a
    -- próxima carga o que foi gravado depois que esta começou.
    INSERT INTO gold.fato_transicao (id, protocolo, de, para, data)
    SELECT h.id, f.protocolo, h.de, h.para, (h.ocorrido_em AT TIME ZONE fuso)::date
    FROM app.historico_situacao h
    JOIN app.solicitacao s ON s.id = h.solicitacao_id
    JOIN gold.fato_solicitacao f ON f.protocolo = s.protocolo
    ON CONFLICT DO NOTHING;

    INSERT INTO gold.fato_revisao (id, protocolo, revisor_id, decisao, data, prazo_sla)
    SELECT r.id, f.protocolo, p.numero, r.decisao, (r.decidido_em AT TIME ZONE fuso)::date, f.prazo_sla
    FROM app.revisao r
    JOIN app.dicionario_resposta d ON d.id = r.alvo_id
    JOIN app.solicitacao s ON s.id = d.solicitacao_id
    JOIN gold.fato_solicitacao f ON f.protocolo = s.protocolo
    JOIN silver.revisor_pseudonimo p ON p.usuario_id = r.revisor_id
    WHERE r.alvo_tipo = 'dicionario_resposta'
    ON CONFLICT DO NOTHING;

    -- Chat e documentos são refeitos: assim a conversa apagada sai sem rotina própria. Quem lê durante a carga vê
    -- os dados anteriores até o commit.
    DELETE FROM gold.fato_interacao_chat;
    DELETE FROM gold.dim_documento;

    INSERT INTO gold.dim_documento (id, titulo, servicos, situacao, vigencia_inicio, vigencia_fim, autorizado,
        conteudo_atualizado_em)
    SELECT d.id, d.titulo, d.servicos, d.situacao, d.vigencia_inicio, d.vigencia_fim,
           d.autorizado AND d.versao_autorizada_id IS NOT DISTINCT FROM v.id, (v.baixado_em AT TIME ZONE fuso)::date
    FROM silver.documento d
    LEFT JOIN silver.documento_versao v ON v.documento_id = d.id AND v.ativa
    UNION ALL
    SELECT 'FORA_DO_ACERVO', 'Documento fora do acervo', '{}', 'desconhecida', NULL, NULL, false, NULL;

    -- Interações e citações num só comando, para verem as mesmas mensagens.
    WITH msg AS (
        SELECT m.*, 1 + count(*) FILTER (WHERE m.papel = 'assistente') OVER (
            PARTITION BY m.conversa_id ORDER BY m.ordem ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING) AS numero
        FROM app.mensagem m
    ), marcados AS (
        SELECT conversa_id, numero, array_agg(DISTINCT t ORDER BY t) AS servicos
        FROM msg CROSS JOIN LATERAL unnest(msg.tags) t GROUP BY 1, 2
    ), custo AS (
        SELECT e.alvo_id, sum(l.custo_usd) AS custo
        FROM audit.execucao_agente e JOIN audit.chamada_llm l ON l.execucao_id = e.id
        WHERE e.alvo = 'chat' GROUP BY 1
    ), interacao AS (
        SELECT m.conversa_id, m.numero, max(m.criado_em) AS ocorrida_em,
               bool_or(m.teve_evidencia) FILTER (WHERE m.papel = 'assistente' AND NOT m.bloqueada_por_guardrail) AS teve_evidencia,
               max(a.avaliacao) AS avaliacao, coalesce(sum(c.custo), 0) AS custo_usd
        FROM msg m
        LEFT JOIN app.feedback a ON a.mensagem_id = m.id AND m.papel = 'assistente'
        LEFT JOIN custo c ON c.alvo_id = m.id
        GROUP BY 1, 2
    ), gravadas AS (
        INSERT INTO gold.fato_interacao_chat (conversa_id, numero, data, ocorrida_em, servicos, teve_evidencia,
            avaliacao, conversa_com_solicitacao, custo_usd)
        SELECT i.conversa_id, i.numero, (i.ocorrida_em AT TIME ZONE fuso)::date, i.ocorrida_em,
               coalesce(t.servicos, (SELECT array_agg(DISTINCT x ORDER BY x) FROM unnest(v.tags) x),
                        ARRAY['NAO_INFORMADO']),
               i.teve_evidencia, i.avaliacao,
               EXISTS (SELECT 1 FROM app.solicitacao s WHERE s.conversa_id = i.conversa_id), i.custo_usd
        FROM interacao i
        JOIN app.conversa v ON v.id = i.conversa_id
        LEFT JOIN marcados t USING (conversa_id, numero)
        RETURNING conversa_id, numero, data
    )
    INSERT INTO gold.fato_citacao (conversa_id, numero, indice, documento_id, data)
    SELECT g.conversa_id, g.numero, c.indice, coalesce(d.id, 'FORA_DO_ACERVO'), g.data
    FROM app.citacao c
    JOIN msg m ON m.id = c.mensagem_id AND m.papel = 'assistente'
    JOIN gravadas g ON g.conversa_id = m.conversa_id AND g.numero = m.numero
    LEFT JOIN gold.dim_documento d ON d.id = c.documento_id;

    SELECT jsonb_build_object(
        'fato_solicitacao', (SELECT count(*) FROM gold.fato_solicitacao),
        'fato_transicao', (SELECT count(*) FROM gold.fato_transicao),
        'fato_revisao', (SELECT count(*) FROM gold.fato_revisao),
        'fato_interacao_chat', (SELECT count(*) FROM gold.fato_interacao_chat),
        'fato_citacao', (SELECT count(*) FROM gold.fato_citacao),
        'dim_documento', (SELECT count(*) FROM gold.dim_documento),
        'dim_revisor', (SELECT count(*) FROM gold.dim_revisor),
        'revisoes_sem_minuta', (SELECT count(*) FROM app.revisao r WHERE r.alvo_tipo = 'dicionario_resposta'
            AND NOT EXISTS (SELECT 1 FROM app.dicionario_resposta d WHERE d.id = r.alvo_id)),
        'citacoes_fora_do_acervo', (SELECT count(*) FROM gold.fato_citacao WHERE documento_id = 'FORA_DO_ACERVO'),
        'chamadas_sem_custo', (SELECT count(*) FROM audit.chamada_llm WHERE custo_usd IS NULL),
        'custo_sem_atendimento_usd', (SELECT coalesce(sum(custo_usd), 0) FROM audit.chamada_llm)
            - (SELECT coalesce(sum(custo_usd), 0) FROM gold.fato_solicitacao)
            - (SELECT coalesce(sum(custo_usd), 0) FROM gold.fato_interacao_chat)
    ) INTO contagens;

    INSERT INTO silver.execucao_pipeline (pipeline, status, resumo, concluido_em)
    VALUES ('gold', 'concluida', contagens, clock_timestamp())
    RETURNING id INTO execucao;
    RETURN contagens || jsonb_build_object('id_execucao', execucao);
END
$$;
COMMENT ON FUNCTION gold.carregar() IS
    'Atualiza a gold a partir de app, audit e silver, tudo ou nada, e devolve as contagens gravadas em silver.execucao_pipeline. Pode ser repetida';

-- A API lê a gold e dispara a carga (refresh_gold), mas não grava.
REVOKE ALL ON FUNCTION gold.carregar() FROM PUBLIC;
GRANT USAGE ON SCHEMA gold TO seplag_app;
GRANT SELECT ON ALL TABLES IN SCHEMA gold TO seplag_app;
GRANT EXECUTE ON FUNCTION gold.carregar() TO seplag_app;
