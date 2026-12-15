"""Fontes do acervo para o Workflow: T1 no formato de ``Citacao`` do contrato (#217; RF05, RN06)."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from seplag_ia.dominio.contratos import Citacao, CodigoServico
from seplag_ia.ia.rag.busca import BuscadorMemoria
from seplag_ia.ia.workflow.portas import BuscarFontes

MAX_FONTES = 5


def fontes_do_acervo(obter_buscador: Callable[[], BuscadorMemoria], *, k: int = MAX_FONTES) -> BuscarFontes:
    """``BuscarFontes`` sobre a busca híbrida do chat.

    Args:
        obter_buscador: chamado a cada busca; assim o acervo só é indexado quando uma solicitação
            precisa dele, e uma falha na indexação entra nas novas tentativas do Workflow.
        k: máximo de fontes.

    A busca é filtrada pelo serviço da solicitação (``GERAL`` busca em todo o acervo) e nunca traz
    documento revogado ou não autorizado. Sem evidência acima do limiar, devolve ``()``, e o
    dicionário sai ``encaminhar_humano`` (RN06). A consulta é mascarada pelo ``ClienteLLM``.

    Erros (da função devolvida): ``ErroLLM`` se os embeddings falharem.
    """

    def buscar(servico: CodigoServico, consulta: str) -> Sequence[Citacao]:
        servicos = () if servico is CodigoServico.GERAL else (servico.value,)
        resultado = obter_buscador().buscar(consulta, servicos=servicos, k=k)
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
