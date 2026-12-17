"""Issue #28 (QA): garantias transversais de solicitações e anexos, do ponto de vista de quem ataca.

* idempotência sob corrida e entre donos; virada de ano às 23:59:59 de Cuiabá;
* posse: ids alheios dão 404 indistinguível de ids que não existem (sem oráculo de existência);
* visão pública: nenhum valor de estado interno em nenhum JSON do solicitante;
* contrato: TODA resposta do cenário é validada contra ``contracts/openapi.yaml``;
* logs: texto livre, CPF e nome de arquivo nunca aparecem;
* 401/403/503 em todas as rotas.

Sem rede nem banco; dados fictícios.
"""

import json
import re
import threading
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest
from apoio_auth import entrar_como, sem_processamento, servico_teste
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator
from test_api_solicitacoes import (
    ANX,
    CONTRATO,
    CORPO,
    CPF_FICTICIO,
    DESCRICAO,
    INTERNAS,
    PDF,
    SOL,
    Relogio,
    criar,
    enviar,
    forcar_situacao,
    problema,
)

from seplag_ia.api.main import criar_app
from seplag_ia.api.solicitacoes import MSG_INDISPONIVEL
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.erros import Conflito, DadosInvalidos, TransicaoInvalida
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.permissoes import Papel
from seplag_ia.dominio.situacao_publica import SituacaoPublica, conflito_para_solicitante
from seplag_ia.dominio.solicitacoes import (
    CodigoPendencia,
    EntradaSolicitacao,
    PedidoComplementacaoRegistrado,
    PendenciaRegistrada,
    RespostaPublicadaRegistro,
    ServicoSolicitacoes,
)
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria

S = SituacaoSolicitacao
CUIABA = ZoneInfo("America/Cuiaba")


# ------------------------------------------------------------------ apoio
class ClienteValidado(TestClient):
    """TestClient que valida TODA resposta (status, corpo e cabeçalhos) contra o contrato."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.vistas: list[tuple[str, str, int]] = []

    def request(self, metodo, url, *args, **kwargs):
        resp = super().request(metodo, url, *args, **kwargs)
        self._conferir(metodo.lower(), url.split("?")[0], resp)
        return resp

    def _conferir(self, metodo: str, url: str, resp) -> None:
        for modelo, item in CONTRATO["paths"].items():
            regex = "^" + re.sub(r"\{[^}]+\}", "[^/]+", modelo) + "$"
            if re.match(regex, url) and metodo in item:
                operacao = item[metodo]
                break
        else:
            return  # rota fora do contrato (ex.: /docs)
        declarada = operacao["responses"].get(str(resp.status_code))
        assert declarada is not None, f"{metodo} {url}: {resp.status_code} não está no contrato"
        if "$ref" in declarada:
            declarada = CONTRATO["components"]["responses"][declarada["$ref"].rsplit("/", 1)[-1]]
        self.vistas.append((metodo, modelo, resp.status_code))
        for nome in declarada.get("headers", {}):
            assert nome.lower() in resp.headers, f"{metodo} {url}: falta o cabeçalho {nome}"
        conteudo = declarada.get("content", {})
        tipo = resp.headers.get("content-type", "").split(";")[0]
        if not conteudo:
            assert resp.status_code == 204 or resp.content is not None
            return
        assert tipo in conteudo, f"{metodo} {url}: {tipo} não está em {list(conteudo)}"
        esquema = conteudo[tipo].get("schema")
        if esquema and tipo.endswith("json"):
            validador = Draft202012Validator(
                {**esquema, "components": CONTRATO["components"]},
                format_checker=Draft202012Validator.FORMAT_CHECKER,
            )
            erros = [e.message for e in validador.iter_errors(resp.json())]
            assert not erros, f"{metodo} {url} {resp.status_code}: {erros}"


class Ambiente:
    def __init__(self) -> None:
        self.relogio = Relogio()
        self.auth = servico_teste()
        self.persistencia = PersistenciaSolicitacoesEmMemoria()
        self.svc = ServicoSolicitacoes(
            self.persistencia,
            self.persistencia.anexos(),
            carregar_catalogo(),
            CifradorDeTeste(),
            self.relogio,
        )
        app = criar_app(
            carregar_configuracao({"AMBIENTE": "teste"}),
            autenticacao=self.auth,
            servico_solicitacoes=self.svc,
            disparo_processamento=sem_processamento(),  # o Workflow tem testes próprios (#179)
        )
        self.cli = ClienteValidado(app)

    def usuario(self, papeis=("solicitante",)) -> tuple[UUID, dict[str, str]]:
        usuario_id, token = entrar_como(self.auth, list(papeis))
        return UUID(usuario_id), {"Authorization": f"Bearer {token}"}


@pytest.fixture
def amb():
    return Ambiente()


# ------------------------------------------------------------------ idempotência
def _correr(total: int, alvo):
    barreira = threading.Barrier(total)
    saidas: list[object] = [None] * total

    def roda(i: int) -> None:
        barreira.wait()
        try:
            saidas[i] = alvo(i)
        except Exception as erro:
            saidas[i] = erro

    threads = [threading.Thread(target=roda, args=(i,)) for i in range(total)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return saidas


def test_corrida_mesma_chave_com_tres_corpos_diferentes_deixa_um_vencedor_e_o_resto_409_ou_replay(amb):
    dono, chave = uuid4(), uuid4().hex
    corpos = [
        EntradaSolicitacao("SEP07", DESCRICAO + f" Variante {i % 3}.", campos={"v": i % 3}) for i in range(30)
    ]
    saidas = _correr(30, lambda i: amb.svc.criar(dono, corpos[i], chave))
    assert len(amb.persistencia.listar_do_usuario(dono, None, 100, 0)[0]) == 1
    criadas = [s for s in saidas if not isinstance(s, Exception) and not s.repetida]
    assert len(criadas) == 1
    vencedora = corpos.index(next(c for c in corpos if c.hash_corpo() == _hash_da_criada(amb, dono)))
    for i, s in enumerate(saidas):
        mesmo_corpo = corpos[i].hash_corpo() == corpos[vencedora].hash_corpo()
        if mesmo_corpo:
            assert not isinstance(s, Exception) and s.detalhe.resumo.protocolo == "SEPLAG-2026-000001"
        else:
            assert isinstance(s, Conflito)


def _hash_da_criada(amb, dono) -> str:
    (registro,) = amb.persistencia._idempotencia.values()
    return registro.corpo_hash


def test_mesma_chave_de_usuarios_diferentes_nao_colide_nem_com_corrida(amb):
    chave = uuid4().hex
    donos = [uuid4() for _ in range(25)]
    saidas = _correr(25, lambda i: amb.svc.criar(donos[i], EntradaSolicitacao("SEP07", DESCRICAO), chave))
    assert not any(isinstance(s, Exception) for s in saidas), saidas
    assert all(not s.repetida for s in saidas)
    assert sorted(s.detalhe.resumo.protocolo for s in saidas) == [
        f"SEPLAG-2026-{n:06d}" for n in range(1, 26)
    ]


def test_mesma_chave_de_dois_usuarios_pela_api_nao_vaza_o_protocolo_do_outro(amb):
    _, ha = amb.usuario()
    _, hb = amb.usuario()
    chave = uuid4().hex
    a = criar(amb.cli, ha, chave=chave)
    b = criar(amb.cli, hb, chave=chave)
    assert a.status_code == b.status_code == 201
    assert a.json()["protocolo"] != b.json()["protocolo"]
    assert "idempotency-replayed" not in b.headers
    # B repetindo a própria chave recebe o dele; A, o dela.
    assert criar(amb.cli, hb, chave=chave).json()["protocolo"] == b.json()["protocolo"]
    assert criar(amb.cli, ha, chave=chave).json()["protocolo"] == a.json()["protocolo"]


def test_chave_diferencia_maiusculas_e_minusculas(amb):
    _, h = amb.usuario()
    a = criar(amb.cli, h, chave="ABCDEFGHIJKLMNOP")
    b = criar(amb.cli, h, chave="abcdefghijklmnop")
    assert a.status_code == b.status_code == 201
    assert a.json()["protocolo"] != b.json()["protocolo"]


def test_replay_continua_200_mesmo_com_anexo_ja_vinculado_pela_primeira_chamada(amb):
    _, h = amb.usuario()
    anexo = enviar(amb.cli, h).json()
    chave = uuid4().hex
    corpo = {**CORPO, "anexo_ids": [anexo["id"]]}
    primeira = criar(amb.cli, h, corpo, chave)
    segunda = criar(amb.cli, h, corpo, chave)
    assert primeira.status_code == 201 and segunda.status_code == 200
    assert segunda.headers["idempotency-replayed"] == "true"
    assert segunda.json() == primeira.json()
    # outra chave com o mesmo anexo já vinculado é recusada
    problema(criar(amb.cli, h, corpo), 422, "validacao")


def test_corrida_com_o_mesmo_anexo_e_chaves_diferentes_vincula_uma_vez_so(amb):
    dono = uuid4()
    anexo = amb.svc.enviar_anexo(dono, "a.pdf", PDF)
    saidas = _correr(
        12,
        lambda i: amb.svc.criar(
            dono, EntradaSolicitacao("SEP07", DESCRICAO, anexo_ids=(anexo.id,)), uuid4().hex
        ),
    )
    ok = [s for s in saidas if not isinstance(s, Exception)]
    erros = [s for s in saidas if isinstance(s, Exception)]
    assert len(ok) == 1 and len(erros) == 11
    assert all(isinstance(e, DadosInvalidos) for e in erros)
    assert [a.id for a in ok[0].detalhe.anexos] == [anexo.id]
    assert amb.svc.obter_anexo(dono, anexo.id).solicitacao_id is not None


def test_corpo_com_campos_em_ordem_diferente_e_o_mesmo_corpo(amb):
    dono, chave = uuid4(), uuid4().hex
    a = amb.svc.criar(dono, EntradaSolicitacao("SEP07", DESCRICAO, campos={"a": 1, "b": 2}), chave)
    b = amb.svc.criar(dono, EntradaSolicitacao("SEP07", DESCRICAO, campos={"b": 2, "a": 1}), chave)
    assert b.repetida and a.detalhe.resumo.protocolo == b.detalhe.resumo.protocolo


@pytest.mark.parametrize(
    ("instante", "esperado"),
    [
        (datetime(2026, 12, 31, 23, 59, 59, tzinfo=UTC), "SEPLAG-2026-000001"),  # 19:59:59 em Cuiabá
        (datetime(2027, 1, 1, 3, 59, 59, tzinfo=UTC), "SEPLAG-2026-000001"),  # 23:59:59 em Cuiabá
        (datetime(2027, 1, 1, 4, 0, 0, tzinfo=UTC), "SEPLAG-2027-000001"),  # 00:00:00 em Cuiabá
        (datetime(2027, 1, 1, 4, 0, 1, tzinfo=UTC), "SEPLAG-2027-000001"),
        (datetime(2026, 12, 31, 23, 59, 59, tzinfo=CUIABA), "SEPLAG-2026-000001"),
        (datetime(2027, 1, 1, 0, 0, 0, tzinfo=CUIABA), "SEPLAG-2027-000001"),
    ],
)
def test_virada_do_ano_do_protocolo_segue_cuiaba_e_nao_utc(amb, instante, esperado):
    amb.relogio.agora = instante
    assert (
        amb.svc.criar(uuid4(), EntradaSolicitacao("SEP07", DESCRICAO), uuid4().hex).detalhe.resumo.protocolo
        == esperado
    )


def test_sequencia_reinicia_em_cada_ano_e_o_protocolo_do_ano_velho_continua_a_existir(amb):
    dono = uuid4()
    amb.relogio.agora = datetime(2027, 1, 1, 3, 59, 59, tzinfo=UTC)
    velho = amb.svc.criar(dono, EntradaSolicitacao("SEP07", DESCRICAO), uuid4().hex).detalhe.resumo.protocolo
    amb.relogio.agora = datetime(2027, 1, 1, 4, 0, 0, tzinfo=UTC)
    novo = amb.svc.criar(dono, EntradaSolicitacao("SEP07", DESCRICAO), uuid4().hex).detalhe.resumo.protocolo
    outro = amb.svc.criar(dono, EntradaSolicitacao("SEP07", DESCRICAO), uuid4().hex).detalhe.resumo.protocolo
    assert (velho, novo, outro) == ("SEPLAG-2026-000001", "SEPLAG-2027-000001", "SEPLAG-2027-000002")
    assert amb.svc.obter(dono, velho).resumo.protocolo == velho
    assert amb.svc.listar_minhas(dono).itens[0].protocolo == outro


# ------------------------------------------------------------------ posse sem oráculo
def _normalizar(resp, ids: list[str]) -> tuple:
    """Status, cabeçalhos e corpo sem o que muda por requisição (correlação) nem o id pedido."""
    corpo = resp.text
    for i, valor in enumerate(ids):
        corpo = corpo.replace(valor, f"<ID{i}>")
    corpo = re.sub(r'"correlation_id":"[^"]+"', '"correlation_id":"-"', corpo)
    cabecalhos = {k: v for k, v in resp.headers.items() if k not in ("x-correlation-id", "content-length")}
    return resp.status_code, cabecalhos, corpo


def test_anexo_alheio_e_anexo_inexistente_dao_a_mesma_resposta_em_todas_as_rotas(amb):
    _, dono_h = amb.usuario()
    _, atacante_h = amb.usuario()
    _, equipe_h = amb.usuario(papeis=("revisor",))
    anexo = enviar(amb.cli, dono_h).json()["id"]
    criar(amb.cli, dono_h, {**CORPO, "anexo_ids": [anexo]})  # vinculado: continua sendo só do dono
    fantasma = str(uuid4())
    for metodo, sufixo in (("get", ""), ("get", "/conteudo"), ("delete", "")):
        for cabecalhos in (atacante_h, equipe_h):
            alheio = getattr(amb.cli, metodo)(f"{ANX}/{anexo}{sufixo}", headers=cabecalhos)
            inexistente = getattr(amb.cli, metodo)(f"{ANX}/{fantasma}{sufixo}", headers=cabecalhos)
            assert alheio.status_code == 404
            assert _normalizar(alheio, [anexo]) == _normalizar(inexistente, [fantasma])
            assert anexo not in alheio.text.replace(f"{ANX}/{anexo}", "")
    # o dono continua acessando
    assert amb.cli.get(f"{ANX}/{anexo}", headers=dono_h).status_code == 200


def test_protocolo_alheio_inexistente_e_malformado_dao_a_mesma_resposta(amb):
    _, dono_h = amb.usuario()
    _, atacante_h = amb.usuario()
    protocolo = criar(amb.cli, dono_h).json()["protocolo"]
    alheio = amb.cli.get(f"{SOL}/{protocolo}", headers=atacante_h)
    inexistente = amb.cli.get(f"{SOL}/SEPLAG-2026-999999", headers=atacante_h)
    assert alheio.status_code == inexistente.status_code == 404
    assert _normalizar(alheio, [protocolo]) == _normalizar(inexistente, ["SEPLAG-2026-999999"])
    for malformado in (
        "nao-e-protocolo",
        "SEPLAG-2026-1",
        "seplag-2026-000001",
        "%00",
        "SEPLAG-2026-000001%20",
    ):
        resp = amb.cli.get(f"{SOL}/{malformado}", headers=atacante_h)
        assert resp.status_code == 404
        assert resp.json()["detail"] == alheio.json()["detail"]


def test_anexo_alheio_em_anexo_ids_e_igual_a_anexo_que_nao_existe_ou_ja_usado(amb):
    _, dono_h = amb.usuario()
    _, atacante_h = amb.usuario()
    do_dono = enviar(amb.cli, dono_h, "a.pdf", PDF).json()["id"]
    ja_usado = enviar(amb.cli, atacante_h, "b.pdf", PDF + b"2").json()["id"]
    criar(amb.cli, atacante_h, {**CORPO, "anexo_ids": [ja_usado]})
    fantasma = str(uuid4())
    respostas = [
        criar(amb.cli, atacante_h, {**CORPO, "anexo_ids": [x]}) for x in (do_dono, fantasma, ja_usado)
    ]
    assert [r.status_code for r in respostas] == [422, 422, 422]
    corpos = [
        {k: v for k, v in r.json().items() if k not in ("correlation_id", "instance")} for r in respostas
    ]
    assert corpos[0] == corpos[1] == corpos[2]
    # nada vazou nem vinculou: o anexo do dono continua livre
    assert amb.cli.get(f"{ANX}/{do_dono}", headers=dono_h).json()["protocolo"] is None
    assert amb.cli.delete(f"{ANX}/{do_dono}", headers=dono_h).status_code == 204


def test_protocolo_origem_alheio_inexistente_ou_nao_cancelado_dao_a_mesma_resposta(amb):
    _, dono_h = amb.usuario()
    _, atacante_h = amb.usuario()
    alheio = criar(amb.cli, dono_h).json()["protocolo"]
    forcar_situacao(amb.persistencia, alheio, S.CANCELADA_POR_DECURSO, amb.relogio.agora)
    proprio_ativo = criar(amb.cli, atacante_h).json()["protocolo"]
    respostas = [
        criar(amb.cli, atacante_h, {**CORPO, "protocolo_origem": p})
        for p in (alheio, "SEPLAG-2026-999999", proprio_ativo)
    ]
    assert [r.status_code for r in respostas] == [422, 422, 422]
    corpos = [
        {k: v for k, v in r.json().items() if k not in ("correlation_id", "instance")} for r in respostas
    ]
    assert corpos[0] == corpos[1] == corpos[2]


def test_mesmo_arquivo_de_dois_donos_gera_registros_separados_sem_vazar_o_outro(amb):
    _, ha = amb.usuario()
    _, hb = amb.usuario()
    a = enviar(amb.cli, ha, "do_a.pdf").json()
    b = enviar(amb.cli, hb, "do_b.pdf").json()
    assert a["id"] != b["id"] and b["nome_arquivo"] == "do_b.pdf" and a["sha256"] == b["sha256"]
    assert amb.cli.delete(f"{ANX}/{a['id']}", headers=ha).status_code == 204
    assert amb.cli.get(f"{ANX}/{b['id']}/conteudo", headers=hb).content == PDF  # o original continua para o B


def test_listagem_nunca_traz_protocolo_de_outro_dono_nem_com_filtros_e_paginas_fora_do_intervalo(amb):
    _, ha = amb.usuario()
    _, hb = amb.usuario()
    de_a = {criar(amb.cli, ha).json()["protocolo"] for _ in range(3)}
    de_b = {criar(amb.cli, hb).json()["protocolo"] for _ in range(2)}
    vistos = set()
    for pagina in (1, 2, 3):
        corpo = amb.cli.get(SOL, headers=hb, params={"pagina": pagina, "por_pagina": 1}).json()
        vistos |= {i["protocolo"] for i in corpo["itens"]}
    assert vistos == de_b and not vistos & de_a
    assert amb.cli.get(SOL, headers=hb, params={"pagina": 99}).json()["itens"] == []


# ------------------------------------------------------------------ visão pública
def _strings(obj):
    if isinstance(obj, dict):
        for chave, valor in obj.items():
            yield chave
            yield from _strings(valor)
    elif isinstance(obj, list):
        for item in obj:
            yield from _strings(item)
    elif isinstance(obj, str):
        yield obj


def _sem_estado_interno(corpo) -> None:
    for texto in _strings(corpo):
        assert texto not in INTERNAS, f"valor interno {texto!r} no JSON do solicitante"
        for interno in INTERNAS:
            assert not re.search(rf"\b{interno}\b", texto), f"{interno!r} citado em {texto!r}"


@pytest.mark.parametrize("interna", list(S))
def test_json_inteiro_do_solicitante_nunca_tem_valor_de_estado_interno(amb, interna):
    _, h = amb.usuario()
    protocolo = criar(amb.cli, h).json()["protocolo"]
    registro = forcar_situacao(amb.persistencia, protocolo, S.EM_PROCESSAMENTO, amb.relogio.agora)
    forcar_situacao(amb.persistencia, protocolo, interna, amb.relogio.agora + timedelta(hours=1))
    # dados internos que tentariam vazar: motivo da reprovação, pedido do sistema, etc.
    amb.persistencia.registrar_pedido_complementacao(
        PedidoComplementacaoRegistrado(
            registro.id,
            (PendenciaRegistrada(CodigoPendencia.OUTRO, "Falta o documento."),),
            "Envie o documento.",
            uuid4(),
            amb.relogio.agora + timedelta(hours=2),
        )
    )
    respostas = [
        amb.cli.get(f"{SOL}/{protocolo}", headers=h),
        amb.cli.get(SOL, headers=h),
        amb.cli.get(SOL, headers=h, params=[("situacao", interna.value), ("situacao", "aprovada")]),
        criar(amb.cli, h, chave=uuid4().hex),
    ]
    for resp in respostas:
        assert resp.status_code in (200, 201)
        _sem_estado_interno(resp.json())
    # cabeçalhos também
    for resp in respostas:
        assert not any(i in v for v in resp.headers.values() for i in INTERNAS)


@pytest.mark.parametrize("interna", list(S))
def test_409_do_solicitante_nunca_cita_estado_interno_e_valida_no_contrato(amb, interna):
    """O 409 da máquina de estados, convertido, volta como Problema com ``situacao_atual`` público."""
    app = amb.cli.app

    @app.get("/v1/_qa/conflito")
    def _conflito():
        raise conflito_para_solicitante(
            TransicaoInvalida(
                "Transição inválida de aprovada para x.", situacao_atual=interna.value, versao_atual=7
            )
        )

    resp = amb.cli.get("/v1/_qa/conflito")
    corpo = problema(resp, 409)
    _sem_estado_interno(corpo)
    assert corpo["situacao_atual"] in {s.value for s in SituacaoPublica}
    assert "versao_atual" not in corpo
    assert "transição inválida" not in corpo["detail"].lower()


def test_pendencias_so_aparecem_em_aguardando_complementacao_e_nunca_fundamentacao(amb):
    _, h = amb.usuario()
    protocolo = criar(amb.cli, h).json()["protocolo"]
    registro = forcar_situacao(amb.persistencia, protocolo, S.EM_PROCESSAMENTO, amb.relogio.agora)
    amb.persistencia.registrar_pedido_complementacao(
        PedidoComplementacaoRegistrado(
            registro.id,
            tuple(PendenciaRegistrada(c, f"Texto {c.value}.") for c in CodigoPendencia),
            "Mensagem.",
            uuid4(),
            amb.relogio.agora + timedelta(hours=3),  # depois de entrar em aguardando (1h01)
        )
    )
    for interna in S:
        if interna is S.AGUARDANDO_COMPLEMENTACAO:
            continue
        forcar_situacao(amb.persistencia, protocolo, interna, amb.relogio.agora + timedelta(hours=2))
        detalhe = amb.cli.get(f"{SOL}/{protocolo}", headers=h).json()
        assert detalhe["pendencias"] == [] and detalhe["mensagem_complementacao"] is None, interna
        assert detalhe["prazo"] is None and detalhe["resposta"] is None, interna
    forcar_situacao(
        amb.persistencia,
        protocolo,
        S.AGUARDANDO_COMPLEMENTACAO,
        amb.relogio.agora + timedelta(hours=1, minutes=1),
    )
    detalhe = amb.cli.get(f"{SOL}/{protocolo}", headers=h).json()
    codigos = [p["codigo"] for p in detalhe["pendencias"]]
    assert "FUNDAMENTACAO_INSUFICIENTE" not in codigos
    assert sorted(codigos) == sorted(
        c.value for c in CodigoPendencia if c.value != "FUNDAMENTACAO_INSUFICIENTE"
    )


def test_so_o_ultimo_pedido_humano_do_ciclo_atual_aparece(amb):
    _, h = amb.usuario()
    protocolo = criar(amb.cli, h).json()["protocolo"]
    t0 = amb.relogio.agora
    registro = forcar_situacao(amb.persistencia, protocolo, S.EM_PROCESSAMENTO, t0)

    def pedir(codigo, quando, humano=True, mensagem="m"):
        amb.persistencia.registrar_pedido_complementacao(
            PedidoComplementacaoRegistrado(
                registro.id,
                (PendenciaRegistrada(codigo, f"T {codigo.value}"),),
                mensagem,
                uuid4() if humano else None,
                quando,
            )
        )

    forcar_situacao(amb.persistencia, protocolo, S.AGUARDANDO_COMPLEMENTACAO, t0 + timedelta(hours=1))
    pedir(CodigoPendencia.DOC_AUSENTE, t0 + timedelta(hours=1), mensagem="ciclo 1")
    forcar_situacao(amb.persistencia, protocolo, S.EM_PROCESSAMENTO, t0 + timedelta(hours=2))
    forcar_situacao(amb.persistencia, protocolo, S.AGUARDANDO_COMPLEMENTACAO, t0 + timedelta(hours=3))
    # ciclo 2 ainda sem pedido humano; só o sistema pediu: nada aparece (e o do ciclo 1 também não)
    pedir(CodigoPendencia.CAMPO_AUSENTE, t0 + timedelta(hours=3), humano=False, mensagem="do sistema")
    detalhe = amb.cli.get(f"{SOL}/{protocolo}", headers=h).json()
    assert detalhe["pendencias"] == [] and detalhe["mensagem_complementacao"] is None
    # dois pedidos humanos no ciclo 2: vale o último; o do sistema, mais novo, é ignorado
    pedir(CodigoPendencia.DOC_ILEGIVEL, t0 + timedelta(hours=3, minutes=5), mensagem="humano A")
    pedir(CodigoPendencia.DOC_INVALIDO, t0 + timedelta(hours=3, minutes=10), mensagem="humano B")
    pedir(
        CodigoPendencia.OUTRO, t0 + timedelta(hours=3, minutes=15), humano=False, mensagem="sistema de novo"
    )
    detalhe = amb.cli.get(f"{SOL}/{protocolo}", headers=h).json()
    assert [p["codigo"] for p in detalhe["pendencias"]] == ["DOC_INVALIDO"]
    assert detalhe["mensagem_complementacao"] == "humano B"


def test_resposta_so_existe_em_respondida_mesmo_com_registro_gravado(amb):
    _, h = amb.usuario()
    protocolo = criar(amb.cli, h).json()["protocolo"]
    registro = forcar_situacao(amb.persistencia, protocolo, S.EM_PROCESSAMENTO, amb.relogio.agora)
    amb.persistencia.publicar_resposta(
        registro.id,
        RespostaPublicadaRegistro(1, "Minuta fictícia.", (), (), amb.relogio.agora),
    )
    for interna in S:
        if interna is S.RESPONDIDA:
            continue
        forcar_situacao(amb.persistencia, protocolo, interna, amb.relogio.agora + timedelta(hours=1))
        assert amb.cli.get(f"{SOL}/{protocolo}", headers=h).json()["resposta"] is None, interna


# ------------------------------------------------------------------ contrato: toda resposta
def test_toda_resposta_do_cenario_completo_valida_no_contrato(amb):
    cli = amb.cli
    _, h = amb.usuario()
    _, outro = amb.usuario()
    anexo = enviar(cli, h).json()
    assert enviar(cli, h).json()["id"] == anexo["id"]  # mesmo arquivo ainda solto: devolve o existente
    chave = uuid4().hex
    corpo = {
        **CORPO,
        "anexo_ids": [anexo["id"]],
        "campos": {"matricula": "123", "n": 1, "x": 1.5, "b": True, "z": None},
    }
    protocolo = criar(cli, h, corpo, chave).json()["protocolo"]
    criar(cli, h, corpo, chave)  # 200
    criar(cli, h, {**corpo, "descricao": DESCRICAO + " outra"}, chave)  # 409
    criar(cli, h, {**CORPO, "descricao": "curta"})  # 422
    criar(cli, h, {**CORPO, "servico": "SEP02"})  # 422
    cli.post(SOL, headers={**h, "Idempotency-Key": "curta"}, json=CORPO)  # 400
    cli.post(SOL, headers={**h, "Idempotency-Key": uuid4().hex}, json={"servico": "SEP07"})  # 422
    cli.post(
        SOL,
        headers={**h, "Idempotency-Key": uuid4().hex},
        content=b"{nao json",
    )  # 422/400
    cli.get(SOL, headers=h)
    cli.get(SOL, headers=h, params={"situacao": ["recebida", "reprovada"], "pagina": 1, "por_pagina": 5})
    cli.get(SOL, headers=h, params={"pagina": 0})  # 400
    cli.get(SOL, headers=h, params={"situacao": "inventada"})  # 400
    cli.get(f"{SOL}/{protocolo}", headers=h)
    cli.get(f"{SOL}/{protocolo}", headers=outro)  # 404
    cli.get(f"{SOL}/SEPLAG-2026-999999", headers=h)  # 404
    cli.get(f"{ANX}/{anexo['id']}", headers=h)
    cli.get(f"{ANX}/{anexo['id']}/conteudo", headers=h)
    cli.get(f"{ANX}/{anexo['id']}", headers=outro)  # 404
    cli.delete(f"{ANX}/{anexo['id']}", headers=h)  # 409 (vinculado)
    livre = enviar(cli, h, "livre.pdf", PDF + b"x").json()
    cli.delete(f"{ANX}/{livre['id']}", headers=h)  # 204
    cli.delete(f"{ANX}/{livre['id']}", headers=h)  # 404
    enviar(cli, h, "falso.png", PDF)  # 422
    enviar(cli, h, "vazio.pdf", b"")  # 422
    cli.post(ANX, headers=h, json={"x": 1})  # 400
    cli.post(ANX, headers=h, files={"outro": ("a.pdf", PDF)})  # 422
    cli.get(SOL)  # 401
    cli.get(SOL, headers={"Authorization": "Bearer lixo"})  # 401
    _, sem_papel = amb.usuario(papeis=())
    cli.get(SOL, headers=sem_papel)  # 403
    statuses = {(m, s) for m, _, s in cli.vistas}
    for esperado in (
        ("post", 201),
        ("post", 200),
        ("post", 409),
        ("post", 422),
        ("post", 400),
        ("get", 404),
        ("delete", 204),
        ("delete", 409),
        ("get", 401),
        ("get", 403),
    ):
        assert esperado in statuses, esperado
    assert len(cli.vistas) >= 30


def test_problemas_de_validacao_nao_trazem_o_valor_enviado(amb):
    _, h = amb.usuario()
    segredo = "jabuticaba-" + uuid4().hex
    respostas = [
        criar(amb.cli, h, {**CORPO, "descricao": segredo[:5]}),  # curta: valor não pode voltar
        criar(amb.cli, h, {**CORPO, "campos": {"a": {"b": segredo}}}),
        criar(amb.cli, h, {**CORPO, "servico": segredo}),
        criar(amb.cli, h, {**CORPO, "protocolo_origem": segredo}),
        criar(amb.cli, h, {**CORPO, "anexo_ids": [segredo]}),
    ]
    for resp in respostas:
        assert resp.status_code == 422
        assert segredo not in resp.text


# ------------------------------------------------------------------ logs
def test_nenhum_log_do_fluxo_inteiro_tem_texto_livre_cpf_ou_nome_de_arquivo(amb, registros_log, caplog):
    caplog.set_level("DEBUG")
    _, h = amb.usuario()
    _, outro = amb.usuario()
    segredo = "jabuticaba"
    nome = f"contracheque-{CPF_FICTICIO}-{segredo}.pdf"
    chave = "chave-secreta-" + uuid4().hex[:8]
    anexo = enviar(amb.cli, h, nome).json()
    corpo = {
        **CORPO,
        "descricao": f"{DESCRICAO} Meu CPF é {CPF_FICTICIO} e o segredo é {segredo}.",
        "campos": {"observacao": segredo, "cpf": CPF_FICTICIO},
        "anexo_ids": [anexo["id"]],
    }
    protocolo = criar(amb.cli, h, corpo, chave).json()["protocolo"]
    criar(amb.cli, h, corpo, chave)  # replay
    criar(amb.cli, h, {**corpo, "descricao": corpo["descricao"] + " muda"}, chave)  # 409
    criar(amb.cli, h, {**corpo, "descricao": f"{segredo} {CPF_FICTICIO}"[:10]})  # 422
    criar(amb.cli, h, {**corpo, "anexo_ids": [anexo["id"]]})  # 422: anexo já vinculado
    amb.cli.get(f"{SOL}/{protocolo}", headers=h)
    amb.cli.get(f"{SOL}/{protocolo}", headers=outro)  # 404
    amb.cli.get(SOL, headers=h)
    amb.cli.get(f"{ANX}/{anexo['id']}/conteudo", headers=h)
    amb.cli.delete(f"{ANX}/{anexo['id']}", headers=h)  # 409
    enviar(amb.cli, h, f"{segredo}.png", PDF)  # 422
    amb.cli.post(
        ANX,
        headers={**h, "Content-Type": "multipart/form-data; boundary=b"},
        content=(
            f'--b\r\nContent-Disposition: attachment; name="arquivo"; filename="{nome}"\r\n\r\nx\r\n--b--'
        ).encode(),
    )
    textos = [registros_log.texto_bruto(), registros_log.texto_json(), caplog.text]
    proibidos = (
        CPF_FICTICIO,
        "99998224799",
        segredo,
        "licença para capacitação",
        "contracheque",
        "cpf_",
        chave,
    )
    for texto in textos:
        for proibido in proibidos:
            assert proibido not in texto, proibido
    assert registros_log.registros, "o cenário deveria gerar logs"
    for linha in registros_log.texto_json().splitlines():
        assert isinstance(json.loads(linha), dict)


# ------------------------------------------------------------------ 401, 403 e 503
ROTAS = [
    ("get", SOL, {}),
    ("post", SOL, {"json": CORPO, "headers": {"Idempotency-Key": "k" * 20}}),
    ("get", f"{SOL}/SEPLAG-2026-000001", {}),
    ("post", ANX, {"files": {"arquivo": ("a.pdf", PDF)}}),
    ("get", f"{ANX}/{uuid4()}", {}),
    ("delete", f"{ANX}/{uuid4()}", {}),
    ("get", f"{ANX}/{uuid4()}/conteudo", {}),
]


@pytest.mark.parametrize(("metodo", "caminho", "kwargs"), ROTAS)
@pytest.mark.parametrize(
    "autorizacao", ["Bearer lixo", "Bearer ", "Basic dXNlcjpzZW5oYQ==", "bearer", "Token abc", ""]
)
def test_401_com_credencial_invalida_ou_esquema_errado(amb, metodo, caminho, kwargs, autorizacao):
    resp = getattr(amb.cli, metodo)(
        caminho, **{**kwargs, "headers": {**kwargs.get("headers", {}), "Authorization": autorizacao}}
    )
    problema(resp, 401, "nao-autenticado")
    assert resp.headers["www-authenticate"].lower().startswith("bearer")


@pytest.mark.parametrize(("metodo", "caminho", "kwargs"), ROTAS)
def test_401_com_token_expirado(amb, metodo, caminho, kwargs):
    usuario_id, _ = entrar_como(amb.auth, ["solicitante"])
    velho = amb.auth.emissor.emitir_acesso(
        usuario_id, ["solicitante"], str(uuid4()), datetime.now(UTC) - timedelta(days=2)
    )
    headers = {**kwargs.get("headers", {}), "Authorization": f"Bearer {velho}"}
    problema(getattr(amb.cli, metodo)(caminho, **{**kwargs, "headers": headers}), 401, "nao-autenticado")


@pytest.mark.parametrize("papel", list(Papel))
def test_todo_papel_com_aceites_em_dia_usa_so_o_que_e_seu_e_nao_ve_o_dos_outros(amb, papel):
    """``solicitacao:propria`` vale para todos os papéis (cada um vê só as próprias)."""
    _, h = amb.usuario(papeis=(papel.value,))
    _, dono = amb.usuario()
    do_dono = criar(amb.cli, dono).json()["protocolo"]
    assert criar(amb.cli, h).status_code == 201
    assert amb.cli.get(SOL, headers=h).json()["total"] == 1
    problema(amb.cli.get(f"{SOL}/{do_dono}", headers=h), 404, "nao-encontrado")


@pytest.mark.parametrize("ambiente", ["preview", "producao"])
@pytest.mark.parametrize(("metodo", "caminho", "kwargs"), ROTAS)
def test_503_em_ambiente_publicado_com_memoria_e_sem_vazar_o_motivo(amb, ambiente, metodo, caminho, kwargs):
    app = criar_app(
        carregar_configuracao({"AMBIENTE": ambiente, "JWT_SEGREDO": "x" * 40}),
        servico_solicitacoes=amb.svc,  # memória + cifrador de teste: proibidos fora de dev/teste
    )
    assert app.state.solicitacoes is None
    app.state.autenticacao = amb.auth
    _, h = amb.usuario()
    resp = getattr(TestClient(app), metodo)(
        caminho, **{**kwargs, "headers": {**kwargs.get("headers", {}), **h}}
    )
    corpo = problema(resp, 503, "servico-indisponivel")
    assert corpo["detail"] == MSG_INDISPONIVEL
    for pista in ("memória", "memoria", "cifrador", "CifradorDeTeste"):
        assert pista not in resp.text


# ------------------------------------------------------------------ correção da revisão: reuso de anexo
def test_mesmo_arquivo_em_duas_solicitacoes_responde_201_nas_duas(amb):
    cli = amb.cli
    _, h = amb.usuario()
    primeiro = enviar(cli, h, nome="laudo.pdf").json()
    r1 = criar(cli, h, {**CORPO, "anexo_ids": [primeiro["id"]]})
    assert r1.status_code == 201
    novo = enviar(cli, h, nome="laudo-de-novo.pdf")
    assert novo.status_code == 201
    assert novo.json()["id"] != primeiro["id"]
    r2 = criar(cli, h, {**CORPO, "anexo_ids": [novo.json()["id"]]})
    assert r2.status_code == 201, r2.text
    assert [a["id"] for a in r2.json()["anexos"]] == [novo.json()["id"]]
    assert cli.get(f"{ANX}/{novo.json()['id']}/conteudo", headers=h).content == PDF
