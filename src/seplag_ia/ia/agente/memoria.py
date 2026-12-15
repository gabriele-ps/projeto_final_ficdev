"""Memória da conversa (RF16): janela das últimas mensagens + resumo (docs/ia/ferramentas.md §7.4).

* **Janela:** as últimas ``JANELA`` mensagens (3 pares), mascaradas na leitura.
* **Resumo:** quando a conversa passa de ``LIMIAR_RESUMO`` mensagens, e depois a cada
  ``INTERVALO_RESUMO`` novas, um novo resumo é gerado (prompt ``resumo_conversa``) e devolvido
  **já mascarado**, para a API gravar. A IA não guarda cópia do histórico.
* Título automático da 1ª mensagem (prompt ``titulo_conversa``), 1 linha, até 60 caracteres.

O histórico vem da API (lido da conversa do próprio usuário). O conteúdo é tratado como não
confiável: vai ao modelo como texto comum dentro do contexto, nunca como instrução de sistema.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict

from seplag_ia.core.privacidade import mascarar
from seplag_ia.ia.carregador_prompts import carregar_prompt
from seplag_ia.ia.delimitador import delimitar_nao_confiavel
from seplag_ia.ia.llm.registro import RegistroExecucao
from seplag_ia.ia.llm.tipos import ClienteLLM, ErroLLM, Mensagem

JANELA = 6
LIMIAR_RESUMO = 10
INTERVALO_RESUMO = 6
MAX_TITULO = 60
MAX_RESUMO_CARACTERES = 3200  # ~800 tokens


class MensagemConversa(BaseModel):
    """Mensagem já gravada da conversa (texto original; é mascarado aqui)."""

    model_config = ConfigDict(frozen=True)

    papel: Literal["user", "assistant"]
    texto: str


ABRE_NOME_ANEXO, FECHA_NOME_ANEXO = "“", "”"
_NOME_ANEXO = re.compile(f"{ABRE_NOME_ANEXO}[^{FECHA_NOME_ANEXO}\n]*{FECHA_NOME_ANEXO}")


def sem_nomes_de_anexo(texto: str) -> str:
    """Tira do aviso de anexo (#177) o nome do arquivo, que é dado do usuário, antes de ir ao LLM."""
    return _NOME_ANEXO.sub(f"{ABRE_NOME_ANEXO}arquivo{FECHA_NOME_ANEXO}", texto)


def contexto_da_conversa(historico: Sequence[MensagemConversa], resumo: str | None) -> str | None:
    """Resumo + janela, mascarados, em texto para o prompt (``None`` se não houver nada).

    Nas mensagens do assistente, o nome dos anexos citado no aviso fixo (#177) vira "arquivo".
    """
    linhas: list[str] = []
    if resumo:
        linhas.append(f"Resumo até aqui: {mascarar(resumo)}")
    for m in historico[-JANELA:]:
        quem = "Pessoa" if m.papel == "user" else "Assistente"
        texto = m.texto if m.papel == "user" else sem_nomes_de_anexo(m.texto)
        linhas.append(f"{quem}: {mascarar(texto)}")
    return "\n".join(linhas) or None


def precisa_resumir(total_mensagens: int) -> bool:
    """``True`` em 11, 17, 23... mensagens (passou de 10 e depois a cada 6 novas)."""
    excedente = total_mensagens - LIMIAR_RESUMO
    return excedente > 0 and (excedente - 1) % INTERVALO_RESUMO == 0


def gerar_resumo(
    historico: Sequence[MensagemConversa], resumo_anterior: str | None, cliente: ClienteLLM
) -> tuple[str, RegistroExecucao]:
    """Novo resumo da conversa, **mascarado**. Erros: :class:`ErroLLM` (o chamador mantém o anterior)."""
    prompt = carregar_prompt("resumo_conversa")
    conversa = contexto_da_conversa(historico[-(INTERVALO_RESUMO + JANELA) :], resumo_anterior) or ""
    resposta = cliente.completar(
        [
            Mensagem(papel="system", conteudo=prompt.renderizar()),
            Mensagem(papel="user", conteudo=delimitar_nao_confiavel(conversa, "conversa")),
        ],
        prompt_versao=prompt.prompt_versao,
    )
    return mascarar(resposta.texto.strip())[:MAX_RESUMO_CARACTERES], resposta.registro


def _titulo_de_reserva(pergunta: str) -> str:
    texto = " ".join(mascarar(pergunta).split())
    return texto[: MAX_TITULO - 1].rstrip() + "…" if len(texto) > MAX_TITULO else texto


def gerar_titulo(pergunta: str, cliente: ClienteLLM) -> tuple[str, RegistroExecucao | None]:
    """Título de 1 linha (até 60 caracteres, mascarado). Se o LLM falhar, usa o começo da pergunta."""
    prompt = carregar_prompt("titulo_conversa")
    try:
        resposta = cliente.completar(
            [
                Mensagem(papel="system", conteudo=prompt.renderizar()),
                Mensagem(papel="user", conteudo=delimitar_nao_confiavel(pergunta, "primeira pergunta")),
            ],
            prompt_versao=prompt.prompt_versao,
            max_tokens_saida=30,
        )
    except ErroLLM as erro:
        return _titulo_de_reserva(pergunta), erro.registro
    linha = next((li for li in resposta.texto.splitlines() if li.strip()), "")
    titulo = mascarar(linha.strip().strip("\"'“”.").strip())[:MAX_TITULO].strip()
    return (titulo or _titulo_de_reserva(pergunta)), resposta.registro
