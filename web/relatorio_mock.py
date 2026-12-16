"""Relatório gerencial FICTÍCIO para o `ClienteMock` (#71). Python puro, sem Streamlit.

Imita as regras do domínio (`src/seplag_ia/dominio/relatorios.py`) e os códigos de erro do router
`src/seplag_ia/api/relatorios.py`, para a web poder ser testada sem a API:

- gerar: `inicio` e `fim` obrigatórios (422), `fim < inicio` (422), mesma `Idempotency-Key` com o
  mesmo corpo devolve o mesmo relatório (`repetido=True`), com corpo diferente → 409 `conflito`;
- editar: só em `aguardando_revisao`/`em_correcao` (senão 409 `transicao-invalida`), `versao_base`
  diferente da atual → 409 `versao-desatualizada` com `versao_atual`; o validador roda de novo;
- decidir: só de `aguardando_revisao`; versão ≠ atual → 409 `versao-desatualizada`; reprovar e
  corrigir exigem justificativa (422 no campo `justificativa`); versão com o alerta
  `numero_fora_do_snapshot` não é aprovada (409 `transicao-invalida`);
- RN10 (segregação): quem salvou a última versão não aprova (403 `segregacao-de-funcoes`). A API
  real faz o mesmo desde a #202;
- versões: a situação de cada uma segue o domínio (`_resumo`): a decidida leva o destino da
  decisão, a atual leva a situação do relatório e a antiga que ninguém decidiu é `substituida`;
- regerar: de `reprovado` ou `em_correcao` (senão 409); exportar: só `aprovado` (409) e só `md`
  (`pdf` → 422, como o MVP da API; a tela nem oferece PDF).

O snapshot vem do gerador do dashboard (`painel_mock`), então os números da minuta batem com os do
painel para os mesmos filtros. A minuta é um texto-modelo com esses números, nunca um LLM.
Tudo aqui é DEMONSTRAÇÃO: nenhum número representa a SEPLAG-MT.
"""

from __future__ import annotations

import copy
import difflib
import re
import uuid
from collections.abc import Mapping, MutableMapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import painel_mock
from componentes.graficos import formatar_numero

ALERTA_NUMERO_FORA = "numero_fora_do_snapshot"
ALERTAS_QUE_BLOQUEIAM = frozenset({ALERTA_NUMERO_FORA})
EDITAVEIS = frozenset({"aguardando_revisao", "em_correcao"})
REGERAVEIS = frozenset({"reprovado", "em_correcao"})
SITUACOES = ("aguardando_revisao", "em_correcao", "aprovado", "reprovado")
DESTINO = {"aprovar": "aprovado", "reprovar": "reprovado", "corrigir": "em_correcao"}
SNAPSHOT_GRAFICOS = ("G1", "G2", "G3", "G4", "G5", "G6")
SNAPSHOT_TABELAS = ("T2", "T5", "T6")  # agregadas: nada de protocolo nem pseudônimo no snapshot
MODELO = "gpt-5.6-terra"
PROMPT = "minuta_gerencial@0.1.0"
SECOES = (
    "Resumo",
    "Indicadores",
    "Tendências observáveis",
    "Pendências",
    "Limitações dos dados",
    "Metadados",
)

MSG_PERIODO_OBRIGATORIO = "Informe o início e o fim do período."
MSG_PERIODO = "O fim do período não pode ser antes do início."
MSG_CHAVE_REUSADA = (
    "Esta Idempotency-Key já foi usada com outros filtros. Gere uma chave nova para um pedido diferente."
)
MSG_VERSAO_CONCORRENTE = "Outra pessoa salvou uma versão nova. Veja as diferenças antes de continuar."
MSG_JUSTIFICATIVA = "Informe a justificativa para reprovar ou pedir correção."
MSG_BLOQUEADA = (
    "Esta versão tem número que não está nos dados do relatório. Edite o texto, regere ou reprove."
)
MSG_SEGREGACAO = "Quem editou a última versão não pode aprová-la. Peça a outro gestor."
MSG_SEM_APROVAR = "Seu perfil não aprova relatórios."
MSG_FORA_DA_REVISAO = "O relatório não está aguardando revisão."
MSG_EXPORTAR_NAO_APROVADO = "Só o relatório aprovado pode ser exportado."
MSG_SO_MARKDOWN = "Nesta versão só há exportação em Markdown (formato md)."
MSG_NAO_ENCONTRADO = "Relatório não encontrado."
MSG_VERSAO_NAO_ENCONTRADA = "Versão do relatório não encontrada."
MSG_TEXTO_VAZIO = "Escreva o texto do relatório."


@dataclass
class Recusa(Exception):
    """Erro que o `ClienteMock` converte em `ErroApi` (mesmo `status` e `tipo` da API)."""

    status: int
    tipo: str
    titulo: str
    detalhe: str
    erros: list[dict[str, str]] = field(default_factory=list)
    extras: dict[str, Any] = field(default_factory=dict)


def _transicao(situacao: str, destino: str) -> Recusa:
    return Recusa(
        409,
        "transicao-invalida",
        "Transição de estado inválida",
        f'O relatório está em "{situacao}" e não pode ir para "{destino}".',
        extras={"situacao_atual": situacao},
    )


def _iso(instante: datetime) -> str:
    return instante.strftime("%Y-%m-%dT%H:%M:%SZ")


# ------------------------------------------------------------------ snapshot e minuta
def _registros(visualizacao: Mapping[str, Any]) -> list[dict[str, Any]]:
    nomes = [c["nome"] for c in visualizacao["colunas"]]
    return [dict(zip(nomes, linha, strict=False)) for linha in visualizacao["linhas"]]


def montar_snapshot(filtros: painel_mock.Filtros, hoje: date) -> dict[str, Any]:
    """Formato de `gold.snapshot_indicadores` (#112): filtros, indicadores e visualizações (registros)."""
    visualizacoes = {}
    titulos = {}
    for codigo in SNAPSHOT_GRAFICOS + SNAPSHOT_TABELAS:
        vis = painel_mock.visualizacao(codigo, filtros, hoje)
        visualizacoes[codigo] = _registros(vis)
        titulos[codigo] = vis["titulo"]
    indicadores = [
        {k: i[k] for k in ("codigo", "nome", "valor", "unidade", "numerador", "denominador")}
        for i in painel_mock.indicadores(filtros, hoje)
    ]
    return {
        "filtros": filtros.como_contrato(),
        "versao_dados": painel_mock.versao_dados(hoje),
        "indicadores": indicadores,
        "visualizacoes": visualizacoes,
        "titulos": titulos,
    }


def _valor(indicador: Mapping[str, Any]) -> str:
    valor = indicador.get("valor")
    if valor is None:
        return "sem base de cálculo"
    texto = formatar_numero(float(valor))
    return {"percentual": f"{texto}%", "dolares": f"US$ {texto}", "horas": f"{texto} h"}.get(
        indicador.get("unidade", ""), texto
    )


def redigir_minuta(snapshot: Mapping[str, Any], rodada: int = 1) -> str:
    """Minuta-modelo com as seções fixas do §8.4, só com números do snapshot (sem LLM)."""
    indicadores = {i["codigo"]: i for i in snapshot["indicadores"]}
    filtros = snapshot["filtros"]
    inicio = date.fromisoformat(filtros["inicio"]).strftime("%d/%m/%Y")
    fim = date.fromisoformat(filtros["fim"]).strftime("%d/%m/%Y")
    total = indicadores.get("solicitacoes_recebidas", {})
    linhas_indicadores = [f"- {i['nome']}: {_valor(i)}." for i in snapshot["indicadores"]]
    g2 = snapshot["visualizacoes"].get("G2") or []
    maior = (
        f"O serviço com mais pedidos foi {g2[0]['servico']}, com {formatar_numero(g2[0]['quantidade'])}."
        if g2
        else "Não houve pedidos formais no período."
    )
    abertas = indicadores.get("em_analise", {})
    abertura = "Minuta gerada pela IA" if rodada == 1 else f"Minuta regerada pela IA (rodada {rodada})"
    return "\n".join(
        [
            "## Resumo",
            "",
            f"{abertura} para o período de {inicio} a {fim}, com dados FICTÍCIOS de demonstração. "
            f"Foram recebidas {_valor(total)} solicitações.",
            "",
            "## Indicadores",
            "",
            *linhas_indicadores,
            "",
            "## Tendências observáveis",
            "",
            maior,
            "",
            "## Pendências",
            "",
            f"Ficaram {_valor(abertas)} solicitações em análise no fim do período.",
            "",
            "## Limitações dos dados",
            "",
            "Dados fictícios do protótipo. Perguntas do chat não têm situação: o filtro de situação "
            "não vale para elas.",
            "",
            "## Metadados",
            "",
            f"Versão dos dados: {snapshot['versao_dados']}. Modelo: {MODELO}. Prompt: {PROMPT}.",
        ]
    )


_NUMERO = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)*(?![\w])")


def _numeros_do_snapshot(valor: Any) -> list[float]:
    if isinstance(valor, bool):
        return []
    if isinstance(valor, int | float):
        return [float(valor)]
    if isinstance(valor, Mapping):
        return [n for v in valor.values() for n in _numeros_do_snapshot(v)]
    if isinstance(valor, list | tuple):
        return [n for v in valor for n in _numeros_do_snapshot(v)]
    if isinstance(valor, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", valor):
        return [float(parte) for parte in valor.split("-")]
    return []


def _ler_numero(texto: str) -> float:
    if "," in texto:
        return float(texto.replace(".", "").replace(",", "."))
    if re.fullmatch(r"\d{1,3}(\.\d{3})+", texto):
        return float(texto.replace(".", ""))
    return float(texto)


def validar(texto: str, snapshot: Mapping[str, Any]) -> list[str]:
    """Validador simplificado do §8.4: número do texto que não está no snapshot → alerta."""
    conhecidos = _numeros_do_snapshot(snapshot) + [float(n) for n in range(1, 10)]  # rodada, listas
    for identificador in (MODELO, PROMPT, str(snapshot.get("versao_dados", ""))):
        texto = texto.replace(identificador, " ")  # metadados técnicos não são números do relatório
    for bruto in _NUMERO.findall(texto):
        numero = _ler_numero(bruto)
        if not any(abs(numero - c) <= 0.051 or abs(numero - round(c)) < 1e-9 for c in conhecidos):
            return [ALERTA_NUMERO_FORA]
    return []


# ------------------------------------------------------------------ estado
def _relatorios(estado: MutableMapping[str, Any]) -> dict[str, dict[str, Any]]:
    return estado.setdefault("itens", {})


def _versao(
    numero: int, texto: str, origem: str, editor: str | None, agora: datetime, alertas: Sequence[str]
) -> dict[str, Any]:
    return {
        "versao": numero,
        "texto_markdown": texto,
        "origem": origem,
        "editado_por": editor,
        "criada_em": _iso(agora),
        "situacao": "aguardando_revisao",
        "alertas": list(alertas),
        "rodada": 1,
    }


def _novo(
    filtros: painel_mock.Filtros, hoje: date, agora: datetime, identificador: str | None = None
) -> dict[str, Any]:
    snapshot = montar_snapshot(filtros, hoje)
    texto = redigir_minuta(snapshot)
    return {
        "id": identificador or str(uuid.uuid4()),
        "situacao": "aguardando_revisao",
        "filtros": filtros.como_contrato(),
        "criado_em": _iso(agora),
        "snapshot": snapshot,
        "versoes": [_versao(1, texto, "ia", None, agora, validar(texto, snapshot))],
        "revisao": None,
    }


# IDs fixos das sementes (os testes usam).
SEMENTE_PENDENTE = "7a1f0c52-0000-4000-8000-000000000071"
SEMENTE_BLOQUEADA = "7a1f0c52-0000-4000-8000-000000000072"
SEMENTE_APROVADA = "7a1f0c52-0000-4000-8000-000000000073"
EDITOR_SEMENTE = "Servidor Fictício"


def semear(estado: MutableMapping[str, Any], hoje: date, agora: datetime) -> None:
    """Três relatórios de exemplo (uma vez por sessão): aguardando revisão com 2 versões, um com o
    alerta que bloqueia a aprovação e um aprovado do mês anterior."""
    if estado.get("semeado"):
        return
    estado["semeado"] = True
    itens = _relatorios(estado)
    ontem = agora - timedelta(days=1)

    pendente = _novo(painel_mock.filtros_efetivos(hoje), hoje, ontem, SEMENTE_PENDENTE)
    texto = pendente["versoes"][0]["texto_markdown"].replace(
        "## Pendências\n\n", "## Pendências\n\nRevisar com a equipe as solicitações paradas. "
    )
    pendente["versoes"].append(_versao(2, texto, "edicao_humana", EDITOR_SEMENTE, ontem, []))
    itens[pendente["id"]] = pendente

    inicio_semana = hoje - timedelta(days=6)
    bloqueada = _novo(
        painel_mock.filtros_efetivos(hoje, inicio_semana, hoje, ("SEP01",)), hoje, agora, SEMENTE_BLOQUEADA
    )
    versao = bloqueada["versoes"][0]
    versao["texto_markdown"] = versao["texto_markdown"].replace(
        "## Tendências observáveis\n\n", "## Tendências observáveis\n\nA procura cresceu 4321 vezes. "
    )
    versao["alertas"] = validar(versao["texto_markdown"], bloqueada["snapshot"])
    itens[bloqueada["id"]] = bloqueada

    fim_mes = hoje.replace(day=1) - timedelta(days=1)
    aprovado = _novo(
        painel_mock.filtros_efetivos(hoje, fim_mes.replace(day=1), fim_mes),
        hoje,
        agora - timedelta(days=3),
        SEMENTE_APROVADA,
    )
    aprovado["situacao"] = "aprovado"
    aprovado["versoes"][0]["situacao"] = "aprovado"
    aprovado["revisao"] = {
        "decisao": "aprovar",
        "revisor": "Carla",
        "decidido_em": _iso(agora - timedelta(days=2)),
        "versao": 1,
    }
    itens[aprovado["id"]] = aprovado


# ------------------------------------------------------------------ respostas no formato do contrato
def resumo(item: Mapping[str, Any]) -> dict[str, Any]:
    """Schema `RelatorioResumo`."""
    return {
        "id": item["id"],
        "situacao": item["situacao"],
        "filtros": copy.deepcopy(item["filtros"]),
        "versao_atual": item["versoes"][-1]["versao"],
        "criado_em": item["criado_em"],
    }


def detalhe(item: Mapping[str, Any]) -> dict[str, Any]:
    """Schema `Relatorio` (versão atual)."""
    atual = item["versoes"][-1]
    corpo = resumo(item) | {
        "texto_markdown": atual["texto_markdown"],
        "versao_dados": item["snapshot"]["versao_dados"],
        "snapshot": copy.deepcopy(item["snapshot"]),
        "indicadores_usados": [i["codigo"] for i in item["snapshot"]["indicadores"]],
        "alertas": list(atual["alertas"]),
        "revisao": copy.deepcopy(item["revisao"]),
    }
    corpo["modelo"] = MODELO  # modelo e prompt da geração (valem para o relatório, não por versão)
    corpo["prompt_versao"] = PROMPT
    return corpo


def com_pode_aprovar(
    corpo: dict[str, Any], item: Mapping[str, Any], conta: Mapping[str, Any]
) -> dict[str, Any]:
    """Acrescenta `pode_aprovar`/`motivo_nao_pode_aprovar` para quem pediu, como a API (#202)."""
    atual = item["versoes"][-1]
    motivo = None
    if "relatorio:aprovar" not in conta.get("permissoes", []):
        motivo = MSG_SEM_APROVAR
    elif item["situacao"] != "aguardando_revisao":
        motivo = MSG_FORA_DA_REVISAO
    elif atual.get("editor_id") and atual.get("editor_id") == conta.get("id"):
        motivo = MSG_SEGREGACAO
    elif ALERTAS_QUE_BLOQUEIAM & set(atual["alertas"]):
        motivo = MSG_BLOQUEADA
    return corpo | {"pode_aprovar": motivo is None, "motivo_nao_pode_aprovar": motivo}


def obter(estado: MutableMapping[str, Any], relatorio_id: str) -> dict[str, Any]:
    item = _relatorios(estado).get(relatorio_id)
    if item is None:
        raise Recusa(404, "nao-encontrado", "Não encontrado", MSG_NAO_ENCONTRADO)
    return item


def listar(
    estado: MutableMapping[str, Any], situacao: str | None, pagina: int, por_pagina: int
) -> dict[str, Any]:
    if situacao is not None and situacao not in SITUACOES:
        raise Recusa(
            422,
            "validacao",
            "Dados inválidos",
            "Situação desconhecida.",
            [{"campo": "situacao", "mensagem": "Situação desconhecida."}],
        )
    ordem = list(_relatorios(estado).values())  # mesmo instante: o criado depois vem antes
    itens = [
        i for _, i in sorted(enumerate(ordem), key=lambda par: (par[1]["criado_em"], par[0]), reverse=True)
    ]
    filtrados = [i for i in itens if situacao is None or i["situacao"] == situacao]
    inicio = (pagina - 1) * por_pagina
    return {
        "itens": [resumo(i) for i in filtrados[inicio : inicio + por_pagina]],
        "total": len(filtrados),
        "pagina": pagina,
        "por_pagina": por_pagina,
    }


def gerar(
    estado: MutableMapping[str, Any], corpo: Mapping[str, Any], chave: str, hoje: date, agora: datetime
) -> tuple[dict[str, Any], bool]:
    """(relatório, repetido)."""
    erros = [
        {"campo": campo, "mensagem": MSG_PERIODO_OBRIGATORIO}
        for campo in ("inicio", "fim")
        if not corpo.get(campo)
    ]
    if erros:
        raise Recusa(422, "validacao", "Dados inválidos", MSG_PERIODO_OBRIGATORIO, erros)
    inicio, fim = date.fromisoformat(str(corpo["inicio"])), date.fromisoformat(str(corpo["fim"]))
    if fim < inicio:
        raise Recusa(
            422, "validacao", "Dados inválidos", MSG_PERIODO, [{"campo": "fim", "mensagem": MSG_PERIODO}]
        )
    servicos = tuple(corpo.get("servicos") or ())
    situacoes = tuple(corpo.get("situacoes") or ())
    filtros = painel_mock.filtros_efetivos(hoje, inicio, fim, servicos, situacoes)
    chaves = estado.setdefault("chaves", {})
    if chave in chaves:
        anterior_id, anterior_filtros = chaves[chave]
        if anterior_filtros != filtros.como_contrato():
            raise Recusa(409, "conflito", "Conflito", MSG_CHAVE_REUSADA)
        return detalhe(_relatorios(estado)[anterior_id]), True
    item = _novo(filtros, hoje, agora)
    _relatorios(estado)[item["id"]] = item
    chaves[chave] = (item["id"], filtros.como_contrato())
    return detalhe(item), False


def _situacao_da_versao(item: Mapping[str, Any], versao: Mapping[str, Any]) -> str:
    """Como `_resumo` do domínio: decidida → destino; atual → situação do relatório; senão `substituida`."""
    if versao["situacao"] in DESTINO.values():
        return str(versao["situacao"])
    if versao is item["versoes"][-1]:
        return str(item["situacao"])
    return "substituida"


def versoes(item: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Schema `VersaoResumo`, em ordem crescente."""
    return [
        {k: v[k] for k in ("versao", "criada_em", "origem", "editado_por")}
        | {"situacao": _situacao_da_versao(item, v)}
        for v in item["versoes"]
    ]


def editar(
    item: dict[str, Any], versao_base: int, texto: str, editor: str, agora: datetime, editor_id: str = ""
) -> dict[str, Any]:
    if item["situacao"] not in EDITAVEIS:
        raise _transicao(item["situacao"], "aguardando_revisao")
    atual = item["versoes"][-1]
    if versao_base != atual["versao"]:
        raise Recusa(
            409,
            "versao-desatualizada",
            "Versão desatualizada",
            MSG_VERSAO_CONCORRENTE,
            extras={"versao_atual": atual["versao"]},
        )
    if not texto.strip():
        raise Recusa(
            422,
            "validacao",
            "Dados inválidos",
            MSG_TEXTO_VAZIO,
            [{"campo": "texto_markdown", "mensagem": MSG_TEXTO_VAZIO}],
        )
    nova = _versao(
        atual["versao"] + 1, texto, "edicao_humana", editor, agora, validar(texto, item["snapshot"])
    )
    nova["editor_id"] = editor_id
    item["versoes"].append(nova)
    item["situacao"] = "aguardando_revisao"
    return detalhe(item)


def decidir(
    item: dict[str, Any],
    decisao: str,
    versao: int,
    justificativa: str | None,
    revisor: str,
    agora: datetime,
    revisor_id: str = "",
) -> dict[str, Any]:
    destino = DESTINO.get(decisao)
    if destino is None:
        raise Recusa(
            422,
            "validacao",
            "Dados inválidos",
            "Decisão desconhecida.",
            [{"campo": "decisao", "mensagem": "Decisão desconhecida."}],
        )
    if item["situacao"] != "aguardando_revisao":
        raise _transicao(item["situacao"], destino)
    atual = item["versoes"][-1]
    if versao != atual["versao"]:
        raise Recusa(
            409,
            "versao-desatualizada",
            "Versão desatualizada",
            MSG_VERSAO_CONCORRENTE,
            extras={"versao_atual": atual["versao"]},
        )
    motivo = (justificativa or "").strip() or None
    if decisao != "aprovar" and (motivo is None or len(motivo) < 5):
        raise Recusa(
            422,
            "validacao",
            "Dados inválidos",
            MSG_JUSTIFICATIVA,
            [{"campo": "justificativa", "mensagem": MSG_JUSTIFICATIVA}],
        )
    # RN10, igual à API real (#202).
    if decisao == "aprovar" and revisor_id and atual.get("editor_id") == revisor_id:
        raise Recusa(403, "segregacao-de-funcoes", "Segregação de funções", MSG_SEGREGACAO)
    if decisao == "aprovar" and ALERTAS_QUE_BLOQUEIAM & set(atual["alertas"]):
        raise Recusa(
            409,
            "transicao-invalida",
            "Transição de estado inválida",
            MSG_BLOQUEADA,
            extras={"situacao_atual": item["situacao"]},
        )
    item["situacao"] = destino
    atual["situacao"] = destino
    item["revisao"] = {
        "decisao": decisao,
        "revisor": revisor,
        "decidido_em": _iso(agora),
        "versao": atual["versao"],
    }
    if motivo:
        item["revisao"]["justificativa"] = motivo
    return detalhe(item)


def regerar(item: dict[str, Any], agora: datetime) -> dict[str, Any]:
    if item["situacao"] not in REGERAVEIS:
        raise _transicao(item["situacao"], "aguardando_revisao")
    atual = item["versoes"][-1]
    rodada = atual.get("rodada", 1) + 1
    texto = redigir_minuta(item["snapshot"], rodada)
    nova = _versao(atual["versao"] + 1, texto, "ia", None, agora, validar(texto, item["snapshot"]))
    nova["rodada"] = rodada
    item["versoes"].append(nova)
    item["situacao"] = "aguardando_revisao"
    return detalhe(item)


def diff(item: Mapping[str, Any], de: int, para: int) -> dict[str, Any]:
    """Schema `Diff`: diff unificado do texto e o campo alterado."""
    por_numero = {v["versao"]: v for v in item["versoes"]}
    if de not in por_numero or para not in por_numero:
        raise Recusa(404, "nao-encontrado", "Não encontrado", MSG_VERSAO_NAO_ENCONTRADA)
    antes, depois = por_numero[de]["texto_markdown"], por_numero[para]["texto_markdown"]
    unificado = "\n".join(
        difflib.unified_diff(
            antes.splitlines(),
            depois.splitlines(),
            fromfile=f"versão {de}",
            tofile=f"versão {para}",
            lineterm="",
        )
    )
    alteracoes = []
    if antes != depois:
        alteracoes.append({"campo": "texto_markdown", "tipo": "alterado", "antes": None, "depois": None})
    if por_numero[de]["alertas"] != por_numero[para]["alertas"]:
        alteracoes.append(
            {
                "campo": "alertas",
                "tipo": "alterado",
                "antes": por_numero[de]["alertas"],
                "depois": por_numero[para]["alertas"],
            }
        )
    return {"de": de, "para": para, "alteracoes": alteracoes, "diff_unificado": unificado}


def exportar(item: Mapping[str, Any], formato: str) -> bytes:
    if formato not in ("md", "pdf"):
        raise Recusa(
            422,
            "validacao",
            "Dados inválidos",
            "Formato desconhecido.",
            [{"campo": "formato", "mensagem": "Formato desconhecido."}],
        )
    if formato == "pdf":
        raise Recusa(
            422,
            "validacao",
            "Dados inválidos",
            MSG_SO_MARKDOWN,
            [{"campo": "formato", "mensagem": MSG_SO_MARKDOWN}],
        )
    if item["situacao"] != "aprovado":
        raise Recusa(
            409,
            "conflito",
            "Conflito",
            MSG_EXPORTAR_NAO_APROVADO,
            extras={"situacao_atual": item["situacao"]},
        )
    return item["versoes"][-1]["texto_markdown"].encode("utf-8")
