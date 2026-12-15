"""Cria as contas fictícias da demonstração, já ativas, e atualiza os números do painel (#229).

Uso:
    python scripts/preparar_demo.py                      # pede a senha, sem mostrar
    SENHA_DEMO='...' python scripts/preparar_demo.py     # sem perguntar
    python scripts/preparar_demo.py --autorizar-acervo   # também autoriza o acervo (#245)

O protótipo não envia e-mail, então nenhuma conta criada pela web sai de `pendente`, e não há tela para dar
papéis à equipe. Este script usa o mesmo cadastro da API e confirma o código na hora.

Contas (a mesma senha para as três):
    cidadao.demo@exemplo.invalid    solicitante
    equipe.demo@exemplo.invalid     atendente, revisor e gestor
    aprovacao.demo@exemplo.invalid  revisor e gestor

São duas pessoas na equipe porque quem edita a minuta não pode aprová-la (RN10).

No fim, atualiza a gold (`gold.carregar`) e mede a qualidade (`qualidade.avaliar`): nada mais as chama no
protótipo, e sem isso o dashboard fica zerado. Rode de novo para o painel mostrar o que foi criado depois.

Com --autorizar-acervo, quem roda o comando autoriza em lote, pela conta equipe.demo (que recebe o papel
curador_acervo), os documentos com versão ativa, não revogados e com todos os trechos citados conferidos nela.
Cada autorização vira um evento na auditoria. É uma simplificação do protótipo: ninguém lê documento por
documento, porque a tela de curadoria (#78) ficou fora do MVP. Rode depois do ingerir_acervo.py. Sem a opção,
nenhum documento muda.

Pode ser repetido: não duplica contas, completa os papéis que faltam e, se a senha mudou, troca a senha,
encerra as sessões e tira o bloqueio por tentativas erradas.

Lê só do ambiente, nunca do `.env`: DATABASE_URL (banco local, com as migrações), JWT_SEGREDO (o mesmo da API,
senão ela não encontra as contas) e SENHA_DEMO (opcional). Só roda com AMBIENTE=desenvolvimento. A senha nunca
é impressa.

Saída: um JSON por linha. Códigos de saída: 0 ok, 1 erro no banco, 2 erro de uso ou destino recusado.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import psycopg

from seplag_ia.api.auth import criar_servico_padrao
from seplag_ia.core.config import carregar_configuracao
from seplag_ia.core.erros import ServicoIndisponivel
from seplag_ia.core.seguranca.senhas import gerar_hash, problemas_senha, verificar_senha
from seplag_ia.core.seguranca.tokens import ChaveJwtAusente
from seplag_ia.dados.ficticios.carga import CargaRecusada, validar_destino
from seplag_ia.dados.ficticios.cpf import completar_cpf
from seplag_ia.dados.pipelines.acervo.carga import CHAVE_LOCK
from seplag_ia.dominio.auditoria import novo_evento
from seplag_ia.dominio.autenticacao import VERSOES_VIGENTES, NotificadorMemoria, ServicoAutenticacao, Usuario
from seplag_ia.dominio.autenticacao_postgres import RepositorioAutenticacaoPostgres
from seplag_ia.dominio.permissoes import Papel
from seplag_ia.dominio.repositorios_postgres import inserir_evento, ultimo_evento


class DemoRecusada(Exception):
    """O script não pode rodar com estes dados ou neste destino. A mensagem é segura para imprimir."""


@dataclass(frozen=True)
class Conta:
    """Conta fictícia da demonstração."""

    nome: str
    email: str
    cpf: str
    papeis: tuple[Papel, ...]


CONTAS = (
    Conta(
        "Cidadão Fictício",
        "cidadao.demo@exemplo.invalid",
        completar_cpf("999000001"),
        (Papel.SOLICITANTE,),
    ),
    Conta(
        "Equipe Fictícia",
        "equipe.demo@exemplo.invalid",
        completar_cpf("999000002"),
        (Papel.SOLICITANTE, Papel.ATENDENTE, Papel.REVISOR, Papel.GESTOR),
    ),
    Conta(
        "Aprovação Fictícia",
        "aprovacao.demo@exemplo.invalid",
        completar_cpf("999000003"),
        (Papel.SOLICITANTE, Papel.REVISOR, Papel.GESTOR),
    ),
)


EMAIL_CURADORIA = "equipe.demo@exemplo.invalid"
"""Conta que fica em ``autorizado_por`` com ``--autorizar-acervo``."""

# O motivo de cada documento ficar de fora; nulo quando ele pode ser autorizado. Sem trecho, não há o que
# conferir, e o chat também não usa o documento.
_AVALIAR_ACERVO = """
    SELECT d.id, v.id AS versao_id,
           d.autorizado AND d.versao_autorizada_id = v.id AS ja_autorizado,
           CASE WHEN d.situacao = 'revogado' THEN 'revogados'
                WHEN v.id IS NULL THEN 'sem_versao_ativa'
                WHEN NOT coalesce((SELECT bool_and(f.verificado AND f.versao_id IS NOT DISTINCT FROM v.id)
                                   FROM silver.fato f WHERE f.documento_id = d.id), false)
                THEN 'trecho_nao_conferido' END AS fora
    FROM silver.documento d
    LEFT JOIN silver.documento_versao v ON v.documento_id = d.id AND v.ativa
    ORDER BY d.id
"""


def conferir_senha(senha: str) -> None:
    """Recusa a senha que o cadastro recusaria, antes de gravar qualquer conta.

    Raises:
        DemoRecusada: senha fora da RNF-SEG-01.
    """
    problemas = {p for c in CONTAS for p in problemas_senha(senha, nome=c.nome, cpf=c.cpf, email=c.email)}
    if problemas:
        raise DemoRecusada("senha recusada: " + " ".join(sorted(problemas)))


def montar_servico(ambiente: Mapping[str, str]) -> ServicoAutenticacao:
    """Autenticação igual à da API, mas com o código de confirmação guardado em memória.

    Raises:
        DemoRecusada: ambiente diferente de desenvolvimento, banco não local ou sem ``JWT_SEGREDO``.
    """
    try:
        validar_destino(ambiente.get("DATABASE_URL", ""), ambiente)
    except CargaRecusada as erro:
        raise DemoRecusada(str(erro)) from None
    config = carregar_configuracao(ambiente)
    if config.ambiente != "desenvolvimento":
        raise DemoRecusada("as contas da demo só podem ser criadas com AMBIENTE=desenvolvimento")
    if config.jwt_segredo is None:
        raise DemoRecusada("defina JWT_SEGREDO igual ao da API: sem ele, a API não encontra as contas")
    try:
        servico = criar_servico_padrao(config)
    except ChaveJwtAusente:
        raise DemoRecusada("JWT_SEGREDO inválido: use ao menos 32 bytes") from None
    servico.notificador = NotificadorMemoria()
    return servico


def preparar_conta(servico: ServicoAutenticacao, conta: Conta, senha: str) -> str:
    """Deixa a conta ativa, com a senha informada e com os papéis. Devolve o que aconteceu.

    Returns:
        ``criada``, ``senha_trocada`` ou ``ja_existia``.

    Raises:
        DemoRecusada: o CPF fictício já é de outra conta, ou a conta existe bloqueada ou desativada.
    """
    repo, notificador = servico.repo, servico.notificador
    assert isinstance(repo, RepositorioAutenticacaoPostgres) and isinstance(notificador, NotificadorMemoria)
    existente = repo.usuario_por_email(conta.email)
    dono_do_cpf = repo.usuario_por_cpf(conta.cpf)
    if dono_do_cpf is not None and (existente is None or dono_do_cpf.id != existente.id):
        raise DemoRecusada(f"o CPF fictício de {conta.email} já está em outra conta")
    if existente is not None and existente.status not in ("pendente", "ativo"):
        raise DemoRecusada(f"a conta {conta.email} está com status {existente.status!r}")
    if existente is None or existente.status == "pendente":
        desafio = servico.cadastrar(
            nome=conta.nome,
            cpf=conta.cpf,
            email=conta.email,
            senha=senha,
            termo_uso_versao=VERSOES_VIGENTES["termo_uso"],
            politica_privacidade_versao=VERSOES_VIGENTES["politica_privacidade"],
        )
        servico.confirmar_email(desafio.desafio_id, notificador.ultimo_codigo(desafio.desafio_id))
    usuario = repo.usuario_por_email(conta.email)
    assert usuario is not None
    trocou = _ajustar(repo, usuario, conta, senha)
    return "criada" if existente is None else "senha_trocada" if trocou else "ja_existia"


def _ajustar(repo: RepositorioAutenticacaoPostgres, usuario: Usuario, conta: Conta, senha: str) -> bool:
    """Completa os papéis e tira o bloqueio. Senha diferente: troca e encerra as sessões. Diz se trocou."""
    trocar = not verificar_senha(senha, usuario.senha_hash)
    with repo.banco.transacao() as conn:
        conn.execute(
            "UPDATE app.usuario SET falhas_login = 0, bloqueado_ate = NULL,"
            " senha_hash = coalesce(%s, senha_hash) WHERE id = %s",
            (gerar_hash(senha) if trocar else None, usuario.id),
        )
        if trocar:
            conn.execute(
                "UPDATE app.sessao SET revogado_em = now() WHERE usuario_id = %s AND revogado_em IS NULL",
                (usuario.id,),
            )
        for papel in conta.papeis:
            conn.execute(
                "INSERT INTO app.usuario_papel (usuario_id, papel) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (usuario.id, papel.value),
            )
    return trocar


def autorizar_acervo(servico: ServicoAutenticacao) -> dict[str, int]:
    """Autoriza em lote, em nome da conta :data:`EMAIL_CURADORIA`, o acervo que passou na conferência.

    Ficam de fora revogados, documentos sem versão ativa e os que têm algum trecho não conferido nela (ou
    nenhum trecho). Quem já está autorizado na versão ativa não muda, e nada é desautorizado.

    Returns:
        Quantos foram autorizados agora, quantos já estavam e quantos ficaram de fora, por motivo.

    Raises:
        DemoRecusada: o acervo não foi carregado, ou a carga está rodando.
    """
    repo = servico.repo
    assert isinstance(repo, RepositorioAutenticacaoPostgres)
    curador = repo.usuario_por_email(EMAIL_CURADORIA)
    assert curador is not None
    contagens = dict.fromkeys(
        ("autorizados_agora", "ja_autorizados", "revogados", "sem_versao_ativa", "trecho_nao_conferido"), 0
    )
    with repo.banco.transacao() as conn:
        # A mesma trava do pipeline: ele poderia trocar a versão entre a conferência e a gravação.
        trava = conn.execute("SELECT pg_try_advisory_xact_lock(%s) AS obtida", (CHAVE_LOCK,)).fetchone()
        assert trava is not None
        if not trava["obtida"]:
            raise DemoRecusada("o ingerir_acervo.py está rodando: espere terminar e rode de novo")
        documentos = conn.execute(_AVALIAR_ACERVO).fetchall()
        if not documentos:
            raise DemoRecusada("não há acervo no banco: rode python scripts/ingerir_acervo.py antes")
        conn.execute(
            "INSERT INTO app.usuario_papel (usuario_id, papel) VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (curador.id, Papel.CURADOR_ACERVO.value),
        )
        for doc in documentos:
            if doc["fora"] or doc["ja_autorizado"]:
                contagens[doc["fora"] or "ja_autorizados"] += 1
                continue
            conn.execute(
                "UPDATE silver.documento SET autorizado = true, autorizado_por = %s, autorizado_em = now(),"
                " versao_autorizada_id = %s WHERE id = %s",
                (curador.id, doc["versao_id"], doc["id"]),
            )
            inserir_evento(
                conn,
                novo_evento(
                    ultimo_evento(conn),
                    tipo="acervo.fonte_autorizada",
                    entidade="documento",
                    entidade_id=doc["id"],
                    ator_id=str(curador.id),
                    ator_papel=Papel.CURADOR_ACERVO.value,
                    dados={"versao_id": str(doc["versao_id"]), "em_lote": True},
                    correlation_id=None,
                    ocorrido_em=datetime.now(UTC).isoformat(),
                ),
            )
            contagens["autorizados_agora"] += 1
    return contagens


def atualizar_painel(servico: ServicoAutenticacao) -> dict[str, int]:
    """Atualiza a gold e a tabela de qualidade (T5). Devolve quantas solicitações e conversas entraram."""
    assert isinstance(servico.repo, RepositorioAutenticacaoPostgres)
    with servico.repo.banco.transacao() as conn:
        linha = conn.execute("SELECT gold.carregar() AS contagens").fetchone()
        conn.execute("SELECT qualidade.avaliar()")
    assert linha is not None
    return {
        "solicitacoes": linha["contagens"]["fato_solicitacao"],
        "perguntas_do_chat": linha["contagens"]["fato_interacao_chat"],
    }


def _ler_senha(ambiente: Mapping[str, str]) -> str:
    if senha := ambiente.get("SENHA_DEMO"):
        return senha
    if not sys.stdin.isatty():
        raise DemoRecusada("defina SENHA_DEMO ou rode num terminal, para digitar a senha")
    senha = getpass.getpass("Senha das contas da demo: ")
    if getpass.getpass("Repita a senha: ") != senha:
        raise DemoRecusada("as senhas digitadas são diferentes")
    return senha


def _relatar(evento: str, **dados: object) -> None:
    print(json.dumps({"evento": evento, **dados}, ensure_ascii=False))


def main(ambiente: Mapping[str, str] | None = None, argumentos: Sequence[str] = ()) -> int:
    """Prepara as contas, o acervo (só com a opção) e o painel e devolve o código de saída."""
    leitor = argparse.ArgumentParser(description="Prepara as contas e o painel da demonstração.")
    leitor.add_argument(
        "--autorizar-acervo",
        action="store_true",
        help="autoriza em lote, em nome da conta equipe.demo, os documentos com os trechos conferidos",
    )
    opcoes = leitor.parse_args(argumentos)
    env = os.environ if ambiente is None else ambiente
    try:
        servico = montar_servico(env)
        senha = _ler_senha(env)
        conferir_senha(senha)
        for conta in CONTAS:
            resultado = preparar_conta(servico, conta, senha)
            _relatar(resultado, email=conta.email, papeis=[p.value for p in conta.papeis])
        if opcoes.autorizar_acervo:
            _relatar("acervo_autorizado", conta=EMAIL_CURADORIA, **autorizar_acervo(servico))
        _relatar("painel_atualizado", **atualizar_painel(servico))
    except DemoRecusada as erro:
        _relatar("erro", motivo=str(erro))
        return 2
    except ServicoIndisponivel:
        _relatar("erro", motivo="banco fora do ar, ou usuário e senha recusados", dica="confira o Docker")
        return 1
    except psycopg.Error as erro:
        # Só o tipo e o código: a mensagem do driver pode trazer dados da conexão.
        dica = "rode python scripts/migrate.py" if erro.sqlstate in ("42P01", "3F000", "22023") else None
        _relatar("erro", motivo=type(erro).__name__, sqlstate=erro.sqlstate, dica=dica)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(argumentos=sys.argv[1:]))
