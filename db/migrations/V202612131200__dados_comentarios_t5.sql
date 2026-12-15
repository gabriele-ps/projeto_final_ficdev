-- Descrição das colunas da T5, para o dicionário de dados gerado do catálogo (#48).
COMMENT ON COLUMN qualidade.vw_t5.codigo IS 'Código da regra (DQ01 a DQ14)';
COMMENT ON COLUMN qualidade.vw_t5.regra IS 'Nome da regra';
COMMENT ON COLUMN qualidade.vw_t5.dimensao IS 'Aspecto da qualidade que a regra mede';
COMMENT ON COLUMN qualidade.vw_t5.severidade IS 'Gravidade da falha: alta, media ou baixa';
COMMENT ON COLUMN qualidade.vw_t5.registros_avaliados IS 'Quantos registros a regra avaliou. Nulo se deu erro ou se ainda não foi medida';
COMMENT ON COLUMN qualidade.vw_t5.falhas IS 'Quantos registros falharam. Nulo se deu erro ou se ainda não foi medida';
COMMENT ON COLUMN qualidade.vw_t5.conformidade_pct IS 'Percentual sem falha, de 0 a 100, truncado em 2 casas. Nulo se não havia registros, se deu erro ou se ainda não foi medida';
COMMENT ON COLUMN qualidade.vw_t5.situacao IS 'Resultado da medição; nao_executada se a regra não foi medida na última execução';
COMMENT ON COLUMN qualidade.vw_t5.medido_em IS 'Fim da última execução concluída. Nulo se nunca houve';
