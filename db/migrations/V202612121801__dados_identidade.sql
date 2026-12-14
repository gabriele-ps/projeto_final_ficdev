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
    CONSTRAINT ck_usuario_ativo_completo CHECK (status <> 'ativo' OR num_nulls(email_cifrado, email_hmac, senha_hash) = 0),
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
    permissao text NOT NULL,
    PRIMARY KEY (papel, permissao),
    CONSTRAINT ck_papel_permissao_catalogo CHECK (permissao IN (
        'conta:propria',
        'chat:usar',
        'solicitacao:propria',
        'fila:ver',
        'solicitacao:ver_conteudo',
        'minuta:editar',
        'minuta:aprovar',
        'cpf:ver_completo',
        'dashboard:ver',
        'relatorio:gerar',
        'relatorio:aprovar',
        'acervo:gerenciar',
        'auditoria:ver',
        'admin:gerenciar'))
);
COMMENT ON TABLE app.papel_permissao IS 'Permissões de cada perfil. Os códigos são os de x-permissao em contracts/openapi.yaml';
COMMENT ON COLUMN app.papel_permissao.papel IS 'Perfil';
COMMENT ON COLUMN app.papel_permissao.permissao IS 'Permissão concedida. Todas as do contrato, menos publico e cron, que nenhum perfil recebe';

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
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id  uuid NOT NULL REFERENCES app.usuario ON DELETE CASCADE,
    criado_em   timestamptz NOT NULL DEFAULT now(),
    revogado_em timestamptz
);
COMMENT ON TABLE app.sessao IS 'Sessões de login. O id vai no claim sid do token de acesso';
COMMENT ON COLUMN app.sessao.id IS 'Identificador da sessão';
COMMENT ON COLUMN app.sessao.usuario_id IS 'Dono da sessão';
COMMENT ON COLUMN app.sessao.criado_em IS 'Login';
COMMENT ON COLUMN app.sessao.revogado_em IS 'Quando foi revogada (logout, troca de senha ou reuso de refresh token)';
CREATE INDEX ix_sessao_usuario ON app.sessao (usuario_id);

CREATE TABLE app.refresh_token (
    hash      text PRIMARY KEY,
    sessao_id uuid NOT NULL REFERENCES app.sessao ON DELETE CASCADE,
    criado_em timestamptz NOT NULL DEFAULT now(),
    expira_em timestamptz NOT NULL,
    usado_em  timestamptz,
    CHECK (expira_em > criado_em)
);
COMMENT ON TABLE app.refresh_token IS 'Refresh tokens de cada sessão. Cada uso gera outro (rotação)';
COMMENT ON COLUMN app.refresh_token.hash IS 'SHA-256 do token. O token nunca é gravado';
COMMENT ON COLUMN app.refresh_token.sessao_id IS 'Sessão. Reuso de token já usado revoga a sessão inteira';
COMMENT ON COLUMN app.refresh_token.criado_em IS 'Emissão';
COMMENT ON COLUMN app.refresh_token.expira_em IS 'Validade (7 dias)';
COMMENT ON COLUMN app.refresh_token.usado_em IS 'Quando foi trocado por outro. Consumo: UPDATE ... WHERE usado_em IS NULL';
CREATE INDEX ix_refresh_token_sessao ON app.refresh_token (sessao_id);

CREATE TABLE app.otp (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id  uuid REFERENCES app.usuario ON DELETE CASCADE,
    ficticio    boolean NOT NULL DEFAULT false,
    finalidade  text NOT NULL CHECK (finalidade IN ('confirmar_email', '2fa', 'recuperacao_senha', 'troca_email')),
    codigo_hmac text NOT NULL,
    tentativas  integer NOT NULL DEFAULT 0 CHECK (tentativas >= 0),
    reenvios    integer NOT NULL DEFAULT 0 CHECK (reenvios >= 0),
    criado_em   timestamptz NOT NULL DEFAULT now(),
    enviado_em  timestamptz,
    expira_em   timestamptz NOT NULL,
    usado_em    timestamptz,
    CHECK (expira_em > criado_em),
    CONSTRAINT ck_otp_ficticio CHECK (ficticio = (usuario_id IS NULL))
);
COMMENT ON TABLE app.otp IS 'Desafios de código de 6 dígitos por e-mail (RF14, RF15, RNF-SEG-03)';
COMMENT ON COLUMN app.otp.id IS 'desafio_id da API';
COMMENT ON COLUMN app.otp.usuario_id IS 'Destinatário; NULL = desafio fictício, sem destinatário (#115)';
COMMENT ON COLUMN app.otp.ficticio IS
    'Desafio que nunca confere, para a resposta da API não revelar se a conta existe (#143)';
COMMENT ON COLUMN app.otp.finalidade IS 'Para que serve o código';
COMMENT ON COLUMN app.otp.codigo_hmac IS 'HMAC do código. O código nunca é gravado. No desafio fictício, hexadecimal aleatório de 64 caracteres';
COMMENT ON COLUMN app.otp.tentativas IS 'Tentativas erradas do código atual. O limite de 5 é do domínio';
COMMENT ON COLUMN app.otp.reenvios IS 'Reenvios do desafio. O limite de 5 é do domínio';
COMMENT ON COLUMN app.otp.criado_em IS 'Criação do desafio';
COMMENT ON COLUMN app.otp.enviado_em IS 'Último envio. Novo envio só depois de 60 s';
COMMENT ON COLUMN app.otp.expira_em IS 'Validade do código atual (10 minutos)';
COMMENT ON COLUMN app.otp.usado_em IS 'Uso único. Consumo: UPDATE ... WHERE usado_em IS NULL';
CREATE INDEX ix_otp_usuario ON app.otp (usuario_id);

CREATE TABLE app.limite_requisicao (
    chave         text NOT NULL,
    janela_inicio timestamptz NOT NULL,
    contagem      integer NOT NULL DEFAULT 1 CHECK (contagem >= 1),
    PRIMARY KEY (chave, janela_inicio)
);
COMMENT ON TABLE app.limite_requisicao IS 'Contadores de limite de requisições por janela de tempo (RNF-SEG-06)';
COMMENT ON COLUMN app.limite_requisicao.chave IS 'Operação e origem (ex.: login:hash). Sem IP, CPF ou e-mail em claro';
COMMENT ON COLUMN app.limite_requisicao.janela_inicio IS 'Início da janela';
COMMENT ON COLUMN app.limite_requisicao.contagem IS 'Requisições na janela. Some com INSERT ... ON CONFLICT DO UPDATE';
CREATE INDEX ix_limite_requisicao_janela ON app.limite_requisicao (janela_inicio);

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
