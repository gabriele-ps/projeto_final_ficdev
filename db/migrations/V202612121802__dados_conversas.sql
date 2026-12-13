-- Conversas do chat, mensagens, citações e feedback (#11; RF06, RF16, RF17, RF26).

CREATE TABLE app.conversa (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id    uuid NOT NULL REFERENCES app.usuario ON DELETE CASCADE,
    titulo_cifrado bytea CHECK (octet_length(titulo_cifrado) > 0),
    tags          text[] NOT NULL DEFAULT '{}' CHECK (tags <@ ARRAY['GERAL', 'SEP01', 'SEP02', 'SEP03', 'SEP04', 'SEP05', 'SEP06', 'SEP07', 'SEP08', 'SEP09', 'SEP10']::text[]),
    resumo_cifrado bytea CHECK (octet_length(resumo_cifrado) > 0),
    fixada        boolean NOT NULL DEFAULT false,
    arquivada     boolean NOT NULL DEFAULT false,
    criado_em     timestamptz NOT NULL DEFAULT now(),
    atualizado_em timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.conversa IS 'Conversas do chat. Retenção de 180 dias (RNF-LGPD-06)';
COMMENT ON COLUMN app.conversa.id IS 'Identificador';
COMMENT ON COLUMN app.conversa.usuario_id IS 'Dono da conversa';
COMMENT ON COLUMN app.conversa.titulo_cifrado IS 'Título, gerado da primeira mensagem ou editado, cifrado (ver ADR de criptografia). Nulo = mostrar Nova conversa';
COMMENT ON COLUMN app.conversa.tags IS 'Serviços marcados na conversa';
COMMENT ON COLUMN app.conversa.resumo_cifrado IS 'Resumo das mensagens antigas (memória do agente), cifrado (ver ADR de criptografia)';
COMMENT ON COLUMN app.conversa.fixada IS 'Fixada no topo da barra lateral';
COMMENT ON COLUMN app.conversa.arquivada IS 'Fora da lista principal';
COMMENT ON COLUMN app.conversa.criado_em IS 'Criação';
COMMENT ON COLUMN app.conversa.atualizado_em IS 'Última alteração. O repositório atualiza a conversa a cada mensagem';
CREATE TRIGGER tg_atualizado_em BEFORE UPDATE ON app.conversa
    FOR EACH ROW EXECUTE FUNCTION app.definir_atualizado_em();
CREATE INDEX ix_conversa_usuario ON app.conversa (usuario_id, fixada DESC, atualizado_em DESC);

CREATE TABLE app.mensagem (
    id                      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    conversa_id             uuid NOT NULL REFERENCES app.conversa ON DELETE CASCADE,
    papel                   text NOT NULL CHECK (papel IN ('usuario', 'assistente')),
    conteudo_cifrado        bytea NOT NULL CHECK (octet_length(conteudo_cifrado) > 0),
    tags                    text[] NOT NULL DEFAULT '{}' CHECK (tags <@ ARRAY['GERAL', 'SEP01', 'SEP02', 'SEP03', 'SEP04', 'SEP05', 'SEP06', 'SEP07', 'SEP08', 'SEP09', 'SEP10']::text[]),
    ordem                   bigint GENERATED ALWAYS AS IDENTITY,
    teve_evidencia          boolean,
    oferta_solicitacao      boolean NOT NULL DEFAULT false,
    bloqueada_por_guardrail boolean NOT NULL DEFAULT false,
    criado_em               timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.mensagem IS 'Mensagens das conversas';
COMMENT ON COLUMN app.mensagem.id IS 'Identificador';
COMMENT ON COLUMN app.mensagem.conversa_id IS 'Conversa';
COMMENT ON COLUMN app.mensagem.papel IS 'Quem escreveu';
COMMENT ON COLUMN app.mensagem.conteudo_cifrado IS 'Texto da mensagem, cifrado (ver ADR de criptografia). Pode conter dado pessoal digitado pelo usuário';
COMMENT ON COLUMN app.mensagem.tags IS 'Serviços da pergunta';
COMMENT ON COLUMN app.mensagem.ordem IS 'Ordem de gravação. Use para ordenar: criado_em repete dentro da mesma transação';
COMMENT ON COLUMN app.mensagem.teve_evidencia IS 'Se a resposta teve fonte no acervo. Nulo nas mensagens do usuário';
COMMENT ON COLUMN app.mensagem.oferta_solicitacao IS 'Se a resposta ofereceu abrir solicitação';
COMMENT ON COLUMN app.mensagem.bloqueada_por_guardrail IS 'Se um guardrail bloqueou a resposta';
COMMENT ON COLUMN app.mensagem.criado_em IS 'Envio';
CREATE INDEX ix_mensagem_conversa ON app.mensagem (conversa_id, ordem);

CREATE TABLE app.citacao (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    mensagem_id  uuid NOT NULL REFERENCES app.mensagem ON DELETE CASCADE,
    indice       integer NOT NULL CHECK (indice >= 1),
    documento_id text NOT NULL,
    chunk_id     text,
    titulo       text NOT NULL,
    url          text NOT NULL,
    trecho       text NOT NULL,
    pagina       integer CHECK (pagina >= 1),
    data_acesso  date NOT NULL,
    revogado     boolean NOT NULL DEFAULT false,
    UNIQUE (mensagem_id, indice)
);
COMMENT ON TABLE app.citacao IS 'Fontes citadas nas respostas do assistente. Cópia do que foi mostrado ao usuário';
COMMENT ON COLUMN app.citacao.id IS 'Identificador';
COMMENT ON COLUMN app.citacao.mensagem_id IS 'Resposta que cita';
COMMENT ON COLUMN app.citacao.indice IS 'Número [n] usado no texto';
COMMENT ON COLUMN app.citacao.documento_id IS 'Documento do acervo (ex.: SEP07-DOC-001)';
COMMENT ON COLUMN app.citacao.chunk_id IS 'Trecho do índice de busca';
COMMENT ON COLUMN app.citacao.titulo IS 'Título do documento';
COMMENT ON COLUMN app.citacao.url IS 'Endereço da fonte';
COMMENT ON COLUMN app.citacao.trecho IS 'Trecho citado';
COMMENT ON COLUMN app.citacao.pagina IS 'Página, quando houver';
COMMENT ON COLUMN app.citacao.data_acesso IS 'Data de acesso à fonte';
COMMENT ON COLUMN app.citacao.revogado IS 'Norma revogada, mostrada com aviso (RN07)';
CREATE INDEX ix_citacao_documento ON app.citacao (documento_id);

CREATE TABLE app.feedback (
    mensagem_id   uuid PRIMARY KEY REFERENCES app.mensagem ON DELETE CASCADE,
    avaliacao     text NOT NULL CHECK (avaliacao IN ('positivo', 'negativo')),
    motivo        text CHECK (motivo IN ('incorreta', 'incompleta', 'sem_fonte', 'dificil_de_entender', 'fora_do_tema', 'outro')),
    comentario_cifrado bytea CHECK (octet_length(comentario_cifrado) > 0),
    criado_em     timestamptz NOT NULL DEFAULT now(),
    atualizado_em timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE app.feedback IS 'Avaliação de uma resposta do chat (uma por mensagem)';
COMMENT ON COLUMN app.feedback.mensagem_id IS 'Resposta avaliada';
COMMENT ON COLUMN app.feedback.avaliacao IS 'Positiva ou negativa';
COMMENT ON COLUMN app.feedback.motivo IS 'Motivo';
COMMENT ON COLUMN app.feedback.comentario_cifrado IS 'Comentário livre, cifrado (ver ADR de criptografia). O máximo de 500 caracteres é conferido na aplicação';
COMMENT ON COLUMN app.feedback.criado_em IS 'Primeira avaliação';
COMMENT ON COLUMN app.feedback.atualizado_em IS 'Última alteração';
CREATE TRIGGER tg_atualizado_em BEFORE UPDATE ON app.feedback
    FOR EACH ROW EXECUTE FUNCTION app.definir_atualizado_em();
