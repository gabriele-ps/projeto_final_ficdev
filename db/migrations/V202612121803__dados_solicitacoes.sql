-- Solicitações, protocolo, estados, anexos, respostas, relatórios e notificações (#11, #81; RF01, RF04, RF08 a RF10, RF21).

CREATE TABLE app.protocolo_sequencia (
    ano    integer PRIMARY KEY CHECK (ano BETWEEN 2000 AND 9999),
    ultimo integer NOT NULL CHECK (ultimo BETWEEN 1 AND 999999)
);
COMMENT ON TABLE app.protocolo_sequencia IS 'Sequência de protocolos por ano (RN01). Uso exclusivo de app.proximo_protocolo';
COMMENT ON COLUMN app.protocolo_sequencia.ano IS 'Ano do protocolo';
COMMENT ON COLUMN app.protocolo_sequencia.ultimo IS 'Último número emitido no ano';

-- Roda com os direitos do dono: a aplicação emite protocolos, mas não escreve na sequência.
CREATE FUNCTION app.proximo_protocolo(p_ano integer) RETURNS text
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    INSERT INTO app.protocolo_sequencia AS s (ano, ultimo) VALUES (p_ano, 1)
    ON CONFLICT (ano) DO UPDATE SET ultimo = s.ultimo + 1
    RETURNING format('SEPLAG-%s-%s', ano, lpad(ultimo::text, 6, '0'));
$$;
COMMENT ON FUNCTION app.proximo_protocolo(integer) IS
    'Próximo protocolo do ano. A linha do ano fica travada até o fim da transação: não há colisão nem número pulado';
REVOKE ALL ON FUNCTION app.proximo_protocolo(integer) FROM PUBLIC;

CREATE TABLE app.transicao_permitida (
    de        app.situacao_solicitacao NOT NULL,
    para      app.situacao_solicitacao NOT NULL,
    descricao text NOT NULL,
    PRIMARY KEY (de, para),
    CHECK (de <> para)
);
COMMENT ON TABLE app.transicao_permitida IS 'Mudanças de situação aceitas (docs/01 §10)';
COMMENT ON COLUMN app.transicao_permitida.de IS 'Situação de origem';
COMMENT ON COLUMN app.transicao_permitida.para IS 'Situação de destino';
COMMENT ON COLUMN app.transicao_permitida.descricao IS 'O que provoca a mudança';

INSERT INTO app.transicao_permitida (de, para, descricao) VALUES
    ('recebida', 'em_processamento', 'Processamento iniciado'),
    ('recebida', 'cancelada', 'Cancelada pelo solicitante'),
    ('em_processamento', 'aguardando_revisao', 'Dicionário e minuta prontos'),
    ('em_processamento', 'aguardando_complementacao', 'Faltam dados ou anexos (RN02)'),
    ('em_processamento', 'erro_processamento', 'Falha técnica'),
    ('erro_processamento', 'em_processamento', 'Nova tentativa'),
    ('aguardando_complementacao', 'em_processamento', 'Solicitante complementou'),
    ('aguardando_complementacao', 'cancelada_por_decurso', 'Prazo vencido (RN03)'),
    ('aguardando_complementacao', 'cancelada', 'Cancelada pelo solicitante'),
    ('aguardando_revisao', 'aprovada', 'Revisão humana aprovou'),
    ('aguardando_revisao', 'reprovada', 'Revisão humana reprovou'),
    ('aguardando_revisao', 'em_correcao', 'Revisão humana pediu correção'),
    ('aguardando_revisao', 'aguardando_complementacao', 'Equipe pediu dados ao solicitante'),
    ('reprovada', 'em_correcao', 'Automática, pelo sistema, na mesma transação da reprovação'),
    ('em_correcao', 'em_processamento', 'Nova minuta pedida à IA'),
    ('em_correcao', 'aguardando_revisao', 'Edição manual concluída'),
    ('aprovada', 'respondida', 'Resposta aprovada publicada (RN08)'),
    ('aprovada', 'aguardando_revisao', 'Edição após a aprovação (RN08)')
ON CONFLICT DO NOTHING;

CREATE TABLE app.solicitacao (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    protocolo       text NOT NULL UNIQUE CHECK (protocolo ~ '^SEPLAG-[0-9]{4}-[0-9]{6}$'),
    usuario_id      uuid NOT NULL REFERENCES app.usuario,
    servico_codigo  app.codigo_servico NOT NULL,
    descricao_cifrado bytea NOT NULL CHECK (octet_length(descricao_cifrado) > 0),
    campos          jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(campos) = 'object'),
    campos_cifrado  bytea CHECK (octet_length(campos_cifrado) > 0),
    pendencias      jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(pendencias) = 'array'),
    situacao        app.situacao_solicitacao NOT NULL DEFAULT 'recebida',
    prazo           date,
    prazo_sla       date,
    responsavel_id  uuid REFERENCES app.usuario,
    conversa_id     uuid REFERENCES app.conversa ON DELETE SET NULL,
    protocolo_origem uuid REFERENCES app.solicitacao,
    idempotency_key text,
    versao          integer NOT NULL DEFAULT 1 CHECK (versao >= 1),
    criado_em       timestamptz NOT NULL DEFAULT now(),
    atualizado_em   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (usuario_id, idempotency_key),
    CONSTRAINT ck_solicitacao_origem CHECK (protocolo_origem <> id)
);
COMMENT ON TABLE app.solicitacao IS 'Solicitações formais (RF01)';
COMMENT ON COLUMN app.solicitacao.id IS 'Identificador interno';
COMMENT ON COLUMN app.solicitacao.protocolo IS 'Protocolo SEPLAG-AAAA-NNNNNN, gerado por trigger e imutável';
COMMENT ON COLUMN app.solicitacao.usuario_id IS 'Solicitante';
COMMENT ON COLUMN app.solicitacao.servico_codigo IS 'Serviço pedido';
COMMENT ON COLUMN app.solicitacao.descricao_cifrado IS 'Pedido do solicitante, cifrado (ver ADR de criptografia). O mínimo de 20 caracteres é conferido na aplicação';
COMMENT ON COLUMN app.solicitacao.campos IS 'Campos do serviço com valor controlado (data, número, opção de lista). Nunca texto livre nem dado pessoal';
COMMENT ON COLUMN app.solicitacao.campos_cifrado IS 'Objeto JSON com os campos de texto livre do serviço, cifrado (ver ADR de criptografia). Nulo quando não há';
COMMENT ON COLUMN app.solicitacao.pendencias IS 'O que falta o solicitante enviar agora. O histórico dos pedidos fica em app.pedido_complementacao';
COMMENT ON COLUMN app.solicitacao.situacao IS 'Situação atual. Mudança conferida por trigger';
COMMENT ON COLUMN app.solicitacao.prazo IS 'Prazo de complementação do solicitante (America/Cuiaba)';
COMMENT ON COLUMN app.solicitacao.prazo_sla IS 'Vencimento da revisão (RN04, America/Cuiaba)';
COMMENT ON COLUMN app.solicitacao.responsavel_id IS 'Servidor responsável pela análise';
COMMENT ON COLUMN app.solicitacao.conversa_id IS 'Conversa de origem';
COMMENT ON COLUMN app.solicitacao.protocolo_origem IS 'Solicitação reaberta por esta (RN03). Guarda o id, e não o texto do protocolo. A API confere se é do mesmo usuário e se foi cancelada por decurso';
COMMENT ON COLUMN app.solicitacao.idempotency_key IS 'Idempotency-Key da criação. Única por usuário';
COMMENT ON COLUMN app.solicitacao.versao IS 'Concorrência otimista: UPDATE ... SET versao = versao + 1 WHERE versao = :esperada';
COMMENT ON COLUMN app.solicitacao.criado_em IS 'Recebimento';
COMMENT ON COLUMN app.solicitacao.atualizado_em IS 'Última alteração';

-- Roda com os direitos do dono, para a aplicação não precisar chamar app.proximo_protocolo por conta própria.
CREATE FUNCTION app.preparar_solicitacao() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NEW.situacao <> 'recebida' THEN
        RAISE EXCEPTION 'solicitação deve começar como recebida, e não %', NEW.situacao
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.protocolo IS NOT NULL THEN
        RAISE EXCEPTION 'o protocolo é gerado pelo banco e não pode ser informado'
            USING ERRCODE = 'check_violation';
    END IF;
    NEW.protocolo := app.proximo_protocolo(
        extract(year FROM NEW.criado_em AT TIME ZONE 'America/Cuiaba')::integer);
    RETURN NEW;
END
$$;
COMMENT ON FUNCTION app.preparar_solicitacao() IS 'Trigger: gera o protocolo e exige a situação inicial recebida';

CREATE FUNCTION app.validar_alteracao_solicitacao() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.protocolo IS DISTINCT FROM OLD.protocolo THEN
        RAISE EXCEPTION 'o protocolo não pode ser alterado' USING ERRCODE = 'check_violation';
    END IF;
    IF (NEW.usuario_id, NEW.servico_codigo, NEW.criado_em, NEW.protocolo_origem, NEW.idempotency_key)
        IS DISTINCT FROM (OLD.usuario_id, OLD.servico_codigo, OLD.criado_em, OLD.protocolo_origem, OLD.idempotency_key)
    THEN
        RAISE EXCEPTION 'dono, serviço, data, origem e chave da solicitação não podem ser alterados'
            USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.situacao IS DISTINCT FROM OLD.situacao AND NOT EXISTS (
        SELECT 1 FROM app.transicao_permitida t WHERE t.de = OLD.situacao AND t.para = NEW.situacao
    ) THEN
        RAISE EXCEPTION 'transição não permitida: % para %', OLD.situacao, NEW.situacao
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
COMMENT ON FUNCTION app.validar_alteracao_solicitacao() IS
    'Trigger: recusa transição fora de app.transicao_permitida e mudança nos dados que identificam a solicitação';

CREATE TRIGGER tg_preparar BEFORE INSERT ON app.solicitacao
    FOR EACH ROW EXECUTE FUNCTION app.preparar_solicitacao();
CREATE TRIGGER tg_validar_alteracao BEFORE UPDATE ON app.solicitacao
    FOR EACH ROW EXECUTE FUNCTION app.validar_alteracao_solicitacao();
CREATE TRIGGER tg_atualizado_em BEFORE UPDATE ON app.solicitacao
    FOR EACH ROW EXECUTE FUNCTION app.definir_atualizado_em();
CREATE INDEX ix_solicitacao_usuario ON app.solicitacao (usuario_id, criado_em DESC);
CREATE INDEX ix_solicitacao_fila ON app.solicitacao (situacao, prazo_sla);
CREATE INDEX ix_solicitacao_conversa ON app.solicitacao (conversa_id);

CREATE TABLE app.historico_situacao (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    solicitacao_id uuid NOT NULL REFERENCES app.solicitacao,
    de             app.situacao_solicitacao,
    para           app.situacao_solicitacao NOT NULL,
    ator_id        uuid REFERENCES app.usuario,
    ator_papel     text NOT NULL CHECK (ator_papel IN ('sistema', 'solicitante', 'atendente', 'revisor', 'gestor', 'curador_acervo', 'auditor', 'admin')),
    motivo         text,
    automatica     boolean NOT NULL DEFAULT false,
    correlation_id text,
    ocorrido_em    timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT fk_historico_transicao FOREIGN KEY (de, para) REFERENCES app.transicao_permitida (de, para),
    CONSTRAINT ck_historico_inicio CHECK (de IS NOT NULL OR para = 'recebida')
);
COMMENT ON TABLE app.historico_situacao IS 'Linha do tempo da solicitação. Gravada pelo domínio na mesma transação da mudança';
COMMENT ON COLUMN app.historico_situacao.id IS 'Ordem de gravação';
COMMENT ON COLUMN app.historico_situacao.solicitacao_id IS 'Solicitação';
COMMENT ON COLUMN app.historico_situacao.de IS 'Situação anterior. Nula só no recebimento';
COMMENT ON COLUMN app.historico_situacao.para IS 'Nova situação';
COMMENT ON COLUMN app.historico_situacao.ator_id IS 'Quem provocou. Nulo quando foi o sistema';
COMMENT ON COLUMN app.historico_situacao.ator_papel IS 'Papel exercido, ou sistema';
COMMENT ON COLUMN app.historico_situacao.motivo IS 'Justificativa, já com dados pessoais mascarados';
COMMENT ON COLUMN app.historico_situacao.automatica IS 'Se foi feita pelo sistema, sem ação humana direta';
COMMENT ON COLUMN app.historico_situacao.correlation_id IS 'Liga o registro aos logs da requisição';
COMMENT ON COLUMN app.historico_situacao.ocorrido_em IS 'Quando ocorreu';
CREATE INDEX ix_historico_solicitacao ON app.historico_situacao (solicitacao_id, id);
-- Só o motivo pode mudar, para a anonimização (LGPD).
CREATE TRIGGER tg_imutavel BEFORE DELETE OR UPDATE OF solicitacao_id, de, para, ator_id, ator_papel, automatica,
    correlation_id, ocorrido_em ON app.historico_situacao
    FOR EACH ROW EXECUTE FUNCTION audit.bloquear_alteracao();

CREATE TABLE app.pedido_complementacao (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    solicitacao_id   uuid NOT NULL REFERENCES app.solicitacao,
    pendencias       jsonb NOT NULL CHECK (jsonb_typeof(pendencias) = 'array'),
    mensagem_cifrado bytea CHECK (octet_length(mensagem_cifrado) > 0),
    ator_id          uuid REFERENCES app.usuario,
    registrado_em    timestamptz NOT NULL DEFAULT now(),
    resposta_cifrado bytea CHECK (octet_length(resposta_cifrado) > 0),
    respondido_em    timestamptz,
    CONSTRAINT ck_pedido_resposta CHECK (resposta_cifrado IS NULL OR respondido_em IS NOT NULL)
);
COMMENT ON TABLE app.pedido_complementacao IS 'Pedidos de complementação e respostas do solicitante (RN02, RF19). Grave na mesma transação da mudança para aguardando_complementacao';
COMMENT ON COLUMN app.pedido_complementacao.id IS 'Identificador';
COMMENT ON COLUMN app.pedido_complementacao.solicitacao_id IS 'Solicitação';
COMMENT ON COLUMN app.pedido_complementacao.pendencias IS 'O que foi pedido. Sem dado pessoal';
COMMENT ON COLUMN app.pedido_complementacao.mensagem_cifrado IS 'Texto da equipe ao solicitante (mensagem_complementacao no contrato), cifrado (ver ADR de criptografia)';
COMMENT ON COLUMN app.pedido_complementacao.ator_id IS 'Quem pediu. Nulo quando foi o sistema: esse pedido não é mostrado ao solicitante';
COMMENT ON COLUMN app.pedido_complementacao.registrado_em IS 'Quando foi pedido';
COMMENT ON COLUMN app.pedido_complementacao.resposta_cifrado IS 'Texto do solicitante (ComplementacaoEntrada.texto), cifrado (ver ADR de criptografia). Nulo se ele só mandou campos ou anexos';
COMMENT ON COLUMN app.pedido_complementacao.respondido_em IS 'Quando o solicitante complementou';
CREATE INDEX ix_pedido_complementacao ON app.pedido_complementacao (solicitacao_id, registrado_em);

CREATE TABLE bronze.arquivo (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    sha256        text NOT NULL,
    mime          text NOT NULL,
    tamanho_bytes integer NOT NULL CHECK (tamanho_bytes >= 1),
    conteudo      bytea NOT NULL,
    origem_dado   text NOT NULL CHECK (origem_dado IN ('anexo', 'acervo')),
    id_execucao   uuid,
    data_ingestao timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_arquivo UNIQUE (sha256, origem_dado),
    CONSTRAINT ck_arquivo_tamanho CHECK (tamanho_bytes = octet_length(conteudo)),
    CONSTRAINT ck_arquivo_sha256 CHECK (sha256 = encode(sha256(conteudo), 'hex'))
);
COMMENT ON TABLE bronze.arquivo IS 'Arquivos originais, sem alteração (anexos e documentos do acervo)';
COMMENT ON COLUMN bronze.arquivo.id IS 'Identificador';
COMMENT ON COLUMN bronze.arquivo.sha256 IS 'SHA-256 do conteúdo. Arquivo repetido na mesma origem não é gravado de novo (RN05)';
COMMENT ON COLUMN bronze.arquivo.mime IS 'Tipo verificado pelo conteúdo';
COMMENT ON COLUMN bronze.arquivo.tamanho_bytes IS 'Tamanho';
COMMENT ON COLUMN bronze.arquivo.conteudo IS 'Conteúdo original. Anexos podem conter dado pessoal';
COMMENT ON COLUMN bronze.arquivo.origem_dado IS 'Anexo ou acervo. O mesmo arquivo nas duas origens ocupa duas linhas: assim, apagar o anexo (LGPD) não afeta o acervo';
COMMENT ON COLUMN bronze.arquivo.id_execucao IS 'Execução do pipeline que gravou. Nulo em anexos';
COMMENT ON COLUMN bronze.arquivo.data_ingestao IS 'Gravação';
CREATE TRIGGER tg_imutavel BEFORE UPDATE ON bronze.arquivo
    FOR EACH ROW EXECUTE FUNCTION audit.bloquear_alteracao();
CREATE TRIGGER tg_preservar_acervo BEFORE DELETE ON bronze.arquivo
    FOR EACH ROW WHEN (OLD.origem_dado = 'acervo') EXECUTE FUNCTION audit.bloquear_alteracao();

CREATE TABLE app.anexo (
    id                uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id        uuid NOT NULL REFERENCES app.usuario,
    solicitacao_id    uuid REFERENCES app.solicitacao,
    mensagem_id       uuid REFERENCES app.mensagem ON DELETE SET NULL,
    arquivo_id        uuid NOT NULL REFERENCES bronze.arquivo,
    nome_arquivo      text NOT NULL,
    tipo              text NOT NULL,
    tamanho_bytes     integer NOT NULL CHECK (tamanho_bytes BETWEEN 1 AND 4194304),
    situacao_extracao text NOT NULL DEFAULT 'pendente' CHECK (situacao_extracao IN ('pendente', 'extraido', 'erro')),
    criado_em         timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_anexo_tipo CHECK (tipo IN (
        'application/pdf',
        'image/png',
        'image/jpeg',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        'text/csv',
        'application/json',
        'audio/mpeg',
        'audio/wav',
        'audio/mp4',
        'audio/webm',
        'audio/ogg'))
);
COMMENT ON TABLE app.anexo IS 'Arquivos enviados pelos usuários. O conteúdo fica em bronze.arquivo';
COMMENT ON COLUMN app.anexo.id IS 'Identificador';
COMMENT ON COLUMN app.anexo.usuario_id IS 'Quem enviou';
COMMENT ON COLUMN app.anexo.solicitacao_id IS 'Solicitação. Nula até o vínculo ou em anexo do chat';
COMMENT ON COLUMN app.anexo.mensagem_id IS 'Mensagem do chat em que foi enviado';
COMMENT ON COLUMN app.anexo.arquivo_id IS 'Arquivo original';
COMMENT ON COLUMN app.anexo.nome_arquivo IS 'Nome já sanitizado';
COMMENT ON COLUMN app.anexo.tipo IS 'Tipo permitido (RF02)';
COMMENT ON COLUMN app.anexo.tamanho_bytes IS 'Tamanho (máximo 4 MB)';
COMMENT ON COLUMN app.anexo.situacao_extracao IS 'Andamento da leitura do conteúdo';
COMMENT ON COLUMN app.anexo.criado_em IS 'Envio';
CREATE INDEX ix_anexo_solicitacao ON app.anexo (solicitacao_id);
CREATE INDEX ix_anexo_usuario ON app.anexo (usuario_id);
CREATE INDEX ix_anexo_arquivo ON app.anexo (arquivo_id);
CREATE INDEX ix_anexo_mensagem ON app.anexo (mensagem_id);

CREATE TABLE app.dicionario_resposta (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    solicitacao_id uuid NOT NULL REFERENCES app.solicitacao,
    versao         integer NOT NULL CHECK (versao >= 1),
    conteudo       jsonb NOT NULL CHECK (jsonb_typeof(conteudo) = 'object'),
    origem         text NOT NULL CHECK (origem IN ('ia', 'edicao_humana')),
    editado_por    uuid REFERENCES app.usuario,
    situacao       app.situacao_solicitacao NOT NULL,
    publicado_em   timestamptz,
    criado_em      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (solicitacao_id, versao),
    CONSTRAINT ck_dicionario_editor CHECK (origem <> 'edicao_humana' OR editado_por IS NOT NULL),
    CONSTRAINT ck_dicionario_publicado CHECK (publicado_em IS NULL OR situacao IN ('aprovada', 'respondida'))
);
COMMENT ON TABLE app.dicionario_resposta IS 'Versões do DicionarioResposta de cada solicitação (RF10)';
COMMENT ON COLUMN app.dicionario_resposta.id IS 'Identificador da versão';
COMMENT ON COLUMN app.dicionario_resposta.solicitacao_id IS 'Solicitação';
COMMENT ON COLUMN app.dicionario_resposta.versao IS 'Número da versão. Toda edição cria outra';
COMMENT ON COLUMN app.dicionario_resposta.conteudo IS 'Dicionário conforme contracts/schemas/dicionario_resposta.v1.json. CPF, e-mail e telefone só mascarados';
COMMENT ON COLUMN app.dicionario_resposta.origem IS 'Quem produziu a versão';
COMMENT ON COLUMN app.dicionario_resposta.editado_por IS 'Último editor, para a segregação de funções (RN10). Versão da IA com orientação: quem orientou. Sem orientação: copie da versão anterior';
COMMENT ON COLUMN app.dicionario_resposta.situacao IS 'Situação registrada para a versão';
COMMENT ON COLUMN app.dicionario_resposta.publicado_em IS 'Quando foi publicada ao solicitante. Só a versão aprovada';
COMMENT ON COLUMN app.dicionario_resposta.criado_em IS 'Criação da versão';

-- Versão gravada não muda: correção é versão nova, que passa por outra revisão (RN08, RN10). A única troca aceita é a
-- da anonimização (LGPD), por um conteúdo fixo, e só o dono do banco tem direito a ela.
CREATE FUNCTION app.proteger_dicionario() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.situacao IN ('aprovada', 'respondida') OR NEW.publicado_em IS NOT NULL THEN
            RAISE EXCEPTION 'versão de resposta não pode nascer aprovada nem publicada'
                USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.situacao IS DISTINCT FROM OLD.situacao AND (
        (NEW.situacao = 'aprovada' AND OLD.situacao <> 'aguardando_revisao')
        OR (NEW.situacao = 'respondida' AND OLD.situacao <> 'aprovada'))
    THEN
        RAISE EXCEPTION 'transição não permitida na versão da resposta: % para %', OLD.situacao, NEW.situacao
            USING ERRCODE = 'check_violation';
    END IF;
    IF OLD.publicado_em IS NOT NULL AND NEW.publicado_em IS DISTINCT FROM OLD.publicado_em THEN
        RAISE EXCEPTION 'a data de publicação não pode ser alterada' USING ERRCODE = 'check_violation';
    END IF;
    IF (NEW.id, NEW.solicitacao_id, NEW.versao, NEW.origem, NEW.editado_por, NEW.criado_em)
        IS DISTINCT FROM (OLD.id, OLD.solicitacao_id, OLD.versao, OLD.origem, OLD.editado_por, OLD.criado_em)
        OR (NEW.conteudo IS DISTINCT FROM OLD.conteudo AND NEW.conteudo <> '{"removido": true}')
    THEN
        RAISE EXCEPTION 'versão de resposta gravada não pode ser alterada; crie outra versão'
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
COMMENT ON FUNCTION app.proteger_dicionario() IS
    'Trigger: versão do dicionário não nasce aprovada, só é aprovada a partir de aguardando_revisao e não muda de conteúdo';
CREATE TRIGGER tg_proteger BEFORE INSERT OR UPDATE ON app.dicionario_resposta
    FOR EACH ROW EXECUTE FUNCTION app.proteger_dicionario();

CREATE TABLE app.transicao_relatorio_permitida (
    de        app.situacao_relatorio NOT NULL,
    para      app.situacao_relatorio NOT NULL,
    descricao text NOT NULL,
    PRIMARY KEY (de, para)
);
COMMENT ON TABLE app.transicao_relatorio_permitida IS 'Mudanças de situação aceitas no relatório gerencial (docs/01 §10.1)';
COMMENT ON COLUMN app.transicao_relatorio_permitida.de IS 'Situação de origem';
COMMENT ON COLUMN app.transicao_relatorio_permitida.para IS 'Situação de destino';
COMMENT ON COLUMN app.transicao_relatorio_permitida.descricao IS 'O que provoca a mudança';

INSERT INTO app.transicao_relatorio_permitida (de, para, descricao) VALUES
    ('aguardando_revisao', 'aprovado', 'Gestor aprovou'),
    ('aguardando_revisao', 'reprovado', 'Gestor reprovou'),
    ('aguardando_revisao', 'em_correcao', 'Gestor pediu correção'),
    ('aguardando_revisao', 'aguardando_revisao', 'Edição pelo gestor (nova versão)'),
    ('em_correcao', 'aguardando_revisao', 'Edição ou regeração'),
    ('reprovado', 'aguardando_revisao', 'Regeração')
ON CONFLICT DO NOTHING;

CREATE TABLE app.relatorio_gerencial (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    situacao       app.situacao_relatorio NOT NULL DEFAULT 'aguardando_revisao',
    periodo_inicio date NOT NULL,
    periodo_fim    date NOT NULL,
    filtros        jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(filtros) = 'object'),
    versao_atual   integer NOT NULL DEFAULT 1 CHECK (versao_atual >= 1),
    versao         integer NOT NULL DEFAULT 1 CHECK (versao >= 1),
    criado_por     uuid NOT NULL REFERENCES app.usuario,
    criado_em      timestamptz NOT NULL DEFAULT now(),
    atualizado_em  timestamptz NOT NULL DEFAULT now(),
    CHECK (periodo_fim >= periodo_inicio)
);
COMMENT ON TABLE app.relatorio_gerencial IS 'Relatórios gerenciais (RF08, RF09)';
COMMENT ON COLUMN app.relatorio_gerencial.id IS 'Identificador';
COMMENT ON COLUMN app.relatorio_gerencial.situacao IS 'Situação atual. Mudança conferida por trigger';
COMMENT ON COLUMN app.relatorio_gerencial.periodo_inicio IS 'Início do período, inclusive (America/Cuiaba)';
COMMENT ON COLUMN app.relatorio_gerencial.periodo_fim IS 'Fim do período, inclusive (America/Cuiaba)';
COMMENT ON COLUMN app.relatorio_gerencial.filtros IS 'Serviços e situações filtrados';
COMMENT ON COLUMN app.relatorio_gerencial.versao_atual IS 'Versão do texto em vigor (app.relatorio_versao)';
COMMENT ON COLUMN app.relatorio_gerencial.versao IS 'Concorrência otimista: UPDATE ... SET versao = versao + 1 WHERE versao = :esperada';
COMMENT ON COLUMN app.relatorio_gerencial.criado_por IS 'Quem pediu o relatório';
COMMENT ON COLUMN app.relatorio_gerencial.criado_em IS 'Pedido';
COMMENT ON COLUMN app.relatorio_gerencial.atualizado_em IS 'Última alteração';
CREATE FUNCTION app.validar_situacao_relatorio() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    mudou_conteudo boolean := TG_OP = 'UPDATE'
        AND (NEW.versao_atual, NEW.filtros, NEW.periodo_inicio, NEW.periodo_fim)
            IS DISTINCT FROM (OLD.versao_atual, OLD.filtros, OLD.periodo_inicio, OLD.periodo_fim);
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.situacao <> 'aguardando_revisao' THEN
            RAISE EXCEPTION 'relatório deve começar como aguardando_revisao, e não %', NEW.situacao
                USING ERRCODE = 'check_violation';
        END IF;
    ELSIF mudou_conteudo AND NEW.situacao <> 'aguardando_revisao' THEN
        RAISE EXCEPTION 'texto, filtros e período do relatório só mudam com nova revisão, e não em %', NEW.situacao
            USING ERRCODE = 'check_violation';
    ELSIF (NEW.situacao IS DISTINCT FROM OLD.situacao OR mudou_conteudo) AND NOT EXISTS (
        SELECT 1 FROM app.transicao_relatorio_permitida t WHERE t.de = OLD.situacao AND t.para = NEW.situacao
    ) THEN
        RAISE EXCEPTION 'transição não permitida: % para %', OLD.situacao, NEW.situacao
            USING ERRCODE = 'check_violation';
    ELSIF NEW.situacao = 'aprovado' AND OLD.situacao <> 'aprovado' AND NOT EXISTS (
        SELECT 1 FROM app.relatorio_versao v WHERE v.relatorio_id = NEW.id AND v.versao = NEW.versao_atual
    ) THEN
        RAISE EXCEPTION 'relatório sem o texto da versão % não pode ser aprovado', NEW.versao_atual
            USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
COMMENT ON FUNCTION app.validar_situacao_relatorio() IS
    'Trigger: exige a situação inicial aguardando_revisao, recusa transição fora de app.transicao_relatorio_permitida mudança de conteúdo sem nova revisão e aprovação sem texto';
CREATE TRIGGER tg_validar_situacao BEFORE INSERT OR UPDATE ON app.relatorio_gerencial
    FOR EACH ROW EXECUTE FUNCTION app.validar_situacao_relatorio();
CREATE TRIGGER tg_atualizado_em BEFORE UPDATE ON app.relatorio_gerencial
    FOR EACH ROW EXECUTE FUNCTION app.definir_atualizado_em();

CREATE TABLE app.relatorio_versao (
    relatorio_id       uuid NOT NULL REFERENCES app.relatorio_gerencial ON DELETE CASCADE,
    versao             integer NOT NULL CHECK (versao >= 1),
    origem             text NOT NULL CHECK (origem IN ('ia', 'edicao_humana')),
    editado_por        uuid REFERENCES app.usuario,
    texto_markdown     text NOT NULL,
    snapshot           jsonb NOT NULL,
    versao_dados       text NOT NULL,
    indicadores_usados text[] NOT NULL DEFAULT '{}',
    alertas            text[] NOT NULL DEFAULT '{}',
    modelo             text,
    prompt_versao      text,
    criado_em          timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (relatorio_id, versao),
    CHECK (origem <> 'edicao_humana' OR editado_por IS NOT NULL)
);
COMMENT ON TABLE app.relatorio_versao IS 'Versões do texto de cada relatório gerencial';
COMMENT ON COLUMN app.relatorio_versao.relatorio_id IS 'Relatório';
COMMENT ON COLUMN app.relatorio_versao.versao IS 'Número da versão';
COMMENT ON COLUMN app.relatorio_versao.origem IS 'Quem produziu a versão';
COMMENT ON COLUMN app.relatorio_versao.editado_por IS 'Editor, quando a versão é humana';
COMMENT ON COLUMN app.relatorio_versao.texto_markdown IS 'Texto do relatório';
COMMENT ON COLUMN app.relatorio_versao.snapshot IS 'Números das views gold, única entrada do LLM (docs/01 §8.4)';
COMMENT ON COLUMN app.relatorio_versao.versao_dados IS 'Hash do snapshot';
COMMENT ON COLUMN app.relatorio_versao.indicadores_usados IS 'Códigos dos indicadores citados';
COMMENT ON COLUMN app.relatorio_versao.alertas IS 'Alertas do validador (ex.: numero_fora_do_snapshot)';
COMMENT ON COLUMN app.relatorio_versao.modelo IS 'Modelo de IA usado';
COMMENT ON COLUMN app.relatorio_versao.prompt_versao IS 'Versão do prompt';
COMMENT ON COLUMN app.relatorio_versao.criado_em IS 'Criação da versão';

CREATE FUNCTION app.validar_versao_relatorio() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    situacao_atual text;
BEGIN
    -- A trava impede que o relatório seja aprovado enquanto a versão é gravada.
    SELECT r.situacao INTO situacao_atual FROM app.relatorio_gerencial r
    WHERE r.id = NEW.relatorio_id FOR NO KEY UPDATE;
    IF situacao_atual = 'aprovado' THEN
        RAISE EXCEPTION 'relatório aprovado não aceita nova versão' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$$;
COMMENT ON FUNCTION app.validar_versao_relatorio() IS 'Trigger: recusa versão nova em relatório aprovado';
CREATE TRIGGER tg_validar_versao BEFORE INSERT ON app.relatorio_versao
    FOR EACH ROW EXECUTE FUNCTION app.validar_versao_relatorio();

CREATE TABLE app.revisao (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    alvo_tipo     text NOT NULL CHECK (alvo_tipo IN ('dicionario_resposta', 'relatorio_gerencial')),
    alvo_id       uuid NOT NULL,
    versao        integer NOT NULL CHECK (versao >= 1),
    decisao       text NOT NULL CHECK (decisao IN ('aprovar', 'reprovar', 'corrigir')),
    revisor_id    uuid NOT NULL REFERENCES app.usuario,
    justificativa text,
    decidido_em   timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT ck_revisao_justificativa CHECK (decisao = 'aprovar' OR length(btrim(coalesce(justificativa, ''))) >= 5)
);
COMMENT ON TABLE app.revisao IS 'Decisões humanas sobre minutas individuais e relatórios (RF09, RF10)';
COMMENT ON COLUMN app.revisao.id IS 'Identificador';
COMMENT ON COLUMN app.revisao.alvo_tipo IS 'O que foi revisado';
COMMENT ON COLUMN app.revisao.alvo_id IS 'Id em app.dicionario_resposta ou app.relatorio_gerencial, conforme alvo_tipo (sem chave estrangeira)';
COMMENT ON COLUMN app.revisao.versao IS 'Versão revisada';
COMMENT ON COLUMN app.revisao.decisao IS 'Decisão';
COMMENT ON COLUMN app.revisao.revisor_id IS 'Quem decidiu';
COMMENT ON COLUMN app.revisao.justificativa IS 'Obrigatória ao reprovar ou pedir correção';
COMMENT ON COLUMN app.revisao.decidido_em IS 'Quando decidiu';
CREATE INDEX ix_revisao_alvo ON app.revisao (alvo_tipo, alvo_id, versao);

CREATE TABLE app.notificacao (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    usuario_id       uuid NOT NULL REFERENCES app.usuario ON DELETE CASCADE,
    tipo             text NOT NULL,
    solicitacao_id   uuid REFERENCES app.solicitacao,
    relatorio_id     uuid REFERENCES app.relatorio_gerencial ON DELETE CASCADE,
    titulo           text NOT NULL,
    texto            text,
    email_status     text NOT NULL DEFAULT 'pendente' CHECK (email_status IN ('pendente', 'enviada', 'falhou', 'nao_enviar')),
    email_tentativas smallint NOT NULL DEFAULT 0 CHECK (email_tentativas >= 0),
    email_enviado_em timestamptz,
    email_erro       text CHECK (email_erro ~ '^[a-z0-9_.]{1,60}$'),
    chave_unica      text,
    lida_em          timestamptz,
    criado_em        timestamptz NOT NULL DEFAULT now(),
    UNIQUE (usuario_id, chave_unica),
    CONSTRAINT ck_notificacao_tipo CHECK (tipo IN (
        'codigo_2fa',
        'solicitacao_recebida',
        'complementacao_pedida',
        'complementacao_prazo_d2',
        'resposta_aprovada',
        'minuta_sla_d2',
        'minuta_sla_vencida',
        'relatorio_pronto_revisao',
        'solicitacao_cancelada_decurso'))
);
COMMENT ON TABLE app.notificacao IS 'Avisos na aplicação e fila de e-mails (outbox, RF21 e RF22)';
COMMENT ON COLUMN app.notificacao.id IS 'Identificador';
COMMENT ON COLUMN app.notificacao.usuario_id IS 'Destinatário';
COMMENT ON COLUMN app.notificacao.tipo IS 'Evento que gerou o aviso';
COMMENT ON COLUMN app.notificacao.solicitacao_id IS 'Solicitação relacionada';
COMMENT ON COLUMN app.notificacao.relatorio_id IS 'Relatório relacionado';
COMMENT ON COLUMN app.notificacao.titulo IS 'Título';
COMMENT ON COLUMN app.notificacao.texto IS 'Texto do aviso. Nunca contém o código de verificação';
COMMENT ON COLUMN app.notificacao.email_status IS 'Envio por e-mail. nao_enviar quando o usuário desligou o aviso';
COMMENT ON COLUMN app.notificacao.email_tentativas IS 'Tentativas de envio';
COMMENT ON COLUMN app.notificacao.email_enviado_em IS 'Envio concluído';
COMMENT ON COLUMN app.notificacao.email_erro IS 'Só o código do último erro, nunca a mensagem';
COMMENT ON COLUMN app.notificacao.chave_unica IS 'Evita aviso repetido ao mesmo usuário (ex.: minuta_sla_d2:protocolo:data)';
COMMENT ON COLUMN app.notificacao.lida_em IS 'Quando foi lida na aplicação';
COMMENT ON COLUMN app.notificacao.criado_em IS 'Criação';
CREATE INDEX ix_notificacao_usuario ON app.notificacao (usuario_id, criado_em DESC);
CREATE INDEX ix_notificacao_solicitacao ON app.notificacao (solicitacao_id);
CREATE INDEX ix_notificacao_fila ON app.notificacao (criado_em) WHERE email_status IN ('pendente', 'falhou');

CREATE TABLE app.idempotencia (
    usuario_id uuid NOT NULL REFERENCES app.usuario ON DELETE CASCADE,
    operacao   text NOT NULL,
    chave      text NOT NULL,
    corpo_hash text NOT NULL,
    recurso_id uuid,
    criado_em  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (usuario_id, operacao, chave)
);
COMMENT ON TABLE app.idempotencia IS 'Respostas das operações com Idempotency-Key (RF12)';
COMMENT ON COLUMN app.idempotencia.usuario_id IS 'Quem chamou';
COMMENT ON COLUMN app.idempotencia.operacao IS 'operationId da API (ex.: solicitacoes_criar)';
COMMENT ON COLUMN app.idempotencia.chave IS 'Valor de Idempotency-Key';
COMMENT ON COLUMN app.idempotencia.corpo_hash IS 'SHA-256 do corpo. Mesma chave com corpo diferente é conflito (409)';
COMMENT ON COLUMN app.idempotencia.recurso_id IS 'Recurso criado. Nulo enquanto a primeira chamada está em andamento';
COMMENT ON COLUMN app.idempotencia.criado_em IS 'Primeira chamada';
