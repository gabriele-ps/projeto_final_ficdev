"""Issue #26: serviço de autenticação com repositório e notificador em memória.

Relógio injetado (sem sleep), sem rede, sem banco. Dados fictícios.
"""

import contextlib
import threading
from datetime import UTC, datetime, timedelta

import pytest
from apoio_auth import (
    CHAVE_CODIGOS_TESTE,
    CHAVE_JWT_TESTE,
    SENHA_FORTE,
    alterar_desafio,
    alterar_usuario,
    formatar_cpf,
    gerar_cpf,
)

from seplag_ia.core.erros import MuitasRequisicoes, NaoAutenticado
from seplag_ia.core.seguranca.senhas import (
    ParametrosScrypt,
    gerar_hash,
    hash_ficticio,
    precisa_rehash,
)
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
    alterar_desafio(repo, desafio.desafio_id, finalidade="2fa")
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
    alterar_usuario(repo, repo.usuario_por_cpf(CPF).id, status=status)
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
    alterar_usuario(
        repo, repo.usuario_por_cpf(CPF).id, senha_hash=gerar_hash(SENHA, ParametrosScrypt(n=2**12))
    )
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
    alterar_usuario(repo, repo.usuario_por_cpf(CPF).id, status="desativado")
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


def test_cadastro_com_versao_dos_termos_diferente_da_vigente(svc):
    with pytest.raises(DadosInvalidos) as exc:
        cadastrar(svc, termo_uso_versao="0.9")
    assert exc.value.extensoes["erros"] == [
        {"campo": "aceite_termos.termo_uso_versao", "mensagem": aut.MSG_VERSAO_TERMO}
    ]


def test_aceite_de_versao_antiga_fica_pendente(svc, notif, repo, monkeypatch):
    conta_ativa(svc, notif)
    monkeypatch.setitem(aut.VERSOES_VIGENTES, "termo_uso", "1.1")  # versão nova publicada
    usuario = repo.usuario_por_cpf(CPF)
    assert svc.eu(usuario.id).aceites_pendentes == [{"tipo": "termo_uso", "versao_vigente": "1.1"}]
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


# ------------------------------------------------------------------ atomicidade (corridas)
def _em_paralelo(n, alvo):
    """Roda ``alvo(i)`` em ``n`` threads que largam juntas (Barrier)."""
    barreira = threading.Barrier(n)

    def rodar(i):
        barreira.wait()
        alvo(i)

    threads = [threading.Thread(target=rodar, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()


def test_corrida_20_palpites_paralelos_so_5_comparacoes(svc, notif, repo, monkeypatch):
    desafio = cadastrar(svc)
    certo = notif.ultimo_codigo(desafio.desafio_id)
    comparacoes = []
    original = aut.codigo_confere

    def contar(*args):
        comparacoes.append(1)
        return original(*args)

    monkeypatch.setattr(aut, "codigo_confere", contar)

    def palpite(i):
        with contextlib.suppress(NaoAutenticado):
            svc.confirmar_email(desafio.desafio_id, f"{(int(certo) + i + 1) % 10**6:06d}")

    _em_paralelo(20, palpite)
    assert len(comparacoes) == 5
    assert repo.obter_desafio(desafio.desafio_id).tentativas == 5
    with pytest.raises(NaoAutenticado):
        svc.confirmar_email(desafio.desafio_id, certo)


def test_corrida_desafio_consumido_nunca_reabre(svc, notif, repo, relogio):
    desafio = conta_ativa(svc, notif)  # consumido
    enviados = len(notif.codigos)
    relogio.avancar(seconds=61)

    def reenviar(i):
        with contextlib.suppress(MuitasRequisicoes):
            svc.reenviar_codigo(desafio.desafio_id)

    _em_paralelo(10, reenviar)
    guardado = repo.obter_desafio(desafio.desafio_id)
    assert guardado.usado_em is not None and guardado.reenvios == 0
    assert len(notif.codigos) == enviados
    assert not repo.rotacionar_codigo(
        desafio.desafio_id, "x", relogio.agora + timedelta(minutes=10), relogio.agora, aut.INTERVALO_REENVIO
    )


def test_corrida_confirmacao_e_reenvio_nunca_deixam_desafio_reaberto(svc, notif, repo, relogio):
    desafio = cadastrar(svc)
    relogio.avancar(seconds=61)
    codigo = notif.ultimo_codigo(desafio.desafio_id)

    def acao(i):
        if i == 0:
            with contextlib.suppress(NaoAutenticado):
                svc.confirmar_email(desafio.desafio_id, codigo)
        else:
            with contextlib.suppress(MuitasRequisicoes):
                svc.reenviar_codigo(desafio.desafio_id)

    _em_paralelo(4, acao)
    guardado = repo.obter_desafio(desafio.desafio_id)
    # Ou a confirmação ganhou (consumido e sem reenvio depois), ou o reenvio ganhou
    # (código trocado, ainda aberto e conta pendente). Nunca "consumido e reaberto".
    if guardado.usado_em is not None:
        assert repo.usuario_por_cpf(CPF).status == "ativo"
    else:
        assert guardado.reenvios == 1 and repo.usuario_por_cpf(CPF).status == "pendente"


def test_reenvio_nao_reabre_desafio_consumido(svc, notif, repo, relogio):
    desafio = conta_ativa(svc, notif)
    relogio.avancar(seconds=61)
    enviados = len(notif.codigos)
    svc.reenviar_codigo(desafio.desafio_id)
    assert repo.obter_desafio(desafio.desafio_id).usado_em is not None
    assert len(notif.codigos) == enviados


def test_corrida_10_falhas_paralelas_contam_todas_e_bloqueiam(svc, notif, repo, relogio):
    conta_ativa(svc, notif)

    def errado(i):
        with contextlib.suppress(NaoAutenticado):
            svc.login(CPF, "Senha-Errada#2026")

    _em_paralelo(10, errado)
    usuario = repo.usuario_por_cpf(CPF)
    assert usuario.falhas_login == 10
    assert usuario.bloqueado_ate == relogio.agora + timedelta(minutes=32)


def test_corrida_refresh_simultaneo_revoga_a_sessao(svc, notif):
    """Dois refreshes com o mesmo token ao mesmo tempo = reuso (a web deve serializar)."""
    conta_ativa(svc, notif)
    tokens = svc.login(CPF, SENHA)
    resultados = []

    def renovar(i):
        try:
            resultados.append(svc.renovar(tokens.refresh_token))
        except NaoAutenticado:
            resultados.append(None)

    _em_paralelo(2, renovar)
    assert resultados.count(None) >= 1
    for novo in [r for r in resultados if r is not None]:
        with pytest.raises(NaoAutenticado):
            svc.renovar(novo.refresh_token)


# ------------------------------------------------------------------ convidado, recadastro, janelas
def test_convidado_sem_senha_recebe_o_mesmo_401_e_roda_scrypt(svc, repo, relogio, monkeypatch):
    repo.inserir_usuario(
        aut.Usuario(
            id="00000000-0000-4000-8000-0000000000c1",
            nome="Servidor Convidado",
            cpf=None,
            email="convidado@exemplo.gov.br",
            senha_hash=None,
            criado_em=relogio.agora,
            status="ativo",
            papeis=["atendente"],
        )
    )
    verificados = []
    original = aut.verificar_senha
    monkeypatch.setattr(aut, "verificar_senha", lambda s, h: verificados.append(h) or original(s, h))
    with pytest.raises(NaoAutenticado) as exc:
        svc.login("convidado@exemplo.gov.br", SENHA)
    assert exc.value.detalhe == MSG_LOGIN_INVALIDO
    assert verificados == [hash_ficticio()]
    assert repo.usuario_por_email("convidado@exemplo.gov.br").falhas_login == 1


SENHA_ATACANTE = "Outra#Senha-Atac4nte"


@pytest.mark.parametrize("cpf_atacante", [CPF2, CPF], ids=["cpf_diferente", "mesmo_cpf"])
def test_regressao_cadastro_com_email_de_conta_pendente_nunca_troca_a_senha(svc, notif, repo, cpf_atacante):
    """R1: o atacante refaz o cadastro com o e-mail da vítima (conta pendente) e a própria senha."""
    cadastrar(svc)
    hash_original = repo.usuario_por_email(EMAIL).senha_hash
    do_atacante = cadastrar(svc, nome="Atacante Ficticio", cpf=cpf_atacante, senha=SENHA_ATACANTE)
    assert repo.usuario_por_email(EMAIL).senha_hash == hash_original
    assert notif.codigos[-1]["email"] == EMAIL  # o código só vai para o e-mail da conta
    # A vítima confirma pelo código mais recente (o pedido feito pelo atacante).
    svc.confirmar_email(do_atacante.desafio_id, notif.ultimo_codigo(do_atacante.desafio_id))
    usuario = repo.usuario_por_email(EMAIL)
    assert usuario.senha_hash == hash_original and usuario.nome == NOME and usuario.cpf == CPF
    with pytest.raises(NaoAutenticado) as exc:
        svc.login(EMAIL, SENHA_ATACANTE)
    assert exc.value.detalhe == MSG_LOGIN_INVALIDO
    svc.login(EMAIL, SENHA)
    assert not hasattr(repo.obter_desafio(do_atacante.desafio_id), "senha_hash_pendente")


def test_recadastro_pendente_qualquer_codigo_confirma_e_a_senha_e_a_original(svc, notif):
    primeiro = cadastrar(svc)
    cadastrar(svc, senha=SENHA_ATACANTE)
    svc.confirmar_email(primeiro.desafio_id, notif.ultimo_codigo(primeiro.desafio_id))
    svc.login(CPF, SENHA)
    with pytest.raises(NaoAutenticado):
        svc.login(CPF, SENHA_ATACANTE)


def test_janela_de_reenvio_igual_para_desafio_real_e_falso(svc, notif, relogio):
    conta_ativa(svc, notif)
    falso = cadastrar(svc, email="outra@exemplo.gov.br")  # duplicado: desafio falso
    real = cadastrar(svc, cpf=CPF2, email="joao.ficticio@exemplo.gov.br")
    relogio.avancar(seconds=20)
    esperas = []
    for desafio in (falso, real):
        with pytest.raises(MuitasRequisicoes) as exc:
            svc.reenviar_codigo(desafio.desafio_id)
        esperas.append(exc.value.cabecalhos["Retry-After"])
    assert esperas == ["40", "40"]
    relogio.avancar(seconds=40)
    assert svc.reenviar_codigo(falso.desafio_id).desafio_id == falso.desafio_id
    assert svc.reenviar_codigo(real.desafio_id).desafio_id == real.desafio_id


def test_chaves_de_janela_nao_levam_id_nem_pii():
    assert aut.chave_reenvio("abc").startswith("reenvio:") and "abc" not in aut.chave_reenvio("abc")
    assert EMAIL not in aut.chave_login(EMAIL) and aut.chave_login(EMAIL) == aut.chave_login(
        f" {EMAIL.upper()} "
    )


def test_janelas_expiradas_sao_removidas_e_ha_teto(relogio, monkeypatch):
    repo = RepositorioMemoria()
    for i in range(50):
        assert repo.reservar_janela(f"k{i}", relogio.agora, timedelta(seconds=60)) is None
    assert repo.reservar_janela("k0", relogio.agora, timedelta(seconds=60)) == relogio.agora + timedelta(
        seconds=60
    )
    relogio.avancar(seconds=61)
    repo.reservar_janela("nova", relogio.agora, timedelta(seconds=60))
    assert set(repo._janelas) == {"nova"}
    monkeypatch.setattr(aut, "MAX_JANELAS_MEMORIA", 10)
    for i in range(30):
        repo.reservar_janela(f"t{i}", relogio.agora, timedelta(seconds=60))
    assert len(repo._janelas) <= 10


def test_contador_de_janela(relogio):
    repo = RepositorioMemoria()
    assert [repo.incrementar_contador("c", relogio.agora, timedelta(minutes=1)) for _ in range(3)] == [
        1,
        2,
        3,
    ]
    relogio.avancar(minutes=1)
    assert repo.incrementar_contador("c", relogio.agora, timedelta(minutes=1)) == 1


def test_login_inexistente_grava_contador_sem_pii(svc, repo):
    for _ in range(2):
        with pytest.raises(NaoAutenticado):
            svc.login("ninguem@exemplo.gov.br", SENHA)
    chave = aut.chave_login("ninguem@exemplo.gov.br")
    assert repo._janelas[chave].contagem == 2
    assert all("ninguem" not in c for c in repo._janelas)


# ------------------------------------------------------------------ sessões e status
def test_revogar_todas_as_sessoes_do_usuario(svc, notif, repo):
    conta_ativa(svc, notif)
    a, b = svc.login(CPF, SENHA), svc.login(CPF, SENHA)
    assert svc.revogar_todas_as_sessoes(repo.usuario_por_cpf(CPF).id) == 2
    for tokens in (a, b):
        with pytest.raises(NaoAutenticado):
            svc.autenticar(tokens.access_token)
        with pytest.raises(NaoAutenticado):
            svc.renovar(tokens.refresh_token)


@pytest.mark.parametrize("status", ["bloqueado", "desativado", "pendente"])
def test_autenticar_recusa_usuario_nao_ativo_com_sessao_valida(svc, notif, repo, status):
    conta_ativa(svc, notif)
    tokens = svc.login(CPF, SENHA)
    alterar_usuario(repo, repo.usuario_por_cpf(CPF).id, status=status)
    with pytest.raises(NaoAutenticado):
        svc.autenticar(tokens.access_token)


def test_refresh_de_usuario_desativado_revoga_todas_as_sessoes(svc, notif, repo):
    conta_ativa(svc, notif)
    a, b = svc.login(CPF, SENHA), svc.login(CPF, SENHA)
    usuario_id = repo.usuario_por_cpf(CPF).id
    alterar_usuario(repo, usuario_id, status="desativado")
    with pytest.raises(NaoAutenticado):
        svc.renovar(a.refresh_token)
    assert repo.obter_sessao(svc.emissor.validar_acesso(b.access_token, svc._relogio()).sid).revogado_em


def test_login_ok_grava_ultimo_login_e_datas_vem_do_relogio(svc, notif, repo, relogio):
    desafio = conta_ativa(svc, notif)
    relogio.avancar(minutes=3)
    tokens = svc.login(CPF, SENHA)
    usuario = repo.usuario_por_cpf(CPF)
    assert usuario.ultimo_login_em == relogio.agora
    assert usuario.criado_em == relogio.agora - timedelta(minutes=3)
    assert repo.obter_desafio(desafio.desafio_id).criado_em == usuario.criado_em
    sid = svc.autenticar(tokens.access_token).sid
    assert repo.obter_sessao(sid).criado_em == relogio.agora
    assert repo.obter_refresh(aut.hash_refresh(tokens.refresh_token)).criado_em == relogio.agora


def test_ativar_usuario_so_se_pendente(svc, notif, repo):
    conta_ativa(svc, notif)
    usuario_id = repo.usuario_por_cpf(CPF).id
    assert not repo.ativar_usuario(usuario_id)
    alterar_usuario(repo, usuario_id, status="desativado")
    assert not repo.ativar_usuario(usuario_id)
    assert repo.usuario_por_cpf(CPF).status == "desativado"
    assert not repo.ativar_usuario("nao-existe")


def test_duracao_bloqueio():
    assert [aut.duracao_bloqueio(f) for f in (1, 4)] == [None, None]
    assert aut.duracao_bloqueio(5) == timedelta(minutes=1)
    assert aut.duracao_bloqueio(30) == timedelta(minutes=60)


def test_corrida_acerto_nao_desfaz_bloqueio_gravado_pelas_falhas(svc, notif, repo, monkeypatch):
    """R2: 11 erradas + 1 certa em rajada; o acerto lê o usuário antes do bloqueio e não o apaga."""
    conta_ativa(svc, notif)
    n = 12
    leitura = threading.Barrier(n)
    falhas_gravadas = threading.Barrier(n)
    original_busca = repo.usuario_por_cpf
    original_falha = repo.registrar_falha_login
    original_ok = repo.registrar_login_ok

    def busca(cpf):
        usuario = original_busca(cpf)
        leitura.wait()  # todos leem o usuário ainda sem bloqueio
        return usuario

    def falha(*args):
        resultado = original_falha(*args)
        falhas_gravadas.wait()
        return resultado

    def ok(*args):
        falhas_gravadas.wait()  # o acerto só grava depois de todas as falhas
        return original_ok(*args)

    monkeypatch.setattr(repo, "usuario_por_cpf", busca)
    monkeypatch.setattr(repo, "registrar_falha_login", falha)
    monkeypatch.setattr(repo, "registrar_login_ok", ok)
    resultados = []

    def tentar(i):
        senha = SENHA if i == 0 else "Senha-Errada#2026"
        try:
            svc.login(CPF, senha)
            resultados.append("ok")
        except NaoAutenticado as exc:
            resultados.append(exc.detalhe)

    threads = [threading.Thread(target=tentar, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    monkeypatch.undo()
    assert "ok" not in resultados
    assert set(resultados) == {MSG_LOGIN_INVALIDO}
    usuario = repo.usuario_por_cpf(CPF)
    assert usuario.falhas_login == 11 and usuario.bloqueado_ate is not None
    assert repo._sessoes == {}  # nenhuma sessão criada


def test_registrar_login_ok_respeita_bloqueio_vigente(svc, notif, repo, relogio):
    conta_ativa(svc, notif)
    usuario_id = repo.usuario_por_cpf(CPF).id
    alterar_usuario(repo, usuario_id, bloqueado_ate=relogio.agora + timedelta(minutes=1), falhas_login=5)
    assert repo.registrar_login_ok(usuario_id, relogio.agora, None) is False
    assert repo.usuario_por_cpf(CPF).falhas_login == 5
    relogio.avancar(minutes=1)  # bloqueado_ate <= agora
    assert repo.registrar_login_ok(usuario_id, relogio.agora, None) is True
    assert repo.usuario_por_cpf(CPF).bloqueado_ate is None
