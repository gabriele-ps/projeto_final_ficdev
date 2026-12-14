"""Testes unitários de scripts/migrate.py (sem banco)."""

import importlib.util
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("migrate", RAIZ / "scripts" / "migrate.py")
migrate = importlib.util.module_from_spec(_spec)
sys.modules["migrate"] = migrate
_spec.loader.exec_module(migrate)


def _grava(pasta: Path, nome: str, sql: str = "SELECT 1;") -> None:
    (pasta / nome).write_text(sql, encoding="utf-8")


def test_ordena_por_versao(tmp_path):
    _grava(tmp_path, "V202601010002__dados_b.sql")
    _grava(tmp_path, "V202601010001__nucleo_a.sql")
    _grava(tmp_path, "V202512312359__ia_c.sql")
    versoes = [m.versao for m in migrate.listar_migracoes(tmp_path)]
    assert versoes == ["202512312359", "202601010001", "202601010002"]


@pytest.mark.parametrize(
    "nome",
    [
        "V1__nucleo_a.sql",  # versão curta
        "202601010001__nucleo_a.sql",  # sem V
        "V202601010001_nucleo_a.sql",  # um underscore só
        "V202601010001__a.sql",  # sem descrição
        "V202601010001__Nucleo_a.sql",  # maiúscula
        "V202601010001__nucleo_açao.sql",  # acento
    ],
)
def test_rejeita_nome_invalido(tmp_path, nome):
    _grava(tmp_path, nome)
    with pytest.raises(migrate.ErroMigracao, match="nome inválido"):
        migrate.listar_migracoes(tmp_path)


def test_rejeita_versao_duplicada(tmp_path):
    _grava(tmp_path, "V202601010001__nucleo_a.sql")
    _grava(tmp_path, "V202601010001__dados_b.sql")
    with pytest.raises(migrate.ErroMigracao, match="duplicada"):
        migrate.listar_migracoes(tmp_path)


def test_rejeita_arquivo_vazio_e_pasta_inexistente(tmp_path):
    _grava(tmp_path, "V202601010001__nucleo_a.sql", "  \n")
    with pytest.raises(migrate.ErroMigracao, match="vazia"):
        migrate.listar_migracoes(tmp_path)
    with pytest.raises(migrate.ErroMigracao, match="não encontrada"):
        migrate.listar_migracoes(tmp_path / "nao_existe")


def test_ignora_arquivos_que_nao_sao_sql(tmp_path):
    (tmp_path / "README.md").write_text("x", encoding="utf-8")
    assert migrate.listar_migracoes(tmp_path) == []


def test_checksum_estavel_e_ignora_quebra_de_linha():
    assert migrate.calcular_checksum("a\nb\n") == migrate.calcular_checksum("a\r\nb\r\n")
    assert migrate.calcular_checksum("a") != migrate.calcular_checksum("b")
    assert len(migrate.calcular_checksum("a")) == 64


URLS_COM_SEGREDO = [
    ("postgresql+psycopg://seplag:s3nh4-secreta@localhost:5432/seplag", "s3nh4-secreta"),
    ("postgresql://seplag@localhost/seplag?password=QueryPass9", "QueryPass9"),
    ("postgresql://:SemUsuario7@localhost/seplag", "SemUsuario7"),
    ("host=localhost dbname=seplag password=DsnPass5", "DsnPass5"),
    ("host=localhost dbname=seplag password='com espaco 4'", "com espaco 4"),
    ("postgresql://u:s3g@r3d0@localhost/db", "s3g@r3d0"),
    ("postgresql://u:p%40ss%2Fw0rd@localhost/db", "p@ss/w0rd"),
]


@pytest.mark.parametrize(("url", "segredo"), URLS_COM_SEGREDO)
def test_mascarar_texto_remove_senha_em_todas_as_formas(url, segredo):
    erro = f'connection failed: could not connect using "{url}" password is {segredo}'
    mascarado = migrate.mascarar_texto(erro, url)
    assert segredo not in mascarado
    assert "***" in mascarado


@pytest.mark.parametrize(("url", "segredo"), URLS_COM_SEGREDO)
def test_descrever_destino_nao_vaza_nada_sensivel(url, segredo):
    destino = migrate.descrever_destino(url)
    texto = str(destino)
    assert segredo not in texto
    assert "s3g" not in texto
    assert set(destino) <= {"host", "port", "dbname", "destino"}


def test_descrever_destino_traz_host_porta_e_banco():
    url = "postgresql+psycopg://seplag:segredo@localhost:5433/seplag_test"
    assert migrate.descrever_destino(url) == {"host": "localhost", "port": "5433", "dbname": "seplag_test"}


def test_descrever_destino_url_ilegivel_nao_ecoa_conteudo():
    assert migrate.descrever_destino("lixo://:segredo@") == {"destino": "url inválida"}


def test_normaliza_prefixo_sqlalchemy():
    assert migrate.normalizar_url("postgresql+psycopg://u:p@h/d") == "postgresql://u:p@h/d"
    assert migrate.normalizar_url("postgresql://u:p@h/d") == "postgresql://u:p@h/d"


def test_planejar_pendentes_divergentes_e_ordem(tmp_path):
    _grava(tmp_path, "V202601010001__nucleo_a.sql", "A")
    _grava(tmp_path, "V202601010002__nucleo_b.sql", "B")
    _grava(tmp_path, "V202601010003__nucleo_c.sql", "C")
    ms = migrate.listar_migracoes(tmp_path)
    registradas = {
        "202601010001": ms[0].checksum,
        "202601010003": "checksum-antigo",
        "202512010000": "sem-arquivo",
    }
    plano = migrate.planejar(ms, registradas)
    assert [m.versao for m in plano.pendentes] == ["202601010002"]
    assert plano.divergentes == ["202601010003"]
    assert plano.sem_arquivo == ["202512010000"]
    assert plano.fora_de_ordem == ["202601010002"]


def test_migracao_do_repositorio_e_valida():
    nomes = [m.arquivo for m in migrate.listar_migracoes(RAIZ / "db" / "migrations")]
    assert "V202612121200__nucleo_extensoes.sql" in nomes


def test_checksum_de_arquivo_crlf_e_igual_ao_lf(tmp_path):
    lf, crlf = tmp_path / "lf", tmp_path / "crlf"
    lf.mkdir()
    crlf.mkdir()
    (lf / "V202601010001__nucleo_a.sql").write_bytes(b"CREATE TABLE t (id int);\nSELECT 1;\n")
    (crlf / "V202601010001__nucleo_a.sql").write_bytes(b"CREATE TABLE t (id int);\r\nSELECT 1;\r\n")
    assert migrate.listar_migracoes(lf)[0].checksum == migrate.listar_migracoes(crlf)[0].checksum


def test_checksum_muda_com_conteudo_diferente_mesmo_com_espacos():
    assert migrate.calcular_checksum("SELECT 1;") != migrate.calcular_checksum("SELECT  1;")


def test_main_sem_database_url_sai_com_2_e_mensagem(monkeypatch, capsys):
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert migrate.main([]) == 2
    assert "DATABASE_URL não definida" in capsys.readouterr().out


def test_main_conexao_recusada_sai_com_2_sem_vazar_senha(monkeypatch, capsys):
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://seplag:SenhaSecreta123@127.0.0.1:1/x")
    assert migrate.main([]) == 2
    saida = capsys.readouterr().out
    assert "SenhaSecreta123" not in saida
    assert "seplag:" not in saida  # nem usuário:senha nem a URL
    assert "127.0.0.1" in saida


def test_main_erro_de_validacao_sai_com_1(monkeypatch, tmp_path, capsys):
    class ConexaoFalsa:
        def close(self) -> None:
            pass

    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/d")
    monkeypatch.setattr(migrate, "conectar", lambda url: ConexaoFalsa())
    _grava(tmp_path, "nome_ruim.sql")
    assert migrate.main(["--pasta", str(tmp_path)]) == 1
    assert "nome inválido" in capsys.readouterr().out


def test_planejar_sem_nada_aplicado_tudo_pendente():
    ms = [migrate.Migracao("202601010001", "V202601010001__nucleo_a.sql", "A", "x")]
    plano = migrate.planejar(ms, {})
    assert plano.pendentes == ms
    assert not (plano.divergentes or plano.sem_arquivo or plano.fora_de_ordem)


# --- controle de transação nas migrações ---


@pytest.mark.parametrize(
    "sql",
    [
        "BEGIN;\nCREATE TABLE t (id int);\nCOMMIT;",
        "begin; select 1;",
        "CREATE TABLE t (id int);\nCOMMIT;",
        "SELECT 1; ROLLBACK;",
        "START   TRANSACTION; SELECT 1;",
        "BEGIN ISOLATION LEVEL SERIALIZABLE; SELECT 1;",
    ],
)
def test_rejeita_controle_de_transacao(tmp_path, sql):
    _grava(tmp_path, "V202601010001__nucleo_a.sql", sql)
    with pytest.raises(migrate.ErroMigracao, match="controla a transação"):
        migrate.listar_migracoes(tmp_path)


@pytest.mark.parametrize(
    "sql",
    [
        "-- BEGIN;\nSELECT 1;",
        "/* COMMIT; */ SELECT 1;",
        "SELECT 'BEGIN; COMMIT;';",
        'CREATE TABLE "commit" (id int);',
        "CREATE FUNCTION f() RETURNS void LANGUAGE plpgsql AS $$\nBEGIN\n  PERFORM 1;\nEND;\n$$;",
        "CREATE FUNCTION g() RETURNS void LANGUAGE plpgsql AS $corpo$ BEGIN NULL; END; $corpo$;",
        "CREATE TABLE begin_log (id int);",
    ],
)
def test_aceita_falsos_positivos_de_transacao(tmp_path, sql):
    _grava(tmp_path, "V202601010001__nucleo_a.sql", sql)
    assert len(migrate.listar_migracoes(tmp_path)) == 1


# --- nome do arquivo ---


@pytest.mark.parametrize("squad", ["nucleo", "dados", "ia", "experiencia"])
def test_aceita_os_quatro_squads(tmp_path, squad):
    _grava(tmp_path, f"V202601010001__{squad}_a.sql")
    assert len(migrate.listar_migracoes(tmp_path)) == 1


@pytest.mark.parametrize(
    "nome",
    [
        "V202601010001__geral_a.sql",  # squad desconhecido
        "V202613010001__nucleo_a.sql",  # mês 13
        "V202601320001__nucleo_a.sql",  # dia 32
        "V202601012460__nucleo_a.sql",  # hora/minuto inválidos
        "V202601010001__nucleo_a.SQL",  # extensão em maiúsculas
    ],
)
def test_rejeita_squad_data_e_extensao_invalidos(tmp_path, nome):
    _grava(tmp_path, nome)
    with pytest.raises(migrate.ErroMigracao, match="nome inválido"):
        migrate.listar_migracoes(tmp_path)


# --- lock, unlock e dry-run sem banco (conexão falsa) ---


class _Cur:
    def __init__(self, linhas):
        self.linhas = linhas

    def fetchone(self):
        return self.linhas[0] if self.linhas else None

    def fetchall(self):
        return self.linhas


class ConexaoFalsa:
    def __init__(self, locks=(True,), unlock_falha=False, registradas=(), tabela_existe=False):
        self.locks = list(locks)
        self.unlock_falha = unlock_falha
        self.registradas = list(registradas)
        self.tabela_existe = tabela_existe
        self.closed = False
        self.sqls: list[str] = []

    def close(self):
        self.closed = True

    def execute(self, sql, params=None):
        self.sqls.append(sql)
        if "pg_try_advisory_lock" in sql:
            return _Cur([(self.locks.pop(0) if len(self.locks) > 1 else self.locks[0],)])
        if "pg_advisory_unlock" in sql:
            if self.unlock_falha:
                raise migrate.psycopg.OperationalError("conexão caiu")
            return _Cur([(True,)])
        if "to_regclass" in sql:
            return _Cur([("schema_migracoes" if self.tabela_existe else None,)])
        if sql.lstrip().startswith("SELECT versao"):
            return _Cur(self.registradas)
        return _Cur([])


def test_lock_ocupado_estoura_timeout_com_erro_claro_e_nao_solta_o_que_nao_tem(tmp_path, capsys):
    _grava(tmp_path, "V202601010001__nucleo_a.sql")
    conn = ConexaoFalsa(locks=(False,))
    with pytest.raises(migrate.ErroMigracao, match="lock de migração ocupado"):
        migrate.executar(conn, tmp_path, lock_timeout=0.05, lock_intervalo=0.01)
    assert "aguardando lock" in capsys.readouterr().out
    assert not any("pg_advisory_unlock" in s for s in conn.sqls)


def test_lock_liberado_durante_a_espera_segue_o_fluxo(tmp_path):
    _grava(tmp_path, "V202601010001__nucleo_a.sql")
    conn = ConexaoFalsa(locks=(False, False, True))
    assert migrate.executar(conn, tmp_path, dry_run=True, lock_timeout=5, lock_intervalo=0.001) == 0


def test_falha_no_unlock_nao_mascara_o_erro_original(tmp_path):
    _grava(tmp_path, "V202601010001__nucleo_a.sql", "SELECT 1;")
    conn = ConexaoFalsa(unlock_falha=True, registradas=[("202601010001", "checksum-antigo")])
    with pytest.raises(migrate.ErroMigracao, match="checksum alterado"):
        migrate.executar(conn, tmp_path)


def test_conexao_fechada_pula_o_unlock(tmp_path):
    _grava(tmp_path, "V202601010001__nucleo_a.sql", "SELECT 1;")
    conn = ConexaoFalsa(registradas=[("202601010001", "x")])
    conn.closed = False
    with pytest.raises(migrate.ErroMigracao):
        migrate.executar(conn, tmp_path)
    conn2 = ConexaoFalsa(registradas=[("202601010001", "x")])
    original = conn2.execute

    def fecha_depois(sql, params=None):
        resultado = original(sql, params)
        if sql.lstrip().startswith("SELECT versao"):
            conn2.closed = True
        return resultado

    conn2.execute = fecha_depois
    with pytest.raises(migrate.ErroMigracao):
        migrate.executar(conn2, tmp_path)
    assert not any("pg_advisory_unlock" in s for s in conn2.sqls)


@pytest.mark.parametrize("flag", ["dry_run", "somente_status"])
def test_dry_run_e_status_nao_criam_a_tabela_de_controle(tmp_path, flag):
    _grava(tmp_path, "V202601010001__nucleo_a.sql")
    conn = ConexaoFalsa()
    assert migrate.executar(conn, tmp_path, **{flag: True}) == 0
    assert not any("CREATE TABLE" in s for s in conn.sqls)


def test_aplicar_cria_a_tabela_de_controle(tmp_path):
    conn = ConexaoFalsa()
    assert migrate.executar(conn, tmp_path) == 0  # pasta vazia: só cria a tabela
    assert any("CREATE TABLE IF NOT EXISTS" in s for s in conn.sqls)


# --- main: erros do banco e aviso do pooler ---


def test_main_erro_do_psycopg_sai_com_1_sem_traceback_e_sem_senha(monkeypatch, tmp_path, capsys):
    class ConexaoQueFalha:
        closed = False

        def execute(self, sql, params=None):
            raise migrate.psycopg.errors.InsufficientPrivilege("sem permissão, senha=Senh4Vaz4da")

        def close(self):
            pass

    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:Senh4Vaz4da@localhost/d")
    monkeypatch.setattr(migrate, "conectar", lambda url: ConexaoQueFalha())
    assert migrate.main(["--pasta", str(tmp_path)]) == 1
    saida = capsys.readouterr().out
    assert '"evento": "erro"' in saida
    assert "Senh4Vaz4da" not in saida
    assert "Traceback" not in saida


def test_main_avisa_quando_o_host_e_pooler(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@ep-x-pooler.neon.tech/d")
    monkeypatch.setattr(migrate, "conectar", lambda url: ConexaoFalsa())
    assert migrate.main(["--pasta", str(tmp_path), "--dry-run"]) == 0
    saida = capsys.readouterr().out
    assert '"evento": "aviso"' in saida
    assert "-pooler" in saida
    assert ":p@" not in saida


def test_conectar_usa_timeout_configuravel(monkeypatch):
    capturado = {}

    def falso(url, **kw):
        capturado.update(kw)
        raise migrate.psycopg.OperationalError("falhou")

    monkeypatch.setattr(migrate.psycopg, "connect", falso)
    with pytest.raises(ConnectionError):
        migrate.conectar("postgresql://u:p@h/d")
    assert capturado["connect_timeout"] == 30
    monkeypatch.setenv("MIGRATE_CONNECT_TIMEOUT", "45")
    with pytest.raises(ConnectionError):
        migrate.conectar("postgresql://u:p@h/d")
    assert capturado["connect_timeout"] == 45


# --- URL malformada: senha com caracteres especiais sem percent-encoding -----------------------------
SENHAS_AMBIGUAS = ["pa/ss", "p@ss", "pa?ss", "pa#ss", "p@s/s"]


def _pedacos(senha: str) -> set[str]:
    """Todos os trechos da senha com 2+ caracteres."""
    return {senha[i:j] for i in range(len(senha)) for j in range(i + 2, len(senha) + 1)}


@pytest.mark.parametrize("senha", SENHAS_AMBIGUAS)
def test_url_malformada_nao_vaza_nenhum_pedaco_da_senha(senha, monkeypatch, capsys):
    """Usa a mensagem REAL do libpq: a validação tem de barrar antes de qualquer conexão."""
    url = f"postgresql://usr:{senha}@127.0.0.1:5999/bd"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    assert migrate.main(["--dry-run"]) == 2
    saida = capsys.readouterr().out
    assert "DATABASE_URL malformada" in saida
    assert senha not in saida
    for pedaco in _pedacos(senha):
        assert pedaco not in saida
    assert "usr" not in saida
    assert migrate.descrever_destino(url) == {"destino": "url inválida"}


@pytest.mark.parametrize("senha", SENHAS_AMBIGUAS)
def test_mensagem_real_do_libpq_mascarada_sem_pedacos(senha):
    """Mesmo se a validação fosse contornada, a mensagem real do libpq sai sem a senha e sem pedaços."""
    url = f"postgresql://usr:{senha}@127.0.0.1:5999/bd"
    with pytest.raises(migrate.psycopg.Error) as info:
        migrate.psycopg.connect(migrate.normalizar_url(url), connect_timeout=2)
    mascarado = migrate.mascarar_texto(str(info.value), url)
    assert senha not in mascarado


def test_urls_validas_nao_sao_malformadas():
    assert not migrate.url_malformada("postgresql://u:p%40ss%2Fx@127.0.0.1:5999/bd")
    assert not migrate.url_malformada("postgresql+psycopg://u:p@h1:1,h2:2/bd?sslmode=require")
    assert not migrate.url_malformada("postgresql://localhost/bd")
    assert not migrate.url_malformada("host=localhost port=5432 dbname=x password='a b'")


def test_porta_nao_numerica_e_malformada():
    assert migrate.url_malformada("postgresql://u:p@h:abc/bd")


def test_segredos_curtos_nao_mascaram_letras_soltas():
    assert migrate._segredos("postgresql://u:p@h/d") == set()
    assert migrate.mascarar_texto("password p failed", "postgresql://u:p@h/d") == "password p failed"
    assert migrate._segredos("postgresql://u:abcd@h/d") == {"abcd"}


def test_abort_e_comando_de_transacao_proibido():
    assert migrate.comandos_de_transacao("ABORT;") == ["ABORT"]


@pytest.mark.parametrize(
    ("variavel", "valor"),
    [
        ("MIGRATE_CONNECT_TIMEOUT", "abc"),
        ("MIGRATE_CONNECT_TIMEOUT", "0"),
        ("MIGRATE_CONNECT_TIMEOUT", "2.5"),
        ("MIGRATE_LOCK_TIMEOUT", "xyz"),
        ("MIGRATE_LOCK_TIMEOUT", "-1"),
        ("MIGRATE_LOCK_TIMEOUT", "nan"),
    ],
)
def test_timeouts_invalidos_saem_com_exit_2(variavel, valor, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/d")
    monkeypatch.setenv(variavel, valor)
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    assert migrate.main(["--dry-run"]) == 2
    saida = capsys.readouterr().out
    assert variavel in saida
    assert "Traceback" not in saida


def test_flag_lock_timeout_invalida_sai_com_exit_2(monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@h/d")
    monkeypatch.setattr(migrate, "carregar_ambiente", lambda: None)
    assert migrate.main(["--lock-timeout", "-5"]) == 2
    assert "--lock-timeout inválido" in capsys.readouterr().out
