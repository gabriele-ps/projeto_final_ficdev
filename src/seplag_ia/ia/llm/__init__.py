"""Cliente LLM com auditoria e custo (RF12, RNF-QUA-04).

Uso pelo resto da IA (injete o cliente; nos testes, use ``ClienteFalso``)::

    from seplag_ia.ia.llm import ClienteOpenAI, Mensagem, carregar_configuracao_llm
    from seplag_ia.ia.carregador_prompts import carregar_prompt

    prompt = carregar_prompt("persona_assistente")
    cliente = ClienteOpenAI(carregar_configuracao_llm())
    resp = cliente.completar(
        [Mensagem(papel="system", conteudo=prompt.renderizar()), Mensagem(papel="user", conteudo=pergunta)],
        prompt_versao=prompt.prompt_versao,
    )
    resp.registro.como_execucao(execucao_id)  # modelo, prompt_versao, tokens, custo_usd, latencia_ms

Veja ``docs/ia/cliente-llm.md``.
"""

from seplag_ia.ia.llm.config import ConfiguracaoLLM, carregar_configuracao_llm
from seplag_ia.ia.llm.falso import ChamadaFalsa, ClienteFalso
from seplag_ia.ia.llm.openai_cliente import ClienteOpenAI
from seplag_ia.ia.llm.precos import TABELA_PADRAO, PrecoModelo, TabelaPrecos
from seplag_ia.ia.llm.registro import (
    ExecucaoEmCurso,
    RegistradorExecucao,
    RegistradorLog,
    RegistradorMemoria,
    RegistroExecucao,
    consolidar_execucao,
    execucao_atual,
    na_execucao,
)
from seplag_ia.ia.llm.registro_postgres import RegistradorPostgres, registrador_padrao
from seplag_ia.ia.llm.tipos import (
    ClienteLLM,
    ErroLLM,
    FluxoTexto,
    Mensagem,
    RespostaEmbeddings,
    RespostaEstruturada,
    RespostaTexto,
    TrechoAcervo,
)

__all__ = [
    "TABELA_PADRAO",
    "ChamadaFalsa",
    "ClienteFalso",
    "ClienteLLM",
    "ClienteOpenAI",
    "ConfiguracaoLLM",
    "ErroLLM",
    "ExecucaoEmCurso",
    "FluxoTexto",
    "Mensagem",
    "PrecoModelo",
    "RegistradorExecucao",
    "RegistradorLog",
    "RegistradorMemoria",
    "RegistradorPostgres",
    "RegistroExecucao",
    "RespostaEmbeddings",
    "RespostaEstruturada",
    "RespostaTexto",
    "TabelaPrecos",
    "TrechoAcervo",
    "carregar_configuracao_llm",
    "consolidar_execucao",
    "execucao_atual",
    "na_execucao",
    "registrador_padrao",
]
