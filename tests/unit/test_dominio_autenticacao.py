"""Issue #26: serviço de autenticação com repositório e notificador em memória.

Relógio injetado (sem sleep), sem rede, sem banco. Dados fictícios.
"""

from datetime import UTC, datetime, timedelta

import pytest
from apoio_auth import CHAVE_CODIGOS_TESTE, CHAVE_JWT_TESTE, SENHA_FORTE, formatar_cpf, gerar_cpf

from seplag_ia.core.erros import MuitasRequisicoes, NaoAutenticado
from seplag_ia.core.seguranca.senhas import ParametrosScrypt, gerar_hash, precisa_rehash
from seplag_ia.core.seguranca.tokens import EmissorTokens
from seplag_ia.dominio import autenticacao as aut
from seplag_ia.dominio.autenticacao import (
    MSG_CODIGO_INVALIDO,
    MSG_CONFIRMAR_EMAIL,
    MSG_LOGIN_INVALIDO,
    AceitePendente,
    DadosInvalidos,
    NotificadorConsole,
    NotificadorMemoria,
    RepositorioMemoria,
    ServicoAutenticacao,
)

CPF = gerar_cpf("529982247")
CPF_FMT = formatar_cpf(CPF)
CPF2 = gerar_cpf("111444777")
EMAIL = "maria.ficticia@exemplo.gov.br"
NOME = "Maria Fictícia da Silva"
SENHA = SENHA_FORTE


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.agora

    def avancar(self, **delta: float) -> None:
        self.agora += timedelta(**delta)


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture
def notif():
    return NotificadorMemoria()


@pytest.fixture
def repo():
    return RepositorioMemoria()


@pytest.fixture
def svc(repo, notif, relogio):
    return ServicoAutenticacao(
        repositorio=repo,
        notificador=notif,
        emissor=EmissorTokens(CHAVE_JWT_TESTE),
        chave_codigos=CHAVE_CODIGOS_TESTE,
        relogio=relogio,
    )


def cadastrar(svc, **extra):
    dados = {
        "nome": NOME,
        "cpf": CPF_FMT,
        "email": EMAIL,
        "senha": SENHA,
        "termo_uso_versao": "1.0",
        "politica_privacidade_versao": "1.0",
    }
    dados.update(extra)
    return svc.cadastrar(**dados)


def conta_ativa(svc, notif, **extra):
    desafio = cadastrar(svc, **extra)
    svc.confirmar_email(desafio.desafio_id, notif.ultimo_codigo(desafio.desafio_id))
    return desafio


# ------------------------------------------------------------------ cadastro
def test_cadastro_cria_conta_pendente_e_envia_codigo(svc, repo, notif, relogio):
    desafio = cadastrar(svc)
    usuario = repo.usuario_por_cpf(CPF)
    assert usuario.status == "pendente"
    assert usuario.email == EMAIL and usuario.cpf == CPF
    assert usuario.senha_hash.startswith("scrypt$v1$") and SENHA not in usuario.senha_hash
    assert desafio.expira_em == relogio.agora + timedelta(minutes=10)
    assert desafio.reenvio_disponivel_em == relogio.agora + timedelta(seconds=60)
    assert notif.codigos[-1]["email"] == EMAIL and notif.codigos[-1]["finalidade"] == "confirmar_email"
    guardado = repo.obter_desafio(desafio.desafio_id)
    assert notif.ultimo_codigo(desafio.desafio_id) not in guardado.codigo_hmac


def test_cadastro_cpf_invalido(svc):
    with pytest.raises(DadosInvalidos) as exc:
        cadastrar(svc, cpf="111.111.111-11")
    assert exc.value.extensoes["erros"][0]["campo"] == "cpf"


def test_cadastro_senha_fraca_lista_todos_os_problemas(svc):
    with pytest.raises(DadosInvalidos) as exc:
        cadastrar(svc, senha="mariaficticia")
    erros = exc.value.extensoes["erros"]
    assert {e["campo"] for e in erros} == {"senha"}
    assert len(erros) >= 3  # maiúscula, dígito, símbolo, dado pessoal


@pytest.mark.parametrize("variacao", [{}, {"email": "outro.email@exemplo.gov.br"}, {"cpf": CPF2}])
def test_cadastro_duplicado_responde_igual_e_avisa_o_titular(svc, notif, repo, variacao):
    conta_ativa(svc, notif)
    enviados_antes = len(notif.codigos)
    desafio = cadastrar(svc, **variacao)
    assert desafio.desafio_id  # mesma forma da resposta de sucesso
    assert len(notif.codigos) == enviados_antes  # nenhum código para o duplicado
    assert notif.avisos == [EMAIL]  # o aviso vai para o e-mail da conta existente
    assert repo.obter_desafio(desafio.desafio_id) is None
    with pytest.raises(NaoAutenticado):
        svc.confirmar_email(desafio.desafio_id, "000000")


def test_cadastro_repetido_de_conta_pendente_com_mesmo_email_reenvia_codigo(svc, notif, repo):
    primeiro = cadastrar(svc)
    segundo = cadastrar(svc)
    assert primeiro.desafio_id != segundo.desafio_id
    assert notif.avisos == []
    svc.confirmar_email(segundo.desafio_id, notif.ultimo_codigo(segundo.desafio_id))
    assert repo.usuario_por_cpf(CPF).status == "ativo"


def test_cadastro_corrida_de_unicidade_vira_duplicado(svc, repo, notif, monkeypatch):
    conta_ativa(svc, notif)
    # Simula a outra requisição ganhando a corrida: as buscas não acham, o INSERT recusa.
    monkeypatch.setattr(repo, "usuario_por_cpf", lambda cpf: None)
    monkeypatch.setattr(repo, "usuario_por_email", lambda email: None)
    desafio = cadastrar(svc, email="outro@exemplo.gov.br")
    assert repo.obter_desafio(desafio.desafio_id) is None


# ------------------------------------------------------------------ código
def test_confirmar_email_ativa_conta(svc, repo, notif):
    conta_ativa(svc, notif)
    assert repo.usuario_por_cpf(CPF).status == "ativo"


def test_codigo_e_de_uso_unico(svc, notif):
    desafio = cadastrar(svc)
    codigo = notif.ultimo_codigo(desafio.desafio_id)
    svc.confirmar_email(desafio.desafio_id, codigo)
    with pytest.raises(NaoAutenticado):
        svc.confirmar_email(desafio.desafio_id, codigo)


def test_codigo_expira_em_10_minutos(svc, notif, relogio):
    desafio = cadastrar(svc)
    codigo = notif.ultimo_codigo(desafio.desafio_id)
    relogio.avancar(minutes=10)
    with pytest.raises(NaoAutenticado) as exc:
        svc.confirmar_email(desafio.desafio_id, codigo)
    assert exc.value.detalhe == MSG_CODIGO_INVALIDO


def test_codigo_vale_ate_o_ultimo_segundo(svc, notif, relogio):
    desafio = cadastrar(svc)
    relogio.avancar(minutes=9, seconds=59)
    svc.confirmar_email(desafio.desafio_id, notif.ultimo_codigo(desafio.desafio_id))


def test_codigo_cinco_tentativas_e_depois_nem_o_certo_vale(svc, notif):
    desafio = cadastrar(svc)
    certo = notif.ultimo_codigo(desafio.desafio_id)
    errado = f"{(int(certo) + 1) % 10**6:06d}"
    for _ in range(5):
        with pytest.raises(NaoAutenticado):
            svc.confirmar_email(desafio.desafio_id, errado)
    with pytest.raises(NaoAutenticado):
        svc.confirmar_email(desafio.desafio_id, certo)


def test_codigo_de_outra_finalidade_nao_serve(svc, notif, repo):
    desafio = cadastrar(svc)
    guardado = repo.obter_desafio(desafio.desafio_id)
    guardado.finalidade = "2fa"
    repo.salvar_desafio(guardado)
    with pytest.raises(NaoAutenticado):
        svc.confirmar_email(desafio.desafio_id, notif.ultimo_codigo(desafio.desafio_id))


def test_codigo_de_usuario_removido(svc, notif, repo):
    desafio = cadastrar(svc)
    repo._usuarios.clear()
    with pytest.raises(NaoAutenticado):
        svc.confirmar_email(desafio.desafio_id, notif.ultimo_codigo(desafio.desafio_id))


def test_consumo_concorrente_do_codigo(svc, notif, repo, monkeypatch):
    desafio = cadastrar(svc)
    monkeypatch.setattr(repo, "consumir_desafio", lambda *a: False)  # outra requisição usou antes
    with pytest.raises(NaoAutenticado):
        svc.confirmar_email(desafio.desafio_id, notif.ultimo_codigo(desafio.desafio_id))


def test_reenvio_antes_de_60s_da_429_com_retry_after(svc, relogio):
    desafio = cadastrar(svc)
    relogio.avancar(seconds=20)
    with pytest.raises(MuitasRequisicoes) as exc:
        svc.reenviar_codigo(desafio.desafio_id)
    assert exc.value.cabecalhos["Retry-After"] == "40"


def test_reenvio_troca_o_codigo_e_invalida_o_anterior(svc, notif, relogio):
    desafio = cadastrar(svc)
    antigo = notif.ultimo_codigo(desafio.desafio_id)
    relogio.avancar(seconds=60)
    novo_desafio = svc.reenviar_codigo(desafio.desafio_id)
    assert novo_desafio.desafio_id == desafio.desafio_id
    novo = notif.ultimo_codigo(desafio.desafio_id)
    if novo != antigo:  # 1 em 1 milhão de coincidir
        with pytest.raises(NaoAutenticado):
            svc.confirmar_email(desafio.desafio_id, antigo)
    svc.confirmar_email(desafio.desafio_id, novo)


def test_reenvio_de_desafio_inexistente_responde_igual_sem_enviar(svc, notif, relogio):
    falso = "00000000-0000-4000-8000-000000000000"
    resposta = svc.reenviar_codigo(falso)
    assert resposta.desafio_id == falso
    assert resposta.expira_em == relogio.agora + timedelta(minutes=10)
    assert notif.codigos == []
    with pytest.raises(MuitasRequisicoes):  # limite de 60 s vale mesmo sem desafio
        svc.reenviar_codigo(falso)


def test_reenvio_de_desafio_usado_nao_envia(svc, notif, relogio):
    desafio = conta_ativa(svc, notif)
    enviados = len(notif.codigos)
    relogio.avancar(seconds=61)
    svc.reenviar_codigo(desafio.desafio_id)
    assert len(notif.codigos) == enviados


def test_reenvio_limitado_a_5_por_desafio(svc, notif, relogio):
    desafio = cadastrar(svc)
    for _ in range(7):
        relogio.avancar(seconds=61)
        svc.reenviar_codigo(desafio.desafio_id)
    assert len(notif.codigos) == 1 + 5


# ------------------------------------------------------------------ login
def test_login_por_cpf_com_e_sem_mascara_e_por_email(svc, notif):
    conta_ativa(svc, notif)
    for identificador in (CPF, CPF_FMT, EMAIL, EMAIL.upper(), f"  {EMAIL} "):
        tokens = svc.login(identificador, SENHA)
        assert tokens.expires_in == 900 and tokens.refresh_expires_in == 604800


def test_login_erro_generico_igual_para_inexistente_e_senha_errada(svc, notif):
    conta_ativa(svc, notif)
    mensagens = set()
    for identificador, senha in [
        (CPF, "Senha-Errada#2026"),
        (CPF2, SENHA),  # CPF válido sem conta
        ("ninguem@exemplo.gov.br", SENHA),
        ("12345", SENHA),  # nem CPF nem e-mail
    ]:
        with pytest.raises(NaoAutenticado) as exc:
            svc.login(identificador, senha)
        mensagens.add((exc.value.status, exc.value.tipo, exc.value.detalhe))
    assert mensagens == {(401, "nao-autenticado", MSG_LOGIN_INVALIDO)}


def test_usuario_inexistente_tambem_roda_scrypt(svc, monkeypatch):
    chamadas = []
    original = aut.verificar_senha
    monkeypatch.setattr(aut, "verificar_senha", lambda s, h: chamadas.append(h) or original(s, h))
    with pytest.raises(NaoAutenticado):
        svc.login(CPF2, SENHA)
    assert chamadas and chamadas[0].startswith("scrypt$v1$")


def test_login_de_conta_pendente_so_avisa_quem_acertou_a_senha(svc):
    cadastrar(svc)
    with pytest.raises(NaoAutenticado) as exc:
        svc.login(CPF, "Senha-Errada#2026")
    assert exc.value.detalhe == MSG_LOGIN_INVALIDO
    with pytest.raises(NaoAutenticado) as exc:
        svc.login(CPF, SENHA)
    assert exc.value.detalhe == MSG_CONFIRMAR_EMAIL


@pytest.mark.parametrize("status", ["bloqueado", "desativado"])
def test_login_de_conta_inativa_e_generico(svc, notif, repo, status):
    conta_ativa(svc, notif)
    usuario = repo.usuario_por_cpf(CPF)
    usuario.status = status
    repo.salvar_usuario(usuario)
    with pytest.raises(NaoAutenticado) as exc:
        svc.login(CPF, SENHA)
    assert exc.value.detalhe == MSG_LOGIN_INVALIDO


def test_bloqueio_progressivo(svc, notif, repo, relogio):
    conta_ativa(svc, notif)
    for _ in range(5):
        with pytest.raises(NaoAutenticado):
            svc.login(CPF, "Senha-Errada#2026")
    usuario = repo.usuario_por_cpf(CPF)
    assert usuario.bloqueado_ate == relogio.agora + timedelta(minutes=1)
    with pytest.raises(NaoAutenticado) as exc:  # bloqueado: nem a senha certa entra
        svc.login(CPF, SENHA)
    assert exc.value.detalhe == MSG_LOGIN_INVALIDO
    relogio.avancar(minutes=1)
    with pytest.raises(NaoAutenticado):
        svc.login(CPF, "Senha-Errada#2026")
    assert repo.usuario_por_cpf(CPF).bloqueado_ate == relogio.agora + timedelta(minutes=2)
    relogio.avancar(minutes=2)
    svc.login(CPF, SENHA)
    usuario = repo.usuario_por_cpf(CPF)
    assert usuario.falhas_login == 0 and usuario.bloqueado_ate is None


def test_bloqueio_tem_teto_de_60_minutos(svc, notif, repo, relogio):
    conta_ativa(svc, notif)
    for _ in range(15):
        relogio.avancar(hours=2)
        with pytest.raises(NaoAutenticado):
            svc.login(CPF, "Senha-Errada#2026")
    assert repo.usuario_por_cpf(CPF).bloqueado_ate == relogio.agora + timedelta(minutes=60)


def test_login_refaz_hash_com_parametros_antigos(svc, notif, repo):
    conta_ativa(svc, notif)
    usuario = repo.usuario_por_cpf(CPF)
    usuario.senha_hash = gerar_hash(SENHA, ParametrosScrypt(n=2**12))
    repo.salvar_usuario(usuario)
    svc.login(CPF, SENHA)
    assert not precisa_rehash(repo.usuario_por_cpf(CPF).senha_hash)


# ------------------------------------------------------------------ sessão, refresh, logout
def test_access_token_carrega_sid_e_papeis(svc, notif):
    conta_ativa(svc, notif)
    tokens = svc.login(CPF, SENHA)
    claims = svc.autenticar(tokens.access_token)
    assert claims.papeis == ("solicitante",)


def test_access_expira_em_15_min(svc, notif, relogio):
    conta_ativa(svc, notif)
    tokens = svc.login(CPF, SENHA)
    relogio.avancar(minutes=15)
    with pytest.raises(NaoAutenticado):
        svc.autenticar(tokens.access_token)


def test_rotacao_do_refresh(svc, notif):
    conta_ativa(svc, notif)
    t1 = svc.login(CPF, SENHA)
    t2 = svc.renovar(t1.refresh_token)
    assert t2.refresh_token != t1.refresh_token
    sid1 = svc.autenticar(t1.access_token).sid
    assert svc.autenticar(t2.access_token).sid == sid1  # mesma sessão
    t3 = svc.renovar(t2.refresh_token)
    assert svc.autenticar(t3.access_token).sid == sid1


def test_reuso_de_refresh_revoga_a_familia_inteira(svc, notif, repo, registros_log):
    conta_ativa(svc, notif)
    t1 = svc.login(CPF, SENHA)
    t2 = svc.renovar(t1.refresh_token)
    with pytest.raises(NaoAutenticado):
        svc.renovar(t1.refresh_token)  # reuso (roubo)
    with pytest.raises(NaoAutenticado):
        svc.renovar(t2.refresh_token)  # o legítimo também caiu
    with pytest.raises(NaoAutenticado):
        svc.autenticar(t2.access_token)  # e o access da sessão
    assert "refresh_reutilizado_sessao_revogada" in registros_log.mensagens()


def test_reuso_nao_afeta_outras_sessoes(svc, notif):
    conta_ativa(svc, notif)
    a = svc.login(CPF, SENHA)
    b = svc.login(CPF, SENHA)
    svc.renovar(a.refresh_token)
    with pytest.raises(NaoAutenticado):
        svc.renovar(a.refresh_token)
    svc.renovar(b.refresh_token)


def test_corrida_no_consumo_do_refresh_e_tratada_como_reuso(svc, notif, repo, monkeypatch):
    conta_ativa(svc, notif)
    t1 = svc.login(CPF, SENHA)
    monkeypatch.setattr(repo, "consumir_refresh", lambda *a: False)
    with pytest.raises(NaoAutenticado):
        svc.renovar(t1.refresh_token)
    monkeypatch.undo()
    with pytest.raises(NaoAutenticado):
        svc.autenticar(t1.access_token)


def test_refresh_expira_em_7_dias(svc, notif, relogio):
    conta_ativa(svc, notif)
    t1 = svc.login(CPF, SENHA)
    relogio.avancar(days=7)
    with pytest.raises(NaoAutenticado):
        svc.renovar(t1.refresh_token)


def test_refresh_desconhecido(svc):
    with pytest.raises(NaoAutenticado):
        svc.renovar("x" * 43)


def test_refresh_de_conta_desativada_revoga(svc, notif, repo):
    conta_ativa(svc, notif)
    t1 = svc.login(CPF, SENHA)
    usuario = repo.usuario_por_cpf(CPF)
    usuario.status = "desativado"
    repo.salvar_usuario(usuario)
    with pytest.raises(NaoAutenticado):
        svc.renovar(t1.refresh_token)
    with pytest.raises(NaoAutenticado):
        svc.autenticar(t1.access_token)


def test_logout_revoga_o_sid_e_so_ele(svc, notif):
    conta_ativa(svc, notif)
    a = svc.login(CPF, SENHA)
    b = svc.login(CPF, SENHA)
    svc.logout(svc.autenticar(a.access_token).sid)
    with pytest.raises(NaoAutenticado):
        svc.autenticar(a.access_token)
    with pytest.raises(NaoAutenticado):
        svc.renovar(a.refresh_token)
    svc.autenticar(b.access_token)
    svc.renovar(b.refresh_token)


def test_sid_de_outro_usuario_e_recusado(svc, notif, repo):
    conta_ativa(svc, notif)
    tokens = svc.login(CPF, SENHA)
    claims = svc.autenticar(tokens.access_token)
    forjado = svc.emissor.emitir_acesso("outro-usuario", ["admin"], claims.sid, svc._relogio())
    with pytest.raises(NaoAutenticado):
        svc.autenticar(forjado)


# ------------------------------------------------------------------ eu e aceites
def test_eu(svc, notif, repo):
    conta_ativa(svc, notif)
    usuario = repo.usuario_por_cpf(CPF)
    perfil = svc.eu(usuario.id)
    assert perfil.nome_exibicao == "Maria"
    assert perfil.email_mascarado == "m***@exemplo.gov.br"
    assert perfil.permissoes == ["conta:propria", "chat:usar", "solicitacao:propria"]
    assert perfil.aceites_pendentes == []


def test_eu_de_usuario_inexistente(svc):
    with pytest.raises(NaoAutenticado):
        svc.eu("nao-existe")


def test_aceite_de_versao_antiga_fica_pendente(svc, notif, repo):
    conta_ativa(svc, notif, termo_uso_versao="0.9")
    usuario = repo.usuario_por_cpf(CPF)
    assert svc.eu(usuario.id).aceites_pendentes == [{"tipo": "termo_uso", "versao_vigente": "1.0"}]
    with pytest.raises(AceitePendente) as exc:
        svc.exigir_aceites_em_dia(usuario.id)
    assert exc.value.status == 403 and exc.value.tipo == "aceite-pendente"


def test_aceites_em_dia_passa(svc, notif, repo):
    conta_ativa(svc, notif)
    svc.exigir_aceites_em_dia(repo.usuario_por_cpf(CPF).id)
    with pytest.raises(NaoAutenticado):
        svc.exigir_aceites_em_dia("nao-existe")


def test_permissoes_somam_papeis_sem_repetir():
    repo = RepositorioMemoria()
    perms = repo.permissoes_dos_papeis(["revisor", "gestor"])
    assert len(perms) == len(set(perms))
    assert {"minuta:aprovar", "cpf:ver_completo", "relatorio:aprovar"} <= set(perms)
    assert repo.permissoes_dos_papeis([]) == []


# ------------------------------------------------------------------ logs sem PII
def test_fluxo_completo_nao_registra_pii_nem_segredos(svc, notif, repo, relogio, registros_log):
    desafio = cadastrar(svc)
    codigo = notif.ultimo_codigo(desafio.desafio_id)
    with pytest.raises(NaoAutenticado):
        svc.confirmar_email(desafio.desafio_id, f"{(int(codigo) + 1) % 10**6:06d}")
    svc.confirmar_email(desafio.desafio_id, codigo)
    with pytest.raises(NaoAutenticado):
        svc.login(EMAIL, "Senha-Errada#2026")
    tokens = svc.login(CPF_FMT, SENHA)
    svc.renovar(tokens.refresh_token)
    cadastrar(svc)  # duplicado
    svc.logout(svc.autenticar(tokens.access_token).sid)
    bruto = registros_log.texto_bruto()
    assert registros_log.registros  # houve log
    for proibido in (CPF, CPF_FMT, EMAIL, SENHA, codigo, tokens.access_token, tokens.refresh_token, "Maria"):
        assert proibido not in bruto, proibido


def test_notificador_console_nao_registra_codigo_nem_email(registros_log):
    NotificadorConsole().enviar_codigo(EMAIL, "123456", "confirmar_email", "d-1")
    NotificadorConsole().avisar_cadastro_existente(EMAIL)
    bruto = registros_log.texto_bruto()
    assert "codigo_enviado" in bruto and "d-1" in bruto
    assert "123456" not in bruto and EMAIL not in bruto


def test_notificador_memoria_sem_codigo_para_desafio():
    with pytest.raises(KeyError):
        NotificadorMemoria().ultimo_codigo("x")


def test_hash_ficticio_e_gerado_na_criacao_do_servico(monkeypatch, repo, notif, relogio):
    from seplag_ia.core.seguranca import senhas as mod_senhas

    monkeypatch.setattr(mod_senhas, "_hash_ficticio", None)
    ServicoAutenticacao(repo, notif, EmissorTokens(CHAVE_JWT_TESTE), CHAVE_CODIGOS_TESTE, relogio)
    assert mod_senhas._hash_ficticio is not None
