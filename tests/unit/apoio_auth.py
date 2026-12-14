"""Apoio dos testes da #26: CPFs fictícios e constantes (não é módulo de teste)."""


def gerar_cpf(base: str) -> str:
    """CPF fictício com dígitos verificadores válidos a partir de 9 dígitos arbitrários."""

    def dv(parcial: str) -> str:
        peso = len(parcial) + 1
        resto = sum(int(d) * (peso - i) for i, d in enumerate(parcial)) % 11
        return "0" if resto < 2 else str(11 - resto)

    d1 = dv(base)
    return base + d1 + dv(base + d1)


def formatar_cpf(cpf: str) -> str:
    return f"{cpf[:3]}.{cpf[3:6]}.{cpf[6:9]}-{cpf[9:]}"


# Chaves fictícias, só para testes (≥ 32 bytes); não são segredo.
CHAVE_JWT_TESTE = b"chave-ficticia-de-teste-" + b"0" * 16
CHAVE_CODIGOS_TESTE = b"chave-codigos-ficticia-" + b"0" * 16
SENHA_FORTE = "Ipe-Amarelo#Cuiab4"


def servico_teste(relogio=None):
    """Serviço de autenticação em memória com chaves fictícias (para injetar em ``criar_app``)."""
    from seplag_ia.core.seguranca.tokens import EmissorTokens
    from seplag_ia.dominio.autenticacao import NotificadorMemoria, RepositorioMemoria, ServicoAutenticacao

    extra = {"relogio": relogio} if relogio else {}
    return ServicoAutenticacao(
        RepositorioMemoria(),
        NotificadorMemoria(),
        EmissorTokens(CHAVE_JWT_TESTE),
        CHAVE_CODIGOS_TESTE,
        **extra,
    )


def alterar_usuario(repo, usuario_id, **campos):
    """Muda o estado interno de um usuário do repositório em memória (só para montar cenários)."""
    with repo._trava:
        for nome, valor in campos.items():
            setattr(repo._usuarios[usuario_id], nome, valor)


def alterar_desafio(repo, desafio_id, **campos):
    """Muda o estado interno de um desafio do repositório em memória (só para montar cenários)."""
    with repo._trava:
        for nome, valor in campos.items():
            setattr(repo._desafios[desafio_id], nome, valor)


def entrar_como(svc, papeis, *, aceites_em_dia=True):
    """Usuário ativo com ``papeis``, sessão aberta e access token, sem passar pelo login (#27).

    Devolve ``(usuario_id, access_token)``. Evita o scrypt do login nos testes da matriz.
    """
    import uuid
    from datetime import UTC, datetime

    from seplag_ia.dominio.autenticacao import VERSOES_VIGENTES, Sessao, Usuario

    agora = datetime.now(UTC)
    usuario_id = str(uuid.uuid4())
    svc.repo.inserir_usuario(
        Usuario(
            id=usuario_id,
            nome="Pessoa Fictícia",
            cpf=None,
            email=f"{usuario_id}@exemplo.gov.br",
            senha_hash=None,
            criado_em=agora,
            status="ativo",
            papeis=list(papeis),
            aceites=dict(VERSOES_VIGENTES) if aceites_em_dia else {},
        )
    )
    sid = str(uuid.uuid4())
    svc.repo.criar_sessao(Sessao(id=sid, usuario_id=usuario_id, criado_em=agora))
    return usuario_id, svc.emissor.emitir_acesso(usuario_id, list(papeis), sid, agora)


def sem_processamento():
    """Disparo do Workflow que não processa nada (#179).

    Para os testes das rotas de solicitações (#28) que conferem a situação logo depois de criar:
    sem ele, o ``POST`` dispara o ``ProcessarSolicitacao`` em segundo plano e a situação anda.
    """
    from seplag_ia.api.processamento import DisparoProcessamento

    def nao_montar():
        raise AssertionError("o Workflow não deveria ser montado neste teste")

    return DisparoProcessamento(nao_montar, lambda protocolo: None)
