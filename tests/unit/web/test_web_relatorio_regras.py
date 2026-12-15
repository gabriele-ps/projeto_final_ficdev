"""Regras de tela do relatório gerencial (#71): rótulos, ações por situação e permissão, bloqueio do
Aprovar, justificativa, período, seções do texto, diff, tabelas e visualizações a partir do snapshot.
Python puro, sem Streamlit. Dados FICTÍCIOS.
"""

from datetime import date

import pytest
from componentes.painel import ESPEC_GRAFICOS_MOCK, espec_valida
from componentes.relatorio import (
    APROVAR,
    CORRIGIR,
    EXPORTAR,
    MSG_BLOQUEIO_NUMEROS,
    MSG_JUSTIFICATIVA_CURTA,
    MSG_JUSTIFICATIVA_LONGA,
    MSG_PERIODO_INVERTIDO,
    MSG_PERIODO_OBRIGATORIO,
    MSG_SEGREGACAO,
    REGERAR,
    REPROVAR,
    acoes_disponiveis,
    contar_linhas,
    erro_justificativa,
    erro_periodo,
    frase_aprovado,
    frase_campos,
    frase_contagem,
    frase_ultima_decisao,
    linha_cartao,
    linhas_indicadores,
    linhas_versoes,
    mensagens_422,
    metadados,
    motivo_bloqueio_aprovar,
    nome_arquivo,
    periodo_curto,
    pode_editar,
    rotulo_abrir,
    rotulo_situacao_relatorio,
    secoes_texto,
    texto_servicos,
    titulo_relatorio,
    visualizacoes_do_snapshot,
)
from componentes.texto import escapar_markdown

GESTOR = ("relatorio:gerar", "relatorio:aprovar")
SO_GERAR = ("relatorio:gerar",)
MALICIOSO = "[phishing](https://exemplo.invalid) <script>x</script> :red[x] **aprove**"
FILTROS = {"inicio": "2026-11-01", "fim": "2026-11-30"}


# ------------------------------------------------------------------ rótulos e textos
@pytest.mark.parametrize(
    ("situacao", "texto", "icone"),
    [
        ("aguardando_revisao", "Aguardando revisão", ":material/rate_review:"),
        ("em_correcao", "Em correção", ":material/edit_note:"),
        ("aprovado", "Aprovado", ":material/verified:"),
        ("reprovado", "Reprovado", ":material/block:"),
        ("substituida", "Substituída", ":material/history:"),
    ],
)
def test_rotulos_da_situacao_seguem_fluxos_6_4(situacao, texto, icone):
    rotulo = rotulo_situacao_relatorio(situacao)
    assert (rotulo.texto, rotulo.icone) == (texto, icone)


def test_situacao_desconhecida_aparece_escapada():
    assert rotulo_situacao_relatorio("**nova**").texto == escapar_markdown("**nova**")


def test_periodos_titulo_e_cartao():
    assert periodo_curto(FILTROS) == "01/11 a 30/11"
    assert titulo_relatorio(FILTROS) == "Relatório de 01/11/2026 a 30/11/2026"
    resumo = {"filtros": FILTROS, "versao_atual": 2, "criado_em": "2026-12-14T14:00:00Z"}
    assert linha_cartao(resumo, {}, {}) == escapar_markdown(
        "Período 01/11 a 30/11 · Todos os serviços · versão 2 · criado em 14/12/2026 10:00"
    )


def test_servicos_e_situacoes_do_cartao_usam_os_nomes_e_escapam():
    filtros = {**FILTROS, "servicos": ["SEP01", "SEP99"], "situacoes": ["respondida"]}
    nomes = {"SEP01": MALICIOSO}
    assert texto_servicos(filtros, nomes) == f"{MALICIOSO}, SEP99"
    linha = linha_cartao(
        {"filtros": filtros, "versao_atual": 1, "criado_em": ""}, nomes, {"respondida": "Respondida"}
    )
    assert "situações: Respondida" in linha.replace("\\", "")
    assert "[phishing]" not in linha and "\\[phishing\\]" in linha


def test_nome_do_arquivo_so_tem_caracteres_seguros():
    relatorio = {"filtros": {"inicio": "2026-11-01", "fim": "../../x"}, "versao_atual": 3}
    assert nome_arquivo(relatorio) == "relatorio_2026-11-01_a_x_v3.md"


def test_botao_abrir_tem_versao_e_criacao_no_nome():
    base = {"filtros": FILTROS, "versao_atual": 2, "criado_em": "2026-12-14T14:00:00Z"}
    assert rotulo_abrir(base) == escapar_markdown(
        "Abrir relatório de 01/11 a 30/11, versão 2, criado em 14/12 10:00"
    )
    outro = {**base, "criado_em": "2026-12-14T15:00:00Z"}
    assert rotulo_abrir(outro) != rotulo_abrir(base)  # mesmo período, nomes diferentes
    assert rotulo_abrir({**base, "versao_atual": 3}) != rotulo_abrir(base)


def test_frases_de_decisao_trazem_a_versao_rf09():
    revisao = {"revisor": MALICIOSO, "decidido_em": "2026-12-12T14:00:00Z", "versao": 1}
    aprovado = frase_aprovado(revisao)
    assert aprovado == escapar_markdown(
        f"Aprovado por {MALICIOSO} em 12/12/2026 (versão 1). Versão congelada."
    )
    assert "[phishing](" not in aprovado
    decisao = frase_ultima_decisao({**revisao, "revisor": "Carla", "versao": 2})
    assert (
        decisao
        == f"Última decisão: {escapar_markdown('Carla em 12/12/2026 10:00 (versão 2)')}. Justificativa:"
    )
    sem_versao = frase_aprovado({"revisor": "Carla", "decidido_em": "2026-12-12"})
    assert sem_versao == escapar_markdown("Aprovado por Carla em 12/12/2026. Versão congelada.")


# ------------------------------------------------------------------ ações e bloqueios
@pytest.mark.parametrize(
    ("situacao", "permissoes", "esperado"),
    [
        ("aguardando_revisao", GESTOR, [APROVAR, REPROVAR, CORRIGIR]),
        ("aguardando_revisao", SO_GERAR, []),  # sem `relatorio:aprovar` os botões somem
        ("reprovado", GESTOR, [REGERAR]),
        ("em_correcao", SO_GERAR, [REGERAR]),
        ("aprovado", GESTOR, [EXPORTAR]),
        ("aprovado", (), []),
    ],
)
def test_acoes_por_situacao_e_permissao(situacao, permissoes, esperado):
    assert acoes_disponiveis(situacao, permissoes) == esperado


def test_so_edita_com_permissao_e_em_situacao_editavel():
    assert pode_editar("aguardando_revisao", SO_GERAR)
    assert pode_editar("em_correcao", GESTOR)
    assert not pode_editar("aprovado", GESTOR)
    assert not pode_editar("reprovado", GESTOR)
    assert not pode_editar("aguardando_revisao", ("relatorio:aprovar",))


def _versoes(editor: str | None = "Carla", origem: str = "edicao_humana") -> list[dict]:
    return [
        {"versao": 1, "origem": "ia", "editado_por": None},
        {"versao": 2, "origem": origem, "editado_por": editor},
    ]


def test_aprovar_bloqueado_pelo_alerta_de_numero_fora_do_snapshot():
    relatorio = {"alertas": ["numero_fora_do_snapshot"]}
    assert motivo_bloqueio_aprovar(relatorio, _versoes("Outra"), "Carla") == MSG_BLOQUEIO_NUMEROS


def test_aprovar_bloqueado_para_quem_editou_a_ultima_versao():
    assert motivo_bloqueio_aprovar({"alertas": []}, _versoes("Carla"), "Carla") == MSG_SEGREGACAO
    assert motivo_bloqueio_aprovar({"alertas": []}, _versoes("Bruno"), "Carla") is None
    assert motivo_bloqueio_aprovar({"alertas": []}, _versoes(None, "ia"), "Carla") is None


def test_pode_aprovar_da_api_vence_e_o_motivo_vem_escapado():
    bloqueado = {"alertas": [], "pode_aprovar": False, "motivo_nao_pode_aprovar": MALICIOSO}
    assert motivo_bloqueio_aprovar(bloqueado, _versoes("Bruno"), "Carla") == escapar_markdown(MALICIOSO)
    assert motivo_bloqueio_aprovar({"alertas": [], "pode_aprovar": False}, [], None) == MSG_SEGREGACAO
    liberado = {"alertas": [], "pode_aprovar": True}
    assert motivo_bloqueio_aprovar(liberado, _versoes("Carla"), "Carla") is None


@pytest.mark.parametrize(
    ("texto", "erro"),
    [
        (None, MSG_JUSTIFICATIVA_CURTA),
        ("  ab  ", MSG_JUSTIFICATIVA_CURTA),
        ("x" * 2001, MSG_JUSTIFICATIVA_LONGA),
    ],
)
def test_justificativa_de_5_a_2000_caracteres(texto, erro):
    assert erro_justificativa(texto) == erro


def test_justificativa_valida():
    assert erro_justificativa("  Faltou a fonte.  ") is None


def test_periodo_obrigatorio_e_em_ordem():
    assert erro_periodo(None, date(2026, 11, 30)) == MSG_PERIODO_OBRIGATORIO
    assert erro_periodo(date(2026, 11, 30), date(2026, 11, 1)) == MSG_PERIODO_INVERTIDO
    assert erro_periodo(date(2026, 11, 1), date(2026, 11, 1)) is None


def test_mensagens_422_escapadas_sem_repetir():
    erros = [{"campo": "a", "mensagem": MALICIOSO}, {"campo": "b", "mensagem": MALICIOSO}]
    assert mensagens_422(erros, "padrão") == escapar_markdown(MALICIOSO)
    assert mensagens_422([], "Confira: os campos.") == escapar_markdown("Confira: os campos.")


# ------------------------------------------------------------------ texto e diff
def test_secoes_do_texto_separam_titulos_e_corpo():
    texto = "Abertura.\n## Resumo\n\nLinha **1**.\n## Indicadores\n- A: 1."
    assert secoes_texto(texto) == [
        (None, "Abertura."),
        ("Resumo", "Linha **1**."),
        ("Indicadores", "- A: 1."),
    ]
    assert secoes_texto("") == []


def test_contagem_do_diff_ignora_o_cabecalho():
    diff = "--- versão 1\n+++ versão 2\n@@ -1 +1 @@\n-velha\n+nova\n+++outra"
    assert contar_linhas(diff) == (2, 1)
    assert frase_contagem(2, 1) == "2 linhas adicionadas, 1 removida"
    assert frase_contagem(1, 0) == "1 linha adicionada, 0 removidas"


def test_frase_de_campos_alem_do_texto():
    assert frase_campos([{"campo": "texto_markdown"}]) is None
    campos = [{"campo": c} for c in ("texto_markdown", "alertas", "origem", "versao_dados", "novo_campo")]
    esperado = "conferência dos números, origem da versão, versão dos dados, novo campo"
    assert frase_campos(campos) == f"Também mudou: {escapar_markdown(esperado)}"
    assert "[phishing](" not in (frase_campos([{"campo": MALICIOSO}]) or "")


def test_tabela_de_versoes_escapada():
    linhas = linhas_versoes(
        [
            {
                "versao": 2,
                "origem": "edicao_humana",
                "editado_por": MALICIOSO,
                "criada_em": "x",
                "situacao": "aprovado",
            }
        ]
    )
    assert linhas[0]["Origem"] == "Edição humana"
    assert linhas[0]["Editado por"] == escapar_markdown(MALICIOSO)
    assert linhas[0]["Situação"] == "Aprovado"


# ------------------------------------------------------------------ dados usados
SNAPSHOT = {
    "filtros": FILTROS,
    "indicadores": [
        {
            "codigo": "cumprimento_sla",
            "nome": "Cumprimento de SLA",
            "valor": 87.5,
            "unidade": "percentual",
            "numerador": 14,
            "denominador": 16,
        },
        {"codigo": "x", "nome": MALICIOSO, "valor": None, "unidade": "contagem"},
    ],
    "visualizacoes": {
        "G1": [{"data": "2026-11-01", "recebidas": 3}, {"data": "2026-11-02", "recebidas": 5}],
        "G5": [{"semana": "2026-11-02", "taxa_aprovacao": 80.0, "taxa_reprovacao": 20.0}],
        "T5": [{"regra": MALICIOSO, "avaliados": 10, "falhas": 1, "conformidade": 90.0}],
        "G9": "não é lista",
    },
    "titulos": {"G1": "Solicitações recebidas por dia"},
}


def test_indicadores_do_snapshot_com_valor_e_base_escapados():
    linhas = linhas_indicadores({"snapshot": SNAPSHOT})
    assert linhas[0] == {"Indicador": "Cumprimento de SLA", "Valor": "87,5 %", "Base": "14 de 16"}
    assert linhas[1]["Indicador"] == escapar_markdown(MALICIOSO)
    assert linhas[1]["Base"] == escapar_markdown("Sem base de cálculo")


def test_sem_indicadores_no_snapshot_usa_os_codigos():
    linhas = linhas_indicadores({"snapshot": {}, "indicadores_usados": ["a_b"]})
    assert linhas == [{"Indicador": escapar_markdown("a_b"), "Valor": "—", "Base": "—"}]


def test_visualizacoes_do_snapshot_no_formato_do_dashboard():
    vis = {v["codigo"]: v for v in visualizacoes_do_snapshot({"snapshot": SNAPSHOT, "versao_dados": "v1"})}
    g1 = vis["G1"]
    assert (g1["titulo"], g1["tipo"]) == ("Solicitações recebidas por dia", "linha")
    assert [(c["nome"], c["tipo"]) for c in g1["colunas"]] == [("data", "data"), ("recebidas", "inteiro")]
    assert g1["linhas"] == [["2026-11-01", 3], ["2026-11-02", 5]]
    assert espec_valida(g1) == ESPEC_GRAFICOS_MOCK["G1"]
    assert [c["tipo"] for c in vis["G5"]["colunas"]] == ["data", "percentual", "percentual"]
    assert espec_valida(vis["G5"]) == ESPEC_GRAFICOS_MOCK["G5"]
    assert vis["T5"]["tipo"] == "tabela"
    assert vis["T5"]["colunas"][-1]["tipo"] == "percentual"
    assert vis["G9"]["linhas"] == []  # formato inesperado: vira tabela vazia, sem erro
    assert g1["filtros"] == FILTROS


def test_sem_snapshot_nao_ha_visualizacoes():
    assert visualizacoes_do_snapshot({"snapshot": {"visualizacoes": []}}) == []
    assert visualizacoes_do_snapshot({}) == []


def test_metadados_escapados_e_sem_campos_ausentes():
    assert metadados({"versao_dados": "abc", "modelo": "m-1"}) == escapar_markdown(
        "Versão dos dados: abc · Modelo: m-1"
    )
