"""Peças de tela das etapas de entrada (S02–S07): campos com erro no rótulo, medidor de senha,
reenvio de código e avisos do topo.

Padrões de estado (wireframes §1.4 e §1.5):
- o erro e a ajuda ficam no rótulo (`rotulo_campo`) e o erro se repete em `st.caption` abaixo
  do campo; o resumo (`mostrar_resumo_erros`) vem antes do formulário; a web não move o foco;
- botões ficam sempre ativos: o clique que não pode seguir mostra o motivo, em vez de um botão
  desabilitado que não recebe foco;
- o reenvio de código fica sempre ativo, com o horário liberado em `st.info` antes do botão.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Literal

import streamlit as st
from cliente_api import DesafioCodigo, ErroApi

from componentes.codigo import TAMANHO_CAMPO, hora_local, pode_reenviar
from componentes.formulario import rotulo_campo
from componentes.senha import AvaliacaoSenha
from componentes.texto import escapar_markdown
from componentes.visual import mostrar_resumo_erros

TipoAviso = Literal["sucesso", "erro", "info", "atencao"]
Aviso = tuple[TipoAviso, str, str]  # (tipo, texto, código para suporte ou "")

FRASE_OBRIGATORIOS = "Todos os campos são obrigatórios, exceto os marcados com (opcional)."
MSG_TECNICA = "Não conseguimos falar com o servidor agora. Tente de novo em instantes."
# 503 `servico-indisponivel` nas telas de entrada (S02–S07): mesmo texto do `ErroApi` para `/v1/auth/`.
MSG_LOGIN_INDISPONIVEL = "Login temporariamente indisponível. Tente de novo mais tarde."


def aviso(tipo: TipoAviso, texto: str, codigo_suporte: str = "") -> Aviso:
    """Aviso do topo de uma etapa (guardado em `st.session_state` até a próxima execução)."""
    return (tipo, texto, codigo_suporte)


def aviso_de_erro(erro: ErroApi, padrao: str) -> Aviso:
    """Aviso para um erro que não é de campo: 429 com o tempo de espera, 503 `servico-indisponivel`
    com "Login temporariamente indisponível", técnico com o código para suporte, e o texto `padrao`
    da tela nos demais casos (nunca o `detail` cru da API).

    O 503 usa `ErroApi.mensagem_amigavel` (rotas `/v1/auth/`); nas outras rotas destas telas (ex.:
    o aceite da S07 em `/v1/meus-dados/`), o texto é o mesmo, porque o que falta é a entrada.
    """
    if erro.tipo_curto == "servico-indisponivel":  # antes de `tecnico`: é um 503
        texto = erro.mensagem_amigavel if erro.caminho.startswith("/v1/auth/") else MSG_LOGIN_INDISPONIVEL
        return aviso("erro", texto, erro.codigo_suporte)
    if erro.status == 429:
        return aviso("atencao", erro.mensagem_amigavel)
    if erro.tecnico:
        return aviso("erro", MSG_TECNICA, erro.codigo_suporte)
    return aviso("erro", padrao)


def erros_da_api(erro: ErroApi, campos: Mapping[str, str]) -> dict[str, str]:
    """Erros 422 por campo: `campos` liga o nome do campo no contrato ao campo da tela.

    Aceita `campo` com caminho (ex.: `body.cpf`). A mensagem vem da API e entra escapada, porque o
    rótulo e a legenda interpretam Markdown.
    """
    erros: dict[str, str] = {}
    for item in erro.erros:
        local = campos.get(str(item.get("campo", "")).split(".")[-1])
        if local and local not in erros:
            erros[local] = escapar_markdown(str(item.get("mensagem", "")))
    return erros


def mostrar_aviso(valor: Aviso | None) -> None:
    """Mostra o aviso no topo (e o código para suporte, se houver)."""
    if not valor:
        return
    tipo, texto, codigo = valor
    componente = {"sucesso": st.success, "erro": st.error, "info": st.info, "atencao": st.warning}[tipo]
    icone = {
        "sucesso": ":material/check_circle:",
        "erro": ":material/error:",
        "info": ":material/info:",
        "atencao": ":material/warning:",
    }[tipo]
    componente(texto, icon=icone)
    if codigo:
        st.caption(
            f"Código para suporte: {escapar_markdown(codigo)}. Informe este código à equipe do projeto."
        )


def resumo(erros: Mapping[str, str], rotulos: Mapping[str, str], ordem: Sequence[str]) -> None:
    """Resumo de erros antes do formulário, com os nomes dos campos na ordem da tela."""
    mostrar_resumo_erros([rotulos[c] for c in ordem if c in erros])


def campo(
    rotulo: str,
    chave: str,
    erro: str | None = None,
    *,
    ajuda: str | None = None,
    opcional: bool = False,
    **opcoes: Any,
) -> str:
    """`st.text_input` com erro e ajuda no rótulo e o erro repetido logo abaixo do campo."""
    valor = st.text_input(
        rotulo_campo(rotulo, erro=erro, opcional=opcional, ajuda=ajuda), key=chave, **opcoes
    )
    if erro:
        st.caption(f":material/error: Erro: {erro}")
    return valor or ""


def campo_codigo(chave: str, erro: str | None = None) -> str:
    """Código de 6 dígitos num campo só, colável, com espaço para "482 913" (AC-15)."""
    return campo(
        "Código de 6 dígitos",
        chave,
        erro,
        ajuda="pode colar do e-mail",
        max_chars=TAMANHO_CAMPO,
        autocomplete="one-time-code",
    )


def medidor_senha(avaliacao: AvaliacaoSenha) -> None:
    """Força em texto + barra, e os critérios numa lista Markdown (o leitor de tela anuncia "lista,
    4 itens"), cada um com ícone e a palavra "Atendido:" ou "Falta:" (AC-13)."""
    st.progress(avaliacao.percentual, text=f"Força da senha: {avaliacao.forca}")
    linhas = [
        f"- {':material/check:' if c.atendido else ':material/close:'} {c.como_texto}"
        for c in avaliacao.criterios
    ]
    st.markdown("\n".join(linhas))


def reenvio(desafio: DesafioCodigo, chave: str) -> bool:
    """Horário do reenvio em `st.info` (antes do botão) e o botão "Reenviar código", sempre ativo.

    Devolve True quando a pessoa clicou. Quem chama decide: antes do horário, só avisa (não chama
    a API); depois, pede o reenvio.
    """
    if pode_reenviar(desafio["reenvio_disponivel_em"]):
        st.info("Se o código não chegou, você pode pedir outro.", icon=":material/schedule:")
    else:
        hora = hora_local(desafio["reenvio_disponivel_em"])
        st.info(f"Você pode pedir outro código às {hora}.", icon=":material/schedule:")
    return st.button("Reenviar código", key=chave, icon=":material/forward_to_inbox:")


def aviso_reenvio_cedo(desafio: DesafioCodigo) -> Aviso:
    """Clique em "Reenviar código" antes do horário: explica sem chamar a API."""
    hora = hora_local(desafio["reenvio_disponivel_em"])
    return aviso("info", f"Ainda não dá para pedir outro código. Você pode pedir às {hora}.")


AVISO_REENVIADO = aviso(
    "sucesso", "Se o pedido for válido, enviamos um novo código. O anterior deixou de valer."
)
