-- Indicadores do dashboard e do relatório (#46; RF07, RF08, docs/01 §8). Definições: docs/dados/metricas.md.
-- Padrão único: função STABLE com (p_inicio, p_fim, p_servicos, p_situacoes). Nulo, ou lista vazia, é "todos".
-- Percentuais vão de 0 a 100. Denominador zero dá nulo.

-- ---------------------------------------------------------------- referência e parâmetros

CREATE FUNCTION gold.momento_referencia() RETURNS timestamptz
LANGUAGE sql STABLE AS $$
    SELECT coalesce(max(concluido_em), now()) FROM silver.execucao_pipeline
    WHERE pipeline = 'gold' AND status = 'concluida';
$$;
COMMENT ON FUNCTION gold.momento_referencia() IS
    'Fim da última carga da gold. É o "agora" dos indicadores: o que veio depois ainda não está na gold';

CREATE FUNCTION gold.data_referencia() RETURNS date
LANGUAGE sql STABLE AS $$ SELECT (gold.momento_referencia() AT TIME ZONE 'America/Cuiaba')::date $$;
COMMENT ON FUNCTION gold.data_referencia() IS 'Dia da última carga da gold (America/Cuiaba)';

CREATE FUNCTION gold.prazo_conversa_encerrada() RETURNS interval
LANGUAGE sql IMMUTABLE AS $$ SELECT interval '24 hours' $$;
COMMENT ON FUNCTION gold.prazo_conversa_encerrada() IS
    'Parâmetro da simulação: tempo sem mensagem para a conversa contar como encerrada';

-- ---------------------------------------------------------------- filtros, num lugar só

CREATE FUNCTION gold.solicitacoes_do_filtro(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])
RETURNS SETOF gold.fato_solicitacao
LANGUAGE sql STABLE AS $$
    SELECT * FROM gold.fato_solicitacao f
    WHERE (p_inicio IS NULL OR f.data_recebimento >= p_inicio)
      AND (p_fim IS NULL OR f.data_recebimento <= p_fim)
      AND (coalesce(cardinality(p_servicos), 0) = 0 OR f.servico_codigo = ANY (p_servicos))
      AND (coalesce(cardinality(p_situacoes), 0) = 0 OR f.situacao_codigo = ANY (p_situacoes));
$$;
COMMENT ON FUNCTION gold.solicitacoes_do_filtro(date, date, text[], text[]) IS
    'Base interna dos indicadores: solicitações recebidas no período, por serviço e situação atual';

CREATE FUNCTION gold.revisoes_do_filtro(p_inicio date, p_fim date, p_servicos text[], p_situacoes text[])
RETURNS SETOF gold.fato_revisao
LANGUAGE sql STABLE AS $$
    SELECT r.* FROM gold.fato_revisao r
    JOIN gold.solicitacoes_do_filtro(NULL, NULL, p_servicos, p_situacoes) s USING (protocolo)
    WHERE (p_inicio IS NULL OR r.data >= p_inicio) AND (p_fim IS NULL OR r.data <= p_fim);
$$;
COMMENT ON FUNCTION gold.revisoes_do_filtro(date, date, text[], text[]) IS
    'Base interna dos indicadores: decisões tomadas no período, por serviço e situação atual da solicitação';

CREATE FUNCTION gold.interacoes_do_filtro(p_inicio date, p_fim date, p_servicos text[])
RETURNS SETOF gold.fato_interacao_chat
LANGUAGE sql STABLE AS $$
    SELECT * FROM gold.fato_interacao_chat i
    WHERE (p_inicio IS NULL OR i.data >= p_inicio)
      AND (p_fim IS NULL OR i.data <= p_fim)
      AND (coalesce(cardinality(p_servicos), 0) = 0 OR i.servicos && p_servicos);
$$;
COMMENT ON FUNCTION gold.interacoes_do_filtro(date, date, text[]) IS
    'Base interna dos indicadores: perguntas do chat no período, com ao menos um dos serviços. Chat não tem situação';

-- ---------------------------------------------------------------- gráficos

CREATE FUNCTION gold.kpi_g1(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (dia date, quantidade bigint)
LANGUAGE sql STABLE AS $$
    WITH f AS (SELECT * FROM gold.solicitacoes_do_filtro(p_inicio, p_fim, p_servicos, p_situacoes))
    SELECT t.data, count(f.protocolo)
    FROM gold.dim_tempo t LEFT JOIN f ON f.data_recebimento = t.data
    WHERE t.data >= coalesce(p_inicio, (SELECT min(data_recebimento) FROM f))
      AND t.data <= least(p_fim, greatest((SELECT gold.data_referencia()), (SELECT max(data_recebimento) FROM f)))
    GROUP BY t.data ORDER BY t.data;
$$;
COMMENT ON FUNCTION gold.kpi_g1(date, date, text[], text[]) IS
    'Solicitações por dia de recebimento. Dia sem movimento aparece com zero, até o dia da última carga.';

CREATE FUNCTION gold.kpi_g2(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (servico text, servico_nome text, quantidade bigint, percentual numeric)
LANGUAGE sql STABLE AS $$
    SELECT d.codigo, d.nome, count(*), round(100 * count(*) / sum(count(*)) OVER (), 2)
    FROM gold.solicitacoes_do_filtro(p_inicio, p_fim, p_servicos, p_situacoes) f
    JOIN gold.dim_servico d ON d.codigo = f.servico_codigo
    GROUP BY d.codigo, d.nome ORDER BY count(*) DESC, d.codigo;
$$;
COMMENT ON FUNCTION gold.kpi_g2(date, date, text[], text[]) IS
    'Solicitações recebidas no período, por serviço. Percentual = solicitações do serviço / solicitações do filtro.';

CREATE FUNCTION gold.kpi_g3(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (semana date, situacao text, situacao_nome text, quantidade bigint)
LANGUAGE sql STABLE AS $$
    SELECT t.semana_inicio, d.codigo, d.nome, count(*)
    FROM gold.solicitacoes_do_filtro(p_inicio, p_fim, p_servicos, p_situacoes) f
    JOIN gold.dim_situacao d ON d.codigo = f.situacao_codigo
    JOIN gold.dim_tempo t ON t.data = f.data_recebimento
    GROUP BY t.semana_inicio, d.codigo, d.nome ORDER BY t.semana_inicio, d.codigo;
$$;
COMMENT ON FUNCTION gold.kpi_g3(date, date, text[], text[]) IS
    'Solicitações por semana de recebimento (segunda-feira) e situação atual. Combinação sem solicitação não aparece.';

CREATE FUNCTION gold.kpi_g4(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (servico text, servico_nome text, respondidas bigint, mediana_horas numeric, p90_horas numeric)
LANGUAGE sql STABLE AS $$
    SELECT d.codigo, d.nome, count(*),
           round(percentile_cont(0.5) WITHIN GROUP (ORDER BY f.horas_ate_resposta)::numeric, 2),
           round(percentile_cont(0.9) WITHIN GROUP (ORDER BY f.horas_ate_resposta)::numeric, 2)
    FROM gold.solicitacoes_do_filtro(p_inicio, p_fim, p_servicos, p_situacoes) f
    JOIN gold.dim_servico d ON d.codigo = f.servico_codigo
    WHERE f.horas_ate_resposta IS NOT NULL
    GROUP BY d.codigo, d.nome ORDER BY d.codigo;
$$;
COMMENT ON FUNCTION gold.kpi_g4(date, date, text[], text[]) IS
    'Horas corridas do recebimento à resposta, por serviço: mediana e percentil 90. Só solicitações respondidas, pelo dia do recebimento.';

CREATE FUNCTION gold.kpi_g5(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (semana date, aprovadas bigint, reprovadas bigint, taxa_aprovacao numeric)
LANGUAGE sql STABLE AS $$
    WITH r AS (
        SELECT * FROM gold.revisoes_do_filtro(p_inicio, p_fim, p_servicos, p_situacoes)
        WHERE decisao IN ('aprovar', 'reprovar')
    )
    SELECT t.semana_inicio, count(*) FILTER (WHERE r.decisao = 'aprovar'), count(*) FILTER (WHERE r.decisao = 'reprovar'),
           round(100.0 * count(*) FILTER (WHERE r.decisao = 'aprovar') / nullif(count(r.id), 0), 2)
    FROM gold.dim_tempo t LEFT JOIN r ON r.data = t.data
    WHERE t.data >= coalesce(p_inicio, (SELECT min(data) FROM r))
      AND t.data <= least(p_fim, greatest((SELECT gold.data_referencia()), (SELECT max(data) FROM r)))
    GROUP BY t.semana_inicio ORDER BY t.semana_inicio;
$$;
COMMENT ON FUNCTION gold.kpi_g5(date, date, text[], text[]) IS
    'Decisões por semana (segunda-feira). Taxa = aprovadas / (aprovadas + reprovadas). Pedido de correção não entra. Semana sem decisão tem taxa nula.';

CREATE FUNCTION gold.kpi_g6(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (servico text, servico_nome text, quantidade bigint)
LANGUAGE sql STABLE AS $$
    SELECT d.codigo, d.nome, count(*)
    FROM gold.interacoes_do_filtro(p_inicio, p_fim, p_servicos) i
    JOIN gold.dim_servico d ON d.codigo = ANY (i.servicos)
    WHERE NOT i.teve_evidencia AND (coalesce(cardinality(p_servicos), 0) = 0 OR d.codigo = ANY (p_servicos))
    GROUP BY d.codigo, d.nome ORDER BY count(*) DESC, d.codigo;
$$;
COMMENT ON FUNCTION gold.kpi_g6(date, date, text[], text[]) IS
    'Perguntas do chat respondidas sem evidência no acervo, por serviço. Pergunta com dois serviços conta nos dois. O filtro de situação não se aplica.';

-- ---------------------------------------------------------------- tabelas (T5: schema qualidade, #47)

CREATE FUNCTION gold.tab_t1(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (protocolo text, servico text, servico_nome text, situacao text, situacao_nome text,
    dias_em_aberto integer, prazo date, responsavel text)
LANGUAGE sql STABLE AS $$
    SELECT f.protocolo, v.codigo, v.nome, s.codigo, s.nome, (SELECT gold.data_referencia()) - f.data_recebimento,
           CASE WHEN s.codigo = 'aguardando_complementacao' THEN f.prazo_complementacao ELSE f.prazo_sla END,
           r.pseudonimo
    FROM gold.solicitacoes_do_filtro(p_inicio, p_fim, p_servicos, p_situacoes) f
    JOIN gold.dim_servico v ON v.codigo = f.servico_codigo
    JOIN gold.dim_situacao s ON s.codigo = f.situacao_codigo AND s.aberta
    LEFT JOIN gold.dim_revisor r ON r.id = f.responsavel_id
    ORDER BY f.data_recebimento, f.protocolo;
$$;
COMMENT ON FUNCTION gold.tab_t1(date, date, text[], text[]) IS
    'Solicitações do período ainda abertas, da mais antiga para a mais nova. Prazo: o do solicitante em aguardando_complementacao, o da revisão nas demais.';

CREATE FUNCTION gold.tab_t2(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (servico text, servico_nome text, quantidade bigint, percentual numeric, aprovadas bigint, reprovadas bigint,
    pendentes bigint, mediana_horas numeric)
LANGUAGE sql STABLE AS $$
    SELECT d.codigo, d.nome, count(*), round(100 * count(*) / sum(count(*)) OVER (), 2),
           count(*) FILTER (WHERE EXISTS (
               SELECT 1 FROM gold.fato_revisao r WHERE r.protocolo = f.protocolo AND r.decisao = 'aprovar')),
           count(*) FILTER (WHERE EXISTS (
               SELECT 1 FROM gold.fato_revisao r WHERE r.protocolo = f.protocolo AND r.decisao = 'reprovar')),
           count(*) FILTER (WHERE s.aberta),
           round(percentile_cont(0.5) WITHIN GROUP (ORDER BY f.horas_ate_resposta)::numeric, 2)
    FROM gold.solicitacoes_do_filtro(p_inicio, p_fim, p_servicos, p_situacoes) f
    JOIN gold.dim_servico d ON d.codigo = f.servico_codigo
    JOIN gold.dim_situacao s ON s.codigo = f.situacao_codigo
    GROUP BY d.codigo, d.nome ORDER BY count(*) DESC, d.codigo;
$$;
COMMENT ON FUNCTION gold.tab_t2(date, date, text[], text[]) IS
    'Solicitações recebidas no período, por serviço. Aprovadas e reprovadas: solicitações com ao menos uma decisão desse tipo; a mesma pode estar nas duas. Pendentes: ainda abertas.';

CREATE FUNCTION gold.tab_t3(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (revisor text, em_analise bigint, vencendo bigint, vencidas bigint)
LANGUAGE sql STABLE AS $$
    WITH limite AS (
        SELECT (SELECT gold.data_referencia()) AS hoje, (
            SELECT data FROM gold.dim_tempo WHERE data > (SELECT gold.data_referencia()) AND extract(isodow FROM data) < 6
            ORDER BY data OFFSET 1 LIMIT 1) AS d2
    )
    SELECT r.pseudonimo, count(*), count(*) FILTER (WHERE f.prazo_sla BETWEEN l.hoje AND l.d2),
           count(*) FILTER (WHERE f.prazo_sla < l.hoje)
    FROM gold.solicitacoes_do_filtro(p_inicio, p_fim, p_servicos, p_situacoes) f
    CROSS JOIN limite l
    LEFT JOIN gold.dim_revisor r ON r.id = f.responsavel_id
    WHERE f.situacao_codigo IN ('aguardando_revisao', 'em_correcao')
    GROUP BY r.id, r.pseudonimo ORDER BY r.id NULLS LAST;
$$;
COMMENT ON FUNCTION gold.tab_t3(date, date, text[], text[]) IS
    'Solicitações do período em aguardando_revisao ou em_correcao, por responsável. Vencendo: prazo de hoje até 2 dias úteis à frente. Revisor nulo: ninguém assumiu.';

CREATE FUNCTION gold.tab_t4(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (servico text, servico_nome text, frequencia bigint, ultima_ocorrencia date)
LANGUAGE sql STABLE AS $$
    SELECT d.codigo, d.nome, count(*), max(i.data)
    FROM gold.interacoes_do_filtro(p_inicio, p_fim, p_servicos) i
    JOIN gold.dim_servico d ON d.codigo = ANY (i.servicos)
    WHERE NOT i.teve_evidencia AND (coalesce(cardinality(p_servicos), 0) = 0 OR d.codigo = ANY (p_servicos))
    GROUP BY d.codigo, d.nome ORDER BY count(*) DESC, d.codigo;
$$;
COMMENT ON FUNCTION gold.tab_t4(date, date, text[], text[]) IS
    'Perguntas do chat respondidas sem evidência, por serviço, com a data da última. O texto da pergunta ainda não está disponível. O filtro de situação não se aplica.';

CREATE FUNCTION gold.tab_t6(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (documento_id text, titulo text, vigencia text, vigencia_inicio date, vigencia_fim date, citacoes bigint,
    ultima_atualizacao date)
LANGUAGE sql STABLE AS $$
    SELECT d.id, d.titulo, d.situacao, d.vigencia_inicio, d.vigencia_fim, count(*), d.conteudo_atualizado_em
    FROM gold.interacoes_do_filtro(p_inicio, p_fim, p_servicos) i
    JOIN gold.fato_citacao c USING (conversa_id, numero)
    JOIN gold.dim_documento d ON d.id = c.documento_id
    GROUP BY d.id ORDER BY count(*) DESC, d.id;
$$;
COMMENT ON FUNCTION gold.tab_t6(date, date, text[], text[]) IS
    'Citações nas respostas do chat, por documento. Duas citações do mesmo documento na mesma resposta contam duas vezes. O filtro de situação não se aplica.';

-- ---------------------------------------------------------------- indicadores (schema Indicador do contrato)

CREATE FUNCTION gold.indicadores(
    p_inicio date DEFAULT NULL, p_fim date DEFAULT NULL, p_servicos text[] DEFAULT NULL, p_situacoes text[] DEFAULT NULL)
RETURNS TABLE (codigo text, nome text, valor numeric, unidade text, numerador numeric, denominador numeric, definicao text)
LANGUAGE sql STABLE AS $$
    WITH solicitacoes AS (
        SELECT count(*) AS total, count(*) FILTER (WHERE d.aberta) AS abertas, coalesce(sum(f.custo_usd), 0) AS custo,
               round(percentile_cont(0.5) WITHIN GROUP (ORDER BY f.horas_ate_resposta)::numeric, 2) AS mediana,
               count(*) FILTER (WHERE EXISTS (SELECT 1 FROM gold.fato_transicao t
                   WHERE t.protocolo = f.protocolo AND t.para = 'aguardando_complementacao')) AS complementadas
        FROM gold.solicitacoes_do_filtro(p_inicio, p_fim, p_servicos, p_situacoes) f
        JOIN gold.dim_situacao d ON d.codigo = f.situacao_codigo
    ), revisoes AS (
        SELECT count(*) FILTER (WHERE decisao = 'aprovar') AS aprovadas,
               count(*) FILTER (WHERE decisao IN ('aprovar', 'reprovar')) AS julgadas,
               count(*) FILTER (WHERE data <= prazo_sla) AS no_prazo, count(prazo_sla) AS com_prazo
        FROM gold.revisoes_do_filtro(p_inicio, p_fim, p_servicos, p_situacoes)
    ), interacoes AS (
        SELECT count(*) FILTER (WHERE NOT teve_evidencia) AS sem_evidencia,
               count(*) FILTER (WHERE avaliacao = 'positivo') AS positivas, count(avaliacao) AS avaliadas
        FROM gold.interacoes_do_filtro(p_inicio, p_fim, p_servicos)
    ), conversa AS (
        -- A conversa entra inteira: o período vale para a última mensagem, e o serviço, para qualquer pergunta.
        SELECT max(ocorrida_em) <= (SELECT gold.momento_referencia()) - gold.prazo_conversa_encerrada()
                   AND NOT bool_or(conversa_com_solicitacao)
                   AND NOT coalesce(bool_or(avaliacao = 'negativo'), false) AS resolvida,
               sum(custo_usd) AS custo
        FROM gold.fato_interacao_chat
        GROUP BY conversa_id
        HAVING (p_inicio IS NULL OR max(data) >= p_inicio) AND (p_fim IS NULL OR max(data) <= p_fim)
           AND (coalesce(cardinality(p_servicos), 0) = 0 OR bool_or(servicos && p_servicos))
    ), conversas AS (
        SELECT count(*) AS total, count(*) FILTER (WHERE resolvida) AS resolvidas, coalesce(sum(custo), 0) AS custo
        FROM conversa
    ), cobertura AS (
        SELECT count(*) AS servicos, count(*) FILTER (WHERE (
                   SELECT count(*) FROM gold.dim_documento d
                   WHERE v.codigo = ANY (d.servicos) AND d.autorizado AND d.situacao IN ('vigente', 'alterado')
                     AND (d.vigencia_inicio IS NULL OR d.vigencia_inicio <= (SELECT gold.data_referencia()))
                     AND (d.vigencia_fim IS NULL OR d.vigencia_fim >= (SELECT gold.data_referencia()))) >= 3) AS cobertos
        FROM gold.dim_servico v
        WHERE v.codigo LIKE 'SEP%' AND (coalesce(cardinality(p_servicos), 0) = 0 OR v.codigo = ANY (p_servicos))
    ), carga AS (
        SELECT (SELECT (resumo ->> 'chamadas_sem_custo')::bigint FROM silver.execucao_pipeline
                WHERE pipeline = 'gold' AND status = 'concluida'
                ORDER BY concluido_em DESC LIMIT 1) AS chamadas_sem_custo
    ), soma AS (
        -- Com filtro de situação, só solicitações: conversa não tem situação.
        SELECT s.custo + CASE WHEN so_solicitacoes THEN 0 ELSE c.custo END AS total,
               s.total + CASE WHEN so_solicitacoes THEN 0 ELSE c.total END AS atendimentos
        FROM solicitacoes s, conversas c, (SELECT coalesce(cardinality(p_situacoes), 0) > 0 AS so_solicitacoes) x
    ), custo AS (
        -- Soma zero com chamada sem custo quer dizer "não sei", e não "de graça".
        SELECT CASE WHEN total = 0 AND chamadas_sem_custo > 0 THEN NULL ELSE total END AS total, atendimentos
        FROM soma, carga
    ), linhas (ordem, codigo, nome, unidade, valor, numerador, denominador, definicao) AS (
        SELECT 1, 'solicitacoes_recebidas', 'Solicitações recebidas', 'contagem', total, NULL::numeric, NULL::numeric,
               'Solicitações recebidas no período.' FROM solicitacoes
        UNION ALL
        SELECT 2, 'pendencias_abertas', 'Pendências abertas', 'contagem', abertas, NULL, NULL,
               'Solicitações recebidas no período que ainda estão abertas.' FROM solicitacoes
        UNION ALL
        SELECT 3, 'tempo_mediano_resposta', 'Tempo mediano até a resposta', 'horas', mediana, NULL, NULL,
               'Mediana das horas corridas do recebimento à resposta, só das solicitações respondidas.' FROM solicitacoes
        UNION ALL
        SELECT 4, 'taxa_aprovacao', 'Taxa de aprovação de minutas', 'percentual', NULL, aprovadas, julgadas,
               'Minutas aprovadas / (aprovadas + reprovadas), pela data da decisão.' FROM revisoes
        UNION ALL
        SELECT 5, 'cumprimento_sla', 'Cumprimento de SLA', 'percentual', NULL, no_prazo, com_prazo,
               'Minutas revisadas dentro do prazo / minutas revisadas com prazo definido, pela data da decisão. Pedido de correção também é revisão.'
        FROM revisoes
        UNION ALL
        SELECT 6, 'taxa_complementacao', 'Taxa de complementação', 'percentual', NULL, complementadas, total,
               'Solicitações recebidas no período que passaram por aguardando_complementacao / solicitações recebidas.'
        FROM solicitacoes
        UNION ALL
        SELECT 7, 'resolucao_sem_escalonamento', 'Resolução sem escalonamento', 'percentual', NULL, resolvidas, total,
               'Conversas encerradas (24 horas sem mensagem), sem solicitação e sem avaliação negativa / total de conversas. Vale a data da última mensagem. O filtro de situação não se aplica.'
        FROM conversas
        UNION ALL
        SELECT 8, 'satisfacao', 'Satisfação', 'percentual', NULL, positivas, avaliadas,
               'Respostas avaliadas como positivas / respostas avaliadas, pela data da resposta. O filtro de situação não se aplica.'
        FROM interacoes
        UNION ALL
        SELECT 9, 'perguntas_sem_evidencia', 'Perguntas sem evidência', 'contagem', sem_evidencia, NULL, NULL,
               'Perguntas do chat respondidas sem evidência no acervo, cada uma contada uma vez. O filtro de situação não se aplica.'
        FROM interacoes
        UNION ALL
        SELECT 10, 'cobertura_acervo', 'Cobertura do acervo', 'percentual', NULL, cobertos, servicos,
               'Serviços com ao menos 3 documentos em vigor e autorizados / serviços do filtro. Retrato do acervo na última carga: período e situação não se aplicam.'
        FROM cobertura
        UNION ALL
        SELECT 11, 'custo_medio_atendimento', 'Custo médio por atendimento', 'dolares', NULL, total, atendimentos,
               'Custo conhecido das chamadas de IA / atendimentos. Se houver chamadas sem custo, o valor real pode ser maior. Atendimento é cada solicitação e cada conversa. Com filtro de situação, só solicitações.'
        FROM custo
        UNION ALL
        SELECT 12, 'chamadas_sem_custo', 'Chamadas de IA sem custo conhecido', 'contagem', chamadas_sem_custo, NULL, NULL,
               'Chamadas de IA com custo desconhecido, que ficam fora do custo médio. Total geral na última carga: nenhum filtro se aplica.'
        FROM carga
    )
    SELECT codigo, nome,
           CASE unidade
               WHEN 'percentual' THEN round(100 * numerador / nullif(denominador, 0), 2)
               WHEN 'dolares' THEN round(numerador / nullif(denominador, 0), 6)
               ELSE valor
           END,
           unidade, numerador, denominador, definicao
    FROM linhas ORDER BY ordem;
$$;
COMMENT ON FUNCTION gold.indicadores(date, date, text[], text[]) IS
    'Números do topo do dashboard e indicadores de docs/01 §8.3, no formato Indicador do contrato';

-- ---------------------------------------------------------------- snapshot

CREATE FUNCTION gold.snapshot_indicadores(filtros jsonb DEFAULT '{}') RETURNS jsonb
LANGUAGE plpgsql STABLE AS $$
DECLARE
    v_inicio     date;
    v_fim        date;
    v_servicos   text[];
    v_situacoes  text[];
    v_invalidos  text;
    v_codigo     text;
    v_funcao     text;
    v_linhas     jsonb;
    v_visoes     jsonb := '{}';
    v_conteudo   jsonb;
BEGIN
    -- Filtro desconhecido não pode ser ignorado: o número sairia como se tivesse sido filtrado.
    SELECT string_agg(c, ', ') INTO v_invalidos FROM jsonb_object_keys(filtros) c
    WHERE c NOT IN ('inicio', 'fim', 'servicos', 'situacoes');
    IF v_invalidos IS NOT NULL THEN
        RAISE EXCEPTION 'filtro desconhecido: %', v_invalidos USING ERRCODE = 'invalid_parameter_value';
    END IF;
    -- Só AAAA-MM-DD: o cast aceitaria 'today' e 'infinity' e leria 05/11/2026 conforme a sessão.
    SELECT string_agg(d, ', ') INTO v_invalidos FROM unnest(ARRAY[filtros ->> 'inicio', filtros ->> 'fim']) d
    WHERE d !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$';
    IF v_invalidos IS NOT NULL THEN
        RAISE EXCEPTION 'data inválida (use AAAA-MM-DD): %', v_invalidos USING ERRCODE = 'invalid_parameter_value';
    END IF;
    BEGIN
        v_inicio := filtros ->> 'inicio';
        v_fim := filtros ->> 'fim';
    EXCEPTION WHEN datetime_field_overflow OR invalid_datetime_format THEN
        RAISE EXCEPTION 'data inexistente: %', SQLERRM USING ERRCODE = 'invalid_parameter_value';
    END;
    IF v_inicio > v_fim THEN
        RAISE EXCEPTION 'período inválido: início % depois do fim %', v_inicio, v_fim
            USING ERRCODE = 'invalid_parameter_value';
    END IF;

    -- Ordem e repetição não mudam o filtro, então também não mudam o hash. Lista vazia vira nulo.
    SELECT array_agg(DISTINCT x ORDER BY x) INTO v_servicos
    FROM jsonb_array_elements_text(nullif(filtros -> 'servicos', 'null')) x;
    SELECT array_agg(DISTINCT x ORDER BY x) INTO v_situacoes
    FROM jsonb_array_elements_text(nullif(filtros -> 'situacoes', 'null')) x;
    -- O coalesce existe porque string_agg pula nulos, e [null] passaria.
    SELECT string_agg(coalesce(x, 'null'), ', ') INTO v_invalidos FROM (
        SELECT x FROM unnest(v_servicos) x WHERE NOT EXISTS (SELECT 1 FROM gold.dim_servico WHERE codigo = x)
        UNION ALL
        SELECT x FROM unnest(v_situacoes) x WHERE NOT EXISTS (SELECT 1 FROM gold.dim_situacao WHERE codigo = x)
    ) i;
    IF v_invalidos IS NOT NULL THEN
        RAISE EXCEPTION 'serviço ou situação desconhecida: %', v_invalidos USING ERRCODE = 'invalid_parameter_value';
    END IF;

    FOR v_codigo, v_funcao IN VALUES ('indicadores', 'indicadores'), ('G1', 'kpi_g1'), ('G2', 'kpi_g2'), ('G3', 'kpi_g3'),
        ('G4', 'kpi_g4'), ('G5', 'kpi_g5'), ('G6', 'kpi_g6'), ('T2', 'tab_t2'), ('T4', 'tab_t4')
    LOOP
        EXECUTE format('SELECT coalesce(jsonb_agg(to_jsonb(t) - ''ordinality'' ORDER BY ordinality), ''[]'')'
            ' FROM gold.%I($1, $2, $3, $4) WITH ORDINALITY t', v_funcao)
            INTO v_linhas USING v_inicio, v_fim, v_servicos, v_situacoes;
        v_visoes := v_visoes || jsonb_build_object(v_codigo, v_linhas);
    END LOOP;

    -- T1, T3 e T6 vão sem protocolo, pseudônimo e título: o resultado é enviado ao LLM.
    SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY servico, situacao), '[]') INTO v_linhas FROM (
        SELECT servico, servico_nome, situacao, situacao_nome, count(*) AS quantidade,
               count(*) FILTER (WHERE prazo < (SELECT gold.data_referencia())) AS vencidas,
               max(dias_em_aberto) AS maior_tempo_em_dias
        FROM gold.tab_t1(v_inicio, v_fim, v_servicos, v_situacoes) GROUP BY 1, 2, 3, 4
    ) x;
    v_visoes := v_visoes || jsonb_build_object('T1', v_linhas);
    SELECT jsonb_agg(to_jsonb(x)) INTO v_linhas FROM (
        SELECT count(revisor) AS revisores, coalesce(sum(em_analise), 0) AS em_analise,
               coalesce(sum(vencendo), 0) AS vencendo, coalesce(sum(vencidas), 0) AS vencidas,
               coalesce(sum(em_analise) FILTER (WHERE revisor IS NULL), 0) AS sem_responsavel
        FROM gold.tab_t3(v_inicio, v_fim, v_servicos, v_situacoes)
    ) x;
    v_visoes := v_visoes || jsonb_build_object('T3', v_linhas);
    SELECT coalesce(jsonb_agg(to_jsonb(x) ORDER BY citacoes DESC, documento_id), '[]') INTO v_linhas FROM (
        SELECT documento_id, vigencia, vigencia_inicio, vigencia_fim, citacoes, ultima_atualizacao
        FROM gold.tab_t6(v_inicio, v_fim, v_servicos, v_situacoes)
    ) x;
    v_visoes := v_visoes || jsonb_build_object('T6', v_linhas);

    v_conteudo := jsonb_build_object(
        'filtros', jsonb_strip_nulls(jsonb_build_object(
            'inicio', v_inicio, 'fim', v_fim, 'servicos', v_servicos, 'situacoes', v_situacoes)),
        'data_referencia', (SELECT gold.data_referencia()),
        'indicadores', v_visoes -> 'indicadores',
        'visualizacoes', v_visoes - 'indicadores');
    RETURN v_conteudo || jsonb_build_object(
        'versao_dados', encode(sha256(convert_to(v_conteudo::text, 'UTF8')), 'hex'),
        'gerado_em', now());
END
$$;
COMMENT ON FUNCTION gold.snapshot_indicadores(jsonb) IS
    'Todos os indicadores num só JSON, única entrada do LLM no relatório (docs/01 §8.4). Filtros: inicio, fim, servicos, situacoes. versao_dados é o SHA-256 do conteúdo, sem gerado_em';

-- A API só executa; nada para PUBLIC.
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA gold FROM PUBLIC;
GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA gold TO seplag_app;
