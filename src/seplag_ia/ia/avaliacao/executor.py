"""Execução da avaliação sobre o RAG (#61) e relatório para ``docs/evidencias/avaliacao``.

``montar_rag(cliente)`` indexa o acervo do Gemini em memória (mesmo caminho do chat, #52/#53) e
``avaliar(gabarito, responder, textos)`` roda cada pergunta, sem deixar uma falha derrubar as
demais (a falha fica registrada em ``erro`` e conta como falha nas métricas, nunca como recusa).
"""

from __future__ import annotations

import json
import math
import zlib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime

from seplag_ia.ia.avaliacao.gabarito import ItemGabarito, carregar_nao_autorizados
from seplag_ia.ia.avaliacao.metricas import (
    CitacaoAvaliada,
    K,
    Metrica,
    ResultadoPergunta,
    calcular_metricas,
    intervalo_wilson,
)
from seplag_ia.ia.carregador_prompts import carregar_prompt
from seplag_ia.ia.llm.falso import ClienteFalso
from seplag_ia.ia.llm.tipos import ClienteLLM, ErroLLM
from seplag_ia.ia.rag import (
    MAX_TOKENS_ACERVO_GEMINI,
    Buscador,
    BuscadorMemoria,
    Indexador,
    RepositorioChunksMemoria,
    carregar_acervo_gemini,
    responder_com_acervo,
)
from seplag_ia.ia.rag.busca import termos

Responder = Callable[[ItemGabarito], ResultadoPergunta]

DIMENSAO_LEXICAL = 512


class ClienteLexical(ClienteFalso):
    """``ClienteFalso`` com embeddings de saco de palavras (hash dos termos, ``DIMENSAO_LEXICAL``).

    Com ``idf`` (peso por termo, calculado no acervo), termos muito frequentes no acervo ("prazo",
    "servidor", "Cuiabá") pesam menos e termos fora do acervo não pesam nada: é o que faz "previsão do
    tempo em Cuiabá" ficar longe de tudo.

    É o modo **sem custo**: determinístico e sem rede, e a similaridade tem sentido lexical (perguntas
    sobre o mesmo assunto ficam próximas; assuntos sem palavras em comum, não). **Não** substitui os
    embeddings reais: a escala da similaridade é outra (mais baixa), por isso os limiares finais se
    confirmam com ``--real``.
    """

    def __init__(self, *args, idf: Mapping[str, float] | None = None, **kwargs) -> None:  # type: ignore[no-untyped-def]
        super().__init__(*args, **kwargs)
        self._idf = idf

    def embeddings(self, textos, *, modelo=None):  # type: ignore[no-untyped-def]
        resposta = super().embeddings(textos, modelo=modelo)
        vetores = []
        for texto in self.chamadas[-1].textos:
            vetor = [0.0] * DIMENSAO_LEXICAL
            for termo in termos(texto):
                peso = 1.0 if self._idf is None else self._idf.get(termo, 0.0)
                vetor[zlib.crc32(termo.encode()) % DIMENSAO_LEXICAL] += peso
            vetores.append(vetor)
        return resposta.model_copy(update={"vetores": vetores})


@dataclass(frozen=True)
class RagMontado:
    buscador: Buscador
    textos_por_documento: Mapping[str, Sequence[str]]


def idf_do_acervo() -> dict[str, float]:
    """Peso IDF de cada termo do acervo autorizado (``log(1 + N / df)``, df = documentos com o termo)."""
    nao_autorizados = carregar_nao_autorizados()
    documentos = [d for d in carregar_acervo_gemini(autorizar=True) if d.documento_id not in nao_autorizados]
    df: dict[str, int] = {}
    for d in documentos:
        for t in set(termos(d.texto)):
            df[t] = df.get(t, 0) + 1
    return {t: math.log(1 + len(documentos) / n) for t, n in df.items()}


def montar_rag(cliente: ClienteLLM, **politica: float | int) -> RagMontado:
    """Indexa o acervo do Gemini em memória e devolve o buscador e os textos.

    Só os documentos autorizados entram (como no banco, onde ``rag.chunk_ativo`` filtra); a lista dos
    não autorizados é o retrato em ``tests/eval/documentos_nao_autorizados.json``. ``politica`` repassa
    limiares ao :class:`BuscadorMemoria` (calibração).
    """
    nao_autorizados = carregar_nao_autorizados()
    documentos = [
        d.model_copy(update={"autorizado": True})
        for d in carregar_acervo_gemini(autorizar=True)
        if d.documento_id not in nao_autorizados
    ]
    repo = RepositorioChunksMemoria()
    Indexador(cliente, repo, max_tokens=MAX_TOKENS_ACERVO_GEMINI).indexar(documentos)
    textos: dict[str, list[str]] = {}
    for item in repo.ativos():
        textos.setdefault(item.chunk.documento_id, []).append(item.chunk.texto)
    return RagMontado(BuscadorMemoria(repo, cliente, **politica), textos)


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
            sinais=tuple(busca.sinais),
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
    rotulo: str = ""
    extras: Mapping[str, object] = field(default_factory=dict)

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

    def por_categoria(self) -> dict[str, dict[str, int]]:
        """Por categoria do gabarito: total, recusadas, com resposta, com erro (diagnóstico)."""
        por_id = {r.id: r for r in self.resultados}
        saida: dict[str, dict[str, int]] = {}
        for item in self.gabarito:
            r = por_id[item.id]
            c = saida.setdefault(
                item.categoria or "geral", {"total": 0, "recusadas": 0, "respondidas": 0, "erros": 0}
            )
            c["total"] += 1
            c["erros" if r.erro else "recusadas" if r.recusou else "respondidas"] += 1
        return saida

    def como_json(self) -> str:
        return json.dumps(
            {
                "modo": self.modo,
                "gerado_em": self.gerado_em.isoformat(timespec="seconds"),
                "prompt_rag": self.prompt_rag,
                "rotulo": self.rotulo,
                "extras": dict(self.extras),
                "por_categoria": self.por_categoria(),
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
            f"# Avaliação do RAG ({self.rotulo or self.modo})",
            "",
            f"Gerado em {self.gerado_em.isoformat(timespec='seconds')} com `scripts/avaliar.py`. "
            f"Gabarito: {len(self.gabarito)} perguntas "
            f"({sum(1 for i in self.gabarito if i.respondivel)} respondíveis, "
            f"{sum(1 for i in self.gabarito if not i.respondivel)} sem resposta no acervo). "
            f"Prompt do RAG: `{self.prompt_rag}`.",
            "",
            *(f"- **{k}:** {v}" for k, v in self.extras.items()),
            "",
            "| Métrica | Valor | IC 95% (Wilson) | Numerador/denominador | Meta | Atingiu |",
            "|---|---|---|---|---|---|",
        ]
        for chave, m in self.metricas.items():
            valor = "—" if m.valor is None else f"{m.valor:.2f}"
            meta = "—" if m.meta is None else f"≥ {m.meta:.2f}"
            atingiu = {True: "sim", False: "não", None: "—"}[m.atingiu]
            ic = intervalo_wilson(m.numerador, m.denominador)
            intervalo = "—" if ic is None else f"{ic[0]:.2f} a {ic[1]:.2f}"
            linhas.append(
                f"| {nomes[chave]} | {valor} | {intervalo} | {m.numerador}/{m.denominador} "
                f"| {meta} | {atingiu} |"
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
            "## Por categoria",
            "",
            "| Categoria | Perguntas | Recusadas | Respondidas | Erros |",
            "|---|---|---|---|---|",
            *(
                f"| {cat} | {c['total']} | {c['recusadas']} | {c['respondidas']} | {c['erros']} |"
                for cat, c in self.por_categoria().items()
            ),
            "",
            "## Por pergunta",
            "",
            "`Sim`/`Cob` são a maior similaridade e a maior cobertura de termos entre os 5 primeiros trechos "
            "(base da calibração dos limiares).",
            "",
            "| Id | Categoria | Respondível | Hit@5 | Recusou | Motivo | Sim | Cob | Citações | Erro |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        por_id = {r.id: r for r in self.resultados}
        for item in self.gabarito:
            r = por_id[item.id]
            hit = (
                "—"
                if not item.respondivel
                else ("sim" if set(r.documentos_recuperados[:K]) & set(item.documentos_esperados) else "não")
            )
            sim = max((s.similaridade for s in r.sinais), default=None)
            cob = max((s.cobertura for s in r.sinais), default=None)
            linhas.append(
                f"| {item.id} | {item.categoria} | {'sim' if item.respondivel else 'não'} | {hit} "
                f"| {'sim' if r.recusou else 'não'} | {r.motivo or ''} "
                f"| {'' if sim is None else f'{sim:.2f}'} | {'' if cob is None else f'{cob:.2f}'} "
                f"| {len(r.citacoes)} | {r.erro or ''} |"
            )
        if self.modo == "falso":
            linhas += [
                "",
                "> **Modo sem custo (falso):** embeddings de saco de palavras (hash dos termos) e respostas",
                "> do `ClienteFalso`, sem rede e sem custo. A resposta falsa sempre cita o trecho [1], então",
                "> toda recusa vem da **política de evidência da busca** (`sem_evidencia`): o modo mede",
                "> essa política e o encanamento (busca, citações), **não** a qualidade do modelo",
                "> nem a escala da similaridade dos embeddings reais. Os números de entrega saem do modo",
                "> `--real` (chave da OpenAI). Não há juiz LLM: a fidelidade é checada por código (a citação",
                "> precisa estar literalmente no texto do documento citado), o que não pega resposta que",
                "> cita certo e interpreta errado; a conferência humana de uma amostra continua necessária.",
            ]
        return "\n".join(linhas) + "\n"


def avaliar(
    gabarito: Sequence[ItemGabarito],
    responder: Responder,
    textos_por_documento: Mapping[str, Sequence[str]],
    *,
    modo: str,
    agora: datetime | None = None,
    rotulo: str = "",
    extras: Mapping[str, object] | None = None,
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
        rotulo=rotulo or modo,
        extras=extras or {},
    )
