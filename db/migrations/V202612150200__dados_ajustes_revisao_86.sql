-- Ajustes menores do banco apontados na revisão do PR #86 (#151; RNF-SEG-03, RNF-SEG-12).
-- As migrações V202612121801, V202612121803 e V202612121806 já foram mergeadas e não são editadas.
-- Idempotente: DROP ... IF EXISTS antes de ADD, REVOKE antes de GRANT e COMMENT ON.

-- ---------------------------------------------------------------- desafio fictício (#143)

-- O desafio fictício nunca confere, então nunca é consumido.
ALTER TABLE app.otp DROP CONSTRAINT IF EXISTS ck_otp_ficticio_sem_uso;
ALTER TABLE app.otp ADD CONSTRAINT ck_otp_ficticio_sem_uso CHECK (NOT ficticio OR usado_em IS NULL);
COMMENT ON CONSTRAINT ck_otp_ficticio_sem_uso ON app.otp IS
    'Desafio fictício (#143) nunca é consumido: usado_em fica nulo';

-- A aplicação só altera as colunas que mudam durante a vida do desafio. Destinatário, finalidade e a marca de
-- fictício ficam como foram gravados, para um desafio fictício não virar real. O REVOKE da tabela leva junto os
-- direitos por coluna, por isso o GRANT vem depois.
REVOKE UPDATE ON app.otp FROM seplag_app;
GRANT UPDATE (codigo_hmac, tentativas, reenvios, enviado_em, expira_em, usado_em) ON app.otp TO seplag_app;

-- ---------------------------------------------------------------- texto

COMMENT ON FUNCTION app.validar_situacao_relatorio() IS
    'Trigger: exige a situação inicial aguardando_revisao, recusa transição fora de app.transicao_relatorio_permitida, mudança de conteúdo sem nova revisão e aprovação sem texto';

-- Prazo do desafio fictício na retenção (1 dia depois de expira_em): fica em seplag_ia.dados.retencao (#118).
COMMENT ON COLUMN app.otp.ficticio IS
    'Desafio que nunca confere, para a resposta da API não revelar se a conta existe (#143). Nunca é consumido, a aplicação não muda esta marca e a retenção o apaga 1 dia depois de expira_em';
