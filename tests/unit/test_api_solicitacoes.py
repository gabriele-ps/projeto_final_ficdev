"""Issue #28: rotas /v1/solicitacoes e /v1/anexos contra o contrato (schemas de contracts/openapi.yaml).

Sem rede nem banco: autenticação e solicitações em memória, relógio controlado, dados fictícios.
"""

import json
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import yaml
from apoio_auth import entrar_como, sem_processamento, servico_teste
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator

from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.api.multipart import TETO_CORPO, extrair_arquivo
from seplag_ia.api.solicitacoes import MSG_INDISPONIVEL, preparar_solicitacoes
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.erros import DadosInvalidos, RequisicaoInvalida
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.anexos import LIMITE_BYTES
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.estados import SituacaoSolicitacao
from seplag_ia.dominio.repositorios import RegistroHistorico
from seplag_ia.dominio.situacao_publica import SituacaoPublica
from seplag_ia.dominio.solicitacoes import (
    CodigoPendencia,
    PedidoComplementacaoRegistrado,
    PendenciaRegistrada,
    RespostaPublicadaRegistro,
    ServicoSolicitacoes,
)
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria

CONTRATO = yaml.safe_load(
    (Path(__file__).resolve().parents[2] / "contracts" / "openapi.yaml").read_text(encoding="utf-8")
)
SOL = PREFIXO_V1 + "/solicitacoes"
ANX = PREFIXO_V1 + "/anexos"
CPF_FICTICIO = "999.982.247-99"
DESCRICAO = "Quero saber quais documentos preciso para a licença para capacitação."
CORPO = {"servico": "SEP07", "descricao": DESCRICAO, "campos": {}, "anexo_ids": []}
PDF = b"%PDF-1.7\n% arquivo ficticio\n"
PUBLICAS = {s.value for s in SituacaoPublica}
INTERNAS = {s.value for s in SituacaoSolicitacao} - PUBLICAS


def validar(nome_schema: str, corpo) -> None:
    schema = {"$ref": f"#/components/schemas/{nome_schema}", "components": CONTRATO["components"]}
    validador = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    erros = [e.message for e in validador.iter_errors(corpo)]
    assert not erros, erros


def validar_pagina(corpo) -> None:
    validar("Paginacao", corpo)
    for item in corpo["itens"]:
        validar("SolicitacaoResumo", item)


def problema(resp, status: int, tipo: str | None = None) -> dict:
    assert resp.status_code == status, resp.text
    assert resp.headers["content-type"].startswith("application/problem+json")
    corpo = resp.json()
    validar("Problema", corpo)
    if tipo:
        assert corpo["type"].endswith("/" + tipo)
    return corpo


def status_do_contrato(caminho: str, metodo: str) -> set[int]:
    return {int(s) for s in CONTRATO["paths"][caminho][metodo]["responses"]}


class Relogio:
    def __init__(self) -> None:
        self.agora = datetime(2026, 12, 10, 14, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.agora


@pytest.fixture
def relogio():
    return Relogio()


@pytest.fixture
def auth():
    return servico_teste()


@pytest.fixture
def persistencia():
    return PersistenciaSolicitacoesEmMemoria()


@pytest.fixture
def svc(persistencia, relogio):
    return ServicoSolicitacoes(
        persistencia, persistencia.anexos(), carregar_catalogo(), CifradorDeTeste(), relogio
    )


@pytest.fixture
def cli(auth, svc):
    app = criar_app(
        carregar_configuracao({"AMBIENTE": "teste"}),
        autenticacao=auth,
        servico_solicitacoes=svc,
        disparo_processamento=sem_processamento(),  # o Workflow tem testes próprios (#179)
    )
    return TestClient(app)


def _cabecalhos(auth, papeis=("solicitante",), **kwargs):
    usuario_id, token = entrar_como(auth, list(papeis), **kwargs)
    return UUID(usuario_id), {"Authorization": f"Bearer {token}"}


@pytest.fixture
def dono(auth):
    return _cabecalhos(auth)


@pytest.fixture
def h(dono):
    return dono[1]


def criar(cli, h, corpo=None, chave=None):
    return cli.post(SOL, headers={**h, "Idempotency-Key": chave or uuid4().hex}, json=corpo or CORPO)


def enviar(cli, h, nome="laudo.pdf", conteudo=PDF):
    return cli.post(ANX, headers=h, files={"arquivo": (nome, conteudo, "application/octet-stream")})


def forcar_situacao(persistencia, protocolo, situacao, quando):
    """Põe a solicitação num estado interno qualquer (com histórico), como faria a #29/#31."""
    registro = persistencia.obter_por_protocolo(protocolo)
    arm = persistencia.armazenamento
    with arm.trava:
        atual = arm.solicitacoes[registro.id]
        arm.solicitacoes[registro.id] = replace(atual, situacao=situacao, versao=atual.versao + 1)
        arm.historico.append(
            RegistroHistorico(
                registro.id, atual.situacao, situacao, None, "sistema", None, False, None, quando
            )
        )
    return registro


# ------------------------------------------------------------------ criação
def test_criar_201_com_location_e_corpo_do_contrato(cli, h):
    resp = criar(cli, h)
    assert resp.status_code == 201, resp.text
    assert resp.status_code in status_do_contrato("/v1/solicitacoes", "post")
    corpo = resp.json()
    validar("SolicitacaoDetalhe", corpo)
    assert corpo["protocolo"] == "SEPLAG-2026-000001"
    assert resp.headers["location"] == f"/v1/solicitacoes/{corpo['protocolo']}"
    assert corpo["situacao"] == "recebida"
    assert [e["situacao"] for e in corpo["linha_do_tempo"]] == ["recebida"]
    assert corpo["pendencias"] == [] and corpo["resposta"] is None
    assert "idempotency-replayed" not in resp.headers


def test_repeticao_idempotente_200_com_cabecalho(cli, h):
    chave = uuid4().hex
    primeira = criar(cli, h, chave=chave)
    segunda = criar(cli, h, chave=chave)
    assert segunda.status_code == 200
    assert segunda.headers["idempotency-replayed"] == "true"
    validar("SolicitacaoDetalhe", segunda.json())
    assert segunda.json() == primeira.json()


def test_mesma_chave_com_corpo_diferente_409_sem_ecoar_o_corpo(cli, h):
    chave = uuid4().hex
    criar(cli, h, chave=chave)
    resp = criar(cli, h, {**CORPO, "descricao": f"{DESCRICAO} CPF {CPF_FICTICIO}"}, chave)
    corpo = problema(resp, 409, "conflito")
    assert CPF_FICTICIO not in resp.text and DESCRICAO not in resp.text
    assert "Idempotency-Key" in corpo["detail"]


@pytest.mark.parametrize("chave", [None, "curta", "x" * 65])
def test_idempotency_key_obrigatoria_e_com_tamanho(cli, h, chave):
    cabecalhos = {**h, **({"Idempotency-Key": chave} if chave else {})}
    resp = cli.post(SOL, headers=cabecalhos, json=CORPO)
    problema(resp, 400, "requisicao-invalida")


@pytest.mark.parametrize(
    ("corpo", "campo"),
    [
        ({**CORPO, "descricao": "curta demais"}, "descricao"),
        ({**CORPO, "descricao": " " * 30}, "descricao"),  # só espaços: regra à parte
        ({**CORPO, "descricao": "a" * 19}, "descricao"),
        ({**CORPO, "campos": {f"c{i}": i for i in range(51)}}, "campos"),
        ({**CORPO, "campos": {"c" * 65: 1}}, "campos"),
        ({**CORPO, "campos": {"": 1}}, "campos"),
        ({**CORPO, "campos": {"a": "x" * 1001}}, "campos"),
        ({**CORPO, "campos": {"a": ["lista"]}}, "campos.a"),
        ({**CORPO, "descricao": "x" * 5001}, "descricao"),
        ({**CORPO, "servico": "SEP99"}, "servico"),
        ({**CORPO, "servico": "SEP02"}, "servico"),  # não aceita solicitação formal
        ({**CORPO, "protocolo_origem": "SEPLAG-26-1"}, "protocolo_origem"),
        ({**CORPO, "protocolo_origem": "SEPLAG-2026-000777"}, "protocolo_origem"),
        ({**CORPO, "anexo_ids": [str(uuid4())] * 2}, "anexo_ids"),
        ({**CORPO, "anexo_ids": [str(uuid4()) for _ in range(11)]}, "anexo_ids"),
        ({**CORPO, "anexo_ids": [str(uuid4())]}, "anexo_ids"),
        ({**CORPO, "campos": {"a": {"aninhado": 1}}}, "campos.a"),
    ],
)
def test_criar_422_por_campo(cli, h, corpo, campo):
    resp = criar(cli, h, corpo)
    erros = problema(resp, 422, "validacao")["erros"]
    assert any(e["campo"].startswith(campo) for e in erros), erros


def test_422_da_descricao_nao_ecoa_cpf(cli, h, registros_log):
    resp = criar(cli, h, {**CORPO, "descricao": f"CPF {CPF_FICTICIO}"})
    problema(resp, 422)
    assert CPF_FICTICIO not in resp.text
    assert CPF_FICTICIO not in registros_log.texto_bruto()


def test_reabertura_pela_api(cli, h, persistencia, relogio):
    origem = criar(cli, h).json()["protocolo"]
    forcar_situacao(persistencia, origem, SituacaoSolicitacao.CANCELADA_POR_DECURSO, relogio.agora)
    resp = criar(cli, h, {**CORPO, "protocolo_origem": origem})
    assert resp.status_code == 201
    validar("SolicitacaoDetalhe", resp.json())
    assert resp.json()["protocolo_origem"] == origem


# ------------------------------------------------------------------ consulta e posse
def test_listar_minhas_so_do_dono_com_paginacao(cli, auth, h):
    _, h_outro = _cabecalhos(auth)
    criar(cli, h_outro)
    meus = [criar(cli, h).json()["protocolo"] for _ in range(3)]
    resp = cli.get(SOL, headers=h, params={"por_pagina": 2})
    assert resp.status_code == 200
    corpo = resp.json()
    validar_pagina(corpo)
    assert corpo["total"] == 3 and corpo["pagina"] == 1 and corpo["por_pagina"] == 2
    assert {i["protocolo"] for i in corpo["itens"]} <= set(meus)


@pytest.mark.parametrize("params", [{"pagina": 0}, {"por_pagina": 101}, {"situacao": "inexistente"}])
def test_listar_parametros_invalidos_400(cli, h, params):
    problema(cli.get(SOL, headers=h, params=params), 400, "requisicao-invalida")


def test_filtro_com_valor_interno_e_convertido(cli, h, persistencia, relogio):
    em_correcao = criar(cli, h).json()["protocolo"]
    criar(cli, h)
    forcar_situacao(persistencia, em_correcao, SituacaoSolicitacao.EM_CORRECAO, relogio.agora)
    for filtro in ("reprovada", "em_processamento", "aguardando_revisao"):
        corpo = cli.get(SOL, headers=h, params={"situacao": filtro}).json()
        assert [i["protocolo"] for i in corpo["itens"]] == [em_correcao]
        assert corpo["itens"][0]["situacao"] == "em_processamento"


def test_detalhe_so_do_dono_404_para_os_outros(cli, auth, h):
    protocolo = criar(cli, h).json()["protocolo"]
    resp = cli.get(f"{SOL}/{protocolo}", headers=h)
    assert resp.status_code == 200
    validar("SolicitacaoDetalhe", resp.json())
    _, h_outro = _cabecalhos(auth, papeis=("revisor",))  # nem a equipe vê por esta rota
    for cabecalhos, p in ((h_outro, protocolo), (h, "SEPLAG-2026-999999"), (h, "nao-e-protocolo")):
        resp = cli.get(f"{SOL}/{p}", headers=cabecalhos)
        assert problema(resp, 404, "nao-encontrado")["detail"] == "Solicitação não encontrada."
        assert 404 in status_do_contrato("/v1/solicitacoes/{protocolo}", "get")


def _situacoes(obj):
    if isinstance(obj, dict):
        for chave, valor in obj.items():
            if chave in ("situacao", "situacao_atual"):
                yield valor
            yield from _situacoes(valor)
    elif isinstance(obj, list):
        for item in obj:
            yield from _situacoes(item)


@pytest.mark.parametrize("interna", list(SituacaoSolicitacao))
def test_nenhuma_resposta_2xx_do_solicitante_contem_estado_interno(cli, h, persistencia, relogio, interna):
    protocolo = criar(cli, h).json()["protocolo"]
    forcar_situacao(persistencia, protocolo, SituacaoSolicitacao.EM_PROCESSAMENTO, relogio.agora)
    forcar_situacao(persistencia, protocolo, interna, relogio.agora + timedelta(hours=1))
    respostas = [
        cli.get(f"{SOL}/{protocolo}", headers=h),
        cli.get(SOL, headers=h),
        cli.get(SOL, headers=h, params={"situacao": interna.value}),
        criar(cli, h),
    ]
    for resp in respostas:
        assert 200 <= resp.status_code < 300
        vistas = set(_situacoes(resp.json()))
        assert vistas and vistas <= PUBLICAS, vistas
        for texto in (e.get("descricao_publica", "") for e in resp.json().get("linha_do_tempo", [])):
            assert not any(estado in texto for estado in INTERNAS)
    detalhe = respostas[0].json()
    validar("SolicitacaoDetalhe", detalhe)
    esperada = "em_processamento" if interna.value in INTERNAS else interna.value
    assert detalhe["situacao"] == esperada


def test_pendencias_e_resposta_publica_validam_contra_o_contrato(cli, h, persistencia, relogio):
    protocolo = criar(cli, h).json()["protocolo"]
    registro = forcar_situacao(persistencia, protocolo, SituacaoSolicitacao.EM_PROCESSAMENTO, relogio.agora)
    forcar_situacao(persistencia, protocolo, SituacaoSolicitacao.AGUARDANDO_COMPLEMENTACAO, relogio.agora)
    persistencia.registrar_pedido_complementacao(
        PedidoComplementacaoRegistrado(
            registro.id,
            (
                PendenciaRegistrada(CodigoPendencia.DOC_AUSENTE, "Envie o certificado (fictício)."),
                PendenciaRegistrada(CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE, "Interna."),
            ),
            "Faltou o certificado.",
            uuid4(),
            relogio.agora,
        )
    )
    detalhe = cli.get(f"{SOL}/{protocolo}", headers=h).json()
    validar("SolicitacaoDetalhe", detalhe)
    assert [p["codigo"] for p in detalhe["pendencias"]] == ["DOC_AUSENTE"]
    assert detalhe["pendencias"][0]["prazo"] == "2026-12-20"
    assert detalhe["pendencias"][0]["prazo_interno_simulacao"] is True
    assert detalhe["pendencias"][0]["fonte_prazo"] is None
    assert detalhe["prazo"] == "2026-12-20"
    assert detalhe["mensagem_complementacao"] == "Faltou o certificado."
    resumo = cli.get(SOL, headers=h).json()["itens"][0]
    assert resumo["prazo"] == "2026-12-20" and resumo["situacao"] == "aguardando_complementacao"

    forcar_situacao(persistencia, protocolo, SituacaoSolicitacao.RESPONDIDA, relogio.agora)
    persistencia.publicar_resposta(
        registro.id,
        RespostaPublicadaRegistro(
            1,
            "Resposta fictícia.",
            (
                {
                    "indice": 1,
                    "documento_id": "SEP07-DOC-001",
                    "titulo": "Documento fictício",
                    "url": "https://exemplo.gov.br/doc",
                    "trecho": "Trecho fictício.",
                    "data_acesso": "2026-12-01",
                },
            ),
            (PendenciaRegistrada(CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE, "Interna."),),
            relogio.agora,
        ),
    )
    detalhe = cli.get(f"{SOL}/{protocolo}", headers=h).json()
    validar("SolicitacaoDetalhe", detalhe)
    validar("RespostaPublicada", detalhe["resposta"])
    assert detalhe["resposta"]["pendencias"] == []
    assert detalhe["pendencias"] == [] and detalhe["mensagem_complementacao"] is None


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
def test_401_sem_token(cli, metodo, caminho, kwargs):
    problema(getattr(cli, metodo)(caminho, **kwargs), 401, "nao-autenticado")


@pytest.mark.parametrize(("metodo", "caminho", "kwargs"), ROTAS)
def test_403_sem_papel_e_com_aceite_pendente(cli, auth, metodo, caminho, kwargs):
    _, sem_papel = _cabecalhos(auth, papeis=())
    corpo = problema(
        getattr(cli, metodo)(caminho, **{**kwargs, "headers": {**kwargs.get("headers", {}), **sem_papel}}),
        403,
        "sem-permissao",
    )
    assert corpo["permissao"] == "solicitacao:propria"
    _, pendente = _cabecalhos(auth, aceites_em_dia=False)
    problema(
        getattr(cli, metodo)(caminho, **{**kwargs, "headers": {**kwargs.get("headers", {}), **pendente}}),
        403,
        "aceite-pendente",
    )


@pytest.mark.parametrize(("metodo", "caminho", "kwargs"), ROTAS)
def test_503_sem_persistencia(auth, metodo, caminho, kwargs):
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste"}), autenticacao=auth)
    app.state.solicitacoes = None
    _, h = _cabecalhos(auth)
    resp = getattr(TestClient(app), metodo)(
        caminho, **{**kwargs, "headers": {**kwargs.get("headers", {}), **h}}
    )
    assert problema(resp, 503, "servico-indisponivel")["detail"] == MSG_INDISPONIVEL


@pytest.mark.parametrize("ambiente", ["preview", "producao"])
def test_preparar_recusa_memoria_e_cifrador_de_teste_em_ambiente_publicado(svc, ambiente, registros_log):
    config = carregar_configuracao({"AMBIENTE": ambiente, "JWT_SEGREDO": "x" * 40})
    assert preparar_solicitacoes(config, None) is None
    assert preparar_solicitacoes(config, svc) is None

    class RepositorioFalso:  # qualquer persistência que não seja a de memória
        pass

    class CifradorFalso:
        seguro_para_producao = True

        def cifrar(self, texto):
            return b"c"

        def decifrar(self, valor):
            return ""

    persistente = ServicoSolicitacoes(RepositorioFalso(), svc.anexos, svc.catalogo, CifradorFalso())
    assert preparar_solicitacoes(config, persistente) is persistente
    so_cifrador_de_teste = ServicoSolicitacoes(
        RepositorioFalso(), svc.anexos, svc.catalogo, CifradorDeTeste()
    )
    assert preparar_solicitacoes(config, so_cifrador_de_teste) is None

    class CifradorSemAtributo:  # quem não declara seguro_para_producao conta como inseguro
        def cifrar(self, texto):
            return b"c"

        def decifrar(self, valor):
            return ""

    for cifrador in (CifradorSemAtributo(), type("Truthy", (CifradorFalso,), {"seguro_para_producao": 1})()):
        sem = ServicoSolicitacoes(RepositorioFalso(), svc.anexos, svc.catalogo, cifrador)
        assert preparar_solicitacoes(config, sem) is None
    assert CifradorDeTeste.seguro_para_producao is False
    assert "solicitacoes_indisponiveis" in registros_log.texto_bruto()


def test_preparar_em_desenvolvimento_cria_servico_padrao():
    servico = preparar_solicitacoes(carregar_configuracao({"AMBIENTE": "desenvolvimento"}))
    assert isinstance(servico, ServicoSolicitacoes)


def test_app_em_preview_responde_503_nas_solicitacoes(auth):
    app = criar_app(carregar_configuracao({"AMBIENTE": "preview", "JWT_SEGREDO": "x" * 40}))
    assert app.state.solicitacoes is None
    app.state.autenticacao = auth  # isola o 503 das solicitações do 503 da autenticação
    _, h = _cabecalhos(auth)
    problema(TestClient(app).get(SOL, headers=h), 503, "servico-indisponivel")


# ------------------------------------------------------------------ anexos
def test_enviar_anexo_201_e_corpo_do_contrato(cli, h):
    resp = enviar(cli, h, "../Relatório (final).PDF")
    assert resp.status_code == 201, resp.text
    corpo = resp.json()
    validar("Anexo", corpo)
    assert corpo["nome_arquivo"] == "Relatorio_final.pdf"
    assert corpo["tipo"] == "application/pdf" and corpo["protocolo"] is None


def test_limite_exato_de_4_mb_pela_api(cli, h):
    no_limite = PDF + b"0" * (LIMITE_BYTES - len(PDF))
    resp = enviar(cli, h, "grande.pdf", no_limite)
    assert resp.status_code == 201
    assert resp.json()["tamanho_bytes"] == LIMITE_BYTES
    validar("Anexo", resp.json())
    corpo = problema(enviar(cli, h, "grande2.pdf", no_limite + b"1"), 413, "muito-grande")
    assert "4 MB" in corpo["detail"]
    assert 413 in status_do_contrato("/v1/anexos", "post")


def test_corpo_acima_do_teto_e_recusado_antes_de_ler(cli, h):
    resp = cli.post(
        ANX,
        headers={
            **h,
            "Content-Type": "multipart/form-data; boundary=x",
            "Content-Length": str(TETO_CORPO + 1),
        },
        content=b"--x--\r\n",
    )
    problema(resp, 413, "muito-grande")


def test_corpo_que_passa_do_teto_durante_a_leitura_e_413(cli, h):
    def pedacos():
        for _ in range(TETO_CORPO // 65536 + 2):
            yield b"0" * 65536

    resp = cli.post(ANX, headers={**h, "Content-Type": "multipart/form-data; boundary=x"}, content=pedacos())
    problema(resp, 413, "muito-grande")


@pytest.mark.parametrize(
    ("nome", "conteudo"),
    [("foto.png", b"MZ\x90\x00executavel"), ("doc.pdf", b"<html>"), ("a.exe", b"MZ"), ("vazio.pdf", b"")],
)
def test_tipo_nao_permitido_422(cli, h, nome, conteudo):
    problema(enviar(cli, h, nome, conteudo), 422, "tipo-arquivo-nao-permitido")


def test_sem_multipart_400_e_sem_campo_422(cli, h):
    problema(cli.post(ANX, headers=h, json={"arquivo": "x"}), 400, "requisicao-invalida")
    corpo = problema(cli.post(ANX, headers=h, files={"outro": ("a.pdf", PDF)}), 422, "validacao")
    assert corpo["erros"] == [{"campo": "arquivo", "mensagem": "Campo obrigatório."}]


@pytest.mark.parametrize(
    ("corpo", "content_type"),
    [
        (b"sem delimitador", "multipart/form-data; boundary=abc"),
        (
            b"--abc\r\nContent-Disposition: form-data; name=arquivo\r\n\r\nx",
            "multipart/form-data; boundary=abc",
        ),
        (b"--abc\r\nsem-linha-em-branco\r\n--abc--", "multipart/form-data; boundary=abc"),
        (b"--abc\r\nContent-Type: text/plain\r\n\r\nx\r\n--abc--", "multipart/form-data; boundary=abc"),
        (b"--abc--", "multipart/form-data"),
        (b"--abc--", "multipart/form-data; boundary=" + "a" * 71),
        (b"--abc--", "multipart/form-data; boundary=á"),
        (b"--abc--", "text/plain; boundary=abc"),
    ],
)
def test_multipart_malformado_400(corpo, content_type):
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(corpo, content_type)


def test_multipart_le_nome_com_acento_e_filename_estrela():
    corpo = (
        b'--b\r\nContent-Disposition: form-data; name="outro"\r\n\r\nvalor\r\n'
        b"--b\r\nContent-Disposition: form-data; name=\"arquivo\"; filename*=UTF-8''relat%C3%B3rio.pdf\r\n"
        b"Content-Type: application/pdf\r\n\r\n%PDF-1\r\n-b\r\n--b--\r\n"
    )
    nome, conteudo = extrair_arquivo(corpo, "multipart/form-data; boundary=b")
    assert nome == "relatório.pdf"
    assert conteudo == b"%PDF-1\r\n-b"
    with pytest.raises(DadosInvalidos):
        extrair_arquivo(corpo, "multipart/form-data; boundary=b", campo="nenhum")


def test_conteudo_binario_com_crlf_chega_intacto(cli, h):
    binario = PDF + b"\r\n--quase-boundary\r\n\x00\xff" * 50
    resp = enviar(cli, h, "bin.pdf", binario)
    assert resp.status_code == 201
    baixado = cli.get(f"{ANX}/{resp.json()['id']}/conteudo", headers=h)
    assert baixado.content == binario


def test_obter_baixar_e_excluir_anexo(cli, auth, h):
    anexo = enviar(cli, h).json()
    resp = cli.get(f"{ANX}/{anexo['id']}", headers=h)
    assert resp.status_code == 200 and resp.json() == anexo
    baixado = cli.get(f"{ANX}/{anexo['id']}/conteudo", headers=h)
    assert baixado.status_code == 200
    assert baixado.content == PDF
    assert baixado.headers["content-type"] == "application/octet-stream"
    assert baixado.headers["content-disposition"] == 'attachment; filename="laudo.pdf"'
    assert baixado.headers["x-content-type-options"] == "nosniff"

    _, h_outro = _cabecalhos(auth)
    for metodo, sufixo in (("get", ""), ("get", "/conteudo"), ("delete", "")):
        problema(getattr(cli, metodo)(f"{ANX}/{anexo['id']}{sufixo}", headers=h_outro), 404, "nao-encontrado")
        problema(getattr(cli, metodo)(f"{ANX}/nao-e-uuid{sufixo}", headers=h), 404, "nao-encontrado")

    assert cli.delete(f"{ANX}/{anexo['id']}", headers=h).status_code == 204
    problema(cli.get(f"{ANX}/{anexo['id']}", headers=h), 404)


def test_anexo_vinculado_aparece_no_detalhe_e_nao_pode_ser_excluido(cli, h):
    anexo = enviar(cli, h).json()
    detalhe = criar(cli, h, {**CORPO, "anexo_ids": [anexo["id"]]}).json()
    validar("SolicitacaoDetalhe", detalhe)
    assert detalhe["anexos"][0]["id"] == anexo["id"]
    assert detalhe["anexos"][0]["protocolo"] == detalhe["protocolo"]
    problema(cli.delete(f"{ANX}/{anexo['id']}", headers=h), 409, "conflito")


# ------------------------------------------------------------------ logs
def test_cpf_e_texto_livre_nunca_vao_ao_log(cli, h, registros_log):
    descricao = f"{DESCRICAO} Meu CPF fictício é {CPF_FICTICIO} e o segredo é jabuticaba."
    anexo = enviar(cli, h, f"cpf {CPF_FICTICIO}.pdf").json()
    criado = criar(
        cli, h, {**CORPO, "descricao": descricao, "campos": {"obs": "jabuticaba"}, "anexo_ids": [anexo["id"]]}
    )
    assert criado.status_code == 201
    cli.get(f"{SOL}/{criado.json()['protocolo']}", headers=h)
    cli.get(SOL, headers=h)
    for texto in (registros_log.texto_bruto(), registros_log.texto_json()):
        for proibido in (CPF_FICTICIO, "99998224799", "jabuticaba", "licença para capacitação", "cpf_"):
            assert proibido not in texto
    mensagens = registros_log.mensagens()
    assert "solicitacao_criada" in mensagens and "anexo_recebido" in mensagens
    assert json.loads(registros_log.texto_json().splitlines()[0])  # linhas JSON válidas


def test_operacoes_da_issue_estao_publicadas():
    """As rotas desta issue usam os operationId do contrato (a conformidade de RBAC confere o resto)."""
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste"}))
    ids = {op["operationId"] for item in app.openapi()["paths"].values() for op in item.values()}
    esperadas = {
        "solicitacoes_criar",
        "solicitacoes_listar_minhas",
        "solicitacoes_obter",
        "anexos_enviar",
        "anexos_obter",
        "anexos_excluir",
        "anexos_baixar",
    }
    assert esperadas <= ids


# ------------------------------------------------------------------ correções da revisão (#28)
def test_descricao_minima_igual_ao_min_length_do_contrato():
    from seplag_ia.dominio.solicitacoes import DESCRICAO_MINIMA_CARACTERES

    esquema = CONTRATO["components"]["schemas"]["SolicitacaoEntrada"]["properties"]["descricao"]
    assert esquema["minLength"] == DESCRICAO_MINIMA_CARACTERES


@pytest.mark.parametrize("descricao", ["a" * 20, " " * 15 + "curta", "  " + "x" * 18])
def test_descricao_conta_como_o_contrato_sem_strip(cli, h, descricao):
    assert criar(cli, h, {**CORPO, "descricao": descricao}).status_code == 201


def test_campos_no_limite_passam(cli, h):
    campos = {f"{i:02d}" + "c" * 62: "x" * 1000 for i in range(50)}
    resp = criar(cli, h, {**CORPO, "campos": campos})
    assert resp.status_code == 201, resp.text
    assert resp.json()["campos"] == campos
