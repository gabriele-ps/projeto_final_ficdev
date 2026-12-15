-- Origem da resposta do chat e comentários de audit (#222; RF06, RF07, RF12).
-- A resposta de andamento (#219) vem do sistema, não do acervo: não tem citação e não é lacuna do acervo. A coluna nova
-- marca essas respostas, e a DQ02, o G6 e a T4 deixam de contá-las. Enquanto a API não a preencher, nada muda.

ALTER TABLE app.mensagem
    ADD COLUMN IF NOT EXISTS resposta_do_sistema boolean NOT NULL DEFAULT false;
ALTER TABLE app.mensagem DROP CONSTRAINT IF EXISTS ck_mensagem_resposta_do_sistema;
ALTER TABLE app.mensagem ADD CONSTRAINT ck_mensagem_resposta_do_sistema
    CHECK (NOT resposta_do_sistema OR papel = 'assistente');

COMMENT ON COLUMN app.mensagem.resposta_do_sistema IS
    'Se a resposta foi montada com dados do próprio sistema (ex.: andamento de protocolo), sem consultar o acervo. Fica fora da DQ02, do G6 e da T4';
COMMENT ON COLUMN app.mensagem.teve_evidencia IS
    'Se a resposta teve fonte: no acervo ou, quando resposta_do_sistema, no próprio sistema. Nulo nas mensagens do usuário';
COMMENT ON COLUMN gold.fato_interacao_chat.teve_evidencia IS
    'Se a resposta teve fonte no acervo. Nulo sem resposta, com resposta bloqueada por guardrail ou com resposta do sistema (ex.: andamento de protocolo)';

-- ---------------------------------------------------------------- comentários da auditoria (#218)

COMMENT ON TABLE audit.execucao_agente IS
    'Execuções do agente e do workflow (RF12). A linha abre no início, em_andamento, e é fechada no fim com status, custo e erro';
COMMENT ON COLUMN audit.execucao_agente.status IS
    'Andamento. em_andamento: aberta e ainda não fechada. interrompida: encerrada no meio (tempo limite da hospedagem, deploy ou queda). Se o processo morrer, a linha só vira interrompida quando outra execução do mesmo alvo começa; no chat, continua em_andamento';
COMMENT ON COLUMN audit.execucao_agente.concluido_em IS 'Fim. Nulo enquanto em_andamento';
COMMENT ON COLUMN audit.execucao_agente.custo_usd IS
    'Custo total em dólares. Nulo se o custo de alguma chamada for desconhecido, enquanto em_andamento ou se a execução foi interrompida';
COMMENT ON COLUMN app.solicitacao.processando_execucao_id IS
    'Última execução que pegou a solicitação. Sem chave estrangeira: a trava é pega antes de a linha em audit.execucao_agente abrir, e a gravação dela pode falhar';
COMMENT ON COLUMN app.processamento_etapa.execucao_id IS
    'Execução que gravou. Sem chave estrangeira: a gravação da linha em audit.execucao_agente pode falhar sem parar o processamento';
COMMENT ON COLUMN audit.chamada_llm.execucao_id IS
    'Execução do agente, que reúne várias chamadas. O título da conversa fica na execução da mensagem que o gerou. Nula em chamada avulsa ou se a execução não foi gravada';

-- ---------------------------------------------------------------- DQ02

UPDATE qualidade.regra SET
    descricao = 'Resposta do assistente marcada com evidência deve ter ao menos uma citação. Falha: nenhuma citação. Resposta do próprio sistema (ex.: andamento de protocolo) não é avaliada, porque a fonte não é o acervo.'
WHERE codigo = 'DQ02';

-- Igual à V202612150100, menos a DQ02.
CREATE OR REPLACE FUNCTION qualidade.medir(p_codigo text, OUT avaliados bigint, OUT falhas bigint, OUT amostra text[])
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_hoje date := (now() AT TIME ZONE 'America/Cuiaba')::date;
    v_max integer;
    v_limite integer;
    v_horas integer;
    v_primeira bigint;
    v_evento audit.evento;
    v_hash_anterior text;
    v_seq_anterior bigint;
BEGIN
    SELECT valor INTO STRICT v_max FROM qualidade.parametro WHERE codigo = 'tamanho_amostra';

    IF p_codigo = 'DQ01' THEN
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT s.protocolo AS id, NOT EXISTS (
                SELECT 1 FROM app.revisao r JOIN app.dicionario_resposta d ON d.id = r.alvo_id
                WHERE r.alvo_tipo = 'dicionario_resposta' AND r.decisao = 'aprovar' AND d.solicitacao_id = s.id
                  AND r.versao = d.versao
                  AND d.versao = (SELECT max(u.versao) FROM app.dicionario_resposta u WHERE u.solicitacao_id = s.id)
            ) AS falha
            FROM app.solicitacao s WHERE s.situacao IN ('aprovada', 'respondida')
        ) x;
    ELSIF p_codigo = 'DQ02' THEN
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT m.id::text AS id, NOT EXISTS (SELECT 1 FROM app.citacao c WHERE c.mensagem_id = m.id) AS falha
            FROM app.mensagem m WHERE m.papel = 'assistente' AND m.teve_evidencia IS TRUE
              AND NOT m.resposta_do_sistema
        ) x;
    ELSIF p_codigo = 'DQ03' THEN
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT v.documento_id AS id, EXISTS (
                SELECT 1 FROM silver.documento_versao o JOIN silver.documento od ON od.id = o.documento_id
                WHERE o.ativa AND od.autorizado AND o.arquivo_id = v.arquivo_id AND o.documento_id <> v.documento_id
            ) AS falha
            FROM silver.documento_versao v JOIN silver.documento vd ON vd.id = v.documento_id
            WHERE v.ativa AND vd.autorizado
        ) x;
    ELSIF p_codigo = 'DQ04' THEN
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT f.id, row_number() OVER (
                PARTITION BY f.documento_id, lower(btrim(regexp_replace(f.afirmacao, '\s+', ' ', 'g'))) ORDER BY f.id
            ) > 1 AS falha
            FROM silver.fato f WHERE f.verificado
        ) x;
    ELSIF p_codigo = 'DQ05' THEN
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT d.id, d.vigencia_fim < v_hoje AS falha FROM silver.documento d WHERE d.situacao = 'vigente' AND d.autorizado
        ) x;
    ELSIF p_codigo = 'DQ06' THEN
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (SELECT f.id, NOT f.verificado AS falha FROM silver.fato f WHERE f.verificado_em IS NOT NULL) x;
    ELSIF p_codigo = 'DQ07' THEN
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT d.id, coalesce(d.data_publicacao > d.data_acesso, false) OR d.data_acesso > v_hoje
                OR coalesce(d.vigencia_fim < d.vigencia_inicio, false) AS falha
            FROM silver.documento d WHERE d.autorizado
        ) x;
    ELSIF p_codigo = 'DQ08' THEN
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT s.protocolo AS id, (
                SELECT h.para FROM app.historico_situacao h WHERE h.solicitacao_id = s.id ORDER BY h.id DESC LIMIT 1
            ) IS DISTINCT FROM s.situacao AS falha
            FROM app.solicitacao s
        ) x;
    ELSIF p_codigo = 'DQ09' THEN
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT d.id, NOT EXISTS (
                SELECT 1 FROM silver.documento_versao v
                WHERE v.documento_id = d.id AND v.ativa AND v.id = d.versao_autorizada_id
            ) AS falha
            FROM silver.documento d WHERE d.autorizado
        ) x;
    ELSIF p_codigo = 'DQ10' THEN
        -- Mesma conferência de audit.verificar_cadeia(), evento a evento: o hash, a ligação ao anterior e a sequência.
        -- Qualquer erro ao conferir (JSON ou data ilegíveis no canônico, por exemplo) também é adulteração.
        FOR v_evento IN SELECT * FROM audit.evento ORDER BY sequencia LOOP
            BEGIN
                IF audit.evento_integro(v_evento) IS NOT TRUE
                    OR v_evento.hash_anterior <> coalesce(v_hash_anterior, repeat('0', 64))
                    OR v_evento.sequencia <> coalesce(v_seq_anterior, 0) + 1 THEN
                    v_primeira := v_evento.sequencia;
                END IF;
            EXCEPTION WHEN OTHERS THEN
                v_primeira := v_evento.sequencia;
            END;
            EXIT WHEN v_primeira IS NOT NULL;
            v_hash_anterior := v_evento.hash;
            v_seq_anterior := v_evento.sequencia;
        END LOOP;
        SELECT count(*), count(*) FILTER (WHERE v_primeira IS NOT NULL AND e.sequencia >= v_primeira)
        INTO avaliados, falhas FROM audit.evento e;
        amostra := CASE WHEN v_primeira IS NULL THEN '{}' ELSE ARRAY[v_primeira::text] END;
    ELSIF p_codigo = 'DQ11' THEN
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT s.protocolo AS id, s.prazo_sla IS NULL OR s.prazo_sla < v_hoje AS falha
            FROM app.solicitacao s WHERE s.situacao = 'aguardando_revisao'
        ) x;
    ELSIF p_codigo = 'DQ12' THEN
        SELECT valor INTO STRICT v_limite FROM qualidade.parametro WHERE codigo = 'dias_acesso_documento';
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (SELECT d.id, d.data_acesso < v_hoje - v_limite AS falha FROM silver.documento d WHERE d.autorizado) x;
    ELSIF p_codigo = 'DQ13' THEN
        -- processando_ate é o PRAZO da trava (início + prazo total + margem), não o início: vencido = a execução já
        -- deveria ter acabado. Sem trava, a referência é a última entrada em em_processamento no histórico
        -- (sem histórico, a criação: a falta de histórico em si é da DQ08).
        SELECT valor INTO STRICT v_limite FROM qualidade.parametro WHERE codigo = 'minutos_execucao_presa';
        SELECT valor INTO STRICT v_horas FROM qualidade.parametro WHERE codigo = 'horas_espera_processamento';
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT s.protocolo AS id,
                   CASE WHEN s.processando_ate IS NOT NULL
                        THEN s.processando_ate < now() - make_interval(mins => v_limite)
                        ELSE coalesce(
                            (SELECT max(h.ocorrido_em) FROM app.historico_situacao h
                             WHERE h.solicitacao_id = s.id AND h.para = 'em_processamento'),
                            s.criado_em) < now() - make_interval(hours => v_horas)
                   END AS falha
            FROM app.solicitacao s WHERE s.situacao = 'em_processamento'
        ) x;
    ELSIF p_codigo = 'DQ14' THEN
        SELECT valor INTO STRICT v_limite FROM qualidade.parametro WHERE codigo = 'dias_quarentena';
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT q.id::text AS id, q.criado_em < now() - make_interval(days => v_limite) AS falha
            FROM quarentena.registro q WHERE q.resolvido_em IS NULL
        ) x;
    ELSE
        RAISE EXCEPTION 'regra % sem cálculo', p_codigo;
    END IF;
    amostra := coalesce(amostra, '{}');
END
$$;

-- ---------------------------------------------------------------- carga da gold

-- Igual à V202612130900, menos o teve_evidencia das interações do chat.
CREATE OR REPLACE FUNCTION gold.carregar() RETURNS jsonb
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
               bool_or(m.teve_evidencia) FILTER (WHERE m.papel = 'assistente' AND NOT m.bloqueada_por_guardrail
                   AND NOT m.resposta_do_sistema) AS teve_evidencia,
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
