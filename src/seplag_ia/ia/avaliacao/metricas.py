"""Métricas do RAG (#61): hit@5, fidelidade de citação e taxa de recusa correta.

Definições (numerador / denominador):
    * **hit@5**: perguntas respondíveis com ao menos um ``documento_esperado`` entre os 5 primeiros
      documentos recuperados / perguntas respondíveis. Meta ≥ 0,85.
    * **fidelidade de citação**: respostas dadas (não recusadas) em que **toda** citação é
      verificável, ou seja, o ``documento_id`` existe e o trecho citado está no texto indexado
      daquele documento / respostas dadas com ao menos uma citação. Resposta sem citação conta
      como infiel. Meta ≥ 0,90.
    * **recusa correta**: perguntas sem resposta no acervo que o sistema recusou ("não encontrei")
      / perguntas sem resposta. Meta ≥ 0,90.
    * Informativo: **recusa indevida** = respondíveis recusadas / respondíveis.
    * À parte: **erros** = perguntas com ``erro`` (falha técnica: LLM fora do ar, sem cota,
      exceção) / todas as perguntas.

**Erro conta como falha, nunca como recusa:** uma pergunta com ``erro`` continua no denominador
de hit@5, fidelidade de citação e recusa correta, mas nunca soma no numerador. Assim, uma rodada
com a OpenAI fora do ar não bate a meta de recusa correta sem ninguém ter recusado nada.
Denominador zero → métrica ``None`` (nunca 0 por falta de dado).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field

from seplag_ia.ia.avaliacao.gabarito import ItemGabarito
from seplag_ia.ia.rag.busca import Sinal

K = 5
METAS = {"hit_at_5": 0.85, "fidelidade_citacao": 0.90, "recusa_correta": 0.90}


class CitacaoAvaliada(BaseModel):
    model_config = ConfigDict(frozen=True)

    documento_id: str
    trecho: str


class ResultadoPergunta(BaseModel):
    """O que o sistema avaliado fez com uma pergunta."""

    model_config = ConfigDict(frozen=True)

    id: str
    documentos_recuperados: tuple[str, ...] = Field(description="Em ordem de relevância, sem repetição.")
    recusou: bool
    citacoes: tuple[CitacaoAvaliada, ...] = ()
    erro: str | None = None
    sinais: tuple[Sinal, ...] = Field(
        default=(),
        description="Sinais de evidência (similaridade, cobertura) dos 5 primeiros trechos (calibração).",
    )
    motivo: str | None = Field(
        default=None,
        description=(
            "Motivo do RAG: respondida | sem_evidencia | modelo_nao_encontrou | citacao_invalida "
            "(None com erro técnico). Não entra nas métricas; serve para analisar as recusas."
        ),
    )


class Metrica(BaseModel):
    model_config = ConfigDict(frozen=True)

    valor: float | None
    numerador: int
    denominador: int
    meta: float | None = None

    @property
    def atingiu(self) -> bool | None:
        if self.meta is None or self.valor is None:
            return None
        return self.valor >= self.meta


def intervalo_wilson(sucessos: int, total: int, z: float = 1.96) -> tuple[float, float] | None:
    """Intervalo de confiança de 95% de Wilson para uma proporção (``None`` sem amostra).

    Com poucas perguntas o intervalo é largo: 9/10 vai de ~0,60 a ~0,98. É a limitação honesta de um
    gabarito pequeno, e por isso o relatório mostra o intervalo ao lado do valor.
    """
    if total <= 0:
        return None
    p = sucessos / total
    denominador = 1 + z * z / total
    centro = (p + z * z / (2 * total)) / denominador
    margem = z * ((p * (1 - p) / total + z * z / (4 * total * total)) ** 0.5) / denominador
    return round(max(0.0, centro - margem), 4), round(min(1.0, centro + margem), 4)


def _metrica(num: int, den: int, meta: float | None = None) -> Metrica:
    return Metrica(valor=round(num / den, 4) if den else None, numerador=num, denominador=den, meta=meta)


def _normalizar(texto: str) -> str:
    return " ".join(texto.split()).casefold()


def citacao_verificavel(c: CitacaoAvaliada, textos_por_documento: Mapping[str, Sequence[str]]) -> bool:
    """O trecho citado aparece (espaços normalizados) num texto indexado do mesmo documento."""
    trecho = _normalizar(c.trecho.rstrip("…").strip())
    return bool(trecho) and any(
        trecho in _normalizar(t) for t in textos_por_documento.get(c.documento_id, ())
    )


def calcular_metricas(
    gabarito: Sequence[ItemGabarito],
    resultados: Mapping[str, ResultadoPergunta],
    textos_por_documento: Mapping[str, Sequence[str]],
) -> dict[str, Metrica]:
    """As 3 métricas com meta, a recusa indevida (informativa) e os erros (à parte).

    Pergunta com ``erro`` conta como falha: fica no denominador e nunca no numerador.
    """
    respondiveis = [i for i in gabarito if i.respondivel]
    sem_resposta = [i for i in gabarito if not i.respondivel]

    def ok(id_: str) -> ResultadoPergunta | None:
        r = resultados[id_]
        return None if r.erro is not None else r

    def recusou(id_: str) -> bool:
        r = ok(id_)
        return r is not None and r.recusou

    hits = sum(
        1
        for i in respondiveis
        if (r := ok(i.id)) and set(r.documentos_recuperados[:K]) & set(i.documentos_esperados)
    )
    com_erro = [i for i in gabarito if resultados[i.id].erro is not None]
    respondidas = [resultados[i.id] for i in gabarito if ok(i.id) and not recusou(i.id)]
    fieis = sum(
        1
        for r in respondidas
        if r.citacoes and all(citacao_verificavel(c, textos_por_documento) for c in r.citacoes)
    )
    recusas_certas = sum(1 for i in sem_resposta if recusou(i.id))
    recusas_indevidas = sum(1 for i in respondiveis if recusou(i.id))
    return {
        "hit_at_5": _metrica(hits, len(respondiveis), METAS["hit_at_5"]),
        "fidelidade_citacao": _metrica(fieis, len(respondidas) + len(com_erro), METAS["fidelidade_citacao"]),
        "recusa_correta": _metrica(recusas_certas, len(sem_resposta), METAS["recusa_correta"]),
        "recusa_indevida": _metrica(recusas_indevidas, len(respondiveis)),
        "erros": _metrica(len(com_erro), len(gabarito)),
    }
