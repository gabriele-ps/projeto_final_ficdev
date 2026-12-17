"""Gerador de dados fictícios (#43), sem banco."""

from __future__ import annotations

import hashlib
import importlib.util
import itertools
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import date, datetime, timedelta
from pathlib import Path
from random import Random
from statistics import median

import pytest
import yaml
from jsonschema import Draft202012Validator, FormatChecker
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

from seplag_ia.dados.ficticios import parametros as parametros_simulacao
from seplag_ia.dados.ficticios.calendario import FUSO, inicio_do_dia, somar_dias_uteis, somar_tempo_util
from seplag_ia.dados.ficticios.carga import CargaRecusada, validar_destino
from seplag_ia.dados.ficticios.cpf import completar_cpf, eh_cpf_ficticio, gerar_cpfs_ficticios
from seplag_ia.dados.ficticios.exportacao import ENTIDADES, exportar
from seplag_ia.dados.ficticios.gerador import gerar
from seplag_ia.dados.ficticios.modelo import Conjunto, Transicao
from seplag_ia.dados.ficticios.parametros import PESO_SOLICITACAO, TRANSICOES_PERMITIDAS, Parametros
from seplag_ia.dados.ficticios.servicos import carregar_servicos_formais
from seplag_ia.dados.ficticios.textos import PEDIDOS
from seplag_ia.dominio.estados import TRANSICOES_SOLICITACAO

RAIZ = Path(__file__).resolve().parents[2]
CONTRATO = RAIZ / "contracts" / "openapi.yaml"
CATALOGO = RAIZ / "config" / "dominio" / "servicos.json"
REFERENCIA = date(2026, 12, 12)
SERVICOS_FORMAIS = {"SEP01", "SEP06", "SEP07", "SEP09"}

# Escrita aqui a partir de docs/01 §10, sem importar do gerador, para o teste não repetir um erro dele.
CAMINHOS = {
    None: {"recebida"},
    "recebida": {"em_processamento", "cancelada"},
    "em_processamento": {"aguardando_revisao", "aguardando_complementacao", "erro_processamento"},
    "erro_processamento": {"em_processamento"},
    "aguardando_complementacao": {"em_processamento", "cancelada_por_decurso", "cancelada"},
    "aguardando_revisao": {"aprovada", "reprovada", "em_correcao", "aguardando_complementacao"},
    "reprovada": {"em_correcao"},
    "em_correcao": {"em_processamento", "aguardando_revisao"},
    "aprovada": {"respondida", "aguardando_revisao"},
}


@pytest.fixture(scope="module")
def lote() -> Conjunto:
    return gerar(Parametros(data_referencia=REFERENCIA))


@pytest.fixture(scope="module")
def andamento(lote: Conjunto) -> dict[object, list[Transicao]]:
    por_solicitacao = defaultdict(list)
    for transicao in lote.historico:
        por_solicitacao[transicao.solicitacao_id].append(transicao)
    return por_solicitacao


def _cpf_valido(cpf: str) -> bool:
    """Algoritmo oficial, escrito de outra forma que a do gerador."""
    n = [int(d) for d in cpf]
    for tamanho in (9, 10):
        resto = sum(n[i] * (tamanho + 1 - i) for i in range(tamanho)) % 11
        if n[tamanho] != (0 if resto < 2 else 11 - resto):
            return False
    return len(n) == 11 and len(set(n)) > 1


# --- CPF e dados pessoais ---


def test_cpf_conhecido():
    assert completar_cpf("111444777") == "11144477735"


@pytest.mark.parametrize("base", ["", "12345678", "1234567890", "12345678a", "٣٣٣٣٣٣٣٣٣"])
def test_base_de_cpf_invalida(base):
    with pytest.raises(ValueError, match="9 dígitos"):
        completar_cpf(base)


def test_cpfs_validos_distintos_e_com_a_marca():
    cpfs = gerar_cpfs_ficticios(Random(1), 5_000)
    assert len(set(cpfs)) == 5_000
    assert all(_cpf_valido(cpf) and cpf.startswith("999") for cpf in cpfs)


@pytest.mark.parametrize(
    ("cpf", "esperado"),
    [
        (completar_cpf("999123456"), True),
        ("999.123.456-" + completar_cpf("999123456")[-2:], True),
        ("99912345600", False),  # dígitos verificadores errados
        ("99999999999", False),  # CPF inválido
        (completar_cpf("111444777"), False),  # válido, mas sem a marca
        ("999123456", False),
        ("٩٩٩١٢٣٤٥٦٧٨", False),
        ("", False),
    ],
)
def test_reconhece_cpf_ficticio(cpf, esperado):
    assert eh_cpf_ficticio(cpf) is esperado


def test_todo_cpf_gerado_e_reconhecido(lote):
    cpfs = [u.cpf_ficticio for u in lote.usuarios if u.cpf_ficticio]
    assert cpfs and all(eh_cpf_ficticio(cpf) for cpf in cpfs)


def test_usuarios_marcados_e_sem_contato_real(lote):
    for usuario in lote.usuarios:
        assert usuario.ficticio is True
        assert usuario.nome_exibicao.endswith("[FICTÍCIO]")
        assert usuario.email.endswith("@ficticio.invalid")
        assert usuario.telefone is None or usuario.telefone.startswith("(00) ")
        assert (usuario.cpf_ficticio is None) == (usuario.papel != "solicitante")
        assert usuario.cpf_ficticio is None or _cpf_valido(usuario.cpf_ficticio)
    assert len({u.email for u in lote.usuarios}) == len(lote.usuarios)


def test_textos_marcados_e_sem_senha(lote):
    assert all(s.descricao.startswith("[FICTÍCIO]") and len(s.descricao) >= 20 for s in lote.solicitacoes)
    assert all(m.conteudo.startswith("[FICTÍCIO] ") for m in lote.mensagens)
    pendencias = [p for pedido in lote.pedidos_complementacao for p in pedido.pendencias]
    assert pendencias and all(p["descricao"].startswith("[FICTÍCIO] ") for p in pendencias)
    assert all(c.url.startswith("https://ficticio.invalid/") for c in lote.citacoes)
    assert not any("senha" in campo for campo in asdict(lote.usuarios[0]))


def test_citacoes_apontam_para_documentos_reais_do_acervo(lote):
    """A T6 do painel junta pelo código: com código inventado, tudo virava "fora do acervo" (#309)."""
    pasta = RAIZ / "data" / "acervo" / "gemini"
    lotes = [json.loads(arquivo.read_text(encoding="utf-8")) for arquivo in pasta.glob("*.json")]
    ids = {d["id"] for lote_acervo in lotes for d in lote_acervo["documentos"]}
    assert lote.citacoes
    assert {c.documento_id for c in lote.citacoes} <= ids
    assert all(c.titulo.startswith("[FICTÍCIO]") for c in lote.citacoes)  # a citação segue marcada


# --- contrato e domínio ---


@pytest.fixture(scope="module")
def conferir():
    """Confere um registro contra um componente de ``contracts/openapi.yaml``."""
    contrato = yaml.safe_load(CONTRATO.read_text(encoding="utf-8"))
    recurso = Resource(contents=contrato, specification=DRAFT202012)
    registro = Registry().with_resource("urn:contrato", recurso)
    validadores = {}

    def _conferir(componente: str, valor: object) -> None:
        if componente not in validadores:
            schema = {"$ref": f"urn:contrato#/components/schemas/{componente}"}
            validadores[componente] = Draft202012Validator(
                schema, registry=registro, format_checker=FormatChecker()
            )
        erros = [f"{e.json_path}: {e.message}" for e in validadores[componente].iter_errors(valor)]
        assert erros == [], componente

    return _conferir


def test_registros_seguem_o_contrato_da_api(lote, conferir):
    for resposta in lote.respostas:
        conferir("DicionarioResposta", resposta.conteudo)
        assert [f["indice"] for f in resposta.conteudo["fontes"]] == [1]
    pendencias = [p for s in lote.solicitacoes for p in s.pendencias]
    pendencias += [p for pedido in lote.pedidos_complementacao for p in pedido.pendencias]
    for pendencia in pendencias:
        conferir("Pendencia", pendencia)
    codigos = {p["codigo"] for p in pendencias}
    assert codigos == {"DOC_AUSENTE", "DOC_ILEGIVEL", "CAMPO_AUSENTE"}
    for citacao in lote.citacoes:
        dados = asdict(citacao)
        conferir("Citacao", {**dados, "data_acesso": dados["data_acesso"].isoformat()})
    for feedback in lote.feedbacks:
        conferir("Feedback", {"avaliacao": feedback.avaliacao, "motivo": feedback.motivo})


@pytest.mark.parametrize(
    ("componente", "valor"),
    [
        ("Pendencia", {"codigo": "DADO_INCOMPLETO", "descricao": "x"}),
        (
            "Citacao",
            {"documento_id": "x", "titulo": "x", "url": "x", "trecho": "x", "data_acesso": "2026-01-01"},
        ),
    ],
)
def test_conferencia_do_contrato_acusa_erro(conferir, componente, valor):
    with pytest.raises(AssertionError):
        conferir(componente, valor)


def test_transicoes_iguais_as_do_dominio():
    assert {(t.de.value, t.para.value) for t in TRANSICOES_SOLICITACAO} == TRANSICOES_PERMITIDAS


def test_prazo_da_pendencia_vem_do_catalogo_sem_fonte_inventada(lote):
    servico = {s.id: s.servico_codigo for s in lote.solicitacoes}
    catalogo = {s["codigo"]: s for s in json.loads(CATALOGO.read_text(encoding="utf-8"))["servicos"]}
    assert lote.pedidos_complementacao
    for pedido in lote.pedidos_complementacao:
        item = catalogo[servico[pedido.solicitacao_id]]
        for p in pedido.pendencias:
            assert p["prazo_interno_simulacao"] is item["prazo_interno_simulacao"]
            assert p["fonte_prazo"] == item["fonte_prazo"]


def test_mudar_o_catalogo_muda_os_servicos_e_os_prazos(tmp_path):
    dados = json.loads(CATALOGO.read_text(encoding="utf-8"))
    fonte = {
        "documento_id": "SEP04-DOC-001",
        "trecho": "Trecho fictício.",
        "url": "https://ficticio.invalid/",
    }
    for servico in dados["servicos"]:
        servico["aceita_solicitacao_formal"] = servico["codigo"] == "SEP04"
        servico |= {"prazo_complementacao_dias": 3, "sla_revisao_dias_uteis": 2}
        servico |= {"prazo_interno_simulacao": False, "fonte_prazo": fonte}
    catalogo = tmp_path / "servicos.json"
    catalogo.write_text(json.dumps(dados), encoding="utf-8")
    parametros = Parametros(data_referencia=REFERENCIA, conversas=0)
    lote = gerar(parametros, carregar_servicos_formais(catalogo))

    assert lote.lote_id != gerar(parametros).lote_id
    assert {s.servico_codigo for s in lote.solicitacoes} == {"SEP04"}
    assert lote.pedidos_complementacao
    for pedido in lote.pedidos_complementacao:
        limite = (pedido.registrado_em.date() + timedelta(days=3)).isoformat()
        assert [(p["prazo"], p["fonte_prazo"]) for p in pedido.pendencias] == [(limite, fonte)]
    # Mudar só a fonte também é outro lote: senão, a carga acharia que ele já está no banco.
    catalogo.write_text(json.dumps(dados).replace("SEP04-DOC-001", "SEP04-DOC-002"), encoding="utf-8")
    assert gerar(parametros, carregar_servicos_formais(catalogo)).lote_id != lote.lote_id
    inicial = [s for s in lote.solicitacoes if s.situacao == "respondida"]
    sem_pedido = {s.id for s in inicial} - {p.solicitacao_id for p in lote.pedidos_complementacao}
    assert sem_pedido
    assert all(s.prazo_sla == somar_dias_uteis(s.criado_em.date(), 2) for s in inicial if s.id in sem_pedido)


# --- reprodutibilidade ---


def test_mesmos_parametros_mesmo_lote(lote):
    assert gerar(Parametros(data_referencia=REFERENCIA)) == lote


@pytest.mark.parametrize("mudanca", [{"seed": 44}, {"data_referencia": date(2026, 12, 13)}, {"dias": 89}])
def test_parametro_diferente_gera_outros_ids(lote, mudanca):
    outro = gerar(Parametros(**{"data_referencia": REFERENCIA, **mudanca}))
    assert outro.lote_id != lote.lote_id
    assert not {u.id for u in outro.usuarios} & {u.id for u in lote.usuarios}


def test_gerador_nao_usa_o_random_global(lote):
    import random

    estado = random.getstate()
    gerar(Parametros(data_referencia=REFERENCIA, solicitacoes=5, conversas=5))
    assert random.getstate() == estado


# --- coerência ---


def test_quantidades_e_periodo(lote):
    assert len(lote.solicitacoes) == 450
    assert len(lote.conversas) == 900
    inicio, fim = inicio_do_dia(date(2026, 9, 13)), inicio_do_dia(REFERENCIA)
    assert all(inicio <= s.criado_em < fim for s in lote.solicitacoes)
    momentos = [t.ocorrido_em for t in lote.historico]
    momentos += [m.criado_em for m in lote.mensagens]
    momentos += [f.criado_em for f in lote.feedbacks]
    momentos += [e.concluido_em for e in lote.execucoes]
    assert max(momentos) < fim
    momentos += [c.criado_em for c in lote.conversas]
    assert min(momentos) >= inicio


@pytest.mark.parametrize("seed", [1, 2, 3, 43])
def test_historico_so_tem_transicoes_permitidas_em_ordem(seed):
    lote = gerar(Parametros(data_referencia=REFERENCIA, seed=seed))
    por_solicitacao = defaultdict(list)
    for transicao in lote.historico:
        por_solicitacao[transicao.solicitacao_id].append(transicao)
    for s in lote.solicitacoes:
        passos = por_solicitacao[s.id]
        assert passos[0].de is None
        assert passos[0].ocorrido_em == s.criado_em
        assert passos[-1].para == s.situacao
        assert passos[-1].ocorrido_em == s.atualizado_em
        for anterior, atual in zip([None, *passos], passos, strict=False):
            assert atual.para in CAMINHOS[atual.de]
            if anterior:
                assert atual.de == anterior.para
                assert atual.ocorrido_em >= anterior.ocorrido_em
        # docs/01 §10: estas duas situações nunca ficam paradas.
        assert s.situacao not in ("aprovada", "reprovada")


def test_decisao_humana_e_segregacao_de_funcoes(lote):
    papel = {u.id: u.papel for u in lote.usuarios}
    respostas = {r.id: r for r in lote.respostas}
    for revisao in lote.revisoes:
        assert papel[revisao.revisor_id] in ("revisor", "gestor")
        assert revisao.revisor_id != respostas[revisao.resposta_id].editado_por
        assert revisao.decisao == "aprovar" or revisao.justificativa
    for t in lote.historico:
        assert (t.ator_id is None) == t.automatica == (t.ator_papel == "sistema")
        assert t.ator_id is None or papel[t.ator_id] == t.ator_papel
        if t.para in ("aprovada", "reprovada"):
            assert t.ator_papel in ("revisor", "gestor")


def test_versao_da_ia_nao_apaga_o_ultimo_editor():
    lote = gerar(Parametros(data_referencia=REFERENCIA, solicitacoes=3_000, conversas=0))
    anterior = {(r.solicitacao_id, r.versao + 1): r for r in lote.respostas}
    herdadas = 0
    for resposta in lote.respostas:
        antes = anterior.get((resposta.solicitacao_id, resposta.versao))
        if antes and antes.editado_por:
            assert resposta.editado_por
            herdadas += resposta.origem == "ia" and resposta.editado_por == antes.editado_por
    assert herdadas


def test_resposta_publicada_so_apos_aprovacao(lote):
    aprovadas = {r.resposta_id: r for r in lote.revisoes if r.decisao == "aprovar"}
    publicadas = [r for r in lote.respostas if r.publicado_em]
    assert {r.id for r in publicadas} == set(aprovadas)
    assert all(r.publicado_em == aprovadas[r.id].decidido_em for r in publicadas)
    assert len(publicadas) == sum(s.situacao == "respondida" for s in lote.solicitacoes)


def test_complementacao_respeita_o_prazo(lote, andamento):
    for s in lote.solicitacoes:
        assert bool(s.prazo) == bool(s.pendencias)
        for anterior, atual in zip(andamento[s.id], andamento[s.id][1:], strict=False):
            if atual.de == "aguardando_complementacao":
                limite = inicio_do_dia(anterior.ocorrido_em.date() + timedelta(days=11))
                assert (atual.ocorrido_em >= limite) == (atual.para == "cancelada_por_decurso")


def test_referencias_e_datas_entre_entidades(lote):
    usuarios = {u.id: u for u in lote.usuarios}
    conversas = {c.id: c for c in lote.conversas}
    mensagens = {m.id: m for m in lote.mensagens}
    for c in lote.conversas:
        assert usuarios[c.usuario_id].criado_em < c.criado_em
    for s in lote.solicitacoes:
        assert usuarios[s.usuario_id].criado_em < s.criado_em
        if s.conversa_id:
            origem = conversas[s.conversa_id]
            assert (origem.usuario_id, origem.tags) == (s.usuario_id, [s.servico_codigo])
            assert origem.atualizado_em < s.criado_em
    for m in lote.mensagens:
        assert conversas[m.conversa_id].criado_em <= m.criado_em <= conversas[m.conversa_id].atualizado_em
    citadas = {c.mensagem_id for c in lote.citacoes}
    assert citadas == {m.id for m in lote.mensagens if m.teve_evidencia}
    assert all(mensagens[f.mensagem_id].papel == "assistente" for f in lote.feedbacks)
    for entidade in (
        "conversas",
        "mensagens",
        "citacoes",
        "solicitacoes",
        "pedidos_complementacao",
        "respostas",
        "revisoes",
        "execucoes",
    ):
        ids = [r.id for r in getattr(lote, entidade)]
        assert len(set(ids)) == len(ids)


def test_pedidos_de_complementacao_batem_com_o_historico(lote, andamento):
    pedidos = defaultdict(list)
    for pedido in lote.pedidos_complementacao:
        pedidos[pedido.solicitacao_id].append(pedido)
        assert (pedido.mensagem is None) == (pedido.ator_id is None)
        assert (pedido.resposta is None) == (pedido.respondido_em is None)
    for s in lote.solicitacoes:
        passos = andamento[s.id]
        esperado = [
            (passo.ocorrido_em, passo.ator_id, depois.ocorrido_em if depois else None)
            for passo, depois in itertools.zip_longest(passos, passos[1:])
            if passo.para == "aguardando_complementacao"
        ]
        # Só conta como resposta se o pedido voltou a ser processado.
        respondeu = [
            bool(depois and depois.para == "em_processamento")
            for passo, depois in itertools.zip_longest(passos, passos[1:])
            if passo.para == "aguardando_complementacao"
        ]
        obtido = [(p.registrado_em, p.ator_id) for p in pedidos[s.id]]
        assert obtido == [(quando, ator) for quando, ator, _ in esperado]
        for pedido, (_, _, saida), respondido in zip(pedidos[s.id], esperado, respondeu, strict=True):
            assert pedido.respondido_em == (saida if respondido else None)


# --- distribuições que o dashboard mostra ---


def test_demanda_cai_no_fim_de_semana_e_fora_do_horario(lote):
    uteis = sum(s.criado_em.weekday() < 5 for s in lote.solicitacoes)
    comercial = sum(8 <= s.criado_em.hour < 18 for s in lote.solicitacoes)
    assert 0.88 < uteis / 450 < 1
    assert 0.65 < comercial / 450 < 0.95


def test_solicitacoes_so_dos_servicos_formais_e_conversas_de_todos(lote):
    solicitacoes = Counter(s.servico_codigo for s in lote.solicitacoes)
    assert set(solicitacoes) == SERVICOS_FORMAIS == set(PESO_SOLICITACAO) == set(PEDIDOS)
    assert {c.tags[0] for c in lote.conversas} == {"GERAL", *(f"SEP{n:02d}" for n in range(1, 11))}
    assert solicitacoes["SEP07"] > 1.3 * solicitacoes["SEP01"]


def test_servicos_formais_iguais_aos_do_catalogo():
    servicos = json.loads(CATALOGO.read_text(encoding="utf-8"))["servicos"]
    assert {s["codigo"] for s in servicos if s["aceita_solicitacao_formal"]} == SERVICOS_FORMAIS


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5, 43])
def test_lote_padrao_cobre_situacoes_finais_e_filas(seed):
    lote = gerar(Parametros(data_referencia=REFERENCIA, seed=seed))
    esperadas = {"respondida", "cancelada", "cancelada_por_decurso"}
    esperadas |= {"aguardando_revisao", "aguardando_complementacao"}
    assert esperadas <= {s.situacao for s in lote.solicitacoes}


def test_indicadores_em_faixa_plausivel(lote, andamento):
    decisoes = Counter(r.decisao for r in lote.revisoes)
    assert 0.8 < decisoes["aprovar"] / (decisoes["aprovar"] + decisoes["reprovar"]) < 0.97
    avaliacoes = Counter(f.avaliacao for f in lote.feedbacks)
    assert 0.6 < avaliacoes["positivo"] / avaliacoes.total() < 0.95
    complementadas = sum(
        any(t.para == "aguardando_complementacao" for t in passos) for passos in andamento.values()
    )
    assert 0.1 < complementadas / 450 < 0.4
    horas = [
        (passos[-1].ocorrido_em - passos[0].ocorrido_em) / timedelta(hours=1)
        for passos in andamento.values()
        if passos[-1].para == "respondida"
    ]
    assert 24 < median(horas) < 5 * 24
    assert max(horas) > 4 * median(horas)
    respostas = {r.id: r.solicitacao_id for r in lote.respostas}
    prazos = {s.id: s.prazo_sla for s in lote.solicitacoes}
    no_prazo = [r.decidido_em.date() <= prazos[respostas[r.resposta_id]] for r in lote.revisoes]
    assert 0.6 < sum(no_prazo) / len(no_prazo) < 0.97


def test_ha_pendencias_e_vencidas_para_a_fila(lote):
    abertas = [s for s in lote.solicitacoes if s.situacao == "aguardando_revisao"]
    assert abertas
    assert any(s.prazo_sla < REFERENCIA for s in abertas)
    assert any(s.responsavel_id for s in abertas)


# --- limites ---


@pytest.mark.parametrize(
    "parametros",
    [
        {"solicitacoes": 0, "conversas": 0},
        {"dias": 1, "solicitantes": 1, "solicitacoes": 30, "conversas": 30},
        {"solicitacoes": 20, "conversas": 0},
        {"data_referencia": date(2027, 1, 20)},
    ],
)
def test_parametros_de_borda(parametros):
    lote = gerar(Parametros(**{"data_referencia": REFERENCIA, **parametros}))
    assert len(lote.conversas) == lote.parametros["conversas"]
    assert len({s.protocolo for s in lote.solicitacoes}) == len(lote.solicitacoes)
    assert all(str(s.criado_em.year) == s.protocolo[7:11] for s in lote.solicitacoes)


def test_conversa_de_origem_nao_comeca_antes_do_periodo(monkeypatch):
    # Todos os pedidos na primeira hora do período: em parte deles não cabe uma conversa antes.
    monkeypatch.setattr(parametros_simulacao, "PESO_HORA", (1, *[0] * 23))
    lote = gerar(Parametros(data_referencia=REFERENCIA, dias=1, solicitacoes=100, conversas=100))
    inicio = inicio_do_dia(date(2026, 12, 11))
    assert all(c.criado_em >= inicio for c in lote.conversas)
    assert len(lote.conversas) == 100
    com_origem = [s for s in lote.solicitacoes if s.conversa_id]
    assert com_origem
    assert all(s.criado_em > inicio + timedelta(minutes=6) for s in com_origem)


@pytest.mark.parametrize("referencia", ["2003-01-01", "2100-01-01"])
def test_script_aceita_datas_nos_limites(script, tmp_path, referencia):
    argumentos = ["--data-referencia", referencia, "--dias", "730", "--solicitacoes", "5", "--conversas", "5"]
    assert script.main([*argumentos, "--saida", str(tmp_path)]) == 0


@pytest.mark.parametrize(
    ("referencia", "motivo"),
    [
        ("0001-01-01", "o mínimo é 2003-01-01"),
        ("2002-12-31", "o mínimo é 2003-01-01"),
        ("2100-01-02", "o máximo é 2100-01-01"),
        ("9999-12-31", "o máximo é 2100-01-01"),
    ],
)
def test_script_recusa_data_fora_do_intervalo(script, tmp_path, capsys, referencia, motivo):
    assert script.main(["--data-referencia", referencia, "--saida", str(tmp_path / "x")]) == 2
    assert json.loads(capsys.readouterr().out)["motivo"] == f"data_referencia: {motivo}"
    assert not (tmp_path / "x").exists()


def test_tempo_util_pula_noite_e_fim_de_semana():
    sexta = datetime(2026, 12, 11, 17, tzinfo=FUSO)
    assert somar_tempo_util(sexta, timedelta(hours=2)) == datetime(2026, 12, 14, 9, tzinfo=FUSO)
    assert somar_dias_uteis(date(2026, 12, 11), 5) == date(2026, 12, 18)


# --- exportação e linha de comando ---


def test_exportacao_identica_e_legivel(lote, tmp_path):
    manifesto = exportar(lote, tmp_path / "a")
    assert exportar(lote, tmp_path / "b") == manifesto
    for nome, dados in manifesto["arquivos"].items():
        conteudo = (tmp_path / "a" / nome).read_bytes()
        assert conteudo == (tmp_path / "b" / nome).read_bytes()
        linhas = [json.loads(linha) for linha in conteudo.decode().splitlines()]
        assert len(linhas) == dados["registros"]
    assert len(manifesto["arquivos"]) == len(ENTIDADES)
    assert manifesto["origem_dado"] == "ficticio"


@pytest.fixture(scope="module")
def script():
    spec = importlib.util.spec_from_file_location(
        "gerar_dados_ficticios", RAIZ / "scripts" / "gerar_dados_ficticios.py"
    )
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def test_script_exporta(script, tmp_path, capsys):
    argumentos = ["--data-referencia", "2026-12-12", "--solicitacoes", "3", "--conversas", "3"]
    assert script.main([*argumentos, "--saida", str(tmp_path)]) == 0
    assert json.loads(capsys.readouterr().out)["evento"] == "exportado"
    assert len((tmp_path / "solicitacoes.jsonl").read_text(encoding="utf-8").splitlines()) == 3


def test_script_recusa_parametro_invalido(script, tmp_path, capsys):
    assert script.main(["--data-referencia", "2026-12-12", "--dias", "0", "--saida", str(tmp_path)]) == 2
    assert "dias" in capsys.readouterr().out


def test_script_recusa_producao_antes_de_gerar(script, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("AMBIENTE", "producao")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u@localhost/x")
    assert script.main(["--data-referencia", "2026-12-12", "--carregar", "--saida", str(tmp_path)]) == 2
    assert "producao" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


# --- destino da carga ---


@pytest.mark.parametrize(
    "url",
    ["postgresql+psycopg://u:s@localhost:5432/x", "postgres://u@127.0.0.1/x", "host=db dbname=x"],
)
def test_destino_local_aceito(url):
    assert validar_destino(url, {"AMBIENTE": "teste"})


@pytest.mark.parametrize(
    ("url", "ambiente"),
    [
        ("postgresql://u@localhost/x", {"AMBIENTE": "producao"}),
        ("postgresql://u@localhost/x", {"AMBIENTE": "preview"}),
        ("postgresql://u@localhost/x", {"AMBIENTE": "prod"}),
        ("postgresql://u@banco.exemplo.invalid/x", {}),
        ("postgresql://u@localhost,banco.exemplo.invalid/x", {}),
        ("postgresql://u@localhost/x?hostaddr=203.0.113.1", {}),
        ("postgresql://u@localhost/x", {"PGHOSTADDR": "203.0.113.1"}),
        ("postgresql://u@localhost/x?service=producao", {}),
        ("postgresql:///x", {}),
        ("", {}),
        ("isto não é uma url", {}),
    ],
)
def test_destino_recusado(url, ambiente):
    with pytest.raises(CargaRecusada):
        validar_destino(url, ambiente)


# --- QA: tamanhos mínimos e extremos, destino e processos (#43) ---

TAMANHOS = [
    {"dias": 1, "solicitantes": 1, "solicitacoes": 0, "conversas": 0},
    {"dias": 1, "solicitantes": 1, "solicitacoes": 1, "conversas": 1},
    {"dias": 1, "solicitantes": 1, "solicitacoes": 40, "conversas": 5},
    {"dias": 2, "solicitantes": 3, "solicitacoes": 30, "conversas": 80},
    {"dias": 400, "solicitantes": 20, "solicitacoes": 60, "conversas": 60},
]


@pytest.mark.parametrize("seed", [0, -5, 7, 2**40])
@pytest.mark.parametrize(
    "tamanho", TAMANHOS, ids=lambda t: f"{t['dias']}d-{t['solicitacoes']}s-{t['conversas']}c"
)
def test_invariantes_em_tamanhos_minimos_e_extremos(seed, tamanho):
    parametros = Parametros(seed=seed, data_referencia=date(2024, 2, 29), **tamanho)
    lote = gerar(parametros)
    fim = inicio_do_dia(parametros.data_referencia)
    inicio = fim - timedelta(days=parametros.dias)

    assert len(lote.solicitacoes) == parametros.solicitacoes
    assert len(lote.conversas) == parametros.conversas
    cpfs = [u.cpf_ficticio for u in lote.usuarios if u.cpf_ficticio]
    assert len(cpfs) == len(set(cpfs)) == parametros.solicitantes
    assert all(_cpf_valido(c) and c.startswith("999") for c in cpfs)
    assert len({u.email for u in lote.usuarios}) == len(lote.usuarios)
    assert all(u.email.endswith("@ficticio.invalid") for u in lote.usuarios)

    usuarios = {u.id for u in lote.usuarios}
    conversas = {c.id for c in lote.conversas}
    solicitacoes = {s.id: s for s in lote.solicitacoes}
    assert all(c.usuario_id in usuarios for c in lote.conversas)
    assert all(m.conversa_id in conversas for m in lote.mensagens)
    assert all(s.usuario_id in usuarios for s in lote.solicitacoes)
    assert all(s.conversa_id is None or s.conversa_id in conversas for s in lote.solicitacoes)
    assert all(s.responsavel_id is None or s.responsavel_id in usuarios for s in lote.solicitacoes)
    assert all(t.solicitacao_id in solicitacoes for t in lote.historico)
    assert len({s.protocolo for s in lote.solicitacoes}) == len(lote.solicitacoes)

    # Tudo dentro do período e com fuso.
    momentos = [t.ocorrido_em for t in lote.historico] + [m.criado_em for m in lote.mensagens]
    momentos += [c.criado_em for c in lote.conversas] + [e.concluido_em for e in lote.execucoes]
    momentos += [r.decidido_em for r in lote.revisoes] + [r.criado_em for r in lote.respostas]
    momentos += [s.criado_em for s in lote.solicitacoes]
    assert all(m.tzinfo is not None and inicio <= m < fim for m in momentos)
    assert all(a.data_acesso < parametros.data_referencia for a in lote.citacoes)

    andamento = defaultdict(list)
    for t in lote.historico:
        andamento[t.solicitacao_id].append(t)
    for s in lote.solicitacoes:
        passos = andamento[s.id]
        assert passos[0].de is None and passos[0].ocorrido_em == s.criado_em
        for anterior, atual in itertools.pairwise(passos):
            assert atual.de == anterior.para
            assert atual.ocorrido_em >= anterior.ocorrido_em
        assert all(t.para in CAMINHOS[t.de] for t in passos)
        assert passos[-1].para == s.situacao


def test_texto_gerado_sem_cpf_nem_email_plausivel(lote):
    textos = [m.conteudo for m in lote.mensagens] + [s.descricao for s in lote.solicitacoes]
    textos += [c.titulo for c in lote.conversas] + [c.trecho for c in lote.citacoes]
    texto = "\n".join(textos)
    assert not re.search(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b", texto)
    assert not re.search(r"@(?!ficticio\.invalid)[\w-]+\.\w+", texto)


def _manifesto_em_outro_processo(destino: Path, hash_seed: str, fuso: str) -> str:
    # Hash de strings e fuso do sistema variam entre processos; o lote não pode depender deles.
    ambiente = {**os.environ, "PYTHONHASHSEED": hash_seed, "TZ": fuso, "PYTHONPATH": str(RAIZ / "src")}
    comando = [sys.executable, str(RAIZ / "scripts" / "gerar_dados_ficticios.py")]
    comando += ["--data-referencia", "2026-12-12", "--solicitacoes", "40", "--conversas", "60"]
    comando += ["--solicitantes", "10", "--dias", "20", "--saida", str(destino)]
    subprocess.run(comando, env=ambiente, check=True, capture_output=True)
    resumo = hashlib.sha256()
    for arquivo in sorted(destino.iterdir()):
        resumo.update(arquivo.name.encode() + arquivo.read_bytes())
    return resumo.hexdigest()


def test_arquivos_identicos_entre_processos_com_hash_e_fuso_diferentes(tmp_path):
    a = _manifesto_em_outro_processo(tmp_path / "a", "0", "UTC")
    b = _manifesto_em_outro_processo(tmp_path / "b", "987", "Asia/Tokyo")
    assert a == b


@pytest.mark.parametrize(
    "argumentos",
    [
        ["--data-referencia", "2026-13-01"],
        ["--data-referencia", "abc"],
        [],
        ["--data-referencia", "2026-12-12", "--seed", "x"],
        ["--data-referencia", "2026-12-12", "--dias", "1.5"],
    ],
)
def test_script_recusa_argumento_malformado_com_codigo_2(script, argumentos, capsys):
    with pytest.raises(SystemExit) as saida:
        script.main(argumentos)
    assert saida.value.code == 2
    capsys.readouterr()


@pytest.mark.parametrize(
    "limite",
    ["--dias=0", "--dias=731", "--solicitantes=0", "--solicitacoes=-1", "--conversas=50001"],
)
def test_script_recusa_fora_dos_limites_sem_gravar_nada(script, tmp_path, capsys, limite):
    assert script.main(["--data-referencia", "2026-12-12", limite, "--saida", str(tmp_path / "x")]) == 2
    assert not (tmp_path / "x").exists()
    assert '"evento": "erro"' in capsys.readouterr().out


@pytest.mark.parametrize(
    "url",
    [
        "postgresql://u@banco.exemplo.invalid,localhost/x",
        "postgresql://u@localhost,banco.exemplo.invalid/x",
        "postgresql://u@localhost/x?host=banco.exemplo.invalid",
        "postgresql://u@localhost/x?hostaddr=203.0.113.1&host=localhost",
        "postgresql://u@/x?host=/var/run/postgresql",
        "postgresql://u@localhost%2Cbanco.exemplo.invalid/x",
        "postgresql://u@db.exemplo.invalid/x",
        "postgresql://u@localhost./x",
        "postgresql://u@0.0.0.0/x",
        "host=localhost host=banco.exemplo.invalid dbname=x",
        "host=banco.exemplo.invalid hostaddr=127.0.0.1 dbname=x",
        "host=localhost hostaddr=203.0.113.1 dbname=x",
    ],
)
def test_destino_remoto_ou_ambiguo_recusado_em_desenvolvimento(url):
    with pytest.raises(CargaRecusada):
        validar_destino(url, {"AMBIENTE": "desenvolvimento"})


@pytest.mark.parametrize("ambiente", ["producao", "PRODUCAO", " producao ", "preview", "dev", "teste2"])
def test_ambiente_nao_permitido_recusado_mesmo_com_banco_local(ambiente):
    with pytest.raises(CargaRecusada):
        validar_destino("postgresql://u@localhost/x", {"AMBIENTE": ambiente})


@pytest.mark.parametrize("ambiente", ["TESTE", " Desenvolvimento ", ""])
def test_ambiente_com_maiuscula_ou_espaco_vale_como_a_configuracao(ambiente):
    assert validar_destino("postgresql://u@localhost/x", {"AMBIENTE": ambiente})


def test_pghost_no_ambiente_nao_desvia_url_com_host_explicito():
    # O libpq só usa PGHOST quando a URL não traz host, e esse caso já é recusado.
    ambiente = {"AMBIENTE": "teste", "PGHOST": "banco.exemplo.invalid"}
    assert validar_destino("postgresql://u@localhost/x", ambiente)
    with pytest.raises(CargaRecusada):
        validar_destino("postgresql:///x", ambiente)


@pytest.mark.parametrize("variavel", ["PGSERVICE", "PGHOSTADDR"])
def test_variavel_que_desvia_a_conexao_recusa_a_carga(variavel):
    with pytest.raises(CargaRecusada):
        validar_destino("postgresql://u@localhost/x", {"AMBIENTE": "teste", variavel: "x"})
