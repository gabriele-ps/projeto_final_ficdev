"""Mapa de páginas × permissão (fluxos §3, decisões D1, D4 e D5). Python puro, sem Streamlit.

O menu é montado pelas PERMISSÕES de `GET /v1/auth/eu`, nunca pelo nome do papel (D1). Uma seção
sem página visível não aparece. A ordem das seções e das páginas é a do D5 (fluxos §3.2).

Para adicionar uma página: crie o arquivo em `web/paginas/` e acrescente uma `DefinicaoPagina` em
`PAGINAS`, na posição em que ela deve aparecer no menu.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

PUBLICO = "publico"
SECOES: tuple[str, ...] = ("Atendimento", "Equipe SEPLAG", "Gestão", "Conta")
# Para quem é da equipe, o trabalho vem primeiro e o uso pessoal desce com outro nome (#124). O uso
# pessoal continua para todos os perfis (docs/01 §5: chat e próprias solicitações para todos).
SECOES_EQUIPE: tuple[str, ...] = ("Equipe SEPLAG", "Gestão")
ORDEM_EQUIPE: tuple[str, ...] = ("Equipe SEPLAG", "Gestão", "Atendimento", "Conta")
ROTULO_ATENDIMENTO_EQUIPE = "Meus atendimentos"
NOME_PRODUTO = "Assistente SEPLAG-MT"

Acesso = Literal["permitido", "precisa_entrar", "sem_permissao", "ja_conectado"]


@dataclass(frozen=True)
class DefinicaoPagina:
    """Uma página do `st.navigation`.

    `arquivo` é relativo a `web/`; `permissao` é um valor de `x-permissao` (`publico` = sem login);
    `secao` é a seção do menu depois do login (None = fora do menu logado); `menu_publico` diz se
    ela aparece no menu antes do login; `so_anonimo` marca as páginas de entrada (Boas-vindas,
    Entrar, Criar conta, Aceitar convite), que mostram `mensagem_conectado` para quem já entrou.
    """

    arquivo: str
    titulo: str
    icone: str
    permissao: str
    url_path: str
    secao: str | None = None
    menu_publico: bool = False
    so_anonimo: bool = False
    mensagem_conectado: str = "Você já está conectado."

    @property
    def titulo_aba(self) -> str:
        """Título da aba do navegador, único por página (WCAG 2.4.2)."""
        return f"{self.titulo} — {NOME_PRODUTO}"


def _icone(nome: str) -> str:
    return f":material/{nome}:"


PAGINAS: tuple[DefinicaoPagina, ...] = (
    # Antes do login (fluxos §3.1)
    DefinicaoPagina(
        "paginas/publico_boas_vindas.py",
        "Boas-vindas",
        _icone("home"),
        PUBLICO,
        "boas-vindas",
        menu_publico=True,
        so_anonimo=True,
    ),
    DefinicaoPagina(
        "paginas/publico_entrar.py",
        "Entrar",
        _icone("login"),
        PUBLICO,
        "entrar",
        menu_publico=True,
        so_anonimo=True,
    ),
    DefinicaoPagina(
        "paginas/publico_cadastro.py",
        "Criar conta",
        _icone("person_add"),
        PUBLICO,
        "criar-conta",
        menu_publico=True,
        so_anonimo=True,
    ),
    DefinicaoPagina(
        "paginas/publico_convite.py",
        "Aceitar convite",
        _icone("mail"),
        PUBLICO,
        "aceitar-convite",
        so_anonimo=True,
        mensagem_conectado="Saia da conta atual para aceitar o convite.",
    ),
    # Depois do login (fluxos §3.2), na ordem do menu
    DefinicaoPagina(
        "paginas/cidadao_assistente.py",
        "Assistente virtual",
        _icone("chat"),
        "chat:usar",
        "assistente",
        secao="Atendimento",
    ),
    DefinicaoPagina(
        "paginas/cidadao_solicitacoes.py",
        "Minhas solicitações",
        _icone("folder_open"),
        "solicitacao:propria",
        "minhas-solicitacoes",
        secao="Atendimento",
    ),
    DefinicaoPagina(
        "paginas/cidadao_nova_solicitacao.py",
        "Nova solicitação",
        _icone("add_circle"),
        "solicitacao:propria",
        "nova-solicitacao",
        secao="Atendimento",
    ),
    DefinicaoPagina(
        "paginas/equipe_fila.py",
        "Fila de atendimento",
        _icone("list_alt"),
        "fila:ver",
        "fila",
        secao="Equipe SEPLAG",
    ),
    DefinicaoPagina(
        "paginas/equipe_painel.py",
        "Dashboard",
        _icone("monitoring"),
        "dashboard:ver",
        "painel",
        secao="Equipe SEPLAG",
        # Só na gestão: atendente e revisor não têm `dashboard:ver` (docs/01 §5, #132).
    ),
    DefinicaoPagina(
        "paginas/equipe_relatorio.py",
        "Relatórios gerenciais",
        _icone("summarize"),
        "relatorio:gerar",
        "relatorio",
        secao="Equipe SEPLAG",
    ),
    DefinicaoPagina(
        "paginas/gestao_acervo.py",
        "Acervo",
        _icone("library_books"),
        "acervo:gerenciar",
        "acervo",
        secao="Gestão",
    ),
    DefinicaoPagina(
        "paginas/gestao_auditoria.py",
        "Auditoria",
        _icone("policy"),
        "auditoria:ver",
        "auditoria",
        secao="Gestão",
    ),
    DefinicaoPagina(
        "paginas/gestao_administracao.py",
        "Administração",
        _icone("admin_panel_settings"),
        "admin:gerenciar",
        "administracao",
        secao="Gestão",
    ),
    DefinicaoPagina(
        "paginas/conta_notificacoes.py",
        "Notificações",
        _icone("notifications"),
        "conta:propria",
        "notificacoes",
        secao="Conta",
    ),
    DefinicaoPagina(
        "paginas/conta_meus_dados.py",
        "Meus dados",
        _icone("badge"),
        "conta:propria",
        "meus-dados",
        secao="Conta",
    ),
    # Fora das seções: item (5) da barra lateral, para todos, antes e depois do login (D5, S21)
    DefinicaoPagina("paginas/ajuda.py", "Ajuda", _icone("help"), PUBLICO, "ajuda"),
)

POR_ARQUIVO: dict[str, DefinicaoPagina] = {p.arquivo: p for p in PAGINAS}
POR_URL: dict[str, DefinicaoPagina] = {p.url_path: p for p in PAGINAS}
AJUDA = POR_URL["ajuda"]
ENTRAR = POR_URL["entrar"]
NOTIFICACOES = POR_URL["notificacoes"]


def pode_ver(pagina: DefinicaoPagina, permissoes: Collection[str]) -> bool:
    """A permissão da página está na lista da sessão (ou a página é pública)."""
    return pagina.permissao == PUBLICO or pagina.permissao in permissoes


def acesso(pagina: DefinicaoPagina, permissoes: Collection[str] | None) -> Acesso:
    """Decide o que mostrar ao abrir `pagina`. `permissoes=None` significa "não entrou".

    - `permitido`: mostra a página;
    - `precisa_entrar`: página logada aberta sem login;
    - `sem_permissao`: logado, sem a permissão (aberta por link; não está no menu);
    - `ja_conectado`: página de entrada aberta por quem já entrou.
    """
    if permissoes is None:
        return "permitido" if pagina.permissao == PUBLICO else "precisa_entrar"
    if pagina.so_anonimo:
        return "ja_conectado"
    return "permitido" if pode_ver(pagina, permissoes) else "sem_permissao"


def menu(permissoes: Collection[str] | None) -> dict[str, list[DefinicaoPagina]]:
    """Seções e páginas do menu. Sem login: uma seção "" com o menu público.

    Cidadão: Atendimento e Conta (D5). Equipe: Equipe SEPLAG e Gestão primeiro, depois
    "Meus atendimentos" (o Atendimento de uso pessoal) e Conta (decisão da Maria Luiza, #124).

    A Ajuda não entra aqui: ela é o item (5) da barra lateral, junto da acessibilidade.
    """
    if permissoes is None:
        return {"": [p for p in PAGINAS if p.menu_publico]}
    visiveis_por_secao = {
        secao: [p for p in PAGINAS if p.secao == secao and pode_ver(p, permissoes)] for secao in SECOES
    }
    equipe = any(visiveis_por_secao[s] for s in SECOES_EQUIPE)
    secoes: dict[str, list[DefinicaoPagina]] = {}
    for secao in ORDEM_EQUIPE if equipe else SECOES:
        if visiveis_por_secao[secao]:
            rotulo = ROTULO_ATENDIMENTO_EQUIPE if equipe and secao == "Atendimento" else secao
            secoes[rotulo] = visiveis_por_secao[secao]
    return secoes


def pagina_inicial(permissoes: Collection[str] | None) -> DefinicaoPagina:
    """Página inicial (D4): fila para a equipe, acervo ou auditoria para quem só tem essas
    permissões internas, assistente para o solicitante e Boas-vindas antes do login."""
    if permissoes is None:
        return POR_URL["boas-vindas"]
    for permissao, url in (
        ("fila:ver", "fila"),
        ("acervo:gerenciar", "acervo"),
        ("auditoria:ver", "auditoria"),
        ("chat:usar", "assistente"),
    ):
        if permissao in permissoes:
            return POR_URL[url]
    return POR_URL["meus-dados"]
