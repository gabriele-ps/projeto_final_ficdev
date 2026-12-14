"""Minuta do relatório gerencial (RF08; docs/01 §8.4; operação ``relatorios_gerar`` do OpenAPI).

Contrato:
    entrada: ``snapshot`` (JSON de ``gold.snapshot_indicadores(filtros)``, números já calculados),
        ``filtros`` e, ao regerar, a ``orientacao`` do gestor;
    saída: :class:`MinutaGerencial` com os campos do ``Relatorio`` do OpenAPI (``texto_markdown``,
        ``versao_dados``, ``snapshot``, ``indicadores_usados``, ``alertas``, ``modelo``,
        ``prompt_versao``) e os registros de LLM (RF12).

Regras anti-alucinação (§8.4):
    1. o LLM recebe **só** o snapshot e os filtros (delimitados como dado não confiável);
    2. o prompt proíbe causalidade sem evidência e número fora do JSON;
    3. **validador em código**: números fora do snapshot ou seção faltando → regera **uma** vez;
       persistindo, segue para o gestor com ``alertas`` (``numero_fora_do_snapshot``, ``secao_ausente``);
    4. seções fixas; a de **Metadados** é escrita pelo código, não pelo LLM.
O LLM não aprova nada: a minuta vai para ``aguardando_revisao`` e o gestor decide (RF09).
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from seplag_ia.ia.carregador_prompts import carregar_prompt
from seplag_ia.ia.delimitador import delimitar_nao_confiavel
from seplag_ia.ia.llm.registro import RegistroExecucao
from seplag_ia.ia.llm.tipos import ClienteLLM, ErroLLM, Mensagem
from seplag_ia.ia.relatorio.validador import numeros_fora_do_snapshot, versao_dos_dados

MODELO_GERENCIAL = "gpt-5.6-terra"
SECOES = ("Resumo", "Indicadores", "Tendências observáveis", "Pendências", "Limitações dos dados")
ALERTA_NUMERO = "numero_fora_do_snapshot"
ALERTA_SECAO = "secao_ausente"
ALERTA_SEM_LLM = "minuta_sem_llm"


@dataclass(frozen=True)
class MinutaGerencial:
    """Resultado pronto para gravar em ``app.relatorio_versao``."""

    texto_markdown: str
    versao_dados: str
    snapshot: Mapping[str, Any]
    indicadores_usados: tuple[str, ...]
    alertas: tuple[str, ...]
    modelo: str | None
    prompt_versao: str
    tentativas: int
    registros: tuple[RegistroExecucao, ...]


def secoes_ausentes(texto: str) -> list[str]:
    """Seções fixas que faltam ou estão fora de ordem (``## Título`` no Markdown)."""
    titulos = [linha[3:].strip() for linha in texto.splitlines() if linha.startswith("## ")]
    posicoes = [titulos.index(s) if s in titulos else -1 for s in SECOES]
    faltando = [s for s, p in zip(SECOES, posicoes, strict=True) if p < 0]
    presentes = [p for p in posicoes if p >= 0]
    if presentes != sorted(presentes):
        faltando.append("ordem")
    return faltando


def _problemas(
    texto: str, snapshot: Mapping[str, Any], filtros: Mapping[str, Any]
) -> tuple[list[str], list[str]]:
    return numeros_fora_do_snapshot(texto, snapshot, filtros), secoes_ausentes(texto)


def _metadados(
    versao_dados: str, filtros: Mapping[str, Any], modelo: str | None, prompt_versao: str, gerado_em: datetime
) -> str:
    filtros_txt = (
        json.dumps(dict(filtros), ensure_ascii=False, sort_keys=True, default=str) if filtros else "nenhum"
    )
    return (
        "## Metadados\n\n"
        f"- Versão dos dados (hash do snapshot): `{versao_dados}`\n"
        f"- Filtros: `{filtros_txt}`\n"
        f"- Modelo: `{modelo or 'nenhum (texto sem LLM)'}`\n"
        f"- Prompt: `{prompt_versao}`\n"
        f"- Gerado em: `{gerado_em.isoformat(timespec='seconds')}`\n"
        "- Minuta gerada por IA a partir de números calculados no banco; depende de revisão do gestor."
    )


def _texto_sem_llm() -> str:
    """Texto mínimo quando o LLM falha: sem números, aponta para o painel."""
    return "\n\n".join(
        [
            "## Resumo\n\nA minuta automática não pôde ser redigida. Consulte o painel gerencial.",
            "## Indicadores\n\nVer o snapshot anexado a esta versão.",
            "## Tendências observáveis\n\nNão avaliadas nesta versão.",
            "## Pendências\n\nRegerar a minuta ou redigir manualmente.",
            "## Limitações dos dados\n\nTexto gerado sem o modelo de linguagem.",
        ]
    )


def gerar_minuta_gerencial(
    snapshot: Mapping[str, Any],
    cliente: ClienteLLM,
    *,
    filtros: Mapping[str, Any] | None = None,
    orientacao: str | None = None,
    modelo: str = MODELO_GERENCIAL,
    agora: datetime | None = None,
) -> MinutaGerencial:
    """Gera a minuta e a valida (§8.4). Nunca levanta por falha do LLM.

    Args:
        snapshot: JSON de ``gold.snapshot_indicadores`` (única fonte de números).
        cliente: ``ClienteLLM`` (o ``ClienteFalso`` nos testes).
        filtros: filtros aplicados (entram no prompt e nos metadados).
        orientacao: pedido de correção do gestor, ao regerar (dado não confiável).
        modelo: padrão ``gpt-5.6-terra`` (docs/01 §3).
    """
    filtros = dict(filtros or {})
    versao_dados = versao_dos_dados(snapshot)
    prompt = carregar_prompt("minuta_gerencial")
    dados = json.dumps(
        {"filtros": filtros, "snapshot": snapshot}, ensure_ascii=False, sort_keys=True, default=str
    )
    partes: list[str] = [delimitar_nao_confiavel(dados, "snapshot")]
    if orientacao:
        partes.append(
            "Orientação do gestor para esta versão:\n" + delimitar_nao_confiavel(orientacao, "orientacao")
        )
    mensagens = [
        Mensagem(papel="system", conteudo=prompt.renderizar()),
        Mensagem(papel="user", conteudo=tuple(partes)),
    ]

    registros: list[RegistroExecucao] = []
    texto: str | None = None
    alertas: list[str] = []
    tentativas = 0
    for tentativa in (1, 2):
        tentativas = tentativa
        try:
            resposta = cliente.completar(
                mensagens, prompt_versao=prompt.prompt_versao, modelo=modelo, temperatura=0
            )
        except ErroLLM as erro:
            if erro.registro is not None:
                registros.append(erro.registro)
            continue
        registros.append(resposta.registro)
        texto = resposta.texto.strip()
        fora, secoes = _problemas(texto, snapshot, filtros)
        alertas = ([ALERTA_NUMERO] if fora else []) + ([ALERTA_SECAO] if secoes else [])
        if not alertas:
            break
        # Regera uma vez dizendo o que falhou (os números citados vieram do próprio modelo).
        aviso = "A versão anterior foi bloqueada pelo validador."
        if fora:
            aviso += f" Números que não existem no JSON: {', '.join(fora)}."
        if secoes:
            aviso += f" Seções ausentes ou fora de ordem: {', '.join(secoes)}."
        mensagens = [
            *mensagens,
            Mensagem(papel="assistant", conteudo=texto),
            Mensagem(papel="user", conteudo=aviso),
        ]

    modelo_usado: str | None = modelo
    if texto is None:
        texto, alertas, modelo_usado = _texto_sem_llm(), [ALERTA_SEM_LLM], None
    momento = agora or datetime.now(UTC)
    completo = (
        f"{texto}\n\n{_metadados(versao_dados, filtros, modelo_usado, prompt.prompt_versao, momento)}\n"
    )
    return MinutaGerencial(
        texto_markdown=completo,
        versao_dados=versao_dados,
        snapshot=snapshot,
        indicadores_usados=tuple(sorted(snapshot)),
        alertas=tuple(alertas),
        modelo=modelo_usado,
        prompt_versao=prompt.prompt_versao,
        tentativas=tentativas,
        registros=tuple(registros),
    )
