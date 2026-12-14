-- audit.chamada_llm aceita as chamadas de OCR e de transcrição dos extratores (#56), gravadas pelo RegistradorPostgres (#100).
-- O CHECK original (V202612121804) só tinha as 4 operações de texto e recusaria essas linhas.

ALTER TABLE audit.chamada_llm DROP CONSTRAINT IF EXISTS chamada_llm_operacao_check;
ALTER TABLE audit.chamada_llm DROP CONSTRAINT IF EXISTS ck_chamada_llm_operacao;
ALTER TABLE audit.chamada_llm ADD CONSTRAINT ck_chamada_llm_operacao
    CHECK (operacao IN ('completar', 'completar_estruturado', 'transmitir', 'embeddings', 'ocr', 'transcricao'));
COMMENT ON COLUMN audit.chamada_llm.operacao IS
    'Tipo de chamada: completar, completar_estruturado, transmitir, embeddings, ocr (visão) ou transcricao (áudio)';
