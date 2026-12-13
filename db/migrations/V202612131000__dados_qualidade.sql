-- Qualidade de dados: regras DQ, execuções, resultados e view da tabela T5 (#47; RF07, docs/01 §8, docs/02 §12).
-- O banco já impede muita coisa com CHECK, UNIQUE e FK. As regras abaixo procuram o que ele não consegue impedir.
-- As consultas de cada regra ficam em qualidade.medir(), no código versionado: nenhuma tabela guarda SQL.

CREATE TABLE qualidade.regra (
    codigo       text PRIMARY KEY CHECK (codigo ~ '^DQ[0-9]{2}$'),
    nome         text NOT NULL,
    dimensao     text NOT NULL CHECK (dimensao IN ('completude', 'unicidade', 'validade', 'consistencia', 'atualidade')),
    descricao    text NOT NULL,
    severidade   text NOT NULL CHECK (severidade IN ('alta', 'media', 'baixa')),
    como_corrigir text NOT NULL,
    ativa        boolean NOT NULL DEFAULT true
);
COMMENT ON TABLE qualidade.regra IS 'Regras de qualidade de dados. O cálculo de cada uma está em qualidade.medir(), com o mesmo código';
COMMENT ON COLUMN qualidade.regra.codigo IS 'Código da regra (DQ01, DQ02...)';
COMMENT ON COLUMN qualidade.regra.nome IS 'Nome curto, mostrado na tabela T5';
COMMENT ON COLUMN qualidade.regra.dimensao IS 'Dimensão de qualidade avaliada';
COMMENT ON COLUMN qualidade.regra.descricao IS 'O que a regra confere e o que conta como falha, em linguagem simples';
COMMENT ON COLUMN qualidade.regra.severidade IS 'Gravidade de uma falha: alta, media ou baixa';
COMMENT ON COLUMN qualidade.regra.como_corrigir IS 'Primeiro passo para investigar e corrigir quando a regra falha';
COMMENT ON COLUMN qualidade.regra.ativa IS 'Regra desligada não é medida nem aparece na T5';

CREATE TABLE qualidade.parametro (
    codigo     text PRIMARY KEY,
    valor      integer NOT NULL CHECK (valor >= 0),
    unidade    text NOT NULL,
    simulacao  boolean NOT NULL,
    fonte      text NOT NULL
);
COMMENT ON TABLE qualidade.parametro IS 'Prazos e limites usados pelas regras. É o único lugar onde eles ficam';
COMMENT ON COLUMN qualidade.parametro.codigo IS 'Nome do parâmetro';
COMMENT ON COLUMN qualidade.parametro.valor IS 'Valor inteiro, na unidade indicada';
COMMENT ON COLUMN qualidade.parametro.unidade IS 'Unidade do valor (dias, minutos, itens)';
COMMENT ON COLUMN qualidade.parametro.simulacao IS 'Verdadeiro quando o valor é prazo interno da simulação, sem fonte oficial';
COMMENT ON COLUMN qualidade.parametro.fonte IS 'De onde vem o valor, ou por que é simulação';

INSERT INTO qualidade.parametro (codigo, valor, unidade, simulacao, fonte) VALUES
    ('dias_acesso_documento', 180, 'dias', true, 'Prazo interno da simulação: sem fonte oficial para a frequência de reconferência do acervo'),
    ('minutos_execucao_presa', 30, 'minutos', true, 'Prazo interno da simulação: tempo máximo esperado de uma execução do agente'),
    ('dias_quarentena', 7, 'dias', true, 'Prazo interno da simulação: tempo para tratar um item da quarentena'),
    ('tamanho_amostra', 10, 'itens', true, 'Escolha de projeto: identificadores guardados por regra e por execução')
ON CONFLICT DO NOTHING;

CREATE TABLE qualidade.execucao (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    status        text NOT NULL DEFAULT 'em_andamento' CHECK (status IN ('em_andamento', 'concluida', 'concluida_com_erros')),
    executado_por text NOT NULL,
    iniciada_em   timestamptz NOT NULL DEFAULT clock_timestamp(),
    concluida_em  timestamptz,
    CHECK ((status = 'em_andamento') = (concluida_em IS NULL))
);
COMMENT ON TABLE qualidade.execucao IS 'Uma linha por chamada de qualidade.avaliar()';
COMMENT ON COLUMN qualidade.execucao.id IS 'Identificador da execução';
COMMENT ON COLUMN qualidade.execucao.status IS 'concluida_com_erros: alguma regra falhou ao ser medida; as demais foram medidas';
COMMENT ON COLUMN qualidade.execucao.executado_por IS 'Usuário de banco que chamou a avaliação (nome técnico, não é pessoa)';
COMMENT ON COLUMN qualidade.execucao.iniciada_em IS 'Início da avaliação';
COMMENT ON COLUMN qualidade.execucao.concluida_em IS 'Fim da avaliação';

CREATE TABLE qualidade.resultado (
    execucao_id    uuid NOT NULL REFERENCES qualidade.execucao ON DELETE CASCADE,
    regra_codigo   text NOT NULL REFERENCES qualidade.regra,
    situacao       text NOT NULL CHECK (situacao IN ('avaliada', 'sem_registros', 'erro')),
    avaliados      bigint CHECK (avaliados >= 0),
    falhas         bigint CHECK (falhas >= 0),
    conformidade   numeric(5,2) CHECK (conformidade BETWEEN 0 AND 100),
    amostra        text[] NOT NULL DEFAULT '{}',
    erro_sqlstate  text,
    medido_em      timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (execucao_id, regra_codigo),
    CONSTRAINT ck_resultado_situacao CHECK (
        CASE situacao
            WHEN 'avaliada' THEN avaliados > 0 AND falhas <= avaliados AND conformidade IS NOT NULL AND erro_sqlstate IS NULL
                AND (conformidade = 100) = (falhas = 0)
            WHEN 'sem_registros' THEN avaliados = 0 AND falhas = 0 AND conformidade IS NULL AND erro_sqlstate IS NULL
            ELSE avaliados IS NULL AND falhas IS NULL AND conformidade IS NULL AND erro_sqlstate IS NOT NULL
        END)
);
COMMENT ON TABLE qualidade.resultado IS 'Resultado de cada regra em cada execução. Falha ao medir é erro, nunca 100%';
COMMENT ON COLUMN qualidade.resultado.execucao_id IS 'Execução a que o resultado pertence';
COMMENT ON COLUMN qualidade.resultado.regra_codigo IS 'Regra medida';
COMMENT ON COLUMN qualidade.resultado.situacao IS 'avaliada, sem_registros (nada a avaliar, conformidade nula) ou erro (não foi possível medir)';
COMMENT ON COLUMN qualidade.resultado.avaliados IS 'Registros que a regra examinou. Nulo em caso de erro';
COMMENT ON COLUMN qualidade.resultado.falhas IS 'Registros que violam a regra. Nulo em caso de erro';
COMMENT ON COLUMN qualidade.resultado.conformidade IS 'Percentual de registros sem falha, de 0 a 100, truncado (100 só se não há falha). Nulo quando não há registros ou houve erro';
COMMENT ON COLUMN qualidade.resultado.amostra IS 'Até tamanho_amostra identificadores técnicos de registros com falha (id, protocolo, sequência). Nunca texto nem dado pessoal';
COMMENT ON COLUMN qualidade.resultado.erro_sqlstate IS 'Código SQLSTATE do erro ao medir. A mensagem não é guardada, pois pode conter valores dos dados';
COMMENT ON COLUMN qualidade.resultado.medido_em IS 'Quando a regra foi medida';
CREATE INDEX ix_resultado_regra ON qualidade.resultado (regra_codigo, medido_em DESC);

INSERT INTO qualidade.regra (codigo, nome, dimensao, descricao, severidade, como_corrigir) VALUES
    ('DQ01', 'Aprovação sem revisão registrada', 'completude',
     'Solicitações aprovadas ou respondidas precisam ter uma decisão de aprovar em app.revisao para a versão mais recente do dicionário. Falha: a mais recente não foi aprovada (inclusive se só uma anterior foi).',
     'alta', 'Procurar quem mudou a situação sem passar pela revisão (audit.evento) e abrir correção com o Núcleo. Não crie a revisão depois, para não forjar a decisão.'),
    ('DQ02', 'Resposta com evidência sem citação', 'completude',
     'Respostas do assistente marcadas com evidência precisam ter ao menos uma citação. Falha: marcada com evidência e sem citação.',
     'alta', 'Verificar com o Squad IA se a gravação das citações falhou ou se a marca de evidência foi aplicada sem fonte.'),
    ('DQ03', 'Mesmo arquivo em documentos diferentes', 'unicidade',
     'Entre documentos autorizados, duas versões ativas de documentos diferentes não deveriam apontar para o mesmo arquivo. Falha: o arquivo é compartilhado.',
     'baixa', 'Conferir com o curador. A mesma lei pode constar legitimamente em vários lotes: nesse caso, aceite o caso e deixe só um documento autorizado; se for cópia, retire a autorização do duplicado.'),
    ('DQ04', 'Fatos repetidos', 'unicidade',
     'Entre os fatos verificados, um documento não deve ter duas afirmações iguais (sem diferença de maiúsculas e espaços). Falha: a segunda e as seguintes.',
     'baixa', 'Remover a repetição no lote de pesquisa de origem e recarregar o acervo.'),
    ('DQ05', 'Documento vigente com vigência encerrada', 'validade',
     'Documento autorizado com situação vigente deve ter o fim da vigência no futuro ou em branco. Falha: o fim da vigência já passou.',
     'alta', 'O curador confere a norma e muda a situação do documento no lote de pesquisa. Enquanto isso, o documento não deve embasar respostas.'),
    ('DQ06', 'Fato do acervo não verificado', 'validade',
     'Todo fato conferido pelo pipeline precisa ter o trecho literal confirmado no texto do documento. Falha: conferido e não confirmado. Fato nunca conferido (sem data de verificação) fica de fora.',
     'media', 'Ver quarentena.registro (etapa verificacao) e corrigir o trecho ou o documento. Fato não verificado não deve ser citado.'),
    ('DQ07', 'Datas do documento impossíveis', 'validade',
     'Datas de documento autorizado devem fazer sentido. Falha: publicação depois do acesso, acesso no futuro ou fim da vigência antes do início.',
     'media', 'Corrigir a data no lote de pesquisa de origem e recarregar o acervo.'),
    ('DQ08', 'Histórico diferente da situação atual', 'consistencia',
     'O último registro de app.historico_situacao deve ser igual à situação da solicitação. Falha: diferente ou sem histórico.',
     'alta', 'Ver audit.evento da solicitação. O domínio deve gravar o histórico na mesma transação da mudança: abrir correção com o Núcleo.'),
    ('DQ09', 'Autorizado com versão diferente da ativa', 'consistencia',
     'O curador autoriza uma versão. Falha: o documento está autorizado, mas a versão ativa é outra, ou não há versão ativa.',
     'alta', 'O curador revisa a versão nova e autoriza de novo, ou retira a autorização. Até lá, o documento não deve embasar respostas.'),
    ('DQ10', 'Cadeia de auditoria íntegra', 'consistencia',
     'Cada evento de audit.evento deve continuar a cadeia de hash. Falha: eventos a partir do primeiro adulterado (inclusive canônico ilegível). Não detecta remoção dos últimos eventos.',
     'alta', 'Tratar como incidente de segurança: avisar o Núcleo, preservar o banco e comparar com cópia de segurança. A amostra traz a primeira sequência afetada.'),
    ('DQ11', 'Minuta parada além do SLA', 'atualidade',
     'Solicitações aguardando revisão devem estar dentro do prazo_sla (RN04). Falha: o prazo já venceu (data em America/Cuiaba) ou não foi preenchido.',
     'media', 'A fila de revisão deve priorizar o caso e o gestor ser avisado. Conferir se a rotina diária de avisos (D-2 e vencida) rodou.'),
    ('DQ12', 'Documento com data de acesso antiga', 'atualidade',
     'A data de acesso (vem do JSON do lote de pesquisa) de documento autorizado não deve passar do limite do parâmetro dias_acesso_documento. Falha: acesso mais antigo que o limite.',
     'baixa', 'O curador reconfere a fonte, atualiza a data de acesso no lote de pesquisa (JSON) e recarrega o acervo com o pipeline.'),
    ('DQ13', 'Execução do agente presa', 'atualidade',
     'Execuções do agente não devem ficar em andamento além do parâmetro minutos_execucao_presa. Falha: em andamento há mais que o limite.',
     'media', 'Ver audit.execucao_agente e as chamadas de ferramenta da execução. Marcar como erro e reprocessar a solicitação, se for o caso.'),
    ('DQ14', 'Item da quarentena sem tratamento', 'atualidade',
     'Itens rejeitados na ingestão devem ser tratados dentro do parâmetro dias_quarentena. Falha: não resolvido e mais antigo que o limite. Item reaberto conta desde a primeira ocorrência.',
     'baixa', 'Seguir docs/dados/acervo.md: corrigir a causa em quarentena.registro e reprocessar.')
ON CONFLICT DO NOTHING;

-- Calcula uma regra. É chamada só por qualidade.avaliar(). Toda consulta é fixa (nenhum SQL montado em texto),
-- e a amostra traz só identificadores técnicos.
CREATE FUNCTION qualidade.medir(p_codigo text, OUT avaliados bigint, OUT falhas bigint, OUT amostra text[])
LANGUAGE plpgsql STABLE SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_hoje date := (now() AT TIME ZONE 'America/Cuiaba')::date;
    v_max integer;
    v_limite integer;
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
        SELECT valor INTO STRICT v_limite FROM qualidade.parametro WHERE codigo = 'minutos_execucao_presa';
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT a.id::text AS id,
                   a.status = 'em_andamento' AND a.iniciado_em < now() - make_interval(mins => v_limite) AS falha
            FROM audit.execucao_agente a
        ) x;
    ELSIF p_codigo = 'DQ14' THEN
        SELECT valor INTO STRICT v_limite FROM qualidade.parametro WHERE codigo = 'dias_quarentena';
        SELECT count(*), count(*) FILTER (WHERE falha), (array_agg(id ORDER BY id) FILTER (WHERE falha))[1:v_max]
        INTO avaliados, falhas, amostra
        FROM (
            SELECT q.id::text AS id,
                   q.resolvido_em IS NULL AND q.criado_em < now() - make_interval(days => v_limite) AS falha
            FROM quarentena.registro q
        ) x;
    ELSE
        RAISE EXCEPTION 'regra % sem cálculo', p_codigo;
    END IF;
    amostra := coalesce(amostra, '{}');
END
$$;
COMMENT ON FUNCTION qualidade.medir(text) IS
    'Calcula uma regra: registros avaliados, falhas e amostra de identificadores. Uso exclusivo de qualidade.avaliar(), que a chama com os direitos do dono';

-- Roda todas as regras ativas e grava o resultado. Uma regra que dá erro vira resultado "erro" e não derruba as outras.
CREATE FUNCTION qualidade.avaliar() RETURNS uuid
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_execucao uuid := gen_random_uuid();
    v_regra text;
    v_medida record;
    v_erros integer := 0;
BEGIN
    -- Duas avaliações ao mesmo tempo apenas esperam uma pela outra.
    PERFORM pg_advisory_xact_lock(7300000047);
    INSERT INTO qualidade.execucao (id, executado_por) VALUES (v_execucao, session_user);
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
    RETURN v_execucao;
END
$$;
COMMENT ON FUNCTION qualidade.avaliar() IS
    'Mede todas as regras ativas e devolve o id da execução. A rotina diária deverá chamá-la com o papel seplag_app (depende do Núcleo; ainda não chama)';

REVOKE ALL ON FUNCTION qualidade.medir(text), qualidade.avaliar() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION qualidade.avaliar() TO seplag_app;

-- Tabela T5 do dashboard (docs/01 §8): a última execução concluída, uma linha por regra ativa.
CREATE VIEW qualidade.vw_t5 AS
WITH ultima AS (
    SELECT id, concluida_em FROM qualidade.execucao WHERE concluida_em IS NOT NULL ORDER BY iniciada_em DESC LIMIT 1
)
SELECT g.codigo, g.nome AS regra, g.dimensao, g.severidade,
       r.avaliados AS registros_avaliados, r.falhas, r.conformidade AS conformidade_pct,
       coalesce(r.situacao, 'nao_executada') AS situacao, u.concluida_em AS medido_em
FROM qualidade.regra g
LEFT JOIN ultima u ON true
LEFT JOIN qualidade.resultado r ON r.execucao_id = u.id AND r.regra_codigo = g.codigo
WHERE g.ativa
ORDER BY g.codigo;
COMMENT ON VIEW qualidade.vw_t5 IS
    'Tabela T5: regra, registros avaliados, falhas e % de conformidade da última execução. Sem registros ou com erro, o % é nulo';

-- A API só lê. Quem grava é qualidade.avaliar(), com os direitos do dono.
GRANT USAGE ON SCHEMA qualidade TO seplag_app;
GRANT SELECT ON qualidade.regra, qualidade.parametro, qualidade.execucao, qualidade.resultado, qualidade.vw_t5 TO seplag_app;
