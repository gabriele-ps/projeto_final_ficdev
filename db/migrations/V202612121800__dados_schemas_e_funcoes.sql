-- Schemas, domínios e funções comuns (#11). Extensões: V202612121200__nucleo_extensoes.sql.
CREATE SCHEMA IF NOT EXISTS app;
COMMENT ON SCHEMA app IS 'Dados operacionais da aplicação';
CREATE SCHEMA IF NOT EXISTS rag;
COMMENT ON SCHEMA rag IS 'Acervo indexado para busca (chunks e embeddings)';
CREATE SCHEMA IF NOT EXISTS bronze;
COMMENT ON SCHEMA bronze IS 'Dados brutos e imutáveis';
CREATE SCHEMA IF NOT EXISTS silver;
COMMENT ON SCHEMA silver IS 'Dados limpos, tipados e validados';
CREATE SCHEMA IF NOT EXISTS gold;
COMMENT ON SCHEMA gold IS 'Modelo dimensional e KPIs, sem dado pessoal direto';
CREATE SCHEMA IF NOT EXISTS audit;
COMMENT ON SCHEMA audit IS 'Auditoria append-only e execuções do agente';
CREATE SCHEMA IF NOT EXISTS quarentena;
COMMENT ON SCHEMA quarentena IS 'Registros rejeitados na ingestão, com o motivo';
CREATE SCHEMA IF NOT EXISTS qualidade;
COMMENT ON SCHEMA qualidade IS 'Regras de qualidade de dados e resultados';

CREATE DOMAIN app.codigo_servico AS text
    CHECK (VALUE IN ('GERAL', 'SEP01', 'SEP02', 'SEP03', 'SEP04', 'SEP05', 'SEP06', 'SEP07', 'SEP08', 'SEP09', 'SEP10'));
COMMENT ON DOMAIN app.codigo_servico IS 'Código do catálogo config/dominio/servicos.json';

CREATE DOMAIN app.situacao_solicitacao AS text
    CHECK (VALUE IN ('recebida', 'em_processamento', 'aguardando_revisao', 'aprovada', 'respondida', 'aguardando_complementacao', 'erro_processamento', 'reprovada', 'em_correcao', 'cancelada_por_decurso', 'cancelada'));
COMMENT ON DOMAIN app.situacao_solicitacao IS 'Estados da solicitação (docs/01 §10)';

CREATE DOMAIN app.situacao_relatorio AS text
    CHECK (VALUE IN ('aguardando_revisao', 'em_correcao', 'aprovado', 'reprovado'));
COMMENT ON DOMAIN app.situacao_relatorio IS 'Estados do relatório gerencial (docs/01 §10.1)';

CREATE DOMAIN app.codigo_papel AS text
    CHECK (VALUE IN ('solicitante', 'atendente', 'revisor', 'gestor', 'curador_acervo', 'auditor', 'admin'));
COMMENT ON DOMAIN app.codigo_papel IS 'Perfis de usuário (docs/01 §5)';

CREATE FUNCTION app.definir_atualizado_em() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    NEW.atualizado_em := now();
    RETURN NEW;
END
$$;
COMMENT ON FUNCTION app.definir_atualizado_em() IS 'Trigger: mantém atualizado_em em cada UPDATE';

CREATE FUNCTION audit.bloquear_alteracao() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'operação % não permitida em %.%', TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME
        USING ERRCODE = 'insufficient_privilege';
END
$$;
COMMENT ON FUNCTION audit.bloquear_alteracao() IS 'Trigger: recusa a operação em tabelas imutáveis';
