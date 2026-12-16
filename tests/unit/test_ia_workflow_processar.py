"""Testes do Workflow ProcessarSolicitacao (#57): trava, checkpoint cifrado, rodadas, retomada,
tentativas, limites, auditoria no formato do banco e transições sempre pelo domínio.
Sem LLM real e sem banco (``CheckpointMemoria``; o Postgres está em tests/integration)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest

from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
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
from seplag_ia.ia.workflow import (
    AnexoParaProcessar,
    CheckpointMemoria,
    DadosSolicitacao,
    ExecucaoAgente,
    ProcessarSolicitacao,
    codigo_erro_execucao,
)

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
        self.execucoes: list[ExecucaoAgente] = []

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
        self.dados = replace(self.dados, situacao=para)

    def registrar_execucao(self, execucao: ExecucaoAgente) -> None:
        # uma linha por id, como o ON CONFLICT do Postgres: aberta no início, fechada no fim
        self.execucoes = [e for e in self.execucoes if e.id != execucao.id] + [execucao]

    def voltar_para_processamento(self, **mudancas: Any) -> None:
        """O que a API faz antes de disparar de novo (complementação, reprocessamento, nova tentativa)."""
        self.dados = replace(self.dados, situacao=S.EM_PROCESSAMENTO, **mudancas)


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


def checkpoint() -> CheckpointMemoria:
    return CheckpointMemoria(CifradorDeTeste())


def wf(porta: PortaFalsa, **kw: Any) -> ProcessarSolicitacao:
    base: dict[str, Any] = {
        "extrator": Extrator(visao=kw.pop("visao", VisaoContada()), transcritor=Transcritor()),
        "checkpoint": kw.pop("checkpoint", None) or checkpoint(),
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
    assert auditoria.status == "concluida" and auditoria.alvo == "processar_solicitacao"
    assert auditoria.alvo_id == porta.dados.solicitacao_id and auditoria.passos == 3
    assert auditoria.erro is None and auditoria.iniciado_em <= auditoria.concluido_em
    assert [e["etapa"] for e in r.etapas] == ["extrair", "gerar_dicionario", "encaminhar"]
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
    ck = checkpoint()
    visao = VisaoContada()
    porta = montar()
    tempos = iter([0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 999.0] + [999.0] * 50)
    primeira = wf(porta, visao=visao, checkpoint=ck, relogio=lambda: next(tempos), prazo_total_s=100)
    r1 = primeira.executar(porta.dados.solicitacao_id, motivo="criacao")
    assert r1.status == "interrompida" and r1.situacao_final is S.EM_PROCESSAMENTO and r1.rodada == 1
    assert porta.transicoes == [(S.RECEBIDA, S.EM_PROCESSAMENTO)]
    chamadas_antes = visao.chamadas

    r2 = wf(porta, visao=visao, checkpoint=ck).executar(porta.dados.solicitacao_id)  # job: retomada
    assert r2.status == "concluida" and r2.rodada == 1
    assert visao.chamadas == chamadas_antes  # anexo já extraído não volta ao OCR
    assert [e["status"] for e in r2.etapas] == ["reaproveitada", "concluida", "concluida"]
    assert porta.transicoes[-1] == (S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO)
    assert porta.execucoes[-1].passos == 2  # a etapa reaproveitada não conta

    r3 = wf(porta, visao=visao, checkpoint=ck).executar(porta.dados.solicitacao_id)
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
    assert porta.execucoes[0].erro == "encaminhar.permission_error"  # formato do CHECK do banco


@pytest.mark.parametrize("situacao", [S.AGUARDANDO_REVISAO, S.APROVADA, S.CANCELADA])
def test_fora_do_processamento_e_ignorada(situacao: S) -> None:
    porta = montar(situacao=situacao)
    r = wf(porta).executar(porta.dados.solicitacao_id)
    assert r.status == "ignorada" and porta.transicoes == [] and porta.execucoes == []


def test_falha_da_auditoria_nao_derruba() -> None:
    porta = montar(anexos=())

    def quebrar(execucao: ExecucaoAgente) -> None:
        raise RuntimeError("banco fora")

    porta.registrar_execucao = quebrar  # type: ignore[method-assign]
    assert wf(porta).executar(porta.dados.solicitacao_id).status == "concluida"


# ------------------------------------------------------------------ reprocessamento (revisão do PR #161)


def falhar_busca(servico: CodigoServico, consulta: str) -> list[Citacao]:
    raise ErroLLM("RateLimitError")


@pytest.mark.parametrize("motivo", ["retentativa", "retomada"])
def test_nova_tentativa_depois_de_erro_refaz_e_encaminha(motivo: str) -> None:
    """erro_processamento → em_processamento: o erro antigo não deixa o Workflow parado."""
    ck, visao = checkpoint(), VisaoContada()
    porta = montar()
    r1 = wf(porta, checkpoint=ck, visao=visao, buscar_fontes=falhar_busca).executar(
        porta.dados.solicitacao_id
    )
    assert r1.status == "erro" and porta.dados.situacao is S.ERRO_PROCESSAMENTO
    ocr_antes = visao.chamadas

    porta.voltar_para_processamento()  # API (equipe) ou job (sistema): erro_processamento → em_processamento
    r2 = wf(porta, checkpoint=ck, visao=visao).executar(porta.dados.solicitacao_id, motivo=motivo)  # type: ignore[arg-type]
    assert r2.status == "concluida" and r2.situacao_final is S.AGUARDANDO_REVISAO
    assert "pulada" not in [e["status"] for e in r2.etapas]
    assert porta.transicoes[-1] == (S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO)
    assert len(porta.dicionarios) == 1
    assert visao.chamadas == ocr_antes  # a extração (mesmo sha256) é reaproveitada: sem novo OCR
    assert r2.rodada == (2 if motivo == "retentativa" else 1)


class TranscritorContado(Transcritor):
    def __init__(self) -> None:
        self.chamadas = 0

    def transcrever(self, audio: bytes, nome_arquivo: str) -> tuple[str, float | None, str]:
        self.chamadas += 1
        return super().transcrever(audio, nome_arquivo)


@pytest.mark.parametrize("motivo", ["complementacao", "retomada"])
def test_complementacao_refaz_o_dicionario_com_os_dados_novos(motivo: str) -> None:
    """aguardando_complementacao → em_processamento: dicionário refeito com o dado novo e encaminhado."""
    ck, stt = checkpoint(), TranscritorContado()
    porta = montar(anexos=(AUDIO,))  # o áudio não traz a matrícula
    extrator = Extrator(visao=VisaoContada(), transcritor=stt)
    assert (
        wf(porta, checkpoint=ck, extrator=extrator).executar(porta.dados.solicitacao_id).status == "concluida"
    )
    assert "matricula" not in porta.dicionarios[0].dados_extraidos

    porta.conteudos[TEXTO] = b"Matricula 654321"
    porta.voltar_para_processamento(  # o solicitante complementou com o documento que faltava
        anexos=(*porta.dados.anexos, AnexoParaProcessar(TEXTO, "text/plain", "complemento.txt"))
    )
    r2 = wf(porta, checkpoint=ck, extrator=extrator).executar(porta.dados.solicitacao_id, motivo=motivo)  # type: ignore[arg-type]
    assert r2.status == "concluida" and r2.rodada == 2
    assert [e["status"] for e in r2.etapas] == ["concluida", "concluida", "concluida"]
    assert len(porta.dicionarios) == 2
    novo = porta.dicionarios[1].dados_extraidos["matricula"]
    assert novo.valor == "654321" and novo.origem is not None and novo.origem.arquivo_id == str(TEXTO)
    assert stt.chamadas == 1  # o áudio já transcrito não volta ao STT
    assert porta.transicoes[-1] == (S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO)


def test_complementacao_so_com_texto_refaz_o_dicionario() -> None:
    """#188: a resposta do solicitante (sem anexo novo) entra no dicionário da nova rodada."""
    ck = checkpoint()
    porta = montar(anexos=(AUDIO,))  # o áudio não traz a matrícula
    wf(porta, checkpoint=ck).executar(porta.dados.solicitacao_id)
    assert "matricula" not in porta.dicionarios[0].dados_extraidos

    porta.voltar_para_processamento(complementacoes=("Minha matrícula é 654321.",))
    r = wf(porta, checkpoint=ck).executar(porta.dados.solicitacao_id, motivo="complementacao")
    assert r.status == "concluida" and r.rodada == 2
    etapas = {e["etapa"]: e["status"] for e in r.etapas}
    assert etapas["extrair"] == "reaproveitada" and etapas["gerar_dicionario"] == "concluida"
    novo = porta.dicionarios[1].dados_extraidos["matricula"]
    assert novo.valor == "654321" and novo.origem is not None and novo.origem.arquivo_id is None
    assert porta.transicoes[-1] == (S.EM_PROCESSAMENTO, S.AGUARDANDO_REVISAO)


def test_reprocessamento_sem_dados_novos_ainda_gera_nova_versao() -> None:
    """em_correcao → em_processamento: rodada nova, nada reaproveitado além da extração."""
    ck = checkpoint()
    porta = montar()
    wf(porta, checkpoint=ck).executar(porta.dados.solicitacao_id)
    porta.voltar_para_processamento()
    r = wf(porta, checkpoint=ck).executar(porta.dados.solicitacao_id, motivo="reprocessamento")
    assert r.status == "concluida" and r.rodada == 2
    assert [e["status"] for e in r.etapas] == ["reaproveitada", "concluida", "concluida"]
    assert len(porta.dicionarios) == 2


# ------------------------------------------------------------------ trava (processando_ate, #148)


def test_outra_execucao_com_a_trava_nao_faz_nada() -> None:
    agora = [datetime(2026, 12, 14, 12, tzinfo=UTC)]
    ck = CheckpointMemoria(CifradorDeTeste(), agora=lambda: agora[0])
    porta = montar()
    assert ck.pegar_trava(porta.dados.solicitacao_id, uuid4(), 300)  # a API já está processando

    r = wf(porta, checkpoint=ck).executar(porta.dados.solicitacao_id)
    assert r.status == "em_andamento_por_outro" and r.situacao_final is S.RECEBIDA
    assert porta.transicoes == [] and porta.execucoes == [] and porta.dicionarios == []

    agora[0] += timedelta(seconds=301)  # a outra execução morreu: a trava venceu
    assert wf(porta, checkpoint=ck).executar(porta.dados.solicitacao_id).status == "concluida"
    assert ck.travas == {}  # liberada no fim


def test_trava_e_liberada_mesmo_com_excecao() -> None:
    ck = checkpoint()
    porta = montar()

    def sumiu(solicitacao_id: UUID) -> DadosSolicitacao:
        raise LookupError("não existe")

    porta.carregar = sumiu  # type: ignore[method-assign]
    with pytest.raises(LookupError):
        wf(porta, checkpoint=ck).executar(porta.dados.solicitacao_id)
    assert ck.travas == {}


def test_trava_dura_o_prazo_mais_a_margem() -> None:
    agora = datetime(2026, 12, 14, 12, tzinfo=UTC)
    ck = CheckpointMemoria(CifradorDeTeste(), agora=lambda: agora)
    porta = montar()
    vistas: list[datetime] = []

    def espiar(servico: CodigoServico, consulta: str) -> list[Citacao]:
        vistas.append(ck.travas[porta.dados.solicitacao_id][0])
        return [fonte()]

    wf(porta, checkpoint=ck, buscar_fontes=espiar, prazo_total_s=100).executar(porta.dados.solicitacao_id)
    assert vistas == [agora + timedelta(seconds=160)]


# ------------------------------------------------------------------ LGPD do checkpoint


def test_checkpoint_guarda_saida_cifrada_e_apaga_no_fim_da_rodada() -> None:
    ck = checkpoint()
    porta = montar()
    wf(porta, checkpoint=ck).executar(porta.dados.solicitacao_id)
    por_etapa = {k[2]: v for k, v in ck.linhas.items()}
    assert set(por_etapa) == {"extrair", "gerar_dicionario", "encaminhar"}
    bruto = b"".join(v["saida_cifrado"] or b"" for v in ck.linhas.values())
    assert b"Matr" not in bruto and b"123456" not in bruto  # nada em claro
    # fim da rodada: só a extração fica (para não refazer OCR), cifrada
    extracoes = [v for k, v in ck.linhas.items() if k[2] == "extrair"]
    assert extracoes and all(v["saida_cifrado"] for v in extracoes)
    assert por_etapa["gerar_dicionario"]["saida_cifrado"] is None
    assert por_etapa["encaminhar"]["saida_cifrado"] is None


def test_workflow_nao_tem_mais_db_do_agno() -> None:
    """O session_state do Agno não é persistido: o checkpoint é só pela porta (cifrado)."""
    with pytest.raises(TypeError):
        ProcessarSolicitacao(montar(), Extrator(), checkpoint=checkpoint(), db=object())  # type: ignore[call-arg]


def test_etapa_com_erro_fica_registrada_sem_saida() -> None:
    ck = checkpoint()
    porta = montar(anexos=())
    wf(porta, checkpoint=ck, buscar_fontes=falhar_busca).executar(porta.dados.solicitacao_id)
    linha = next(v for k, v in ck.linhas.items() if k[2] == "gerar_dicionario")
    assert (linha["status"], linha["erro_codigo"], linha["saida_cifrado"]) == ("erro", "FALHA_EXTERNA", None)


@pytest.mark.parametrize(
    ("etapa", "item", "status", "saida", "erro"),
    [
        ("Extrair", "-", "concluida", {}, None),
        ("extrair", "laudo do joao.pdf", "concluida", {}, None),
        ("extrair", "-", "erro", None, None),
        ("extrair", "-", "concluida", {}, "FALHA_EXTERNA"),
        ("extrair", "-", "erro", {"x": 1}, "FALHA_EXTERNA"),
        ("extrair", "-", "erro", None, "falhou para o CPF 000"),
    ],
)
def test_checkpoint_memoria_recusa_o_que_o_banco_recusa(
    etapa: str, item: str, status: Any, saida: Any, erro: str | None
) -> None:
    with pytest.raises(ValueError):
        checkpoint().gravar(uuid4(), 1, etapa, item, "a" * 64, status, saida, erro, uuid4())


# ------------------------------------------------------------------ auditoria no formato do banco

MIGRACAO_AUDITORIA = (
    Path(__file__).resolve().parents[2] / "db" / "migrations" / "V202612121804__dados_auditoria.sql"
)


def _tabela_execucao() -> str:
    texto = MIGRACAO_AUDITORIA.read_text(encoding="utf-8")
    return texto.split("CREATE TABLE audit.execucao_agente (")[1].split(");")[0]


def test_execucao_agente_tem_as_colunas_da_tabela() -> None:
    tabela = _tabela_execucao()
    colunas = set(re.findall(r"^\s{4}([a-z_]+)\s", tabela, re.M)) - {"correlation_id"}
    assert colunas == set(ExecucaoAgente.__dataclass_fields__)
    alvos = set(re.findall(r"'(\w+)'", tabela.split("ck_execucao_alvo")[1].split(")")[0]))
    assert "processar_solicitacao" in alvos


def base_execucao(**trocas: Any) -> ExecucaoAgente:
    agora = datetime(2026, 12, 14, tzinfo=UTC)
    campos: dict[str, Any] = {
        "id": uuid4(), "alvo": "processar_solicitacao", "alvo_id": uuid4(), "status": "concluida",
        "passos": 3, "custo_usd": None, "erro": None, "iniciado_em": agora, "concluido_em": agora,
    }  # fmt: skip
    return ExecucaoAgente(**{**campos, **trocas})


@pytest.mark.parametrize(
    "trocas",
    [{"alvo": "solicitacao"}, {"status": "ignorada"}, {"passos": -1}, {"erro": "extrair.RuntimeError"}],
)
def test_execucao_agente_recusa_o_que_o_banco_recusa(trocas: dict[str, Any]) -> None:
    with pytest.raises(ValueError):
        base_execucao(**trocas)


@pytest.mark.parametrize(
    ("texto", "codigo"),
    [
        ("encaminhar.PermissionError", "encaminhar.permission_error"),
        ("gerar_dicionario.falha_externa", "gerar_dicionario.falha_externa"),
        ("x" * 80, "x" * 60),
        ("extrair.Erro com espaço", "extrair.erro_com_espa_o"),
    ],
)
def test_codigo_de_erro_no_formato_do_banco(texto: str, codigo: str) -> None:
    assert codigo_erro_execucao(texto) == codigo
    assert re.fullmatch(r"[a-z0-9_.]{1,60}", codigo)


# --------------------------------------------------------------- #268: consulta das fontes


class TranscritorQualificacao(Transcritor):
    def transcrever(self, audio: bytes, nome_arquivo: str) -> tuple[str, float | None, str]:
        return (
            "Sou servidor, matrícula 123456, e quero pedir licença para qualificação profissional "
            "a partir de março de 2027",
            1.0,
            "gpt-4o-mini-transcribe",
        )


def fonte_sobre(titulo: str, trecho: str) -> Citacao:
    return Citacao(
        indice=1,
        documento_id=titulo,
        chunk_id=f"{titulo}#1",
        titulo=titulo,
        url="https://www.seplag.mt.gov.br/licencas",
        trecho=trecho,
        data_acesso=date(2026, 12, 10),
    )


def test_fontes_da_minuta_vem_do_anexo_quando_a_descricao_e_generica() -> None:
    """#268: "segue anexo" + áudio sobre qualificação profissional → fontes de qualificação."""
    porta = montar(anexos=(AUDIO,))
    porta.dados = replace(porta.dados, descricao="Pedido gravado em áudio, segue anexo para análise.")
    consultas: list[str] = []

    def acervo(servico: CodigoServico, consulta: str) -> list[Citacao]:
        consultas.append(consulta)
        if "qualificação profissional" in consulta.lower():
            return [fonte_sobre("Licença para qualificação profissional", "A licença para qualificação...")]
        return [fonte_sobre("Perícia médica", "Tratamento da própria saúde...")]

    extrator = Extrator(visao=VisaoContada(), transcritor=TranscritorQualificacao())
    r = wf(porta, extrator=extrator, buscar_fontes=acervo).executar(porta.dados.solicitacao_id)

    assert r.status == "concluida"
    assert [f.titulo for f in porta.dicionarios[0].fontes] == ["Licença para qualificação profissional"]
    assert "123456" not in consultas[0]  # a consulta sai mascarada


def test_montar_consulta_junta_campos_e_anexos_mascarados_e_limitados() -> None:
    from seplag_ia.ia.extracao import ParteExtraida, TextoExtraido
    from seplag_ia.ia.extracao.modelos import TipoArquivo
    from seplag_ia.ia.workflow.fontes import TAMANHO_MAXIMO_CONSULTA, montar_consulta

    anexo = TextoExtraido(
        anexo_id=uuid4(),
        sha256="0" * 64,
        tipo=TipoArquivo("text/plain"),
        extrator="texto@1",
        partes=(ParteExtraida(texto="Matrícula 123456. Quero licença para capacitação. " + "x " * 2000),),
        total_caracteres=4000,
    )
    consulta = montar_consulta("Segue anexo.", [anexo])
    assert consulta.startswith("Segue anexo.")
    assert "tipo de licença pedida: qualificação profissional" in consulta
    assert "123456" not in consulta
    assert len(consulta) <= TAMANHO_MAXIMO_CONSULTA + len(" (qualificação profissional)")
    # só a descrição: igual ao comportamento antigo (com a expansão de sinônimos)
    assert montar_consulta("Como pedir férias?") == "Como pedir férias?"
