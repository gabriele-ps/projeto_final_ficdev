"""Regras puras do Assistente (S08–S12, #66). Sem Streamlit: testadas direto.

**Texto do assistente é não confiável** (vem do LLM, pode repetir trecho de documento com
injeção). A web nunca o transforma em HTML nem em link: `texto_seguro` escapa todo o Markdown
(link, imagem, HTML, ícone, cor, fórmula) e só mantém as quebras de linha. Os únicos links da
resposta são os das fontes, montados aqui por `linha_citacao` a partir de `Citacao.url`, e só
quando a URL é `https` segura (`url_publicavel`).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from cliente_api import Citacao, Conversa, EventoChat, Mensagem, Servico

from componentes.solicitacoes import data_br, url_publicavel
from componentes.texto import escapar_markdown

MAX_TAGS = 3  # `MensagemEntrada.tags` (maxItems 3); o `st.pills` não limita sozinho
MAX_SUGESTOES = 3
MAX_PERGUNTA = 4000  # `MensagemEntrada.texto`
TITULO_BASE = "Assistente SEPLAG"
# S11: texto da proposta da Experiência (fluxos §4.2), usado só se a API mandar a resposta vazia.
TEXTO_SEM_EVIDENCIA = (
    "Não encontrei isso nas fontes oficiais que consulto. Para não passar uma informação errada, "
    "posso registrar seu pedido para a equipe da SEPLAG-MT analisar."
)
# `Feedback.motivo` → texto do wireframe S09.
MOTIVOS: dict[str, str] = {
    "incorreta": "Incorreta",
    "incompleta": "Incompleta",
    "sem_fonte": "Sem fonte",
    "dificil_de_entender": "Difícil de entender",
    "fora_do_tema": "Fora do tema",
    "outro": "Outro",
}


def texto_seguro(texto: str | None) -> str:
    """Texto da API pronto para `st.markdown`: tudo escapado, quebras de linha mantidas.

    `[x](javascript:...)`, `![img](...)`, `<img onerror=...>`, `:red[...]` e `$...$` aparecem como
    texto. Funciona pedaço a pedaço (streaming), porque o escape é feito caractere a caractere.
    """
    return escapar_markdown(texto).replace("\r\n", "\n").replace("\n", "  \n")


def limitar_tags(tags: Sequence[str] | None) -> tuple[list[str], bool]:
    """As até 3 primeiras tags e se alguma passou do limite (a web avisa "Escolha até 3 assuntos.")."""
    lista = list(tags or [])
    return lista[:MAX_TAGS], len(lista) > MAX_TAGS


def titulo_painel(nomes_tags: Sequence[str]) -> str:
    """Título do painel: "Assistente SEPLAG", com " · ‹assunto›" quando há assunto escolhido."""
    return f"{TITULO_BASE} · {', '.join(nomes_tags)}" if nomes_tags else TITULO_BASE


def sugestoes(catalogo: Iterable[Servico], tags: Sequence[str], limite: int = MAX_SUGESTOES) -> list[str]:
    """Perguntas de exemplo do chat vazio (wireframe S08), só as de `Servico.perguntas_exemplo`.

    Com assunto marcado, as dos serviços marcados; sem assunto, uma de cada serviço, até o limite
    (serviços diferentes). Lista vazia ou ausente: nada. A web nunca escreve perguntas.
    """
    por_codigo = {s["codigo"]: s for s in catalogo}
    escolhidos = [por_codigo[t] for t in tags if t in por_codigo] if tags else list(por_codigo.values())
    listas = [
        [p for p in s.get("perguntas_exemplo") or [] if isinstance(p, str) and p.strip()] for s in escolhidos
    ]
    # Com assunto: todas as do assunto. Sem assunto: a 1ª de cada serviço (serviços diferentes).
    candidatas = [p for lista in listas for p in lista] if tags else [lista[0] for lista in listas if lista]
    return list(dict.fromkeys(candidatas))[:limite]


def rotulos_unicos(titulos: Sequence[str]) -> list[str]:
    """Títulos de conversa sem repetição (nome acessível único): o 2º igual vira "‹título› (2)"."""
    vistos: dict[str, int] = {}
    unicos = []
    for titulo in titulos:
        vistos[titulo] = vistos.get(titulo, 0) + 1
        unicos.append(titulo if vistos[titulo] == 1 else f"{titulo} ({vistos[titulo]})")
    return unicos


def ordenar_conversas(conversas: Iterable[Conversa]) -> tuple[list[Conversa], list[Conversa]]:
    """(fixadas, recentes) na ordem que a API mandou (fixadas primeiro, depois as mais novas)."""
    lista = list(conversas)
    return [c for c in lista if c["fixada"]], [c for c in lista if not c["fixada"]]


def linha_citacao(citacao: Citacao) -> str:
    """Fonte para `st.markdown` (wireframe S09): "[n] ‹título› (abre em outra aba) · página ‹p› ·
    acesso em DD/MM/AAAA". O título só vira link quando a URL é `https` segura; tudo vai escapado."""
    titulo = escapar_markdown(citacao.get("titulo") or citacao.get("documento_id") or "Documento")
    url = citacao.get("url")
    fonte = f"[{titulo} (abre em outra aba)]({url})" if url_publicavel(url) else titulo
    partes = [f"\\[{int(citacao.get('indice') or 0)}\\] {fonte}"]
    pagina = citacao.get("pagina")
    if isinstance(pagina, int):
        partes.append(f"página {pagina}")
    acesso = data_br(citacao.get("data_acesso"))
    if acesso:
        partes.append(f"acesso em {acesso}")
    return " · ".join(partes)


@dataclass
class ColetorResposta:
    """Lê os eventos do `mensagens_enviar` e guarda o que chegou (S09).

    `fluxo(eventos)` devolve só os pedaços de texto (já escapados) para o `st.write_stream`; o resto
    (id, citações, `fim`, `erro`) fica nos atributos. Sem `fim` ou com `erro`, a resposta foi
    interrompida: `texto` tem o que chegou até ali.
    """

    mensagem_id: str | None = None
    partes: list[str] = field(default_factory=list)
    citacoes: list[Citacao] = field(default_factory=list)
    fim: EventoChat | None = None
    problema: dict[str, Any] | None = None

    @property
    def texto(self) -> str:
        return "".join(self.partes)

    @property
    def completa(self) -> bool:
        return self.fim is not None and self.problema is None

    def fluxo(self, eventos: Iterable[EventoChat]) -> Iterator[str]:
        for evento in eventos:
            tipo = evento.get("tipo")
            if tipo == "inicio":
                self.mensagem_id = str(evento.get("mensagem_id") or "") or None
            elif tipo == "delta":
                pedaco = str(evento.get("texto") or "")
                if pedaco:
                    self.partes.append(pedaco)
                    yield texto_seguro(pedaco)
            elif tipo == "citacoes":
                self.citacoes = list(evento.get("citacoes") or [])
            elif tipo == "fim":
                self.fim = evento
                self.mensagem_id = str(evento.get("mensagem_id") or self.mensagem_id or "") or None
                return
            elif tipo == "erro":
                self.problema = dict(evento.get("problema") or {})
                return

    def extras(self) -> dict[str, Any]:
        """O que o `fim` traz e a `Mensagem` não guarda (oferta, serviço sugerido, guardrail)."""
        fim = self.fim or {}
        return {
            "oferta_solicitacao": bool(fim.get("oferta_solicitacao")),
            "servico_sugerido": fim.get("servico_sugerido"),
            "bloqueada_por_guardrail": bool(fim.get("bloqueada_por_guardrail")),
        }


def oferece_solicitacao(mensagem: Mensagem, extras: Mapping[str, Any] | None) -> bool:
    """Mostra "Abrir solicitação formal"? Pelo `fim` (`oferta_solicitacao`) ou, no histórico, quando a
    resposta não teve evidência (RN06)."""
    if extras is not None:
        return bool(extras.get("oferta_solicitacao"))
    return mensagem.get("teve_evidencia") is False


def ultima_pergunta(mensagens: Iterable[Mensagem]) -> str:
    """Texto da última mensagem da pessoa (descrição pré-preenchida da S13)."""
    perguntas = [m["conteudo"] for m in mensagens if m["papel"] == "usuario"]
    return perguntas[-1] if perguntas else ""


def servico_da_conversa(extras: Mapping[str, Any] | None, tags: Sequence[str]) -> str | None:
    """Serviço da S13 vinda do chat: o sugerido pela resposta ou, sem ele, o 1º assunto marcado."""
    sugerido = (extras or {}).get("servico_sugerido")
    if sugerido:
        return str(sugerido)
    return tags[0] if tags else None
