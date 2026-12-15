"""Regras de tela de S13–S17 (Nova solicitação, Minhas solicitações, detalhe, complementação). Python puro.

Textos dos wireframes S13–S17 e da tabela de fluxos §6.5 e §8. Nada aqui chama a API nem o Streamlit:
as páginas usam estas funções e os testes as conferem sem AppTest.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import date, datetime
from pathlib import PurePath
from typing import Any
from urllib.parse import urlsplit

from componentes.codigo import FUSO_CUIABA, ler_instante
from componentes.texto import escapar_markdown

POR_PAGINA = 20
DESCRICAO_MINIMA = 20  # `SolicitacaoEntrada.descricao`: minLength 20, maxLength 5000
DESCRICAO_MAXIMA = 5000
TEXTO_MAXIMO = 5000  # `ComplementacaoEntrada.texto`
MAXIMO_ANEXOS = 10  # `anexo_ids`: maxItems 10

# Filtro da S15 → situações públicas enviadas à API (wireframes S15). "Todas" não filtra.
TODAS = "Todas"
FILTROS: dict[str, tuple[str, ...]] = {
    TODAS: (),
    "Em análise": ("recebida", "em_processamento"),
    "Respondidas": ("respondida",),
    "Encerradas": ("cancelada", "cancelada_por_decurso"),
}
SITUACOES_CANCELAVEIS = frozenset({"recebida", "aguardando_complementacao"})
# Situações em que a resposta ainda pode chegar (as encerradas não mostram a seção "Resposta").
SITUACOES_EM_ANDAMENTO = frozenset({"recebida", "em_processamento", "aguardando_complementacao"})

# Rótulo de `CodigoPendencia` (fluxos §6.5). Código desconhecido: "Outro motivo" (o contrato pede tolerância).
ROTULO_PENDENCIA: dict[str, str] = {
    "DOC_AUSENTE": "Documento obrigatório não enviado",
    "CAMPO_AUSENTE": "Informação obrigatória não preenchida",
    "DOC_ILEGIVEL": "Documento ilegível",
    "DOC_INVALIDO": "Documento diferente do pedido",
    "INFORMACAO_DIVERGENTE": "Informações que não batem",
    "DESCRICAO_INSUFICIENTE": "Pedido pouco claro",
    "OUTRO": "Outro motivo",
}
ROTULO_PENDENCIA_DESCONHECIDA = "Outro motivo"

# Extensão → `TipoArquivo` do contrato. O tipo vai pela extensão, não pelo que o navegador informa.
TIPO_POR_EXTENSAO: dict[str, str] = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv",
    "json": "application/json",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "webm": "audio/webm",
    "ogg": "audio/ogg",
}
EXTENSOES: tuple[str, ...] = tuple(TIPO_POR_EXTENSAO)

MSG_DESCRICAO_CURTA = "Descreva o pedido com pelo menos 20 caracteres."  # exemplo do contrato (422)
MSG_DESCRICAO_LONGA = "A descrição pode ter até 5000 caracteres."
MSG_COMPLEMENTACAO_VAZIA = "Escreva uma mensagem, preencha um campo ou envie um documento."
MSG_MUITOS_ANEXOS = f"Você pode enviar até {MAXIMO_ANEXOS} documentos."


def rotulo_pendencia(codigo: str) -> str:
    """Rótulo do código da pendência (fluxos §6.5); código novo vira "Outro motivo"."""
    return ROTULO_PENDENCIA.get(codigo, ROTULO_PENDENCIA_DESCONHECIDA)


def tipo_do_arquivo(nome: str) -> str | None:
    """`TipoArquivo` pela extensão do nome (sem diferença de maiúsculas); None se não for aceito."""
    return TIPO_POR_EXTENSAO.get(PurePath(nome).suffix.lstrip(".").lower())


def ler_data(valor: str | date | None) -> date | None:
    """`date` (AAAA-MM-DD) do contrato; `date-time` vira a data em Cuiabá. Vazio → None."""
    if not valor:
        return None
    if isinstance(valor, date):
        return valor
    if "T" in valor:
        return ler_instante(valor).astimezone(FUSO_CUIABA).date()
    return date.fromisoformat(valor)


def data_br(valor: str | date | None) -> str:
    """DD/MM/AAAA (datas e horas de negócio no fuso de Cuiabá). Vazio → "". Inválida: o texto escapado."""
    try:
        lida = ler_data(valor)
    except ValueError:
        return escapar_markdown(str(valor))
    return lida.strftime("%d/%m/%Y") if lida else ""


def data_hora_br(valor: str) -> str:
    """DD/MM/AAAA HH:MM no fuso de Cuiabá. Ex.: "2026-12-02T13:14:00Z" → "02/12/2026 09:14".

    Valor que não é data e hora volta escapado (nunca derruba a tela).
    """
    try:
        instante: datetime = ler_instante(valor).astimezone(FUSO_CUIABA)
    except (ValueError, TypeError, AttributeError):
        return escapar_markdown(str(valor))
    return instante.strftime("%d/%m/%Y %H:%M")


def tamanho_legivel(tamanho_bytes: int) -> str:
    """Tamanho com vírgula decimal: "1,2 MB", "350 KB" ou "800 bytes"."""
    if tamanho_bytes >= 1024 * 1024:
        return f"{tamanho_bytes / (1024 * 1024):.1f} MB".replace(".", ",")
    if tamanho_bytes >= 1024:
        return f"{round(tamanho_bytes / 1024)} KB"
    return f"{tamanho_bytes} bytes"


def total_paginas(total: int, por_pagina: int = POR_PAGINA) -> int:
    """Número de páginas (pelo menos 1)."""
    return max(1, -(-total // por_pagina))


def faixa_paginacao(pagina: int, total: int, por_pagina: int = POR_PAGINA) -> str:
    """ "Mostrando 1–20 de 23" (vazio com total zero)."""
    if total <= 0:
        return ""
    inicio = (pagina - 1) * por_pagina + 1
    fim = min(pagina * por_pagina, total)
    return f"Mostrando {inicio}–{fim} de {total}"


def situacoes_do_filtro(filtro: str | None) -> list[str]:
    """Situações públicas do filtro (lista vazia = todas). Filtro desconhecido ou nenhum → todas."""
    return list(FILTROS.get(filtro or TODAS, ()))


def erro_descricao(texto: str | None) -> str | None:
    """Mensagem de erro da descrição (20 a 5000 caracteres, sem contar espaços nas pontas) ou None."""
    tamanho = len((texto or "").strip())
    if tamanho < DESCRICAO_MINIMA:
        return MSG_DESCRICAO_CURTA
    if tamanho > DESCRICAO_MAXIMA:
        return MSG_DESCRICAO_LONGA
    return None


def campos_preenchidos(campos: Mapping[str, Any]) -> dict[str, Any]:
    """Só os campos com valor (texto vazio e None saem); datas viram AAAA-MM-DD."""
    limpos: dict[str, Any] = {}
    for nome, valor in campos.items():
        if isinstance(valor, str):
            valor = valor.strip()
        if valor is None or valor == "":
            continue
        limpos[nome] = valor.isoformat() if isinstance(valor, date) else valor
    return limpos


def montar_solicitacao(
    servico: str,
    descricao: str,
    campos: Mapping[str, Any],
    anexo_ids: Sequence[str],
    protocolo_origem: str | None = None,
    conversa_id: str | None = None,
) -> dict[str, Any]:
    """Corpo de `POST /v1/solicitacoes` (`SolicitacaoEntrada`). `protocolo_origem` só na reabertura;
    `conversa_id` só quando o pedido veio do atalho do chat (#66)."""
    corpo: dict[str, Any] = {
        "servico": servico,
        "descricao": descricao.strip(),
        "campos": campos_preenchidos(campos),
        "anexo_ids": list(dict.fromkeys(anexo_ids)),
    }
    if protocolo_origem:
        corpo["protocolo_origem"] = protocolo_origem
    if conversa_id:
        corpo["conversa_id"] = conversa_id
    return corpo


def montar_complementacao(
    texto: str | None, campos: Mapping[str, Any], anexo_ids: Sequence[str]
) -> dict[str, Any]:
    """Corpo de `POST .../complementacao` só com o que foi preenchido (vazio = nada a enviar)."""
    corpo: dict[str, Any] = {}
    if texto and texto.strip():
        corpo["texto"] = texto.strip()
    preenchidos = campos_preenchidos(campos)
    if preenchidos:
        corpo["campos"] = preenchidos
    if anexo_ids:
        corpo["anexo_ids"] = list(dict.fromkeys(anexo_ids))
    return corpo


def documentos_faltando(obrigatorios: Sequence[str], enviados: int) -> int:
    """Quantos documentos obrigatórios ainda faltam, contando os enviados (a web não sabe qual é qual)."""
    return max(0, len(obrigatorios) - enviados)


def frase_documentos_faltando(faltando: int) -> str:
    """Aviso da etapa "Confira seu pedido" (não bloqueia: RN02 decide no processamento)."""
    if faltando <= 0:
        return ""
    palavra = "documento obrigatório" if faltando == 1 else "documentos obrigatórios"
    return f"Falta {faltando} {palavra}. Você pode enviar agora ou depois, quando pedirmos."


def url_publicavel(url: str | None) -> bool:
    """True só para `https://` sem espaço, parêntese nem usuário/senha (o link vai num `st.markdown`)."""
    if not url or any(c in url for c in " ()<>[]\n"):
        return False
    partes = urlsplit(url)
    sem_credencial = "@" not in partes.netloc  # `https://usuario:senha@host` engana quem lê o link
    return partes.scheme == "https" and bool(partes.hostname) and sem_credencial


def campos_pendentes(
    campos_servico: Iterable[Mapping[str, Any]], campos_enviados: Mapping[str, Any]
) -> list[Mapping[str, Any]]:
    """Campos obrigatórios do serviço que a solicitação ainda não tem (para a S17)."""
    return [c for c in campos_servico if campos_enviados.get(c["nome"]) in (None, "")]


def erros_por_campo(erros: Iterable[Mapping[str, Any]], nomes_campos: Iterable[str]) -> dict[str, str]:
    """Erros 422 da S13 por campo da tela: `servico`, `descricao` e `campos.<nome>`.

    Aceita o caminho com prefixo (ex.: `body.campos.data_inicio`). Campo dinâmico vira
    `campos.<nome>` (sem cortar no último ponto, para não confundir com `descricao`/`servico`).
    A mensagem vem da API e sai escapada (vai para rótulo e legenda, que interpretam Markdown).
    """
    dinamicos = set(nomes_campos)
    saida: dict[str, str] = {}
    for item in erros:
        partes = str(item.get("campo", "")).split(".")
        if partes and partes[0] == "body":
            partes = partes[1:]
        if len(partes) == 2 and partes[0] == "campos" and partes[1] in dinamicos:
            chave = f"campos.{partes[1]}"
        elif len(partes) == 1 and partes[0] in ("servico", "descricao"):
            chave = partes[0]
        else:
            continue
        saida.setdefault(chave, escapar_markdown(str(item.get("mensagem", ""))))
    return saida


def nomes_unicos(anexos: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """Nome de cada anexo para os botões (Baixar/Salvar/Remover ‹nome›), sem repetição.

    Nome repetido ganha o tamanho ("a.pdf (1,2 MB)"); se ainda repetir, um número ("… 2").
    Devolve `{id: nome}` sem escape (quem mostra escapa).
    """
    contagem: dict[str, int] = {}
    for anexo in anexos:
        contagem[anexo["nome_arquivo"]] = contagem.get(anexo["nome_arquivo"], 0) + 1
    usados: dict[str, int] = {}
    saida: dict[str, str] = {}
    for anexo in anexos:
        nome = anexo["nome_arquivo"]
        if contagem[nome] > 1:
            nome = f"{nome} ({tamanho_legivel(anexo['tamanho_bytes'])})"
        usados[nome] = usados.get(nome, 0) + 1
        saida[anexo["id"]] = nome if usados[nome] == 1 else f"{nome} {usados[nome]}"
    return saida
