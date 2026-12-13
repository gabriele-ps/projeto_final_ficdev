-- Papel da aplicação, com o mínimo de direitos (#11; RNF-SEG-12). Não é dono das tabelas, então não desliga triggers.
-- O papel vale para o servidor inteiro. O EXCEPTION cobre duas migrações simultâneas em bancos do mesmo servidor.
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'seplag_app') THEN
        CREATE ROLE seplag_app NOLOGIN;
    END IF;
EXCEPTION WHEN duplicate_object OR unique_violation THEN
    NULL;
END
$$;
-- Atualiza o cache de papéis desta sessão: sem isto, o GRANT pode não enxergar o papel que a outra migração acabou
-- de criar. O bloqueio em si não atrapalha ninguém.
LOCK TABLE app.papel IN ACCESS SHARE MODE;

GRANT USAGE ON SCHEMA app, audit, bronze TO seplag_app;
GRANT SELECT ON ALL TABLES IN SCHEMA app TO seplag_app;

-- Dados que a aplicação cria, altera e apaga.
GRANT INSERT, UPDATE, DELETE ON
    app.usuario, app.usuario_papel, app.sessao, app.refresh_token, app.otp, app.limite_requisicao,
    app.conversa, app.mensagem, app.citacao, app.feedback, app.anexo, app.notificacao, app.idempotencia
TO seplag_app;

-- Dados que a aplicação cria e altera, mas não apaga.
GRANT INSERT, UPDATE ON
    app.consentimento, app.protocolo_sequencia, app.solicitacao, app.dicionario_resposta, app.relatorio_gerencial
TO seplag_app;

-- Registros que não mudam. Só o texto livre (motivo e justificativa) pode ser trocado, para a anonimização.
GRANT INSERT ON app.historico_situacao, app.relatorio_versao, app.revisao TO seplag_app;
GRANT UPDATE (motivo) ON app.historico_situacao TO seplag_app;
GRANT UPDATE (justificativa) ON app.revisao TO seplag_app;

-- Originais dos anexos. Não mudam (trigger), mas são apagados com o anexo (LGPD).
GRANT SELECT, INSERT, DELETE ON bronze.arquivo TO seplag_app;

-- Auditoria: em audit.evento, só gravar e ler.
GRANT SELECT, INSERT ON audit.evento, audit.chamada_ferramenta, audit.chamada_llm TO seplag_app;
GRANT SELECT, INSERT, UPDATE ON audit.execucao_agente TO seplag_app;
