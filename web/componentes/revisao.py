"""Regras de tela da mesa de revisão completa (E03 e E04, #69). Python puro, sem Streamlit.

Quem decide se uma ação vale é a API (domínio): esta parte só escolhe quais controles mostrar pela
situação e pelas permissões (fluxos §5.3, wireframes E04), confere o formulário antes de chamar a API
(os mesmos limites do contrato) e monta o diff de texto quando a API não tem `GET .../diff`
(apresentação, com `difflib` da biblioteca padrão). Textos dos wireframes E03/E04 e de fluxos §7.
"""

from __future__ import annotations

import difflib
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from componentes.fila import ORIGEM_VERSAO, rotulo_situacao_equipe
from componentes.solicitacoes import ROTULO_PENDENCIA, data_hora_br
from componentes.texto import escapar_markdown

# Ações da barra de decisão (E04), na ordem de leitura do wireframe.
APROVAR = "aprovar"
REPROVAR = "reprovar"
CORRIGIR = "corrigir"
COMPLEMENTAR = "complementar"
REGERAR = "regerar"
REPROCESSAR = "reprocessar"

SITUACOES_EDITAVEIS = frozenset({"aguardando_revisao", "em_correcao"})  # fluxos §5.3 (editar)
CAMPOS_OBRIGATORIOS = ("protocolo", "categoria", "minuta_resposta", "fontes")
# Só estes campos entram no diff de dicionário; `versao`, `situacao`, `revisao` e `execucao` mudam sempre.
CHAVES_FORA_DO_DIFF = frozenset({"versao", "situacao", "revisao", "execucao"})

JUSTIFICATIVA_MINIMA = 5
JUSTIFICATIVA_MAXIMA = 2000
MOTIVO_CPF_MINIMO = 10
MOTIVO_CPF_MAXIMO = 500
MENSAGEM_MAXIMA = 2000
MINUTA_MAXIMA = 20000
COMENTARIO_MAXIMO = 1000

# Tipos de pendência que podem ir ao solicitante (fluxos §6.5): a interna fica fora (o contrato dá 422).
CODIGOS_COMPLEMENTACAO: tuple[str, ...] = tuple(ROTULO_PENDENCIA)

MSG_NADA_A_DECIDIR = "Nada a decidir nesta situação."
MSG_EDITE_NA_MINUTA = "Edite a minuta na aba Minuta e salve uma nova versão."
MSG_MINUTA_VAZIA = "Escreva o texto da resposta."
MSG_JUSTIFICATIVA_CURTA = "Escreva pelo menos 5 caracteres."
MSG_JUSTIFICATIVA_LONGA = "Use até 2000 caracteres."
MSG_MOTIVO_CPF_CURTO = "Explique o motivo com pelo menos 10 caracteres."
MSG_SEM_PENDENCIA = "Informe pelo menos uma pendência."
MSG_PENDENCIA_SEM_DETALHE = "Descreva o que o solicitante precisa enviar."
MSG_VERSOES_IGUAIS = "Escolha duas versões diferentes."
MSG_UMA_VERSAO = "Só há uma versão. Ainda não há o que comparar."
MSG_SEM_VERSOES = "Ainda não há versões desta minuta."
MSG_SEM_DIFERENCA = "As duas versões têm o mesmo texto."
MSG_409_DECISAO = (
    "Alguém salvou uma versão nova enquanto você decidia. Veja as diferenças antes de continuar."
)
MSG_409_EDICAO = "Alguém salvou uma versão nova enquanto você editava. Seu texto foi mantido aqui."
MSG_409_TRANSICAO = "Este pedido mudou de situação enquanto você trabalhava. Os dados foram atualizados."
FRASE_OBRIGATORIOS = "Todos os campos são obrigatórios, exceto os marcados com (opcional)."

# Resultado de cada ação (toast + aviso fixo no topo), wireframes E04.
SUCESSO: dict[str, str] = {
    APROVAR: "Resposta publicada.",
    REPROVAR: "Minuta reprovada. O pedido foi para Em correção.",
    CORRIGIR: "Correção pedida. O pedido foi para Em correção.",
    COMPLEMENTAR: "Complementação pedida. O solicitante vai receber um e-mail.",
    REGERAR: "Nova minuta em preparo. Ela volta para a fila quando ficar pronta.",
    REPROCESSAR: "Processamento reiniciado.",
}


def pode_editar(situacao: str, permissoes: Collection[str]) -> bool:
    """Editor da minuta: `minuta:editar` e situação em que o domínio aceita nova versão."""
    return "minuta:editar" in permissoes and situacao in SITUACOES_EDITAVEIS


def acoes_disponiveis(
    situacao: str, permissoes: Collection[str], *, reprocessamento: bool = True
) -> list[str]:
    """Botões da barra (E04) pela situação e pela permissão; a API confere de novo.

    `reprocessamento=False` (a API não tem `POST .../reprocessamento`) esconde Regerar e
    Tentar processar de novo.
    """
    aprova = "minuta:aprovar" in permissoes
    edita = "minuta:editar" in permissoes
    if situacao == "aguardando_revisao":
        return [
            a
            for a, ok in ((APROVAR, aprova), (REPROVAR, aprova), (CORRIGIR, aprova), (COMPLEMENTAR, edita))
            if ok
        ]
    if situacao == "em_correcao" and edita and reprocessamento:
        return [REGERAR]
    if situacao == "erro_processamento" and edita and reprocessamento:
        return [REPROCESSAR]
    return []


def erro_justificativa(texto: str | None) -> str | None:
    """5 a 2000 caracteres sem contar espaços nas pontas (`DecisaoEntrada.justificativa`)."""
    tamanho = len((texto or "").strip())
    if tamanho < JUSTIFICATIVA_MINIMA:
        return MSG_JUSTIFICATIVA_CURTA
    if tamanho > JUSTIFICATIVA_MAXIMA:
        return MSG_JUSTIFICATIVA_LONGA
    return None


def erro_motivo_cpf(texto: str | None) -> str | None:
    """10 a 500 caracteres (`POST .../solicitante/cpf`, `motivo`)."""
    tamanho = len((texto or "").strip())
    if tamanho < MOTIVO_CPF_MINIMO:
        return MSG_MOTIVO_CPF_CURTO
    if tamanho > MOTIVO_CPF_MAXIMO:
        return "Use até 500 caracteres."
    return None


def montar_edicao(
    versao_base: int, texto: str, publicar_pendencias: bool, comentario: str | None
) -> dict[str, Any]:
    """Corpo de `POST .../versoes` (`EdicaoMinuta`). O texto vai como a pessoa escreveu."""
    campos = [*CAMPOS_OBRIGATORIOS, *(["pendencias"] if publicar_pendencias else [])]
    corpo: dict[str, Any] = {"versao_base": versao_base, "minuta_resposta": texto, "campos_publicos": campos}
    if comentario and comentario.strip():
        corpo["comentario"] = comentario.strip()
    return corpo


def montar_pendencias(linhas: Iterable[tuple[str, str]]) -> tuple[list[dict[str, str]], str | None]:
    """Pendências do diálogo (tipo, detalhe) → (`PendenciaPublica`s, erro ou None)."""
    pendencias = [{"codigo": codigo, "descricao": (detalhe or "").strip()} for codigo, detalhe in linhas]
    if not pendencias:
        return [], MSG_SEM_PENDENCIA
    if any(not p["descricao"] for p in pendencias):
        return pendencias, MSG_PENDENCIA_SEM_DETALHE
    return pendencias, None


SEM_QUEBRA_FINAL = "\\ Sem quebra de linha no fim do texto"


def diff_texto(antes: str, depois: str, de: int, para: int) -> str:
    """Diff unificado do texto da minuta (o mesmo formato de `Diff.diff_unificado`).

    Compara as linhas COM a quebra (`keepends`), para que só a quebra de linha final diferente
    também apareça; a linha sem quebra no fim ganha o marcador `SEM_QUEBRA_FINAL` (como o `diff`).
    """
    saida = []
    bruto = difflib.unified_diff(
        (antes or "").splitlines(keepends=True),
        (depois or "").splitlines(keepends=True),
        fromfile=f"versão {de}",
        tofile=f"versão {para}",
        lineterm="",
    )
    for posicao, linha in enumerate(bruto):
        if posicao < 2 or linha.startswith("@@"):  # cabeçalhos: sem quebra (lineterm="")
            saida.append(linha)
        elif linha.endswith(("\n", "\r")):
            saida.append(linha.rstrip("\r\n"))
        else:
            saida.extend([linha, SEM_QUEBRA_FINAL])
    return "\n".join(saida)


def contar_linhas(diff: str | None) -> tuple[int, int]:
    """(adicionadas, removidas) de um diff unificado. Só as duas linhas de cabeçalho (`---`/`+++`)
    ficam de fora: uma linha de texto que começa com "--" ou "++" conta normalmente."""
    linhas = (diff or "").splitlines()
    if len(linhas) >= 2 and linhas[0].startswith("--- ") and linhas[1].startswith("+++ "):
        linhas = linhas[2:]
    adicionadas = sum(1 for linha in linhas if linha.startswith("+"))
    removidas = sum(1 for linha in linhas if linha.startswith("-"))
    return adicionadas, removidas


def frase_contagem(adicionadas: int, removidas: int) -> str:
    """ "3 linhas adicionadas, 1 removida" (AC-19), antes do diff."""
    mais = "1 linha adicionada" if adicionadas == 1 else f"{adicionadas} linhas adicionadas"
    menos = "1 removida" if removidas == 1 else f"{removidas} removidas"
    return f"{mais}, {menos}"


def campos_alterados(antes: Mapping[str, Any], depois: Mapping[str, Any]) -> list[dict[str, str]]:
    """`Diff.alteracoes` calculado na web: campo e tipo (adicionado, removido, alterado)."""
    saida = []
    for campo in sorted((set(antes) | set(depois)) - CHAVES_FORA_DO_DIFF):
        if campo not in antes:
            saida.append({"campo": campo, "tipo": "adicionado"})
        elif campo not in depois:
            saida.append({"campo": campo, "tipo": "removido"})
        elif antes[campo] != depois[campo]:
            saida.append({"campo": campo, "tipo": "alterado"})
    return saida


def frase_campos(alteracoes: Sequence[Mapping[str, Any]]) -> str:
    """ "Campos alterados: minuta_resposta (alterado), pendencias (adicionado)" (escapado)."""
    if not alteracoes:
        return "Nenhum campo do dicionário mudou."
    partes = [
        f"{escapar_markdown(str(a.get('campo', '')))} ({escapar_markdown(str(a.get('tipo', '')))})"
        for a in alteracoes
    ]
    return "Campos alterados: " + ", ".join(partes)


def linhas_versoes(versoes: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Tabela "Versões" (Versão, Origem, Editado por, Criada em, Situação), tudo escapado."""
    linhas = []
    for versao in versoes:
        origem = str(versao.get("origem", ""))
        linhas.append(
            {
                "Versão": escapar_markdown(str(versao.get("versao", ""))),
                "Origem": ORIGEM_VERSAO.get(origem, escapar_markdown(origem)),
                "Editado por": escapar_markdown(versao.get("editado_por") or "") or "—",
                "Criada em": data_hora_br(str(versao.get("criada_em", ""))),
                "Situação": rotulo_situacao_equipe(str(versao.get("situacao", ""))).texto,
            }
        )
    return linhas


def texto_execucao(execucao: Mapping[str, Any] | None) -> str | None:
    """ "Modelo: ‹modelo› · Prompt: ‹versão›" (escapado) ou None sem metadados."""
    if not isinstance(execucao, Mapping):
        return None
    partes = []
    if execucao.get("modelo"):
        partes.append(f"Modelo: {escapar_markdown(str(execucao['modelo']))}")
    if execucao.get("prompt_versao"):
        partes.append(f"Prompt: {escapar_markdown(str(execucao['prompt_versao']))}")
    return " · ".join(partes) or None


def mensagens_422(erros: Sequence[Mapping[str, Any]] | None, padrao: str) -> str:
    """Mensagens do 422 da API (escapadas, sem repetir) ou o texto padrão."""
    mensagens = [escapar_markdown(str(e.get("mensagem", ""))) for e in erros or [] if e.get("mensagem")]
    return " ".join(dict.fromkeys(mensagens)) or escapar_markdown(padrao)
