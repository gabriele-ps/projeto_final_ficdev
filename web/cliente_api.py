"""Único ponto de acesso da web à API (contrato `contracts/openapi.yaml` v1).

A web nunca fala com o banco nem com a OpenAI: tudo passa por aqui (docs/02 §2). Este módulo não
importa `seplag_ia` e não usa Streamlit; quem guarda tokens em `st.session_state` é
`componentes/sessao.py`, que passa os tokens para cá e recebe os novos pelos callbacks.

Dois modos, escolhidos pela variável de ambiente `MOCK`:

- `MOCK=1`: `ClienteMock` devolve dados FICTÍCIOS de `web/mock/*.json`, no formato dos schemas do
  contrato (os testes validam isso contra o openapi.yaml). Serve para trabalhar antes da API existir.
- Sem `MOCK`: `ClienteHttp` chama a API com `httpx` (dependência do pyproject), com timeout,
  `X-Correlation-ID` por requisição, uma tentativa de renovar o token no 401 (serializada por
  sessão, ver `ClienteHttp`) e erros RFC 7807 convertidos em `ErroApi`.

Variáveis de ambiente: `MOCK` ("1" liga o mock), `API_URL` (URL base da API, padrão
`http://localhost:8000`; fora de localhost/127.0.0.1 precisa ser `https`) e `AMBIENTE` (o mesmo
indicador de `seplag_ia.core.config`: `desenvolvimento`, `teste`, `preview` ou `producao`; com
`producao`, `MOCK=1` é recusado). Configuração inválida levanta `ConfiguracaoInvalida`.
Segurança: token e dado pessoal nunca vão para log; o log só tem método, caminho, status e
correlation_id.

Para crescer: acrescente o método no `ClienteApi` (Protocol), implemente nos dois clientes, ponha o
dado fictício em `web/mock/` e acrescente a validação contra o schema em
`tests/unit/web/test_web_cliente_api.py`.
"""

from __future__ import annotations

import copy
import difflib
import hashlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
import uuid
from collections.abc import Callable, Iterable, Iterator, Mapping, MutableMapping, Sequence
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Literal, NotRequired, Protocol, TypedDict, get_args
from urllib.parse import urlsplit

import httpx
from componentes.codigo import FUSO_CUIABA
from componentes.cpf import cpf_valido, normalizar_cpf

if TYPE_CHECKING:
    from painel_mock import Filtros as FiltrosPainel

logger = logging.getLogger(__name__)
# O httpx registra a URL completa em INFO; fica em WARNING para o log da web seguir o nosso formato.
logging.getLogger("httpx").setLevel(logging.WARNING)

VARIAVEL_MOCK = "MOCK"
VARIAVEL_URL = "API_URL"
VARIAVEL_AMBIENTE = "AMBIENTE"  # mesmo nome e valores de `seplag_ia.core.config`
AMBIENTES_SEM_MOCK = frozenset({"producao"})
HOSTS_LOCAIS = frozenset({"localhost", "127.0.0.1"})
URL_PADRAO = "http://localhost:8000"
TIMEOUT_PADRAO = httpx.Timeout(10.0, connect=5.0)
# Resposta do chat em streaming: o 1º pedaço pode demorar (busca + LLM); entre pedaços, até 180 s.
# Com 60 s a tela desistia antes da API terminar e mostrava erro com a resposta saindo logo depois.
TIMEOUT_CHAT = httpx.Timeout(180.0, connect=5.0)
# Mesmo texto do 422 da API para `orientacao` no reprocessamento (#256).
MSG_ORIENTACAO_FORA = (
    "A orientação para a IA ainda não é usada no reprocessamento. Envie o pedido sem orientação "
    "ou edite a minuta na mesa."
)
# Gerar e regerar o relatório gerencial chamam o LLM na mesma requisição: mesmo limite do chat.
TIMEOUT_RELATORIO = httpx.Timeout(180.0, connect=5.0)
PASTA_MOCK = Path(__file__).resolve().parent / "mock"

Perfil = Literal["solicitante", "atendente", "revisor", "gestor", "curador_acervo", "auditor", "admin"]
PERFIS: tuple[Perfil, ...] = (
    "solicitante",
    "atendente",
    "revisor",
    "gestor",
    "curador_acervo",
    "auditor",
    "admin",
)

_PREFIXO_PROBLEMA = "https://seplag-ia.exemplo.gov.br/problemas/"


# ------------------------------------------------------------------ tipos (schemas do contrato)
class AceitePendente(TypedDict):
    """Item de `UsuarioSessao.aceites_pendentes`."""

    tipo: Literal["termo_uso", "politica_privacidade"]
    versao_vigente: str


class UsuarioSessao(TypedDict):
    """Schema `UsuarioSessao` (resposta de `GET /v1/auth/eu`)."""

    id: str
    nome_exibicao: str
    papeis: list[str]
    permissoes: list[str]
    email_mascarado: NotRequired[str]
    aceites_pendentes: NotRequired[list[AceitePendente]]


class Tokens(TypedDict):
    """Schema `Tokens`. Guardado só em `st.session_state` (nunca na URL nem em log)."""

    access_token: str
    token_type: Literal["Bearer"]
    expires_in: int
    refresh_token: str
    refresh_expires_in: int


class DesafioCodigo(TypedDict):
    """Schema `DesafioCodigo` (cadastro, reenvio, recuperação) e `Desafio2fa` (com `email_mascarado`)."""

    desafio_id: str
    expira_em: str
    reenvio_disponivel_em: str
    email_mascarado: NotRequired[str]


class LoginResposta(TypedDict):
    """Schema `LoginResposta`: `etapa="2fa"` traz `desafio`; `etapa="concluido"` traz `tokens`."""

    etapa: Literal["2fa", "concluido"]
    desafio: NotRequired[DesafioCodigo]
    tokens: NotRequired[Tokens]


class AceiteTermos(TypedDict):
    """Schema `AceiteTermos`: versões aceitas do termo de uso e da política de privacidade."""

    termo_uso_versao: str
    politica_privacidade_versao: str


class TermoVigente(TypedDict):
    """Schema `TermoVigente` (item de `GET /v1/termos/vigentes`): traz `url` ou `texto_markdown`."""

    tipo: Literal["termo_uso", "politica_privacidade"]
    versao: str
    vigente_desde: str
    url: NotRequired[str]
    texto_markdown: NotRequired[str]


class Consentimento(TypedDict):
    """Schema `Consentimento`."""

    id: str
    tipo: Literal["termo_uso", "politica_privacidade"]
    versao: str
    aceito_em: str
    revogado_em: NotRequired[str | None]


class CampoObrigatorio(TypedDict):
    """Item de `Servico.campos_obrigatorios`."""

    nome: str
    rotulo: str
    tipo: Literal["texto", "data", "numero", "opcao"]
    opcoes: NotRequired[list[str]]


class FonteDocumento(TypedDict):
    """Schema `FonteDocumento`: trecho do acervo que comprova um dado do catálogo."""

    documento_id: str
    trecho: str
    url: NotRequired[str]


class CanalOficial(TypedDict, total=False):
    """Item de `Servico.canais_oficiais` (a API só publica canal com `fonte`, 1.3.0)."""

    nome: str
    url: str
    fonte: FonteDocumento


class Servico(TypedDict):
    """Schema `Servico` (item de `GET /v1/servicos`)."""

    codigo: str
    nome: str
    tag: str
    tipo_atendimento: str
    aceita_solicitacao_formal: bool
    descricao: NotRequired[str]  # texto curto dos cartões (1.3.0), até 160 caracteres
    perguntas_exemplo: NotRequired[list[str]]  # vazia/ausente: a web não mostra sugestões
    campos_obrigatorios: NotRequired[list[CampoObrigatorio]]
    anexos_obrigatorios: NotRequired[list[str]]
    canais_oficiais: NotRequired[list[CanalOficial]]


# -- solicitações e anexos (RF01, RF02, RF19). O solicitante só recebe a `SituacaoPublica` (ADR-006).
SituacaoPublica = Literal[
    "recebida",
    "em_processamento",
    "aguardando_complementacao",
    "respondida",
    "cancelada",
    "cancelada_por_decurso",
]
SITUACOES_PUBLICAS: tuple[str, ...] = get_args(SituacaoPublica)
# Schema `TipoArquivo` (lista permitida do RF02).
TIPOS_ARQUIVO: tuple[str, ...] = (
    "application/pdf",
    "image/png",
    "image/jpeg",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "text/csv",
    "application/json",
    "audio/mpeg",
    "audio/wav",
    "audio/mp4",
    "audio/webm",
    "audio/ogg",
)
TAMANHO_MAXIMO_ANEXO = 4_194_304  # bytes (schema `Anexo.tamanho_bytes`, ADR-002)


class Anexo(TypedDict):
    """Schema `Anexo` (resposta de `POST /v1/anexos` e item de `SolicitacaoDetalhe.anexos`)."""

    id: str
    nome_arquivo: str
    tipo: str
    tamanho_bytes: int
    sha256: str
    criado_em: str
    protocolo: NotRequired[str | None]
    situacao_extracao: NotRequired[str]


class Citacao(TypedDict):
    """Schema `Citacao` (fonte verificada da resposta publicada)."""

    indice: int
    documento_id: str
    titulo: str
    url: str
    trecho: str
    data_acesso: str
    chunk_id: NotRequired[str]
    pagina: NotRequired[int | None]
    revogado: NotRequired[bool]


class PendenciaPublica(TypedDict):
    """Schema `PendenciaPublica`: nunca `FUNDAMENTACAO_INSUFICIENTE` (interna, RN06)."""

    codigo: str
    descricao: str
    prazo: NotRequired[str | None]
    fonte_prazo: NotRequired[FonteDocumento | None]
    prazo_interno_simulacao: NotRequired[bool]


class EventoLinhaTempoPublico(TypedDict):
    """Schema `EventoLinhaTempoPublico` (já agrupado pela API, só com a situação pública)."""

    situacao: SituacaoPublica
    quando: str
    descricao_publica: NotRequired[str]


class RespostaPublicada(TypedDict):
    """Schema `RespostaPublicada`: só os campos públicos da versão aprovada (RF10)."""

    protocolo: str
    categoria: str
    minuta_resposta: str
    fontes: list[Citacao]
    versao: int
    publicada_em: str
    pendencias: NotRequired[list[PendenciaPublica]]


class SolicitacaoResumo(TypedDict):
    """Schema `SolicitacaoResumo` (visão do solicitante, sem estado interno)."""

    protocolo: str
    servico: str
    situacao: SituacaoPublica
    criada_em: str
    prazo: NotRequired[str | None]
    atualizada_em: NotRequired[str]


class SolicitacaoDetalhe(SolicitacaoResumo):
    """Schema `SolicitacaoDetalhe`. `resposta` só existe em `respondida` (RF10, RN08)."""

    descricao: str
    anexos: list[Anexo]
    linha_do_tempo: list[EventoLinhaTempoPublico]
    pendencias: list[PendenciaPublica]
    campos: NotRequired[dict[str, Any]]
    mensagem_complementacao: NotRequired[str | None]
    protocolo_origem: NotRequired[str | None]
    resposta: NotRequired[RespostaPublicada | None]


class SolicitacaoEntrada(TypedDict):
    """Schema `SolicitacaoEntrada` (corpo de `POST /v1/solicitacoes`)."""

    servico: str
    descricao: str
    campos: NotRequired[dict[str, Any]]
    anexo_ids: NotRequired[list[str]]
    conversa_id: NotRequired[str | None]
    protocolo_origem: NotRequired[str | None]


class ComplementacaoEntrada(TypedDict, total=False):
    """Schema `ComplementacaoEntrada` (pelo menos um campo: `minProperties: 1`)."""

    texto: str
    campos: dict[str, Any]
    anexo_ids: list[str]


class PaginaSolicitacoes(TypedDict):
    """Resposta 200 de `GET /v1/solicitacoes` (`Paginacao` de `SolicitacaoResumo`)."""

    itens: list[SolicitacaoResumo]
    total: int
    pagina: int
    por_pagina: int


# -- dashboard (RF07, §8). A web só apresenta: números, definições e denominadores vêm da API.
CodigoVisualizacao = Literal["G1", "G2", "G3", "G4", "G5", "G6", "T1", "T2", "T3", "T4", "T5", "T6"]
CODIGOS_GRAFICOS: tuple[str, ...] = ("G1", "G2", "G3", "G4", "G5", "G6")
CODIGOS_TABELAS: tuple[str, ...] = ("T1", "T2", "T3", "T4", "T5", "T6")
# Enum `SituacaoSolicitacao` (docs/01 §10): o dashboard usa o estado interno.
SITUACOES_SOLICITACAO: tuple[str, ...] = (
    "recebida",
    "em_processamento",
    "aguardando_revisao",
    "aprovada",
    "respondida",
    "aguardando_complementacao",
    "erro_processamento",
    "reprovada",
    "em_correcao",
    "cancelada_por_decurso",
    "cancelada",
)
CODIGOS_SERVICO: tuple[str, ...] = (
    "GERAL",
    "SEP01",
    "SEP02",
    "SEP03",
    "SEP04",
    "SEP05",
    "SEP06",
    "SEP07",
    "SEP08",
    "SEP09",
    "SEP10",
)


class FiltrosIndicadores(TypedDict):
    """Schema `FiltrosIndicadores`: período efetivo (sempre preenchido na resposta) e filtros."""

    inicio: str
    fim: str
    servicos: NotRequired[list[str]]
    situacoes: NotRequired[list[str]]


class Indicador(TypedDict):
    """Schema `Indicador` (`valor` None quando o denominador é zero)."""

    codigo: str
    nome: str
    valor: float | None
    unidade: Literal["contagem", "percentual", "horas", "dolares", "razao"]
    numerador: NotRequired[float | None]
    denominador: NotRequired[float | None]
    definicao: NotRequired[str]


class ResumoDashboard(TypedDict):
    """Resposta 200 de `GET /v1/dashboard/resumo`."""

    filtros: FiltrosIndicadores
    versao_dados: str
    gerado_em: str
    indicadores: list[Indicador]


class ColunaVisualizacao(TypedDict):
    """Coluna de `Visualizacao.colunas`."""

    nome: str
    rotulo: NotRequired[str]
    tipo: Literal["texto", "inteiro", "decimal", "percentual", "data", "data_hora"]


class Visualizacao(TypedDict):
    """Resposta 200 de `GET /v1/dashboard/visualizacoes/{codigo}` (formato tabular genérico)."""

    codigo: str
    titulo: str
    tipo: Literal["linha", "barras", "barras_horizontais", "barras_empilhadas", "linha_dupla", "tabela"]
    colunas: list[ColunaVisualizacao]
    linhas: list[list[Any]]
    definicao: NotRequired[str]
    filtros: FiltrosIndicadores
    versao_dados: str


def parametros_dashboard(
    inicio: date | None = None,
    fim: date | None = None,
    servicos: Sequence[str] = (),
    situacoes: Sequence[str] = (),
) -> dict[str, Any]:
    """Query string dos filtros globais (`FiltroInicio`, `FiltroFim`, `FiltroServico`, `FiltroSituacao`).

    Filtro vazio não vai (a API aplica o padrão: últimos 30 dias, todos os serviços e situações).
    Listas viram parâmetros repetidos (`style: form, explode: true`).
    """
    params: dict[str, Any] = {}
    if inicio:
        params["inicio"] = inicio.isoformat()
    if fim:
        params["fim"] = fim.isoformat()
    if servicos:
        params["servico"] = list(servicos)
    if situacoes:
        params["situacao"] = list(situacoes)
    return params


# -- revisão (RF20, RN04). A equipe recebe o estado interno (`SituacaoSolicitacao`) e o solicitante
# sempre mascarado (`solicitante_mascarado`), para todos os perfis.
FaixaSla = Literal["no_prazo", "vence_d2", "vencida"]
FAIXAS_SLA_CONTRATO: tuple[str, ...] = get_args(FaixaSla)


class ItemFila(TypedDict):
    """Schema `ItemFila` (linha da fila; ordem `prazo_sla` asc, vencidas primeiro)."""

    protocolo: str
    servico: str
    situacao: str
    recebida_em: str
    prazo_sla: str
    faixa_sla: FaixaSla
    solicitante_mascarado: str
    responsavel: NotRequired[str | None]
    alertas: NotRequired[list[str]]


class PaginaFila(TypedDict):
    """Resposta 200 de `GET /v1/revisao/fila` (`Paginacao` de `ItemFila`)."""

    itens: list[ItemFila]
    total: int
    pagina: int
    por_pagina: int


# -- conversas e mensagens do chat (RF06, RF16, RF17, RF26; S08–S12, #66)
class Conversa(TypedDict):
    """Schema `Conversa` (item da barra lateral do Assistente)."""

    id: str
    titulo: str
    fixada: bool
    arquivada: bool
    criada_em: str
    atualizada_em: str
    tags: NotRequired[list[str]]


AvaliacaoFeedback = Literal["positivo", "negativo"]
# Schema `Feedback.motivo` (sem o `null`), na ordem do wireframe S09.
MOTIVOS_FEEDBACK: tuple[str, ...] = (
    "incorreta",
    "incompleta",
    "sem_fonte",
    "dificil_de_entender",
    "fora_do_tema",
    "outro",
)


class Feedback(TypedDict):
    """Schema `Feedback` (corpo de `PUT .../feedback`): 👍/👎 com motivo opcional (RF26)."""

    avaliacao: AvaliacaoFeedback
    motivo: NotRequired[str | None]
    comentario: NotRequired[str | None]


class Mensagem(TypedDict):
    """Schema `Mensagem` (histórico da conversa, ordem cronológica)."""

    id: str
    papel: Literal["usuario", "assistente"]
    conteudo: str
    criada_em: str
    tags: NotRequired[list[str]]
    citacoes: NotRequired[list[Citacao]]
    teve_evidencia: NotRequired[bool | None]
    feedback: NotRequired[Feedback | None]
    anexos: NotRequired[list[Anexo]]


class MensagemEntrada(TypedDict):
    """Schema `MensagemEntrada` (corpo de `POST .../mensagens`): texto de 1 a 4000, até 3 tags."""

    texto: str
    tags: NotRequired[list[str]]
    anexo_ids: NotRequired[list[str]]


class PaginaConversas(TypedDict):
    """Resposta 200 de `GET /v1/conversas` (`Paginacao` de `Conversa`)."""

    itens: list[Conversa]
    total: int
    pagina: int
    por_pagina: int


class EventoLinhaTempo(TypedDict):
    """Schema `EventoLinhaTempo` (visão da equipe, com o estado interno; sem nome de servidor)."""

    situacao: str
    quando: str
    situacao_anterior: NotRequired[str | None]
    descricao_publica: NotRequired[str]


class SolicitacaoRevisao(ItemFila):
    """`ItemRevisao.solicitacao`: o `ItemFila` mais descrição, anexos (metadados) e linha do tempo."""

    descricao: NotRequired[str]
    anexos: NotRequired[list[Anexo]]
    linha_do_tempo: NotRequired[list[EventoLinhaTempo]]


class VersaoResumo(TypedDict):
    """Schema `VersaoResumo` (versões do DicionarioResposta da solicitação)."""

    versao: int
    criada_em: str
    origem: Literal["ia", "edicao_humana"]
    situacao: str
    editado_por: NotRequired[str | None]


class ItemRevisao(TypedDict):
    """Schema `ItemRevisao` (mesa de revisão). `dicionario` é o `DicionarioResposta` (campos extras
    aceitos pelo contrato); a web só lê e mostra, sem interpretar o texto como instrução."""

    solicitacao: SolicitacaoRevisao
    dicionario: dict[str, Any]
    versoes: list[VersaoResumo]
    pode_aprovar: bool
    motivo_nao_pode_aprovar: NotRequired[str | None]


Decisao = Literal["aprovar", "reprovar", "corrigir"]


class EdicaoMinuta(TypedDict):
    """Schema `EdicaoMinuta` (corpo de `POST .../versoes`; cria a versão N+1)."""

    versao_base: int
    minuta_resposta: str
    campos_publicos: NotRequired[list[str]]
    comentario: NotRequired[str]


class PendenciaPedida(TypedDict):
    """`PendenciaPublica` no corpo de `POST .../complementacao` (o prazo é do domínio, ADR-007)."""

    codigo: str
    descricao: str


class DecisaoResultado(TypedDict):
    """Schema `DecisaoResultado` (decisão, complementação e reprocessamento)."""

    protocolo: str
    situacao: str
    versao: int
    registrada_em: str
    publicada: NotRequired[bool]


class AlteracaoDiff(TypedDict):
    """Item de `Diff.alteracoes`."""

    campo: str
    tipo: Literal["adicionado", "removido", "alterado"]
    antes: NotRequired[Any]
    depois: NotRequired[Any]


class Diff(TypedDict):
    """Schema `Diff` (`GET .../diff?de=&para=`)."""

    de: int
    para: int
    alteracoes: list[AlteracaoDiff]
    diff_unificado: NotRequired[str]


class PaginaMensagens(TypedDict):
    """Resposta 200 de `GET /v1/conversas/{id}/mensagens` (`Paginacao` de `Mensagem`)."""

    itens: list[Mensagem]
    total: int
    pagina: int
    por_pagina: int


# Payload JSON de cada evento SSE (schema `EventoChat`): a variante vem no campo `tipo`.
EventoChat = dict[str, Any]
TIPOS_EVENTO_CHAT: tuple[str, ...] = ("inicio", "delta", "citacoes", "fim", "erro")


# ------------------------------------------------------------------ relatório gerencial (RF08, RF09)
SituacaoRelatorio = Literal["aguardando_revisao", "em_correcao", "aprovado", "reprovado"]
SITUACOES_RELATORIO: tuple[str, ...] = get_args(SituacaoRelatorio)
DecisaoRelatorio = Literal["aprovar", "reprovar", "corrigir"]
FormatoExportacao = Literal["md", "pdf"]


class RelatorioResumo(TypedDict):
    """Schema `RelatorioResumo` (item da lista)."""

    id: str
    situacao: SituacaoRelatorio
    filtros: FiltrosIndicadores
    versao_atual: int
    criado_em: str


class RevisaoRelatorio(TypedDict, total=False):
    """Campo `Relatorio.revisao` (última decisão humana)."""

    decisao: DecisaoRelatorio
    revisor: str
    decidido_em: str
    justificativa: str
    versao: int


class Relatorio(RelatorioResumo):
    """Schema `Relatorio`: versão atual, snapshot usado como única entrada do LLM e alertas."""

    texto_markdown: str
    versao_dados: str
    snapshot: dict[str, Any]
    alertas: list[str]
    indicadores_usados: NotRequired[list[str]]
    modelo: NotRequired[str]
    prompt_versao: NotRequired[str]
    revisao: NotRequired[RevisaoRelatorio | None]


class VersaoRelatorio(TypedDict):
    """Schema `VersaoResumo`."""

    versao: int
    criada_em: str
    origem: Literal["ia", "edicao_humana"]
    editado_por: NotRequired[str | None]
    situacao: str


# O relatório usa o mesmo schema `Diff` da mesa de revisão.
DiffRelatorio = Diff


class PaginaRelatorios(TypedDict):
    """Resposta 200 de `GET /v1/relatorios` (`Paginacao` de `RelatorioResumo`)."""

    itens: list[RelatorioResumo]
    total: int
    pagina: int
    por_pagina: int


def corpo_relatorio(
    inicio: date, fim: date, servicos: Sequence[str] = (), situacoes: Sequence[str] = ()
) -> FiltrosIndicadores:
    """Corpo `FiltrosIndicadores` de `POST /v1/relatorios` (aqui `inicio` e `fim` são obrigatórios).

    Lista vazia não vai (a API entende "todos").
    """
    corpo: FiltrosIndicadores = {"inicio": inicio.isoformat(), "fim": fim.isoformat()}
    if servicos:
        corpo["servicos"] = list(dict.fromkeys(servicos))
    if situacoes:
        corpo["situacoes"] = list(dict.fromkeys(situacoes))
    return corpo


# ------------------------------------------------------------------ erro RFC 7807
_MENSAGENS_POR_TIPO = {
    "sem-permissao": "Você não tem acesso a esta área. Se precisar, fale com o administrador.",
    "aceite-pendente": "Há uma nova versão dos termos de uso. Leia e aceite para continuar.",
    "transicao-invalida": (
        "Este pedido mudou de situação enquanto você trabalhava. Os dados foram atualizados."
    ),
    # 409 de edição concorrente (1.3.0, L20); texto da fluxos §7.
    "versao-desatualizada": (
        "Alguém salvou uma versão nova enquanto você editava. Seu texto foi mantido aqui."
    ),
    "texto-longo-para-audio": (
        "Esta resposta é longa demais para ouvir. Leia o texto ou use o leitor de tela."
    ),
    "tipo-arquivo-nao-permitido": (
        "Este tipo de arquivo não é aceito. Use PDF, imagem (PNG/JPG), Word, Excel, CSV, JSON ou áudio."
    ),
    # 409 da mesma Idempotency-Key enquanto a 1ª chamada roda (contrato `IdempotencyKey`; S13).
    "em-andamento": "Ainda estamos registrando. Não feche esta página.",
}
_MENSAGENS_POR_STATUS = {
    401: "Sua sessão terminou. Entre de novo para continuar: o que você digitou nesta página foi guardado.",
    403: _MENSAGENS_POR_TIPO["sem-permissao"],
    404: "Não encontramos este item na sua conta.",
    413: "Este arquivo passa de 4 MB. Envie um arquivo menor ou divida em partes.",
}
# 403 segregacao-de-funcoes: a web mostra o `detail` da API; este texto só entra se ele vier vazio.
_MENSAGEM_SEGREGACAO = "Quem editou a última versão não pode aprová-la. Peça a outro revisor ou ao gestor."
_MENSAGEM_TECNICA = "Não conseguimos falar com o servidor agora. Tente de novo em instantes."
# 503 `servico-indisponivel`: dependência não configurada no ambiente (contrato, ServicoIndisponivel).
_MENSAGEM_INDISPONIVEL_AUTH = "Login temporariamente indisponível. Tente de novo mais tarde."
_MENSAGEM_INDISPONIVEL = "Este serviço está temporariamente indisponível. Tente de novo mais tarde."
_PREFIXO_AUTH = "/v1/auth/"


class ConfiguracaoInvalida(ValueError):
    """`API_URL` sem https fora do localhost, ou `MOCK=1` com `AMBIENTE=producao`."""


class ErroApi(Exception):
    """Erro da API no formato RFC 7807/9457 (schema `Problema`), ou falha de conexão.

    Atributos: `status` (0 = sem resposta: timeout ou sem conexão), `type`, `title`, `detail`,
    `correlation_id` (o da resposta ou, sem resposta, o que a web enviou), `erros` (422, por campo),
    `retry_after` (429, em segundos), `extras` (demais campos, ex.: `situacao_atual`) e `caminho`
    (rota chamada, para escolher o texto do 503 `servico-indisponivel`).
    """

    def __init__(
        self,
        status: int,
        type: str = "about:blank",  # nome do campo no RFC 7807
        title: str = "",
        detail: str = "",
        correlation_id: str | None = None,
        erros: list[dict[str, str]] | None = None,
        retry_after: int | None = None,
        extras: Mapping[str, Any] | None = None,
        caminho: str = "",
    ) -> None:
        self.status = status
        self.type = type
        self.title = title
        self.detail = detail
        self.correlation_id = correlation_id
        self.erros = list(erros or [])
        self.retry_after = retry_after
        self.extras = dict(extras or {})
        self.caminho = caminho
        super().__init__(f"{status} {title or type}".strip())

    @property
    def tipo_curto(self) -> str:
        """Último trecho do `type` (ex.: `sem-permissao`); vazio para `about:blank`."""
        return self.type.removeprefix(_PREFIXO_PROBLEMA) if self.type.startswith(_PREFIXO_PROBLEMA) else ""

    @property
    def tecnico(self) -> bool:
        """True para 5xx e falta de conexão: a tela mostra o código para suporte."""
        return self.status == 0 or self.status >= 500

    @property
    def codigo_suporte(self) -> str:
        """Os 8 primeiros caracteres do correlation_id, mostrados como "Código para suporte"."""
        return (self.correlation_id or "")[:8]

    @property
    def mensagem_amigavel(self) -> str:
        """Texto acionável para a pessoa (fluxos §7). Nunca mostra a permissão técnica."""
        if self.tipo_curto == "servico-indisponivel":  # antes de `tecnico`: é um 503
            if self.caminho.startswith(_PREFIXO_AUTH):
                return _MENSAGEM_INDISPONIVEL_AUTH
            return _MENSAGEM_INDISPONIVEL
        if self.tecnico:
            return _MENSAGEM_TECNICA
        if self.tipo_curto == "segregacao-de-funcoes":
            return self.detail or _MENSAGEM_SEGREGACAO
        if self.tipo_curto in _MENSAGENS_POR_TIPO:
            return _MENSAGENS_POR_TIPO[self.tipo_curto]
        if self.status == 429:
            espera = f" em {self.retry_after} segundos" if self.retry_after else " em instantes"
            return f"Muitas tentativas seguidas. Tente de novo{espera}."
        if self.status in _MENSAGENS_POR_STATUS:
            return _MENSAGENS_POR_STATUS[self.status]
        return self.detail or _MENSAGEM_TECNICA

    @classmethod
    def de_problema(
        cls,
        status: int,
        corpo: Mapping[str, Any] | None,
        correlation_id: str | None = None,
        retry_after: int | None = None,
        caminho: str = "",
    ) -> ErroApi:
        """Monta o erro a partir do corpo `problem+json` (ou sem corpo, como o 413 da Vercel)."""
        dados = dict(corpo or {})
        conhecidos = {"type", "title", "status", "detail", "correlation_id", "erros"}
        return cls(
            status=int(dados.get("status") or status),
            type=str(dados.get("type") or "about:blank"),
            title=str(dados.get("title") or ""),
            detail=str(dados.get("detail") or ""),
            correlation_id=str(dados.get("correlation_id") or correlation_id or "") or None,
            erros=[e for e in dados.get("erros") or [] if isinstance(e, dict)],
            retry_after=retry_after,
            extras={k: v for k, v in dados.items() if k not in conhecidos},
            caminho=caminho,
        )

    @classmethod
    def de_resposta(cls, resposta: httpx.Response, correlation_id_enviado: str | None = None) -> ErroApi:
        """Converte uma resposta HTTP de erro. Corpo que não é JSON vira só status + correlation_id."""
        try:
            corpo = resposta.json()
        except ValueError:
            corpo = None
        if not isinstance(corpo, dict):
            corpo = None
        retry = resposta.headers.get("Retry-After")
        return cls.de_problema(
            resposta.status_code,
            corpo,
            correlation_id=resposta.headers.get("X-Correlation-ID") or correlation_id_enviado,
            retry_after=int(retry) if retry and retry.isdigit() else None,
            caminho=resposta.request.url.path,
        )


# ------------------------------------------------------------------ interface comum
class ClienteApi(Protocol):
    """Operações que a web usa. Nomes seguem o `operationId` do contrato."""

    #: A API responde `PUT /v1/revisao/{protocolo}/atribuicao`? Sem isso, a fila esconde
    #: "Atribuir a mim" e "Só as minhas" (#68).
    atribuicao_disponivel: bool
    #: Capacidades da mesa (#69) que a API real ainda não tem (fora do MVP, docstring de
    #: `src/seplag_ia/api/revisao.py`). Sem `diff_disponivel` a web calcula o diff a partir das
    #: duas versões (apresentação); sem as outras, o controle some.
    diff_disponivel: bool
    reprocessamento_disponivel: bool
    cpf_completo_disponivel: bool

    def auth_eu(self) -> UsuarioSessao:
        """`GET /v1/auth/eu` (`conta:propria`): dados, papéis e permissões da sessão."""
        ...

    def sair(self) -> None:
        """`POST /v1/auth/logout` (`conta:propria`): encerra a sessão atual."""
        ...

    def listar_servicos(self) -> list[Servico]:
        """`GET /v1/servicos` (`publico`): catálogo de serviços ativos."""
        ...

    def catalogo_termos_vigentes(self) -> list[TermoVigente]:
        """`GET /v1/termos/vigentes` (`publico`): versão e texto/endereço dos dois documentos LGPD."""
        ...

    # -- entrada (S02–S07). Rotas públicas: sem token e sem renovação no 401.
    def auth_cadastrar(
        self, nome: str, cpf: str, email: str, senha: str, aceite_termos: AceiteTermos
    ) -> DesafioCodigo:
        """`POST /v1/auth/cadastro` (`publico`): 202 sempre, exista ou não a conta (sem enumeração)."""
        ...

    def auth_confirmar_email(self, desafio_id: str, codigo: str) -> None:
        """`POST /v1/auth/confirmar-email` (`publico`): 204 ativa a conta; 401 código errado ou vencido."""
        ...

    def auth_reenviar_codigo(self, desafio_id: str) -> DesafioCodigo:
        """`POST /v1/auth/codigo/reenvio` (`publico`): 202 sempre; 429 antes de 60 s."""
        ...

    def auth_login(self, login: str, senha: str) -> LoginResposta:
        """`POST /v1/auth/login` (`publico`): etapa 2fa ou concluido; 401 genérico; 429 bloqueio."""
        ...

    def auth_verificar_2fa(self, desafio_id: str, codigo: str) -> Tokens:
        """`POST /v1/auth/2fa` (`publico`): tokens da sessão; 401 código errado."""
        ...

    def auth_iniciar_recuperacao_senha(self, login: str) -> DesafioCodigo:
        """`POST /v1/auth/senha/recuperacao` (`publico`): 202 sempre (sem enumeração)."""
        ...

    def auth_redefinir_senha(self, desafio_id: str, codigo: str, nova_senha: str) -> None:
        """`POST /v1/auth/senha/redefinicao` (`publico`): 204 e todas as sessões encerradas."""
        ...

    def titular_listar_consentimentos(self) -> list[Consentimento]:
        """`GET /v1/meus-dados/consentimentos` (`conta:propria`)."""
        ...

    def titular_aceitar_termos(self, aceite: AceiteTermos) -> list[Consentimento]:
        """`POST /v1/meus-dados/consentimentos` (`conta:propria`): 201; 409 se a versão não é a vigente."""
        ...

    # -- solicitações e anexos (`solicitacao:propria`). Nunca `/v1/revisao/*` (RF19).
    def solicitacoes_listar_minhas(
        self, situacoes: list[str] | None = None, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaSolicitacoes:
        """`GET /v1/solicitacoes`: só as do usuário, `criada_em` desc; filtro só com `SituacaoPublica`."""
        ...

    def solicitacoes_criar(self, entrada: SolicitacaoEntrada, chave_idempotencia: str) -> SolicitacaoDetalhe:
        """`POST /v1/solicitacoes` com `Idempotency-Key`: 201 (ou 200 repetido); 422 descrição curta."""
        ...

    def solicitacoes_obter(self, protocolo: str) -> SolicitacaoDetalhe:
        """`GET /v1/solicitacoes/{protocolo}`: 404 para protocolo de outra pessoa (não revela existência)."""
        ...

    def solicitacoes_complementar(
        self, protocolo: str, entrada: ComplementacaoEntrada, chave_idempotencia: str
    ) -> SolicitacaoDetalhe:
        """`POST .../complementacao` com `Idempotency-Key`: 409 fora de `aguardando_complementacao`."""
        ...

    def solicitacoes_cancelar(self, protocolo: str, motivo: str | None = None) -> SolicitacaoDetalhe:
        """`POST .../cancelamento`: só de `recebida` ou `aguardando_complementacao`; senão 409."""
        ...

    def anexos_enviar(self, nome_arquivo: str, conteudo: bytes, tipo: str) -> Anexo:
        """`POST /v1/anexos` (multipart): 413 acima de 4 MB; 422 `tipo-arquivo-nao-permitido`."""
        ...

    def anexos_excluir(self, anexo_id: str) -> None:
        """`DELETE /v1/anexos/{anexo_id}`: 409 se o anexo já está numa solicitação."""
        ...

    def anexos_baixar(self, anexo_id: str) -> bytes:
        """`GET /v1/anexos/{anexo_id}/conteudo`: o arquivo original."""
        ...

    def dashboard_resumo(
        self,
        inicio: date | None = None,
        fim: date | None = None,
        servicos: Sequence[str] = (),
        situacoes: Sequence[str] = (),
    ) -> ResumoDashboard:
        """`GET /v1/dashboard/resumo` (`dashboard:ver`): indicadores com numerador e denominador."""
        ...

    def dashboard_visualizacao(
        self,
        codigo: str,
        inicio: date | None = None,
        fim: date | None = None,
        servicos: Sequence[str] = (),
        situacoes: Sequence[str] = (),
    ) -> Visualizacao:
        """`GET /v1/dashboard/visualizacoes/{codigo}` (`dashboard:ver`): G1–G6 ou T1–T6."""
        ...

    # -- revisão (equipe SEPLAG; RF20, RN04)
    def revisao_fila(
        self,
        situacoes: list[str] | None = None,
        servicos: list[str] | None = None,
        sla: str | None = None,
        atribuidas_a_mim: bool = False,
        pagina: int = 1,
        por_pagina: int = 20,
    ) -> PaginaFila:
        """`GET /v1/revisao/fila` (`fila:ver`): ordem `prazo_sla` asc; solicitante sempre mascarado."""
        ...

    def revisao_atribuir(self, protocolo: str) -> ItemFila:
        """`PUT /v1/revisao/{protocolo}/atribuicao` sem corpo (= a mim; `minuta:editar`); 404 se não há."""
        ...

    def revisao_detalhe(self, protocolo: str) -> ItemRevisao:
        """`GET /v1/revisao/{protocolo}` (`fila:ver`): mesa de revisão; 404 se não existe."""
        ...

    def revisao_obter_versao(self, protocolo: str, versao: int) -> dict[str, Any]:
        """`GET .../versoes/{versao}` (`fila:ver`): DicionarioResposta da versão; 404 se não existe."""
        ...

    def revisao_criar_versao(self, protocolo: str, edicao: EdicaoMinuta) -> ItemRevisao:
        """`POST .../versoes` (`minuta:editar`): 201 com a mesa; 409 versão desatualizada ou situação."""
        ...

    def revisao_diff(self, protocolo: str, de: int, para: int) -> Diff:
        """`GET .../diff?de=&para=` (`fila:ver`). Só com `diff_disponivel`."""
        ...

    def revisao_decidir(
        self, protocolo: str, decisao: Decisao, versao: int, justificativa: str | None = None
    ) -> DecisaoResultado:
        """`POST .../decisao` (`minuta:aprovar`): 403 segregação, 409 versão/transição, 422 justificativa."""
        ...

    def revisao_pedir_complementacao(
        self, protocolo: str, versao: int, pendencias: list[PendenciaPedida], mensagem: str | None = None
    ) -> DecisaoResultado:
        """`POST .../complementacao` (`minuta:editar`): só em `aguardando_revisao`; senão 409."""
        ...

    def revisao_reprocessar(self, protocolo: str, orientacao: str | None = None) -> DecisaoResultado:
        """`POST .../reprocessamento` (`minuta:editar`), 202. Só com `reprocessamento_disponivel`."""
        ...

    def revisao_ver_cpf(self, protocolo: str, motivo: str) -> str:
        """`POST .../solicitante/cpf` (`cpf:ver_completo`): o CPF completo (nunca guardado na sessão)."""
        ...

    # -- conversas e mensagens (`chat:usar`, S08–S12). Conversa de outra pessoa → 404.
    def conversas_listar(
        self, arquivadas: bool = False, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaConversas:
        """`GET /v1/conversas`: fixadas primeiro, depois `atualizada_em` desc."""
        ...

    def conversas_criar(self, tags: list[str] | None = None, titulo: str | None = None) -> Conversa:
        """`POST /v1/conversas` (201). Sem `titulo`, a API gera um a partir da 1ª mensagem."""
        ...

    def conversas_obter(self, conversa_id: str) -> Conversa:
        """`GET /v1/conversas/{conversa_id}`."""
        ...

    def conversas_atualizar(self, conversa_id: str, mudancas: Mapping[str, Any]) -> Conversa:
        """`PATCH /v1/conversas/{conversa_id}`: `titulo`, `fixada`, `arquivada` e/ou `tags`."""
        ...

    def conversas_excluir(self, conversa_id: str) -> None:
        """`DELETE /v1/conversas/{conversa_id}` (204): apaga a conversa e as mensagens."""
        ...

    def mensagens_listar(self, conversa_id: str, pagina: int = 1, por_pagina: int = 100) -> PaginaMensagens:
        """`GET /v1/conversas/{conversa_id}/mensagens` em ordem cronológica."""
        ...

    def mensagens_enviar(self, conversa_id: str, entrada: MensagemEntrada) -> Iterator[EventoChat]:
        """`POST .../mensagens` com `Accept: text/event-stream`: eventos `inicio`, `delta`…,
        `citacoes`, `fim` (ou `erro` no meio). Erro HTTP sobe como `ErroApi` ao ler o 1º evento."""
        ...

    def mensagens_registrar_feedback(self, conversa_id: str, mensagem_id: str, feedback: Feedback) -> None:
        """`PUT .../mensagens/{mensagem_id}/feedback` (204, idempotente: substitui o anterior)."""
        ...

    def relatorios_listar(
        self, situacao: str | None = None, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaRelatorios:
        """`GET /v1/relatorios` (`relatorio:gerar`), do mais novo para o mais antigo."""
        ...

    def relatorios_gerar(self, filtros: FiltrosIndicadores, chave_idempotencia: str) -> Relatorio:
        """`POST /v1/relatorios` com `Idempotency-Key`: snapshot + minuta da IA em aguardando revisão."""
        ...

    def relatorios_obter(self, relatorio_id: str) -> Relatorio:
        """`GET /v1/relatorios/{id}`: versão atual, snapshot, alertas e última revisão."""
        ...

    def relatorios_versoes(self, relatorio_id: str) -> list[VersaoRelatorio]:
        """`GET /v1/relatorios/{id}/versoes`."""
        ...

    def relatorios_editar(self, relatorio_id: str, versao_base: int, texto_markdown: str) -> Relatorio:
        """`POST /v1/relatorios/{id}/versoes`: nova versão humana (409 `versao-desatualizada`)."""
        ...

    def relatorios_diff(self, relatorio_id: str, de: int, para: int) -> DiffRelatorio:
        """`GET /v1/relatorios/{id}/diff?de=&para=`."""
        ...

    def relatorios_decidir(
        self, relatorio_id: str, decisao: str, versao: int, justificativa: str | None = None
    ) -> Relatorio:
        """`POST /v1/relatorios/{id}/decisao` (`relatorio:aprovar`). Quem decide é a pessoa."""
        ...

    def relatorios_regerar(self, relatorio_id: str) -> Relatorio:
        """`POST /v1/relatorios/{id}/regeracao` (de reprovado ou em correção)."""
        ...

    def relatorios_exportar(self, relatorio_id: str, formato: str = "md") -> bytes:
        """`GET /v1/relatorios/{id}/exportacao?formato=`: só o aprovado (409); bytes do arquivo."""
        ...


ObterTokens = Callable[[], Tokens | None]
GuardarTokens = Callable[[Tokens | None], None]
AoRegistrarCorrelacao = Callable[[str], None]

# Respostas do refresh que encerram a sessão (refresh inválido, expirado, reusado ou corpo recusado).
# Qualquer outra (429, 503 `servico-indisponivel`, 5xx, sem conexão) é passageira: os tokens ficam.
STATUS_REFRESH_DEFINITIVO = frozenset({400, 401, 422})
_CHAVES_TOKENS = frozenset(Tokens.__annotations__)


def _tokens_validos(dados: Any) -> bool:
    """True se `dados` tem todas as chaves do schema `Tokens`, com os tokens em texto não vazio."""
    return (
        isinstance(dados, dict)
        and _CHAVES_TOKENS.issubset(dados)
        and all(isinstance(dados[c], str) and dados[c] for c in ("access_token", "refresh_token"))
    )


_PADRAO_PROTOCOLO = re.compile(r"^SEPLAG-\d{4}-\d{6}$")


def protocolo_valido(protocolo: str | None) -> bool:
    """True se o texto segue o schema `Protocolo` (`SEPLAG-AAAA-NNNNNN`)."""
    return bool(protocolo) and _PADRAO_PROTOCOLO.fullmatch(protocolo or "") is not None


def _protocolo(protocolo: str) -> str:
    """Protocolo que vai no caminho da URL: só no formato do contrato (nada de `../` vindo da URL)."""
    if not protocolo_valido(protocolo):
        raise ValueError("Protocolo fora do formato SEPLAG-AAAA-NNNNNN.")
    return protocolo


def _versao(valor: int) -> int:
    """Número de versão que vai no caminho ou na query: inteiro ≥ 1 (schema `Versao`)."""
    if isinstance(valor, bool) or not isinstance(valor, int) or valor < 1:
        raise ValueError("Versão inválida.")
    return valor


def _codigo_visualizacao(codigo: str) -> str:
    """Só G1–G6 e T1–T6 entram no caminho (nada de texto livre na URL)."""
    if codigo not in CODIGOS_GRAFICOS + CODIGOS_TABELAS:
        raise ValueError(f"Visualização desconhecida: {codigo!r}")
    return codigo


def _uuid(valor: str) -> str:
    """Id de anexo que vai no caminho da URL: só UUID."""
    return str(uuid.UUID(valor))


def _uuid_caminho(valor: str) -> str:
    """Id de conversa ou mensagem que vai no caminho da URL: só UUID (nada de `../` vindo da URL)."""
    return _uuid(valor)


def ler_eventos_sse(linhas: Iterable[str]) -> Iterator[EventoChat]:
    """Eventos `EventoChat` de um fluxo SSE (`text/event-stream`), na ordem em que chegam.

    Cada evento termina numa linha vazia; as linhas `data:` dele são juntadas e lidas como JSON. O
    tipo vem do campo `tipo` do JSON, que o contrato garante igual ao `event:` (a linha `event:` e os
    comentários `:` são ignorados). JSON inválido ou sem `tipo` conhecido é descartado com aviso no
    log (sem o conteúdo, que pode ter texto da pessoa).
    """
    dados: list[str] = []

    def evento() -> Iterator[EventoChat]:
        if not dados:
            return
        bruto = "\n".join(dados)
        dados.clear()
        try:
            lido = json.loads(bruto)
        except ValueError:
            logger.warning("chat_evento_invalido", extra={"motivo": "json"})
            return
        if isinstance(lido, dict) and lido.get("tipo") in TIPOS_EVENTO_CHAT:
            yield lido
        else:
            logger.warning("chat_evento_invalido", extra={"motivo": "tipo"})

    for linha in linhas:
        linha = linha.rstrip("\r")
        if not linha:
            yield from evento()
        elif linha.startswith("data:"):
            dados.append(linha[5:].removeprefix(" "))
    yield from evento()


# ------------------------------------------------------------------ cliente HTTP real
class ClienteHttp:
    """Cliente da API real com `httpx`.

    O cliente NÃO guarda cópia dos tokens: `obter_tokens()` lê o `st.session_state` a cada chamada
    e `guardar_tokens(novos | None)` grava lá. Assim, vários clientes da mesma sessão enxergam
    sempre o par de tokens mais recente.

    Em 401, renova uma vez com `POST /v1/auth/refresh`, dentro de `trava` (um `threading.Lock` POR
    SESSÃO, dado por `componentes/sessao.py`). O refresh token é de uso único e a API revoga a
    sessão inteira se ele for reusado (RNF-SEG-04), então:

    - já dentro da trava, se o refresh guardado não é mais o que esta chamada usou, outro cliente
      já renovou: usa os tokens novos e repete a chamada, sem novo POST de refresh;
    - 200 com todas as chaves de `Tokens`: guarda e repete a chamada;
    - 400, 401, 422 ou 200 sem as chaves de `Tokens`: encerra a sessão (`guardar_tokens(None)`) e
      levanta o 401 original;
    - 429, 503, outros 5xx e falta de conexão: levanta o `ErroApi` do refresh e MANTÉM os tokens.

    `ao_registrar_correlacao` recebe o correlation_id de cada chamada, para a tela mostrar o
    "código para suporte". `transporte` serve aos testes (`httpx.MockTransport`).
    """

    # A API real ainda não implementa a atribuição: ficou fora do MVP (docstring de
    # `src/seplag_ia/api/revisao.py`). Decisão da Maria Luiza na #68: esconder o botão.
    atribuicao_disponivel = False
    # Idem na #69 (mesma decisão): diff (a web calcula) e CPF completo. O reprocessamento existe
    # desde a #256 (sem `orientacao`, que dá 422) e a web mostra os botões (#257).
    diff_disponivel = False
    reprocessamento_disponivel = True
    cpf_completo_disponivel = False

    def __init__(
        self,
        url_base: str = URL_PADRAO,
        obter_tokens: ObterTokens | None = None,
        *,
        guardar_tokens: GuardarTokens | None = None,
        trava: threading.Lock | None = None,
        ao_registrar_correlacao: AoRegistrarCorrelacao | None = None,
        timeout: httpx.Timeout = TIMEOUT_PADRAO,
        transporte: httpx.BaseTransport | None = None,
    ) -> None:
        self._url_base = url_base.rstrip("/")
        self._obter_tokens: ObterTokens = obter_tokens or (lambda: None)
        self._guardar_tokens = guardar_tokens
        self._trava = trava or threading.Lock()
        self._ao_registrar_correlacao = ao_registrar_correlacao
        self._timeout = timeout
        self._transporte = transporte

    # -- infraestrutura
    def _enviar(
        self,
        metodo: str,
        caminho: str,
        *,
        params: Mapping[str, Any] | None,
        corpo: Any,
        tokens: Tokens | None,
        extras: Mapping[str, str] | None = None,
        arquivos: Mapping[str, tuple[str, bytes, str]] | None = None,
        timeout: httpx.Timeout | None = None,
    ) -> tuple[httpx.Response, str]:
        correlation_id = str(uuid.uuid4())
        cabecalhos = {"X-Correlation-ID": correlation_id, "Accept": "application/json", **(extras or {})}
        if tokens:
            cabecalhos["Authorization"] = f"Bearer {tokens['access_token']}"
        try:
            with httpx.Client(
                base_url=self._url_base, timeout=timeout or self._timeout, transport=self._transporte
            ) as http:
                resposta = http.request(
                    metodo,
                    caminho,
                    params=params,
                    json=None if arquivos else corpo,
                    files=arquivos,
                    headers=cabecalhos,
                )
        except httpx.HTTPError as erro:
            logger.warning(
                "api_sem_resposta",
                extra={"metodo": metodo, "caminho": caminho, "correlation_id": correlation_id},
            )
            self._registrar(correlation_id)
            raise ErroApi(
                0, title="Sem conexão com o servidor", correlation_id=correlation_id, caminho=caminho
            ) from erro
        recebido = resposta.headers.get("X-Correlation-ID") or correlation_id
        self._registrar(recebido)
        logger.info(
            "api_chamada",
            extra={
                "metodo": metodo,
                "caminho": caminho,
                "status": resposta.status_code,
                "correlation_id": recebido,
            },
        )
        return resposta, correlation_id

    def _registrar(self, correlation_id: str) -> None:
        if self._ao_registrar_correlacao:
            self._ao_registrar_correlacao(correlation_id)

    def _encerrar_sessao(self) -> None:
        if self._guardar_tokens:
            self._guardar_tokens(None)

    def _renovar(self, usados: Tokens) -> bool:
        """Renova os tokens (serializado). True = há tokens novos para repetir a chamada.

        False = sessão encerrada. Falha passageira levanta `ErroApi` e mantém os tokens.
        """
        with self._trava:
            atuais = self._obter_tokens()
            if not atuais:
                return False
            if atuais["refresh_token"] != usados["refresh_token"]:
                return True  # outro cliente da sessão já renovou
            resposta, enviado = self._enviar(
                "POST",
                "/v1/auth/refresh",
                params=None,
                corpo={"refresh_token": atuais["refresh_token"]},
                tokens=None,
            )
            if resposta.status_code == 200:
                try:
                    novos = resposta.json()
                except ValueError:
                    novos = None
                if _tokens_validos(novos):
                    if self._guardar_tokens:
                        self._guardar_tokens(novos)
                    return True
                logger.warning("api_refresh_resposta_invalida", extra={"correlation_id": enviado})
                self._encerrar_sessao()
                return False
            if resposta.status_code in STATUS_REFRESH_DEFINITIVO:
                self._encerrar_sessao()
                return False
            raise ErroApi.de_resposta(resposta, enviado)

    def _requisitar(
        self,
        metodo: str,
        caminho: str,
        *,
        params: Mapping[str, Any] | None = None,
        corpo: Any = None,
        autenticado: bool = True,
        cabecalhos: Mapping[str, str] | None = None,
        arquivos: Mapping[str, tuple[str, bytes, str]] | None = None,
        bruto: bool = False,
        timeout: httpx.Timeout | None = None,
    ) -> Any:
        """Faz a chamada e devolve o JSON (ou None em 204). Erro HTTP vira `ErroApi`.

        `cabecalhos` vai junto (ex.: `Idempotency-Key`, a MESMA na repetição depois do refresh);
        `arquivos` manda `multipart/form-data`; `bruto=True` devolve os bytes da resposta (download);
        `timeout` troca o limite padrão só nesta chamada (ex.: `TIMEOUT_RELATORIO`).
        """
        tokens = self._obter_tokens() if autenticado else None
        extras = {**(cabecalhos or {}), **({"Accept": "*/*"} if bruto else {})}
        envio = {"params": params, "corpo": corpo, "extras": extras, "arquivos": arquivos, "timeout": timeout}
        resposta, enviado = self._enviar(metodo, caminho, tokens=tokens, **envio)
        if resposta.status_code == 401 and tokens and self._renovar(tokens):
            resposta, enviado = self._enviar(metodo, caminho, tokens=self._obter_tokens(), **envio)
        if resposta.status_code >= 400:
            raise ErroApi.de_resposta(resposta, enviado)
        if bruto:
            return resposta.content
        if resposta.status_code == 204 or not resposta.content:
            return None
        return resposta.json()

    # -- operações
    def auth_eu(self) -> UsuarioSessao:
        """`GET /v1/auth/eu`."""
        return self._requisitar("GET", "/v1/auth/eu")

    def sair(self) -> None:
        """`POST /v1/auth/logout`. A web descarta os tokens mesmo se a chamada falhar."""
        self._requisitar("POST", "/v1/auth/logout")

    def listar_servicos(self) -> list[Servico]:
        """`GET /v1/servicos` (público, sem token)."""
        return self._requisitar("GET", "/v1/servicos", autenticado=False)

    def catalogo_termos_vigentes(self) -> list[TermoVigente]:
        """`GET /v1/termos/vigentes` (público, sem token)."""
        return self._requisitar("GET", "/v1/termos/vigentes", autenticado=False)

    # -- entrada (rotas públicas: `autenticado=False`, então um 401 não tenta renovar token)
    def _publica(self, caminho: str, corpo: Mapping[str, Any]) -> Any:
        return self._requisitar("POST", caminho, corpo=dict(corpo), autenticado=False)

    def auth_cadastrar(
        self, nome: str, cpf: str, email: str, senha: str, aceite_termos: AceiteTermos
    ) -> DesafioCodigo:
        """`POST /v1/auth/cadastro`."""
        corpo = {"nome": nome, "cpf": cpf, "email": email, "senha": senha, "aceite_termos": aceite_termos}
        return self._publica("/v1/auth/cadastro", corpo)

    def auth_confirmar_email(self, desafio_id: str, codigo: str) -> None:
        """`POST /v1/auth/confirmar-email`."""
        self._publica("/v1/auth/confirmar-email", {"desafio_id": desafio_id, "codigo": codigo})

    def auth_reenviar_codigo(self, desafio_id: str) -> DesafioCodigo:
        """`POST /v1/auth/codigo/reenvio`."""
        return self._publica("/v1/auth/codigo/reenvio", {"desafio_id": desafio_id})

    def auth_login(self, login: str, senha: str) -> LoginResposta:
        """`POST /v1/auth/login`."""
        return self._publica("/v1/auth/login", {"login": login, "senha": senha})

    def auth_verificar_2fa(self, desafio_id: str, codigo: str) -> Tokens:
        """`POST /v1/auth/2fa`."""
        return self._publica("/v1/auth/2fa", {"desafio_id": desafio_id, "codigo": codigo})

    def auth_iniciar_recuperacao_senha(self, login: str) -> DesafioCodigo:
        """`POST /v1/auth/senha/recuperacao`."""
        return self._publica("/v1/auth/senha/recuperacao", {"login": login})

    def auth_redefinir_senha(self, desafio_id: str, codigo: str, nova_senha: str) -> None:
        """`POST /v1/auth/senha/redefinicao`."""
        corpo = {"desafio_id": desafio_id, "codigo": codigo, "nova_senha": nova_senha}
        self._publica("/v1/auth/senha/redefinicao", corpo)

    def titular_listar_consentimentos(self) -> list[Consentimento]:
        """`GET /v1/meus-dados/consentimentos`."""
        return self._requisitar("GET", "/v1/meus-dados/consentimentos")

    def titular_aceitar_termos(self, aceite: AceiteTermos) -> list[Consentimento]:
        """`POST /v1/meus-dados/consentimentos`."""
        return self._requisitar("POST", "/v1/meus-dados/consentimentos", corpo=dict(aceite))

    # -- solicitações e anexos
    def solicitacoes_listar_minhas(
        self, situacoes: list[str] | None = None, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaSolicitacoes:
        """`GET /v1/solicitacoes` (`situacao` repetido: `style: form`, `explode: true`)."""
        params: dict[str, Any] = {"pagina": pagina, "por_pagina": por_pagina}
        if situacoes:
            params["situacao"] = list(situacoes)
        return self._requisitar("GET", "/v1/solicitacoes", params=params)

    def solicitacoes_criar(self, entrada: SolicitacaoEntrada, chave_idempotencia: str) -> SolicitacaoDetalhe:
        """`POST /v1/solicitacoes` com `Idempotency-Key`."""
        cabecalhos = {"Idempotency-Key": chave_idempotencia}
        return self._requisitar("POST", "/v1/solicitacoes", corpo=dict(entrada), cabecalhos=cabecalhos)

    def solicitacoes_obter(self, protocolo: str) -> SolicitacaoDetalhe:
        """`GET /v1/solicitacoes/{protocolo}`."""
        return self._requisitar("GET", f"/v1/solicitacoes/{_protocolo(protocolo)}")

    def solicitacoes_complementar(
        self, protocolo: str, entrada: ComplementacaoEntrada, chave_idempotencia: str
    ) -> SolicitacaoDetalhe:
        """`POST /v1/solicitacoes/{protocolo}/complementacao` com `Idempotency-Key`."""
        return self._requisitar(
            "POST",
            f"/v1/solicitacoes/{_protocolo(protocolo)}/complementacao",
            corpo=dict(entrada),
            cabecalhos={"Idempotency-Key": chave_idempotencia},
        )

    def solicitacoes_cancelar(self, protocolo: str, motivo: str | None = None) -> SolicitacaoDetalhe:
        """`POST /v1/solicitacoes/{protocolo}/cancelamento` (corpo opcional com `motivo`)."""
        corpo = {"motivo": motivo} if motivo else {}
        return self._requisitar("POST", f"/v1/solicitacoes/{_protocolo(protocolo)}/cancelamento", corpo=corpo)

    def anexos_enviar(self, nome_arquivo: str, conteudo: bytes, tipo: str) -> Anexo:
        """`POST /v1/anexos` (`multipart/form-data`, campo `arquivo`)."""
        return self._requisitar("POST", "/v1/anexos", arquivos={"arquivo": (nome_arquivo, conteudo, tipo)})

    def anexos_excluir(self, anexo_id: str) -> None:
        """`DELETE /v1/anexos/{anexo_id}`."""
        self._requisitar("DELETE", f"/v1/anexos/{_uuid(anexo_id)}")

    def anexos_baixar(self, anexo_id: str) -> bytes:
        """`GET /v1/anexos/{anexo_id}/conteudo` (bytes do arquivo original)."""
        return self._requisitar("GET", f"/v1/anexos/{_uuid(anexo_id)}/conteudo", bruto=True)

    def dashboard_resumo(
        self,
        inicio: date | None = None,
        fim: date | None = None,
        servicos: Sequence[str] = (),
        situacoes: Sequence[str] = (),
    ) -> ResumoDashboard:
        """`GET /v1/dashboard/resumo` com os filtros globais."""
        params = parametros_dashboard(inicio, fim, servicos, situacoes)
        return self._requisitar("GET", "/v1/dashboard/resumo", params=params)

    def dashboard_visualizacao(
        self,
        codigo: str,
        inicio: date | None = None,
        fim: date | None = None,
        servicos: Sequence[str] = (),
        situacoes: Sequence[str] = (),
    ) -> Visualizacao:
        """`GET /v1/dashboard/visualizacoes/{codigo}`. `ValueError` para código fora de G1–G6/T1–T6."""
        params = parametros_dashboard(inicio, fim, servicos, situacoes)
        return self._requisitar(
            "GET", f"/v1/dashboard/visualizacoes/{_codigo_visualizacao(codigo)}", params=params
        )

    # -- revisão
    def revisao_fila(
        self,
        situacoes: list[str] | None = None,
        servicos: list[str] | None = None,
        sla: str | None = None,
        atribuidas_a_mim: bool = False,
        pagina: int = 1,
        por_pagina: int = 20,
    ) -> PaginaFila:
        """`GET /v1/revisao/fila` (`situacao` e `servico` repetidos: `style: form`, `explode: true`)."""
        params: dict[str, Any] = {"pagina": pagina, "por_pagina": por_pagina}
        if situacoes:
            params["situacao"] = list(situacoes)
        if servicos:
            params["servico"] = list(servicos)
        if sla:
            params["sla"] = sla
        if atribuidas_a_mim:
            params["atribuidas_a_mim"] = "true"
        return self._requisitar("GET", "/v1/revisao/fila", params=params)

    def revisao_atribuir(self, protocolo: str) -> ItemFila:
        """`PUT /v1/revisao/{protocolo}/atribuicao` sem corpo (atribui a quem chama)."""
        return self._requisitar("PUT", f"/v1/revisao/{_protocolo(protocolo)}/atribuicao")

    def revisao_detalhe(self, protocolo: str) -> ItemRevisao:
        """`GET /v1/revisao/{protocolo}`."""
        return self._requisitar("GET", f"/v1/revisao/{_protocolo(protocolo)}")

    def revisao_obter_versao(self, protocolo: str, versao: int) -> dict[str, Any]:
        """`GET /v1/revisao/{protocolo}/versoes/{versao}`."""
        return self._requisitar("GET", f"/v1/revisao/{_protocolo(protocolo)}/versoes/{_versao(versao)}")

    def revisao_criar_versao(self, protocolo: str, edicao: EdicaoMinuta) -> ItemRevisao:
        """`POST /v1/revisao/{protocolo}/versoes`."""
        return self._requisitar("POST", f"/v1/revisao/{_protocolo(protocolo)}/versoes", corpo=dict(edicao))

    def revisao_diff(self, protocolo: str, de: int, para: int) -> Diff:
        """`GET /v1/revisao/{protocolo}/diff?de=&para=`."""
        params = {"de": _versao(de), "para": _versao(para)}
        return self._requisitar("GET", f"/v1/revisao/{_protocolo(protocolo)}/diff", params=params)

    def revisao_decidir(
        self, protocolo: str, decisao: Decisao, versao: int, justificativa: str | None = None
    ) -> DecisaoResultado:
        """`POST /v1/revisao/{protocolo}/decisao` (`DecisaoEntrada`)."""
        corpo: dict[str, Any] = {"decisao": decisao, "versao": versao}
        if justificativa:
            corpo["justificativa"] = justificativa
        return self._requisitar("POST", f"/v1/revisao/{_protocolo(protocolo)}/decisao", corpo=corpo)

    def revisao_pedir_complementacao(
        self, protocolo: str, versao: int, pendencias: list[PendenciaPedida], mensagem: str | None = None
    ) -> DecisaoResultado:
        """`POST /v1/revisao/{protocolo}/complementacao` (`PedidoComplementacao`)."""
        corpo: dict[str, Any] = {"versao": versao, "pendencias": [dict(p) for p in pendencias]}
        if mensagem:
            corpo["mensagem_ao_solicitante"] = mensagem
        return self._requisitar("POST", f"/v1/revisao/{_protocolo(protocolo)}/complementacao", corpo=corpo)

    def revisao_reprocessar(self, protocolo: str, orientacao: str | None = None) -> DecisaoResultado:
        """`POST /v1/revisao/{protocolo}/reprocessamento` (corpo opcional com `orientacao`)."""
        corpo = {"orientacao": orientacao} if orientacao else {}
        return self._requisitar("POST", f"/v1/revisao/{_protocolo(protocolo)}/reprocessamento", corpo=corpo)

    def revisao_ver_cpf(self, protocolo: str, motivo: str) -> str:
        """`POST /v1/revisao/{protocolo}/solicitante/cpf`. O CPF volta só para quem chamou."""
        caminho = f"/v1/revisao/{_protocolo(protocolo)}/solicitante/cpf"
        resposta = self._requisitar("POST", caminho, corpo={"motivo": motivo})
        cpf = resposta.get("cpf") if isinstance(resposta, Mapping) else None
        if not isinstance(cpf, str) or not cpf:
            # 200 fora do contrato: erro técnico (código para suporte), nunca KeyError na tela.
            raise ErroApi(502, title="Resposta fora do contrato", caminho=caminho)
        return cpf

    # -- conversas e mensagens (S08–S12, #66)
    def conversas_listar(
        self, arquivadas: bool = False, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaConversas:
        """`GET /v1/conversas`."""
        params = {"arquivadas": str(arquivadas).lower(), "pagina": pagina, "por_pagina": por_pagina}
        return self._requisitar("GET", "/v1/conversas", params=params)

    def conversas_criar(self, tags: list[str] | None = None, titulo: str | None = None) -> Conversa:
        """`POST /v1/conversas`."""
        corpo: dict[str, Any] = {"tags": list(tags or [])}
        if titulo:
            corpo["titulo"] = titulo
        return self._requisitar("POST", "/v1/conversas", corpo=corpo)

    def conversas_obter(self, conversa_id: str) -> Conversa:
        """`GET /v1/conversas/{conversa_id}`."""
        return self._requisitar("GET", f"/v1/conversas/{_uuid_caminho(conversa_id)}")

    def conversas_atualizar(self, conversa_id: str, mudancas: Mapping[str, Any]) -> Conversa:
        """`PATCH /v1/conversas/{conversa_id}`."""
        return self._requisitar("PATCH", f"/v1/conversas/{_uuid_caminho(conversa_id)}", corpo=dict(mudancas))

    def conversas_excluir(self, conversa_id: str) -> None:
        """`DELETE /v1/conversas/{conversa_id}`."""
        self._requisitar("DELETE", f"/v1/conversas/{_uuid_caminho(conversa_id)}")

    def mensagens_listar(self, conversa_id: str, pagina: int = 1, por_pagina: int = 100) -> PaginaMensagens:
        """`GET /v1/conversas/{conversa_id}/mensagens`."""
        params = {"pagina": pagina, "por_pagina": por_pagina}
        return self._requisitar("GET", f"/v1/conversas/{_uuid_caminho(conversa_id)}/mensagens", params=params)

    def mensagens_enviar(self, conversa_id: str, entrada: MensagemEntrada) -> Iterator[EventoChat]:
        """`POST .../mensagens` com `Accept: text/event-stream` (SSE do contrato).

        Gerador: a chamada acontece no 1º `next()`. Erro HTTP (antes do fluxo) vira `ErroApi`, com a
        mesma renovação de token do `_requisitar` (uma vez, no 401). Queda da conexão no meio do
        fluxo também vira `ErroApi` (status 0); o texto que já chegou fica com quem leu os eventos.
        """
        caminho = f"/v1/conversas/{_uuid_caminho(conversa_id)}/mensagens"
        return self._fluxo_sse(caminho, dict(entrada))

    def _fluxo_sse(self, caminho: str, corpo: Mapping[str, Any]) -> Iterator[EventoChat]:
        tokens = self._obter_tokens()
        renovou = False
        while True:
            correlation_id = str(uuid.uuid4())
            cabecalhos = {"X-Correlation-ID": correlation_id, "Accept": "text/event-stream"}
            if tokens:
                cabecalhos["Authorization"] = f"Bearer {tokens['access_token']}"
            erro_401: ErroApi | None = None
            try:
                with (
                    httpx.Client(
                        base_url=self._url_base, timeout=TIMEOUT_CHAT, transport=self._transporte
                    ) as http,
                    http.stream("POST", caminho, json=dict(corpo), headers=cabecalhos) as resposta,
                ):
                    recebido = resposta.headers.get("X-Correlation-ID") or correlation_id
                    self._registrar(recebido)
                    logger.info(
                        "api_chamada",
                        extra={
                            "metodo": "POST",
                            "caminho": caminho,
                            "status": resposta.status_code,
                            "correlation_id": recebido,
                        },
                    )
                    if resposta.status_code >= 400:
                        resposta.read()
                        erro = ErroApi.de_resposta(resposta, correlation_id)
                        if resposta.status_code != 401 or not tokens or renovou:
                            raise erro
                        erro_401 = erro
                    else:
                        yield from ler_eventos_sse(resposta.iter_lines())
                        return
            except httpx.HTTPError as falha:
                logger.warning(
                    "api_sem_resposta",
                    extra={"metodo": "POST", "caminho": caminho, "correlation_id": correlation_id},
                )
                self._registrar(correlation_id)
                raise ErroApi(
                    0, title="Sem conexão com o servidor", correlation_id=correlation_id, caminho=caminho
                ) from falha
            assert erro_401 is not None  # só chega aqui no 401 que ainda pode renovar
            if not tokens or not self._renovar(tokens):
                raise erro_401
            renovou = True
            tokens = self._obter_tokens()

    def mensagens_registrar_feedback(self, conversa_id: str, mensagem_id: str, feedback: Feedback) -> None:
        """`PUT .../mensagens/{mensagem_id}/feedback`."""
        caminho = (
            f"/v1/conversas/{_uuid_caminho(conversa_id)}/mensagens/{_uuid_caminho(mensagem_id)}/feedback"
        )
        self._requisitar("PUT", caminho, corpo=dict(feedback))

    def relatorios_listar(
        self, situacao: str | None = None, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaRelatorios:
        """`GET /v1/relatorios`."""
        params: dict[str, Any] = {"pagina": pagina, "por_pagina": por_pagina}
        if situacao:
            params["situacao"] = situacao
        return self._requisitar("GET", "/v1/relatorios", params=params)

    def relatorios_gerar(self, filtros: FiltrosIndicadores, chave_idempotencia: str) -> Relatorio:
        """`POST /v1/relatorios` com `Idempotency-Key` (a mesma na repetição)."""
        cabecalhos = {"Idempotency-Key": chave_idempotencia}
        return self._requisitar(
            "POST", "/v1/relatorios", corpo=dict(filtros), cabecalhos=cabecalhos, timeout=TIMEOUT_RELATORIO
        )

    def relatorios_obter(self, relatorio_id: str) -> Relatorio:
        """`GET /v1/relatorios/{id}`."""
        return self._requisitar("GET", f"/v1/relatorios/{_uuid(relatorio_id)}")

    def relatorios_versoes(self, relatorio_id: str) -> list[VersaoRelatorio]:
        """`GET /v1/relatorios/{id}/versoes`."""
        return self._requisitar("GET", f"/v1/relatorios/{_uuid(relatorio_id)}/versoes")

    def relatorios_editar(self, relatorio_id: str, versao_base: int, texto_markdown: str) -> Relatorio:
        """`POST /v1/relatorios/{id}/versoes`."""
        corpo = {"versao_base": versao_base, "texto_markdown": texto_markdown}
        return self._requisitar("POST", f"/v1/relatorios/{_uuid(relatorio_id)}/versoes", corpo=corpo)

    def relatorios_diff(self, relatorio_id: str, de: int, para: int) -> DiffRelatorio:
        """`GET /v1/relatorios/{id}/diff`."""
        params = {"de": de, "para": para}
        return self._requisitar("GET", f"/v1/relatorios/{_uuid(relatorio_id)}/diff", params=params)

    def relatorios_decidir(
        self, relatorio_id: str, decisao: str, versao: int, justificativa: str | None = None
    ) -> Relatorio:
        """`POST /v1/relatorios/{id}/decisao` (corpo `DecisaoEntrada`; justificativa só se houver)."""
        corpo: dict[str, Any] = {"decisao": decisao, "versao": versao}
        if justificativa:
            corpo["justificativa"] = justificativa
        return self._requisitar("POST", f"/v1/relatorios/{_uuid(relatorio_id)}/decisao", corpo=corpo)

    def relatorios_regerar(self, relatorio_id: str) -> Relatorio:
        """`POST /v1/relatorios/{id}/regeracao`."""
        return self._requisitar(
            "POST", f"/v1/relatorios/{_uuid(relatorio_id)}/regeracao", timeout=TIMEOUT_RELATORIO
        )

    def relatorios_exportar(self, relatorio_id: str, formato: str = "md") -> bytes:
        """`GET /v1/relatorios/{id}/exportacao` (bytes). `ValueError` para formato fora de md/pdf."""
        if formato not in get_args(FormatoExportacao):
            raise ValueError(f"Formato desconhecido: {formato!r}")
        return self._requisitar(
            "GET",
            f"/v1/relatorios/{_uuid(relatorio_id)}/exportacao",
            params={"formato": formato},
            bruto=True,
        )


# ------------------------------------------------------------------ cliente MOCK
@lru_cache(maxsize=8)
def _ler_mock(nome: str) -> Any:
    return json.loads((PASTA_MOCK / nome).read_text(encoding="utf-8"))


def _mock(nome: str) -> Any:
    """Cópia dos dados fictícios (quem chama pode alterar sem estragar o original)."""
    return copy.deepcopy(_ler_mock(nome))


_PREFIXO_TOKEN_MOCK = "mock-acesso-"  # noqa: S105 - prefixo do token FICTÍCIO do MOCK
_TIPO_NAO_AUTENTICADO = f"{_PREFIXO_PROBLEMA}nao-autenticado"
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

EstadoMock = MutableMapping[str, Any]


def _agora() -> datetime:
    """Relógio do MOCK (função própria para os testes poderem trocar)."""
    return datetime.now(UTC)


def _iso(instante: datetime) -> str:
    return instante.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _resumo(texto: str) -> str:
    """Resumo SHA-256 sem sal: só evita CPF, e-mail e senha em texto no estado do MOCK.

    NÃO é anonimização nem pseudonimização forte (LGPD): CPF e e-mail têm poucas combinações e o
    resumo sem sal se desfaz por força bruta. Serve aqui porque o MOCK só recebe dados FICTÍCIOS;
    a API real usa HMAC com chave (`cpf_hmac`) e scrypt na senha.
    """
    return hashlib.sha256(texto.encode("utf-8")).hexdigest()


def _mascarar_email(email: str) -> str:
    usuario, _, dominio = email.partition("@")
    return f"{usuario[:1]}***@{dominio}"


def _cpf_ficticio(nove_digitos: str) -> str:
    """CPF FICTÍCIO com dígitos verificadores válidos a partir de 9 dígitos (só no MOCK)."""
    digitos = [int(d) for d in nove_digitos]
    for tamanho in (9, 10):
        soma = sum(d * (tamanho + 1 - i) for i, d in enumerate(digitos[:tamanho]))
        digitos.append(0 if soma % 11 < 2 else 11 - soma % 11)
    texto = "".join(map(str, digitos))
    return f"{texto[:3]}.{texto[3:6]}.{texto[6:9]}-{texto[9:]}"


class ClienteMock:
    """Cliente com dados FICTÍCIOS (`MOCK=1`), no formato dos schemas do contrato.

    O perfil da sessão fica no próprio token fictício (`mock-acesso-<perfil>`, ou
    `mock-acesso-<perfil>.<sessão>` quando a sessão veio do login com código), criado por
    `entrar_como` (atalho de teste que só existe neste modo) ou por `auth_verificar_2fa`.

    **Entrada simulada (S02–S07).** Tudo FICTÍCIO e só deste modo:

    - contas em `CONTAS_FICTICIAS`, todas com a senha `SENHA_FICTICIA`; a de
      `termos.pendentes@exemplo.gov.br` entra com aceite de termos pendente (S07); as da equipe
      (`analista.ficticia@`, `gestor.ficticia@`... #215) entram com o perfil delas;
    - o código de verificação de qualquer desafio é `CODIGO_FICTICIO` (não existe e-mail no MOCK);
    - cadastro com CPF ou e-mail já usado responde o mesmo 202 (o contrato não deixa revelar que a
      conta existe), mas o código desse desafio nunca confere;
    - conta cadastrada e ainda não confirmada não entra (401 genérico, como uma senha errada);
    - código errado → 401; depois de `TENTATIVAS_CODIGO` erros o desafio deixa de valer;
    - reenvio antes de `ESPERA_REENVIO_S` → 429 com `Retry-After`;
    - `TENTATIVAS_LOGIN` senhas erradas seguidas → 429 por `BLOQUEIO_LOGIN_S`;
    - senha da lista `SENHAS_COMUNS` → 422 no campo da senha (o cliente não tem a lista).

    O que muda entre chamadas (contas novas, desafios, tentativas, sessões) fica em `estado`, um
    dicionário que a web guarda em `st.session_state` (ver `componentes/sessao.py`). Sem `estado`,
    cada instância começa do zero.
    """

    atribuicao_disponivel = True  # a atribuição FICTÍCIA funciona (demonstração)
    diff_disponivel = True
    reprocessamento_disponivel = True
    cpf_completo_disponivel = True

    CODIGO_FICTICIO = "123456"
    SENHA_FICTICIA = "Ficticia#Teste2026"  # FICTÍCIA: senha das contas do MOCK
    CONTAS_FICTICIAS: tuple[dict[str, Any], ...] = (
        {
            "email": "maria.ficticia@exemplo.gov.br",
            "cpf": "35623012353",  # exemplo fictício do contrato (schema Cpf)
            "perfil": "solicitante",
            "nome_exibicao": "Maria",
            "aceite_pendente": False,
        },
        {
            "email": "termos.pendentes@exemplo.gov.br",
            "cpf": "64483778757",  # gerado ao acaso com dígitos verificadores válidos
            "perfil": "solicitante",
            "nome_exibicao": "Tereza",
            "aceite_pendente": True,
        },
        # Equipe (#215): para trocar de perfil pela página Entrar numa demonstração.
        {
            "email": "analista.ficticia@exemplo.gov.br",
            "cpf": "05143108632",  # gerado ao acaso com dígitos verificadores válidos
            "perfil": "revisor",
            "nome_exibicao": "Bruno",
            "aceite_pendente": False,
        },
        {
            "email": "atendente.ficticia@exemplo.gov.br",
            "cpf": "40192418726",  # gerado ao acaso com dígitos verificadores válidos
            "perfil": "atendente",
            "nome_exibicao": "Ana",
            "aceite_pendente": False,
        },
        {
            "email": "gestor.ficticia@exemplo.gov.br",
            "cpf": "68279963600",  # gerado ao acaso com dígitos verificadores válidos
            "perfil": "gestor",
            "nome_exibicao": "Carla",
            "aceite_pendente": False,
        },
        {
            "email": "curador.ficticio@exemplo.gov.br",
            "cpf": "24975308908",  # gerado ao acaso com dígitos verificadores válidos
            "perfil": "curador_acervo",
            "nome_exibicao": "Davi",
            "aceite_pendente": False,
        },
        {
            "email": "auditor.ficticio@exemplo.gov.br",
            "cpf": "32350036308",  # gerado ao acaso com dígitos verificadores válidos
            "perfil": "auditor",
            "nome_exibicao": "Elena",
            "aceite_pendente": False,
        },
        {
            "email": "admin.ficticio@exemplo.gov.br",
            "cpf": "40629503915",  # gerado ao acaso com dígitos verificadores válidos
            "perfil": "admin",
            "nome_exibicao": "Servidor Fictício",
            "aceite_pendente": False,
        },
    )
    VERSOES_VIGENTES: ClassVar[dict[str, str]] = {"termo_uso": "1.1", "politica_privacidade": "1.1"}
    SENHAS_COMUNS = frozenset({"senha@1234567", "password@1234", "123456789@abc", "mudar@123456"})
    TENTATIVAS_CODIGO = 5
    TENTATIVAS_LOGIN = 5
    ESPERA_REENVIO_S = 60
    VALIDADE_CODIGO_S = 600
    BLOQUEIO_LOGIN_S = 60

    def __init__(
        self,
        tokens: Tokens | None = None,
        *,
        ao_registrar_correlacao: AoRegistrarCorrelacao | None = None,
        estado: EstadoMock | None = None,
    ) -> None:
        self._tokens = tokens
        self._ao_registrar_correlacao = ao_registrar_correlacao
        self._estado: EstadoMock = {} if estado is None else estado

    def _registrar(self) -> str:
        correlation_id = str(uuid.uuid4())
        if self._ao_registrar_correlacao:
            self._ao_registrar_correlacao(correlation_id)
        return correlation_id

    def _erro(
        self,
        status: int,
        tipo: str,
        title: str,
        detail: str,
        erros: list[dict[str, str]] | None = None,
        retry_after: int | None = None,
    ) -> ErroApi:
        return ErroApi(
            status,
            type=f"{_PREFIXO_PROBLEMA}{tipo}",
            title=title,
            detail=detail,
            correlation_id=self._registrar(),
            erros=erros,
            retry_after=retry_after,
        )

    def _token(self) -> str:
        return (self._tokens or {}).get("access_token", "")

    def _perfil(self) -> Perfil:
        token = self._token()
        perfil = token.removeprefix(_PREFIXO_TOKEN_MOCK).split(".", 1)[0]
        if not token.startswith(_PREFIXO_TOKEN_MOCK) or perfil not in PERFIS:
            raise self._erro(401, "nao-autenticado", "Não autenticado", "Sessão expirada. Entre novamente.")
        self._registrar()
        return perfil  # type: ignore[return-value]

    @staticmethod
    def entrar_como(perfil: str) -> Tokens:
        """Login de TESTE (só no MOCK): devolve tokens fictícios do perfil. `ValueError` se não existir."""
        if perfil not in PERFIS:
            raise ValueError(f"Perfil desconhecido: {perfil!r}")
        return {
            "access_token": f"{_PREFIXO_TOKEN_MOCK}{perfil}",
            "token_type": "Bearer",
            "expires_in": 900,
            "refresh_token": f"mock-refresh-{perfil}-{'0' * 32}",
            "refresh_expires_in": 604800,
        }

    # -- estado simulado
    def _contas(self) -> dict[str, dict[str, Any]]:
        if "contas" not in self._estado:
            self._estado["contas"] = {
                _resumo(c["email"]): {
                    "cpf": _resumo(c["cpf"]),
                    "senha": _resumo(self.SENHA_FICTICIA),
                    "ativa": True,
                    "perfil": c["perfil"],
                    "nome_exibicao": c["nome_exibicao"],
                    "email_mascarado": _mascarar_email(c["email"]),
                    "aceite_pendente": c["aceite_pendente"],
                }
                for c in self.CONTAS_FICTICIAS
            }
        return self._estado["contas"]

    def _secao(self, nome: str) -> dict[str, Any]:
        return self._estado.setdefault(nome, {})

    def _chave_login(self, login: str) -> str:
        cpf = normalizar_cpf(login)
        return f"cpf:{_resumo(cpf)}" if cpf else f"email:{_resumo(login.strip().casefold())}"

    def _achar_conta(self, login: str) -> str | None:
        cpf = normalizar_cpf(login)
        if cpf:
            alvo = _resumo(cpf)
            return next((chave for chave, c in self._contas().items() if c["cpf"] == alvo), None)
        chave = _resumo(login.strip().casefold())
        return chave if chave in self._contas() else None

    def _desafio(self, tipo: str, conta: str | None) -> DesafioCodigo:
        agora = _agora()
        desafio_id = str(uuid.uuid4())
        self._secao("desafios")[desafio_id] = {
            "tipo": tipo,
            "conta": conta,
            "tentativas": 0,
            "usado": False,
            "expira_em": _iso(agora + timedelta(seconds=self.VALIDADE_CODIGO_S)),
            "reenvio_em": _iso(agora + timedelta(seconds=self.ESPERA_REENVIO_S)),
        }
        return self._resposta_desafio(desafio_id)

    def _resposta_desafio(self, desafio_id: str) -> DesafioCodigo:
        dados = self._secao("desafios")[desafio_id]
        return {
            "desafio_id": desafio_id,
            "expira_em": dados["expira_em"],
            "reenvio_disponivel_em": dados["reenvio_em"],
        }

    def _validar_codigo(self, codigo: str) -> None:
        if not re.fullmatch(r"[0-9]{6}", codigo or ""):
            erros = [{"campo": "codigo", "mensagem": "O código tem 6 números."}]
            raise self._erro(422, "validacao", "Dados inválidos", "Confira os campos destacados.", erros)

    def _conferir_codigo(self, desafio_id: str, codigo: str, tipo: str) -> dict[str, Any]:
        self._validar_codigo(codigo)
        dados = self._secao("desafios").get(desafio_id)
        valido = (
            dados is not None
            and dados["tipo"] == tipo
            and dados["conta"] is not None
            and not dados["usado"]
            and dados["tentativas"] < self.TENTATIVAS_CODIGO
            and _agora() <= datetime.fromisoformat(dados["expira_em"].replace("Z", "+00:00"))
        )
        if valido and codigo == self.CODIGO_FICTICIO:
            dados["usado"] = True
            self._registrar()
            return dados
        if dados is not None:
            dados["tentativas"] += 1
        raise self._erro(401, "nao-autenticado", "Não autenticado", "Código incorreto ou vencido.")

    def _erros_senha(self, senha: str, campo: str) -> list[dict[str, str]]:
        if not 12 <= len(senha) <= 128:
            return [{"campo": campo, "mensagem": "A senha precisa ter de 12 a 128 caracteres."}]
        if senha.casefold() in self.SENHAS_COMUNS:
            return [{"campo": campo, "mensagem": "Esta senha é muito comum. Escolha outra."}]
        return []

    def _recusar_422(self, erros: list[dict[str, str]]) -> None:
        if erros:
            raise self._erro(422, "validacao", "Dados inválidos", "Confira os campos destacados.", erros)

    # -- operações
    def auth_eu(self) -> UsuarioSessao:
        """Usuário fictício do perfil do token (`web/mock/usuarios.json`), com o nome da conta e,
        se a conta tem aceite pendente, as versões vigentes em `aceites_pendentes`."""
        dados: UsuarioSessao = _mock("usuarios.json")[self._perfil()]
        sessao = self._secao("sessoes").get(self._token())
        if sessao:
            dados["nome_exibicao"] = sessao["nome_exibicao"]
            dados["email_mascarado"] = sessao["email_mascarado"]
            if sessao["aceite_pendente"]:
                dados["aceites_pendentes"] = [
                    {"tipo": tipo, "versao_vigente": versao}  # type: ignore[typeddict-item]
                    for tipo, versao in self.VERSOES_VIGENTES.items()
                ]
        return dados

    def sair(self) -> None:
        """Esquece a sessão simulada (o atalho `entrar_como` não tem o que revogar)."""
        self._secao("sessoes").pop(self._token(), None)
        self._registrar()

    def listar_servicos(self) -> list[Servico]:
        """Catálogo SEP01–SEP10 + GERAL (cópia dos rótulos do PR #83 em `web/mock/servicos.json`)."""
        self._registrar()
        return _mock("servicos.json")

    def catalogo_termos_vigentes(self) -> list[TermoVigente]:
        """Termos FICTÍCIOS de `web/mock/termos_vigentes.json` (versões = `VERSOES_VIGENTES`)."""
        self._registrar()
        return _mock("termos_vigentes.json")

    def auth_cadastrar(
        self, nome: str, cpf: str, email: str, senha: str, aceite_termos: AceiteTermos
    ) -> DesafioCodigo:
        """Valida como a API (422 por campo, inclusive versão dos termos diferente da vigente) e
        responde 202 mesmo se o CPF ou o e-mail já existem."""
        erros: list[dict[str, str]] = []
        if len(nome.strip()) < 3:
            erros.append({"campo": "nome", "mensagem": "Escreva o nome completo."})
        if not cpf_valido(cpf):
            erros.append({"campo": "cpf", "mensagem": "Este CPF não é válido. Confira os números."})
        if not _EMAIL.match(email.strip()):
            erros.append({"campo": "email", "mensagem": "Confira o e-mail."})
        erros += self._erros_senha(senha, "senha")
        enviadas = {
            "termo_uso": aceite_termos.get("termo_uso_versao"),
            "politica_privacidade": aceite_termos.get("politica_privacidade_versao"),
        }
        if enviadas != self.VERSOES_VIGENTES:
            erros.append({"campo": "aceite_termos", "mensagem": "Aceite as versões vigentes dos termos."})
        self._recusar_422(erros)
        email_normal = email.strip().casefold()
        if self._achar_conta(cpf) or self._achar_conta(email_normal):
            return self._desafio("cadastro", None)  # sem enumeração: o código nunca vai conferir
        chave = _resumo(email_normal)
        self._contas()[chave] = {
            "cpf": _resumo(normalizar_cpf(cpf) or ""),
            "senha": _resumo(senha),
            "ativa": False,
            "perfil": "solicitante",
            "nome_exibicao": nome.split()[0],
            "email_mascarado": _mascarar_email(email_normal),
            "aceite_pendente": False,
        }
        return self._desafio("cadastro", chave)

    def auth_confirmar_email(self, desafio_id: str, codigo: str) -> None:
        """Ativa a conta com o código fictício; 401 se o código não confere."""
        dados = self._conferir_codigo(desafio_id, codigo, "cadastro")
        self._contas()[dados["conta"]]["ativa"] = True

    def auth_reenviar_codigo(self, desafio_id: str) -> DesafioCodigo:
        """202 sempre; 429 se ainda não passou o tempo de espera deste `desafio_id`.

        Só renova (novo prazo, tentativas zeradas) o desafio que ainda vale: não usado e não vencido.
        Desafio usado, vencido ou inexistente recebe o mesmo 202, sem passar a valer.
        """
        desafios = self._secao("desafios")
        if desafio_id not in desafios:  # desafio que não existe: só conta o tempo (contrato)
            desafios[desafio_id] = {
                "tipo": None,
                "conta": None,
                "tentativas": 0,
                "usado": False,
                "expira_em": _iso(_agora()),
                "reenvio_em": _iso(_agora()),
            }
        dados = desafios[desafio_id]
        liberado = datetime.fromisoformat(dados["reenvio_em"].replace("Z", "+00:00"))
        agora = _agora()
        if agora < liberado:
            espera = max(1, int((liberado - agora).total_seconds() + 0.999))
            detalhe = "Aguarde para pedir outro código."
            raise self._erro(429, "muitas-requisicoes", "Muitas requisições", detalhe, None, espera)
        nova_validade = _iso(agora + timedelta(seconds=self.VALIDADE_CODIGO_S))
        dados["reenvio_em"] = _iso(agora + timedelta(seconds=self.ESPERA_REENVIO_S))
        vencido = agora > datetime.fromisoformat(dados["expira_em"].replace("Z", "+00:00"))
        self._registrar()
        if dados["usado"] or vencido:
            # 202 igual (sem enumeração), mas o desafio NÃO renova: o código continua sem valer.
            return {**self._resposta_desafio(desafio_id), "expira_em": nova_validade}
        dados.update(tentativas=0, expira_em=nova_validade)
        return self._resposta_desafio(desafio_id)

    def auth_login(self, login: str, senha: str) -> LoginResposta:
        """Senha certa → etapa 2fa; errada (ou conta não confirmada) → 401; muitas falhas → 429."""
        chave_login = self._chave_login(login)
        bloqueios = self._secao("bloqueios")
        agora = _agora()
        if chave_login in bloqueios and agora < bloqueios[chave_login]:
            espera = max(1, int((bloqueios[chave_login] - agora).total_seconds() + 0.999))
            raise self._erro(
                429, "muitas-requisicoes", "Muitas requisições", "Tente de novo mais tarde.", None, espera
            )
        chave = self._achar_conta(login)
        conta = self._contas().get(chave) if chave else None
        if conta is None or not conta["ativa"] or conta["senha"] != _resumo(senha):
            falhas = self._secao("falhas_login")
            falhas[chave_login] = falhas.get(chave_login, 0) + 1
            if falhas[chave_login] >= self.TENTATIVAS_LOGIN:
                falhas[chave_login] = 0
                bloqueios[chave_login] = agora + timedelta(seconds=self.BLOQUEIO_LOGIN_S)
            raise self._erro(401, "nao-autenticado", "Não autenticado", "Credenciais inválidas.")
        self._secao("falhas_login").pop(chave_login, None)
        desafio = self._desafio("2fa", chave)
        desafio["email_mascarado"] = conta["email_mascarado"]
        return {"etapa": "2fa", "desafio": desafio}

    def auth_verificar_2fa(self, desafio_id: str, codigo: str) -> Tokens:
        """Código fictício certo → tokens de uma sessão simulada da conta."""
        dados = self._conferir_codigo(desafio_id, codigo, "2fa")
        conta = self._contas()[dados["conta"]]
        tokens = self.entrar_como(conta["perfil"])
        tokens["access_token"] = f"{tokens['access_token']}.{uuid.uuid4().hex}"
        self._secao("sessoes")[tokens["access_token"]] = {
            "conta": dados["conta"],
            "nome_exibicao": conta["nome_exibicao"],
            "email_mascarado": conta["email_mascarado"],
            "aceite_pendente": conta["aceite_pendente"],
        }
        return tokens

    def auth_iniciar_recuperacao_senha(self, login: str) -> DesafioCodigo:
        """202 sempre, exista ou não a conta (sem enumeração)."""
        if not 5 <= len(login.strip()) <= 254:
            self._recusar_422([{"campo": "login", "mensagem": "Digite seu CPF ou e-mail."}])
        return self._desafio("recuperacao", self._achar_conta(login))

    def auth_redefinir_senha(self, desafio_id: str, codigo: str, nova_senha: str) -> None:
        """Troca a senha da conta e encerra as sessões dela."""
        self._recusar_422(self._erros_senha(nova_senha, "nova_senha"))
        dados = self._conferir_codigo(desafio_id, codigo, "recuperacao")
        self._contas()[dados["conta"]]["senha"] = _resumo(nova_senha)
        sessoes = self._secao("sessoes")
        for token in [t for t, s in sessoes.items() if s["conta"] == dados["conta"]]:
            del sessoes[token]

    def _consentimentos(self, versao: str | None = None) -> list[Consentimento]:
        return [
            {
                "id": f"00000000-0000-4000-9000-00000000000{indice}",
                "tipo": tipo,  # type: ignore[typeddict-item]
                "versao": versao or vigente,
                "aceito_em": "2026-12-01T13:00:00Z",
                "revogado_em": None,
            }
            for indice, (tipo, vigente) in enumerate(self.VERSOES_VIGENTES.items(), start=1)
        ]

    def titular_listar_consentimentos(self) -> list[Consentimento]:
        """Consentimentos fictícios: versão "1.0" enquanto o aceite estiver pendente, senão as vigentes."""
        self._perfil()
        sessao = self._secao("sessoes").get(self._token())
        return self._consentimentos("1.0" if sessao and sessao["aceite_pendente"] else None)

    def titular_aceitar_termos(self, aceite: AceiteTermos) -> list[Consentimento]:
        """Registra o aceite das versões vigentes; versão diferente → 409."""
        self._perfil()
        enviadas = {
            "termo_uso": aceite["termo_uso_versao"],
            "politica_privacidade": aceite["politica_privacidade_versao"],
        }
        if enviadas != self.VERSOES_VIGENTES:
            raise self._erro(409, "conflito", "Conflito", "As versões aceitas não são as vigentes.")
        sessao = self._secao("sessoes").get(self._token())
        if sessao:
            sessao["aceite_pendente"] = False
            self._contas()[sessao["conta"]]["aceite_pendente"] = False
        return self._consentimentos()

    # -- solicitações e anexos (estado em `estado["solicitacoes"]`, `["anexos"]`, `["idempotencia"]`)
    PRIMEIRO_PROTOCOLO_NOVO = 500  # protocolos criados no MOCK: SEPLAG-AAAA-000500 em diante
    _SITUACOES_CANCELAVEIS = frozenset({"recebida", "aguardando_complementacao"})
    _CAMPOS_RESUMO = ("protocolo", "servico", "situacao", "prazo", "criada_em", "atualizada_em")

    @staticmethod
    def _conteudo_ficticio(nome: str) -> bytes:
        return f"Documento FICTICIO do prototipo: {nome}".encode()

    def _guardar_anexo(self, perfil: str, anexo: dict[str, Any], conteudo: bytes) -> Anexo:
        anexo.update(tamanho_bytes=len(conteudo), sha256=hashlib.sha256(conteudo).hexdigest())
        anexo.setdefault("situacao_extracao", "pendente")
        anexo.setdefault("protocolo", None)
        self._secao("anexos")[anexo["id"]] = {"dono": perfil, "dados": anexo, "conteudo": conteudo}
        return anexo  # type: ignore[return-value]

    def _solicitacoes(self, perfil: str) -> list[dict[str, Any]]:
        """Solicitações do perfil (semeadas de `web/mock/solicitacoes.json` na primeira vez)."""
        todas = self._secao("solicitacoes")
        if perfil not in todas:
            dados = _mock("solicitacoes.json")
            if perfil == "solicitante":
                semente = dados["solicitante"]
            else:
                modelo = dados["demais_perfis"]
                modelo["protocolo"] = f"SEPLAG-2026-{300 + PERFIS.index(perfil):06d}"  # type: ignore[arg-type]
                semente = [modelo]
            for solicitacao in semente:
                solicitacao["anexos"] = [
                    self._guardar_anexo(perfil, anexo, self._conteudo_ficticio(anexo["nome_arquivo"]))
                    for anexo in solicitacao["anexos"]
                ]
            todas[perfil] = semente
        return todas[perfil]

    def _achar_solicitacao(self, perfil: str, protocolo: str) -> dict[str, Any]:
        achada = next((s for s in self._solicitacoes(perfil) if s["protocolo"] == protocolo), None)
        if achada is None:  # de outra pessoa ou inexistente: mesmo 404 (não revela existência)
            raise self._erro(404, "nao-encontrado", "Não encontrado", "Solicitação não encontrada.")
        return achada

    def _anexos_livres(self, perfil: str, anexo_ids: list[str]) -> list[dict[str, Any]]:
        """Anexos do próprio usuário ainda sem solicitação; qualquer outro → 422 no campo `anexo_ids`."""
        anexos = self._secao("anexos")
        escolhidos = []
        for anexo_id in anexo_ids:
            guardado = anexos.get(anexo_id)
            if guardado is None or guardado["dono"] != perfil or guardado["dados"].get("protocolo"):
                self._recusar_422([{"campo": "anexo_ids", "mensagem": "Envie os documentos de novo."}])
            escolhidos.append(guardado["dados"])
        return escolhidos

    def _evento(self, solicitacao: dict[str, Any], situacao: str, texto: str) -> None:
        quando = _iso(_agora())
        solicitacao["situacao"] = situacao
        solicitacao["atualizada_em"] = quando
        solicitacao["linha_do_tempo"].append(
            {"situacao": situacao, "quando": quando, "descricao_publica": texto}
        )

    def _idempotente(self, perfil: str, chave: str, corpo: Mapping[str, Any]) -> str | None:
        """Protocolo já criado com esta chave e este corpo; mesma chave com outro corpo → 409."""
        if not 16 <= len(chave or "") <= 64:
            raise self._erro(400, "requisicao-invalida", "Requisição inválida", "Idempotency-Key inválida.")
        resumo_corpo = _resumo(json.dumps(corpo, sort_keys=True, ensure_ascii=False))
        anterior = self._secao("idempotencia").get(f"{perfil}:{chave}")  # chave vale por usuário
        if anterior is None:
            return None
        if anterior["corpo"] != resumo_corpo:
            raise self._erro(409, "conflito", "Conflito", "Esta chave já foi usada com outro pedido.")
        return anterior["protocolo"]

    def _lembrar(self, perfil: str, chave: str, corpo: Mapping[str, Any], protocolo: str) -> None:
        resumo_corpo = _resumo(json.dumps(corpo, sort_keys=True, ensure_ascii=False))
        self._secao("idempotencia")[f"{perfil}:{chave}"] = {"corpo": resumo_corpo, "protocolo": protocolo}

    def solicitacoes_listar_minhas(
        self, situacoes: list[str] | None = None, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaSolicitacoes:
        """Só as do perfil do token, `criada_em` desc, filtradas pela situação pública."""
        perfil = self._perfil()
        todas = sorted(self._solicitacoes(perfil), key=lambda s: s["criada_em"], reverse=True)
        filtradas = [s for s in todas if not situacoes or s["situacao"] in situacoes]
        inicio = (pagina - 1) * por_pagina
        itens = [{c: s[c] for c in self._CAMPOS_RESUMO if c in s} for s in filtradas]
        return {
            "itens": itens[inicio : inicio + por_pagina],  # type: ignore[typeddict-item]
            "total": len(filtradas),
            "pagina": pagina,
            "por_pagina": por_pagina,
        }

    def solicitacoes_criar(self, entrada: SolicitacaoEntrada, chave_idempotencia: str) -> SolicitacaoDetalhe:
        """Valida como a API (descrição de 20 a 5000, anexos próprios e livres, reabertura) e cria
        a solicitação em `recebida`. Mesma chave e mesmo corpo devolvem a mesma solicitação."""
        perfil = self._perfil()
        anterior = self._idempotente(perfil, chave_idempotencia, entrada)
        if anterior:
            return copy.deepcopy(self._achar_solicitacao(perfil, anterior))  # type: ignore[return-value]
        descricao = entrada.get("descricao") or ""
        if not 20 <= len(descricao.strip()) <= 5000:
            mensagem = "Descreva o pedido com pelo menos 20 caracteres."
            self._recusar_422([{"campo": "descricao", "mensagem": mensagem}])
        origem = entrada.get("protocolo_origem")
        if origem:
            dono = next((s for s in self._solicitacoes(perfil) if s["protocolo"] == origem), None)
            if dono is None or dono["situacao"] != "cancelada_por_decurso":
                mensagem = "Este protocolo não pode ser reaberto."
                self._recusar_422([{"campo": "protocolo_origem", "mensagem": mensagem}])
        anexos = self._anexos_livres(perfil, list(entrada.get("anexo_ids") or []))
        numero = self._estado.get("proximo_protocolo", self.PRIMEIRO_PROTOCOLO_NOVO)
        self._estado["proximo_protocolo"] = numero + 1
        agora = _iso(_agora())
        protocolo = f"SEPLAG-{_agora().year}-{numero:06d}"
        for anexo in anexos:
            anexo["protocolo"] = protocolo
        nova: dict[str, Any] = {
            "protocolo": protocolo,
            "servico": entrada["servico"],
            "situacao": "recebida",
            "prazo": None,
            "criada_em": agora,
            "atualizada_em": agora,
            "descricao": descricao,
            "campos": dict(entrada.get("campos") or {}),
            "anexos": anexos,
            "linha_do_tempo": [
                {"situacao": "recebida", "quando": agora, "descricao_publica": "Recebemos seu pedido."}
            ],
            "pendencias": [],
            "mensagem_complementacao": None,
            "protocolo_origem": origem,
            "resposta": None,
        }
        self._solicitacoes(perfil).append(nova)
        self._lembrar(perfil, chave_idempotencia, entrada, protocolo)
        return copy.deepcopy(nova)  # type: ignore[return-value]

    def solicitacoes_obter(self, protocolo: str) -> SolicitacaoDetalhe:
        """Detalhe da própria solicitação; de outro perfil → 404."""
        return copy.deepcopy(self._achar_solicitacao(self._perfil(), protocolo))  # type: ignore[return-value]

    def solicitacoes_complementar(
        self, protocolo: str, entrada: ComplementacaoEntrada, chave_idempotencia: str
    ) -> SolicitacaoDetalhe:
        """`aguardando_complementacao` → `em_processamento`; fora dela, 409 com `situacao_atual`."""
        perfil = self._perfil()
        solicitacao = self._achar_solicitacao(perfil, protocolo)
        if self._idempotente(perfil, chave_idempotencia, {"protocolo": protocolo, **entrada}):
            return copy.deepcopy(solicitacao)  # type: ignore[return-value]
        if solicitacao["situacao"] != "aguardando_complementacao":
            erro = self._erro(
                409, "transicao-invalida", "Transição de estado inválida", "Este pedido mudou de situação."
            )
            erro.extras["situacao_atual"] = solicitacao["situacao"]
            raise erro
        texto = entrada.get("texto")
        if not entrada or (texto is not None and not 1 <= len(texto) <= 5000):
            mensagem = "Escreva uma mensagem, preencha um campo ou envie um documento."
            self._recusar_422([{"campo": "texto", "mensagem": mensagem}])
        anexos = self._anexos_livres(perfil, list(entrada.get("anexo_ids") or []))
        for anexo in anexos:
            anexo["protocolo"] = protocolo
        solicitacao["anexos"].extend(anexos)
        solicitacao["campos"] = {**solicitacao.get("campos", {}), **(entrada.get("campos") or {})}
        solicitacao.update(pendencias=[], mensagem_complementacao=None, prazo=None)
        self._evento(solicitacao, "em_processamento", "Recebemos sua complementação.")
        self._lembrar(perfil, chave_idempotencia, {"protocolo": protocolo, **entrada}, protocolo)
        return copy.deepcopy(solicitacao)  # type: ignore[return-value]

    def solicitacoes_cancelar(self, protocolo: str, motivo: str | None = None) -> SolicitacaoDetalhe:
        """Só de `recebida` ou `aguardando_complementacao` → `cancelada`; senão 409."""
        solicitacao = self._achar_solicitacao(self._perfil(), protocolo)
        if solicitacao["situacao"] not in self._SITUACOES_CANCELAVEIS:
            erro = self._erro(
                409, "transicao-invalida", "Transição de estado inválida", "Este pedido mudou de situação."
            )
            erro.extras["situacao_atual"] = solicitacao["situacao"]
            raise erro
        solicitacao.update(pendencias=[], mensagem_complementacao=None)
        self._evento(solicitacao, "cancelada", "Você cancelou este pedido.")
        return copy.deepcopy(solicitacao)  # type: ignore[return-value]

    def anexos_enviar(self, nome_arquivo: str, conteudo: bytes, tipo: str) -> Anexo:
        """Guarda o arquivo NA MEMÓRIA da sessão. 413 acima de 4 MB; 422 para tipo fora da lista;
        o mesmo arquivo do mesmo dono devolve o anexo já existente (RN05)."""
        perfil = self._perfil()
        if len(conteudo) > TAMANHO_MAXIMO_ANEXO:
            raise self._erro(413, "muito-grande", "Arquivo muito grande", "O arquivo passa de 4 MB.")
        if tipo not in TIPOS_ARQUIVO or not conteudo:
            raise self._erro(
                422, "tipo-arquivo-nao-permitido", "Tipo de arquivo não permitido", "Tipo não aceito."
            )
        sha = hashlib.sha256(conteudo).hexdigest()
        for guardado in self._secao("anexos").values():
            if guardado["dono"] == perfil and guardado["dados"]["sha256"] == sha:
                return copy.deepcopy(guardado["dados"])
        nome = re.sub(r"[^\w.\- ]", "_", Path(nome_arquivo).name).strip() or "arquivo"
        anexo = {
            "id": str(uuid.uuid4()),
            "nome_arquivo": nome[:200],
            "tipo": tipo,
            "criado_em": _iso(_agora()),
        }
        return copy.deepcopy(self._guardar_anexo(perfil, anexo, conteudo))

    def _anexo_proprio(self, anexo_id: str) -> dict[str, Any]:
        guardado = self._secao("anexos").get(anexo_id)
        if guardado is None or guardado["dono"] != self._perfil():
            raise self._erro(404, "nao-encontrado", "Não encontrado", "Anexo não encontrado.")
        return guardado

    def anexos_excluir(self, anexo_id: str) -> None:
        """Apaga o anexo ainda livre; já ligado a uma solicitação → 409."""
        guardado = self._anexo_proprio(anexo_id)
        if guardado["dados"].get("protocolo"):
            raise self._erro(409, "conflito", "Conflito", "O anexo já faz parte de uma solicitação.")
        del self._secao("anexos")[anexo_id]

    def anexos_baixar(self, anexo_id: str) -> bytes:
        """Bytes guardados do anexo (os da semente são um texto FICTÍCIO)."""
        return self._anexo_proprio(anexo_id)["conteudo"]

    # -- dashboard (dados FICTÍCIOS gerados por `painel_mock.py`)
    def _filtros_dashboard(
        self,
        inicio: date | None,
        fim: date | None,
        servicos: Sequence[str],
        situacoes: Sequence[str],
    ) -> tuple[FiltrosPainel, date]:
        """Confere `dashboard:ver` (403) e os filtros (422) como a API; devolve o período efetivo."""
        import painel_mock  # aqui dentro: só o MOCK carrega o gerador fictício

        perfil = self._perfil()
        if "dashboard:ver" not in _mock("usuarios.json")[perfil]["permissoes"]:
            raise self._erro(403, "sem-permissao", "Sem permissão", "Você não pode ver o dashboard.")
        erros = []
        if inicio and fim and fim < inicio:
            erros.append(
                {"campo": "fim", "mensagem": "A data final precisa ser igual ou depois da data inicial."}
            )
        if any(s not in CODIGOS_SERVICO for s in servicos):
            erros.append({"campo": "servico", "mensagem": "Serviço fora do catálogo."})
        if any(s not in SITUACOES_SOLICITACAO for s in situacoes):
            erros.append({"campo": "situacao", "mensagem": "Situação desconhecida."})
        self._recusar_422(erros)
        hoje = _agora().astimezone(FUSO_CUIABA).date()
        return painel_mock.filtros_efetivos(hoje, inicio, fim, tuple(servicos), tuple(situacoes)), hoje

    def dashboard_resumo(
        self,
        inicio: date | None = None,
        fim: date | None = None,
        servicos: Sequence[str] = (),
        situacoes: Sequence[str] = (),
    ) -> ResumoDashboard:
        """Indicadores FICTÍCIOS coerentes com G1–G6 e T1–T6 dos mesmos filtros."""
        import painel_mock  # aqui dentro: só o MOCK carrega o gerador fictício

        filtros, hoje = self._filtros_dashboard(inicio, fim, servicos, situacoes)
        return {
            "filtros": filtros.como_contrato(),  # type: ignore[typeddict-item]
            "versao_dados": painel_mock.versao_dados(hoje),
            "gerado_em": _iso(_agora().replace(minute=0, second=0, microsecond=0)),
            "indicadores": painel_mock.indicadores(filtros, hoje),  # type: ignore[typeddict-item]
        }

    def dashboard_visualizacao(
        self,
        codigo: str,
        inicio: date | None = None,
        fim: date | None = None,
        servicos: Sequence[str] = (),
        situacoes: Sequence[str] = (),
    ) -> Visualizacao:
        """Uma visualização FICTÍCIA. Código fora de G1–G6/T1–T6 → 404."""
        import painel_mock  # aqui dentro: só o MOCK carrega o gerador fictício

        filtros, hoje = self._filtros_dashboard(inicio, fim, servicos, situacoes)
        if codigo not in CODIGOS_GRAFICOS + CODIGOS_TABELAS:
            raise self._erro(404, "nao-encontrado", "Não encontrado", "Visualização não encontrada.")
        return painel_mock.visualizacao(codigo, filtros, hoje)  # type: ignore[return-value]

    # -- revisão (fila e mesa FICTÍCIAS de `web/mock/revisao.json`, uma só para toda a equipe)
    _MASCARA_CONTEUDO = "***"

    def _usuario_mock(self, permissao: str) -> dict[str, Any]:
        """Usuário fictício do token; sem `permissao` → 403 `sem-permissao` (como o `exige` da API)."""
        usuario = _mock("usuarios.json")[self._perfil()]
        if permissao not in usuario["permissoes"]:
            raise self._erro(403, "sem-permissao", "Sem permissão", "Você não tem acesso a esta área.")
        return usuario

    def _fila(self) -> list[dict[str, Any]]:
        """Itens da fila (semeados na primeira vez; a atribuição muda o `responsavel` na sessão)."""
        secao = self._secao("revisao")
        if "itens" not in secao:
            itens = _mock("revisao.json")["itens"]
            for item in itens:
                item["mesa"]["anexos"] = [
                    {
                        **anexo,
                        "tamanho_bytes": len(self._conteudo_ficticio(anexo["nome_arquivo"])),
                        "sha256": hashlib.sha256(self._conteudo_ficticio(anexo["nome_arquivo"])).hexdigest(),
                    }
                    for anexo in item["mesa"]["anexos"]
                ]
            secao["itens"] = itens
        return secao["itens"]

    def _item_fila(self, protocolo: str) -> dict[str, Any]:
        achado = next((i for i in self._fila() if i["protocolo"] == protocolo), None)
        if achado is None:
            raise self._erro(404, "nao-encontrado", "Não encontrado", "Solicitação não encontrada.")
        return achado

    @staticmethod
    def _so_fila(item: Mapping[str, Any]) -> ItemFila:
        return {c: copy.deepcopy(v) for c, v in item.items() if c != "mesa"}  # type: ignore[return-value]

    def revisao_fila(
        self,
        situacoes: list[str] | None = None,
        servicos: list[str] | None = None,
        sla: str | None = None,
        atribuidas_a_mim: bool = False,
        pagina: int = 1,
        por_pagina: int = 20,
    ) -> PaginaFila:
        """Filtra como a API, ordem `prazo_sla` asc (empate: `recebida_em`); "minhas" = nome do perfil."""
        usuario = self._usuario_mock("fila:ver")
        filtradas = [
            i
            for i in self._fila()
            if (not situacoes or i["situacao"] in situacoes)
            and (not servicos or i["servico"] in servicos)
            and (not sla or i["faixa_sla"] == sla)
            and (not atribuidas_a_mim or i.get("responsavel") == usuario["nome_exibicao"])
        ]
        filtradas.sort(key=lambda i: (i["prazo_sla"], i["recebida_em"]))
        inicio = (pagina - 1) * por_pagina
        return {
            "itens": [self._so_fila(i) for i in filtradas[inicio : inicio + por_pagina]],
            "total": len(filtradas),
            "pagina": pagina,
            "por_pagina": por_pagina,
        }

    # -- conversas e mensagens (estado em `estado["conversas"][perfil]` e `["mensagens"][conversa_id]`)
    TITULO_PROVISORIO = "Nova conversa"
    TAMANHO_TITULO = 60  # título gerado da 1ª pergunta (a API usa o LLM; o MOCK corta o texto)
    PALAVRAS_POR_PEDACO = 3  # tamanho de cada `delta` no streaming simulado
    PAUSA_STREAMING_S = 0.04  # pausa entre pedaços, para o streaming aparecer na tela (os testes zeram)

    @staticmethod
    def _normalizar(texto: str) -> str:
        sem_acento = unicodedata.normalize("NFKD", texto.lower())
        return "".join(c for c in sem_acento if not unicodedata.combining(c))

    def _conversas(self, perfil: str) -> list[dict[str, Any]]:
        """Conversas do perfil (o solicitante começa com as de `web/mock/assistente.json`)."""
        todas = self._secao("conversas")
        if perfil not in todas:
            sementes = _mock("assistente.json")["conversas"].get(perfil, [])
            mensagens = self._secao("mensagens")
            for conversa in sementes:
                mensagens[conversa["id"]] = conversa.pop("mensagens")
            todas[perfil] = sementes
        return todas[perfil]

    def _achar_conversa(self, perfil: str, conversa_id: str) -> dict[str, Any]:
        achada = next((c for c in self._conversas(perfil) if c["id"] == conversa_id), None)
        if achada is None:  # de outra pessoa ou inexistente: mesmo 404
            raise self._erro(404, "nao-encontrado", "Não encontrado", "Conversa não encontrada.")
        return achada

    @staticmethod
    def _pagina(itens: list[Any], pagina: int, por_pagina: int) -> dict[str, Any]:
        inicio = (pagina - 1) * por_pagina
        return {
            "itens": copy.deepcopy(itens[inicio : inicio + por_pagina]),
            "total": len(itens),
            "pagina": pagina,
            "por_pagina": por_pagina,
        }

    def revisao_atribuir(self, protocolo: str) -> ItemFila:
        """Atribui a quem chama (`minuta:editar`); protocolo fora da fila → 404."""
        usuario = self._usuario_mock("minuta:editar")
        item = self._item_fila(protocolo)
        item["responsavel"] = usuario["nome_exibicao"]
        return self._so_fila(item)

    @classmethod
    def _mascarar_dado(cls, dado: Any) -> Any:
        if not isinstance(dado, dict):
            return cls._MASCARA_CONTEUDO
        origem = dict(dado.get("origem") or {})
        if origem.get("trecho") is not None:
            origem["trecho"] = cls._MASCARA_CONTEUDO
        return {**dado, "valor": cls._MASCARA_CONTEUDO, "origem": origem}

    # Textos do domínio (`seplag_ia.dominio.revisao`), repetidos aqui para o MOCK responder igual.
    _MSG_SEM_APROVAR = "Seu perfil não aprova minutas."
    _MSG_FORA_DA_REVISAO = "A solicitação não está aguardando revisão."
    _MSG_ULTIMO_EDITOR = "Você editou a última versão. Peça a outro revisor ou ao gestor para aprovar."
    _MSG_VERSAO_DESATUALIZADA = "Outra pessoa salvou uma versão nova. Veja as diferenças antes de continuar."
    _EDITAVEIS = frozenset({"aguardando_revisao", "em_correcao", "aprovada"})
    _REPROCESSAVEIS = frozenset({"em_correcao", "erro_processamento"})
    _CAMPOS_OBRIGATORIOS = ("protocolo", "categoria", "minuta_resposta", "fontes")
    _CODIGOS_PEDIDOS = frozenset(
        {
            "DOC_AUSENTE",
            "CAMPO_AUSENTE",
            "DOC_ILEGIVEL",
            "DOC_INVALIDO",
            "INFORMACAO_DIVERGENTE",
            "DESCRICAO_INSUFICIENTE",
            "OUTRO",
        }
    )
    _CHAVES_FORA_DO_DIFF = frozenset({"versao", "situacao", "revisao", "execucao"})

    def _base_dicionario(self, item: Mapping[str, Any]) -> dict[str, Any]:
        mesa = item["mesa"]
        return {
            "schema_version": "1.0",
            "protocolo": item["protocolo"],
            "categoria": item["servico"],
            "situacao": item["situacao"],
            "verificacoes": [],
            "fontes": [],
            "pendencias": [],
            "alertas": list(item.get("alertas") or []),
            "campos_publicos": list(self._CAMPOS_OBRIGATORIOS),
            "versao": 1,
            **copy.deepcopy(mesa["dicionario"]),
        }

    def _por_versao(self, item: dict[str, Any]) -> dict[int, dict[str, Any]]:
        """Dicionário completo de cada versão (montado na 1ª vez; versões novas entram aqui)."""
        mesa = item["mesa"]
        if "por_versao" not in mesa:
            base = self._base_dicionario(item)
            anteriores = mesa.get("minutas_anteriores") or {}
            mesa["por_versao"] = {
                v["versao"]: {
                    **copy.deepcopy(base),
                    "versao": v["versao"],
                    "situacao": v["situacao"],
                    "minuta_resposta": anteriores.get(str(v["versao"]), base["minuta_resposta"]),
                }
                for v in mesa["versoes"]
            }
        return mesa["por_versao"]

    def _versao_atual(self, item: dict[str, Any]) -> int | None:
        return max(self._por_versao(item), default=None)

    def _visivel(self, dicionario: Mapping[str, Any], em_claro: bool) -> dict[str, Any]:
        saida = copy.deepcopy(dict(dicionario))
        if not em_claro:  # como `mascarar_dados_extraidos` do domínio: valor E trecho viram ***
            saida["dados_extraidos"] = {
                campo: self._mascarar_dado(valor)
                for campo, valor in (saida.get("dados_extraidos") or {}).items()
            }
        return saida

    def _novo_evento(self, item: dict[str, Any], para: str) -> None:
        item["mesa"]["linha_do_tempo"].append(
            {"situacao": para, "quando": _iso(_agora()), "situacao_anterior": item["situacao"]}
        )
        item["situacao"] = para

    def _erro_409(self, tipo: str, detail: str, **extras: Any) -> ErroApi:
        erro = self._erro(409, tipo, "Conflito", detail)
        erro.extras.update(extras)
        return erro

    def _conferir_versao(self, item: dict[str, Any], versao: int) -> int:
        atual = self._versao_atual(item)
        if atual is None:
            raise self._erro_409(
                "transicao-invalida",
                "Ainda não há minuta para revisar nesta solicitação.",
                situacao_atual=item["situacao"],
            )
        if versao != atual:
            raise self._erro_409("versao-desatualizada", self._MSG_VERSAO_DESATUALIZADA, versao_atual=atual)
        return atual

    def _resultado(self, item: Mapping[str, Any], versao: int, publicada: bool = False) -> DecisaoResultado:
        return {
            "protocolo": item["protocolo"],
            "situacao": item["situacao"],
            "versao": versao,
            "registrada_em": _iso(_agora()),
            "publicada": publicada,
        }

    def revisao_detalhe(self, protocolo: str) -> ItemRevisao:
        """Mesa FICTÍCIA. Sem `solicitacao:ver_conteudo` (como o domínio): sem `descricao`, valores e
        trechos dos `dados_extraidos` como `***` e `pode_aprovar = false`; quem editou a última
        versão também não aprova (RN10)."""
        usuario = self._usuario_mock("fila:ver")
        original = self._item_fila(protocolo)
        atual = self._versao_atual(original)
        dicionario = self._por_versao(original)[atual] if atual else self._base_dicionario(original)
        item = copy.deepcopy(original)
        mesa = item.pop("mesa")
        permissoes = set(usuario["permissoes"])
        em_claro = "solicitacao:ver_conteudo" in permissoes
        ultimo_editor = mesa["versoes"][-1].get("editado_por") if mesa["versoes"] else None
        motivo = None
        if "minuta:aprovar" not in permissoes:
            motivo = self._MSG_SEM_APROVAR
        elif item["situacao"] != "aguardando_revisao":
            motivo = self._MSG_FORA_DA_REVISAO
        elif ultimo_editor == usuario["nome_exibicao"]:
            motivo = self._MSG_ULTIMO_EDITOR
        solicitacao = {**item, "anexos": mesa["anexos"], "linha_do_tempo": mesa["linha_do_tempo"]}
        if em_claro:  # sem `solicitacao:ver_conteudo` a API omite a descrição (não manda nula)
            solicitacao["descricao"] = mesa["descricao"]
        return {
            "solicitacao": solicitacao,  # type: ignore[typeddict-item]
            "dicionario": self._visivel(dicionario, em_claro),
            "versoes": mesa["versoes"],
            "pode_aprovar": motivo is None,
            "motivo_nao_pode_aprovar": motivo,
        }

    def revisao_obter_versao(self, protocolo: str, versao: int) -> dict[str, Any]:
        """Dicionário da versão (mascarado como na mesa); versão inexistente → 404."""
        usuario = self._usuario_mock("fila:ver")
        dicionario = self._por_versao(self._item_fila(protocolo)).get(versao)
        if dicionario is None:
            raise self._erro(404, "nao-encontrado", "Não encontrado", "Versão não encontrada.")
        return self._visivel(dicionario, "solicitacao:ver_conteudo" in usuario["permissoes"])

    def revisao_criar_versao(self, protocolo: str, edicao: EdicaoMinuta) -> ItemRevisao:
        """Versão N+1 (`edicao_humana`, quem chama vira o último editor). Ordem do domínio: permissão,
        texto (422), versão (409 `versao-desatualizada`), situação editável (409); `em_correcao` →
        `aguardando_revisao`."""
        usuario = self._usuario_mock("minuta:editar")
        item = self._item_fila(protocolo)
        texto = edicao.get("minuta_resposta") or ""
        if not 1 <= len(texto) <= 20000 or not texto.strip():
            self._recusar_422([{"campo": "minuta_resposta", "mensagem": "Escreva o texto da resposta."}])
        atual = self._conferir_versao(item, edicao["versao_base"])
        if item["situacao"] not in self._EDITAVEIS:
            raise self._erro_409(
                "transicao-invalida",
                f'A solicitação está em "{item["situacao"]}" e a minuta não pode ser editada.',
                situacao_atual=item["situacao"],
            )
        campos = set(edicao.get("campos_publicos") or self._por_versao(item)[atual]["campos_publicos"])
        nova = atual + 1
        self._por_versao(item)[nova] = {
            **copy.deepcopy(self._por_versao(item)[atual]),
            "versao": nova,
            "situacao": "aguardando_revisao",
            "minuta_resposta": texto,
            "campos_publicos": [
                c
                for c in (*self._CAMPOS_OBRIGATORIOS, "pendencias")
                if c in campos or c in self._CAMPOS_OBRIGATORIOS
            ],
        }
        item["mesa"]["versoes"].append(
            {
                "versao": nova,
                "criada_em": _iso(_agora()),
                "origem": "edicao_humana",
                "editado_por": usuario["nome_exibicao"],
                "situacao": "aguardando_revisao",
            }
        )
        if item["situacao"] != "aguardando_revisao":
            self._novo_evento(item, "aguardando_revisao")
        return self.revisao_detalhe(protocolo)

    def revisao_diff(self, protocolo: str, de: int, para: int) -> Diff:
        """Campos alterados e diff de texto da minuta entre duas versões (404 se faltar uma)."""
        antes = self.revisao_obter_versao(protocolo, de)
        depois = self.revisao_obter_versao(protocolo, para)
        alteracoes: list[AlteracaoDiff] = []
        for campo in sorted((set(antes) | set(depois)) - self._CHAVES_FORA_DO_DIFF):
            if campo not in antes:
                alteracoes.append({"campo": campo, "tipo": "adicionado", "depois": depois[campo]})
            elif campo not in depois:
                alteracoes.append({"campo": campo, "tipo": "removido", "antes": antes[campo]})
            elif antes[campo] != depois[campo]:
                alteracoes.append(
                    {"campo": campo, "tipo": "alterado", "antes": antes[campo], "depois": depois[campo]}
                )
        unificado = "\n".join(
            difflib.unified_diff(
                str(antes.get("minuta_resposta") or "").splitlines(),
                str(depois.get("minuta_resposta") or "").splitlines(),
                fromfile=f"versão {de}",
                tofile=f"versão {para}",
                lineterm="",
            )
        )
        return {"de": de, "para": para, "alteracoes": alteracoes, "diff_unificado": unificado}

    def _marcar_versao(self, item: dict[str, Any], versao: int, situacao: str) -> None:
        """Como `marcar_versao` do domínio: a situação fica no resumo e no dicionário da versão."""
        resumo = next(v for v in item["mesa"]["versoes"] if v["versao"] == versao)
        resumo["situacao"] = self._por_versao(item)[versao]["situacao"] = situacao

    def revisao_decidir(
        self, protocolo: str, decisao: Decisao, versao: int, justificativa: str | None = None
    ) -> DecisaoResultado:
        """Ordem do domínio: permissão → justificativa (422) → versão (409) → segregação só para
        aprovar (403) → transição a partir de `aguardando_revisao` (409). Aprovar publica."""
        usuario = self._usuario_mock("minuta:aprovar")
        item = self._item_fila(protocolo)
        texto = (justificativa or "").strip()
        if (decisao != "aprovar" or justificativa is not None) and len(texto) < 5:
            self._recusar_422([{"campo": "justificativa", "mensagem": "Escreva pelo menos 5 caracteres."}])
        atual = self._conferir_versao(item, versao)
        resumo = next(v for v in item["mesa"]["versoes"] if v["versao"] == atual)
        if decisao == "aprovar" and resumo.get("editado_por") == usuario["nome_exibicao"]:
            raise self._erro(403, "segregacao-de-funcoes", "Segregação de funções", _MENSAGEM_SEGREGACAO)
        if item["situacao"] != "aguardando_revisao":
            raise self._erro_409(
                "transicao-invalida", "Este pedido mudou de situação.", situacao_atual=item["situacao"]
            )
        # Situação gravada na versão como o domínio: aprovar → respondida (publicada),
        # reprovar → reprovada, corrigir → em_correcao.
        if decisao == "aprovar":
            self._novo_evento(item, "aprovada")
            self._novo_evento(item, "respondida")
            self._marcar_versao(item, atual, "respondida")
        else:
            if decisao == "reprovar":
                self._novo_evento(item, "reprovada")
            self._marcar_versao(item, atual, "reprovada" if decisao == "reprovar" else "em_correcao")
            self._novo_evento(item, "em_correcao")
        return self._resultado(item, atual, publicada=decisao == "aprovar")

    def revisao_pedir_complementacao(
        self, protocolo: str, versao: int, pendencias: list[PendenciaPedida], mensagem: str | None = None
    ) -> DecisaoResultado:
        """`aguardando_revisao` → `aguardando_complementacao`. Pendência interna ou vazia → 422."""
        self._usuario_mock("minuta:editar")
        item = self._item_fila(protocolo)
        erros = []
        if not pendencias:
            erros.append({"campo": "pendencias", "mensagem": "Informe pelo menos uma pendência."})
        for posicao, pendencia in enumerate(pendencias):
            if pendencia.get("codigo") not in self._CODIGOS_PEDIDOS:
                erros.append(
                    {"campo": f"pendencias.{posicao}.codigo", "mensagem": "Tipo de pendência inválido."}
                )
            if not 1 <= len((pendencia.get("descricao") or "").strip()) <= 2000:
                erros.append(
                    {
                        "campo": f"pendencias.{posicao}.descricao",
                        "mensagem": "Descreva o que o solicitante precisa enviar.",
                    }
                )
        if mensagem is not None and len(mensagem) > 2000:
            erros.append({"campo": "mensagem_ao_solicitante", "mensagem": "Use até 2000 caracteres."})
        if erros:
            self._recusar_422(erros)
        atual = self._conferir_versao(item, versao)
        if item["situacao"] != "aguardando_revisao":
            raise self._erro_409(
                "transicao-invalida", "Este pedido mudou de situação.", situacao_atual=item["situacao"]
            )
        self._novo_evento(item, "aguardando_complementacao")
        self._marcar_versao(item, atual, "aguardando_complementacao")
        return self._resultado(item, atual)

    def revisao_reprocessar(self, protocolo: str, orientacao: str | None = None) -> DecisaoResultado:
        """`em_correcao` ou `erro_processamento` → `em_processamento` (202); outras → 409.

        Como a API (#256): `orientacao` preenchida → 422, porque o Workflow ainda não a usa.
        """
        self._usuario_mock("minuta:editar")
        item = self._item_fila(protocolo)
        if orientacao is not None and orientacao.strip():
            self._recusar_422([{"campo": "orientacao", "mensagem": MSG_ORIENTACAO_FORA}])
        if item["situacao"] not in self._REPROCESSAVEIS:
            raise self._erro_409(
                "transicao-invalida", "Este pedido mudou de situação.", situacao_atual=item["situacao"]
            )
        self._novo_evento(item, "em_processamento")
        return self._resultado(item, self._versao_atual(item) or 1)

    def revisao_ver_cpf(self, protocolo: str, motivo: str) -> str:
        """CPF FICTÍCIO (dígitos do meio da máscara, prefixo 111 e verificadores calculados)."""
        self._usuario_mock("cpf:ver_completo")
        item = self._item_fila(protocolo)
        if not 10 <= len((motivo or "").strip()) <= 500:
            self._recusar_422(
                [{"campo": "motivo", "mensagem": "Explique o motivo com pelo menos 10 caracteres."}]
            )
        meio = re.search(r"\*\*\*\.(\d{3})\.(\d{3})-", item["solicitante_mascarado"])
        return _cpf_ficticio("111" + ("".join(meio.groups()) if meio else "000000"))

    def conversas_listar(
        self, arquivadas: bool = False, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaConversas:
        """Só as do perfil do token: fixadas primeiro, depois `atualizada_em` desc."""
        perfil = self._perfil()
        escolhidas = [c for c in self._conversas(perfil) if c["arquivada"] == arquivadas]
        escolhidas.sort(key=lambda c: c["atualizada_em"], reverse=True)
        escolhidas.sort(key=lambda c: not c["fixada"])  # estável: mantém a ordem por data
        return self._pagina(escolhidas, pagina, por_pagina)  # type: ignore[return-value]

    def conversas_criar(self, tags: list[str] | None = None, titulo: str | None = None) -> Conversa:
        """Conversa vazia; sem `titulo`, fica "Nova conversa" até a 1ª pergunta."""
        perfil = self._perfil()
        if titulo is not None and not 1 <= len(titulo) <= 120:
            self._recusar_422([{"campo": "titulo", "mensagem": "Use um nome de 1 a 120 caracteres."}])
        agora = _iso(_agora())
        conversa: dict[str, Any] = {
            "id": str(uuid.uuid4()),
            "titulo": titulo or self.TITULO_PROVISORIO,
            "tags": list(tags or []),
            "fixada": False,
            "arquivada": False,
            "criada_em": agora,
            "atualizada_em": agora,
        }
        self._conversas(perfil).append(conversa)
        self._secao("mensagens")[conversa["id"]] = []
        return copy.deepcopy(conversa)  # type: ignore[return-value]

    def conversas_obter(self, conversa_id: str) -> Conversa:
        """Conversa do próprio perfil; de outro → 404."""
        return copy.deepcopy(self._achar_conversa(self._perfil(), conversa_id))  # type: ignore[return-value]

    def conversas_atualizar(self, conversa_id: str, mudancas: Mapping[str, Any]) -> Conversa:
        """Renomeia, fixa, arquiva ou troca as tags. Corpo vazio ou título fora de 1–120 → 422."""
        conversa = self._achar_conversa(self._perfil(), conversa_id)
        permitidas = {"titulo", "fixada", "arquivada", "tags"}
        if not mudancas or not set(mudancas) <= permitidas:
            self._recusar_422([{"campo": "corpo", "mensagem": "Nada para mudar."}])
        titulo = mudancas.get("titulo")
        if "titulo" in mudancas and not (isinstance(titulo, str) and 1 <= len(titulo) <= 120):
            self._recusar_422([{"campo": "titulo", "mensagem": "Use um nome de 1 a 120 caracteres."}])
        conversa.update(copy.deepcopy(dict(mudancas)))
        conversa["atualizada_em"] = _iso(_agora())
        return copy.deepcopy(conversa)  # type: ignore[return-value]

    def conversas_excluir(self, conversa_id: str) -> None:
        """Apaga a conversa e as mensagens dela."""
        perfil = self._perfil()
        conversa = self._achar_conversa(perfil, conversa_id)
        self._conversas(perfil).remove(conversa)
        self._secao("mensagens").pop(conversa_id, None)

    def mensagens_listar(self, conversa_id: str, pagina: int = 1, por_pagina: int = 100) -> PaginaMensagens:
        """Mensagens da conversa do próprio perfil, em ordem cronológica."""
        self._achar_conversa(self._perfil(), conversa_id)
        return self._pagina(self._secao("mensagens").get(conversa_id, []), pagina, por_pagina)  # type: ignore[return-value]

    def _resposta_ficticia(self, texto: str, tags: list[str]) -> dict[str, Any]:
        """Resposta do acervo FICTÍCIO (`assistente.json`) pela palavra da pergunta; sem palavra
        conhecida, o "não encontrei" da S11 (sem citação e com oferta de solicitação, RN06)."""
        dados = _mock("assistente.json")
        palavras = set(re.findall(r"\w+", self._normalizar(texto)))
        for resposta in dados["respostas"]:
            if palavras & set(resposta["palavras"]):
                return {
                    "texto": resposta["texto"],
                    "citacoes": resposta["citacoes"],
                    "teve_evidencia": True,
                    "oferta_solicitacao": False,
                    "servico_sugerido": resposta["servico"],
                }
        return {
            "texto": dados["nao_encontrei"],
            "citacoes": [],
            "teve_evidencia": False,
            "oferta_solicitacao": True,
            "servico_sugerido": tags[0] if tags else None,
        }

    def _pedacos(self, texto: str) -> Iterator[str]:
        """O texto em pedaços de poucas palavras (os espaços e as quebras de linha vão junto)."""
        partes = re.findall(r"\S+\s*", texto)
        for inicio in range(0, len(partes), self.PALAVRAS_POR_PEDACO):
            yield "".join(partes[inicio : inicio + self.PALAVRAS_POR_PEDACO])

    def mensagens_enviar(self, conversa_id: str, entrada: MensagemEntrada) -> Iterator[EventoChat]:
        """Gerador de eventos no formato do SSE do contrato: `inicio`, `delta`…, `citacoes`, `fim`.

        Valida como a API (texto de 1 a 4000, até 3 tags) ao ler o 1º evento. Guarda a pergunta e a
        resposta na conversa e, na 1ª pergunta, troca o título provisório pelo começo do texto.
        """
        perfil = self._perfil()
        conversa = self._achar_conversa(perfil, conversa_id)
        texto = entrada.get("texto") or ""
        tags = list(entrada.get("tags") or [])
        if not 1 <= len(texto.strip()) <= 4000:
            self._recusar_422([{"campo": "texto", "mensagem": "Escreva sua pergunta."}])
        if len(tags) > 3:
            self._recusar_422([{"campo": "tags", "mensagem": "Escolha até 3 assuntos."}])
        resposta = self._resposta_ficticia(texto, tags)
        agora = _iso(_agora())
        mensagem_id = str(uuid.uuid4())
        mensagens = self._secao("mensagens").setdefault(conversa_id, [])
        mensagens.append(
            {"id": str(uuid.uuid4()), "papel": "usuario", "conteudo": texto, "tags": tags, "criada_em": agora}
        )
        mensagens.append(
            {
                "id": mensagem_id,
                "papel": "assistente",
                "conteudo": resposta["texto"],
                "citacoes": copy.deepcopy(resposta["citacoes"]),
                "teve_evidencia": resposta["teve_evidencia"],
                "feedback": None,
                "criada_em": agora,
            }
        )
        if conversa["titulo"] == self.TITULO_PROVISORIO:
            conversa["titulo"] = " ".join(texto.split())[: self.TAMANHO_TITULO]
        conversa["atualizada_em"] = agora
        yield {"tipo": "inicio", "mensagem_id": mensagem_id}
        for pedaco in self._pedacos(resposta["texto"]):
            if self.PAUSA_STREAMING_S:
                time.sleep(self.PAUSA_STREAMING_S)
            yield {"tipo": "delta", "texto": pedaco}
        yield {"tipo": "citacoes", "citacoes": copy.deepcopy(resposta["citacoes"])}
        yield {
            "tipo": "fim",
            "mensagem_id": mensagem_id,
            "teve_evidencia": resposta["teve_evidencia"],
            "oferta_solicitacao": resposta["oferta_solicitacao"],
            "servico_sugerido": resposta["servico_sugerido"],
            "bloqueada_por_guardrail": False,
        }

    def mensagens_registrar_feedback(self, conversa_id: str, mensagem_id: str, feedback: Feedback) -> None:
        """Guarda a avaliação na resposta (substitui a anterior). Só em resposta do assistente."""
        self._achar_conversa(self._perfil(), conversa_id)
        mensagens = self._secao("mensagens").get(conversa_id, [])
        mensagem = next((m for m in mensagens if m["id"] == mensagem_id and m["papel"] == "assistente"), None)
        if mensagem is None:
            raise self._erro(404, "nao-encontrado", "Não encontrado", "Mensagem não encontrada.")
        motivo = feedback.get("motivo")
        comentario = feedback.get("comentario")
        if (
            feedback.get("avaliacao") not in ("positivo", "negativo")
            or (motivo is not None and motivo not in MOTIVOS_FEEDBACK)
            or (comentario is not None and len(comentario) > 500)
        ):
            self._recusar_422([{"campo": "feedback", "mensagem": "Avaliação inválida."}])
        mensagem["feedback"] = dict(feedback)

    # -- relatório gerencial (regras em `relatorio_mock.py`, minuta-modelo sem LLM)
    def _relatorios(self, permissao: str = "relatorio:gerar") -> tuple[Any, dict[str, Any], dict[str, Any]]:
        """Confere a permissão (403) e devolve (módulo, estado, conta) com as sementes FICTÍCIAS."""
        import relatorio_mock  # aqui dentro: só o MOCK carrega o gerador fictício

        conta = _mock("usuarios.json")[self._perfil()]
        if permissao not in conta["permissoes"]:
            raise self._erro(403, "sem-permissao", "Sem permissão", "Você não pode usar os relatórios.")
        estado = self._secao("relatorios")
        relatorio_mock.semear(estado, _agora().astimezone(FUSO_CUIABA).date(), _agora())
        return relatorio_mock, estado, conta

    def _recusa(self, recusa: Any) -> ErroApi:
        return ErroApi(
            recusa.status,
            type=f"{_PREFIXO_PROBLEMA}{recusa.tipo}",
            title=recusa.titulo,
            detail=recusa.detalhe,
            correlation_id=self._registrar(),
            erros=recusa.erros,
            extras=recusa.extras,
        )

    def _no_relatorio(self, permissao: str, relatorio_id: str, acao: Callable[..., Any]) -> Any:
        modulo, estado, conta = self._relatorios(permissao)
        try:
            identificador = _uuid(relatorio_id)
        except ValueError as erro:  # a API responde 422 para id que não é UUID
            raise self._erro(422, "validacao", "Dados inválidos", "Identificador inválido.") from erro
        try:
            return acao(modulo, modulo.obter(estado, identificador), conta)
        except modulo.Recusa as recusa:
            raise self._recusa(recusa) from recusa

    def relatorios_listar(
        self, situacao: str | None = None, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaRelatorios:
        """Lista FICTÍCIA (3 sementes + as geradas na sessão)."""
        modulo, estado, _conta = self._relatorios()
        try:
            return modulo.listar(estado, situacao, pagina, por_pagina)
        except modulo.Recusa as recusa:
            raise self._recusa(recusa) from recusa

    def relatorios_gerar(self, filtros: FiltrosIndicadores, chave_idempotencia: str) -> Relatorio:
        """Snapshot do gerador do dashboard + minuta-modelo. Mesma chave e corpo → mesmo relatório."""
        modulo, estado, conta = self._relatorios()
        erros = []
        if not 16 <= len(chave_idempotencia) <= 64:
            erros.append({"campo": "Idempotency-Key", "mensagem": "Chave de 16 a 64 caracteres."})
        if any(s not in CODIGOS_SERVICO for s in filtros.get("servicos") or []):
            erros.append({"campo": "servicos", "mensagem": "Serviço fora do catálogo."})
        if any(s not in SITUACOES_SOLICITACAO for s in filtros.get("situacoes") or []):
            erros.append({"campo": "situacoes", "mensagem": "Situação desconhecida."})
        self._recusar_422(erros)
        try:
            relatorio, _repetido = modulo.gerar(
                estado, filtros, chave_idempotencia, _agora().astimezone(FUSO_CUIABA).date(), _agora()
            )
        except modulo.Recusa as recusa:
            raise self._recusa(recusa) from recusa
        return modulo.com_pode_aprovar(relatorio, modulo.obter(estado, relatorio["id"]), conta)

    def relatorios_obter(self, relatorio_id: str) -> Relatorio:
        return self._no_relatorio(
            "relatorio:gerar", relatorio_id, lambda m, item, c: m.com_pode_aprovar(m.detalhe(item), item, c)
        )

    def relatorios_versoes(self, relatorio_id: str) -> list[VersaoRelatorio]:
        return self._no_relatorio("relatorio:gerar", relatorio_id, lambda m, item, _c: m.versoes(item))

    def relatorios_editar(self, relatorio_id: str, versao_base: int, texto_markdown: str) -> Relatorio:
        return self._no_relatorio(
            "relatorio:gerar",
            relatorio_id,
            lambda m, item, conta: m.com_pode_aprovar(
                m.editar(item, versao_base, texto_markdown, conta["nome_exibicao"], _agora(), conta["id"]),
                item,
                conta,
            ),
        )

    def relatorios_diff(self, relatorio_id: str, de: int, para: int) -> DiffRelatorio:
        return self._no_relatorio("relatorio:gerar", relatorio_id, lambda m, item, _c: m.diff(item, de, para))

    def relatorios_decidir(
        self, relatorio_id: str, decisao: str, versao: int, justificativa: str | None = None
    ) -> Relatorio:
        """Decisão humana (403 sem `relatorio:aprovar`).

        RN10: quem editou a versão atual recebe 403 `segregacao-de-funcoes` (API real e MOCK).
        """
        return self._no_relatorio(
            "relatorio:aprovar",
            relatorio_id,
            lambda m, item, conta: m.com_pode_aprovar(
                m.decidir(
                    item, decisao, versao, justificativa, conta["nome_exibicao"], _agora(), conta["id"]
                ),
                item,
                conta,
            ),
        )

    def relatorios_regerar(self, relatorio_id: str) -> Relatorio:
        return self._no_relatorio(
            "relatorio:gerar",
            relatorio_id,
            lambda m, item, c: m.com_pode_aprovar(m.regerar(item, _agora()), item, c),
        )

    def relatorios_exportar(self, relatorio_id: str, formato: str = "md") -> bytes:
        """Markdown do aprovado; `pdf` → 422 (como o MVP da API). A tela só pede `md`."""
        return self._no_relatorio(
            "relatorio:gerar", relatorio_id, lambda m, item, _c: m.exportar(item, formato)
        )


# ------------------------------------------------------------------ fábrica
def modo_mock(ambiente: Mapping[str, str] | None = None) -> bool:
    """True quando `MOCK=1` (lido a cada chamada, para os testes poderem ligar e desligar).

    Levanta `ConfiguracaoInvalida` se `MOCK=1` vier com `AMBIENTE=producao`: o login de teste e os
    dados fictícios nunca podem ir ao ar.
    """
    env = os.environ if ambiente is None else ambiente
    ligado = env.get(VARIAVEL_MOCK, "").strip() == "1"
    if ligado and env.get(VARIAVEL_AMBIENTE, "").strip().lower() in AMBIENTES_SEM_MOCK:
        raise ConfiguracaoInvalida("MOCK=1 não é permitido com AMBIENTE=producao.")
    return ligado


def url_da_api(ambiente: Mapping[str, str] | None = None) -> str:
    """`API_URL` (ou o padrão local). Exige `https` fora de localhost/127.0.0.1."""
    env = os.environ if ambiente is None else ambiente
    url = env.get(VARIAVEL_URL, "").strip() or URL_PADRAO
    partes = urlsplit(url)
    if partes.scheme not in ("http", "https") or not partes.hostname:
        raise ConfiguracaoInvalida("API_URL precisa ser uma URL http(s) completa.")
    if partes.scheme != "https" and partes.hostname not in HOSTS_LOCAIS:
        raise ConfiguracaoInvalida("API_URL precisa usar https fora de localhost/127.0.0.1.")
    return url


def criar_cliente(
    obter_tokens: ObterTokens | None = None,
    *,
    guardar_tokens: GuardarTokens | None = None,
    trava: threading.Lock | None = None,
    ao_registrar_correlacao: AoRegistrarCorrelacao | None = None,
    ambiente: Mapping[str, str] | None = None,
    estado_mock: EstadoMock | None = None,
) -> ClienteMock | ClienteHttp:
    """Cliente certo para o ambiente: `ClienteMock` com `MOCK=1`, senão `ClienteHttp` em `API_URL`.

    `obter_tokens` lê os tokens da sessão a cada chamada; `trava` é a trava de refresh da sessão.
    `estado_mock` só é usado pelo `ClienteMock` (contas, desafios e sessões simulados).
    """
    env = os.environ if ambiente is None else ambiente
    obter = obter_tokens or (lambda: None)
    if modo_mock(env):
        return ClienteMock(obter(), ao_registrar_correlacao=ao_registrar_correlacao, estado=estado_mock)
    return ClienteHttp(
        url_da_api(env),
        obter,
        guardar_tokens=guardar_tokens,
        trava=trava,
        ao_registrar_correlacao=ao_registrar_correlacao,
    )
