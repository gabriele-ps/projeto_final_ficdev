"""Execução da avaliação sobre o RAG (#61) e relatório para ``docs/evidencias/avaliacao``.

``montar_rag(cliente)`` indexa o acervo do Gemini em memória (mesmo caminho do chat, #52/#53) e
``avaliar(gabarito, responder, textos)`` roda cada pergunta, sem deixar uma falha derrubar as
demais (a falha fica registrada em ``erro`` e conta como falha nas métricas, nunca como recusa).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from seplag_ia.ia.avaliacao.gabarito import ItemGabarito
from seplag_ia.ia.avaliacao.metricas import CitacaoAvaliada, K, Metrica, ResultadoPergunta, calcular_metricas
from seplag_ia.ia.carregador_prompts import carregar_prompt
from seplag_ia.ia.llm.tipos import ClienteLLM, ErroLLM
from seplag_ia.ia.rag import (
    MAX_TOKENS_ACERVO_GEMINI,
    BuscadorMemoria,
    Indexador,
    RepositorioChunksMemoria,
    carregar_acervo_gemini,
    responder_com_acervo,
)

Responder = Callable[[ItemGabarito], ResultadoPergunta]


@dataclass(frozen=True)
class RagMontado:
    buscador: BuscadorMemoria
    textos_por_documento: Mapping[str, Sequence[str]]


def montar_rag(cliente: ClienteLLM) -> RagMontado:
    """Indexa o acervo do Gemini (autorizado) em memória e devolve o buscador e os textos."""
    repo = RepositorioChunksMemoria()
    Indexador(cliente, repo, max_tokens=MAX_TOKENS_ACERVO_GEMINI).indexar(
        carregar_acervo_gemini(autorizar=True)
    )
    textos: dict[str, list[str]] = {}
    for item in repo.ativos():
        textos.setdefault(item.chunk.documento_id, []).append(item.chunk.texto)
    return RagMontado(BuscadorMemoria(repo, cliente), textos)


def responder_rag(rag: RagMontado, cliente: ClienteLLM, *, filtrar_servico: bool = False) -> Responder:
    """Adapta busca + ``responder_com_acervo`` ao formato da avaliação."""

    def responder(item: ItemGabarito) -> ResultadoPergunta:
        servicos = [item.servico] if filtrar_servico else []
        try:
            busca = rag.buscador.buscar(item.pergunta, servicos=servicos, k=K)
            recuperados = tuple(dict.fromkeys(e.item.chunk.documento_id for e in busca.encontrados))
            resposta = responder_com_acervo(
                item.pergunta, buscador=rag.buscador, cliente=cliente, servicos=servicos
            )
        except ErroLLM as erro:
            return ResultadoPergunta(id=item.id, documentos_recuperados=(), recusou=False, erro=erro.tipo)
        return ResultadoPergunta(
            id=item.id,
            documentos_recuperados=recuperados,
            recusou=not resposta.encontrado,
            motivo=resposta.motivo,
            citacoes=tuple(
                CitacaoAvaliada(documento_id=c.documento_id, trecho=c.trecho) for c in resposta.citacoes
            ),
        )

    return responder


@dataclass(frozen=True)
class RelatorioAvaliacao:
    modo: str
    gerado_em: datetime
    metricas: Mapping[str, Metrica]
    resultados: Sequence[ResultadoPergunta]
    gabarito: Sequence[ItemGabarito]
    prompt_rag: str = ""

    @property
    def n_erros(self) -> int:
        return sum(1 for r in self.resultados if r.erro is not None)

    @property
    def motivos_recusa(self) -> dict[str, int]:
        """Recusas por motivo (``sem_evidencia`` = limiar da busca; os outros = depois do modelo)."""
        contagem: dict[str, int] = {}
        for r in self.resultados:
            if r.recusou:
                chave = r.motivo or "desconhecido"
                contagem[chave] = contagem.get(chave, 0) + 1
        return dict(sorted(contagem.items()))

    def como_json(self) -> str:
        return json.dumps(
            {
                "modo": self.modo,
                "gerado_em": self.gerado_em.isoformat(timespec="seconds"),
                "prompt_rag": self.prompt_rag,
                "n_erros": self.n_erros,
                "motivos_recusa": self.motivos_recusa,
                "metricas": {k: m.model_dump() for k, m in self.metricas.items()},
                "resultados": [r.model_dump(mode="json") for r in self.resultados],
            },
            ensure_ascii=False,
            indent=2,
        )

    def como_markdown(self) -> str:
        nomes = {
            "hit_at_5": "hit@5",
            "fidelidade_citacao": "Fidelidade de citação",
            "recusa_correta": "Recusa correta",
            "recusa_indevida": "Recusa indevida (informativa)",
            "erros": "Erros técnicos (contam como falha)",
        }
        linhas = [
            f"# Avaliação do RAG — gabarito reduzido ({self.modo})",
            "",
            f"Gerado em {self.gerado_em.isoformat(timespec='seconds')} com `scripts/avaliar.py`. "
            f"Gabarito: {len(self.gabarito)} perguntas (2 por serviço SEP01–SEP10; "
            f"metade sem resposta no acervo). Prompt do RAG: `{self.prompt_rag}`.",
            "",
            "| Métrica | Valor | Numerador/denominador | Meta | Atingiu |",
            "|---|---|---|---|---|",
        ]
        for chave, m in self.metricas.items():
            valor = "—" if m.valor is None else f"{m.valor:.2f}"
            meta = "—" if m.meta is None else f"≥ {m.meta:.2f}"
            atingiu = {True: "sim", False: "não", None: "—"}[m.atingiu]
            linhas.append(
                f"| {nomes[chave]} | {valor} | {m.numerador}/{m.denominador} | {meta} | {atingiu} |"
            )
        linhas += [
            "",
            f"**Perguntas com erro técnico: {self.n_erros}.** Erro conta como falha em todas as "
            "métricas, nunca como recusa.",
            "",
            "**Recusas por motivo:** "
            + (", ".join(f"`{k}` {v}" for k, v in self.motivos_recusa.items()) or "nenhuma")
            + ". `sem_evidencia` vem do limiar da busca; `modelo_nao_encontrou` e `citacao_invalida`, "
            "da resposta do modelo.",
            "",
            "## Por pergunta",
            "",
            "| Id | Respondível | Hit@5 | Recusou | Motivo | Citações | Erro |",
            "|---|---|---|---|---|---|---|",
        ]
        por_id = {r.id: r for r in self.resultados}
        for item in self.gabarito:
            r = por_id[item.id]
            hit = (
                "—"
                if not item.respondivel
                else ("sim" if set(r.documentos_recuperados[:K]) & set(item.documentos_esperados) else "não")
            )
            linhas.append(
                f"| {item.id} | {'sim' if item.respondivel else 'não'} | {hit} "
                f"| {'sim' if r.recusou else 'não'} | {r.motivo or ''} | {len(r.citacoes)} | {r.erro or ''} |"
            )
        if self.modo == "falso":
            linhas += [
                "",
                "> **Modo falso:** embeddings e respostas do `ClienteFalso` (sem rede). Mede o",
                "> encanamento (busca por texto, citações verificadas, recusa por falta de evidência),",
                "> **não** a qualidade do modelo. Os números de entrega saem do modo `real` (`--real`,",
                "> com a chave da OpenAI).",
            ]
        return "\n".join(linhas) + "\n"


def avaliar(
    gabarito: Sequence[ItemGabarito],
    responder: Responder,
    textos_por_documento: Mapping[str, Sequence[str]],
    *,
    modo: str,
    agora: datetime | None = None,
) -> RelatorioAvaliacao:
    """Roda todas as perguntas e calcula as métricas. Uma falha inesperada fica em ``erro`` (falha)."""
    resultados: list[ResultadoPergunta] = []
    for item in gabarito:
        try:
            resultados.append(responder(item))
        except Exception as erro:  # uma pergunta não derruba a avaliação inteira
            resultados.append(
                ResultadoPergunta(
                    id=item.id, documentos_recuperados=(), recusou=False, erro=type(erro).__name__
                )
            )
    metricas = calcular_metricas(gabarito, {r.id: r for r in resultados}, textos_por_documento)
    return RelatorioAvaliacao(
        modo,
        agora or datetime.now(UTC),
        metricas,
        resultados,
        gabarito,
        prompt_rag=carregar_prompt("rag_resposta").prompt_versao,
    )
