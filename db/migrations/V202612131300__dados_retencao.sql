-- Retenção e anonimização (#49; RNF-LGPD-05 e 06): a aplicação pode apagar o texto das chamadas de ferramenta, mas não
-- reescrevê-lo. O resto da linha (ferramenta, resultado, duração) continua sem poder mudar.
GRANT UPDATE (entrada, saida) ON audit.chamada_ferramenta TO seplag_app;
CREATE TRIGGER tg_so_apaga_texto BEFORE UPDATE OF entrada, saida ON audit.chamada_ferramenta
    FOR EACH ROW WHEN (
        (NEW.entrada IS NOT NULL AND NEW.entrada IS DISTINCT FROM OLD.entrada)
        OR (NEW.saida IS NOT NULL AND NEW.saida IS DISTINCT FROM OLD.saida))
    EXECUTE FUNCTION audit.bloquear_alteracao();

COMMENT ON COLUMN audit.chamada_ferramenta.entrada IS
    'Parâmetros, com dados pessoais mascarados. Anulado pela retenção ou pela anonimização do titular';
COMMENT ON COLUMN audit.chamada_ferramenta.saida IS
    'Resultado resumido, com dados pessoais mascarados. Anulado pela retenção ou pela anonimização do titular';
COMMENT ON COLUMN audit.execucao_agente.erro IS
    'Código do erro. Anulado pela retenção ou pela anonimização do titular';

-- A aplicação não altera o conteúdo de uma resposta gravada. A exceção é o pedido de exclusão do titular, e só depois
-- de a conta estar anonimizada e sem solicitação em andamento. Isso evita uso por engano; não protege contra uma API
-- comprometida, que tem direito de alterar app.usuario.
CREATE FUNCTION app.remover_respostas_do_titular(p_usuario_id uuid) RETURNS integer
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    v_linhas integer;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM app.usuario WHERE id = p_usuario_id AND anonimizado_em IS NOT NULL) THEN
        RAISE EXCEPTION 'só é possível remover as respostas de uma conta anonimizada' USING ERRCODE = 'check_violation';
    END IF;
    IF EXISTS (SELECT 1 FROM app.solicitacao WHERE usuario_id = p_usuario_id
               AND situacao NOT IN ('respondida', 'cancelada', 'cancelada_por_decurso')) THEN
        RAISE EXCEPTION 'há solicitação em andamento' USING ERRCODE = 'check_violation';
    END IF;
    UPDATE app.dicionario_resposta SET conteudo = '{"removido": true}'
        WHERE solicitacao_id IN (SELECT id FROM app.solicitacao WHERE usuario_id = p_usuario_id);
    GET DIAGNOSTICS v_linhas = ROW_COUNT;
    RETURN v_linhas;
END
$$;
COMMENT ON FUNCTION app.remover_respostas_do_titular(uuid) IS
    'Troca por {"removido": true} o conteúdo das respostas de uma conta já anonimizada e devolve quantas mudou';
REVOKE ALL ON FUNCTION app.remover_respostas_do_titular(uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.remover_respostas_do_titular(uuid) TO seplag_app;
