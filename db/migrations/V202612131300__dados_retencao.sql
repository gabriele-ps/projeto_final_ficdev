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
    'Erro, sem dado pessoal. Anulado pela retenção ou pela anonimização do titular';
