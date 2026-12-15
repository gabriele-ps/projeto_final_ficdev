"""Aplicação FastAPI do Assistente SEPLAG-MT.

Entrada local: ``uvicorn seplag_ia.api.main:app --reload``.
Entrada na Vercel: ``api/index.py`` importa ``app`` daqui.

Ordem das camadas (de fora para dentro): ``CorrelacaoMiddleware`` → ``CORSMiddleware`` → rotas.
Limitações conhecidas e aceitas:

* O 500 genérico é montado no ``CorrelacaoMiddleware`` (fora do CORS), então sai **sem**
  cabeçalhos de CORS; o preflight recusado (origem, método ou cabeçalho não permitido) também
  sai sem ``Access-Control-Allow-*``. Não afeta a web, que chama a API pelo servidor do
  Streamlit (httpx), não pelo navegador.
* ``core.privacidade.mascarar`` trata qualquer sequência de 10 ou 11 dígitos como telefone/CPF
  (ex.: um *epoch* de 10 dígitos vira ``[TELEFONE]`` no log). É um falso positivo aceito:
  erra para o lado seguro.
"""

from __future__ import annotations

from functools import partial

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from seplag_ia.api import (
    auth,
    catalogo,
    conversas,
    dashboard,
    processamento,
    relatorios,
    revisao,
    saude,
    solicitacoes,
)
from seplag_ia.api.conversas import ServicoChatIA
from seplag_ia.api.erros import registrar_tratadores
from seplag_ia.api.middleware import CorrelacaoMiddleware
from seplag_ia.api.processamento import DisparoProcessamento
from seplag_ia.api.saude import versao_api
from seplag_ia.core.config import Configuracao, carregar_configuracao
from seplag_ia.core.correlacao import CABECALHO
from seplag_ia.core.logs import configurar_logs
from seplag_ia.dominio.autenticacao import ServicoAutenticacao
from seplag_ia.dominio.conversas import ServicoConversas
from seplag_ia.dominio.dashboard import FonteDashboard
from seplag_ia.dominio.relatorios import ServicoRelatorios
from seplag_ia.dominio.revisao import ServicoRevisao
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.ia.rag import AcervoCompartilhado

PREFIXO_V1 = "/v1"

router_v1 = APIRouter(prefix=PREFIXO_V1)
router_v1.include_router(auth.router)
router_v1.include_router(catalogo.router)
router_v1.include_router(solicitacoes.router)
router_v1.include_router(solicitacoes.router_anexos)
router_v1.include_router(revisao.router)
router_v1.include_router(relatorios.router)
router_v1.include_router(dashboard.router)
router_v1.include_router(conversas.router)


def criar_app(
    config: Configuracao | None = None,
    autenticacao: ServicoAutenticacao | None = None,
    servico_solicitacoes: ServicoSolicitacoes | None = None,
    servico_revisao: ServicoRevisao | None = None,
    servico_relatorios: ServicoRelatorios | None = None,
    servico_conversas: ServicoConversas | None = None,
    servico_chat: ServicoChatIA | None = None,
    disparo_processamento: DisparoProcessamento | None = None,
    fonte_dashboard: FonteDashboard | None = None,
) -> FastAPI:
    """Fábrica da aplicação. ``config`` e os serviços explícitos facilitam os testes.

    Em ``preview``/``producao`` sem persistência, a API sobe e só a autenticação, as
    solicitações, a revisão, o relatório gerencial e as conversas respondem 503 (ver
    ``auth.preparar_autenticacao`` e ``solicitacoes.preparar_solicitacoes``). ``servico_chat`` é o
    ``ServicoChat`` da IA; sem ele, o chat é montado na 1ª mensagem se houver ``OPENAI_API_KEY``, e
    sem a chave o envio de mensagem responde 503 (ver ``conversas.preparar_assistente``).
    ``disparo_processamento`` dispara o Workflow ``ProcessarSolicitacao`` depois de criar uma
    solicitação; sem ele, é montado sobre a mesma persistência (ver ``processamento``).
    ``fonte_dashboard`` substitui a leitura da gold no Postgres; sem banco, o dashboard responde 503.

    Raises:
        ChaveJwtAusente: ``JWT_SEGREDO`` curto, ou ausente onde o serviço padrão o exige.
    """
    config = config or carregar_configuracao()
    configurar_logs(config.nivel_log)

    em_producao = config.ambiente == "producao"
    app = FastAPI(
        title="API Assistente Inteligente SEPLAG-MT",
        version=versao_api(),
        docs_url=None if em_producao else "/docs",
        redoc_url=None,
        openapi_url=None if em_producao else "/openapi.json",
    )
    app.state.config = config
    app.state.autenticacao = auth.preparar_autenticacao(config, autenticacao)
    app.state.solicitacoes = solicitacoes.preparar_solicitacoes(config, servico_solicitacoes)
    app.state.revisao = revisao.preparar_revisao(config, app.state.solicitacoes, servico_revisao)
    acervo = AcervoCompartilhado()  # um só índice para o chat e o Workflow; indexa no primeiro uso
    app.state.processamento = processamento.preparar_processamento(
        config,
        app.state.solicitacoes,
        app.state.revisao,
        disparo_processamento,
        fabrica=partial(processamento.montar_workflow_padrao, acervo=acervo),
    )
    app.state.relatorios = relatorios.preparar_relatorios(config, app.state.solicitacoes, servico_relatorios)
    app.state.dashboard = dashboard.preparar_dashboard(app.state.solicitacoes, fonte_dashboard)
    app.state.conversas = conversas.preparar_conversas(config, servico_conversas, app.state.solicitacoes)
    app.state.assistente = conversas.preparar_assistente(
        servico_chat, fabrica=partial(conversas.montar_servico_chat_padrao, acervo)
    )

    registrar_tratadores(app)
    app.include_router(saude.router)
    app.include_router(router_v1)

    # Ordem: o último adicionado é o mais externo. Correlação fica por fora do CORS
    # para que até o preflight leve X-Correlation-ID.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(config.web_origens),
        allow_credentials=False,  # JWT vai no cabeçalho Authorization, sem cookies
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", CABECALHO, "Idempotency-Key"],
        expose_headers=[CABECALHO, "Retry-After", "Idempotency-Replayed"],
        max_age=600,
    )
    app.add_middleware(CorrelacaoMiddleware)
    return app


app = criar_app()
