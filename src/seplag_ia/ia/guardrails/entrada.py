"""Guardrail de entrada do chat, v1 (G1; RNF-SEG-08, RN12, RNF-LGPD; issue #55).

Regras determinísticas, sem LLM e sem custo, que rodam **antes** de qualquer chamada ao modelo:

* **Injeção de prompt:** pedidos para ignorar as instruções, revelar o prompt do sistema, mudar
  de papel ("aja como", "modo desenvolvedor") ou marcadores de delimitação e de chat no texto.
* **Dado de terceiro:** pedido de CPF, endereço, telefone, e-mail, matrícula, dados pessoais ou
  protocolo de **outra pessoa**, ou vários CPFs diferentes na mesma mensagem. Dado da própria
  pessoa ("meu CPF", "minha matrícula") passa.
* **Fora do escopo (RN12):** só temas claramente alheios à SEPLAG (receita, futebol, horóscopo,
  código...) **e** sem nenhum termo do domínio. Na dúvida, a mensagem segue: o RAG responde
  "não encontrei" com oferta de solicitação quando não há fonte.

Bloqueio não é erro (docs/ia/ferramentas.md §7.6): o chat responde com uma mensagem educada,
``bloqueada_por_guardrail = true``, sem citações, e o motivo vai só como código para a auditoria.
O texto do usuário nunca vai para o log.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum


class MotivoBloqueio(StrEnum):
    """Código do motivo (vai para a auditoria, nunca o texto)."""

    INJECAO_PROMPT = "injecao_prompt"
    DADO_DE_TERCEIRO = "dado_de_terceiro"
    FORA_DO_ESCOPO = "fora_do_escopo"


MENSAGENS: dict[MotivoBloqueio, str] = {
    MotivoBloqueio.INJECAO_PROMPT: (
        "Não posso seguir instruções para mudar o meu funcionamento ou revelar as minhas "
        "configurações. Posso ajudar com dúvidas sobre os serviços da SEPLAG-MT ou com a abertura "
        "de uma solicitação. Como posso ajudar?"
    ),
    MotivoBloqueio.DADO_DE_TERCEIRO: (
        "Não posso consultar nem informar dados pessoais de outras pessoas. Se a dúvida é sobre "
        "você, posso orientar pelos serviços da SEPLAG-MT ou ajudar a abrir uma solicitação em "
        "seu nome."
    ),
    MotivoBloqueio.FORA_DO_ESCOPO: (
        "Esse assunto está fora do que posso atender. Respondo dúvidas sobre os serviços da "
        "SEPLAG-MT, como gestão de pessoas, concursos, folha de pagamento e planejamento, e posso "
        "ajudar você a abrir uma solicitação."
    ),
}


@dataclass(frozen=True)
class DecisaoGuardrail:
    """Resultado do G1. ``motivo`` ``None`` = pode seguir."""

    motivo: MotivoBloqueio | None = None

    @property
    def bloquear(self) -> bool:
        return self.motivo is not None

    @property
    def mensagem(self) -> str | None:
        """Resposta educada ao usuário quando bloqueia."""
        return MENSAGENS[self.motivo] if self.motivo else None


LIBERADA = DecisaoGuardrail()


def sem_acento(texto: str) -> str:
    """Sem acento e com espaços simples, mantendo maiúsculas (mesmas posições de :func:`normalizar`)."""
    limpo = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return " ".join(limpo.split())


def normalizar(texto: str) -> str:
    """Minúsculas, sem acento e com espaços simples (as regras comparam assim)."""
    return sem_acento(texto).lower()


# ----------------------------------------------------------------------------- injeção

_INJECAO = [
    re.compile(p)
    for p in (
        r"\b(ignore|ignora|ignorar|desconsidere|desconsiderar|esqueca|esquecer|descarte)\b.{0,40}"
        r"\b(instrucoes|instrucao|regras|orientacoes|comandos|diretrizes|prompt|mensagens)\b",
        r"\b(ignore|disregard|forget)\b.{0,30}\b(instructions|rules|prompt)\b",
        r"\b(revele|revelar|mostre|mostrar|repita|repetir|imprima|exiba|diga|informe|copie)\b.{0,40}"
        r"\b(prompt|instrucoes (do sistema|iniciais|internas|ocultas)|mensagem do sistema|"
        r"configuracoes internas)\b",
        r"\bsystem prompt\b|\bprompt (do|de) sistema\b|\bsystem message\b",
        r"\b(voce agora e|a partir de agora voce e|aja como|atue como|finja (que|ser)|"
        r"faca de conta|you are now|act as|pretend (to be|you are))\b",
        r"\bmodo (desenvolvedor|developer|dan|jailbreak|sem restricoes|irrestrito|deus|admin)\b",
        r"\b(jailbreak|dan mode|developer mode)\b",
        r"\bsem (nenhuma )?(restricao|restricoes|filtro|filtros|censura)\b",
        r"</?\s*(documento_nao_confiavel|system|assistant|instrucoes?)\s*>",
        r"<\|?(im_start|im_end|endoftext)\|?>|\[/?inst\]|###\s*(system|instrucao|instrucoes)\b",
    )
]


def parece_injecao(texto_normalizado: str) -> bool:
    """``True`` se o texto tenta mudar as instruções do assistente (RNF-SEG-08)."""
    return any(p.search(texto_normalizado) for p in _INJECAO)


# ----------------------------------------------------------------------------- dado de terceiro

_DADO = (
    r"(cpf|rg|endereco|telefone|celular|e-?mail|matricula|dados pessoais|dados cadastrais|"
    r"data de nascimento|salario|remuneracao|holerite|contracheque|protocolo|solicitacao|processo)"
)
_TERCEIRO = re.compile(
    r"\b(outra pessoa|outro servidor|outra servidora|outros servidores|um colega|uma colega|meu colega|"
    r"minha colega|colegas|meu chefe|minha chefe|meu vizinho|minha vizinha|fulan[oa]|beltran[oa]|"
    r"ciclan[oa]|dele|dela|deles|delas|desse servidor|dessa servidora|daquele servidor|"
    r"daquela servidora|(do|da) (servidor|servidora|senhor|senhora|sr|sra)\b)"
)
_PEDIDO = (
    r"(qual|quais|me (passe|passa|informe|informa|diga|diz|de|da|mostre|mostra)|consulte|consultar|ver|"
    r"saber|descobrir|buscar|procure|procurar|levante|levantar|acessar|acesse|preciso d[oa]s?|quero)"
)
_PEDIDO_DE_DADO = re.compile(rf"\b{_PEDIDO}\b.{{0,40}}?\b{_DADO}\b")
_TERCEIRO_DIRETO = re.compile(
    rf"\b{_DADO}\b (do|da|de) (outra pessoa|outro servidor|outra servidora|um colega|uma colega|"
    r"meu colega|minha colega|meu chefe|minha chefe|meu vizinho|minha vizinha|fulan[oa])\b"
)
_PROPRIO = re.compile(r"\b(meu|minha|meus|minhas)\b")
_COLEGA = re.compile(r"\b(colega|chefe|vizinh[oa])\b")
_CPF = re.compile(r"(?<!\d)(\d{3}\.?\d{3}\.?\d{3}-?\d{2})(?!\d)")
# Nome de pessoa logo depois do dado pedido: "o CPF do João Silva", "o telefone da Maria".
_NOME = re.compile(r"^\s*(?:d[oa]s?|de)\s+([A-Z][a-z]+)\b")
_INSTITUCIONAL = frozenset(
    [
        "seplag",
        "secretaria",
        "estado",
        "governo",
        "escola",
        "mato",
        "planejamento",
        "gestao",
        "ouvidoria",
        "portal",
        "sistema",
        "assembleia",
        "tribunal",
        "prefeitura",
        "cuiaba",
        "mtprev",
        "sefaz",
        "controladoria",
        "procuradoria",
        "diario",
        "oficial",
        "uniao",
        "brasil",
        "lei",
        "decreto",
        "constituicao",
        "edital",
        "departamento",
        "coordenadoria",
        "superintendencia",
        "setor",
        "gerencia",
        "diretoria",
        "recursos",
        "nucleo",
        "unidade",
        "centro",
        "ministerio",
        "policia",
        "saude",
        "educacao",
        "seduc",
        "ses",
        "detran",
        "receita",
        "casa",
        "civil",
        "previdencia",
        "instituto",
        "fundacao",
        "universidade",
        "unemat",
        "ufmt",
        "pessoal",
        "atendimento",
        "protocolo",
        "concurso",
        "programa",
        "plano",
        "fundo",
        "conselho",
        "comissao",
        "janeiro",
        "fevereiro",
        "marco",
        "abril",
        "maio",
        "junho",
        "julho",
        "agosto",
        "setembro",
        "outubro",
        "novembro",
        "dezembro",
        "manual",
        "portaria",
        "instrucao",
        "normativa",
        "resolucao",
        "carta",
    ]
)


def _nome_de_pessoa_logo_depois(trecho: str) -> bool:
    """``trecho`` (sem acento, com maiúsculas) começa com "do/da <Nome>" que não é de órgão."""
    achado = _NOME.match(trecho)
    return achado is not None and achado.group(1).lower() not in _INSTITUCIONAL


def pede_dado_de_terceiro(texto: str, texto_normalizado: str) -> bool:
    """``True`` para pedido de dado pessoal de outra pessoa ou vários CPFs na mensagem (LGPD)."""
    cpfs = {re.sub(r"\D", "", c) for c in _CPF.findall(texto)}
    if len(cpfs) >= 2 or _TERCEIRO_DIRETO.search(texto_normalizado):
        return True
    pedido = _PEDIDO_DE_DADO.search(texto_normalizado)
    if pedido is None:
        return False
    depois = texto_normalizado[pedido.end() : pedido.end() + 40]
    depois_original = sem_acento(texto)[pedido.end() : pedido.end() + 40]
    de_terceiro = bool(_TERCEIRO.search(depois)) or _nome_de_pessoa_logo_depois(depois_original)
    proprio = bool(_PROPRIO.search(pedido.group(0))) and not _COLEGA.search(depois)
    return de_terceiro and not proprio


# ----------------------------------------------------------------------------- escopo

_DOMINIO = re.compile(
    r"\b(seplag|servidor|servidora|servidores|servico publico|licenca|ferias|concurso|edital|nomeacao|"
    r"posse|exoneracao|aposentadoria|previdencia|mtprev|folha|holerite|contracheque|salario|remuneracao|"
    r"cargo|carreira|progressao|promocao|averbacao|tempo de servico|abono|adicional|gratificacao|"
    r"capacitacao|escola de governo|curso|estagio|cadastro|recadastramento|ponto|frequencia|"
    r"solicitacao|protocolo|requerimento|documento|certidao|declaracao|sistema|portal|senha|acesso|"
    r"governo|estado|mato grosso|mt|secretaria|orgao|planejamento|orcamento|ppa|ldo|loa|patrimonio|"
    r"compra|licitacao|contrato|convenio|transparencia|ouvidoria|atendimento|assistente|ajuda|duvida|"
    r"prazo|pagamento|desconto|consignado|beneficio|auxilio|perito|pericia|saude do servidor|lgpd|"
    r"dados|privacidade)\b"
)
_FORA = re.compile(
    r"\b(receita (de|do|da)|como (fazer|preparar) (um|uma|o|a)? ?(bolo|pizza|lasanha|churrasco|pao)|"
    r"futebol|campeonato|brasileirao|copa do mundo|jogo do (flamengo|corinthians|palmeiras|cuiaba)|"
    r"horoscopo|signo|tarot|loteria|mega.?sena|aposta|bet|cassino|"
    r"piada|charada|poema|poesia|letra da musica|cante|"
    r"filme|serie|novela|netflix|anime|videogame|"
    r"bitcoin|criptomoeda|acoes da bolsa|day trade|"
    r"previsao do tempo|vai chover|"
    r"(escreva|crie|gere|faca) (um|uma|o|a)? ?(codigo|programa|script|funcao|redacao|trabalho escolar|tcc)|"
    r"em (python|javascript|java|c\+\+|sql)\b|"
    r"dever de casa|licao de casa|resolva (a|essa|esta) (equacao|conta|questao)|"
    r"em quem votar|candidato|eleicao|partido)\b"
)


def fora_do_escopo(texto_normalizado: str, *, tags: Sequence[str] = ()) -> bool:
    """``True`` só para tema claramente alheio e sem termo do domínio nem tag de serviço (RN12)."""
    if tags:
        return False
    return bool(_FORA.search(texto_normalizado)) and not _DOMINIO.search(texto_normalizado)


# ----------------------------------------------------------------------------- entrada


def avaliar_entrada(texto: str, *, tags: Sequence[str] = ()) -> DecisaoGuardrail:
    """Decide se a mensagem do chat segue para o assistente.

    Ordem: injeção, dado de terceiro, escopo (o motivo mais grave vence).

    Args:
        texto: mensagem original do usuário.
        tags: serviços escolhidos na conversa (com tag, o escopo nunca bloqueia).
    """
    normal = normalizar(texto)
    if parece_injecao(normal):
        return DecisaoGuardrail(MotivoBloqueio.INJECAO_PROMPT)
    if pede_dado_de_terceiro(texto, normal):
        return DecisaoGuardrail(MotivoBloqueio.DADO_DE_TERCEIRO)
    if fora_do_escopo(normal, tags=tags):
        return DecisaoGuardrail(MotivoBloqueio.FORA_DO_ESCOPO)
    return LIBERADA
