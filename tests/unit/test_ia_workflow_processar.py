"""Testes do Workflow ProcessarSolicitacao (#57): checkpoints, retomada, tentativas, limites,
auditoria e transições sempre pelo domínio. Sem LLM real e sem banco (``InMemoryDb`` do Agno)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any
from uuid import UUID, uuid4

import pytest
from agno.db.in_memory import InMemoryDb

from seplag_ia.dominio.contratos import (
    Citacao,
    CodigoPendencia,
    CodigoServico,
    DicionarioResposta,
    ResultadoProposto,
    SituacaoSolicitacao,
)
from seplag_ia.ia.extracao import CodigoErroExtracao, ErroExtracao, Extrator
from seplag_ia.ia.llm.tipos import ErroLLM
from seplag_ia.ia.workflow import AnexoParaProcessar, DadosSolicitacao, ProcessarSolicitacao

S = SituacaoSolicitacao


class PortaFalsa:
    def __init__(
        self, dados: DadosSolicitacao, conteudos: Mapping[UUID, bytes], recusar: set[S] | None = None
    ) -> None:
        self.dados = dados
        self.conteudos = dict(conteudos)
        self.recusar = recusar or set()
        self.transicoes: list[tuple[S, S]] = []
        self.extracoes: dict[UUID, str] = {}
        self.dicionarios: list[DicionarioResposta] = []
        self.execucoes: list[Mapping[str, Any]] = []

    def carregar(self, solicitacao_id: UUID) -> DadosSolicitacao:
        assert solicitacao_id == self.dados.solicitacao_id
        return self.dados

    def conteudo_anexo(self, solicitacao_id: UUID, anexo_id: UUID) -> bytes | None:
        return self.conteudos.get(anexo_id)

    def marcar_extracao(self, anexo_id: UUID, situacao: str) -> None:
        self.extracoes[anexo_id] = situacao

    def salvar_dicionario(self, solicitacao_id: UUID, dicionario: DicionarioResposta) -> None:
        self.dicionarios.append(dicionario)

    def transicionar(self, solicitacao_id: UUID, de: S, para: S, motivo: str) -> None:
        assert self.dados.situacao is de, "o Workflow precisa informar a situação atual"
        if para in self.recusar:
            raise PermissionError("domínio recusou")
        self.transicoes.append((de, para))
        self.dados = DadosSolicitacao(**{**self.dados.__dict__, "situacao": para})

    def registrar_execucao(self, execucao: Mapping[str, Any]) -> None:
        self.execucoes.append(execucao)


class VisaoContada:
    def __init__(self) -> None:
        self.chamadas = 0

    def ler_imagem(self, imagem: bytes, mime: str) -> str:
        self.chamadas += 1
        return "Matrícula 123456, licença-prêmio"


class VisaoInstavel(VisaoContada):
    def __init__(self, falhas: int) -> None:
        super().__init__()
        self.falhas = falhas

    def ler_imagem(self, imagem: bytes, mime: str) -> str:
        self.chamadas += 1
        if self.chamadas <= self.falhas:
            raise ErroExtracao(CodigoErroExtracao.FALHA_EXTERNA, "OCR: Timeout")
        return "Matrícula 123456, licença-prêmio"


class Transcritor:
    def transcrever(self, audio: bytes, nome_arquivo: str) -> tuple[str, float | None, str]:
        return "quero minha licença-prêmio", 1.0, "gpt-4o-mini-transcribe"


def fonte() -> Citacao:
    return Citacao(
        indice=1,
        documento_id="doc-1",
        chunk_id="doc-1#1",
        titulo="Manual de licenças",
        url="https://www.seplag.mt.gov.br/licencas",
        trecho="A licença-prêmio é pedida pelo sistema.",
        data_acesso=date(2026, 12, 10),
    )


IMAGEM, TEXTO, AUDIO = uuid4(), uuid4(), uuid4()


def montar(
    situacao: S = S.RECEBIDA, anexos: tuple[UUID, ...] = (IMAGEM, TEXTO), recusar: set[S] | None = None
) -> PortaFalsa:
    tipos = {IMAGEM: "image/png", TEXTO: "text/plain", AUDIO: "audio/wav"}
    dados = DadosSolicitacao(
        solicitacao_id=uuid4(),
        protocolo="SEPLAG-2026-000777",
        servico=CodigoServico.SEP07,
        descricao="Peço licença-prêmio conforme anexos.",
        situacao=situacao,
        anexos=tuple(AnexoParaProcessar(a, tipos[a], f"arq-{i}") for i, a in enumerate(anexos)),
    )
    conteudos = {IMAGEM: b"\x89PNG-imagem", TEXTO: b"Matricula 123456", AUDIO: b"RIFF-audio"}
    return PortaFalsa(dados, {a: conteudos[a] for a in anexos}, recusar)


def wf(porta: PortaFalsa, **kw: Any) -> ProcessarSolicitacao:
    base: dict[str, Any] = {
        "extrator": Extrator(visao=kw.pop("visao", VisaoContada()), transcritor=Transcritor()),
        "buscar_fontes": lambda servico, consulta: [fonte()],
        "dormir": kw.pop("dormir", lambda s: None),
    }
    base.update(kw)
    return ProcessarSolicitacao(porta, **base)


def test_caminho_feliz_chama_o_dominio_e_audita() -> None:
    porta = montar()
    r = wf(porta).executar(porta.dados.solicitacao_id)
    assert r.status == "concluida" and r.situacao_final is S.AGUARDANDO_REVISAO
    assert porta.transicoes == [(S.RECEBIDA, S.EM_PROCESSAMENTO), (S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO)]
    assert porta.extracoes == {IMAGEM: "concluida", TEXTO: "concluida"}
    d = porta.dicionarios[0]
    assert d.resultado_proposto is ResultadoProposto.ORIENTACAO_FORNECIDA and d.pendencias == []
    assert d.dados_extraidos["matricula"].origem.arquivo_id in {str(IMAGEM), str(TEXTO)}
    auditoria = porta.execucoes[0]
    assert auditoria["status"] == "concluida" and auditoria["alvo"] == "solicitacao"
    assert [p["etapa"] for p in auditoria["passos"]] == ["extrair", "gerar_dicionario", "encaminhar"]
    assert "Matrícula" not in str(auditoria)  # auditoria sem conteúdo


def test_audio_e_transcrito() -> None:
    porta = montar(anexos=(AUDIO,))
    r = wf(porta).executar(porta.dados.solicitacao_id)
    assert r.status == "concluida" and porta.extracoes == {AUDIO: "concluida"}


def test_anexo_ilegivel_ou_de_outra_solicitacao_nao_derruba() -> None:
    porta = montar()
    porta.conteudos.pop(TEXTO)  # o SQL não devolveu: não pertence à solicitação
    porta.conteudos[IMAGEM] = b""
    r = wf(porta).executar(porta.dados.solicitacao_id)
    assert r.status == "concluida"
    assert porta.extracoes == {IMAGEM: "erro", TEXTO: "erro"}
    codigos = [p.codigo for p in porta.dicionarios[0].pendencias]
    assert codigos.count(CodigoPendencia.DOC_ILEGIVEL) == 2


def test_falha_transitoria_tem_nova_tentativa_com_backoff() -> None:
    esperas: list[float] = []
    visao = VisaoInstavel(falhas=2)
    porta = montar(anexos=(IMAGEM,))
    r = wf(porta, visao=visao, dormir=esperas.append).executar(porta.dados.solicitacao_id)
    assert r.status == "concluida" and visao.chamadas == 3
    assert esperas == [0.5, 1.0]


def test_falha_transitoria_esgotada_no_anexo_vira_pendencia() -> None:
    porta = montar(anexos=(IMAGEM,))
    r = wf(porta, visao=VisaoInstavel(falhas=9)).executar(porta.dados.solicitacao_id)
    assert r.status == "concluida" and porta.extracoes == {IMAGEM: "erro"}


def test_falha_na_busca_esgotada_leva_a_erro_processamento() -> None:
    def busca(servico: CodigoServico, consulta: str) -> list[Citacao]:
        raise ErroLLM("RateLimitError")

    porta = montar(anexos=())
    r = wf(porta, buscar_fontes=busca).executar(porta.dados.solicitacao_id)
    assert r.status == "erro" and r.erro == "gerar_dicionario.falha_externa"
    assert porta.transicoes[-1] == (S.EM_PROCESSAMENTO, S.ERRO_PROCESSAMENTO)
    assert porta.dicionarios == []
    assert [p["status"] for p in r.etapas] == ["concluida", "erro", "pulada"]


def test_retomada_pelo_checkpoint_nao_refaz_etapas() -> None:
    db = InMemoryDb()
    visao = VisaoContada()
    porta = montar()
    tempos = iter([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 999.0] + [999.0] * 50)
    primeira = wf(porta, visao=visao, db=db, relogio=lambda: next(tempos), prazo_total_s=100)
    r1 = primeira.executar(porta.dados.solicitacao_id)
    assert r1.status == "interrompida" and r1.situacao_final is S.EM_PROCESSAMENTO
    assert porta.transicoes == [(S.RECEBIDA, S.EM_PROCESSAMENTO)]
    chamadas_antes = visao.chamadas

    r2 = wf(porta, visao=visao, db=db).executar(porta.dados.solicitacao_id)
    assert r2.status == "concluida"
    assert visao.chamadas == chamadas_antes  # anexo já extraído não volta ao OCR
    assert porta.transicoes[-1] == (S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO)

    r3 = wf(porta, visao=visao, db=db).executar(porta.dados.solicitacao_id)
    assert r3.status == "ignorada"  # já está em revisão: nada a fazer


def test_limite_de_chamadas() -> None:
    porta = montar()
    r = wf(porta, max_chamadas=1).executar(porta.dados.solicitacao_id)
    assert r.status == "interrompida" and r.erro == "limite"


def test_dominio_recusa_transicao_vira_erro() -> None:
    porta = montar(recusar={S.AGUARDANDO_REVISAO})
    r = wf(porta).executar(porta.dados.solicitacao_id)
    assert r.status == "erro" and r.erro == "encaminhar.PermissionError"
    assert porta.transicoes[-1] == (S.EM_PROCESSAMENTO, S.ERRO_PROCESSAMENTO)


@pytest.mark.parametrize("situacao", [S.AGUARDANDO_REVISAO, S.APROVADA, S.CANCELADA])
def test_fora_do_processamento_e_ignorada(situacao: S) -> None:
    porta = montar(situacao=situacao)
    r = wf(porta).executar(porta.dados.solicitacao_id)
    assert r.status == "ignorada" and porta.transicoes == [] and porta.execucoes == []


def test_falha_da_auditoria_nao_derruba() -> None:
    porta = montar(anexos=())

    def quebrar(execucao: Mapping[str, Any]) -> None:
        raise RuntimeError("banco fora")

    porta.registrar_execucao = quebrar  # type: ignore[method-assign]
    assert wf(porta).executar(porta.dados.solicitacao_id).status == "concluida"
