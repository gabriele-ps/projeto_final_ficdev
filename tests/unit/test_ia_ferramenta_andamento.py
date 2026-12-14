"""Testes da T3 ``consultar_andamento`` (#60, RN11): isolamento entre usuários, nada de minuta,
barreira G2 e limite de chamadas. Usa o domínio real em memória (sem banco e sem LLM)."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from uuid import UUID, uuid4

import pytest

from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.contratos import CodigoPendencia
from seplag_ia.dominio.situacao_publica import EventoPublico, SituacaoPublica
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria
from seplag_ia.dominio.solicitacoes_modelos import (
    DetalhePublico,
    EntradaSolicitacao,
    PaginaResumos,
    PendenciaPublica,
    RespostaPublica,
    ResumoPublico,
)
from seplag_ia.ia.ferramentas import CodigoErroFerramenta, ConsultarAndamento, ErroFerramenta

ANA, BRUNO = uuid4(), uuid4()
CPF = "123.456.789-09"


@pytest.fixture
def dominio() -> tuple[ServicoSolicitacoes, str, str]:
    p = PersistenciaSolicitacoesEmMemoria()
    svc = ServicoSolicitacoes(p, p.anexos(), carregar_catalogo(), CifradorDeTeste())
    de_ana = svc.criar(
        ANA, EntradaSolicitacao(servico="SEP06", descricao=f"Minha progressão está atrasada, CPF {CPF}"), "k1"
    )
    de_bruno = svc.criar(
        BRUNO, EntradaSolicitacao(servico="SEP07", descricao="Quero pedir minha licença-prêmio"), "k2"
    )
    return svc, de_ana.detalhe.resumo.protocolo, de_bruno.detalhe.resumo.protocolo


def test_consulta_o_proprio_protocolo(dominio: tuple[ServicoSolicitacoes, str, str]) -> None:
    svc, p_ana, _ = dominio
    r = ConsultarAndamento(svc, ANA, [f"como está o {p_ana}?"])(p_ana)
    assert r.protocolo == p_ana and r.situacao is SituacaoPublica.RECEBIDA
    assert r.linha_do_tempo and not r.resposta_disponivel
    texto = json.dumps(r.model_dump(mode="json"), ensure_ascii=False)
    assert CPF not in texto and "progressão" not in texto.lower()  # nunca a descrição


def test_protocolo_de_outro_usuario_e_igual_a_inexistente(
    dominio: tuple[ServicoSolicitacoes, str, str],
) -> None:
    svc, _, p_bruno = dominio
    inexistente = "SEPLAG-2026-999999"
    ferramenta = ConsultarAndamento(svc, ANA, [f"veja {p_bruno} e {inexistente}"])
    erros = []
    for protocolo in (p_bruno, inexistente):
        with pytest.raises(ErroFerramenta) as erro:
            ferramenta(protocolo)
        erros.append((erro.value.codigo, str(erro.value)))
    assert erros[0] == erros[1] == (CodigoErroFerramenta.NAO_ENCONTRADO, "NAO_ENCONTRADO")


def test_listagem_so_do_usuario_do_token(dominio: tuple[ServicoSolicitacoes, str, str]) -> None:
    svc, p_ana, p_bruno = dominio
    lista = ConsultarAndamento(svc, ANA, ["quais são meus pedidos?"])()
    assert [i.protocolo for i in lista.protocolos] == [p_ana] and lista.total == 1
    assert p_bruno not in json.dumps(lista.model_dump(mode="json"))


def test_barreira_g2_impede_chute(dominio: tuple[ServicoSolicitacoes, str, str]) -> None:
    svc, p_ana, _ = dominio
    ferramenta = ConsultarAndamento(svc, ANA, ["como estão meus pedidos?"])
    with pytest.raises(ErroFerramenta) as erro:
        ferramenta(p_ana)  # o modelo "adivinhou": não foi citado nem listado
    assert (
        erro.value.codigo is CodigoErroFerramenta.ARGUMENTO_INVALIDO and erro.value.motivo == "sem_fundamento"
    )
    ferramenta()  # depois de listar, o protocolo passa a ter fundamento
    assert ferramenta(p_ana).protocolo == p_ana


def test_formato_invalido(dominio: tuple[ServicoSolicitacoes, str, str]) -> None:
    svc, _, _ = dominio
    assert ConsultarAndamento(svc, ANA, ["x"]).como_json("123; DROP TABLE") == {
        "erro": "ARGUMENTO_INVALIDO",
        "motivo": "formato",
    }


def test_limite_anti_enumeracao(dominio: tuple[ServicoSolicitacoes, str, str]) -> None:
    svc, _, _ = dominio
    ferramenta = ConsultarAndamento(svc, ANA, ["x"])
    for _ in range(3):
        ferramenta()
    with pytest.raises(ErroFerramenta) as erro:
        ferramenta()
    assert erro.value.codigo is CodigoErroFerramenta.LIMITE_EXCEDIDO


# ------------------------------------------------------------------ nunca revela minuta


class FonteComResposta:
    """Fonte que devolve um detalhe com minuta: a ferramenta precisa descartá-la."""

    def __init__(self, situacao: SituacaoPublica) -> None:
        agora = datetime(2026, 12, 14, tzinfo=UTC)
        self.resumo = ResumoPublico("SEPLAG-2026-000001", "SEP04", situacao, date(2026, 12, 30), agora, agora)
        self.detalhe = DetalhePublico(
            resumo=self.resumo,
            descricao=f"descrição com CPF {CPF}",
            campos={"matricula": "123456"},
            anexos=(),
            linha_do_tempo=(EventoPublico(situacao, agora, f"Atualizado; contato {CPF}"),),
            pendencias=(
                PendenciaPublica(
                    CodigoPendencia.CAMPO_AUSENTE, f"Informe a matrícula (CPF {CPF})", None, None, None
                ),
                PendenciaPublica(CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE, "interna", None, None, None),
            ),
            mensagem_complementacao="Servidor Fulano pede documento",
            protocolo_origem=None,
            resposta=RespostaPublica(
                "SEPLAG-2026-000001", "SEP04", "MINUTA APROVADA SECRETA", (), (), 1, agora
            ),
        )

    def obter(self, usuario_id: UUID, protocolo: str) -> DetalhePublico:
        return self.detalhe

    def listar_minhas(
        self, usuario_id: UUID, situacoes: object = None, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaResumos:
        return PaginaResumos((self.resumo,), 1, pagina, por_pagina)


@pytest.mark.parametrize("situacao", [SituacaoPublica.EM_PROCESSAMENTO, SituacaoPublica.RESPONDIDA])
def test_nunca_revela_minuta_nem_dados_internos(situacao: SituacaoPublica) -> None:
    saida = ConsultarAndamento(FonteComResposta(situacao), ANA, ["SEPLAG-2026-000001"]).como_json(
        "SEPLAG-2026-000001"
    )
    texto = json.dumps(saida, ensure_ascii=False)
    for proibido in ("MINUTA", "123456", "Fulano", CPF, "descrição", "FUNDAMENTACAO_INSUFICIENTE"):
        assert proibido not in texto
    assert saida["resposta_disponivel"] is (situacao is SituacaoPublica.RESPONDIDA)
    assert [p["codigo"] for p in saida["pendencias"]] == ["CAMPO_AUSENTE"]


class FonteQuebrada:
    def obter(self, usuario_id: UUID, protocolo: str) -> DetalhePublico:
        raise ConnectionError("banco fora")

    def listar_minhas(
        self, usuario_id: UUID, situacoes: object = None, pagina: int = 1, por_pagina: int = 20
    ) -> PaginaResumos:
        raise ConnectionError("banco fora")


def test_falha_externa() -> None:
    ferramenta = ConsultarAndamento(FonteQuebrada(), ANA, ["SEPLAG-2026-000001"])
    assert ferramenta.como_json("SEPLAG-2026-000001")["erro"] == "FALHA_EXTERNA"
    assert ferramenta.como_json()["erro"] == "FALHA_EXTERNA"
