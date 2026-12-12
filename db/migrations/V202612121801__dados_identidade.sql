-- Usuários, papéis, sessões, códigos por e-mail e consentimentos (#11; RF13 a RF15, RNF-SEG-02 a 05).

CREATE TABLE app.usuario (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    nome_cifrado     bytea,
    cpf_cifrado      bytea,
    cpf_hmac         text UNIQUE,
    email_cifrado    bytea,
    email_hmac       text UNIQUE,
    telefone_cifrado bytea,
    nome_exibicao    text NOT NULL,
    senha_hash       text,
    status           text NOT NULL DEFAULT 'pendente' CHECK (status IN ('pendente', 'ativo', 'bloqueado', 'desativado')),
    falhas_login     integer NOT NULL DEFAULT 0 CHECK (falhas_login >= 0),
    bloqueado_ate    timestamptz,
    ultimo_login_em  timestamptz,
    anonimizado_em   timestamptz,
    criado_em        timestamptz NOT NULL DEFAULT now(),
    atualizado_em    timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_usuario_ativo_completo CHECK (status <> 'ativo' OR (email_hmac IS NOT NULL AND senha_hash IS NOT NULL)),
    CONSTRAINT ck_usuario_anonimizado CHECK (anonimizado_em IS NULL OR num_nonnulls(nome_cifrado, cpf_cifrado, cpf_hmac,
        email_cifrado, email_hmac, telefone_cifrado, senha_hash) = 0)
);
COMMENT ON TABLE app.usuario IS 'Contas de solicitantes e da equipe. Dados pessoais só cifrados (pgcrypto); busca por HMAC.';
COMMENT ON COLUMN app.usuario.id IS 'Identificador interno';
COMMENT ON COLUMN app.usuario.nome_cifrado IS 'Nome completo cifrado (pgp_sym_encrypt)';
COMMENT ON COLUMN app.usuario.cpf_cifrado IS 'CPF cifrado. Nulo em contas da equipe criadas por convite';
COMMENT ON COLUMN app.usuario.cpf_hmac IS 'HMAC-SHA256 do CPF, para busca e unicidade';
COMMENT ON COLUMN app.usuario.email_cifrado IS 'E-mail cifrado';
COMMENT ON COLUMN app.usuario.email_hmac IS 'HMAC-SHA256 do e-mail normalizado, para busca e unicidade';
COMMENT ON COLUMN app.usuario.telefone_cifrado IS 'Telefone cifrado (opcional)';
COMMENT ON COLUMN app.usuario.nome_exibicao IS 'Primeiro nome ou apelido mostrado na tela';
COMMENT ON COLUMN app.usuario.senha_hash IS 'Hash scrypt com salt. Nulo até o convidado definir a senha';
COMMENT ON COLUMN app.usuario.status IS 'Situação da conta';
COMMENT ON COLUMN app.usuario.falhas_login IS 'Falhas de login seguidas (bloqueio progressivo)';
COMMENT ON COLUMN app.usuario.bloqueado_ate IS 'Fim do bloqueio temporário';
COMMENT ON COLUMN app.usuario.ultimo_login_em IS 'Último login concluído';
COMMENT ON COLUMN app.usuario.anonimizado_em IS 'Quando os dados pessoais foram eliminados (LGPD, RF25)';
COMMENT ON COLUMN app.usuario.criado_em IS 'Criação da conta';
COMMENT ON COLUMN app.usuario.atualizado_em IS 'Última alteração';
CREATE TRIGGER tg_atualizado_em BEFORE UPDATE ON app.usuario
    FOR EACH ROW EXECUTE FUNCTION app.definir_atualizado_em();

CREATE TABLE app.papel (
    codigo    app.codigo_papel PRIMARY KEY,
    descricao text NOT NULL
);
COMMENT ON TABLE app.papel IS 'Perfis de usuário (docs/01 §5)';
COMMENT ON COLUMN app.papel.codigo IS 'Código do perfil';
COMMENT ON COLUMN app.papel.descricao IS 'Descrição do perfil';

CREATE TABLE app.papel_permissao (
    papel     app.codigo_papel NOT NULL REFERENCES app.papel,
    permissao text NOT NULL CHECK (permissao ~ '^[a-z]+:[a-z_]+$'),
    PRIMARY KEY (papel, permissao)
);
COMMENT ON TABLE app.papel_permissao IS 'Permissões de cada perfil. Os códigos são os de x-permissao em contracts/openapi.yaml';
COMMENT ON COLUMN app.papel_permissao.papel IS 'Perfil';
COMMENT ON COLUMN app.papel_permissao.permissao IS 'Permissão concedida, no formato recurso:acao';

CREATE TABLE app.usuario_papel (
    usuario_id    uuid NOT NULL REFERENCES app.usuario ON DELETE CASCADE,
    papel         app.codigo_papel NOT NULL REFERENCES app.papel,
    atribuido_por uuid REFERENCES app.usuario,
    atribuido_em  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (usuario_id, papel)
);
COMMENT ON TABLE app.usuario_papel IS 'Perfis atribuídos a cada usuário';
COMMENT ON COLUMN app.usuario_papel.usuario_id IS 'Usuário';
COMMENT ON COLUMN app.usuario_papel.papel IS 'Perfil atribuído';
COMMENT ON COLUMN app.usuario_papel.atribuido_por IS 'Quem atribuiu. Nulo quando foi o sistema';
COMMENT ON COLUMN app.usuario_papel.atribuido_em IS 'Quando foi atribuído';

CREATE TABLE app.sessao (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id     uuid NOT NULL REFERENCES app.usuario ON DELETE CASCADE,
    familia_id     uuid NOT NULL,
    refresh_hash   text NOT NULL UNIQUE,
    criado_em      timestamptz NOT NULL DEFAULT now(),
    expira_em      timestamptz NOT NULL,
    rotacionado_em timestamptz,
    revogado_em    timestamptz,
    CHECK (expira_em > criado_em)
);
COMMENT ON TABLE app.sessao IS 'Refresh tokens. Cada rotação cria uma linha com a mesma família';
COMMENT ON COLUMN app.sessao.id IS 'Identificador do token';
COMMENT ON COLUMN app.sessao.usuario_id IS 'Dono da sessão';
COMMENT ON COLUMN app.sessao.familia_id IS 'Sessão de login. Reuso de token já rotacionado revoga a família inteira';
COMMENT ON COLUMN app.sessao.refresh_hash IS 'Hash do refresh token. O token nunca é gravado';
COMMENT ON COLUMN app.sessao.criado_em IS 'Emissão';
COMMENT ON COLUMN app.sessao.expira_em IS 'Validade (7 dias)';
COMMENT ON COLUMN app.sessao.rotacionado_em IS 'Quando foi trocado por um novo token';
COMMENT ON COLUMN app.sessao.revogado_em IS 'Quando foi revogado (logout, troca de senha ou reuso)';
CREATE INDEX ix_sessao_usuario ON app.sessao (usuario_id);
CREATE INDEX ix_sessao_familia ON app.sessao (familia_id);

CREATE TABLE app.codigo_verificacao (
    id                    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id            uuid NOT NULL REFERENCES app.usuario ON DELETE CASCADE,
    finalidade            text NOT NULL CHECK (finalidade IN ('confirmar_email', 'login', 'recuperar_senha')),
    codigo_hmac           text NOT NULL,
    tentativas            smallint NOT NULL DEFAULT 0 CHECK (tentativas BETWEEN 0 AND 5),
    criado_em             timestamptz NOT NULL DEFAULT now(),
    expira_em             timestamptz NOT NULL,
    reenvio_disponivel_em timestamptz NOT NULL,
    usado_em              timestamptz,
    CHECK (expira_em > criado_em)
);
COMMENT ON TABLE app.codigo_verificacao IS 'Códigos de 6 dígitos enviados por e-mail (RF14, RF15)';
COMMENT ON COLUMN app.codigo_verificacao.id IS 'desafio_id da API';
COMMENT ON COLUMN app.codigo_verificacao.usuario_id IS 'Destinatário';
COMMENT ON COLUMN app.codigo_verificacao.finalidade IS 'Para que serve o código';
COMMENT ON COLUMN app.codigo_verificacao.codigo_hmac IS 'HMAC do código. O código nunca é gravado';
COMMENT ON COLUMN app.codigo_verificacao.tentativas IS 'Tentativas erradas (máximo 5)';
COMMENT ON COLUMN app.codigo_verificacao.criado_em IS 'Emissão';
COMMENT ON COLUMN app.codigo_verificacao.expira_em IS 'Validade (10 minutos)';
COMMENT ON COLUMN app.codigo_verificacao.reenvio_disponivel_em IS 'A partir de quando pode ser reenviado (60 s)';
COMMENT ON COLUMN app.codigo_verificacao.usado_em IS 'Uso único: quando foi aceito';
CREATE INDEX ix_codigo_verificacao_usuario ON app.codigo_verificacao (usuario_id, finalidade, criado_em DESC);

CREATE TABLE app.consentimento (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id  uuid NOT NULL REFERENCES app.usuario ON DELETE CASCADE,
    tipo        text NOT NULL CHECK (tipo IN ('termo_uso', 'politica_privacidade')),
    versao      text NOT NULL,
    aceito_em   timestamptz NOT NULL DEFAULT now(),
    revogado_em timestamptz
);
COMMENT ON TABLE app.consentimento IS 'Aceites do termo de uso e da política de privacidade (RNF-LGPD-04)';
COMMENT ON COLUMN app.consentimento.id IS 'Identificador';
COMMENT ON COLUMN app.consentimento.usuario_id IS 'Quem aceitou';
COMMENT ON COLUMN app.consentimento.tipo IS 'Documento aceito';
COMMENT ON COLUMN app.consentimento.versao IS 'Versão aceita';
COMMENT ON COLUMN app.consentimento.aceito_em IS 'Quando aceitou';
COMMENT ON COLUMN app.consentimento.revogado_em IS 'Quando revogou';
CREATE UNIQUE INDEX uq_consentimento_vigente ON app.consentimento (usuario_id, tipo, versao) WHERE revogado_em IS NULL;
