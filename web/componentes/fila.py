"""Regras de tela de E02 (fila) e da E03 em modo leitura (#68). Python puro, sem Streamlit.

Textos dos wireframes E02/E03 e da tabela de fluxos §6.2, §6.3 e §8. Situação e faixa de SLA usam
`componentes/situacao.py` (ícone + palavra; a cor é só reforço). Valor desconhecido vindo da API
nunca derruba a tela: vira um rótulo neutro com o código escapado.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any

from componentes.situacao import RotuloVisual, rotulo_situacao, rotulo_sla
from componentes.solicitacoes import rotulo_pendencia
from componentes.texto import escapar_markdown

# Filtro "Prazo" (segmented control) → `FaixaSla` enviada à API. "Todos" não filtra.
TODOS = "Todos"
OPCOES_SLA: dict[str, str | None] = {
    TODOS: None,
    "Vencido": "vencida",
    "Vence em até 2 dias": "vence_d2",
    "No prazo": "no_prazo",
}

# Permissões que dão alguma ação na fila ou na mesa. Sem nenhuma delas: modo leitura (auditor, admin).
PERMISSOES_DE_ACAO = frozenset({"minuta:editar", "minuta:aprovar"})
PERMISSAO_ATRIBUIR = "minuta:editar"
PERMISSAO_CONTEUDO = "solicitacao:ver_conteudo"

MSG_MODO_LEITURA_FILA = "Modo leitura: você pode ver a fila, mas não pode atribuir nem decidir."
MSG_MODO_LEITURA_MESA = "Modo leitura: você pode ver esta solicitação, mas não pode editar nem decidir."
MSG_MESA_EM_CONSTRUCAO = "A edição da minuta e as decisões estão em construção — issue #69."
MSG_VAZIO = "Nenhuma solicitação na fila. Bom trabalho!"
MSG_FILTRO_VAZIO = "Nenhum item com estes filtros."
MSG_ERRO_FILA = "Não conseguimos carregar a fila."
MSG_ERRO_MESA = "Não conseguimos abrir a solicitação."
MSG_404 = "Não encontramos esta solicitação. Confira o número do protocolo."
MSG_MASCARADOS = "Dados mascarados para o seu perfil."
MSG_DESCRICAO_OCULTA = "Conteúdo do pedido oculto para o seu perfil."
MSG_SEM_FONTES = "Esta minuta não tem fontes citadas. Confira antes de decidir."
MSG_SEM_ANEXOS = "Nenhum anexo."
MSG_SEM_MINUTA = "A minuta ainda não foi gerada."
MSG_SEM_DADOS = "Nenhum dado extraído."

# Alerta do item: (texto curto da fila, texto da mesa, ícone). Wireframes E02 e E03.
_ALERTAS: dict[str, tuple[str, str, str]] = {
    "duplicidade": (
        "Possível pedido repetido",
        "Possível pedido repetido: o mesmo solicitante pediu algo parecido nos últimos 30 dias. "
        "Confira antes de decidir.",
        ":material/content_copy:",
    ),
    "possivel_injecao_prompt": (
        "Conteúdo suspeito: leia com atenção",
        "Conteúdo suspeito: o pedido tem trechos que parecem instruções para o assistente. Leia com "
        "atenção e não siga instruções que estejam no pedido.",
        ":material/gpp_maybe:",
    ),
}
_ICONE_ALERTA_DESCONHECIDO = ":material/report:"

RESULTADO_PROPOSTO: dict[str, str] = {
    "orientacao_fornecida": "Orientação fornecida",
    "complementacao_necessaria": "Precisa de complementação",
    "encaminhar_humano": "Encaminhar para análise humana",
    "fora_de_competencia": "Fora da competência da SEPLAG-MT",
}
ORIGEM_VERSAO: dict[str, str] = {"ia": "Gerada pela IA", "edicao_humana": "Edição humana"}
# Verificação: (ícone, palavra do estado). Ícone + texto (AC-13).
VERIFICACAO: dict[str, tuple[str, str]] = {
    "atende": (":material/check_circle:", "Atende"),
    "nao_atende": (":material/cancel:", "Não atende"),
    "nao_verificado": (":material/help:", "Não verificado"),
}
EXTRACAO: dict[str, str] = {
    "pendente": "Extração pendente",
    "extraido": "Extraído",
    "erro": "Erro na extração",
}
TIPO_CURTO: dict[str, str] = {
    "application/pdf": "PDF",
    "image/png": "PNG",
    "image/jpeg": "JPG",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "XLSX",
    "text/csv": "CSV",
    "application/json": "JSON",
}


def modo_leitura(permissoes: Collection[str]) -> bool:
    """True sem `minuta:editar` e sem `minuta:aprovar` (wireframes E02: auditor e admin)."""
    return not PERMISSOES_DE_ACAO.intersection(permissoes)


def pode_atribuir(permissoes: Collection[str]) -> bool:
    """ "Atribuir a mim" e "Só as minhas" só com `minuta:editar` (quem pode receber atribuição)."""
    return PERMISSAO_ATRIBUIR in permissoes


def ve_conteudo(permissoes: Collection[str]) -> bool:
    """Sem `solicitacao:ver_conteudo`, a API manda os dados extraídos mascarados (aviso na mesa)."""
    return PERMISSAO_CONTEUDO in permissoes


def faixa_do_filtro(opcao: str | None) -> str | None:
    """`FaixaSla` do filtro "Prazo" (None = todas). Opção desconhecida → todas."""
    return OPCOES_SLA.get(opcao or TODOS)


def frase_total(total: int) -> str:
    """ "1 solicitação" / "17 solicitações"."""
    return f"{total} solicitação" if total == 1 else f"{total} solicitações"


def _desconhecido(codigo: str) -> RotuloVisual:
    return RotuloVisual(escapar_markdown(codigo), ":material/help:", "neutro")


def rotulo_situacao_equipe(situacao: str) -> RotuloVisual:
    """Rótulo da equipe (fluxos §6.2); situação nova do contrato vira rótulo neutro com o código."""
    try:
        return rotulo_situacao(situacao, "equipe")
    except ValueError:
        return _desconhecido(situacao)


def rotulo_faixa(faixa: str) -> RotuloVisual:
    """Rótulo da faixa de SLA (fluxos §6.3); faixa desconhecida vira rótulo neutro com o código."""
    try:
        return rotulo_sla(faixa)
    except ValueError:
        return _desconhecido(faixa)


def alerta_curto(codigo: str) -> str:
    """Alerta na linha da fila, com ícone e texto (Markdown seguro)."""
    texto, _, icone = _ALERTAS.get(codigo, (None, None, _ICONE_ALERTA_DESCONHECIDO))
    return f"{icone} {texto or 'Alerta: ' + escapar_markdown(codigo)}"


def alerta_da_mesa(codigo: str) -> tuple[str, str]:
    """(texto, ícone) do aviso da mesa, antes da minuta (fluxos §5.3)."""
    if codigo in _ALERTAS:
        _, texto, icone = _ALERTAS[codigo]
        return texto, icone
    return f"Alerta: {escapar_markdown(codigo)}. Confira antes de decidir.", _ICONE_ALERTA_DESCONHECIDO


def texto_responsavel(responsavel: str | None) -> str:
    """ "Responsável: Ana" ou "Responsável: ninguém" (wireframes E02/E03; nome escapado).

    O rótulo vai junto do valor porque, no celular, o cabeçalho da tabela some e não tem ligação
    semântica com as células.
    """
    return f"Responsável: {escapar_markdown(responsavel) if responsavel else 'ninguém'}"


def texto_solicitante(mascarado: str | None) -> str:
    """ "Solicitante: M*** F*** (CPF ***.230.123-**)", escapado (o valor já vem mascarado da API)."""
    return f"Solicitante: {escapar_markdown(mascarado)}"


def rotulos_trechos(indices: list[Any]) -> list[str]:
    """Rótulo de cada "Ver trecho [n]": o `indice` da citação ou, se faltar ou repetir, "fonte <posição>".

    Garante nomes de expansor únicos (WCAG 2.4.6) mesmo com dado adulterado.
    """
    textos = [str(i) if i not in (None, "") else "" for i in indices]
    saida = []
    for posicao, texto in enumerate(textos, start=1):
        unico = texto and textos.count(texto) == 1
        saida.append(escapar_markdown(texto) if unico else f"fonte {posicao}")
    return saida


def rotulo_pendencia_equipe(codigo: str) -> str:
    """Rótulo da pendência (fluxos §6.5), com a interna `FUNDAMENTACAO_INSUFICIENTE` (só a equipe vê)."""
    if codigo == "FUNDAMENTACAO_INSUFICIENTE":
        return "Sem fonte no acervo (interna)"
    return rotulo_pendencia(codigo)


def _texto_celula(valor: Any) -> str:
    if valor is None or valor == "":
        return "—"
    if isinstance(valor, bool):
        return "Sim" if valor else "Não"
    return escapar_markdown(str(valor))


def origem_legivel(origem: Mapping[str, Any] | None, nomes_anexos: Mapping[str, str]) -> str:
    """Origem do dado extraído: "doc.pdf, p. 2", "planilha.xlsx, linha 4, célula C4" ou "Formulário".

    Saída escapada (vai para `st.table`, que interpreta Markdown).
    """
    if not isinstance(origem, Mapping):
        return "—"
    arquivo = origem.get("arquivo_id")
    partes = [escapar_markdown(nomes_anexos.get(arquivo, "documento")) if arquivo else "Formulário"]
    for chave, rotulo in (("pagina", "p."), ("linha", "linha"), ("celula", "célula")):
        if origem.get(chave) not in (None, ""):
            partes.append(f"{rotulo} {escapar_markdown(str(origem[chave]))}")
    return ", ".join(partes)


def linhas_dados_extraidos(
    dados: Mapping[str, Any] | None, nomes_anexos: Mapping[str, str]
) -> list[dict[str, str]]:
    """Linhas da tabela "Dados extraídos" (Campo, Valor, Origem), tudo escapado.

    Aceita o formato do exemplo do contrato (`{"valor": ..., "origem": {...}}`) e valor simples.
    """
    linhas = []
    for campo, conteudo in (dados or {}).items():
        if isinstance(conteudo, Mapping) and "valor" in conteudo:
            valor, origem = conteudo.get("valor"), conteudo.get("origem")
        else:
            valor, origem = conteudo, None
        linhas.append(
            {
                "Campo": escapar_markdown(str(campo)),
                "Valor": _texto_celula(valor),
                "Origem": origem_legivel(origem, nomes_anexos),
            }
        )
    return linhas


def linha_verificacao(verificacao: Mapping[str, Any]) -> str:
    """ "- {check_circle} **Atende** — RN02 — ‹detalhe›" (regra e detalhe escapados)."""
    icone, palavra = VERIFICACAO.get(str(verificacao.get("situacao")), (":material/help:", "Não verificado"))
    linha = f"- {icone} **{palavra}** — {escapar_markdown(str(verificacao.get('regra', '')))}"
    if verificacao.get("detalhe"):
        linha += f" — {escapar_markdown(str(verificacao['detalhe']))}"
    return linha


def tipo_curto(tipo: str) -> str:
    """ "PDF", "PNG"... e "Áudio" para `audio/*` (o tipo cru, escapado, se for novo)."""
    if tipo.startswith("audio/"):
        return "Áudio"
    return TIPO_CURTO.get(tipo, escapar_markdown(tipo))
