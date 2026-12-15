"""Fontes do acervo para o Workflow: T1 no formato de ``Citacao`` do contrato (#217; RF05, RN06)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence

from seplag_ia.dominio.contratos import Citacao, CodigoServico
from seplag_ia.ia.llm.tipos import ErroLLM
from seplag_ia.ia.rag.busca import BuscadorMemoria
from seplag_ia.ia.workflow.portas import BuscarFontes

LOGGER = logging.getLogger("seplag_ia.ia.workflow")

MAX_FONTES = 5


def fontes_do_acervo(obter_buscador: Callable[[], BuscadorMemoria], *, k: int = MAX_FONTES) -> BuscarFontes:
    """``BuscarFontes`` sobre a busca híbrida do chat.

    Args:
        obter_buscador: chamado a cada busca; assim o acervo só é indexado quando uma solicitação
            precisa dele.
        k: máximo de fontes.

    A busca é filtrada pelo serviço da solicitação (``GERAL`` busca em todo o acervo) e nunca traz
    documento revogado ou não autorizado. Sem evidência acima do limiar, devolve ``()``, e o
    dicionário sai ``encaminhar_humano`` (RN06). A consulta é mascarada pelo ``ClienteLLM``.

    **Falha não trava o pedido:** se o acervo não carregar ou os embeddings falharem (já com as
    retentativas do ``ClienteLLM`` esgotadas), o efeito é o mesmo de não achar fonte, com o log
    ``falha_busca_fontes`` só com o tipo do erro. O pedido segue para a revisão humana em vez de parar
    em ``erro_processamento``, que no MVP não tem retentativa.
    """

    def buscar(servico: CodigoServico, consulta: str) -> Sequence[Citacao]:
        servicos = () if servico is CodigoServico.GERAL else (servico.value,)
        try:
            resultado = obter_buscador().buscar(consulta, servicos=servicos, k=k)
        except (ErroLLM, OSError, ValueError, KeyError, TypeError) as erro:
            tipo = erro.tipo if isinstance(erro, ErroLLM) else type(erro).__name__
            LOGGER.warning("falha_busca_fontes", extra={"dados": {"erro_tipo": tipo}})
            return ()
        return tuple(
            Citacao(
                indice=n,
                documento_id=e.item.chunk.documento_id,
                chunk_id=e.item.chunk.chunk_id,
                titulo=e.item.titulo,
                url=e.item.url,
                trecho=e.item.chunk.texto,
                data_acesso=e.item.data_acesso,
                revogado=e.item.revogado,
            )
            for n, e in enumerate(resultado.encontrados, start=1)
        )

    return buscar
