"""Issue #27: dependência ``exige(...)`` e a matriz do §5 (7 papéis × permissões) pela API.

App de teste com uma rota protegida por permissão; serviço de autenticação em memória.
"""

from typing import Annotated

import pytest
from apoio_auth import entrar_como, servico_teste
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient

from seplag_ia.api.auth import UsuarioAutenticado
from seplag_ia.api.erros import registrar_tratadores
from seplag_ia.api.permissoes import MSG_SEM_PERMISSAO, exige, exigencia_de
from seplag_ia.dominio.permissoes import (
    PERMISSOES_FORA_DE_PAPEL,
    PERMISSOES_POR_PAPEL,
    Papel,
    Permissao,
)

PERMISSOES_DE_PAPEL = [p for p in Permissao if p not in PERMISSOES_FORA_DE_PAPEL]


def montar_app(svc) -> FastAPI:
    app = FastAPI()
    app.state.autenticacao = svc
    registrar_tratadores(app)
    router = APIRouter()

    def _rota(permissao: Permissao) -> None:
        @router.get(f"/p/{permissao.replace(':', '-')}")
        def _protegida(usuario: Annotated[UsuarioAutenticado, exige(permissao)]) -> dict[str, str]:
            return {"usuario": usuario.id}

    for permissao in PERMISSOES_DE_PAPEL:
        _rota(permissao)

    @router.get("/todas", dependencies=[exige(Permissao.FILA_VER, Permissao.MINUTA_APROVAR)])
    def _todas() -> dict[str, bool]:
        return {"ok": True}

    @router.get(
        "/alguma", dependencies=[exige(Permissao.MINUTA_EDITAR, Permissao.MINUTA_APROVAR, modo="alguma")]
    )
    def _alguma() -> dict[str, bool]:
        return {"ok": True}

    @router.get("/sem-aceite", dependencies=[exige(Permissao.CONTA_PROPRIA, exigir_aceites=False)])
    def _sem_aceite() -> dict[str, bool]:
        return {"ok": True}

    app.include_router(router)
    return app


@pytest.fixture(scope="module")
def svc():
    return servico_teste()


@pytest.fixture(scope="module")
def cliente(svc) -> TestClient:
    return TestClient(montar_app(svc))


@pytest.fixture(scope="module")
def tokens(svc) -> dict[Papel, str]:
    return {papel: entrar_como(svc, [papel])[1] for papel in Papel}


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def caminho(permissao: Permissao) -> str:
    return f"/p/{permissao.replace(':', '-')}"


# ------------------------------------------------------------------ matriz §5
@pytest.mark.parametrize("permissao", PERMISSOES_DE_PAPEL, ids=str)
@pytest.mark.parametrize("papel", list(Papel), ids=str)
def test_matriz_do_paragrafo_5(cliente, tokens, papel: Papel, permissao: Permissao) -> None:
    resp = cliente.get(caminho(permissao), headers=bearer(tokens[papel]))
    if permissao in PERMISSOES_POR_PAPEL[papel]:
        assert resp.status_code == 200, resp.text
    else:
        assert resp.status_code == 403, resp.text
        corpo = resp.json()
        assert resp.headers["content-type"].startswith("application/problem+json")
        assert corpo["type"].endswith("/sem-permissao")
        assert corpo["permissao"] == permissao
        assert corpo["detail"] == MSG_SEM_PERMISSAO
        # Só os campos do Problema + a extensão `permissao`: nada sobre papéis ou o usuário.
        assert set(corpo) == {"type", "title", "status", "detail", "instance", "correlation_id", "permissao"}


def test_varios_papeis_somam_permissoes(svc, cliente) -> None:
    _, token = entrar_como(svc, ["curador_acervo", "auditor"])
    assert cliente.get(caminho(Permissao.ACERVO_GERENCIAR), headers=bearer(token)).status_code == 200
    assert cliente.get(caminho(Permissao.AUDITORIA_VER), headers=bearer(token)).status_code == 200
    assert cliente.get(caminho(Permissao.ADMIN_GERENCIAR), headers=bearer(token)).status_code == 403


# ------------------------------------------------------------------ 401, 503, aceites
def test_sem_token_ou_token_invalido_401(cliente) -> None:
    for headers in ({}, bearer("nao-e-um-jwt"), {"Authorization": "Basic abc"}):
        resp = cliente.get(caminho(Permissao.FILA_VER), headers=headers)
        assert resp.status_code == 401
        assert resp.headers["WWW-Authenticate"] == "Bearer"
        assert "permissao" not in resp.json()


def test_autenticacao_desligada_503(svc, tokens) -> None:
    app = montar_app(svc)
    app.state.autenticacao = None
    resp = TestClient(app).get(caminho(Permissao.FILA_VER), headers=bearer(tokens[Papel.ADMIN]))
    assert resp.status_code == 503
    assert resp.json()["type"].endswith("/servico-indisponivel")


def test_aceite_pendente_403_antes_da_permissao(svc, cliente) -> None:
    _, token = entrar_como(svc, ["admin"], aceites_em_dia=False)
    resp = cliente.get(caminho(Permissao.FILA_VER), headers=bearer(token))
    assert resp.status_code == 403
    assert resp.json()["type"].endswith("/aceite-pendente")
    # titular_*/catalogo_*: exigir_aceites=False deixa aceitar os termos novos.
    assert cliente.get("/sem-aceite", headers=bearer(token)).status_code == 200


def test_papel_retirado_vale_na_hora_mesmo_com_token_antigo(svc, cliente) -> None:
    usuario_id, token = entrar_como(svc, ["revisor"])
    assert cliente.get(caminho(Permissao.MINUTA_APROVAR), headers=bearer(token)).status_code == 200
    with svc.repo._trava:
        svc.repo._usuarios[usuario_id].papeis = ["solicitante"]
    assert cliente.get(caminho(Permissao.MINUTA_APROVAR), headers=bearer(token)).status_code == 403


def test_usuario_desativado_401(svc, cliente) -> None:
    usuario_id, token = entrar_como(svc, ["admin"])
    with svc.repo._trava:
        svc.repo._usuarios[usuario_id].status = "desativado"
    assert cliente.get(caminho(Permissao.FILA_VER), headers=bearer(token)).status_code == 401


# ------------------------------------------------------------------ modos
@pytest.mark.parametrize(
    ("papel", "todas", "alguma"),
    [
        ("revisor", 200, 200),
        ("gestor", 200, 200),
        ("atendente", 403, 200),
        ("auditor", 403, 403),
    ],
)
def test_modos_todas_e_alguma(cliente, tokens, papel: str, todas: int, alguma: int) -> None:
    resp_todas = cliente.get("/todas", headers=bearer(tokens[Papel(papel)]))
    resp_alguma = cliente.get("/alguma", headers=bearer(tokens[Papel(papel)]))
    assert (resp_todas.status_code, resp_alguma.status_code) == (todas, alguma)
    if todas == 403:
        assert resp_todas.json()["permissao"] == "minuta:aprovar"
    if alguma == 403:
        assert resp_alguma.json()["permissao"] == "minuta:editar"


# ------------------------------------------------------------------ montagem
@pytest.mark.parametrize(
    ("args", "kwargs", "mensagem"),
    [
        ((), {}, "ao menos uma"),
        (("publico",), {}, "não são permissões de papel"),
        ((Permissao.CRON,), {}, "não são permissões de papel"),
        (("fila:ver",), {"modo": "nenhuma"}, "Modo"),
    ],
)
def test_exige_recusa_montagem_invalida(args, kwargs, mensagem) -> None:
    with pytest.raises(ValueError, match=mensagem):
        exige(*args, **kwargs)


def test_exige_recusa_permissao_fora_do_catalogo() -> None:
    with pytest.raises(ValueError):
        exige("fila:apagar")


def test_exigencia_de_le_o_marcador() -> None:
    dependencia = exige("fila:ver", Permissao.DASHBOARD_VER, modo="alguma", exigir_aceites=False)
    exigencia = exigencia_de(dependencia)
    assert exigencia is not None
    assert exigencia.permissoes == (Permissao.FILA_VER, Permissao.DASHBOARD_VER)
    assert (exigencia.modo, exigencia.exigir_aceites) == ("alguma", False)
    assert exigencia_de(exigencia_de) is None
    assert exigencia_de(None) is None


def test_permissoes_do_usuario_le_papeis_atuais_e_recusa_inexistente(svc) -> None:
    from seplag_ia.core.erros import NaoAutenticado

    usuario_id, _ = entrar_como(svc, ["auditor"])
    assert svc.permissoes_do_usuario(usuario_id) == PERMISSOES_POR_PAPEL[Papel.AUDITOR]
    with pytest.raises(NaoAutenticado):
        svc.permissoes_do_usuario("nao-existe")


# ------------------------------------------------------------------ regressões de QA (#27)
def test_claim_papeis_adulterado_com_assinatura_valida_nao_da_permissao(svc, cliente) -> None:
    """O token diz admin, mas o repositório diz solicitante: vale o repositório."""
    from datetime import UTC, datetime

    usuario_id, _ = entrar_como(svc, ["solicitante"])
    sid = next(s.id for s in svc.repo._sessoes.values() if s.usuario_id == usuario_id)
    forjado = svc.emissor.emitir_acesso(usuario_id, ["admin", "revisor"], sid, datetime.now(UTC))
    for permissao in (Permissao.ADMIN_GERENCIAR, Permissao.MINUTA_APROVAR, Permissao.AUDITORIA_VER):
        resp = cliente.get(caminho(permissao), headers=bearer(forjado))
        assert resp.status_code == 403, permissao
        assert resp.json()["permissao"] == permissao
    assert cliente.get(caminho(Permissao.CHAT_USAR), headers=bearer(forjado)).status_code == 200


def test_papel_concedido_vale_na_hora_mesmo_com_token_antigo(svc, cliente) -> None:
    usuario_id, token = entrar_como(svc, ["solicitante"])
    assert cliente.get(caminho(Permissao.FILA_VER), headers=bearer(token)).status_code == 403
    with svc.repo._trava:
        svc.repo._usuarios[usuario_id].papeis = ["atendente"]
    assert cliente.get(caminho(Permissao.FILA_VER), headers=bearer(token)).status_code == 200


def test_usuario_sem_papeis_so_recebe_403(svc, cliente) -> None:
    _, token = entrar_como(svc, [])
    for permissao in PERMISSOES_DE_PAPEL:
        assert cliente.get(caminho(permissao), headers=bearer(token)).status_code == 403, permissao


def test_papel_desconhecido_no_repositorio_nao_concede_nada(svc, cliente) -> None:
    _, token = entrar_como(svc, ["sistema", "superusuario"])
    assert cliente.get(caminho(Permissao.CHAT_USAR), headers=bearer(token)).status_code == 403


def test_sessao_revogada_401_mesmo_com_permissao(svc, cliente) -> None:
    from datetime import UTC, datetime

    usuario_id, token = entrar_como(svc, ["admin"])
    assert cliente.get(caminho(Permissao.ADMIN_GERENCIAR), headers=bearer(token)).status_code == 200
    svc.repo.revogar_sessoes_do_usuario(usuario_id, datetime.now(UTC))
    assert cliente.get(caminho(Permissao.ADMIN_GERENCIAR), headers=bearer(token)).status_code == 401


def test_usuario_desativado_perde_acesso_a_rota_sem_aceite(svc, cliente) -> None:
    usuario_id, token = entrar_como(svc, ["solicitante"])
    with svc.repo._trava:
        svc.repo._usuarios[usuario_id].status = "desativado"
    assert cliente.get("/sem-aceite", headers=bearer(token)).status_code == 401


def test_503_vem_antes_do_401_mesmo_sem_token(svc) -> None:
    app = montar_app(svc)
    app.state.autenticacao = None
    for headers in ({}, bearer("lixo")):
        resp = TestClient(app).get(caminho(Permissao.FILA_VER), headers=headers)
        assert resp.status_code == 503


def test_401_vem_antes_do_403_de_permissao(cliente) -> None:
    resp = cliente.get(caminho(Permissao.ADMIN_GERENCIAR))
    assert resp.status_code == 401
    assert "permissao" not in resp.json()


def test_aceite_pendente_vem_antes_de_sem_permissao(svc, cliente) -> None:
    """Sem aceite e sem permissão: responde aceite-pendente (ordem do contrato)."""
    _, token = entrar_como(svc, ["solicitante"], aceites_em_dia=False)
    resp = cliente.get(caminho(Permissao.ADMIN_GERENCIAR), headers=bearer(token))
    assert resp.status_code == 403
    assert resp.json()["type"].endswith("/aceite-pendente")
    assert "permissao" not in resp.json()


def test_rota_sem_exigir_aceites_ainda_confere_permissao(svc) -> None:
    app = montar_app(svc)

    @app.get("/sem-aceite-admin", dependencies=[exige(Permissao.ADMIN_GERENCIAR, exigir_aceites=False)])
    def _rota() -> dict[str, bool]:
        return {"ok": True}

    _, token = entrar_como(svc, ["solicitante"], aceites_em_dia=False)
    resp = TestClient(app).get("/sem-aceite-admin", headers=bearer(token))
    assert resp.status_code == 403
    assert resp.json()["type"].endswith("/sem-permissao")


def test_403_nao_vaza_papeis_nem_id_do_usuario(svc, cliente) -> None:
    usuario_id, token = entrar_como(svc, ["auditor"])
    resp = cliente.get(caminho(Permissao.ADMIN_GERENCIAR), headers=bearer(token))
    assert resp.status_code == 403
    assert usuario_id not in resp.text
    assert "auditor" not in resp.text
    assert token not in resp.text
