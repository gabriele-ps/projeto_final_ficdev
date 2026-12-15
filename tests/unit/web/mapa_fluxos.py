"""Tabela esperada de páginas × perfis, copiada À MÃO de docs/ux/fluxos.md §3.2 e D4.

Nomes e ordem do menu da equipe seguem o protótipo aprovado (#124): "Assistente virtual",
"Fila de atendimento", "Dashboard", "Relatórios gerenciais"; para a equipe, Equipe SEPLAG e Gestão
vêm antes de "Meus atendimentos".

Não é gerada do código da web, para os testes pegarem qualquer divergência entre o registro de
páginas (`web/componentes/navegacao.py`) e o documento. Usada por `test_web_navegacao.py` e
`test_web_app_paginas.py`.
"""

from cliente_api import PERFIS, ClienteMock

# Seção → página → perfis que a veem (fluxos §3.2; o auditor vê a fila em modo leitura).
TODOS = set(PERFIS)
EQUIPE_FILA = {"atendente", "revisor", "gestor", "auditor", "admin"}
MAPA_FLUXOS: dict[str, dict[str, set[str]]] = {
    "Atendimento": {
        "Assistente virtual": TODOS,
        "Minhas solicitações": TODOS,
        "Nova solicitação": TODOS,
    },
    "Equipe SEPLAG": {
        "Fila de atendimento": EQUIPE_FILA,
        "Dashboard": {"gestor", "auditor", "admin"},  # não o Analista (decisão da Maria Luiza, #124)
        "Relatórios gerenciais": {"gestor"},
    },
    "Gestão": {
        "Acervo": {"curador_acervo", "admin"},
        "Auditoria": {"auditor", "admin"},
        "Administração": {"admin"},
    },
    "Conta": {
        "Notificações": TODOS,
        "Meus dados": TODOS,
    },
}

PAGINA_INICIAL_D4 = {
    "solicitante": "Assistente virtual",
    "atendente": "Fila de atendimento",
    "revisor": "Fila de atendimento",
    "gestor": "Fila de atendimento",
    "curador_acervo": "Acervo",
    "auditor": "Fila de atendimento",
    "admin": "Fila de atendimento",
}

# Telas já construídas: arquivo → título (`st.title`) da tela pronta, no lugar do placeholder
# "Em construção". #65: S01–S07; #67: S13–S17 (lista e nova solicitação; o detalhe usa `?protocolo=`);
# #66: S08–S12 (Assistente, título do painel do protótipo);
# #68: E02 (a E03 usa `?protocolo=`; a mesa completa é a #69).
TELAS_PRONTAS: dict[str, str] = {
    "paginas/publico_boas_vindas.py": "Tire suas dúvidas sobre serviços da SEPLAG-MT",
    "paginas/publico_entrar.py": "Entrar",
    "paginas/publico_cadastro.py": "Criar conta",
    "paginas/cidadao_solicitacoes.py": "Minhas solicitações",
    "paginas/cidadao_nova_solicitacao.py": "Nova solicitação",
    "paginas/equipe_painel.py": "Dashboard",
    "paginas/equipe_relatorio.py": "Relatórios gerenciais",
    "paginas/cidadao_assistente.py": "Assistente SEPLAG",
    "paginas/equipe_fila.py": "Fila de atendimento",
}


def menu_esperado(perfil: str) -> dict[str, list[str]]:
    """Menu do perfil segundo a tabela dos fluxos, na ordem do documento."""
    por_secao = {
        secao: [titulo for titulo, perfis in paginas.items() if perfil in perfis]
        for secao, paginas in MAPA_FLUXOS.items()
    }
    equipe = bool(por_secao["Equipe SEPLAG"] or por_secao["Gestão"])
    ordem = ("Equipe SEPLAG", "Gestão", "Atendimento", "Conta") if equipe else tuple(MAPA_FLUXOS)
    esperado: dict[str, list[str]] = {}
    for secao in ordem:
        if por_secao[secao]:
            esperado["Meus atendimentos" if equipe and secao == "Atendimento" else secao] = por_secao[secao]
    return esperado


def permissoes_do_mock(perfil: str) -> list[str]:
    return ClienteMock(ClienteMock.entrar_como(perfil)).auth_eu()["permissoes"]
