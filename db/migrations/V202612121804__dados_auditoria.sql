-- Auditoria com cadeia de hash e execuções do agente (#11; RF12, RNF-SEG-12, RNF-QUA-04).

CREATE TABLE audit.evento (
    sequencia      bigint PRIMARY KEY,
    tipo           text NOT NULL,
    entidade       text NOT NULL,
    entidade_id    text,
    ator_id        uuid,
    ator_papel     text NOT NULL,
    dados          jsonb NOT NULL DEFAULT '{}',
    correlation_id text,
    ocorrido_em    timestamptz NOT NULL,
    canonico       text NOT NULL,
    hash_anterior  text NOT NULL UNIQUE,
    hash           text NOT NULL UNIQUE
);
COMMENT ON TABLE audit.evento IS 'Eventos de auditoria. Só aceita INSERT, por trigger e porque o papel seplag_app não tem outro direito; cada linha guarda o hash da anterior';
COMMENT ON COLUMN audit.evento.sequencia IS 'Posição na cadeia, a partir de 1 e sem lacunas';
COMMENT ON COLUMN audit.evento.tipo IS 'Tipo do evento (ex.: revisao.decisao)';
COMMENT ON COLUMN audit.evento.entidade IS 'Tipo do alvo (ex.: solicitacao)';
COMMENT ON COLUMN audit.evento.entidade_id IS 'Identificador do alvo';
COMMENT ON COLUMN audit.evento.ator_id IS 'Quem provocou. Nulo quando foi o sistema. Sem chave estrangeira, para sobreviver à exclusão da conta';
COMMENT ON COLUMN audit.evento.ator_papel IS 'Papel exercido, ou sistema';
COMMENT ON COLUMN audit.evento.dados IS 'Detalhes, sem dado pessoal em claro';
COMMENT ON COLUMN audit.evento.correlation_id IS 'Liga o evento aos logs da requisição';
COMMENT ON COLUMN audit.evento.ocorrido_em IS 'Quando ocorreu';
COMMENT ON COLUMN audit.evento.canonico IS 'JSON canônico do evento, exatamente como entrou no hash (seplag_ia.dominio.auditoria)';
COMMENT ON COLUMN audit.evento.hash_anterior IS 'Hash do evento anterior. 64 zeros no primeiro';
COMMENT ON COLUMN audit.evento.hash IS 'SHA-256 de hash_anterior + canonico';

-- O fuso fixo evita que o resultado dependa da sessão, se o JSON canônico trouxer horário sem fuso.
CREATE FUNCTION audit.evento_integro(e audit.evento) RETURNS boolean
LANGUAGE sql STABLE SET timezone = 'UTC' AS $$
    SELECT e.hash = encode(sha256(convert_to(e.hash_anterior || e.canonico, 'UTF8')), 'hex')
        AND (c.j - 'ocorrido_em') = jsonb_build_object(
            'sequencia', e.sequencia, 'tipo', e.tipo, 'entidade', e.entidade, 'entidade_id', e.entidade_id,
            'ator_id', e.ator_id, 'ator_papel', e.ator_papel, 'dados', e.dados,
            'correlation_id', e.correlation_id)
        AND (c.j ->> 'ocorrido_em')::timestamptz IS NOT DISTINCT FROM e.ocorrido_em
    FROM (SELECT e.canonico::jsonb AS j) c;
$$;
COMMENT ON FUNCTION audit.evento_integro(audit.evento) IS
    'Se o hash confere com o JSON canônico e o JSON canônico confere com as colunas';

CREATE FUNCTION audit.conferir_evento() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    anterior record;
BEGIN
    -- Mesma chave que a aplicação trava antes de ler o último evento (docs/dados/modelo-operacional.md).
    PERFORM pg_advisory_xact_lock(7300000002);
    SELECT sequencia, hash INTO anterior FROM audit.evento ORDER BY sequencia DESC LIMIT 1;
    IF NEW.sequencia <> coalesce(anterior.sequencia, 0) + 1
        OR NEW.hash_anterior <> coalesce(anterior.hash, repeat('0', 64)) THEN
        RAISE EXCEPTION 'o evento de auditoria não continua a cadeia atual'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF audit.evento_integro(NEW) IS NOT TRUE THEN
        RAISE EXCEPTION 'o hash ou o JSON canônico não confere com o evento de auditoria'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END
$$;
COMMENT ON FUNCTION audit.conferir_evento() IS 'Trigger: recusa evento que não continua a cadeia ou com hash errado';

CREATE FUNCTION audit.verificar_cadeia() RETURNS bigint
LANGUAGE sql STABLE AS $$
    SELECT min(sequencia) FROM (
        SELECT e.sequencia,
               audit.evento_integro(e)
               AND e.hash_anterior = coalesce(lag(e.hash) OVER w, repeat('0', 64))
               AND e.sequencia = coalesce(lag(e.sequencia) OVER w, 0) + 1 AS integro
        FROM audit.evento e
        WINDOW w AS (ORDER BY e.sequencia)
    ) c WHERE c.integro IS NOT TRUE;
$$;
COMMENT ON FUNCTION audit.verificar_cadeia() IS
    'Primeira sequência adulterada, ou nulo se a cadeia está íntegra. Não detecta a remoção dos últimos eventos';

CREATE TRIGGER tg_conferir BEFORE INSERT ON audit.evento
    FOR EACH ROW EXECUTE FUNCTION audit.conferir_evento();
CREATE TRIGGER tg_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit.evento
    FOR EACH STATEMENT EXECUTE FUNCTION audit.bloquear_alteracao();
CREATE INDEX ix_evento_entidade ON audit.evento (entidade, entidade_id);
CREATE INDEX ix_evento_ocorrido ON audit.evento (ocorrido_em);

CREATE TABLE audit.execucao_agente (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    alvo           text NOT NULL,
    alvo_id        uuid,
    status         text NOT NULL DEFAULT 'em_andamento',
    passos         integer NOT NULL DEFAULT 0 CHECK (passos >= 0),
    custo_usd      numeric(14,8) CHECK (custo_usd >= 0),
    erro           text CHECK (erro ~ '^[a-z0-9_.]{1,60}$'),
    correlation_id text,
    iniciado_em    timestamptz NOT NULL DEFAULT now(),
    concluido_em   timestamptz,
    CONSTRAINT ck_execucao_alvo CHECK (alvo IN ('chat', 'processar_solicitacao', 'relatorio_gerencial')),
    CONSTRAINT ck_execucao_status CHECK (status IN ('em_andamento', 'concluida', 'erro', 'interrompida'))
);
COMMENT ON TABLE audit.execucao_agente IS 'Execuções do agente e do workflow (RF12)';
COMMENT ON COLUMN audit.execucao_agente.id IS 'Identificador';
COMMENT ON COLUMN audit.execucao_agente.alvo IS 'Tipo da execução (TipoExecucaoAgente no contrato)';
COMMENT ON COLUMN audit.execucao_agente.alvo_id IS 'O que foi processado: id da mensagem (chat), da solicitação ou do relatório, conforme alvo';
COMMENT ON COLUMN audit.execucao_agente.status IS 'Andamento. interrompida: encerrada no meio (tempo limite da hospedagem, deploy ou queda)';
COMMENT ON COLUMN audit.execucao_agente.passos IS 'Etapas executadas';
COMMENT ON COLUMN audit.execucao_agente.custo_usd IS 'Custo total em dólares. Nulo se o custo de alguma chamada for desconhecido';
COMMENT ON COLUMN audit.execucao_agente.erro IS 'Só o código do erro (ex.: timeout.ferramenta), nunca a mensagem';
COMMENT ON COLUMN audit.execucao_agente.correlation_id IS 'Liga a execução aos logs da requisição';
COMMENT ON COLUMN audit.execucao_agente.iniciado_em IS 'Início';
COMMENT ON COLUMN audit.execucao_agente.concluido_em IS 'Fim';
CREATE INDEX ix_execucao_alvo ON audit.execucao_agente (alvo, alvo_id);

CREATE TABLE audit.chamada_ferramenta (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    execucao_id uuid NOT NULL REFERENCES audit.execucao_agente ON DELETE CASCADE,
    ferramenta  text NOT NULL,
    entrada     jsonb,
    saida       jsonb,
    status      text NOT NULL,
    tentativa   smallint NOT NULL DEFAULT 1 CHECK (tentativa >= 1),
    latencia_ms integer CHECK (latencia_ms >= 0),
    criado_em   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_chamada_ferramenta_status CHECK (status IN ('ok', 'erro', 'timeout'))
);
COMMENT ON TABLE audit.chamada_ferramenta IS 'Ferramentas chamadas em cada execução';
COMMENT ON COLUMN audit.chamada_ferramenta.id IS 'Identificador';
COMMENT ON COLUMN audit.chamada_ferramenta.execucao_id IS 'Execução';
COMMENT ON COLUMN audit.chamada_ferramenta.ferramenta IS 'Nome da ferramenta';
COMMENT ON COLUMN audit.chamada_ferramenta.entrada IS 'Parâmetros, com dados pessoais mascarados';
COMMENT ON COLUMN audit.chamada_ferramenta.saida IS 'Resultado resumido, com dados pessoais mascarados';
COMMENT ON COLUMN audit.chamada_ferramenta.status IS 'Resultado';
COMMENT ON COLUMN audit.chamada_ferramenta.tentativa IS 'Número da tentativa';
COMMENT ON COLUMN audit.chamada_ferramenta.latencia_ms IS 'Duração em milissegundos';
COMMENT ON COLUMN audit.chamada_ferramenta.criado_em IS 'Chamada';
CREATE INDEX ix_chamada_ferramenta_execucao ON audit.chamada_ferramenta (execucao_id);

CREATE TABLE audit.chamada_llm (
    id                   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    execucao_id          uuid REFERENCES audit.execucao_agente ON DELETE CASCADE,
    operacao             text NOT NULL
        CHECK (operacao IN ('completar', 'completar_estruturado', 'transmitir', 'embeddings')),
    modelo               text NOT NULL,
    prompt_versao        text CHECK (prompt_versao ~ '^[a-z][a-z0-9_]*@[0-9]+\.[0-9]+\.[0-9]+$'),
    tokens_entrada       integer CHECK (tokens_entrada >= 0),
    tokens_entrada_cache integer CHECK (tokens_entrada_cache >= 0),
    tokens_saida         integer CHECK (tokens_saida >= 0),
    custo_usd            numeric(14,8) CHECK (custo_usd >= 0),
    tabela_precos_versao text,
    custo_conferido      boolean NOT NULL DEFAULT false,
    latencia_ms          integer CHECK (latencia_ms >= 0),
    primeiro_token_ms    integer CHECK (primeiro_token_ms >= 0),
    tentativas           smallint NOT NULL DEFAULT 1 CHECK (tentativas >= 1),
    status               text NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'erro', 'timeout')),
    erro                 text CHECK (erro ~ '^[A-Za-z_][A-Za-z0-9_.]*$'),
    correlation_id       text,
    criado_em            timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_chamada_llm_erro CHECK (erro IS NULL OR status <> 'ok')
);
COMMENT ON TABLE audit.chamada_llm IS 'Chamadas a modelos de IA, com consumo e custo. Só metadados, nunca o texto enviado ou recebido';
COMMENT ON COLUMN audit.chamada_llm.id IS 'Identificador desta chamada (chamada_id no cliente LLM)';
COMMENT ON COLUMN audit.chamada_llm.execucao_id IS 'Execução do agente, que reúne várias chamadas. Nula em chamada avulsa (ex.: título da conversa)';
COMMENT ON COLUMN audit.chamada_llm.operacao IS 'Tipo de chamada do cliente LLM';
COMMENT ON COLUMN audit.chamada_llm.modelo IS 'Modelo usado';
COMMENT ON COLUMN audit.chamada_llm.prompt_versao IS 'Prompt e versão, no formato nome@1.2.3';
COMMENT ON COLUMN audit.chamada_llm.tokens_entrada IS 'Tokens enviados. Nulo = desconhecido';
COMMENT ON COLUMN audit.chamada_llm.tokens_entrada_cache IS 'Parte dos tokens enviados lida do cache. Nulo = desconhecido';
COMMENT ON COLUMN audit.chamada_llm.tokens_saida IS 'Tokens recebidos. Nulo = desconhecido';
COMMENT ON COLUMN audit.chamada_llm.custo_usd IS 'Custo em dólares. Nulo = desconhecido, que não é zero';
COMMENT ON COLUMN audit.chamada_llm.tabela_precos_versao IS 'Versão da tabela de preços usada no cálculo';
COMMENT ON COLUMN audit.chamada_llm.custo_conferido IS 'Se o preço foi conferido na tabela oficial';
COMMENT ON COLUMN audit.chamada_llm.latencia_ms IS 'Duração em milissegundos';
COMMENT ON COLUMN audit.chamada_llm.primeiro_token_ms IS 'Tempo até o primeiro token, em milissegundos';
COMMENT ON COLUMN audit.chamada_llm.tentativas IS 'Quantas tentativas a chamada usou';
COMMENT ON COLUMN audit.chamada_llm.status IS 'Resultado';
COMMENT ON COLUMN audit.chamada_llm.erro IS 'Só o nome da classe do erro (ex.: RateLimitError), nunca a mensagem';
COMMENT ON COLUMN audit.chamada_llm.correlation_id IS 'Liga a chamada aos logs da requisição';
COMMENT ON COLUMN audit.chamada_llm.criado_em IS 'Chamada';
CREATE INDEX ix_chamada_llm_execucao ON audit.chamada_llm (execucao_id);
CREATE INDEX ix_chamada_llm_criado ON audit.chamada_llm (criado_em);
