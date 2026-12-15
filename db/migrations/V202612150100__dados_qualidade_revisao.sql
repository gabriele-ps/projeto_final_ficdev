-- Qualidade de dados: correções da revisão pós-merge do #111 (#208; RF07, RNF-LGPD-06, RNF-LGPD-08).
-- A V202612131000 já foi mergeada e não é editada: aqui ficam a DQ13 refeita, o denominador da DQ14, textos,
-- a amostra fora do alcance da API, o papel efetivo em executado_por e a retenção das execuções.
-- Idempotente: CREATE OR REPLACE, UPDATE e INSERT ... ON CONFLICT.

-- ---------------------------------------------------------------- parâmetros novos

INSERT INTO qualidade.parametro (codigo, valor, unidade, simulacao, fonte) VALUES
    ('horas_espera_processamento', 26, 'horas', true,
     'Prazo interno da simulação: sem trava, a solicitação pode esperar a rotina diária (até 24 h); 2 h de folga para a rotina percorrer a fila'),
    ('dias_retencao_qualidade', 90, 'dias', true,
     'Escolha de projeto (RNF-LGPD-06): execuções e resultados da qualidade são log técnico; a última execução concluída é sempre mantida')
ON CONFLICT (codigo) DO NOTHING;

UPDATE qualidade.parametro
SET fonte = 'Prazo interno da simulação: tolerância depois do vencimento da trava (processando_ate) antes de considerar a execução morta'
WHERE codigo = 'minutos_execucao_presa';

-- ---------------------------------------------------------------- textos das regras

UPDATE qualidade.regra SET
    nome = 'Solicitação presa em processamento',
    descricao = 'Solicitações em processamento não devem ficar paradas. Falha: a trava da execução (processando_ate) venceu há mais que minutos_execucao_presa, ou seja, a execução morreu sem liberar; ou não há trava e a solicitação entrou em processamento há mais que horas_espera_processamento (a espera normal pela rotina diária fica dentro do limite).',
    como_corrigir = 'Ver processando_execucao_id e os logs da execução. Se ela morreu (por exemplo, no tempo limite da função), disparar a retomada da solicitação. Sem trava e parada além do limite: conferir se a rotina diária rodou.'
WHERE codigo = 'DQ13';

UPDATE qualidade.regra SET
    descricao = 'Itens rejeitados na ingestão devem ser tratados dentro do parâmetro dias_quarentena. Avaliados: só os itens não resolvidos. Falha: não resolvido e mais antigo que o limite. Item reaberto conta desde a primeira ocorrência.'
WHERE codigo = 'DQ14';

UPDATE qualidade.regra SET
    descricao = 'Documento autorizado com situação vigente deve ter o fim da vigência hoje ou depois, ou em branco. Falha: o fim da vigência já passou.'
WHERE codigo = 'DQ05';

-- ---------------------------------------------------------------- cálculo das regras

-- Igual à V202612131000, menos DQ13 e DQ14. Toda consulta é fixa e a amostra traz só identificadores técnicos.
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
COMMENT ON FUNCTION qualidade.medir(text) IS
    'Calcula uma regra: registros avaliados, falhas e amostra de identificadores. Uso exclusivo de qualidade.avaliar(), que a chama com os direitos do dono';

-- Roda todas as regras ativas, grava o resultado e apaga as execuções além da retenção.
CREATE OR REPLACE FUNCTION qualidade.avaliar() RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_execucao uuid := gen_random_uuid();
    v_regra text;
    v_medida record;
    v_erros integer := 0;
    v_retencao integer;
    -- Dentro do SECURITY DEFINER, current_user é o dono; o GUC role continua com o SET ROLE de quem chamou.
    v_papel text := coalesce(nullif(current_setting('role'), 'none'), session_user);
BEGIN
    -- Duas avaliações ao mesmo tempo apenas esperam uma pela outra.
    PERFORM pg_advisory_xact_lock(7300000047);
    INSERT INTO qualidade.execucao (id, executado_por) VALUES (v_execucao, v_papel);
    FOR v_regra IN SELECT codigo FROM qualidade.regra WHERE ativa ORDER BY codigo LOOP
        BEGIN
            SELECT * INTO v_medida FROM qualidade.medir(v_regra);
            INSERT INTO qualidade.resultado (execucao_id, regra_codigo, situacao, avaliados, falhas, conformidade, amostra)
            VALUES (
                v_execucao, v_regra,
                CASE WHEN v_medida.avaliados = 0 THEN 'sem_registros' ELSE 'avaliada' END,
                v_medida.avaliados, v_medida.falhas,
                CASE WHEN v_medida.avaliados > 0
                     THEN trunc(100.0 * (v_medida.avaliados - v_medida.falhas) / v_medida.avaliados, 2) END,
                v_medida.amostra);
        EXCEPTION WHEN OTHERS THEN
            INSERT INTO qualidade.resultado (execucao_id, regra_codigo, situacao, erro_sqlstate)
            VALUES (v_execucao, v_regra, 'erro', SQLSTATE);
            v_erros := v_erros + 1;
        END;
    END LOOP;
    UPDATE qualidade.execucao
    SET status = CASE WHEN v_erros = 0 THEN 'concluida' ELSE 'concluida_com_erros' END,
        concluida_em = clock_timestamp()
    WHERE id = v_execucao;

    -- Retenção (RNF-LGPD-06): os resultados saem junto, pela chave estrangeira com ON DELETE CASCADE.
    -- A última execução concluída (a da T5) nunca sai.
    SELECT valor INTO STRICT v_retencao FROM qualidade.parametro WHERE codigo = 'dias_retencao_qualidade';
    DELETE FROM qualidade.execucao e
    WHERE e.iniciada_em < now() - make_interval(days => v_retencao)
      AND e.id IS DISTINCT FROM (
          SELECT u.id FROM qualidade.execucao u WHERE u.concluida_em IS NOT NULL ORDER BY u.iniciada_em DESC LIMIT 1);
    RETURN v_execucao;
END
$$;
COMMENT ON FUNCTION qualidade.avaliar() IS
    'Mede todas as regras ativas, apaga execuções além de dias_retencao_qualidade (mantendo a última concluída) e devolve o id da execução. A rotina diária deverá chamá-la com o papel seplag_app (depende do Núcleo; ainda não chama)';

COMMENT ON TABLE qualidade.execucao IS
    'Uma linha por chamada de qualidade.avaliar(). Retenção: dias_retencao_qualidade (90 dias), apagada pela própria avaliar(); a última execução concluída é sempre mantida';
COMMENT ON COLUMN qualidade.execucao.executado_por IS
    'Papel de banco efetivo de quem chamou a avaliação (o SET ROLE; sem ele, o usuário da sessão). Nome técnico, não é pessoa';
COMMENT ON TABLE qualidade.resultado IS
    'Resultado de cada regra em cada execução. Falha ao medir é erro, nunca 100%. Retenção: sai junto com a execução (dias_retencao_qualidade)';
COMMENT ON COLUMN qualidade.resultado.amostra IS
    'Até tamanho_amostra identificadores técnicos de registros com falha (id, protocolo, sequência). Nunca texto nem dado pessoal. Fora do alcance da API: seplag_app não lê esta coluna';

-- ---------------------------------------------------------------- permissões

-- PUBLIC não tem nada no schema (ACL explícita, independente do padrão do servidor).
REVOKE ALL ON SCHEMA qualidade FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA qualidade FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA qualidade FROM PUBLIC;
GRANT EXECUTE ON FUNCTION qualidade.avaliar() TO seplag_app;

-- A amostra fica fora do alcance da API (RNF-LGPD-08): seplag_app lê as demais colunas.
-- A vw_t5 não usa a amostra e roda com os direitos do dono, então continua legível.
REVOKE SELECT ON qualidade.resultado FROM seplag_app;
GRANT SELECT (execucao_id, regra_codigo, situacao, avaliados, falhas, conformidade, erro_sqlstate, medido_em)
    ON qualidade.resultado TO seplag_app;
