"""Fontes do acervo para o Workflow: T1 no formato de ``Citacao`` do contrato (#217; RF05, RN06)."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping, Sequence

from seplag_ia.core.privacidade import mascarar
from seplag_ia.dominio.contratos import Citacao, CodigoServico
from seplag_ia.ia.extracao import TextoExtraido
from seplag_ia.ia.llm.tipos import ErroLLM
from seplag_ia.ia.rag.busca import BuscadorMemoria, expandir_consulta
from seplag_ia.ia.solicitacao import extrair_campos, fontes_de
from seplag_ia.ia.solicitacao.campos import sem_acento
from seplag_ia.ia.solicitacao.regras import ROTULOS
from seplag_ia.ia.workflow.portas import BuscarFontes

LOGGER = logging.getLogger("seplag_ia.ia.workflow")

MAX_FONTES = 5
CAMPOS_DA_CONSULTA = ("tipo_licenca", "consignataria", "concurso")
"""Campos que dizem o assunto do pedido. Matrícula, mês, ano e processo não ajudam a achar fonte."""
TAMANHO_TRECHO_ANEXOS = 400
TAMANHO_MAXIMO_CONSULTA = 1000


def montar_consulta(
    descricao: str,
    extraidos: Sequence[TextoExtraido] = (),
    campos_formulario: Mapping[str, object] | None = None,
    complementacoes: Sequence[str] = (),
) -> str:
    """Consulta do RAG para a minuta: o pedido inteiro, não só a descrição (#268).

    Entrada: descrição, texto extraído dos anexos (transcrição, PDF, OCR...), campos do formulário
    e complementações. Saída: descrição + complementações + campos de assunto achados sem LLM
    (:data:`CAMPOS_DA_CONSULTA`, ex.: ``tipo_licenca``) + até :data:`TAMANHO_TRECHO_ANEXOS`
    caracteres dos anexos, tudo **mascarado**, com no máximo :data:`TAMANHO_MAXIMO_CONSULTA`
    caracteres e passado por :func:`expandir_consulta` ("capacitação" acha "qualificação
    profissional"). Assim "segue anexo" com um áudio sobre qualificação profissional busca
    qualificação profissional. O texto vira só consulta de busca, nunca instrução (regra 6).
    """
    partes = [descricao.strip(), *(c.strip() for c in complementacoes)]
    achados = extrair_campos(fontes_de(descricao, extraidos), campos_formulario)
    ja_dito = sem_acento(" ".join(partes))
    partes += [
        f"{ROTULOS[c]}: {achados[c].valor}."
        for c in CAMPOS_DA_CONSULTA
        if c in achados and sem_acento(achados[c].valor) not in ja_dito  # não repete a descrição
    ]
    texto_anexos = " ".join(" ".join(p.texto.split()) for a in extraidos for p in a.partes)
    partes.append(texto_anexos[:TAMANHO_TRECHO_ANEXOS])
    consulta = mascarar(" ".join(p for p in partes if p))[:TAMANHO_MAXIMO_CONSULTA]
    return expandir_consulta(consulta)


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
