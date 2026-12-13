"""Issue #27: toda rota ``/v1/*`` protegida usa ``exige`` com EXATAMENTE o ``x-permissao`` do contrato.

O teste percorre ``app.routes`` da aplicação real, então vale para as rotas de hoje e para as que
vierem: uma rota nova sem ``exige`` (ou com a permissão errada) quebra o CI.

Regras conferidas por :func:`problemas_de_rbac`:

* toda rota ``/v1/*`` existe no contrato (mesmo caminho e método);
* ``x-permissao: publico`` → sem ``exige``;
* ``auth_*`` (exceto as públicas) usa ``usuario_atual`` direto: login, logout e ``/eu`` não
  dependem de papel nem de aceite (contrato), então ficam fora de ``exige``;
* demais operações → exatamente um ``exige(<x-permissao>)``, modo ``todas``, com
  ``exigir_aceites=False`` só em ``titular_*`` e ``catalogo_*`` (regra de aceite do contrato).
"""

from pathlib import Path
from typing import Annotated, Any

import yaml
from fastapi import APIRouter, Depends, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import RouteContext, iter_route_contexts

from seplag_ia.api.auth import UsuarioAtual, UsuarioAutenticado
from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.api.permissoes import Exigencia, exige, exigencia_de
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.dominio.permissoes import Permissao

RAIZ = Path(__file__).resolve().parents[2]
CONTRATO = yaml.safe_load((RAIZ / "contracts" / "openapi.yaml").read_text(encoding="utf-8"))
SEM_ACEITE = ("titular_", "catalogo_")
FORA_DO_EXIGE = ("auth_",)


def _exigencias(dependant: Dependant) -> list[Exigencia]:
    encontradas: list[Exigencia] = []
    for sub in dependant.dependencies:
        exigencia = exigencia_de(sub.call)
        if exigencia is not None:
            encontradas.append(exigencia)
        encontradas += _exigencias(sub)
    return encontradas


def rotas_v1(app: FastAPI) -> list[RouteContext]:
    """Rotas de API sob ``/v1/`` já com o prefixo e as dependências dos routers incluídos.

    Desde o FastAPI 0.16x, ``app.routes`` guarda routers incluídos como um nó só; o
    ``iter_route_contexts`` (o mesmo que gera o OpenAPI) devolve a rota efetiva.
    """
    return [
        c
        for c in iter_route_contexts(app.routes)
        if getattr(c, "dependant", None) is not None and (c.path_format or "").startswith(PREFIXO_V1 + "/")
    ]


def problemas_de_rbac(app: FastAPI, contrato: dict[str, Any]) -> list[str]:
    """Lista legível de rotas ``/v1/*`` que não seguem as regras do módulo."""
    problemas: list[str] = []
    for rota in rotas_v1(app):
        caminho = rota.path_format or ""
        for metodo in sorted(m.lower() for m in (rota.methods or set()) - {"HEAD", "OPTIONS"}):
            nome = f"{metodo.upper()} {caminho}"
            op = contrato["paths"].get(caminho, {}).get(metodo)
            if op is None:
                problemas.append(f"{nome}: fora do contrato")
                continue
            permissao, operation_id = op["x-permissao"], op["operationId"]
            exigencias = _exigencias(rota.dependant)
            if permissao == "publico" or operation_id.startswith(FORA_DO_EXIGE):
                if exigencias:
                    problemas.append(f"{nome}: {operation_id} não deveria usar exige")
                continue
            esperada = Exigencia((Permissao(permissao),), "todas", not operation_id.startswith(SEM_ACEITE))
            if exigencias != [esperada]:
                problemas.append(f"{nome}: {operation_id} esperava {esperada}, tem {exigencias}")
    return problemas


def test_rotas_da_api_seguem_o_x_permissao_do_contrato() -> None:
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste"}))
    assert len(rotas_v1(app)) >= 7, "rotas /v1 não encontradas: o teste não estaria conferindo nada"
    assert problemas_de_rbac(app, CONTRATO) == []


def test_verificador_aponta_cada_tipo_de_falha() -> None:
    contrato = {
        "paths": {
            "/v1/ok": {"get": {"operationId": "fila_ok", "x-permissao": "fila:ver"}},
            "/v1/sem-exige": {"get": {"operationId": "fila_sem", "x-permissao": "fila:ver"}},
            "/v1/errada": {"get": {"operationId": "fila_errada", "x-permissao": "minuta:aprovar"}},
            "/v1/publica": {"get": {"operationId": "catalogo_x", "x-permissao": "publico"}},
            "/v1/titular": {"get": {"operationId": "titular_x", "x-permissao": "conta:propria"}},
            "/v1/auth/eu": {"get": {"operationId": "auth_eu", "x-permissao": "conta:propria"}},
            "/v1/painel/resumo": {"get": {"operationId": "dashboard_resumo", "x-permissao": "dashboard:ver"}},
        }
    }
    app = FastAPI()

    @app.get("/v1/ok", dependencies=[exige("fila:ver")])
    def ok() -> None: ...

    @app.get("/v1/sem-exige")
    def sem_exige(usuario: UsuarioAtual) -> None: ...

    @app.get("/v1/errada")
    def errada(usuario: Annotated[UsuarioAutenticado, exige("minuta:editar")]) -> None: ...

    @app.get("/v1/publica", dependencies=[exige("fila:ver")])
    def publica() -> None: ...

    @app.get("/v1/titular", dependencies=[exige("conta:propria")])  # deveria ser exigir_aceites=False
    def titular() -> None: ...

    @app.get("/v1/auth/eu")
    def eu(usuario: UsuarioAtual) -> None: ...

    @app.get("/v1/nova")
    def nova() -> None: ...

    @app.get("/health")
    def saude() -> None: ...

    # exige no router incluído também conta (dependência herdada pela rota).
    painel = APIRouter(prefix="/painel", dependencies=[exige(Permissao.DASHBOARD_VER)])

    @painel.get("/resumo")
    def resumo() -> None: ...

    app.include_router(painel, prefix=PREFIXO_V1)

    problemas = problemas_de_rbac(app, contrato)
    assert len(problemas) == 5, problemas
    for trecho in ("/v1/sem-exige", "/v1/errada", "/v1/publica", "/v1/titular", "/v1/nova: fora do contrato"):
        assert any(trecho in p for p in problemas), trecho


def test_verificador_nao_deixa_burlar_com_exige_duplicado_modo_alguma_ou_aninhado() -> None:
    contrato = {
        "paths": {
            f"/v1/{n}": {"get": {"operationId": f"fila_{n}", "x-permissao": "fila:ver"}}
            for n in ("duplo", "param-e-deps", "alguma", "outra-extra", "aninhado", "aceite", "correto")
        }
    }
    app = FastAPI()

    @app.get("/v1/duplo", dependencies=[exige("fila:ver"), exige("fila:ver")])
    def duplo() -> None: ...

    @app.get("/v1/param-e-deps", dependencies=[exige("fila:ver")])
    def param_e_deps(usuario: Annotated[UsuarioAutenticado, exige("fila:ver")]) -> None: ...

    @app.get("/v1/alguma", dependencies=[exige("fila:ver", "dashboard:ver", modo="alguma")])
    def alguma() -> None: ...

    @app.get("/v1/outra-extra", dependencies=[exige("fila:ver"), exige("dashboard:ver")])
    def outra_extra() -> None: ...

    @app.get("/v1/aceite", dependencies=[exige("fila:ver", exigir_aceites=False)])
    def aceite() -> None: ...

    def _intermediaria(usuario: Annotated[UsuarioAutenticado, exige("dashboard:ver")]) -> None: ...

    @app.get("/v1/aninhado", dependencies=[exige("fila:ver"), Depends(_intermediaria)])
    def aninhado() -> None: ...

    @app.get("/v1/correto", dependencies=[exige("fila:ver")])
    def correto() -> None: ...

    problemas = problemas_de_rbac(app, contrato)
    com_problema = {p.split(":")[0].split()[1] for p in problemas}
    assert com_problema == {
        "/v1/duplo",
        "/v1/param-e-deps",
        "/v1/alguma",
        "/v1/outra-extra",
        "/v1/aceite",
        "/v1/aninhado",
    }, problemas


def test_verificador_aponta_cada_metodo_da_rota() -> None:
    contrato = {
        "paths": {
            "/v1/x": {
                "get": {"operationId": "fila_ler", "x-permissao": "fila:ver"},
                "post": {"operationId": "minuta_criar", "x-permissao": "minuta:editar"},
            }
        }
    }
    app = FastAPI()

    @app.get("/v1/x", dependencies=[exige("fila:ver")])
    def ler() -> None: ...

    @app.post("/v1/x")
    def criar() -> None: ...

    problemas = problemas_de_rbac(app, contrato)
    assert len(problemas) == 1
    assert problemas[0].startswith("POST /v1/x")
