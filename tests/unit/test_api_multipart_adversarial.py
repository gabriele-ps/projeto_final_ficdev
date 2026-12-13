"""Issue #28 / RF02, RNF-SEG-07: o leitor multipart próprio contra entradas hostis (QA).

Sem rede nem banco. Cada caso documenta o que o parser faz com uma entrada que um cliente mal
intencionado (ou só mal escrito) poderia mandar.
"""

import asyncio
import io
import time
import zipfile
from uuid import uuid4

import pytest
from apoio_auth import entrar_como, servico_teste
from fastapi.testclient import TestClient

from seplag_ia.api.main import PREFIXO_V1, criar_app
from seplag_ia.api.multipart import (
    FOLGA_MULTIPART,
    MAXIMO_CABECALHO_PARTE,
    MAXIMO_PARTES,
    TETO_CORPO,
    extrair_arquivo,
    ler_corpo_limitado,
)
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.erros import ArquivoGrandeDemais, DadosInvalidos, RequisicaoInvalida
from seplag_ia.core.seguranca.cifragem import CifradorDeTeste
from seplag_ia.dominio.anexos import LIMITE_BYTES, sanear_nome
from seplag_ia.dominio.catalogo import carregar_catalogo
from seplag_ia.dominio.solicitacoes import ServicoSolicitacoes
from seplag_ia.dominio.solicitacoes_memoria import PersistenciaSolicitacoesEmMemoria

ANX = PREFIXO_V1 + "/anexos"
CT = "multipart/form-data; boundary=b"
PDF = b"%PDF-1.7\n% ficticio\n"


def parte(nome: str, filename: str | None, conteudo: bytes, extra: bytes = b"") -> bytes:
    disposicao = b'Content-Disposition: form-data; name="' + nome.encode() + b'"'
    if filename is not None:
        disposicao += b'; filename="' + filename.encode("utf-8", "surrogateescape") + b'"'
    return b"--b\r\n" + disposicao + b"\r\n" + extra + b"\r\n" + conteudo + b"\r\n"


def corpo(*partes: bytes) -> bytes:
    return b"".join(partes) + b"--b--\r\n"


async def _async_pedacos(pedacos):
    for p in pedacos:
        yield p


def ler(pedacos, declarado=None, teto=TETO_CORPO):
    return asyncio.run(ler_corpo_limitado(_async_pedacos(pedacos), declarado, teto))


@pytest.fixture
def cli():
    auth = servico_teste()
    persistencia = PersistenciaSolicitacoesEmMemoria()
    svc = ServicoSolicitacoes(persistencia, persistencia.anexos(), carregar_catalogo(), CifradorDeTeste())
    app = criar_app(carregar_configuracao({"AMBIENTE": "teste"}), autenticacao=auth, servico_solicitacoes=svc)
    _, token = entrar_como(auth, ["solicitante"])
    c = TestClient(app)
    c.headers.update({"Authorization": f"Bearer {token}"})
    return c


# ------------------------------------------------------------------ Content-Type e boundary
@pytest.mark.parametrize(
    "content_type",
    [
        None,
        "",
        "multipart/form-data",
        "multipart/form-data; boundary=",
        'multipart/form-data; boundary=""',
        "multipart/form-data; boundary=" + "a" * 71,
        "multipart/mixed; boundary=b",
        "application/json",
        "multipart/form-data; boundary=ç",
    ],
)
def test_boundary_ausente_vazio_enorme_ou_tipo_errado_e_400(content_type):
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(corpo(parte("arquivo", "a.pdf", PDF)), content_type)


def test_boundary_de_70_caracteres_e_aceito():
    b = "x" * 70
    cru = f'--{b}\r\nContent-Disposition: form-data; name="arquivo"; filename="a.pdf"\r\n\r\n'.encode()
    cru += PDF + f"\r\n--{b}--\r\n".encode()
    assert extrair_arquivo(cru, f"multipart/form-data; boundary={b}") == ("a.pdf", PDF)


def test_boundary_duplicado_no_cabecalho_usa_so_o_primeiro():
    """Dois ``boundary=`` no Content-Type: vale um só, e o corpo precisa usá-lo."""
    ct = "multipart/form-data; boundary=b; boundary=outro"
    assert extrair_arquivo(corpo(parte("arquivo", "a.pdf", PDF)), ct)[1] == PDF
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(
            corpo(parte("arquivo", "a.pdf", PDF)), "multipart/form-data; boundary=outro; boundary=b"
        )


def test_boundary_com_aspas_e_tipo_em_maiusculas():
    assert (
        extrair_arquivo(corpo(parte("arquivo", "a.pdf", PDF)), 'MULTIPART/FORM-DATA; BOUNDARY="b"')[1] == PDF
    )


def test_delimitador_que_aparece_dentro_do_conteudo_encerra_a_parte_como_manda_a_rfc():
    """O conteúdo não pode conter CRLF--boundary; quem o põe lá só trunca o próprio arquivo."""
    cru = corpo(parte("arquivo", "a.pdf", b'ABC\r\n--b\r\nContent-Disposition: form-data; name="x"\r\n\r\nD'))
    assert extrair_arquivo(cru, CT) == ("a.pdf", b"ABC")


# ------------------------------------------------------------------ estrutura das partes
def test_parte_sem_content_disposition_e_400():
    cru = b"--b\r\nContent-Type: application/pdf\r\n\r\n" + PDF + b"\r\n--b--\r\n"
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(cru, CT)


def test_parte_com_disposicao_attachment_e_400():
    cru = (
        b'--b\r\nContent-Disposition: attachment; name="arquivo"; filename="a.pdf"\r\n\r\n'
        + PDF
        + b"\r\n--b--\r\n"
    )
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(cru, CT)


def test_parte_boa_depois_de_parte_sem_disposicao_tambem_e_400():
    cru = b"--b\r\nX-Qualquer: 1\r\n\r\nlixo\r\n" + parte("arquivo", "a.pdf", PDF) + b"--b--\r\n"
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(cru, CT)


@pytest.mark.parametrize(
    "cru",
    [
        b"",
        b"--b--",
        b"--b\r\n",
        b'--b\r\nContent-Disposition: form-data; name="arquivo"\r\n\r\nsem fecho',
        b'--b\r\nContent-Disposition: form-data; name="arquivo"\r\n\r\nx\r\n--b',  # sem o "--" final
        b"\r\n\r\n\r\n",
    ],
)
def test_corpo_truncado_ou_sem_fecho_e_400(cru):
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(cru, CT)


def test_preambulo_e_epilogo_sao_ignorados():
    cru = b"isto e um preambulo\r\n" + corpo(parte("arquivo", "a.pdf", PDF)) + b"epilogo qualquer"
    assert extrair_arquivo(cru, CT) == ("a.pdf", PDF)


def test_campo_arquivo_ausente_e_422_com_campo():
    with pytest.raises(DadosInvalidos) as exc:
        extrair_arquivo(corpo(parte("outro", "a.pdf", PDF), parte("texto", None, b"x")), CT)
    assert exc.value.extensoes["erros"] == [{"campo": "arquivo", "mensagem": "Campo obrigatório."}]


def test_varios_campos_o_arquivo_e_achado_no_meio():
    cru = corpo(parte("a", None, b"1"), parte("arquivo", "x.pdf", PDF), parte("z", None, b"2"))
    assert extrair_arquivo(cru, CT) == ("x.pdf", PDF)


def test_dois_arquivos_no_campo_arquivo_sao_recusados():
    """Nada de escolher um em silêncio: o contrato é um arquivo por envio."""
    cru = corpo(parte("arquivo", "a.pdf", PDF), parte("arquivo", "b.pdf", PDF + b"2"))
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(cru, CT)


def test_parte_vazia_chega_vazia_e_a_validacao_decide():
    assert extrair_arquivo(corpo(parte("arquivo", "a.pdf", b"")), CT) == ("a.pdf", b"")


# ------------------------------------------------------------------ filename hostil
@pytest.mark.parametrize(
    "filename",
    [
        "../../etc/passwd.pdf",
        "..\\..\\windows\\x.pdf",
        "/etc/shadow.pdf",
        "C:\\boot.ini.pdf",
        "a\x00.pdf",
        "a.pdf\x00.exe",
        "%00.pdf",
        "con.pdf",
        "a\u202egpj.pdf",  # inversão de texto (RLO)
        "ｆｕｌｌ.pdf",
        "😀.pdf",
        "a" * 3500 + ".pdf",
        "." * 300,
        ".pdf",
        "...",
        " ",
    ],
)
def test_filename_hostil_sempre_vira_nome_seguro(filename):
    nome, _ = extrair_arquivo(corpo(parte("arquivo", filename, PDF)), CT)
    seguro = sanear_nome(nome)
    assert seguro and len(seguro) <= 120
    assert all(c.isalnum() or c in "._ -" for c in seguro) and seguro.isascii()
    assert "/" not in seguro and "\\" not in seguro and ".." not in seguro
    assert not seguro.startswith((".", " ", "-"))


def test_filename_com_crlf_nao_injeta_cabecalho_na_parte_nem_no_download(cli):
    """CRLF dentro do filename não cria cabeçalho, e o download não reflete CRLF."""
    cru = (
        b'--b\r\nContent-Disposition: form-data; name="arquivo"; '
        b'filename="a\r\nX-Injetado: 1\r\n.pdf"\r\n\r\n' + PDF + b"\r\n--b--\r\n"
    )
    resp = cli.post(ANX, headers={"Content-Type": CT}, content=cru)
    assert resp.status_code in (201, 400, 422)
    if resp.status_code == 201:
        baixado = cli.get(f"{ANX}/{resp.json()['id']}/conteudo")
        disposicao = baixado.headers["content-disposition"]
        assert "\r" not in disposicao and "\n" not in disposicao
        assert "x-injetado" not in baixado.headers


def test_filename_pela_api_com_nul_e_traversal_chega_saneado(cli):
    for original, esperado in (
        ("../../a\x00b.pdf", "a_b.pdf"),
        ("..\\..\\x.pdf", "x.pdf"),
        ("relatório\u202e.pdf", "relatorio.pdf"),
    ):
        conteudo = PDF + original.encode("utf-8")  # um arquivo diferente por caso
        cru = corpo(parte("arquivo", original, conteudo))
        resp = cli.post(ANX, headers={"Content-Type": CT}, content=cru)
        assert resp.status_code == 201, resp.text
        assert resp.json()["nome_arquivo"] == esperado
        baixado = cli.get(f"{ANX}/{resp.json()['id']}/conteudo")
        assert baixado.headers["content-disposition"] == f'attachment; filename="{esperado}"'


def test_filename_em_utf8_invalido_nao_derruba_o_parser():
    cru = b'--b\r\nContent-Disposition: form-data; name="arquivo"; filename="\xff\xfe.pdf"\r\n\r\n' + PDF
    cru += b"\r\n--b--\r\n"
    nome, conteudo = extrair_arquivo(cru, CT)
    assert conteudo == PDF and sanear_nome(nome).endswith(".pdf")


def test_filename_ausente_e_nome_vazio():
    assert extrair_arquivo(corpo(parte("arquivo", None, PDF)), CT) == ("", PDF)


def test_cabecalho_da_parte_gigante_e_400_sem_parsear():
    extra = b"X-Lixo: " + b"a" * 60_000 + b"\r\n"
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(corpo(parte("arquivo", "a.pdf", PDF, extra)), CT)


# ------------------------------------------------------------------ leitura em fluxo e teto
def test_leitura_para_de_consumir_o_fluxo_ao_passar_do_teto():
    consumidos = []

    def pedacos():
        while True:
            consumidos.append(1)
            yield b"0" * 65536

    with pytest.raises(ArquivoGrandeDemais):
        ler(pedacos())
    # não leu o fluxo inteiro: no máximo o teto mais um pedaço
    assert len(consumidos) * 65536 <= TETO_CORPO + 65536


def test_corpo_no_teto_exato_passa_e_um_byte_a_mais_nao():
    assert len(ler([b"0" * TETO_CORPO])) == TETO_CORPO
    with pytest.raises(ArquivoGrandeDemais):
        ler([b"0" * (TETO_CORPO + 1)])


def test_arquivo_de_4_mb_exatos_cabe_no_teto_com_a_moldura_multipart():
    cru = corpo(parte("arquivo", "a.pdf", PDF + b"0" * (LIMITE_BYTES - len(PDF))))
    assert len(cru) <= TETO_CORPO
    assert TETO_CORPO == LIMITE_BYTES + FOLGA_MULTIPART


@pytest.mark.parametrize("declarado", [str(TETO_CORPO + 1), "99999999999999999999", f" {TETO_CORPO + 1} "])
def test_content_length_acima_do_teto_recusa_sem_ler_nada(declarado):
    consumidos = []

    def pedacos():
        consumidos.append(1)
        yield b"x"

    with pytest.raises(ArquivoGrandeDemais):
        ler(pedacos(), declarado)
    assert consumidos == []


@pytest.mark.parametrize("declarado", ["²", "①", "-5", "1e3", "abc", "", " ", "0x10", "１２３", "12.5", None])
def test_content_length_estranho_nao_derruba_e_o_fluxo_decide(declarado):
    """Valores não numéricos (inclusive dígitos Unicode como ``²``) são ignorados, sem erro 500."""
    assert ler([b"abc"], declarado) == b"abc"


def test_content_length_mentiroso_para_menos_nao_burla_o_teto(cli):
    """Cabeçalho diz 10 bytes; o corpo real passa do teto: o fluxo é medido, não o cabeçalho."""

    def pedacos():
        for _ in range(TETO_CORPO // 65536 + 2):
            yield b"0" * 65536

    resp = cli.post(ANX, headers={"Content-Type": CT, "Content-Length": "10"}, content=pedacos())
    assert resp.status_code == 413
    assert resp.json()["type"].endswith("/muito-grande")


def test_content_length_com_unicode_pela_api_nao_e_500(cli):
    resp = cli.post(
        ANX,
        headers={"Content-Type": CT, "Content-Length": "²".encode("latin-1")},
        content=corpo(parte("arquivo", "a.pdf", PDF)),
    )
    assert resp.status_code != 500


def test_corpo_vazio_pela_api_e_400(cli):
    resp = cli.post(ANX, headers={"Content-Type": CT}, content=b"")
    assert resp.status_code == 400
    assert resp.json()["type"].endswith("/requisicao-invalida")


def test_dois_arquivos_pela_api_sao_400_e_nada_e_guardado(cli):
    cru = corpo(parte("arquivo", "a.pdf", PDF), parte("arquivo", "b.pdf", PDF + b"2"))
    resp = cli.post(ANX, headers={"Content-Type": CT}, content=cru)
    assert resp.status_code == 400


def test_erro_do_multipart_nao_ecoa_o_corpo_nem_o_nome(cli):
    segredo = "jabuticaba-" + uuid4().hex
    cru = f'--b\r\nContent-Disposition: attachment; name="arquivo"; filename="{segredo}.pdf"\r\n\r\n'.encode()
    resp = cli.post(ANX, headers={"Content-Type": CT}, content=cru + b"x\r\n--b--\r\n")
    assert resp.status_code == 400
    assert segredo not in resp.text


def test_zip_bomb_dentro_do_envio_nao_e_descompactada(cli, monkeypatch):
    """Um DOCX de 1 MB que expande para ~200 MB passa a validação sem ser aberto."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("[Content_Types].xml", "<x/>")
        z.writestr("word/document.xml", "<x/>")
        z.writestr("bomba.bin", b"\0" * (200 * 1024 * 1024))
    bomba = buffer.getvalue()
    assert len(bomba) < LIMITE_BYTES

    def proibido(*args, **kwargs):
        raise AssertionError("o validador não pode ler o conteúdo das entradas do ZIP")

    monkeypatch.setattr(zipfile.ZipFile, "read", proibido)
    monkeypatch.setattr(zipfile.ZipFile, "open", proibido)
    monkeypatch.setattr(zipfile.ZipFile, "extract", proibido)
    resp = cli.post(ANX, headers={"Content-Type": CT}, content=corpo(parte("arquivo", "bomba.docx", bomba)))
    assert resp.status_code == 201, resp.text
    assert resp.json()["tipo"].endswith("wordprocessingml.document")


# ------------------------------------------------------------------ correções da revisão (#28)
def _rapido(funcao, *args) -> float:
    inicio = time.perf_counter()
    with pytest.raises(RequisicaoInvalida):
        funcao(*args)
    return time.perf_counter() - inicio


def test_cabecalho_da_parte_com_20_mil_parametros_e_400_rapido():
    params = b"".join(b"; p%d=v" % i for i in range(20_000))
    cru = b'--b\r\nContent-Disposition: form-data; name="arquivo"' + params + b"\r\n\r\n" + PDF
    assert _rapido(extrair_arquivo, cru + b"\r\n--b--\r\n", CT) < 0.5


def test_content_type_com_20_mil_parametros_e_400_rapido():
    ct = CT + "".join(f"; p{i}=v" for i in range(20_000))
    assert _rapido(extrair_arquivo, corpo(parte("arquivo", "a.pdf", PDF)), ct) < 0.5


def test_corpo_com_mil_partes_e_400_rapido():
    cru = corpo(*(parte(f"c{i}", None, b"x") for i in range(1000)))
    assert _rapido(extrair_arquivo, cru, CT) < 0.5


def test_limite_de_partes_e_de_cabecalhos():
    no_limite = corpo(
        *(parte(f"c{i}", None, b"x") for i in range(MAXIMO_PARTES - 1)), parte("arquivo", "a.pdf", PDF)
    )
    assert extrair_arquivo(no_limite, CT) == ("a.pdf", PDF)
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(
            corpo(
                *(parte(f"c{i}", None, b"x") for i in range(MAXIMO_PARTES)), parte("arquivo", "a.pdf", PDF)
            ),
            CT,
        )
    base = len(b'Content-Disposition: form-data; name="arquivo"; filename="a.pdf"\r\n')
    cabe = b"X-A: " + b"a" * (MAXIMO_CABECALHO_PARTE - base - 7) + b"\r\n"
    assert extrair_arquivo(corpo(parte("arquivo", "a.pdf", PDF, cabe)), CT)[1] == PDF
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(corpo(parte("arquivo", "a.pdf", PDF, cabe + b"X: 1\r\n")), CT)
    medio = b"X-A: " + b"a" * 3500 + b"\r\n"
    with pytest.raises(RequisicaoInvalida):  # 5 partes de ~3,5 KiB passam de 16 KiB no total
        extrair_arquivo(
            corpo(
                *(parte(f"c{i}", None, b"x", medio) for i in range(4)), parte("arquivo", "a.pdf", PDF, medio)
            ),
            CT,
        )


def test_padding_depois_do_boundary_e_aceito():
    cru = b'--b \t\r\nContent-Disposition: form-data; name="arquivo"; filename="a.pdf"\r\n\r\n' + PDF
    assert extrair_arquivo(cru + b"\r\n--b-- \r\n", CT) == ("a.pdf", PDF)


@pytest.mark.parametrize("linha", [b"--bXYZ", b"--b-x", b"--b_fim", b"--b\x00"])
def test_linha_do_conteudo_que_comeca_com_o_boundary_nao_corta_o_arquivo(linha):
    conteudo = b"inicio do arquivo\r\n" + linha + b" continua\r\nfim"
    _, extraido = extrair_arquivo(corpo(parte("arquivo", "a.csv", conteudo)), CT)
    assert extraido == conteudo


def test_upload_via_api_com_linha_parecida_com_o_boundary(cli):
    conteudo = "nome;cidade\r\n--limiteXYZ;Cuiabá\r\n".encode()
    cru = (
        b'--limite\r\nContent-Disposition: form-data; name="arquivo"; filename="a.csv"\r\n\r\n'
        + conteudo
        + b"\r\n--limite--\r\n"
    )
    resp = cli.post(
        f"{PREFIXO_V1}/anexos", content=cru, headers={"Content-Type": "multipart/form-data; boundary=limite"}
    )
    assert resp.status_code == 201, resp.text
    baixado = cli.get(f"{PREFIXO_V1}/anexos/{resp.json()['id']}/conteudo")
    assert baixado.content == conteudo


def test_csv_latin1_via_api_tem_mensagem_propria(cli):
    resp = cli.post(
        f"{PREFIXO_V1}/anexos",
        files={"arquivo": ("planilha.csv", "nome;cidade\nJoão;Cuiabá\n".encode("latin-1"), "text/csv")},
    )
    assert resp.status_code == 422
    assert resp.json()["type"].endswith("tipo-arquivo-nao-permitido")
    assert resp.json()["detail"] == "Salve o CSV como UTF-8 e envie de novo."


def test_upload_roda_parsing_e_validacao_no_threadpool(cli, monkeypatch):
    """Fora do event loop: no threadpool não há loop rodando na thread."""
    from seplag_ia.api import solicitacoes as rotas

    em_loop = {}
    original_extrair = rotas.extrair_arquivo
    original_enviar = ServicoSolicitacoes.enviar_anexo

    def _no_loop() -> bool:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return False
        return True

    def extrair(*args):
        em_loop["extrair"] = _no_loop()
        return original_extrair(*args)

    def enviar(self, *args):
        em_loop["enviar"] = _no_loop()
        return original_enviar(self, *args)

    monkeypatch.setattr(rotas, "extrair_arquivo", extrair)
    monkeypatch.setattr(ServicoSolicitacoes, "enviar_anexo", enviar)
    resp = cli.post(f"{PREFIXO_V1}/anexos", files={"arquivo": ("a.pdf", PDF, "application/pdf")})
    assert resp.status_code == 201
    assert em_loop == {"extrair": False, "enviar": False}


def test_fechamento_no_meio_seguido_de_outra_parte_e_400():
    cru = parte("c", None, b"x") + b"--b--\r\n" + parte("arquivo", "a.pdf", PDF) + b"--b--\r\n"
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(cru, CT)


@pytest.mark.parametrize(
    "segunda",
    [
        b'Content-Disposition: form-data; name="outro"\r\n',
        b'Content-Disposition: form-data; name="arquivo"; filename="b.pdf"\r\n',
        b'content-disposition: attachment; name="arquivo"\r\n',
    ],
)
def test_content_disposition_duplicado_na_parte_e_400(segunda):
    with pytest.raises(RequisicaoInvalida):
        extrair_arquivo(corpo(parte("arquivo", "a.pdf", PDF, segunda)), CT)
