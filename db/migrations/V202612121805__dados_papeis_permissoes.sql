-- Papéis e permissões iniciais, conforme a matriz de docs/01 §5 (#11, #81). Idempotente.

INSERT INTO app.papel (codigo, descricao) VALUES
    ('solicitante', 'Público externo que usa o chat e abre solicitações'),
    ('atendente', 'Analisa solicitações e edita minutas'),
    ('revisor', 'Edita, aprova e reprova respostas individuais'),
    ('gestor', 'Aprova respostas e relatórios gerenciais'),
    ('curador_acervo', 'Gerencia e autoriza as fontes do acervo'),
    ('auditor', 'Consulta a fila, os painéis e a auditoria'),
    ('admin', 'Gerencia usuários, papéis, configurações e acervo')
ON CONFLICT DO NOTHING;

-- Permissões comuns a todos os perfis.
INSERT INTO app.papel_permissao (papel, permissao)
SELECT p.codigo, c.permissao
FROM app.papel p CROSS JOIN (VALUES ('conta:propria'), ('chat:usar'), ('solicitacao:propria')) AS c (permissao)
ON CONFLICT DO NOTHING;

INSERT INTO app.papel_permissao (papel, permissao) VALUES
    ('atendente', 'fila:ver'),
    ('atendente', 'solicitacao:ver_conteudo'),
    ('atendente', 'minuta:editar'),
    ('atendente', 'dashboard:ver'),
    ('revisor', 'fila:ver'),
    ('revisor', 'solicitacao:ver_conteudo'),
    ('revisor', 'minuta:editar'),
    ('revisor', 'minuta:aprovar'),
    ('revisor', 'cpf:ver_completo'),
    ('revisor', 'dashboard:ver'),
    ('gestor', 'fila:ver'),
    ('gestor', 'solicitacao:ver_conteudo'),
    ('gestor', 'minuta:aprovar'),
    ('gestor', 'dashboard:ver'),
    ('gestor', 'relatorio:gerar'),
    ('gestor', 'relatorio:aprovar'),
    ('curador_acervo', 'acervo:gerenciar'),
    ('auditor', 'fila:ver'),
    ('auditor', 'dashboard:ver'),
    ('auditor', 'auditoria:ver'),
    ('admin', 'fila:ver'),
    ('admin', 'dashboard:ver'),
    ('admin', 'acervo:gerenciar'),
    ('admin', 'auditoria:ver'),
    ('admin', 'admin:gerenciar')
ON CONFLICT DO NOTHING;
