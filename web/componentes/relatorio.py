"""Regras de tela do relatório gerencial (E06 e E07, #71). Python puro, sem Streamlit.

Quem decide se uma ação vale é a API (domínio): aqui só se escolhe que controles mostrar pela
situação e pelas permissões (fluxos §5.5), se confere o formulário com os limites do contrato antes
de chamar a API e se monta o que a tela mostra (rótulos, períodos, seções do texto, tabelas e as
visualizações a partir do snapshot). Textos dos wireframes E06/E07 e de fluxos §6.4 e §7.

A minuta do relatório é texto gerado: nunca vira Markdown nem HTML na tela (vai em `st.text`).
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping, Sequence
from datetime import date
from typing import Any

from componentes.painel import (
    SEM_VALOR,
    base_indicador,
    formatar_data,
    formatar_data_hora,
    formatar_indicador,
)
from componentes.situacao import RotuloVisual
from componentes.texto import escapar_markdown

# Ações (wireframe E07), na ordem da barra de decisão.
APROVAR = "aprovar"
REPROVAR = "reprovar"
CORRIGIR = "corrigir"
REGERAR = "regerar"
EXPORTAR = "exportar"

SITUACOES_EDITAVEIS = frozenset({"aguardando_revisao", "em_correcao"})
SITUACOES_REGERAVEIS = frozenset({"reprovado", "em_correcao"})
ALERTA_NUMERO_FORA = "numero_fora_do_snapshot"

JUSTIFICATIVA_MINIMA = 5
JUSTIFICATIVA_MAXIMA = 2000
TEXTO_MAXIMO = 50000  # o contrato não limita; teto da web para o editor

# Fluxos §6.4: ícone + texto (a cor é só reforço).
_SITUACAO: dict[str, RotuloVisual] = {
    "aguardando_revisao": RotuloVisual("Aguardando revisão", ":material/rate_review:", "atencao"),
    "em_correcao": RotuloVisual("Em correção", ":material/edit_note:", "atencao"),
    "aprovado": RotuloVisual("Aprovado", ":material/verified:", "sucesso"),
    "reprovado": RotuloVisual("Reprovado", ":material/block:", "erro"),
    # Só em versões: versão antiga que ninguém decidiu (domínio, `_resumo` de relatorios.py).
    "substituida": RotuloVisual("Substituída", ":material/history:", "neutro"),
}
ORIGEM_VERSAO = {"ia": "Gerada pela IA", "edicao_humana": "Edição humana"}
# Campos do `Diff.alteracoes` (domínio: texto, alertas, versão dos dados e origem).
CAMPOS_DIFF = {
    "alertas": "conferência dos números",
    "origem": "origem da versão",
    "versao_dados": "versão dos dados",
}

TITULO = "Relatórios gerenciais"
SUBTITULO = "Gere uma minuta a partir dos indicadores, revise e aprove antes de exportar."
MSG_LISTA_VAZIA = "Nenhum relatório gerado ainda. Gere a primeira minuta a partir dos indicadores."
MSG_FILTRO_VAZIO = "Nenhum relatório nesta situação."
MSG_EM_ANDAMENTO = "Ainda estamos registrando. Não feche esta página."
MSG_GERAR_5XX = "Não foi possível gerar agora. Tente de novo em alguns minutos."
MSG_PERIODO_OBRIGATORIO = "Informe o período do relatório."
MSG_PERIODO_INVERTIDO = "A data final precisa ser igual ou depois da data inicial."
MSG_INFO_GERAR = "A IA usa só os números calculados pelo painel. Você revisa e aprova antes de exportar."
ETAPAS_GERACAO = ("Calculando indicadores", "Redigindo a minuta", "Conferindo os números")
MSG_RN09 = "Aprovar este relatório não aprova nenhuma solicitação individual."
MSG_ALERTA_NUMEROS = "Há números no texto que não estão nos dados de origem. Confira antes de aprovar."
MSG_BLOQUEIO_NUMEROS = (
    "Aprovação bloqueada: há número no texto que não está nos dados do relatório. "
    "Edite o texto, regere ou reprove."
)
MSG_SEGREGACAO = "Peça a outra pessoa com perfil de gestor para aprovar."
MSG_SALVAR_CONFERE = "Ao salvar, a conferência dos números roda de novo."
MSG_TEXTO_VAZIO = "Escreva o texto do relatório."
MSG_JUSTIFICATIVA_CURTA = "Escreva pelo menos 5 caracteres."
MSG_JUSTIFICATIVA_LONGA = "Use até 2000 caracteres."
MSG_VERSOES_IGUAIS = "Escolha duas versões diferentes."
MSG_UMA_VERSAO = "Só há uma versão. Ainda não há o que comparar."
MSG_SEM_DIFERENCA = "As duas versões têm o mesmo texto."
MSG_409_TRANSICAO = "Este relatório mudou de situação enquanto você trabalhava. Os dados foram atualizados."
MSG_409_EDICAO = (
    "Alguém salvou uma versão nova deste relatório enquanto você editava. Seu texto foi mantido aqui."
)
MSG_409_DECISAO = "Alguém salvou uma versão nova deste relatório. Veja as diferenças antes de decidir."
MSG_409_EXPORTAR = "Só relatórios aprovados podem ser exportados."
MSG_NADA_A_DECIDIR = "Nada a decidir nesta situação."
MSG_SEM_SNAPSHOT = "A API não mandou os dados de origem deste relatório."
MSG_SEM_GRAFICOS = "Nenhum gráfico nos dados de origem."
FRASE_OBRIGATORIOS = "Todos os campos são obrigatórios, exceto os marcados com (opcional)."

SUCESSO: dict[str, str] = {
    APROVAR: "Relatório aprovado.",
    REPROVAR: "Relatório reprovado. Você pode regerar a minuta.",
    CORRIGIR: "Correção pedida.",
    REGERAR: "Nova minuta gerada. Revise antes de aprovar.",
}
MSG_GERADA = "Minuta gerada. Revise o texto antes de aprovar."
MSG_GERANDO = "Gerando nova minuta..."
MSG_VERSAO_SALVA = "Nova versão salva. Os números foram conferidos de novo."
MSG_NAO_ENCONTRADO = "Não encontramos este relatório."
MSG_ERRO_LISTA = "Não conseguimos carregar os relatórios."
MSG_ERRO_DETALHE = "Não conseguimos carregar este relatório."
MSG_ERRO_EXPORTAR = "Não conseguimos preparar o arquivo agora."
MSG_SO_LEITURA = {
    "aprovado": "Versão congelada: o relatório aprovado não pode mais ser editado.",
    "reprovado": "Relatório reprovado: regere a minuta para criar uma nova versão.",
}
MSG_REGERAR = (
    "A IA escreve uma nova versão com os mesmos dados de origem. As versões anteriores ficam guardadas."
)
MSG_APROVAR = "Depois de aprovado, o relatório não pode mais ser editado e a exportação fica liberada."

# Tipo de cada visualização do snapshot (o mesmo do dashboard, `Visualizacao.tipo`).
TIPO_POR_CODIGO = {
    "G1": "linha",
    "G2": "barras_horizontais",
    "G3": "barras_empilhadas",
    "G4": "barras",
    "G5": "linha_dupla",
    "G6": "barras",
}
_DATA_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATA_HORA = re.compile(r"^\d{2}/\d{2}/\d{4} \d{2}:\d{2}$")
_PERCENTUAIS = ("percentual", "conformidade")


# ------------------------------------------------------------------ rótulos e textos
def rotulo_situacao_relatorio(situacao: str) -> RotuloVisual:
    """Rótulo da situação do relatório. Situação nova da API aparece escapada, com ícone neutro."""
    return _SITUACAO.get(situacao) or RotuloVisual(escapar_markdown(situacao), ":material/help:", "neutro")


def texto_servicos(filtros: Mapping[str, Any], nomes: Mapping[str, str]) -> str:
    """ "Todos os serviços" ou os nomes do catálogo (código quando o nome falta). Sem escape."""
    servicos = list(filtros.get("servicos") or [])
    if not servicos:
        return "Todos os serviços"
    return ", ".join(str(nomes.get(codigo) or codigo) for codigo in servicos)


def texto_situacoes(filtros: Mapping[str, Any], rotulos: Mapping[str, str]) -> str | None:
    """Situações filtradas (None quando todas). Sem escape."""
    situacoes = list(filtros.get("situacoes") or [])
    if not situacoes:
        return None
    return ", ".join(str(rotulos.get(s) or s) for s in situacoes)


def periodo_curto(filtros: Mapping[str, Any]) -> str:
    """ "01/11 a 30/11" (cartão da lista e rótulo do botão)."""
    return f"{formatar_data(filtros.get('inicio'))[:5]} a {formatar_data(filtros.get('fim'))[:5]}"


def _data_hora_curta(valor: Any) -> str:
    """ "14/12 10:00" (sem o ano, como o período do cartão). Texto que não é data volta como veio."""
    texto = formatar_data_hora(valor)
    return f"{texto[:5]}{texto[10:]}" if _DATA_HORA.match(texto) else texto


def rotulo_abrir(resumo: Mapping[str, Any]) -> str:
    """ "Abrir relatório de 01/11 a 30/11, versão 2, criado em 14/12 10:00" (escapado).

    Versão e criação entram no nome para que dois relatórios do mesmo período não tenham botões
    com o mesmo nome para o leitor de tela.
    """
    texto = (
        f"Abrir relatório de {periodo_curto(resumo.get('filtros') or {})}, "
        f"versão {resumo.get('versao_atual')}, criado em {_data_hora_curta(resumo.get('criado_em'))}"
    )
    return escapar_markdown(texto)


def _sufixo_versao(revisao: Mapping[str, Any]) -> str:
    versao = revisao.get("versao")
    return f" (versão {versao})" if versao not in (None, "") else ""


def frase_aprovado(revisao: Mapping[str, Any]) -> str:
    """ "Aprovado por Carla em 12/12/2026 (versão 1). Versão congelada." (escapado; RF09)."""
    return escapar_markdown(
        f"Aprovado por {revisao.get('revisor', '')} em {formatar_data(revisao.get('decidido_em'))}"
        f"{_sufixo_versao(revisao)}. Versão congelada."
    )


def frase_ultima_decisao(revisao: Mapping[str, Any]) -> str:
    """ "Última decisão: Carla em 12/12/2026 10:00 (versão 2). Justificativa:" (escapado; RF09)."""
    quem = escapar_markdown(
        f"{revisao.get('revisor', '')} em {formatar_data_hora(revisao.get('decidido_em'))}"
        f"{_sufixo_versao(revisao)}"
    )
    return f"Última decisão: {quem}. Justificativa:"


def titulo_relatorio(filtros: Mapping[str, Any]) -> str:
    """ "Relatório de 01/11/2026 a 30/11/2026" (E07)."""
    return f"Relatório de {formatar_data(filtros.get('inicio'))} a {formatar_data(filtros.get('fim'))}"


def linha_cartao(
    resumo: Mapping[str, Any], nomes: Mapping[str, str], rotulos_situacao: Mapping[str, str]
) -> str:
    """ "Período 01/11 a 30/11 · Todos os serviços · versão 2 · criado em 14/12/2026 10:00" (escapada)."""
    filtros = resumo.get("filtros") or {}
    partes = [f"Período {periodo_curto(filtros)}", texto_servicos(filtros, nomes)]
    situacoes = texto_situacoes(filtros, rotulos_situacao)
    if situacoes:
        partes.append(f"situações: {situacoes}")
    partes += [
        f"versão {resumo.get('versao_atual')}",
        f"criado em {formatar_data_hora(resumo.get('criado_em'))}",
    ]
    return escapar_markdown(" · ".join(partes))


def nome_arquivo(relatorio: Mapping[str, Any]) -> str:
    """ "relatorio_2026-11-01_a_2026-11-30_v3.md": só letras, dígitos, hífen e sublinhado.

    A tela só exporta Markdown (a API do MVP não gera PDF e o PDF não é requisito).
    """
    filtros = relatorio.get("filtros") or {}
    partes = [
        str(filtros.get("inicio", "")),
        "a",
        str(filtros.get("fim", "")),
        f"v{relatorio.get('versao_atual')}",
    ]
    base = "_".join(re.sub(r"[^0-9A-Za-z-]", "", p) for p in partes)
    return f"relatorio_{base}.md"


# ------------------------------------------------------------------ ações e bloqueios
def pode_editar(situacao: str, permissoes: Collection[str]) -> bool:
    """Aba Editar: `relatorio:gerar` e situação em que o domínio aceita nova versão."""
    return "relatorio:gerar" in permissoes and situacao in SITUACOES_EDITAVEIS


def acoes_disponiveis(situacao: str, permissoes: Collection[str]) -> list[str]:
    """Botões da barra (E07) pela situação e pela permissão; a API confere de novo."""
    if situacao == "aguardando_revisao" and "relatorio:aprovar" in permissoes:
        return [APROVAR, REPROVAR, CORRIGIR]
    if situacao in SITUACOES_REGERAVEIS and "relatorio:gerar" in permissoes:
        return [REGERAR]
    if situacao == "aprovado" and "relatorio:gerar" in permissoes:
        return [EXPORTAR]
    return []


def alerta_numeros(relatorio: Mapping[str, Any]) -> bool:
    """True quando o validador (§8.4) achou número fora do snapshot na versão atual."""
    return ALERTA_NUMERO_FORA in (relatorio.get("alertas") or [])


def motivo_bloqueio_aprovar(
    relatorio: Mapping[str, Any], versoes: Sequence[Mapping[str, Any]], nome_usuario: str | None
) -> str | None:
    """Por que "Aprovar" fica desabilitado (texto já escapado) ou None.

    Só lê o que a API mandou: o alerta de número fora do snapshot (o domínio recusa a aprovação
    com 409) e `pode_aprovar`, que prevalece quando a API mandar. Sem ele, compara o `editado_por`
    da última versão com o nome de quem entrou (RN10). Essa comparação é só uma proteção na tela:
    a API real AINDA NÃO recusa a aprovação por RN10 (pendente em #202; divergência registrada na
    #71). O MOCK já simula o comportamento-alvo (403 `segregacao-de-funcoes`).
    """
    if alerta_numeros(relatorio):
        return MSG_BLOQUEIO_NUMEROS
    if "pode_aprovar" in relatorio:
        if relatorio.get("pode_aprovar") is False:
            motivo = relatorio.get("motivo_nao_pode_aprovar")
            return escapar_markdown(str(motivo)) if motivo else MSG_SEGREGACAO
        return None
    # TODO(#202): apagar a comparação por nome quando a API mandar pode_aprovar.
    ultima = versoes[-1] if versoes else None
    if (
        ultima
        and ultima.get("origem") == "edicao_humana"
        and nome_usuario
        and ultima.get("editado_por") == nome_usuario
    ):
        return MSG_SEGREGACAO
    return None


# TODO(#203): unificar com componentes/revisao.py
def erro_justificativa(texto: str | None) -> str | None:
    """5 a 2000 caracteres sem contar espaços nas pontas (`DecisaoEntrada.justificativa`)."""
    tamanho = len((texto or "").strip())
    if tamanho < JUSTIFICATIVA_MINIMA:
        return MSG_JUSTIFICATIVA_CURTA
    if tamanho > JUSTIFICATIVA_MAXIMA:
        return MSG_JUSTIFICATIVA_LONGA
    return None


def erro_periodo(inicio: date | None, fim: date | None) -> str | None:
    """Período do diálogo de geração: os dois obrigatórios e fim ≥ início."""
    if inicio is None or fim is None:
        return MSG_PERIODO_OBRIGATORIO
    if fim < inicio:
        return MSG_PERIODO_INVERTIDO
    return None


# TODO(#203): unificar com componentes/revisao.py
def mensagens_422(erros: Sequence[Mapping[str, Any]] | None, padrao: str) -> str:
    """Mensagens do 422 da API (escapadas, sem repetir) ou o texto padrão escapado."""
    mensagens = [escapar_markdown(str(e.get("mensagem", ""))) for e in erros or [] if e.get("mensagem")]
    return " ".join(dict.fromkeys(mensagens)) or escapar_markdown(padrao)


# ------------------------------------------------------------------ texto e diff
def secoes_texto(texto: str) -> list[tuple[str | None, str]]:
    """Divide a minuta nas seções `## Título` (§8.4) para ler com subtítulos.

    Devolve (título ou None para o que vem antes do primeiro título, corpo). O corpo é texto puro.
    """
    secoes: list[tuple[str | None, list[str]]] = [(None, [])]
    for linha in (texto or "").splitlines():
        if linha.startswith("## "):
            secoes.append((linha[3:].strip(), []))
        else:
            secoes[-1][1].append(linha)
    saida = [(titulo, "\n".join(corpo).strip("\n")) for titulo, corpo in secoes]
    return [(titulo, corpo) for titulo, corpo in saida if titulo is not None or corpo.strip()]


# TODO(#203): unificar com componentes/revisao.py
def contar_linhas(diff: str | None) -> tuple[int, int]:
    """(adicionadas, removidas) de um diff unificado, sem as linhas de cabeçalho `---`/`+++`."""
    linhas = (diff or "").splitlines()
    if len(linhas) >= 2 and linhas[0].startswith("--- ") and linhas[1].startswith("+++ "):
        linhas = linhas[2:]
    return sum(1 for x in linhas if x.startswith("+")), sum(1 for x in linhas if x.startswith("-"))


# TODO(#203): unificar com componentes/revisao.py
def frase_contagem(adicionadas: int, removidas: int) -> str:
    """ "3 linhas adicionadas, 1 removida" (AC-19), antes do diff."""
    mais = "1 linha adicionada" if adicionadas == 1 else f"{adicionadas} linhas adicionadas"
    menos = "1 removida" if removidas == 1 else f"{removidas} removidas"
    return f"{mais}, {menos}"


def _rotulo_campo(campo: str) -> str:
    """Nome legível do campo do diff; campo novo da API vira texto simples ("novo_campo" → "novo campo")."""
    return CAMPOS_DIFF.get(campo) or campo.replace("_", " ").strip()


def frase_campos(alteracoes: Sequence[Mapping[str, Any]]) -> str | None:
    """ "Também mudou: conferência dos números" (escapado) além do texto; None se não houver."""
    outros = [
        escapar_markdown(_rotulo_campo(str(a.get("campo", ""))))
        for a in alteracoes
        if a.get("campo") != "texto_markdown"
    ]
    return f"Também mudou: {', '.join(outros)}" if outros else None


def linhas_versoes(versoes: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    """Tabela "Versões" (Versão, Origem, Editado por, Criada em, Situação), tudo escapado."""
    linhas = []
    for versao in versoes:
        origem = str(versao.get("origem", ""))
        linhas.append(
            {
                "Versão": escapar_markdown(str(versao.get("versao", ""))),
                "Origem": ORIGEM_VERSAO.get(origem) or escapar_markdown(origem),
                "Editado por": escapar_markdown(str(versao.get("editado_por") or "")) or SEM_VALOR,
                "Criada em": escapar_markdown(formatar_data_hora(versao.get("criada_em"))),
                "Situação": rotulo_situacao_relatorio(str(versao.get("situacao", ""))).texto,
            }
        )
    return linhas


# ------------------------------------------------------------------ dados usados (snapshot)
def metadados(relatorio: Mapping[str, Any]) -> str:
    """ "Versão dos dados: … · Modelo: … · Prompt: …" (escapado; ausentes ficam de fora)."""
    partes = [f"Versão dos dados: {relatorio.get('versao_dados') or SEM_VALOR}"]
    if relatorio.get("modelo"):
        partes.append(f"Modelo: {relatorio['modelo']}")
    if relatorio.get("prompt_versao"):
        partes.append(f"Prompt: {relatorio['prompt_versao']}")
    return escapar_markdown(" · ".join(partes))


def linhas_indicadores(relatorio: Mapping[str, Any]) -> list[dict[str, str]]:
    """Tabela "Indicadores usados" a partir de `snapshot.indicadores` (escapada para o `st.table`).

    Sem a lista no snapshot, usa os códigos de `indicadores_usados`. A web não recalcula nada.
    """
    snapshot = relatorio.get("snapshot") or {}
    indicadores = [i for i in snapshot.get("indicadores") or [] if isinstance(i, Mapping)]
    if indicadores:
        return [
            {
                "Indicador": escapar_markdown(str(i.get("nome") or i.get("codigo") or "")),
                "Valor": escapar_markdown(formatar_indicador(i)),
                "Base": escapar_markdown(base_indicador(i) or SEM_VALOR),
            }
            for i in indicadores
        ]
    return [
        {"Indicador": escapar_markdown(str(c)), "Valor": SEM_VALOR, "Base": SEM_VALOR}
        for c in relatorio.get("indicadores_usados") or []
    ]


def _tipo_coluna(nome: str, valores: Sequence[Any]) -> str:
    presentes = [v for v in valores if v is not None]
    if presentes and all(isinstance(v, str) and _DATA_ISO.match(v) for v in presentes):
        return "data"
    numericos = presentes and all(isinstance(v, int | float) and not isinstance(v, bool) for v in presentes)
    if numericos:
        if nome.startswith("taxa_") or nome in _PERCENTUAIS:
            return "percentual"
        return "inteiro" if all(isinstance(v, int) for v in presentes) else "decimal"
    return "texto"


def _rotulo_coluna(nome: str) -> str:
    texto = nome.replace("_", " ").strip()
    return texto[:1].upper() + texto[1:]


def visualizacoes_do_snapshot(relatorio: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Gráficos e tabelas usados na minuta, no formato `Visualizacao` do dashboard.

    `snapshot.visualizacoes` vem como `{codigo: [registros]}` (gold #112). As colunas saem da ordem
    das chaves e o tipo da coluna é deduzido dos valores; o gráfico só aparece se as colunas
    baterem com o desenho do dashboard (senão a tela mostra a tabela). Registro que não é objeto
    fica de fora.
    """
    snapshot = relatorio.get("snapshot") or {}
    brutas = snapshot.get("visualizacoes")
    if not isinstance(brutas, Mapping):
        return []
    titulos = snapshot.get("titulos") if isinstance(snapshot.get("titulos"), Mapping) else {}
    filtros = (
        snapshot.get("filtros") if isinstance(snapshot.get("filtros"), Mapping) else relatorio.get("filtros")
    )
    saida = []
    for codigo, valor in brutas.items():
        registros = [r for r in valor if isinstance(r, Mapping)] if isinstance(valor, list) else []
        nomes = list(dict.fromkeys(str(chave) for r in registros for chave in r))
        colunas = [
            {"nome": n, "rotulo": _rotulo_coluna(n), "tipo": _tipo_coluna(n, [r.get(n) for r in registros])}
            for n in nomes
        ]
        saida.append(
            {
                "codigo": str(codigo),
                "titulo": str(titulos.get(codigo) or codigo),
                "tipo": TIPO_POR_CODIGO.get(str(codigo), "tabela"),
                "colunas": colunas,
                "linhas": [[r.get(n) for n in nomes] for r in registros],
                "filtros": dict(filtros or {}),
                "versao_dados": str(relatorio.get("versao_dados") or ""),
            }
        )
    return saida
