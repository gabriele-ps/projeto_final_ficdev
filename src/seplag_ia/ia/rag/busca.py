"""Busca híbrida em memória (vetor + texto) com fusão RRF e filtros (RF05, RN06, RN07; issue #53).

A versão no Postgres (:class:`~seplag_ia.ia.rag.postgres.BuscadorPostgres`, #282) faz as duas
listas em SQL e usa a mesma fusão (:func:`fundir_rrf`) e a mesma política de evidência; as duas
seguem o protocolo :class:`Buscador`.

Etapas de :meth:`BuscadorMemoria.buscar`:

1. **Filtros** (antes de pontuar, como o ``WHERE`` do ``BuscadorPostgres``): só chunks ``ativo`` e
   ``autorizado``; com ``servicos`` informados, o chunk precisa ter ao menos um deles; revogados só com
   ``incluir_revogados=True`` (RN07: contexto histórico).
2. **Vetor:** similaridade de cosseno entre o embedding da pergunta e o do chunk. A pergunta vai
   como ``str`` ao ``ClienteLLM`` e por isso é **mascarada** antes do envio.
3. **Texto:** pontuação TF-IDF sobre termos normalizados (minúsculas, sem acento, sem palavras
   vazias, radical aproximado pelos 6 primeiros caracteres). É uma aproximação do
   ``to_tsvector('portuguese', unaccent(...))`` que a versão Postgres usa (#282).
4. **Fusão RRF:** ``score = Σ 1 / (60 + posição)`` nas duas listas.
5. **Política de evidência** (:func:`tem_evidencia`, v2 da #61): um dos ``k`` primeiros chunks precisa
   ter (a) similaridade ≥ ``limiar_similaridade`` (sinal semântico forte, vale sozinho) **ou**
   (b) similaridade ≥ ``limiar_similaridade_minima`` **e** cobertura de termos ≥ ``limiar_cobertura``
   **e** ao menos ``MIN_TERMOS_COBERTOS`` termos distintos da pergunta no texto. Antes, a cobertura
   valia sozinha e "previsão do tempo em Cuiabá" passava (2 de 3 termos: "tempo" e "cuiabá"
   aparecem no acervo): cobertura lexical sem proximidade semântica não é evidência. Sem evidência,
   :class:`ResultadoBusca` vem com ``encontrado=False`` e o chamador responde "não encontrei" (RN06).
   Os limiares foram calibrados no gabarito completo (``docs/ia/avaliacao.md``).
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Mapping, Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from seplag_ia.ia.llm.tipos import ClienteLLM
from seplag_ia.ia.rag.indexador import ChunkIndexado, RepositorioChunks

K_RRF = 60
LIMIAR_SIMILARIDADE_PADRAO = 0.35
LIMIAR_SIMILARIDADE_MINIMA_PADRAO = 0.30
LIMIAR_COBERTURA_PADRAO = 0.6
MIN_TERMOS_COBERTOS_PADRAO = 2
TAMANHO_RADICAL = 6
# Termos do dia a dia que o acervo escreve de outro jeito: a consulta ganha o termo oficial entre
# parênteses (vale para o embedding, a busca textual e o prompt). Ex.: a LC 04/1990 chama de
# "licença para qualificação profissional" o que o servidor pede como "capacitação" (#255).
# Só com "licença" na pergunta: "cursos de capacitação" continua buscando "capacitação".
SINONIMOS_CONSULTA = (
    (
        re.compile(r"\blicen[cç]a\b.*\bcapacita[cç][aã]o\b", re.IGNORECASE | re.DOTALL),
        "qualificação profissional",
    ),
)

PALAVRAS_VAZIAS = frozenset(
    {
        "a",
        "ao",
        "aos",
        "as",
        "com",
        "como",
        "da",
        "das",
        "de",
        "do",
        "dos",
        "e",
        "em",
        "entre",
        "na",
        "nas",
        "no",
        "nos",
        "o",
        "os",
        "ou",
        "para",
        "pela",
        "pelas",
        "pelo",
        "pelos",
        "por",
        "qual",
        "quais",
        "que",
        "se",
        "sem",
        "sob",
        "sobre",
        "um",
        "uma",
        "umas",
        "uns",
        "eu",
        "meu",
        "minha",
        "voce",
        "posso",
        "pode",
        "preciso",
        "quero",
        "gostaria",
        "saber",
        "ser",
        "ter",
        "esta",
        "este",
        "isso",
        "essa",
        "esse",
    }
)


def termos(texto: str) -> list[str]:
    """Termos normalizados para a busca textual (sem acento, minúsculos, radical de 6 letras)."""
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii").lower()
    return [
        palavra[:TAMANHO_RADICAL]
        for palavra in re.findall(r"[a-z0-9]+", sem_acento)
        if len(palavra) >= 3 and palavra not in PALAVRAS_VAZIAS
    ]


def expandir_consulta(pergunta: str) -> str:
    """``pergunta`` com o termo oficial do acervo ao lado do termo comum (``SINONIMOS_CONSULTA``).

    Sem termo comum, devolve a pergunta igual. Não repete o termo oficial que já está nela.
    """
    extras = [
        oficial
        for padrao, oficial in SINONIMOS_CONSULTA
        if padrao.search(pergunta) and oficial.lower() not in pergunta.lower()
    ]
    return f"{pergunta} ({'; '.join(extras)})" if extras else pergunta


def cosseno(a: Sequence[float], b: Sequence[float]) -> float:
    """Similaridade de cosseno (0.0 se algum vetor for nulo ou as dimensões diferirem)."""
    if len(a) != len(b):
        return 0.0
    produto = sum(x * y for x, y in zip(a, b, strict=True))
    norma = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return produto / norma if norma else 0.0


class Encontrado(BaseModel):
    """Um chunk recuperado, com os sinais de cada busca."""

    model_config = ConfigDict(frozen=True)

    item: ChunkIndexado
    score_rrf: float
    similaridade: float
    cobertura_termos: float
    posicao_vetor: int | None
    posicao_texto: int | None


class Sinal(BaseModel):
    """Sinais de evidência de um dos ``k`` primeiros chunks (para calibrar os limiares)."""

    model_config = ConfigDict(frozen=True)

    similaridade: float
    cobertura: float
    termos_cobertos: int


class ResultadoBusca(BaseModel):
    """Resultado da busca: chunks em ordem de relevância e se há evidência suficiente.

    ``sinais`` guarda os sinais dos ``k`` primeiros chunks **mesmo sem evidência** (``encontrados``
    vem vazio nesse caso): a avaliação usa isso para calibrar os limiares sem refazer a busca.
    """

    model_config = ConfigDict(frozen=True)

    encontrados: list[Encontrado]
    encontrado: bool
    sinais: list[Sinal] = []


class Buscador(Protocol):
    """O que o chat, o Workflow e a avaliação esperam de uma busca do acervo.

    Implementações: :class:`BuscadorMemoria` (testes e modo sem banco) e
    :class:`~seplag_ia.ia.rag.postgres.BuscadorPostgres` (``rag.chunk_ativo``, #282).
    """

    @property
    def limiar_similaridade(self) -> float: ...

    def buscar(
        self,
        pergunta: str,
        *,
        servicos: Sequence[str] = (),
        incluir_revogados: bool = False,
        k: int = 5,
        candidatos: int = 20,
    ) -> ResultadoBusca: ...


def cobertura(termos_pergunta: set[str], texto: str) -> float:
    """Fração dos ``termos_pergunta`` que aparecem em ``texto`` (0.0 sem termos)."""
    if not termos_pergunta:
        return 0.0
    presentes = termos_pergunta & set(termos(texto))
    return round(len(presentes) / len(termos_pergunta), 6)


def tem_evidencia(
    similaridade: float,
    cobertura_termos: float,
    n_termos: int,
    *,
    limiar_similaridade: float,
    limiar_cobertura: float,
    limiar_similaridade_minima: float = 0.0,
    min_termos_cobertos: int = 0,
) -> bool:
    """Política de evidência de um chunk (a mesma na memória e no Postgres).

    Evidência se a similaridade ≥ ``limiar_similaridade`` **ou** (similaridade ≥
    ``limiar_similaridade_minima`` **e** cobertura ≥ ``limiar_cobertura`` **e** pelo menos
    ``min_termos_cobertos`` termos distintos da pergunta no texto; ``n_termos`` é o total de termos
    da pergunta). Com ``limiar_similaridade_minima=0`` e ``min_termos_cobertos=0`` é a política
    antiga (v1): similaridade **ou** cobertura.
    """
    if similaridade >= limiar_similaridade:
        return True
    cobertos = round(cobertura_termos * n_termos)
    return (
        similaridade >= limiar_similaridade_minima
        and cobertura_termos >= limiar_cobertura
        and cobertos >= min_termos_cobertos
    )


def fundir_rrf(
    por_vetor: Sequence[ChunkIndexado],
    por_texto: Sequence[ChunkIndexado],
    similaridades: Mapping[str, float],
    coberturas: Mapping[str, float],
    *,
    k: int,
    limiar_similaridade: float,
    limiar_cobertura: float,
    n_termos: int = 0,
    limiar_similaridade_minima: float = 0.0,
    min_termos_cobertos: int = 0,
) -> ResultadoBusca:
    """Funde as duas listas por RRF (``K_RRF``), corta em ``k`` e aplica a política de evidência.

    ``similaridades`` e ``coberturas`` são por ``chunk_id`` e precisam cobrir todos os candidatos;
    ``n_termos`` é o total de termos da pergunta (para contar os termos cobertos). Sem evidência
    (:func:`tem_evidencia` falsa para os ``k`` primeiros), ``encontrados`` vem vazio, mas ``sinais``
    mantém os sinais deles. Os padrões sem limiar mínimo e sem mínimo de termos equivalem à política v1.
    """
    pos_vetor = {c.chunk.chunk_id: i for i, c in enumerate(por_vetor, start=1)}
    pos_texto = {c.chunk.chunk_id: i for i, c in enumerate(por_texto, start=1)}
    unicos = {c.chunk.chunk_id: c for c in [*por_vetor, *por_texto]}
    encontrados = [
        Encontrado(
            item=c,
            score_rrf=sum(1 / (K_RRF + p[cid]) for p in (pos_vetor, pos_texto) if cid in p),
            similaridade=round(similaridades[cid], 6),
            cobertura_termos=coberturas[cid],
            posicao_vetor=pos_vetor.get(cid),
            posicao_texto=pos_texto.get(cid),
        )
        for cid, c in unicos.items()
    ]
    encontrados.sort(key=lambda e: (-e.score_rrf, e.item.chunk.chunk_id))
    encontrados = encontrados[:k]
    evidencia = any(
        tem_evidencia(
            e.similaridade,
            e.cobertura_termos,
            n_termos,
            limiar_similaridade=limiar_similaridade,
            limiar_cobertura=limiar_cobertura,
            limiar_similaridade_minima=limiar_similaridade_minima,
            min_termos_cobertos=min_termos_cobertos,
        )
        for e in encontrados
    )
    sinais = [
        Sinal(
            similaridade=e.similaridade,
            cobertura=e.cobertura_termos,
            termos_cobertos=round(e.cobertura_termos * n_termos),
        )
        for e in encontrados
    ]
    return ResultadoBusca(encontrados=encontrados if evidencia else [], encontrado=evidencia, sinais=sinais)


class BuscadorMemoria:
    """Busca híbrida sobre os chunks ativos de um :class:`RepositorioChunks`.

    Args:
        repositorio: de onde vêm os chunks (``ativos()``).
        cliente: gera o embedding da pergunta (mesmo modelo usado na indexação).
        modelo_embedding: precisa ser o mesmo do indexador (chunks de outro modelo são ignorados).
        limiar_similaridade / limiar_similaridade_minima / limiar_cobertura / min_termos_cobertos:
            política de "não encontrei" (veja o módulo e :func:`tem_evidencia`).
    """

    def __init__(
        self,
        repositorio: RepositorioChunks,
        cliente: ClienteLLM,
        *,
        modelo_embedding: str = "text-embedding-3-small",
        limiar_similaridade: float = LIMIAR_SIMILARIDADE_PADRAO,
        limiar_cobertura: float = LIMIAR_COBERTURA_PADRAO,
        limiar_similaridade_minima: float = LIMIAR_SIMILARIDADE_MINIMA_PADRAO,
        min_termos_cobertos: int = MIN_TERMOS_COBERTOS_PADRAO,
    ) -> None:
        self._repo = repositorio
        self._cliente = cliente
        self._modelo = modelo_embedding
        self._limiar_sim = limiar_similaridade
        self._limiar_cob = limiar_cobertura
        self._limiar_sim_min = limiar_similaridade_minima
        self._min_termos = min_termos_cobertos

    @property
    def limiar_similaridade(self) -> float:
        """Limiar de similaridade em uso (vai na saída de T1)."""
        return self._limiar_sim

    def buscar(
        self,
        pergunta: str,
        *,
        servicos: Sequence[str] = (),
        incluir_revogados: bool = False,
        k: int = 5,
        candidatos: int = 20,
    ) -> ResultadoBusca:
        """Até ``k`` chunks relevantes para ``pergunta`` (vazio e ``encontrado=False`` sem evidência).

        Entrada: pergunta do usuário (será mascarada no envio), filtros e tamanhos.
        Erros: :class:`~seplag_ia.ia.llm.tipos.ErroLLM` se o embedding da pergunta falhar.
        """
        elegiveis = [c for c in self._repo.ativos() if self._passa_filtros(c, servicos, incluir_revogados)]
        termos_pergunta = set(termos(pergunta))
        if not elegiveis or not pergunta.strip():
            return ResultadoBusca(encontrados=[], encontrado=False)

        vetor = self._cliente.embeddings([pergunta], modelo=self._modelo).vetores[0]
        similaridades = {c.chunk.chunk_id: cosseno(vetor, c.embedding) for c in elegiveis}
        por_vetor = sorted(elegiveis, key=lambda c: -similaridades[c.chunk.chunk_id])[:candidatos]

        pontos_texto, coberturas = self._pontuar_texto(elegiveis, termos_pergunta)
        por_texto = sorted(
            (c for c in elegiveis if pontos_texto[c.chunk.chunk_id] > 0),
            key=lambda c: -pontos_texto[c.chunk.chunk_id],
        )[:candidatos]

        return fundir_rrf(
            por_vetor,
            por_texto,
            similaridades,
            coberturas,
            k=k,
            limiar_similaridade=self._limiar_sim,
            limiar_cobertura=self._limiar_cob,
            n_termos=len(termos_pergunta),
            limiar_similaridade_minima=self._limiar_sim_min,
            min_termos_cobertos=self._min_termos,
        )

    # ------------------------------------------------------------------ internos

    def _passa_filtros(self, c: ChunkIndexado, servicos: Sequence[str], incluir_revogados: bool) -> bool:
        if not (c.ativo and c.autorizado) or c.modelo_embedding != self._modelo:
            return False
        if servicos and not set(servicos) & set(c.servicos):
            return False
        return incluir_revogados or not c.revogado

    @staticmethod
    def _pontuar_texto(
        elegiveis: Sequence[ChunkIndexado], termos_pergunta: set[str]
    ) -> tuple[dict[str, float], dict[str, float]]:
        contagens = {c.chunk.chunk_id: Counter(termos(c.chunk.texto)) for c in elegiveis}
        total = len(elegiveis)
        df = {t: sum(1 for cont in contagens.values() if t in cont) for t in termos_pergunta}
        pontos: dict[str, float] = {}
        coberturas: dict[str, float] = {}
        for cid, cont in contagens.items():
            presentes = [t for t in termos_pergunta if t in cont]
            pontos[cid] = sum((1 + math.log(cont[t])) * math.log(1 + total / df[t]) for t in presentes)
            coberturas[cid] = round(len(presentes) / len(termos_pergunta), 6) if termos_pergunta else 0.0
        return pontos, coberturas
