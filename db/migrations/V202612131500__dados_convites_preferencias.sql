-- Convites da equipe, preferências da conta e relatos de acessibilidade (#138; RF21, RF23, RF27, contrato 1.3.0).

CREATE TABLE app.convite (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nome_cifrado  bytea NOT NULL CHECK (octet_length(nome_cifrado) > 0),
    email_cifrado bytea NOT NULL CHECK (octet_length(email_cifrado) > 0),
    email_hmac    text NOT NULL,
    papeis        app.codigo_papel[] NOT NULL,
    token_hash    text NOT NULL UNIQUE CHECK (token_hash ~ '^[0-9a-f]{64}$'),
    situacao      text NOT NULL DEFAULT 'pendente',
    convidado_por uuid NOT NULL REFERENCES app.usuario,
    usuario_id    uuid REFERENCES app.usuario ON DELETE CASCADE,
    criado_em     timestamptz NOT NULL DEFAULT now(),
    enviado_em    timestamptz NOT NULL DEFAULT now(),
    expira_em     timestamptz NOT NULL DEFAULT now() + interval '72 hours',
    CONSTRAINT ck_convite_situacao CHECK (situacao IN ('pendente', 'aceito', 'cancelado', 'expirado')),
    CONSTRAINT ck_convite_papeis CHECK (
        cardinality(papeis) > 0 AND array_position(papeis, NULL) IS NULL AND array_position(papeis, 'solicitante') IS NULL),
    CONSTRAINT ck_convite_validade CHECK (
        expira_em > enviado_em AND expira_em - enviado_em <= interval '72 hours' AND enviado_em >= criado_em),
    CONSTRAINT ck_convite_aceito_tem_conta CHECK ((situacao = 'aceito') = (usuario_id IS NOT NULL))
);
COMMENT ON TABLE app.convite IS 'Convites para a equipe da SEPLAG (RF23). Não há autocadastro de servidor interno';
COMMENT ON COLUMN app.convite.id IS 'Identificador';
COMMENT ON COLUMN app.convite.nome_cifrado IS 'Nome da pessoa convidada, cifrado';
COMMENT ON COLUMN app.convite.email_cifrado IS 'E-mail que recebe o convite, cifrado. A API mostra só mascarado';
COMMENT ON COLUMN app.convite.email_hmac IS 'HMAC-SHA256 do e-mail normalizado, igual ao de app.usuario';
COMMENT ON COLUMN app.convite.papeis IS 'Perfis que a conta recebe no aceite. Nunca solicitante, e sem repetição';
COMMENT ON COLUMN app.convite.token_hash IS 'SHA-256 do token do link. O token nunca é gravado. Reenviar troca o hash e invalida o link anterior';
COMMENT ON COLUMN app.convite.situacao IS
    'Situação. Pendente com expira_em no passado já não vale, mesmo antes de a rotina diária marcar como expirado';
COMMENT ON COLUMN app.convite.convidado_por IS 'Quem convidou';
COMMENT ON COLUMN app.convite.usuario_id IS 'Conta ativada pelo aceite. Nulo nas outras situações';
COMMENT ON COLUMN app.convite.criado_em IS 'Criação do convite';
COMMENT ON COLUMN app.convite.enviado_em IS 'Último envio';
COMMENT ON COLUMN app.convite.expira_em IS 'Fim da validade: no máximo 72 horas depois do último envio';
CREATE UNIQUE INDEX uq_convite_pendente ON app.convite (email_hmac) WHERE situacao = 'pendente';
CREATE INDEX ix_convite_usuario ON app.convite (usuario_id) WHERE usuario_id IS NOT NULL;

CREATE FUNCTION app.conferir_convite() RETURNS trigger
LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.situacao <> 'pendente' THEN
            RAISE EXCEPTION 'convite começa como pendente' USING ERRCODE = 'check_violation';
        END IF;
        IF cardinality(NEW.papeis) <> (SELECT count(DISTINCT p::text) FROM unnest(NEW.papeis) p) THEN
            RAISE EXCEPTION 'perfil repetido no convite' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.situacao <> 'pendente' THEN
        RAISE EXCEPTION 'convite % não pode mudar', OLD.situacao USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.situacao <> 'pendente' THEN
        -- Encerrar e mudar o link no mesmo comando esconderia um convite vencido.
        IF (NEW.token_hash, NEW.enviado_em, NEW.expira_em) IS DISTINCT FROM (OLD.token_hash, OLD.enviado_em, OLD.expira_em)
        THEN
            RAISE EXCEPTION 'convite encerrado não pode ser reenviado' USING ERRCODE = 'check_violation';
        END IF;
        IF (NEW.situacao = 'expirado') <> (OLD.expira_em <= now()) THEN
            RAISE EXCEPTION 'situação % não combina com a validade do convite', NEW.situacao
                USING ERRCODE = 'check_violation';
        END IF;
    ELSIF NEW.expira_em <> OLD.expira_em AND NEW.token_hash = OLD.token_hash THEN
        RAISE EXCEPTION 'nova validade exige novo token' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
COMMENT ON FUNCTION app.conferir_convite() IS
    'Trigger: convite começa pendente, só é aceito ou cancelado dentro da validade e não muda depois de encerrado';
CREATE TRIGGER tg_conferir_convite BEFORE INSERT OR UPDATE ON app.convite
    FOR EACH ROW EXECUTE FUNCTION app.conferir_convite();

CREATE TABLE app.preferencia_notificacao (
    usuario_id   uuid NOT NULL REFERENCES app.usuario ON DELETE CASCADE,
    tipo         text NOT NULL,
    enviar_email boolean NOT NULL,
    PRIMARY KEY (usuario_id, tipo),
    CONSTRAINT ck_preferencia_notificacao_tipo CHECK (tipo IN (
        'codigo_2fa',
        'solicitacao_recebida',
        'complementacao_pedida',
        'complementacao_prazo_d2',
        'resposta_aprovada',
        'minuta_sla_d2',
        'minuta_sla_vencida',
        'relatorio_pronto_revisao',
        'solicitacao_cancelada_decurso')),
    CONSTRAINT ck_preferencia_codigo_2fa_sempre CHECK (tipo <> 'codigo_2fa' OR enviar_email)
);
COMMENT ON TABLE app.preferencia_notificacao IS 'Escolhas de e-mail por evento (RF21). Evento sem linha: envia';
COMMENT ON COLUMN app.preferencia_notificacao.usuario_id IS 'Dono da escolha';
COMMENT ON COLUMN app.preferencia_notificacao.tipo IS 'Evento, com os valores de app.notificacao.tipo';
COMMENT ON COLUMN app.preferencia_notificacao.enviar_email IS 'Se o evento vai por e-mail. O código de acesso não pode ser desligado';

CREATE TABLE app.preferencia_acessibilidade (
    usuario_id         uuid PRIMARY KEY REFERENCES app.usuario ON DELETE CASCADE,
    tamanho_texto      text NOT NULL DEFAULT 'normal',
    alto_contraste     boolean,
    leitura_automatica boolean NOT NULL DEFAULT false,
    resposta_completa  boolean NOT NULL DEFAULT false,
    CONSTRAINT ck_preferencia_tamanho_texto CHECK (tamanho_texto IN ('normal', 'grande', 'muito_grande'))
);
COMMENT ON TABLE app.preferencia_acessibilidade IS
    'Preferências de acessibilidade (RF27). Podem sugerir uma deficiência: não usar no painel, em log, na auditoria nem em tela da equipe';
COMMENT ON COLUMN app.preferencia_acessibilidade.usuario_id IS 'Dono. Sem linha: valem os padrões';
COMMENT ON COLUMN app.preferencia_acessibilidade.tamanho_texto IS 'Tamanho do texto';
COMMENT ON COLUMN app.preferencia_acessibilidade.alto_contraste IS 'Alto contraste. Nulo: segue o sistema da pessoa';
COMMENT ON COLUMN app.preferencia_acessibilidade.leitura_automatica IS 'Ouvir cada resposta automaticamente';
COMMENT ON COLUMN app.preferencia_acessibilidade.resposta_completa IS 'Mostrar a resposta só quando estiver completa';

CREATE TABLE app.relato_acessibilidade (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    recebido_em    timestamptz NOT NULL DEFAULT now(),
    texto_cifrado  bytea NOT NULL CHECK (octet_length(texto_cifrado) > 0),
    pagina         text NOT NULL CHECK (pagina ~ '^[SE][0-9]{2}$'),
    codigo_suporte uuid
);
COMMENT ON TABLE app.relato_acessibilidade IS
    'Problemas de acessibilidade enviados pela tela Ajuda (RF27). Não guardar conta, sessão nem IP';
COMMENT ON COLUMN app.relato_acessibilidade.id IS 'Identificador (relato_id da API)';
COMMENT ON COLUMN app.relato_acessibilidade.recebido_em IS 'Recebimento';
COMMENT ON COLUMN app.relato_acessibilidade.texto_cifrado IS 'O que aconteceu. Mascarado pela aplicação e depois cifrado';
COMMENT ON COLUMN app.relato_acessibilidade.pagina IS 'Código da tela, como S08 ou E04';
COMMENT ON COLUMN app.relato_acessibilidade.codigo_suporte IS
    'correlation_id do erro, só se a pessoa marcar a opção. Pode levar à conta pela auditoria, então é anulado em 90 dias';
CREATE INDEX ix_relato_acessibilidade_recebido ON app.relato_acessibilidade (recebido_em);
CREATE TRIGGER tg_so_apaga_codigo BEFORE UPDATE OF codigo_suporte ON app.relato_acessibilidade
    FOR EACH ROW WHEN (NEW.codigo_suporte IS NOT NULL AND NEW.codigo_suporte IS DISTINCT FROM OLD.codigo_suporte)
    EXECUTE FUNCTION audit.bloquear_alteracao();

-- Direitos da aplicação. Quem foi convidado, por quem e com que perfis não muda: para isso, cancele e convide de novo.
GRANT SELECT, INSERT, DELETE ON app.convite TO seplag_app;
GRANT UPDATE (token_hash, situacao, usuario_id, enviado_em, expira_em) ON app.convite TO seplag_app;
GRANT SELECT, INSERT, DELETE ON app.preferencia_notificacao, app.preferencia_acessibilidade TO seplag_app;
GRANT UPDATE (enviar_email) ON app.preferencia_notificacao TO seplag_app;
GRANT UPDATE (tamanho_texto, alto_contraste, leitura_automatica, resposta_completa) ON app.preferencia_acessibilidade
TO seplag_app;
GRANT SELECT, INSERT ON app.relato_acessibilidade TO seplag_app;
GRANT UPDATE (codigo_suporte) ON app.relato_acessibilidade TO seplag_app;
