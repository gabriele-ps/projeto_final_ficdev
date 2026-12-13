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
-- Cada sessão guarda os papéis em cache, e a criação feita por outra sessão só chega a ele quando as invalidações
-- pendentes são lidas (AcceptInvalidationMessages). Pegar o bloqueio de uma tabela força essa leitura. Sem isto, se a
-- outra migração acabou de criar o papel, o GRANT abaixo pode falhar com "role seplag_app does not exist". A tabela é
-- qualquer uma, e ACCESS SHARE é o mesmo bloqueio de um SELECT.
LOCK TABLE app.papel IN ACCESS SHARE MODE;

GRANT USAGE ON SCHEMA app, audit, bronze TO seplag_app;
GRANT SELECT ON ALL TABLES IN SCHEMA app TO seplag_app;

-- Dados que a aplicação cria, altera e apaga.
GRANT INSERT, UPDATE, DELETE ON
    app.usuario, app.usuario_papel, app.sessao, app.refresh_token, app.otp, app.limite_requisicao,
    app.feedback, app.notificacao, app.idempotencia
TO seplag_app;

-- Idem, mas só algumas colunas mudam: dono, arquivo, datas e texto citado ficam como foram gravados.
GRANT INSERT, DELETE ON app.conversa, app.mensagem, app.citacao, app.anexo TO seplag_app;
GRANT UPDATE (titulo_cifrado, resumo_cifrado, tags, fixada, arquivada, atualizado_em) ON app.conversa TO seplag_app;
GRANT UPDATE (solicitacao_id, mensagem_id, nome_arquivo, situacao_extracao) ON app.anexo TO seplag_app;
GRANT UPDATE (conteudo_cifrado, teve_evidencia, oferta_solicitacao, bloqueada_por_guardrail) ON app.mensagem
TO seplag_app;
GRANT UPDATE (revogado) ON app.citacao TO seplag_app;

-- Dados que a aplicação cria e altera, mas não apaga. Só as colunas que mudam de fato.
GRANT INSERT ON
    app.consentimento, app.solicitacao, app.pedido_complementacao, app.dicionario_resposta, app.relatorio_gerencial
TO seplag_app;
GRANT UPDATE (revogado_em) ON app.consentimento TO seplag_app;
GRANT UPDATE (descricao_cifrado, campos, campos_cifrado, pendencias, situacao, prazo, prazo_sla, responsavel_id,
    conversa_id, versao) ON app.solicitacao TO seplag_app;
GRANT UPDATE (pendencias, mensagem_cifrado, resposta_cifrado, respondido_em) ON app.pedido_complementacao TO seplag_app;
GRANT UPDATE (situacao, publicado_em) ON app.dicionario_resposta TO seplag_app;
GRANT UPDATE (situacao, periodo_inicio, periodo_fim, filtros, versao_atual, versao) ON app.relatorio_gerencial
TO seplag_app;

-- Registros que não mudam. Só o texto livre (motivo e justificativa) pode ser trocado, para a anonimização.
GRANT INSERT ON app.historico_situacao, app.relatorio_versao, app.revisao TO seplag_app;
GRANT UPDATE (motivo) ON app.historico_situacao TO seplag_app;
GRANT UPDATE (justificativa) ON app.revisao TO seplag_app;

-- Originais dos anexos. Não mudam, mas são apagados com o anexo (LGPD). Os do acervo, um trigger impede de apagar.
GRANT SELECT, INSERT, DELETE ON bronze.arquivo TO seplag_app;

-- Auditoria: em audit.evento, só gravar e ler.
GRANT SELECT, INSERT ON audit.evento, audit.chamada_ferramenta, audit.chamada_llm TO seplag_app;
GRANT SELECT, INSERT ON audit.execucao_agente TO seplag_app;
GRANT UPDATE (status, passos, custo_usd, erro, concluido_em) ON audit.execucao_agente TO seplag_app;
