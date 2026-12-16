"""Perguntas do chat que o acervo não respondeu, para o curador (RF24, #105).

Mesma população da T4 e do G6: resposta com ``teve_evidencia = false``, sem bloqueio do guardrail e
que não é resposta do sistema. A diferença é o texto da pergunta, que a camada gold não tem: as
mensagens ficam cifradas e a carga não tem a chave.

O texto é decifrado, mascarado e agrupado **na leitura**, e nada disso é gravado:

* não há cópia da pergunta fora da conversa, então a exclusão e a retenção valem na hora;
* só sai o que **2 ou mais pessoas** perguntaram. É a proteção para o que ``mascarar()`` deixa
  passar, como um nome sem marcador: uma pergunta única nunca aparece;
* usuário e conversa não saem daqui. O usuário serve só para contar pessoas distintas.

Cada página relê e decifra todo o período. Serve para o volume do protótipo; com muitas conversas,
seria preciso limitar o período.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol
from uuid import UUID

from seplag_ia.core.banco import Banco
from seplag_ia.core.privacidade import mascarar
from seplag_ia.core.seguranca.cifragem import Cifrador
from seplag_ia.dominio.relatorios_portas import FiltrosRelatorio

MAX_PERGUNTA = 300
MINIMO_PESSOAS = 2


@dataclass(frozen=True, slots=True)
class PerguntaLida:
    """Uma pergunta sem evidência, já decifrada. Só circula dentro do domínio."""

    usuario_id: UUID
    texto: str = field(repr=False)
    servicos: tuple[str, ...]
    data: date


@dataclass(frozen=True, slots=True)
class PerguntaSemEvidencia:
    """Schema ``PerguntaSemEvidencia``. ``frequencia`` conta pessoas, não mensagens."""

    pergunta_mascarada: str
    servico: str | None
    frequencia: int
    ultima_ocorrencia: date


class FontePerguntas(Protocol):
    """De onde vêm as perguntas (Postgres ou, nos testes, uma lista)."""

    def ler(self, filtros: FiltrosRelatorio) -> list[PerguntaLida]:
        """Perguntas sem evidência do período e dos serviços, da mais antiga para a mais nova."""
        ...


def _chave(texto: str) -> str:
    """Forma de comparar: sem acento, caixa, pontuação nem espaço repetido."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFKD", texto) if not unicodedata.combining(c))
    return " ".join(re.sub(r"[\W_]+", " ", sem_acento.casefold()).split())


def agrupar(perguntas: Iterable[PerguntaLida], servicos: tuple[str, ...] = ()) -> list[PerguntaSemEvidencia]:
    """Mascara, junta as perguntas iguais e descarta as feitas por menos de 2 pessoas.

    Entrada: perguntas em ordem de data e os serviços do filtro (vazio: todos). Saída: por frequência,
    depois pela data mais recente. O texto é o da última vez, até 300 caracteres. O serviço é o mais
    marcado nas perguntas do grupo, ou ``None`` se ninguém marcou.
    """
    grupos: dict[str, list[tuple[str, PerguntaLida]]] = {}
    for p in perguntas:
        texto = " ".join(mascarar(p.texto).split())  # antes de cortar: o corte não pode partir um CPF
        if chave := _chave(texto):
            grupos.setdefault(chave, []).append((texto, p))

    linhas = []
    for grupo in grupos.values():
        pessoas = {p.usuario_id for _, p in grupo}
        if len(pessoas) < MINIMO_PESSOAS:
            continue
        marcados = Counter(s for _, p in grupo for s in p.servicos if not servicos or s in servicos)
        linhas.append(
            PerguntaSemEvidencia(
                pergunta_mascarada=grupo[-1][0][:MAX_PERGUNTA],
                servico=min(marcados, key=lambda s: (-marcados[s], s)) if marcados else None,
                frequencia=len(pessoas),
                ultima_ocorrencia=max(p.data for _, p in grupo),
            )
        )
    linhas.sort(key=lambda x: (-x.frequencia, -x.ultima_ocorrencia.toordinal(), x.pergunta_mascarada))
    return linhas


def montar_pagina(
    fonte: FontePerguntas, filtros: FiltrosRelatorio, pagina: int, por_pagina: int
) -> dict[str, Any]:
    """Corpo da rota: ``Paginacao`` com ``filtros`` e itens ``PerguntaSemEvidencia``."""
    linhas = agrupar(fonte.ler(filtros), filtros.servicos)
    inicio = (pagina - 1) * por_pagina
    return {
        "itens": [
            {
                "pergunta_mascarada": x.pergunta_mascarada,
                "servico": x.servico,
                "frequencia": x.frequencia,
                "ultima_ocorrencia": x.ultima_ocorrencia.isoformat(),
            }
            for x in linhas[inicio : inicio + por_pagina]
        ],
        "total": len(linhas),
        "pagina": pagina,
        "por_pagina": por_pagina,
        "filtros": filtros.como_json(),
    }


# A pergunta é a mensagem logo antes da resposta: as duas são gravadas juntas (registrar_troca).
_PERGUNTAS = """
SELECT c.usuario_id, p.conteudo_cifrado, p.tags, (r.criado_em AT TIME ZONE 'America/Cuiaba')::date AS data
FROM app.mensagem r
JOIN app.conversa c ON c.id = r.conversa_id
CROSS JOIN LATERAL (
    SELECT a.papel, a.conteudo_cifrado, a.tags FROM app.mensagem a
    WHERE a.conversa_id = r.conversa_id AND a.ordem < r.ordem ORDER BY a.ordem DESC LIMIT 1
) p
WHERE r.papel = 'assistente' AND r.teve_evidencia IS FALSE
  AND NOT r.bloqueada_por_guardrail AND NOT r.resposta_do_sistema
  AND p.papel = 'usuario'
  AND r.criado_em >= (%(inicio)s::date)::timestamp AT TIME ZONE 'America/Cuiaba'
  AND r.criado_em < (%(fim)s::date + 1)::timestamp AT TIME ZONE 'America/Cuiaba'
  AND (cardinality(%(servicos)s::text[]) = 0 OR p.tags && %(servicos)s::text[])
ORDER BY r.criado_em, r.ordem
"""


class FontePerguntasPostgres:
    """Lê ``app.mensagem`` com o papel da aplicação e decifra com o cifrador das conversas."""

    def __init__(self, banco: Banco, cifrador: Cifrador) -> None:
        self.banco = banco
        self.cifrador = cifrador

    def ler(self, filtros: FiltrosRelatorio) -> list[PerguntaLida]:
        with self.banco.transacao() as conn:
            linhas = conn.execute(
                _PERGUNTAS,
                {"inicio": filtros.inicio, "fim": filtros.fim, "servicos": list(filtros.servicos)},
            ).fetchall()
        return [
            PerguntaLida(
                usuario_id=linha["usuario_id"],
                texto=self.cifrador.decifrar(bytes(linha["conteudo_cifrado"])),
                servicos=tuple(linha["tags"] or ()),
                data=linha["data"],
            )
            for linha in linhas
        ]
