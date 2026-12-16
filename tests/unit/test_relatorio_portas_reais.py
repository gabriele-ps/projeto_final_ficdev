"""Portas reais do relatório gerencial (#234): redator da IA e montagem na API. Sem LLM real."""

from __future__ import annotations

from datetime import UTC, date, datetime

import pytest
from apoio_relatorios import snapshot_ficticio

from seplag_ia.api.relatorios import criar_redator, criar_servico_relatorios
from seplag_ia.api.solicitacoes import preparar_solicitacoes
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.dominio.relatorios_portas import ALERTA_NUMERO_FORA, FiltrosRelatorio, Snapshot
from seplag_ia.ia.llm import ClienteFalso
from seplag_ia.ia.relatorio.minuta import _metadados
from seplag_ia.ia.relatorio.redator import RedatorMinutaIA, sem_metadados

FILTROS = FiltrosRelatorio(date(2026, 11, 1), date(2026, 11, 30), ("SEP07",))
SNAPSHOT = Snapshot(conteudo=snapshot_ficticio(FILTROS), versao_dados="a" * 64)
SECOES = ("Resumo", "Indicadores", "Tendências observáveis", "Pendências", "Limitações dos dados")


def texto(primeira: str) -> str:
    corpos = (primeira,) + ("Sem observações.",) * (len(SECOES) - 1)
    return "\n\n".join(f"## {s}\n\n{c}" for s, c in zip(SECOES, corpos, strict=True))


BOM = texto("Foram recebidas 48 solicitações e o SLA ficou em 81,25%.")


class Fabrica:
    def __init__(self, *respostas: str) -> None:
        self.cliente = ClienteFalso(list(respostas))
        self.chamadas = 0

    def __call__(self) -> ClienteFalso:
        self.chamadas += 1
        return self.cliente


def test_gerar_copia_a_minuta_da_ia_e_monta_o_cliente_uma_vez() -> None:
    fabrica = Fabrica(BOM, BOM)
    redator = RedatorMinutaIA(fabrica)
    assert fabrica.chamadas == 0  # a API sobe sem montar o cliente

    minuta = redator.gerar(SNAPSHOT, FILTROS)
    redator.gerar(SNAPSHOT, FILTROS)

    assert fabrica.chamadas == 1
    assert minuta.texto_markdown.startswith(BOM) and "## Metadados" in minuta.texto_markdown
    assert minuta.alertas == ()
    assert minuta.modelo and minuta.prompt_versao
    assert set(minuta.indicadores_usados) == set(SNAPSHOT.conteudo)
    assert "SEP07" in str(fabrica.cliente.chamadas[0].mensagens)  # filtros vão ao prompt


def test_gerar_com_numero_inventado_duas_vezes_sai_com_alerta() -> None:
    ruim = texto("Foram recebidas 97 solicitações.")
    minuta = RedatorMinutaIA(Fabrica(ruim, ruim)).gerar(SNAPSHOT, FILTROS)
    assert ALERTA_NUMERO_FORA in minuta.alertas


def test_validar_texto_humano_ignora_os_metadados() -> None:
    redator = RedatorMinutaIA(Fabrica())
    metadados = "\n\n## Metadados\n\n- Modelo: `gpt-5.6-terra`\n- Gerado em: `2026-12-15T10:31:07`\n"
    assert redator.validar(BOM + metadados, SNAPSHOT, FILTROS) == ()
    assert redator.validar(texto("Foram 97 pedidos.") + metadados, SNAPSHOT, FILTROS) == (ALERTA_NUMERO_FORA,)
    assert redator.validar("Período de 01/11/2026 a 30/11/2026.", SNAPSHOT, FILTROS) == ()


def test_sem_metadados_tira_so_titulo_hash_e_horario() -> None:
    meta = "## Metadados\n\n- Modelo: `gpt-5.6-terra`\n- Gerado em: `2026-12-15T10:31:07`"
    assert sem_metadados(f"## Resumo\n\nx\n\n{meta}") == "## Resumo\n\nx\n\n\n- Modelo: `gpt-5.6-terra`"
    assert sem_metadados("## Resumo\n\nx") == "## Resumo\n\nx"
    assert sem_metadados("- Gerado em: 97 pedidos") == "- Gerado em: 97 pedidos"  # prefixo não esconde número


def _metadados_reais() -> str:
    return _metadados(
        "9f3e0c12" * 8,
        FILTROS.como_json(),
        "gpt-5.6-terra",
        "relatorio_gerencial.v1",
        datetime(2026, 12, 16, 10, 31, 7, tzinfo=UTC),
    )


def test_nota_depois_dos_metadados_nao_gera_alerta() -> None:
    """#279: nota do gestor no fim do texto (depois de ## Metadados) não bloqueia a aprovação."""
    redator = RedatorMinutaIA(Fabrica())
    editado = f"{BOM}\n\n{_metadados_reais()}\n\n> Nota do gestor: texto conferido na revisão (e2e).\n"
    assert redator.validar(editado, SNAPSHOT, FILTROS) == ()


def test_numero_inventado_depois_dos_metadados_gera_alerta() -> None:
    redator = RedatorMinutaIA(Fabrica())
    editado = f"{BOM}\n\n{_metadados_reais()}\n\n> Nota do gestor: foram 97 pedidos.\n"
    assert redator.validar(editado, SNAPSHOT, FILTROS) == (ALERTA_NUMERO_FORA,)


@pytest.mark.parametrize(
    "linha", ["- Gerado em: `97`", "- Versão dos dados (hash do snapshot): `97 pedidos`"]
)
def test_linha_que_imita_metadados_com_numero_inventado_gera_alerta(linha: str) -> None:
    redator = RedatorMinutaIA(Fabrica())
    editado = f"{BOM}\n\n{_metadados_reais()}\n{linha}\n"
    assert redator.validar(editado, SNAPSHOT, FILTROS) == (ALERTA_NUMERO_FORA,)


def test_titulo_metadados_no_meio_nao_esconde_numero_inventado() -> None:
    redator = RedatorMinutaIA(Fabrica())
    meta = "\n\n## Metadados\n\n- Modelo: `gpt-5.6-terra`\n"
    no_meio = BOM + "\n\n## Metadados\n\nForam 97 pedidos." + meta
    acrescentado = BOM + meta + "Foram 97 pedidos.\n"
    assert redator.validar(no_meio, SNAPSHOT, FILTROS) == (ALERTA_NUMERO_FORA,)
    assert redator.validar(acrescentado, SNAPSHOT, FILTROS) == (ALERTA_NUMERO_FORA,)


def test_criar_redator_depende_da_chave() -> None:
    fabrica = Fabrica()
    assert criar_redator({}, fabrica) is None
    assert criar_redator({"OPENAI_API_KEY": "  "}, fabrica) is None
    assert criar_redator({"OPENAI_API_KEY": "chave-ficticia", "LLM_TIMEOUT_S": "abc"}, fabrica) is None
    assert isinstance(criar_redator({"OPENAI_API_KEY": "chave-ficticia"}, fabrica), RedatorMinutaIA)
    assert fabrica.chamadas == 0


def test_em_memoria_o_redator_vale_para_editar_mas_gerar_segue_sem_fonte() -> None:
    solicitacoes = preparar_solicitacoes(carregar_configuracao({"AMBIENTE": "teste"}))
    redator = RedatorMinutaIA(Fabrica())
    servico = criar_servico_relatorios(solicitacoes, redator)
    assert servico is not None
    assert servico._redator is redator and servico._fonte is None
    assert criar_servico_relatorios(None, redator) is None
