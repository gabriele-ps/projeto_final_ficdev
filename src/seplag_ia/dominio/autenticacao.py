"""Cadastro, confirmação de e-mail, login, sessão e refresh (RF13, RF14, RNF-SEG-01..04).

O serviço depende de duas portas:

* :class:`RepositorioAutenticacao` (usuários, sessões, refresh tokens, desafios de código e
  janelas de limite);
* :class:`Notificador` (envio do código e de avisos por e-mail).

Há implementações **em memória** para testes e demo (:class:`RepositorioMemoria`,
:class:`NotificadorConsole`, :class:`NotificadorMemoria`). Nada é persistido.

**Atomicidade.** O domínio nunca faz "lê cópia, checa, grava" em estado disputado. Toda
mudança concorrente é uma operação atômica do repositório (no Postgres, um ``UPDATE ...
WHERE <condição> RETURNING``): reservar tentativa de código, consumir código, rotacionar
código, consumir refresh, registrar falha/sucesso de login, ativar usuário e reservar janela.

Regras de segurança aplicadas aqui:

* Login com erro genérico (``"CPF/e-mail ou senha inválidos."``). Quando o usuário não existe
  ou não tem senha (convidado), o scrypt roda contra um hash fictício e há uma escrita
  equivalente (contador de tentativa), para o tempo não distinguir os casos.
* Bloqueio progressivo (RF14): a partir da 5ª falha seguida, bloqueia por 1, 2, 4... min
  (máximo 60 min). Durante o bloqueio, a resposta é o mesmo 401 genérico.
* Cadastro sem enumeração (contrato ``auth_cadastrar``): CPF ou e-mail já cadastrado devolve
  um desafio idêntico ao de sucesso; o titular da conta existente recebe um aviso por e-mail.
* Código de 6 dígitos: 10 min, 5 tentativas (contadas **antes** de comparar), uso único,
  guardado só como HMAC; reenvio após 60 s (até 5 reenvios), com a mesma janela
  ``reenvio:<sha256(desafio_id)>`` para desafios reais e falsos.
* Refresh opaco de 7 dias com rotação a cada uso; reuso de refresh já usado revoga a sessão
  inteira (detecção de roubo). Logout revoga a sessão (``sid``) e com ela o refresh.
* Logs nunca levam CPF, e-mail, senha, código ou token (só ids opacos e motivos).
"""

from __future__ import annotations

import hashlib
import logging
import math
import threading
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, Protocol

from seplag_ia.core.erros import ErroDominio, MuitasRequisicoes, NaoAutenticado
from seplag_ia.core.privacidade import email_parcial
from seplag_ia.core.seguranca.codigos import codigo_confere, gerar_codigo, hmac_codigo
from seplag_ia.core.seguranca.cpf import cpf_valido, normalizar_cpf
from seplag_ia.core.seguranca.senhas import (
    gerar_hash,
    hash_ficticio,
    precisa_rehash,
    problemas_senha,
    verificar_senha,
)
from seplag_ia.core.seguranca.tokens import (
    TTL_REFRESH_SEGUNDOS,
    ClaimsAcesso,
    EmissorTokens,
    TokenInvalido,
    gerar_refresh,
    hash_refresh,
)

log = logging.getLogger("seplag_ia.dominio.autenticacao")

Finalidade = Literal["confirmar_email", "2fa", "recuperacao_senha"]
StatusUsuario = Literal["pendente", "ativo", "bloqueado", "desativado"]

VALIDADE_CODIGO = timedelta(minutes=10)
INTERVALO_REENVIO = timedelta(seconds=60)
MAX_TENTATIVAS_CODIGO = 5
MAX_REENVIOS = 5
FALHAS_ANTES_DO_BLOQUEIO = 5
BLOQUEIO_MAXIMO = timedelta(minutes=60)
JANELA_CONTADOR_LOGIN = timedelta(minutes=15)

# Versões vigentes dos documentos LGPD (o texto sai com o Squad Dados; ver docs/01 §6.2).
VERSOES_VIGENTES: dict[str, str] = {"termo_uso": "1.0", "politica_privacidade": "1.0"}

MSG_LOGIN_INVALIDO = "CPF/e-mail ou senha inválidos."
MSG_CODIGO_INVALIDO = "Código inválido ou expirado. Peça um novo código."
MSG_SESSAO_INVALIDA = "Sessão expirada. Entre novamente."
MSG_CONFIRMAR_EMAIL = "Confirme seu e-mail com o código enviado antes de entrar."
MSG_REENVIO_CEDO = "Aguarde um minuto para pedir outro código."
MSG_VERSAO_TERMO = "Aceite a versão atual do documento para continuar."


def agora_utc() -> datetime:
    """Relógio padrão (UTC, com fuso)."""
    return datetime.now(UTC)


def duracao_bloqueio(falhas: int) -> timedelta | None:
    """Bloqueio progressivo (RF14): nada até 4 falhas; depois 1, 2, 4... min, teto de 60 min."""
    excedente = falhas - FALHAS_ANTES_DO_BLOQUEIO
    if excedente < 0:
        return None
    return min(timedelta(minutes=2 ** min(excedente, 6)), BLOQUEIO_MAXIMO)


def chave_reenvio(desafio_id: str) -> str:
    """Chave da janela de reenvio (igual para desafio real e falso; sem o id em claro)."""
    return "reenvio:" + hashlib.sha256(desafio_id.encode()).hexdigest()


def chave_login(identificador: str) -> str:
    """Chave do contador de tentativas de login (sem CPF/e-mail em claro)."""
    return "login:" + hashlib.sha256(identificador.strip().lower().encode()).hexdigest()


class DadosInvalidos(ErroDominio):
    """Regra de negócio de validação (CPF, política de senha, versão dos termos) → 422."""

    status = 422
    tipo = "validacao"
    titulo = "Dados inválidos"


class AceitePendente(ErroDominio):
    """Versão vigente do termo ou da política ainda não aceita (contrato: 403 aceite-pendente)."""

    status = 403
    tipo = "aceite-pendente"
    titulo = "Aceite pendente"


class UsuarioDuplicado(Exception):
    """O repositório recusou o usuário por CPF ou e-mail já existente (unicidade)."""


# --------------------------------------------------------------------------- entidades
@dataclass
class Usuario:
    """Conta (``app.usuario``). Em memória o CPF e o e-mail ficam em claro; no Postgres, cifrados.

    ``cpf`` e ``senha_hash`` podem ser ``None`` (usuário interno convidado, PR #86).
    """

    id: str
    nome: str
    cpf: str | None
    email: str
    senha_hash: str | None
    criado_em: datetime
    status: StatusUsuario = "pendente"
    papeis: list[str] = field(default_factory=lambda: ["solicitante"])
    falhas_login: int = 0
    bloqueado_ate: datetime | None = None
    ultimo_login_em: datetime | None = None
    aceites: dict[str, str] = field(default_factory=dict)

    @property
    def nome_exibicao(self) -> str:
        """Primeiro nome (o nome completo não sai na sessão)."""
        partes = self.nome.split()
        return partes[0] if partes else ""


@dataclass
class Sessao:
    """Sessão aberta no login (``app.sessao``); o ``id`` vai no claim ``sid``."""

    id: str
    usuario_id: str
    criado_em: datetime
    revogado_em: datetime | None = None


@dataclass
class RegistroRefresh:
    """Refresh token guardado só pelo SHA-256 (``app.refresh_token``)."""

    hash: str
    sessao_id: str
    criado_em: datetime
    expira_em: datetime
    usado_em: datetime | None = None


@dataclass
class Desafio:
    """Desafio de código por e-mail (``app.otp``)."""

    id: str
    usuario_id: str
    finalidade: Finalidade
    codigo_hmac: str
    criado_em: datetime
    enviado_em: datetime
    expira_em: datetime
    tentativas: int = 0
    reenvios: int = 0
    usado_em: datetime | None = None


@dataclass(frozen=True)
class DesafioEmitido:
    """Saída de cadastro e reenvio (schema ``DesafioCodigo``)."""

    desafio_id: str
    expira_em: datetime
    reenvio_disponivel_em: datetime


@dataclass(frozen=True)
class TokensEmitidos:
    """Saída de login e refresh (schema ``Tokens``)."""

    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_in: int


@dataclass(frozen=True)
class PerfilSessao:
    """Saída de ``eu`` (schema ``UsuarioSessao``)."""

    id: str
    nome_exibicao: str
    email_mascarado: str
    papeis: list[str]
    permissoes: list[str]
    aceites_pendentes: list[dict[str, str]]


# --------------------------------------------------------------------------- portas
class RepositorioAutenticacao(Protocol):
    """Persistência da autenticação. **Toda operação é atômica por chamada.**

    Operações de estado disputado (no Postgres, um ``UPDATE ... WHERE ... RETURNING``):

    * ``reservar_tentativa``: incrementa ``tentativas`` se o desafio é da ``finalidade``, não foi
      usado, não expirou e tem menos de 5 tentativas; devolve o desafio já incrementado ou ``None``.
    * ``consumir_desafio`` / ``consumir_refresh``: marcam ``usado_em`` só se ainda estava nulo.
    * ``rotacionar_codigo``: troca o HMAC do código se não foi usado, ``reenvios < 5`` e o último
      envio foi há pelo menos ``intervalo``; zera as tentativas.
    * ``registrar_falha_login``: ``falhas_login = falhas_login + 1`` e ``bloqueado_ate`` pela
      ``politica``; devolve ``(falhas, bloqueado_ate)``.
    * ``registrar_login_ok``: só se ``bloqueado_ate IS NULL OR bloqueado_ate <= agora``, zera falhas
      e bloqueio, grava ``ultimo_login_em`` e, se vier, o novo hash; devolve ``False`` se a conta
      estiver bloqueada (um acerto numa rajada não desfaz o bloqueio gravado pelas falhas).
    * ``ativar_usuario``: ``status='ativo' WHERE status='pendente'``. Nunca muda a senha.
    * ``reservar_janela``: ``None`` se reservou; senão, quando a janela libera (``app.limite_requisicao``).
    * ``incrementar_contador``: soma 1 na janela da chave e devolve o total.
    """

    def inserir_usuario(self, usuario: Usuario) -> None: ...
    def usuario_por_id(self, usuario_id: str) -> Usuario | None: ...
    def usuario_por_cpf(self, cpf: str) -> Usuario | None: ...
    def usuario_por_email(self, email: str) -> Usuario | None: ...
    def ativar_usuario(self, usuario_id: str) -> bool: ...
    def registrar_falha_login(
        self, usuario_id: str, agora: datetime, politica: Callable[[int], timedelta | None]
    ) -> tuple[int, datetime | None]: ...
    def registrar_login_ok(self, usuario_id: str, agora: datetime, novo_hash: str | None) -> bool: ...
    def permissoes_dos_papeis(self, papeis: list[str]) -> list[str]: ...
    def criar_sessao(self, sessao: Sessao) -> None: ...
    def obter_sessao(self, sessao_id: str) -> Sessao | None: ...
    def revogar_sessao(self, sessao_id: str, agora: datetime) -> None: ...
    def revogar_sessoes_do_usuario(self, usuario_id: str, agora: datetime) -> int: ...
    def inserir_refresh(self, registro: RegistroRefresh) -> None: ...
    def obter_refresh(self, hash_token: str) -> RegistroRefresh | None: ...
    def consumir_refresh(self, hash_token: str, agora: datetime) -> bool: ...
    def inserir_desafio(self, desafio: Desafio) -> None: ...
    def obter_desafio(self, desafio_id: str) -> Desafio | None: ...
    def reservar_tentativa(
        self, desafio_id: str, finalidade: Finalidade, agora: datetime
    ) -> Desafio | None: ...
    def consumir_desafio(self, desafio_id: str, agora: datetime) -> bool: ...
    def rotacionar_codigo(
        self, desafio_id: str, novo_hmac: str, expira_em: datetime, agora: datetime, intervalo: timedelta
    ) -> bool: ...
    def reservar_janela(self, chave: str, agora: datetime, intervalo: timedelta) -> datetime | None: ...
    def incrementar_contador(self, chave: str, agora: datetime, janela: timedelta) -> int: ...


class Notificador(Protocol):
    """Envio de e-mails da autenticação (a implementação SMTP vem com o RF21)."""

    def enviar_codigo(self, email: str, codigo: str, finalidade: Finalidade, desafio_id: str) -> None: ...
    def avisar_cadastro_existente(self, email: str) -> None: ...


# --------------------------------------------------------------------------- memória
# Cópia da matriz de perfis (docs/01 §5) só para a demo em memória. No Postgres, a fonte é
# app.papel_permissao (seed dos 7 perfis), nunca o código.
_PERMISSOES_BASE = ["conta:propria", "chat:usar", "solicitacao:propria"]
_PERMISSOES_POR_PAPEL: dict[str, list[str]] = {
    "solicitante": [],
    "atendente": ["fila:ver", "solicitacao:ver_conteudo", "minuta:editar", "dashboard:ver"],
    "revisor": [
        "fila:ver",
        "solicitacao:ver_conteudo",
        "minuta:editar",
        "minuta:aprovar",
        "cpf:ver_completo",
        "dashboard:ver",
    ],
    "gestor": [
        "fila:ver",
        "solicitacao:ver_conteudo",
        "minuta:aprovar",
        "dashboard:ver",
        "relatorio:gerar",
        "relatorio:aprovar",
    ],
    "curador_acervo": ["acervo:gerenciar"],
    "auditor": ["fila:ver", "dashboard:ver", "auditoria:ver"],
    "admin": ["fila:ver", "dashboard:ver", "acervo:gerenciar", "auditoria:ver", "admin:gerenciar"],
}

MAX_JANELAS_MEMORIA = 10_000


@dataclass
class _Janela:
    inicio: datetime
    fim: datetime
    contagem: int = 1


# TODO(#26): repositório Postgres (tabelas do PR #86)
class RepositorioMemoria:
    """Implementação em memória para testes e demo. Um único lock torna cada operação atômica.

    Não persiste nada. Devolve sempre cópias (quem chama não altera o estado por referência).
    As janelas expiradas são removidas a cada reserva e o total é limitado a
    :data:`MAX_JANELAS_MEMORIA` (as mais antigas saem primeiro).
    """

    def __init__(self) -> None:
        self._trava = threading.Lock()
        self._usuarios: dict[str, Usuario] = {}
        self._sessoes: dict[str, Sessao] = {}
        self._refresh: dict[str, RegistroRefresh] = {}
        self._desafios: dict[str, Desafio] = {}
        self._janelas: dict[str, _Janela] = {}

    # usuários
    def inserir_usuario(self, usuario: Usuario) -> None:
        with self._trava:
            for u in self._usuarios.values():
                if (usuario.cpf is not None and u.cpf == usuario.cpf) or u.email == usuario.email:
                    raise UsuarioDuplicado
            self._usuarios[usuario.id] = replace(usuario)

    def _copia(self, usuario: Usuario | None) -> Usuario | None:
        return (
            replace(usuario, papeis=list(usuario.papeis), aceites=dict(usuario.aceites)) if usuario else None
        )

    def usuario_por_id(self, usuario_id: str) -> Usuario | None:
        with self._trava:
            return self._copia(self._usuarios.get(usuario_id))

    def usuario_por_cpf(self, cpf: str) -> Usuario | None:
        with self._trava:
            return self._copia(next((u for u in self._usuarios.values() if u.cpf == cpf), None))

    def usuario_por_email(self, email: str) -> Usuario | None:
        with self._trava:
            return self._copia(next((u for u in self._usuarios.values() if u.email == email), None))

    def ativar_usuario(self, usuario_id: str) -> bool:
        with self._trava:
            usuario = self._usuarios.get(usuario_id)
            if usuario is None or usuario.status != "pendente":
                return False
            usuario.status = "ativo"
            return True

    def registrar_falha_login(
        self, usuario_id: str, agora: datetime, politica: Callable[[int], timedelta | None]
    ) -> tuple[int, datetime | None]:
        with self._trava:
            usuario = self._usuarios[usuario_id]
            usuario.falhas_login += 1
            duracao = politica(usuario.falhas_login)
            if duracao is not None:
                usuario.bloqueado_ate = agora + duracao
            return usuario.falhas_login, usuario.bloqueado_ate

    def registrar_login_ok(self, usuario_id: str, agora: datetime, novo_hash: str | None) -> bool:
        with self._trava:
            usuario = self._usuarios[usuario_id]
            if usuario.bloqueado_ate is not None and usuario.bloqueado_ate > agora:
                return False
            usuario.falhas_login = 0
            usuario.bloqueado_ate = None
            usuario.ultimo_login_em = agora
            if novo_hash is not None:
                usuario.senha_hash = novo_hash
            return True

    def permissoes_dos_papeis(self, papeis: list[str]) -> list[str]:
        permissoes = list(_PERMISSOES_BASE) if papeis else []
        for papel in papeis:
            permissoes += [p for p in _PERMISSOES_POR_PAPEL.get(papel, []) if p not in permissoes]
        return permissoes

    # sessões e refresh
    def criar_sessao(self, sessao: Sessao) -> None:
        with self._trava:
            self._sessoes[sessao.id] = replace(sessao)

    def obter_sessao(self, sessao_id: str) -> Sessao | None:
        with self._trava:
            sessao = self._sessoes.get(sessao_id)
            return replace(sessao) if sessao else None

    def revogar_sessao(self, sessao_id: str, agora: datetime) -> None:
        with self._trava:
            sessao = self._sessoes.get(sessao_id)
            if sessao and sessao.revogado_em is None:
                sessao.revogado_em = agora

    def revogar_sessoes_do_usuario(self, usuario_id: str, agora: datetime) -> int:
        with self._trava:
            total = 0
            for sessao in self._sessoes.values():
                if sessao.usuario_id == usuario_id and sessao.revogado_em is None:
                    sessao.revogado_em = agora
                    total += 1
            return total

    def inserir_refresh(self, registro: RegistroRefresh) -> None:
        with self._trava:
            self._refresh[registro.hash] = replace(registro)

    def obter_refresh(self, hash_token: str) -> RegistroRefresh | None:
        with self._trava:
            registro = self._refresh.get(hash_token)
            return replace(registro) if registro else None

    def consumir_refresh(self, hash_token: str, agora: datetime) -> bool:
        with self._trava:
            registro = self._refresh.get(hash_token)
            if registro is None or registro.usado_em is not None:
                return False
            registro.usado_em = agora
            return True

    # desafios
    def inserir_desafio(self, desafio: Desafio) -> None:
        with self._trava:
            self._desafios[desafio.id] = replace(desafio)

    def obter_desafio(self, desafio_id: str) -> Desafio | None:
        with self._trava:
            desafio = self._desafios.get(desafio_id)
            return replace(desafio) if desafio else None

    @staticmethod
    def _aberto(desafio: Desafio, agora: datetime) -> bool:
        return (
            desafio.usado_em is None
            and agora < desafio.expira_em
            and desafio.tentativas < MAX_TENTATIVAS_CODIGO
        )

    def reservar_tentativa(self, desafio_id: str, finalidade: Finalidade, agora: datetime) -> Desafio | None:
        with self._trava:
            desafio = self._desafios.get(desafio_id)
            if desafio is None or desafio.finalidade != finalidade or not self._aberto(desafio, agora):
                return None
            desafio.tentativas += 1
            return replace(desafio)

    def consumir_desafio(self, desafio_id: str, agora: datetime) -> bool:
        with self._trava:
            desafio = self._desafios.get(desafio_id)
            if desafio is None or desafio.usado_em is not None:
                return False
            desafio.usado_em = agora
            return True

    def rotacionar_codigo(
        self, desafio_id: str, novo_hmac: str, expira_em: datetime, agora: datetime, intervalo: timedelta
    ) -> bool:
        with self._trava:
            desafio = self._desafios.get(desafio_id)
            if (
                desafio is None
                or desafio.usado_em is not None
                or agora >= desafio.expira_em
                or desafio.reenvios >= MAX_REENVIOS
                or agora < desafio.enviado_em + intervalo
            ):
                return False
            desafio.codigo_hmac = novo_hmac
            desafio.expira_em = expira_em
            desafio.enviado_em = agora
            desafio.tentativas = 0
            desafio.reenvios += 1
            return True

    # janelas (app.limite_requisicao)
    def _limpar_janelas(self, agora: datetime) -> None:
        for chave in [c for c, j in self._janelas.items() if j.fim <= agora]:
            del self._janelas[chave]
        while len(self._janelas) >= MAX_JANELAS_MEMORIA:
            del self._janelas[next(iter(self._janelas))]

    def reservar_janela(self, chave: str, agora: datetime, intervalo: timedelta) -> datetime | None:
        with self._trava:
            janela = self._janelas.get(chave)
            if janela is not None and agora < janela.fim:
                return janela.fim
            self._janelas.pop(chave, None)
            self._limpar_janelas(agora)
            self._janelas[chave] = _Janela(inicio=agora, fim=agora + intervalo)
            return None

    def incrementar_contador(self, chave: str, agora: datetime, janela: timedelta) -> int:
        with self._trava:
            atual = self._janelas.get(chave)
            if atual is not None and agora < atual.fim:
                atual.contagem += 1
                return atual.contagem
            self._janelas.pop(chave, None)
            self._limpar_janelas(agora)
            self._janelas[chave] = _Janela(inicio=agora, fim=agora + janela)
            return 1


class NotificadorConsole:
    """Só registra no log que algo foi enviado. NUNCA registra o código nem o e-mail."""

    def enviar_codigo(self, email: str, codigo: str, finalidade: Finalidade, desafio_id: str) -> None:
        log.info("codigo_enviado", extra={"dados": {"finalidade": finalidade, "desafio_id": desafio_id}})

    def avisar_cadastro_existente(self, email: str) -> None:
        log.info("aviso_cadastro_existente_enviado")


@dataclass
class NotificadorMemoria:
    """Guarda as mensagens em memória (testes e demo). Não registra nada no log."""

    codigos: list[dict[str, str]] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    def enviar_codigo(self, email: str, codigo: str, finalidade: Finalidade, desafio_id: str) -> None:
        self.codigos.append(
            {"email": email, "codigo": codigo, "finalidade": finalidade, "desafio_id": desafio_id}
        )

    def avisar_cadastro_existente(self, email: str) -> None:
        self.avisos.append(email)

    def ultimo_codigo(self, desafio_id: str) -> str:
        """Último código enviado para ``desafio_id`` (``KeyError`` se não houver)."""
        for item in reversed(self.codigos):
            if item["desafio_id"] == desafio_id:
                return item["codigo"]
        raise KeyError(desafio_id)


# --------------------------------------------------------------------------- serviço
def _evento(nome: str, **dados: Any) -> None:
    log.info(nome, extra={"dados": dados})


class ServicoAutenticacao:
    """Casos de uso da autenticação. Sem HTTP: a API só traduz entrada e saída."""

    def __init__(
        self,
        repositorio: RepositorioAutenticacao,
        notificador: Notificador,
        emissor: EmissorTokens,
        chave_codigos: bytes,
        relogio: Callable[[], datetime] = agora_utc,
        ttl_refresh: int = TTL_REFRESH_SEGUNDOS,
    ) -> None:
        self.repo = repositorio
        self.notificador = notificador
        self.emissor = emissor
        self._chave_codigos = chave_codigos
        self._relogio = relogio
        self.ttl_refresh = ttl_refresh
        # Gera o hash fictício já na subida: senão o 1º login de usuário inexistente custaria
        # dois scrypt (gerar + verificar) e ficaria distinguível pelo tempo.
        hash_ficticio()

    # ----------------------------------------------------------------- cadastro
    def cadastrar(
        self,
        *,
        nome: str,
        cpf: str,
        email: str,
        senha: str,
        termo_uso_versao: str,
        politica_privacidade_versao: str,
    ) -> DesafioEmitido:
        """Cria a conta ``pendente`` e envia o código de confirmação (RF13).

        CPF ou e-mail já cadastrado: devolve um desafio com a mesma forma (sem enumeração) e
        avisa o titular da conta existente por e-mail. Novo cadastro com o e-mail de uma conta
        ainda pendente: só reemite o código para esse e-mail. A senha (e todo o resto) da conta
        pendente **nunca** muda a partir de um pedido não autenticado; quem esqueceu a senha
        antes de confirmar usa a recuperação (RF15).

        Raises:
            DadosInvalidos: CPF inválido, senha fora da RNF-SEG-01 ou versão dos termos diferente
                da vigente.
        """
        erros: list[dict[str, str]] = []
        if not cpf_valido(cpf):
            erros.append({"campo": "cpf", "mensagem": "CPF inválido."})
        for tipo, versao in (
            ("termo_uso", termo_uso_versao),
            ("politica_privacidade", politica_privacidade_versao),
        ):
            if versao != VERSOES_VIGENTES[tipo]:
                erros.append({"campo": f"aceite_termos.{tipo}_versao", "mensagem": MSG_VERSAO_TERMO})
        erros += [
            {"campo": "senha", "mensagem": m} for m in problemas_senha(senha, nome=nome, cpf=cpf, email=email)
        ]
        if erros:
            raise DadosInvalidos("Confira os campos destacados.", erros=erros)
        # O scrypt roda sempre, antes da busca: o tempo não revela se a conta existe.
        senha_hash = gerar_hash(senha)
        agora = self._relogio()
        cpf_n, email_n = normalizar_cpf(cpf), email.strip().lower()
        existente = self.repo.usuario_por_cpf(cpf_n) or self.repo.usuario_por_email(email_n)
        if existente is None:
            usuario = Usuario(
                id=str(uuid.uuid4()),
                nome=" ".join(nome.split()),
                cpf=cpf_n,
                email=email_n,
                senha_hash=senha_hash,
                criado_em=agora,
                aceites={
                    "termo_uso": termo_uso_versao,
                    "politica_privacidade": politica_privacidade_versao,
                },
            )
            try:
                self.repo.inserir_usuario(usuario)
            except UsuarioDuplicado:
                existente = self.repo.usuario_por_cpf(cpf_n) or self.repo.usuario_por_email(email_n)
            else:
                _evento("cadastro_recebido", usuario_id=usuario.id)
                return self._emitir_desafio(usuario, "confirmar_email")
        return self._cadastro_existente(existente, email_n)

    def _cadastro_existente(self, existente: Usuario | None, email_informado: str) -> DesafioEmitido:
        if existente is not None and existente.status == "pendente" and existente.email == email_informado:
            # Só reemite o código para o e-mail da conta pendente. Os dados enviados agora (senha,
            # nome, CPF) são descartados: aplicá-los permitiria tomar a conta de quem confirmar.
            return self._emitir_desafio(existente, "confirmar_email")
        if existente is not None:
            self.notificador.avisar_cadastro_existente(existente.email)
        _evento("cadastro_recebido_conta_existente")
        agora = self._relogio()
        desafio_id = str(uuid.uuid4())
        self.repo.reservar_janela(chave_reenvio(desafio_id), agora, INTERVALO_REENVIO)
        return DesafioEmitido(desafio_id, agora + VALIDADE_CODIGO, agora + INTERVALO_REENVIO)

    def confirmar_email(self, desafio_id: str, codigo: str) -> None:
        """Valida o código de confirmação e ativa a conta.

        Raises:
            NaoAutenticado: código errado, expirado, esgotado ou já usado (mensagem genérica).
        """
        desafio = self._validar_codigo(desafio_id, codigo, "confirmar_email")
        ativou = self.repo.ativar_usuario(desafio.usuario_id)
        if not ativou and self.repo.usuario_por_id(desafio.usuario_id) is None:
            raise NaoAutenticado(MSG_CODIGO_INVALIDO)
        _evento("email_confirmado", usuario_id=desafio.usuario_id)

    def reenviar_codigo(self, desafio_id: str) -> DesafioEmitido:
        """Reenvia o código se o desafio existir e estiver válido; a resposta é sempre igual.

        A janela de 60 s usa a mesma chave para desafios reais e falsos.

        Raises:
            MuitasRequisicoes: menos de 60 s desde o último envio para este ``desafio_id``.
        """
        agora = self._relogio()
        libera_em = self.repo.reservar_janela(chave_reenvio(desafio_id), agora, INTERVALO_REENVIO)
        if libera_em is not None:
            espera = math.ceil((libera_em - agora).total_seconds())
            raise MuitasRequisicoes(MSG_REENVIO_CEDO, retry_after=espera)
        codigo = gerar_codigo()
        novo_hmac = hmac_codigo(self._chave_codigos, desafio_id, codigo)
        if self.repo.rotacionar_codigo(
            desafio_id, novo_hmac, agora + VALIDADE_CODIGO, agora, INTERVALO_REENVIO
        ):
            desafio = self.repo.obter_desafio(desafio_id)
            usuario = self.repo.usuario_por_id(desafio.usuario_id) if desafio else None
            if desafio is not None and usuario is not None:
                self.notificador.enviar_codigo(usuario.email, codigo, desafio.finalidade, desafio_id)
        return DesafioEmitido(desafio_id, agora + VALIDADE_CODIGO, agora + INTERVALO_REENVIO)

    # ----------------------------------------------------------------- login e sessão
    def login(self, identificador: str, senha: str) -> TokensEmitidos:
        """Login com CPF ou e-mail + senha. Devolve os tokens (etapa ``concluido``).

        Raises:
            NaoAutenticado: credenciais inválidas, conta bloqueada ou inativa (mensagem genérica).
        """
        # TODO(#36): com o 2FA ativo (F3), devolver o desafio (etapa "2fa") em vez dos tokens.
        agora = self._relogio()
        usuario = self._buscar_por_identificador(identificador)
        if usuario is None:
            verificar_senha(senha, hash_ficticio())
            # Escrita equivalente à do caminho "senha errada" (contador por identificador).
            self.repo.incrementar_contador(chave_login(identificador), agora, JANELA_CONTADOR_LOGIN)
            _evento("login_falhou", motivo="credenciais")
            raise NaoAutenticado(MSG_LOGIN_INVALIDO)
        # Convidado sem senha: scrypt contra o hash fictício e o mesmo 401.
        senha_ok = (
            verificar_senha(senha, usuario.senha_hash or hash_ficticio()) and usuario.senha_hash is not None
        )
        if usuario.bloqueado_ate is not None and agora < usuario.bloqueado_ate:
            _evento("login_falhou", motivo="bloqueio_temporario", usuario_id=usuario.id)
            raise NaoAutenticado(MSG_LOGIN_INVALIDO)
        if not senha_ok:
            falhas, _ = self.repo.registrar_falha_login(usuario.id, agora, duracao_bloqueio)
            _evento("login_falhou", motivo="senha", usuario_id=usuario.id, falhas=falhas)
            raise NaoAutenticado(MSG_LOGIN_INVALIDO)
        if usuario.status == "pendente":
            # Só chega aqui quem acertou a senha: não revela nada a terceiros.
            raise NaoAutenticado(MSG_CONFIRMAR_EMAIL)
        if usuario.status != "ativo":
            _evento("login_falhou", motivo="conta_inativa", usuario_id=usuario.id)
            raise NaoAutenticado(MSG_LOGIN_INVALIDO)
        assert usuario.senha_hash is not None  # garantido por senha_ok
        novo_hash = gerar_hash(senha) if precisa_rehash(usuario.senha_hash) else None
        if not self.repo.registrar_login_ok(usuario.id, agora, novo_hash):
            # Bloqueio gravado por falhas concorrentes depois da nossa leitura: o acerto não o desfaz.
            _evento("login_falhou", motivo="bloqueio_temporario", usuario_id=usuario.id)
            raise NaoAutenticado(MSG_LOGIN_INVALIDO)
        _evento("login_ok", usuario_id=usuario.id)
        return self._abrir_sessao(usuario, agora)

    def renovar(self, refresh_token: str) -> TokensEmitidos:
        """Rotação do refresh: o usado é invalidado e um novo par é emitido na mesma sessão.

        Reuso de um refresh já usado revoga a sessão inteira (detecção de roubo). Dois refreshes
        simultâneos com o mesmo token também contam como reuso: o cliente deve serializar.

        Raises:
            NaoAutenticado: refresh desconhecido, expirado, reutilizado ou de sessão revogada.
        """
        agora = self._relogio()
        registro = self.repo.obter_refresh(hash_refresh(refresh_token))
        if registro is None:
            raise NaoAutenticado(MSG_SESSAO_INVALIDA)
        sessao = self.repo.obter_sessao(registro.sessao_id)
        if sessao is None or sessao.revogado_em is not None:
            raise NaoAutenticado(MSG_SESSAO_INVALIDA)
        if not self.repo.consumir_refresh(registro.hash, agora):
            self.repo.revogar_sessao(sessao.id, agora)
            log.warning("refresh_reutilizado_sessao_revogada", extra={"dados": {"sid": sessao.id}})
            raise NaoAutenticado(MSG_SESSAO_INVALIDA)
        if agora >= registro.expira_em:
            raise NaoAutenticado(MSG_SESSAO_INVALIDA)
        usuario = self.repo.usuario_por_id(sessao.usuario_id)
        if usuario is None or usuario.status != "ativo":
            self.repo.revogar_sessoes_do_usuario(sessao.usuario_id, agora)
            raise NaoAutenticado(MSG_SESSAO_INVALIDA)
        return self._emitir_tokens(usuario, sessao.id, agora)

    def logout(self, sessao_id: str) -> None:
        """Revoga a sessão ``sid`` (o refresh dela deixa de valer; as outras sessões seguem)."""
        self.repo.revogar_sessao(sessao_id, self._relogio())
        _evento("logout", sid=sessao_id)

    def revogar_todas_as_sessoes(self, usuario_id: str) -> int:
        """Revoga todas as sessões do usuário (troca de senha, desativação, RF15)."""
        total = self.repo.revogar_sessoes_do_usuario(usuario_id, self._relogio())
        _evento("sessoes_revogadas", usuario_id=usuario_id, total=total)
        return total

    def autenticar(self, access_token: str) -> ClaimsAcesso:
        """Valida o access token, a sessão (``sid``) e o status do usuário.

        Raises:
            NaoAutenticado: token inválido/expirado, sessão revogada ou usuário não ativo.
        """
        agora = self._relogio()
        try:
            claims = self.emissor.validar_acesso(access_token, agora)
        except TokenInvalido as exc:
            raise NaoAutenticado(MSG_SESSAO_INVALIDA) from exc
        sessao = self.repo.obter_sessao(claims.sid)
        if sessao is None or sessao.revogado_em is not None or sessao.usuario_id != claims.usuario_id:
            raise NaoAutenticado(MSG_SESSAO_INVALIDA)
        usuario = self.repo.usuario_por_id(claims.usuario_id)
        if usuario is None or usuario.status != "ativo":
            raise NaoAutenticado(MSG_SESSAO_INVALIDA)
        return claims

    def eu(self, usuario_id: str) -> PerfilSessao:
        """Dados da sessão: nome de exibição, e-mail parcial, papéis, permissões e aceites.

        Raises:
            NaoAutenticado: usuário removido ou inativo.
        """
        usuario = self.repo.usuario_por_id(usuario_id)
        if usuario is None or usuario.status != "ativo":
            raise NaoAutenticado(MSG_SESSAO_INVALIDA)
        return PerfilSessao(
            id=usuario.id,
            nome_exibicao=usuario.nome_exibicao,
            email_mascarado=email_parcial(usuario.email),
            papeis=list(usuario.papeis),
            permissoes=self.repo.permissoes_dos_papeis(usuario.papeis),
            aceites_pendentes=aceites_pendentes(usuario),
        )

    def exigir_aceites_em_dia(self, usuario_id: str) -> None:
        """Para operações fora de ``auth_*``, ``titular_*`` e ``catalogo_*`` (contrato).

        Raises:
            AceitePendente: há termo ou política com versão vigente não aceita.
        """
        usuario = self.repo.usuario_por_id(usuario_id)
        if usuario is None:
            raise NaoAutenticado(MSG_SESSAO_INVALIDA)
        if aceites_pendentes(usuario):
            raise AceitePendente("Há uma nova versão dos termos de uso. Leia e aceite para continuar.")

    # ----------------------------------------------------------------- auxiliares
    def _buscar_por_identificador(self, identificador: str) -> Usuario | None:
        valor = identificador.strip()
        if "@" in valor:
            return self.repo.usuario_por_email(valor.lower())
        if cpf_valido(valor):
            return self.repo.usuario_por_cpf(normalizar_cpf(valor))
        return None

    def _abrir_sessao(self, usuario: Usuario, agora: datetime) -> TokensEmitidos:
        sessao = Sessao(id=str(uuid.uuid4()), usuario_id=usuario.id, criado_em=agora)
        self.repo.criar_sessao(sessao)
        return self._emitir_tokens(usuario, sessao.id, agora)

    def _emitir_tokens(self, usuario: Usuario, sessao_id: str, agora: datetime) -> TokensEmitidos:
        refresh, refresh_hash = gerar_refresh()
        self.repo.inserir_refresh(
            RegistroRefresh(
                hash=refresh_hash,
                sessao_id=sessao_id,
                criado_em=agora,
                expira_em=agora + timedelta(seconds=self.ttl_refresh),
            )
        )
        acesso = self.emissor.emitir_acesso(usuario.id, usuario.papeis, sessao_id, agora)
        return TokensEmitidos(acesso, self.emissor.ttl_acesso, refresh, self.ttl_refresh)

    def _emitir_desafio(self, usuario: Usuario, finalidade: Finalidade) -> DesafioEmitido:
        agora = self._relogio()
        desafio_id = str(uuid.uuid4())
        codigo = gerar_codigo()
        self.repo.inserir_desafio(
            Desafio(
                id=desafio_id,
                usuario_id=usuario.id,
                finalidade=finalidade,
                codigo_hmac=hmac_codigo(self._chave_codigos, desafio_id, codigo),
                criado_em=agora,
                enviado_em=agora,
                expira_em=agora + VALIDADE_CODIGO,
            )
        )
        self.repo.reservar_janela(chave_reenvio(desafio_id), agora, INTERVALO_REENVIO)
        self.notificador.enviar_codigo(usuario.email, codigo, finalidade, desafio_id)
        return DesafioEmitido(desafio_id, agora + VALIDADE_CODIGO, agora + INTERVALO_REENVIO)

    def _validar_codigo(self, desafio_id: str, codigo: str, finalidade: Finalidade) -> Desafio:
        agora = self._relogio()
        # A tentativa é reservada (contada) ANTES da comparação, de forma atômica.
        desafio = self.repo.reservar_tentativa(desafio_id, finalidade, agora)
        if desafio is None:
            raise NaoAutenticado(MSG_CODIGO_INVALIDO)
        if not codigo_confere(self._chave_codigos, desafio.id, codigo, desafio.codigo_hmac):
            _evento("codigo_incorreto", desafio_id=desafio.id, tentativas=desafio.tentativas)
            raise NaoAutenticado(MSG_CODIGO_INVALIDO)
        if not self.repo.consumir_desafio(desafio.id, agora):
            raise NaoAutenticado(MSG_CODIGO_INVALIDO)
        return desafio


def aceites_pendentes(usuario: Usuario) -> list[dict[str, str]]:
    """Documentos cuja versão vigente o usuário ainda não aceitou (``UsuarioSessao``)."""
    return [
        {"tipo": tipo, "versao_vigente": versao}
        for tipo, versao in VERSOES_VIGENTES.items()
        if usuario.aceites.get(tipo) != versao
    ]
