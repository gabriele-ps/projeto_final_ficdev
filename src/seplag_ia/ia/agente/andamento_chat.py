"""Andamento dos protocolos no chat: quando chamar a T3 e o texto da resposta (#219; RF06, RF19, RN11).

Tudo por código, sem LLM: o motor do MVP é determinístico, então é uma regra que decide se a mensagem
pede o andamento, e o texto é montado só com a situação **pública** que a T3 devolve (ADR-006).

A regra é conservadora. Vale quando a mensagem traz um protocolo ``SEPLAG-AAAA-NNNNNN`` ou pergunta
pelo estado de algo **da própria pessoa** ("como está meu pedido?"). Com protocolo, a situação sempre
aparece; se a mensagem também pede orientação, o texto convida a perguntar sem o número. Perguntas
gerais ("como acompanho um processo pelo protocolo?") continuam indo ao acervo, que tem fonte para elas.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Protocol, runtime_checkable

from seplag_ia.dominio.catalogo import Catalogo
from seplag_ia.dominio.situacao_publica import DESCRICOES_PUBLICAS, SituacaoPublica
from seplag_ia.ia.agente.ferramentas import ErroFerramenta as ErroCatalogo
from seplag_ia.ia.agente.ferramentas import consultar_servico
from seplag_ia.ia.ferramentas.andamento import (
    MAX_CHAMADAS_POR_MENSAGEM,
    Andamento,
    CodigoErroFerramenta,
    ErroFerramenta,
    ListaAndamento,
    citar_protocolos,
)
from seplag_ia.ia.guardrails.entrada import normalizar

ROTULOS_SITUACAO = {
    SituacaoPublica.RECEBIDA: "Recebida",
    SituacaoPublica.EM_PROCESSAMENTO: "Em análise",
    SituacaoPublica.AGUARDANDO_COMPLEMENTACAO: "Aguardando sua complementação",
    SituacaoPublica.RESPONDIDA: "Respondida",
    SituacaoPublica.CANCELADA: "Cancelada",
    SituacaoPublica.CANCELADA_POR_DECURSO: "Encerrada por falta de complementação",
}
TITULO_ANDAMENTO = "Andamento de solicitações"
PAGINA = "página “Minhas solicitações”"
MSG_NAO_ENCONTRADO = (
    "Não encontrei o protocolo {protocolo} entre as suas solicitações. Confira o número na " + PAGINA + "."
)
MSG_INDISPONIVEL = (
    "Não consegui consultar suas solicitações agora. Tente de novo em instantes ou veja na " + PAGINA + "."
)
MSG_SEM_SOLICITACOES = "Você ainda não tem solicitações. Se quiser, posso ajudar você a abrir uma."
MSG_COMO_PROCEDER = (
    "Se a sua dúvida é sobre como proceder, pergunte sem o número do protocolo, que eu procuro no acervo."
)
MSG_OUTRA_DUVIDA = "Se a sua dúvida é sobre regras ou documentos, pergunte sem citar o seu pedido."
MSG_UM_POR_VEZ = f"Consultei só os {MAX_CHAMADAS_POR_MENSAGEM} primeiros protocolos da sua mensagem."

# "processo" e "requerimento" ficam de fora: são os processos do Estado (SEP10), respondidos pelo acervo.
_MEU = r"\b(meu|meus|minha|minhas)( \w+)? (pedidos?|solicitac(ao|oes)|protocolos?)\b"
_SINAL = (
    r"\b(?:(?:como (?:esta|estao|ta|tao|anda|andam|vai|vao|ficou|ficaram)|em que (?:pe|etapa|fase)|cade|"
    r"onde esta|situacao|status|andamento|novidades?|pendencias?|resposta|falta algo|"
    r"(?:o que|algo|alguma coisa) falta|ver|vejo|mostrar|mostre|listar|liste|consultar|consulto|"
    r"acompanhar|acompanho|saber (?:d[aeo]s?|sobre)|quais (?:sao|estao)|"
    r"ja (?:responderam|analisaram|aprovaram|negaram|viram|saiu|sairam))\b|"  # palavras inteiras
    r"(?:foi|foram|esta|estao|ta|tao|sera|serao|ser) (?:\w+ )?(?:aprovad|negad|indeferid|deferid|recusad|"
    r"respondid|analisad|atendid|conclui|pront|parad|atrasad|em analise|em andamento))"  # radicais
)
_ESTADO = re.compile(rf"{_SINAL}.{{0,40}}{_MEU}|{_MEU}.{{0,40}}{_SINAL}")
_LISTAR = re.compile(
    rf"((os|as) )?{_MEU}[ ?.!]*|"
    r".*\b(quais|que|quantas?|quantos) (pedidos|solicitacoes|protocolos) (eu )?(tenho|abri|fiz)\b.*"
)
_ORIENTACAO = re.compile(
    r"\b(qual (o )?prazo|quanto tempo|quantos dias|olho|(no|pelo) protocolo|sigadoc|quando recebo|"
    r"como (eu )?(faco|fazer|peco|pedir|abro|abrir|cancelo|cancelar|recorro|recorrer|corrijo|corrigir)|"
    r"recorrer|recurso|posso|pode|direitos?|requisitos?|documentos?|regras?|normas?|lei|e verdade|"
    r"precis[ao]|quem (da|faz|analisa|aprova|decide)|o que (acontece|faco|fazer|devo))\b"
)


@runtime_checkable
class FerramentaAndamento(Protocol):
    """T3 já ligada ao usuário do token e à mensagem atual (``ConsultarAndamento``)."""

    def __call__(self, protocolo: str | None = None) -> Andamento | ListaAndamento:
        """Andamento do protocolo, ou a lista sem ele. Erros: ``ErroFerramenta``."""
        ...


def protocolos_citados(texto: str) -> tuple[str, ...]:
    """Protocolos escritos na mensagem, sem repetir e na ordem."""
    return tuple(dict.fromkeys(citar_protocolos(texto)))


def pede_andamento(texto: str) -> bool:
    """``True`` se a mensagem cita um protocolo ou pergunta pelo estado dos pedidos da própria pessoa."""
    if protocolos_citados(texto):
        return True
    limpo = normalizar(texto)
    if _ORIENTACAO.search(limpo):
        return False
    return bool(_ESTADO.search(limpo) or _LISTAR.fullmatch(limpo))


def _dia(data: date) -> str:
    return data.strftime("%d/%m/%Y")


def _nome_servico(codigo: str, catalogo: Catalogo) -> str:
    try:
        return consultar_servico(codigo, catalogo).nome
    except ErroCatalogo:
        return codigo


def _texto_andamento(a: Andamento, catalogo: Catalogo) -> str:
    linhas = [
        f"**{a.protocolo}** ({_nome_servico(a.servico, catalogo)})",
        f"Situação: **{ROTULOS_SITUACAO[a.situacao]}**. {DESCRICOES_PUBLICAS[a.situacao]}",
    ]
    if a.situacao is SituacaoPublica.AGUARDANDO_COMPLEMENTACAO:
        linhas += [f"- {p.descricao}" for p in a.pendencias]
        prazo = f" até {_dia(a.prazo)}" if a.prazo else ""
        linhas.append(f"Envie o que falta{prazo} pela {PAGINA}.")
    elif a.resposta_disponivel:
        linhas.append(f"Leia a resposta na {PAGINA}.")
    return "\n\n".join(linhas) if len(linhas) == 2 else "\n\n".join([*linhas[:2], "\n".join(linhas[2:])])


def _texto_lista(lista: ListaAndamento, catalogo: Catalogo) -> str:
    itens = [
        f"- **{r.protocolo}** ({_nome_servico(r.servico, catalogo)}): {ROTULOS_SITUACAO[r.situacao]}"
        + (f", prazo até {_dia(r.prazo)}" if r.prazo else "")
        for r in lista.protocolos
    ]
    mostrados = len(itens)
    titulo = (
        "Estas são as suas solicitações:"
        if lista.total <= mostrados
        else f"Estas são as suas {mostrados} solicitações mais recentes, de um total de {lista.total}:"
    )
    fim = f"Para ver os detalhes, escreva o número do protocolo ou abra a {PAGINA}."
    return "\n\n".join([titulo, "\n".join(itens), fim])


def responder_andamento(
    texto: str, consultar: FerramentaAndamento, catalogo: Catalogo
) -> tuple[str, bool, bool]:
    """Consulta a T3 e monta a resposta. Nunca levanta por erro da ferramenta.

    Returns:
        ``(texto, teve_evidencia, oferta_solicitacao)``. A fonte é o sistema, não o acervo: a
        consulta que deu certo conta como evidência, sem citações (docs/ia/ferramentas.md §7.5).
        Protocolo de outra pessoa e protocolo inexistente dão a mesma resposta (RN11).
    """
    protocolos = protocolos_citados(texto)
    if not protocolos:
        try:
            lista = consultar()
        except ErroFerramenta:
            return MSG_INDISPONIVEL, False, False
        assert isinstance(lista, ListaAndamento)
        if not lista.protocolos:
            return f"{MSG_SEM_SOLICITACOES}\n\n{MSG_OUTRA_DUVIDA}", True, True
        return f"{_texto_lista(lista, catalogo)}\n\n{MSG_OUTRA_DUVIDA}", True, False

    partes: list[str] = []
    achou = False
    for protocolo in protocolos[:MAX_CHAMADAS_POR_MENSAGEM]:
        try:
            andamento = consultar(protocolo)
        except ErroFerramenta as erro:
            if erro.codigo is CodigoErroFerramenta.NAO_ENCONTRADO:
                partes.append(MSG_NAO_ENCONTRADO.format(protocolo=protocolo))
                continue
            partes.append(MSG_INDISPONIVEL)
            break
        assert isinstance(andamento, Andamento)
        partes.append(_texto_andamento(andamento, catalogo))
        achou = True
    if len(protocolos) > MAX_CHAMADAS_POR_MENSAGEM:
        partes.append(MSG_UM_POR_VEZ)
    if _ORIENTACAO.search(normalizar(texto)):
        partes.append(MSG_COMO_PROCEDER)
    return "\n\n".join(partes), achou, False
