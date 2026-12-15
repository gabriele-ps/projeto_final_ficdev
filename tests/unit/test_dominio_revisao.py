"""Issue #31: regras puras e bordas da revisão (memória, sem rede nem banco). Dados fictícios."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from seplag_ia.api.revisao import criar_servico_revisao, preparar_revisao
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.erros import (
    DadosInvalidos,
    NaoEncontrado,
    PermissaoNegada,
    TransicaoInvalida,
    VersaoDesatualizada,
)
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.maquina_estados import Ator, MaquinaEstados
from seplag_ia.dominio.permissoes import PERMISSOES_POR_PAPEL, Papel, Permissao
from seplag_ia.dominio.revisao import (
    Decisao,
    EdicaoMinuta,
    FaixaSla,
    ServicoRevisao,
    faixa_sla,
    mascarar_dados_extraidos,
    mascarar_nome,
    prazo_sla,
    situacoes_da_fila,
    somar_dias_uteis,
)
from seplag_ia.dominio.revisao_memoria import ArmazenamentoRevisaoEmMemoria
from seplag_ia.dominio.solicitacoes import EntradaSolicitacao, ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_modelos import CodigoPendencia, PendenciaRegistrada

S = SituacaoSolicitacao
ENTRADA = EntradaSolicitacao(
    servico="SEP07", descricao="Quero saber quais documentos preciso para a licença para capacitação."
)


def _dicionario(protocolo: str, minuta: str = "Envie o plano de estudos [1].") -> dict:
    return {
        "schema_version": "1.0",
        "protocolo": protocolo,
        "categoria": "SEP07",
        "verificacoes": [],
        "fontes": [
            {
                "indice": 1,
                "documento_id": "doc",
                "chunk_id": "doc#1",
                "titulo": "Manual fictício",
                "url": "https://exemplo.gov.br/m",
                "trecho": "Trecho fictício.",
                "data_acesso": "2026-12-01",
            }
        ],
        "pendencias": [],
        "resultado_proposto": "orientacao_fornecida",
        "minuta_resposta": minuta,
        "campos_publicos": ["protocolo", "categoria", "minuta_resposta", "fontes"],
        "versao": 1,
        "situacao": "aguardando_revisao",
    }


def _ator(papel: Papel) -> Ator:
    return Ator.equipe(uuid4(), papel, PERMISSOES_POR_PAPEL[papel])


class Cenario:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)
        self.persistencia = PersistenciaSolicitacoesEmMemoria()
        self.arm = ArmazenamentoRevisaoEmMemoria(self.persistencia)
        self.solicitacoes = ServicoSolicitacoes(
            self.persistencia,
            self.persistencia.anexos(),
            carregar_catalogo(),
            CifradorDeTeste(),
            self.relogio,
        )
        self.svc = ServicoRevisao(
            self.arm.unidade_de_trabalho,
            self.persistencia,
            self.persistencia.anexos(),
            CifradorDeTeste(),
            self.relogio,
        )

    def relogio(self) -> datetime:
        self.agora += timedelta(minutes=1)
        return self.agora

    def nova(self, com_minuta: bool = True) -> tuple[UUID, str]:
        criada = self.solicitacoes.criar(uuid4(), ENTRADA, uuid4().hex)
        protocolo = criada.detalhe.resumo.protocolo
        sid = self.persistencia.obter_por_protocolo(protocolo).id
        MaquinaEstados(self.arm.unidade_de_trabalho, lambda *a: None, self.relogio).transicionar(
            sid, S.RECEBIDA, S.EM_PROCESSAMENTO, Ator.sistema()
        )
        if com_minuta:
            self.svc.registrar_minuta_ia(sid, _dicionario(protocolo))
        return sid, protocolo


@pytest.fixture
def cen() -> Cenario:
    return Cenario()


# ------------------------------------------------------------------ funções puras
def test_dias_uteis_pulam_o_fim_de_semana() -> None:
    sexta = date(2026, 12, 11)
    assert somar_dias_uteis(sexta, 1) == date(2026, 12, 14)
    assert somar_dias_uteis(sexta, 5) == date(2026, 12, 18)
    assert prazo_sla(datetime(2026, 12, 12, 2, 0, tzinfo=UTC)) == date(2026, 12, 18)  # 11/12 em Cuiabá


@pytest.mark.parametrize(
    ("hoje", "esperada"),
    [
        (date(2026, 12, 10), FaixaSla.NO_PRAZO),
        (date(2026, 12, 16), FaixaSla.VENCE_D2),
        (date(2026, 12, 19), FaixaSla.VENCIDA),
    ],
)
def test_faixa_sla(hoje: date, esperada: FaixaSla) -> None:
    assert faixa_sla(date(2026, 12, 18), hoje) is esperada


def test_mascarar_nome_e_dados() -> None:
    assert mascarar_nome("Maria Fictícia") == "M*** F***"
    assert mascarar_nome(None) == "***"
    dados = {
        "cpf": {"valor": "529.982.247-25", "origem": {"trecho": "CPF 529.982.247-25"}},
        "lista": {"valor": ["a", 1, None, True], "origem": {}},
    }
    claro = mascarar_dados_extraidos(dados, em_claro=True)
    assert claro["cpf"] == {"valor": "[CPF]", "origem": {"trecho": "CPF [CPF]"}}
    assert claro["lista"]["valor"] == ["a", 1, None, True]
    oculto = mascarar_dados_extraidos(dados, em_claro=False)
    assert oculto["cpf"] == {"valor": "***", "origem": {"trecho": "***"}}
    assert oculto["lista"]["valor"] == ["***", "***", None, True]


def test_fila_padrao_por_papel() -> None:
    assert situacoes_da_fila(PERMISSOES_POR_PAPEL[Papel.GESTOR]) == {S.AGUARDANDO_REVISAO}
    assert S.EM_CORRECAO in situacoes_da_fila(PERMISSOES_POR_PAPEL[Papel.ATENDENTE])
    assert S.AGUARDANDO_COMPLEMENTACAO in situacoes_da_fila(PERMISSOES_POR_PAPEL[Papel.AUDITOR])


# ------------------------------------------------------------------ bordas do serviço
def test_sistema_e_solicitante_nao_usam_a_revisao(cen: Cenario) -> None:
    _, protocolo = cen.nova()
    with pytest.raises(PermissaoNegada):
        cen.svc.decidir(Ator.sistema(), protocolo, Decisao.APROVAR, 1, None)
    with pytest.raises(PermissaoNegada):
        cen.svc.fila(Ator.equipe(uuid4(), Papel.SOLICITANTE, frozenset({Permissao.SOLICITACAO_PROPRIA})))


def test_protocolo_inexistente_e_sem_minuta(cen: Cenario) -> None:
    revisor = _ator(Papel.REVISOR)
    with pytest.raises(NaoEncontrado):
        cen.svc.obter(revisor, "SEPLAG-2026-999999")
    _, protocolo = cen.nova(com_minuta=False)
    with pytest.raises(NaoEncontrado):
        cen.svc.obter(revisor, protocolo)
    with pytest.raises(TransicaoInvalida):
        cen.svc.decidir(revisor, protocolo, Decisao.APROVAR, 1, None)
    with pytest.raises(TransicaoInvalida):
        cen.svc.criar_versao(revisor, protocolo, EdicaoMinuta(1, "Texto."))
    with pytest.raises(NaoEncontrado):
        cen.svc.registrar_minuta_ia(uuid4(), _dicionario(protocolo))


def test_minuta_fora_do_contrato_e_422(cen: Cenario) -> None:
    sid, protocolo = cen.nova(com_minuta=False)
    with pytest.raises(DadosInvalidos):
        cen.svc.registrar_minuta_ia(sid, _dicionario("SEPLAG-2026-999999"))
    cen.svc.registrar_minuta_ia(sid, _dicionario(protocolo))
    with pytest.raises(DadosInvalidos):  # cita [2], que não existe nas fontes
        cen.svc.criar_versao(_ator(Papel.ATENDENTE), protocolo, EdicaoMinuta(1, "Veja [2]."))
    assert [v.versao for v in cen.svc.listar_versoes(_ator(Papel.ATENDENTE), protocolo)] == [1]


def test_edicao_concorrente_na_memoria_e_versao_desatualizada(cen: Cenario) -> None:
    sid, protocolo = cen.nova()
    uow = cen.arm.unidade_de_trabalho()
    with uow:
        atual = uow.revisao.versao_atual(sid)  # a unidade leu a versão 1
        cen.svc.criar_versao(_ator(Papel.ATENDENTE), protocolo, EdicaoMinuta(1, "Outra pessoa salvou [1]."))
        uow.revisao.inserir_versao(replace(atual, id=uuid4(), versao=2))
        with pytest.raises(VersaoDesatualizada):
            uow.commit()
    assert [v.versao for v in cen.svc.listar_versoes(_ator(Papel.REVISOR), protocolo)] == [1, 2]


def test_complementacao_sem_pendencia_publica(cen: Cenario) -> None:
    _, protocolo = cen.nova()
    interna = PendenciaRegistrada(CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE, "interna")
    with pytest.raises(DadosInvalidos):
        cen.svc.pedir_complementacao(_ator(Papel.ATENDENTE), protocolo, 1, [interna], None)
    with pytest.raises(DadosInvalidos):
        cen.svc.pedir_complementacao(_ator(Papel.ATENDENTE), protocolo, 1, [], None)


def test_obter_versao_inexistente(cen: Cenario) -> None:
    _, protocolo = cen.nova()
    with pytest.raises(NaoEncontrado):
        cen.svc.obter_versao(_ator(Papel.REVISOR), protocolo, 7)


def test_relogio_sem_fuso_e_erro_de_programacao(cen: Cenario) -> None:
    cen.nova()
    svc = ServicoRevisao(
        cen.arm.unidade_de_trabalho,
        cen.persistencia,
        cen.persistencia.anexos(),
        CifradorDeTeste(),
        lambda: datetime(2026, 12, 10, 14, 0),
    )
    with pytest.raises(ValueError, match="fuso"):
        svc.fila(_ator(Papel.REVISOR))


def test_preparacao_da_api_segue_as_solicitacoes() -> None:
    config = carregar_configuracao({"AMBIENTE": "teste"})
    assert preparar_revisao(config, None) is None
    assert criar_servico_revisao(None) is None
    persistencia = PersistenciaSolicitacoesEmMemoria()
    solicitacoes = ServicoSolicitacoes(
        persistencia, persistencia.anexos(), carregar_catalogo(), CifradorDeTeste()
    )
    assert isinstance(preparar_revisao(config, solicitacoes), ServicoRevisao)


# ------------------------------------------------------------------ reprocessamento (#256)
def test_reprocessar_em_correcao_volta_ao_processamento_e_gera_versao_nova(cen: Cenario) -> None:
    sid, protocolo = cen.nova()
    cen.svc.decidir(_ator(Papel.REVISOR), protocolo, Decisao.REPROVAR, 1, "Faltou citar a norma.")
    resultado = cen.svc.reprocessar(_ator(Papel.ATENDENTE), protocolo)
    assert resultado.motivo == "reprocessamento"
    assert resultado.decisao.situacao is S.EM_PROCESSAMENTO
    assert (resultado.decisao.versao, resultado.decisao.publicada) == (1, False)
    with pytest.raises(TransicaoInvalida):  # pedido repetido: não dispara outra execução
        cen.svc.reprocessar(_ator(Papel.ATENDENTE), protocolo)
    cen.svc.registrar_minuta_ia(sid, _dicionario(protocolo, "Envie o plano de estudos atualizado [1]."))
    assert [v.versao for v in cen.svc.listar_versoes(_ator(Papel.REVISOR), protocolo)] == [1, 2]


def test_reprocessar_erro_de_processamento_e_retentativa(cen: Cenario) -> None:
    sid, protocolo = cen.nova(com_minuta=False)
    MaquinaEstados(cen.arm.unidade_de_trabalho, lambda *a: None, cen.relogio).transicionar(
        sid, S.EM_PROCESSAMENTO, S.ERRO_PROCESSAMENTO, Ator.sistema()
    )
    resultado = cen.svc.reprocessar(_ator(Papel.REVISOR), protocolo)
    assert (resultado.motivo, resultado.decisao.versao) == ("retentativa", 1)
    assert resultado.decisao.situacao is S.EM_PROCESSAMENTO


def test_reprocessar_exige_editar_e_situacao_certa(cen: Cenario) -> None:
    _, protocolo = cen.nova()
    with pytest.raises(PermissaoNegada):
        cen.svc.reprocessar(_ator(Papel.AUDITOR), protocolo)
    with pytest.raises(TransicaoInvalida):  # aguardando_revisao
        cen.svc.reprocessar(_ator(Papel.ATENDENTE), protocolo)
    with pytest.raises(NaoEncontrado):
        cen.svc.reprocessar(_ator(Papel.ATENDENTE), "SEPLAG-2026-999999")
