-- Controle do processamento automático da solicitação: trava com prazo (lease) e checkpoint por etapa (#148; RF12).

ALTER TABLE app.solicitacao
    ADD COLUMN processando_ate timestamptz,
    ADD COLUMN processando_execucao_id uuid,
    ADD CONSTRAINT ck_solicitacao_processando CHECK (processando_ate IS NULL OR processando_execucao_id IS NOT NULL);
COMMENT ON COLUMN app.solicitacao.processando_ate IS
    'Até quando uma execução tem a solicitação só para ela. Nulo ou vencido = livre. Só quem pegou libera';
COMMENT ON COLUMN app.solicitacao.processando_execucao_id IS
    'Última execução que pegou a solicitação. Sem chave estrangeira: a linha em audit.execucao_agente é gravada no fim';
GRANT UPDATE (processando_ate, processando_execucao_id) ON app.solicitacao TO seplag_app;

CREATE TABLE app.processamento_etapa (
    solicitacao_id uuid NOT NULL REFERENCES app.solicitacao ON DELETE CASCADE,
    rodada         integer NOT NULL CHECK (rodada >= 1),
    etapa          text NOT NULL CHECK (etapa ~ '^[a-z][a-z_]{0,39}$'),
    item           text NOT NULL DEFAULT '-' CHECK (item ~ '^(-|[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12})$'),
    chave_entrada  text NOT NULL CHECK (chave_entrada ~ '^[0-9a-f]{64}$'),
    status         text NOT NULL CHECK (status IN ('concluida', 'erro')),
    saida_cifrado  bytea CHECK (octet_length(saida_cifrado) > 0),
    erro_codigo    text CHECK (erro_codigo ~ '^[A-Za-z][A-Za-z0-9_.]{0,59}$'),
    execucao_id    uuid NOT NULL,
    concluida_em   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (solicitacao_id, rodada, etapa, item),
    CONSTRAINT ck_etapa_erro CHECK ((status = 'erro') = (erro_codigo IS NOT NULL)),
    CONSTRAINT ck_etapa_saida CHECK (status = 'concluida' OR saida_cifrado IS NULL)
);
COMMENT ON TABLE app.processamento_etapa IS
    'Resultado de cada etapa do processamento automático, para retomar de onde parou sem refazer';
COMMENT ON COLUMN app.processamento_etapa.solicitacao_id IS 'Solicitação';
COMMENT ON COLUMN app.processamento_etapa.rodada IS 'Sobe 1 a cada complementação, reprocessamento ou nova tentativa';
COMMENT ON COLUMN app.processamento_etapa.etapa IS 'Nome da etapa do workflow (ex.: extrair)';
COMMENT ON COLUMN app.processamento_etapa.item IS 'Id do anexo, nas etapas por anexo. Nas demais, um hífen';
COMMENT ON COLUMN app.processamento_etapa.chave_entrada IS 'SHA-256 da entrada da etapa. Mudou a entrada, a etapa é refeita';
COMMENT ON COLUMN app.processamento_etapa.status IS 'Resultado';
COMMENT ON COLUMN app.processamento_etapa.saida_cifrado IS
    'Saída da etapa, cifrada (ver ADR de criptografia): pode ter texto de anexo. O banco apaga quando a solicitação termina';
COMMENT ON COLUMN app.processamento_etapa.erro_codigo IS 'Só o código do erro, nunca a mensagem';
COMMENT ON COLUMN app.processamento_etapa.execucao_id IS
    'Execução que gravou. Sem chave estrangeira: a linha em audit.execucao_agente é gravada no fim';
COMMENT ON COLUMN app.processamento_etapa.concluida_em IS 'Fim da etapa';
GRANT SELECT, INSERT, DELETE ON app.processamento_etapa TO seplag_app;
GRANT UPDATE (chave_entrada, status, saida_cifrado, erro_codigo, execucao_id, concluida_em)
    ON app.processamento_etapa TO seplag_app;

-- A saída só serve para retomar. Terminada a solicitação, some (RNF-LGPD-06), mesmo que o workflow ainda esteja rodando.
CREATE FUNCTION app.apagar_saidas_do_processamento() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    UPDATE app.processamento_etapa SET saida_cifrado = NULL
    WHERE solicitacao_id = NEW.id AND saida_cifrado IS NOT NULL;
    RETURN NULL;
END
$$;
COMMENT ON FUNCTION app.apagar_saidas_do_processamento() IS
    'Trigger: apaga as saídas das etapas quando a solicitação chega a uma situação final';
CREATE TRIGGER tg_apagar_saidas AFTER UPDATE OF situacao ON app.solicitacao
    FOR EACH ROW WHEN (NEW.situacao IN ('respondida', 'cancelada', 'cancelada_por_decurso'))
    EXECUTE FUNCTION app.apagar_saidas_do_processamento();

CREATE FUNCTION app.recusar_saida_de_solicitacao_encerrada() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    atual app.situacao_solicitacao;
BEGIN
    -- FOR SHARE espera a transação que está encerrando a solicitação, para a saída não entrar logo depois da limpeza.
    -- A situação fica fora do WHERE: lá, ela seria comparada com o valor antigo, sem esperar.
    SELECT situacao INTO atual FROM app.solicitacao WHERE id = NEW.solicitacao_id FOR SHARE;
    IF atual IN ('respondida', 'cancelada', 'cancelada_por_decurso') THEN
        NEW.saida_cifrado := NULL;
    END IF;
    RETURN NEW;
END
$$;
COMMENT ON FUNCTION app.recusar_saida_de_solicitacao_encerrada() IS
    'Trigger: grava a etapa sem a saída quando a solicitação já terminou';
CREATE TRIGGER tg_sem_saida_apos_fim BEFORE INSERT OR UPDATE OF saida_cifrado ON app.processamento_etapa
    FOR EACH ROW WHEN (NEW.saida_cifrado IS NOT NULL)
    EXECUTE FUNCTION app.recusar_saida_de_solicitacao_encerrada();
