"""Calibração da política de evidência do RAG (#61) a partir dos sinais gravados na avaliação.

Cada resultado guarda a similaridade e a cobertura dos 5 primeiros trechos (``ResultadoPergunta.sinais``),
mesmo quando a busca recusou. Com isso dá para varrer combinações de limiares **sem refazer buscas
nem gastar com embeddings**: para cada combinação, uma pergunta "tem evidência" se algum dos 5
trechos passa em :func:`~seplag_ia.ia.rag.busca.tem_evidencia`.

Duas taxas, ambas só da etapa de evidência da busca (o modelo ainda pode recusar depois):

* ``recusa_correta``: perguntas sem resposta **sem** evidência / perguntas sem resposta;
* ``recusa_indevida``: perguntas respondíveis **sem** evidência / perguntas respondíveis.

A escolha é a combinação com a menor recusa indevida entre as que atingem ``recusa_correta`` ≥ meta
(desempate: o limiar mais alto, que é o mais conservador). O gabarito **não** é alterado para isso.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import product

from seplag_ia.ia.avaliacao.gabarito import ItemGabarito
from seplag_ia.ia.avaliacao.metricas import METAS, ResultadoPergunta
from seplag_ia.ia.rag.busca import tem_evidencia, termos

GRADE_SIMILARIDADE = (0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50)
GRADE_SIMILARIDADE_MINIMA = (0.0, 0.15, 0.20, 0.25, 0.30)
GRADE_COBERTURA = (0.5, 0.6, 0.75)
GRADE_MIN_TERMOS = (0, 2, 3)


@dataclass(frozen=True)
class Combinacao:
    limiar_similaridade: float
    limiar_similaridade_minima: float
    limiar_cobertura: float
    min_termos_cobertos: int
    recusa_correta: float
    recusa_indevida: float


def com_evidencia(
    pergunta: str,
    resultado: ResultadoPergunta,
    *,
    limiar_similaridade: float,
    limiar_similaridade_minima: float,
    limiar_cobertura: float,
    min_termos_cobertos: int,
) -> bool:
    """Se a pergunta teria evidência com estes limiares (usa os sinais gravados)."""
    n_termos = len(set(termos(pergunta)))
    return any(
        tem_evidencia(
            s.similaridade,
            s.cobertura,
            n_termos,
            limiar_similaridade=limiar_similaridade,
            limiar_cobertura=limiar_cobertura,
            limiar_similaridade_minima=limiar_similaridade_minima,
            min_termos_cobertos=min_termos_cobertos,
        )
        for s in resultado.sinais
    )


def varrer(
    gabarito: Sequence[ItemGabarito],
    resultados: Mapping[str, ResultadoPergunta],
    *,
    similaridades: Sequence[float] = GRADE_SIMILARIDADE,
    minimas: Sequence[float] = GRADE_SIMILARIDADE_MINIMA,
    coberturas: Sequence[float] = GRADE_COBERTURA,
    min_termos: Sequence[int] = GRADE_MIN_TERMOS,
) -> list[Combinacao]:
    """Todas as combinações da grade com as duas taxas (só as combinações coerentes: mínimo ≤ forte)."""
    respondiveis = [i for i in gabarito if i.respondivel]
    sem_resposta = [i for i in gabarito if not i.respondivel]
    saida = []
    for forte, minima, cob, mt in product(similaridades, minimas, coberturas, min_termos):
        if minima > forte:
            continue
        kw = {
            "limiar_similaridade": forte,
            "limiar_similaridade_minima": minima,
            "limiar_cobertura": cob,
            "min_termos_cobertos": mt,
        }
        recusadas = sum(1 for i in sem_resposta if not com_evidencia(i.pergunta, resultados[i.id], **kw))
        indevidas = sum(1 for i in respondiveis if not com_evidencia(i.pergunta, resultados[i.id], **kw))
        saida.append(
            Combinacao(
                forte,
                minima,
                cob,
                mt,
                round(recusadas / len(sem_resposta), 4) if sem_resposta else 0.0,
                round(indevidas / len(respondiveis), 4) if respondiveis else 0.0,
            )
        )
    return saida


def melhores(combinacoes: Sequence[Combinacao], meta: float = METAS["recusa_correta"]) -> list[Combinacao]:
    """Combinações que atingem a meta de recusa correta, da menor recusa indevida para a maior."""
    validas = [c for c in combinacoes if c.recusa_correta >= meta]
    return sorted(
        validas,
        key=lambda c: (
            c.recusa_indevida,
            -c.limiar_similaridade,
            -c.limiar_similaridade_minima,
            -c.limiar_cobertura,
            -c.min_termos_cobertos,
        ),
    )
