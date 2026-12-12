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
    ocorrido_em    timestamptz NOT NULL DEFAULT now(),
    hash_anterior  text,
    hash           text NOT NULL UNIQUE
);
COMMENT ON TABLE audit.evento IS 'Eventos de auditoria. Só aceita INSERT; cada linha guarda o hash da anterior';
COMMENT ON COLUMN audit.evento.sequencia IS 'Ordem na cadeia, sem lacunas. Definida por trigger';
COMMENT ON COLUMN audit.evento.tipo IS 'Tipo do evento (ex.: revisao.decisao)';
COMMENT ON COLUMN audit.evento.entidade IS 'Tipo do alvo (ex.: solicitacao)';
COMMENT ON COLUMN audit.evento.entidade_id IS 'Identificador do alvo';
COMMENT ON COLUMN audit.evento.ator_id IS 'Quem provocou. Nulo quando foi o sistema. Sem chave estrangeira, para sobreviver à exclusão da conta';
COMMENT ON COLUMN audit.evento.ator_papel IS 'Papel exercido, ou sistema';
COMMENT ON COLUMN audit.evento.dados IS 'Detalhes, sem dado pessoal em claro';
COMMENT ON COLUMN audit.evento.correlation_id IS 'Liga o evento aos logs da requisição';
COMMENT ON COLUMN audit.evento.ocorrido_em IS 'Quando ocorreu';
COMMENT ON COLUMN audit.evento.hash_anterior IS 'Hash do evento anterior. Nulo no primeiro. Definido por trigger';
COMMENT ON COLUMN audit.evento.hash IS 'sha256(hash_anterior + conteúdo). Definido por trigger';

CREATE FUNCTION audit.calcular_hash(e audit.evento) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
    -- ocorrido_em vira número para o hash não depender do fuso da sessão.
    SELECT encode(sha256(convert_to(coalesce(e.hash_anterior, '') || jsonb_build_array(
        e.sequencia, e.tipo, e.entidade, e.entidade_id, e.ator_id, e.ator_papel, e.dados,
        e.correlation_id, extract(epoch FROM e.ocorrido_em))::text, 'UTF8')), 'hex');
$$;
COMMENT ON FUNCTION audit.calcular_hash(audit.evento) IS 'Hash de um evento a partir do conteúdo e do hash anterior';

CREATE FUNCTION audit.encadear_evento() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    anterior record;
BEGIN
    -- Uma gravação por vez: sem a trava, dois eventos poderiam apontar para o mesmo anterior.
    PERFORM pg_advisory_xact_lock(hashtext('audit.evento'));
    SELECT sequencia, hash INTO anterior FROM audit.evento ORDER BY sequencia DESC LIMIT 1;
    NEW.sequencia := coalesce(anterior.sequencia, 0) + 1;
    NEW.hash_anterior := anterior.hash;
    NEW.hash := audit.calcular_hash(NEW);
    RETURN NEW;
END
$$;
COMMENT ON FUNCTION audit.encadear_evento() IS 'Trigger: define sequencia, hash_anterior e hash';

CREATE FUNCTION audit.verificar_cadeia() RETURNS bigint
LANGUAGE sql STABLE AS $$
    SELECT min(sequencia) FROM (
        SELECT e.sequencia,
               e.hash = audit.calcular_hash(e)
               AND e.hash_anterior IS NOT DISTINCT FROM lag(e.hash) OVER w
               AND e.sequencia = coalesce(lag(e.sequencia) OVER w, 0) + 1 AS integro
        FROM audit.evento e
        WINDOW w AS (ORDER BY e.sequencia)
    ) c WHERE NOT c.integro;
$$;
COMMENT ON FUNCTION audit.verificar_cadeia() IS
    'Primeira sequência adulterada, ou nulo se a cadeia está íntegra. Não detecta a remoção dos últimos eventos';

CREATE TRIGGER tg_encadear BEFORE INSERT ON audit.evento
    FOR EACH ROW EXECUTE FUNCTION audit.encadear_evento();
CREATE TRIGGER tg_append_only BEFORE UPDATE OR DELETE OR TRUNCATE ON audit.evento
    FOR EACH STATEMENT EXECUTE FUNCTION audit.bloquear_alteracao();
REVOKE UPDATE, DELETE, TRUNCATE ON audit.evento FROM PUBLIC;
CREATE INDEX ix_evento_entidade ON audit.evento (entidade, entidade_id);
CREATE INDEX ix_evento_ocorrido ON audit.evento (ocorrido_em);

CREATE TABLE audit.execucao_agente (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    alvo           text NOT NULL,
    alvo_id        uuid,
    status         text NOT NULL DEFAULT 'em_andamento' CHECK (status IN ('em_andamento', 'concluida', 'erro')),
    passos         integer NOT NULL DEFAULT 0 CHECK (passos >= 0),
    custo_usd      numeric(12,6) NOT NULL DEFAULT 0 CHECK (custo_usd >= 0),
    erro           text,
    correlation_id text,
    iniciado_em    timestamptz NOT NULL DEFAULT now(),
    concluido_em   timestamptz
);
COMMENT ON TABLE audit.execucao_agente IS 'Execuções do agente e do workflow (RF12)';
COMMENT ON COLUMN audit.execucao_agente.id IS 'Identificador';
COMMENT ON COLUMN audit.execucao_agente.alvo IS 'O que foi processado (ex.: solicitacao, mensagem, relatorio)';
COMMENT ON COLUMN audit.execucao_agente.alvo_id IS 'Identificador do alvo';
COMMENT ON COLUMN audit.execucao_agente.status IS 'Andamento';
COMMENT ON COLUMN audit.execucao_agente.passos IS 'Etapas executadas';
COMMENT ON COLUMN audit.execucao_agente.custo_usd IS 'Custo total em dólares';
COMMENT ON COLUMN audit.execucao_agente.erro IS 'Erro, sem dado pessoal';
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
    status      text NOT NULL CHECK (status IN ('ok', 'erro', 'tempo_esgotado')),
    tentativa   smallint NOT NULL DEFAULT 1 CHECK (tentativa >= 1),
    latencia_ms integer CHECK (latencia_ms >= 0),
    criado_em   timestamptz NOT NULL DEFAULT now()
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
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    execucao_id    uuid REFERENCES audit.execucao_agente ON DELETE CASCADE,
    modelo         text NOT NULL,
    prompt_versao  text,
    tokens_entrada integer NOT NULL DEFAULT 0 CHECK (tokens_entrada >= 0),
    tokens_saida   integer NOT NULL DEFAULT 0 CHECK (tokens_saida >= 0),
    custo_usd      numeric(12,6) NOT NULL DEFAULT 0 CHECK (custo_usd >= 0),
    latencia_ms    integer CHECK (latencia_ms >= 0),
    status         text NOT NULL DEFAULT 'ok' CHECK (status IN ('ok', 'erro', 'tempo_esgotado')),
    erro           text,
    criado_em      timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE audit.chamada_llm IS 'Chamadas a modelos de IA, com consumo e custo';
COMMENT ON COLUMN audit.chamada_llm.id IS 'Identificador';
COMMENT ON COLUMN audit.chamada_llm.execucao_id IS 'Execução. Nula em chamada avulsa (ex.: título da conversa)';
COMMENT ON COLUMN audit.chamada_llm.modelo IS 'Modelo usado';
COMMENT ON COLUMN audit.chamada_llm.prompt_versao IS 'Versão do prompt';
COMMENT ON COLUMN audit.chamada_llm.tokens_entrada IS 'Tokens enviados';
COMMENT ON COLUMN audit.chamada_llm.tokens_saida IS 'Tokens recebidos';
COMMENT ON COLUMN audit.chamada_llm.custo_usd IS 'Custo em dólares';
COMMENT ON COLUMN audit.chamada_llm.latencia_ms IS 'Duração em milissegundos';
COMMENT ON COLUMN audit.chamada_llm.status IS 'Resultado';
COMMENT ON COLUMN audit.chamada_llm.erro IS 'Erro, sem dado pessoal';
COMMENT ON COLUMN audit.chamada_llm.criado_em IS 'Chamada';
CREATE INDEX ix_chamada_llm_execucao ON audit.chamada_llm (execucao_id);
CREATE INDEX ix_chamada_llm_criado ON audit.chamada_llm (criado_em);
