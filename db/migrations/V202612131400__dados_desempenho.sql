-- Desempenho (#50). Medições com scripts/medir_desempenho.py em docs/dados/desempenho.md.

-- A exclusão de conversa e de conta procura execuções só pelo identificador do alvo. Com alvo_id na frente, o índice
-- atende essa busca e também a busca por alvo e identificador.
DROP INDEX audit.ix_execucao_alvo;
CREATE INDEX ix_execucao_alvo ON audit.execucao_agente (alvo_id, alvo);

-- O Postgres compilava (JIT) estas consultas a cada chamada, e a compilação custava mais que a consulta. As outras
-- funções de gold não ganham com isto: tab_t6 fica até mais lenta, porque SET impede o Postgres de abrir a função.
ALTER FUNCTION gold.indicadores(date, date, text[], text[]) SET jit = off;
ALTER FUNCTION gold.tab_t2(date, date, text[], text[]) SET jit = off;
ALTER FUNCTION gold.snapshot_indicadores(jsonb) SET jit = off;
