"""Geração do ``DicionarioResposta`` v1 e da minuta individual (RF03, RF10; T6, ``extrair_campos``, T7, T8).

Contrato de entrada/saída:
    entrada: :class:`EntradaDicionario` (protocolo, serviço informado, descrição, campos do
        formulário, textos extraídos dos anexos (T4/T5), ids dos anexos que falharam, as fontes
        já recuperadas do acervo (T1), numeradas 1..n, e o texto das complementações (#188));
    saída: :class:`ResultadoDicionario` com o ``DicionarioResposta`` **validado** pelo Pydantic do
        contrato (#94), na ``situacao`` ``aguardando_revisao``, e os registros de LLM (RF12).

Regras (o LLM nunca decide estado, aprovação nem pendência; ADR-003):
    * ``dados_extraidos`` = campos encontrados + um registro curto e mascarado por parte de cada
      anexo lido, com arquivo, página, linha ou célula de origem (RF03, #281; ``registros.py``);
    * campo esperado ausente → verificação ``nao_atende`` + pendência pública ``CAMPO_AUSENTE``;
    * anexo que falhou na extração → pendência ``DOC_ILEGIVEL`` + alerta ``anexo_ilegivel``;
    * matrícula de um anexo diferente da do formulário → verificação ``RN02:matricula_coerente``
      ``nao_atende`` + alerta ``matricula_divergente`` (RF03: inconsistências); célula vazia em
      CSV/XLSX → alerta ``valores_ausentes`` e linha repetida → ``linhas_duplicadas``, vindos da extração;
    * descrição curta e sem anexos legíveis → ``DESCRICAO_INSUFICIENTE``;
    * sem fonte vigente e sem pendência pública → ``encaminhar_humano`` + ``FUNDAMENTACAO_INSUFICIENTE``
      (interna, nunca publicada);
    * a minuta só cita ``[n]`` que existam em ``fontes``; se o LLM falhar ou citar fonte inexistente,
      usa o modelo de texto determinístico (sem inventar nada);
    * minuta do LLM sem nenhum ``[n]`` e sem pendência pública = os trechos não respondem ao pedido:
      vale a regra de "sem fonte" (texto fixo, ``encaminhar_humano``, ``fontes`` vazia).

Complementações (#188): o texto que o solicitante enviou ao responder um pedido de complementação
entra na classificação, na extração de campos (antes da descrição, da mais nova para a mais
antiga, para a correção mais recente valer) e no pedido da minuta. Para o LLM, cada uma vai
num bloco ``<documento_nao_confiavel>`` próprio (regra 6), e o cliente mascara antes do envio.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from seplag_ia.core.privacidade import mascarar
from seplag_ia.dominio.contratos import (
    Citacao,
    CodigoPendencia,
    CodigoServico,
    DicionarioResposta,
    Execucao,
    Pendencia,
    ResultadoProposto,
    SituacaoSolicitacao,
    SituacaoVerificacao,
    ValorExtraido,
    Verificacao,
)
from seplag_ia.ia.carregador_prompts import carregar_prompt
from seplag_ia.ia.delimitador import delimitar_nao_confiavel
from seplag_ia.ia.extracao.modelos import TextoExtraido
from seplag_ia.ia.llm.registro import RegistroExecucao, consolidar_execucao
from seplag_ia.ia.llm.tipos import ClienteLLM, ErroLLM, Mensagem, TrechoAcervo
from seplag_ia.ia.solicitacao.campos import (
    FonteTexto,
    extrair_campos,
    fontes_de,
    matricula_divergente,
    matriculas_dos_anexos,
)
from seplag_ia.ia.solicitacao.classificacao import Classificacao, classificar
from seplag_ia.ia.solicitacao.registros import registros_de_anexos
from seplag_ia.ia.solicitacao.regras import (
    CAMPOS_ESPERADOS,
    CONFIANCA_MINIMA_DIVERGENCIA,
    DESCRICAO_MINIMA_CARACTERES,
    ROTULOS,
)

LOGGER = logging.getLogger("seplag_ia.ia.solicitacao")
_CITACAO = re.compile(r"\[(\d+)\]")
CAMPOS_PUBLICOS_PADRAO = ("protocolo", "categoria", "minuta_resposta", "fontes", "pendencias")
_SEM_FUNDAMENTO = Pendencia(
    codigo=CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE,
    descricao="Nenhuma fonte vigente do acervo fundamenta a resposta; revisor deve analisar.",
)
ASSINATURA = "Atenciosamente,\nAssistente Virtual SEPLAG-MT (protótipo acadêmico)"
NOMES_SERVICO = {
    "SEP01": "concursos públicos", "SEP02": "posse em cargo público", "SEP03": "remuneração",
    "SEP04": "holerite", "SEP05": "informe de rendimentos", "SEP06": "progressão funcional",
    "SEP07": "licenças", "SEP08": "consignação", "SEP09": "atualização cadastral",
    "SEP10": "andamento de requerimentos", "GERAL": "assuntos gerais da SEPLAG-MT",
}  # fmt: skip


@dataclass(frozen=True)
class EntradaDicionario:
    """Tudo o que o Workflow já tem quando chega à etapa ``gerar_dicionario``."""

    protocolo: str
    servico: CodigoServico
    descricao: str
    execucao_id: str
    campos_formulario: Mapping[str, object] = field(default_factory=dict)
    extraidos: Sequence[TextoExtraido] = ()
    anexos_com_erro: Sequence[str] = ()
    fontes: Sequence[Citacao] = ()
    campos_obrigatorios: Sequence[str] | None = None  # do catálogo; None/vazio = CAMPOS_ESPERADOS
    complementacoes: Sequence[str] = ()  # respostas do solicitante, da mais antiga para a mais nova (#188)


@dataclass(frozen=True)
class ResultadoDicionario:
    """Dicionário validado, a classificação e as chamadas de LLM feitas (para ``audit``)."""

    dicionario: DicionarioResposta
    classificacao: Classificacao
    registros: tuple[RegistroExecucao, ...]
    minuta_por_llm: bool


def _complementacoes(entrada: EntradaDicionario) -> list[str]:
    return [c for c in entrada.complementacoes if c.strip()]


def _fontes_de_texto(entrada: EntradaDicionario) -> list[FonteTexto]:
    """Complementações (da mais nova para a mais antiga), descrição e partes dos anexos."""
    recentes = [FonteTexto(c) for c in reversed(_complementacoes(entrada))]
    return recentes + fontes_de(entrada.descricao, entrada.extraidos)


def _verificacoes_e_pendencias(
    entrada: EntradaDicionario, campos: Mapping[str, ValorExtraido]
) -> tuple[list[Verificacao], list[Pendencia]]:
    esperados = tuple(entrada.campos_obrigatorios or CAMPOS_ESPERADOS.get(entrada.servico.value, ()))
    verificacoes: list[Verificacao] = []
    pendencias: list[Pendencia] = []
    for campo in esperados:
        rotulo = ROTULOS.get(campo, campo.replace("_", " "))
        if campo in campos:
            verificacoes.append(Verificacao(regra=f"RN02:{campo}", situacao=SituacaoVerificacao.ATENDE))
            continue
        verificacoes.append(
            Verificacao(
                regra=f"RN02:{campo}",
                situacao=SituacaoVerificacao.NAO_ATENDE,
                detalhe=f"{rotulo} não encontrado",
            )
        )
        pendencias.append(Pendencia(codigo=CodigoPendencia.CAMPO_AUSENTE, descricao=f"Informe o {rotulo}."))
    if _matricula_divergente(entrada):
        verificacoes.append(
            Verificacao(
                regra="RN02:matricula_coerente",
                situacao=SituacaoVerificacao.NAO_ATENDE,
                detalhe="a matrícula de um anexo é diferente da informada no formulário",
            )
        )
    verificacoes.append(
        Verificacao(
            regra="RN02:anexos",
            situacao=SituacaoVerificacao.NAO_VERIFICADO,
            detalhe="conferência de anexos obrigatórios pelo revisor",
        )
    )
    for _ in entrada.anexos_com_erro:
        pendencias.append(
            Pendencia(
                codigo=CodigoPendencia.DOC_ILEGIVEL,
                descricao=(
                    "Um dos anexos não pôde ser lido. Envie de novo em PDF, imagem nítida, "
                    "DOCX, XLSX, CSV ou JSON."
                ),
            )
        )
    tem_texto_de_anexo = any(a.partes for a in entrada.extraidos)
    texto_do_solicitante = " ".join([entrada.descricao.strip(), *_complementacoes(entrada)]).strip()
    if len(texto_do_solicitante) < DESCRICAO_MINIMA_CARACTERES and not tem_texto_de_anexo:
        pendencias.append(
            Pendencia(
                codigo=CodigoPendencia.DESCRICAO_INSUFICIENTE,
                descricao="Descreva com mais detalhes o que você precisa.",
            )
        )
    return verificacoes, pendencias


def _matricula_divergente(entrada: EntradaDicionario) -> bool:
    """RF03 (inconsistência): a matrícula informada no formulário não bate com a dos anexos."""
    informada = next(
        (str(v) for k, v in entrada.campos_formulario.items() if str(k).startswith("matricula") and v), ""
    )
    return matricula_divergente(informada, matriculas_dos_anexos(fontes_de("", entrada.extraidos)))


def _alertas(entrada: EntradaDicionario, classificacao: Classificacao) -> list[str]:
    alertas = {a for anexo in entrada.extraidos for a in anexo.alertas}
    if entrada.anexos_com_erro:
        alertas.add("anexo_ilegivel")
    if _matricula_divergente(entrada):
        alertas.add("matricula_divergente")
    if (
        classificacao.codigo is not None
        and classificacao.codigo != entrada.servico
        and classificacao.confianca >= CONFIANCA_MINIMA_DIVERGENCIA
    ):
        alertas.add("classificacao_divergente")
    return sorted(alertas)


def _minuta_modelo(servico: CodigoServico, pendencias: Sequence[Pendencia], fontes: Sequence[Citacao]) -> str:
    """Texto determinístico, usado sem LLM ou quando a saída do LLM não passa na validação."""
    partes = [f"Olá, recebemos sua solicitação sobre {NOMES_SERVICO[servico.value]}."]
    publicas = [p for p in pendencias if p.codigo is not CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE]
    if publicas:
        partes.append(
            "Para darmos andamento, precisamos que você:\n" + "\n".join(f"- {p.descricao}" for p in publicas)
        )
    vigentes = [f for f in fontes if not f.revogado]
    if vigentes:
        fonte = vigentes[0]
        trecho = fonte.trecho if len(fonte.trecho) <= 400 else fonte.trecho[:400].rsplit(" ", 1)[0] + "…"
        partes.append(f"Orientação conforme {fonte.titulo} [{fonte.indice}]:\n{trecho}")
    elif not publicas:
        partes.append("Sua solicitação foi encaminhada para análise da equipe da SEPLAG-MT.")
    partes.append(ASSINATURA)
    return "\n\n".join(partes)


def _minuta_llm(
    cliente: ClienteLLM,
    entrada: EntradaDicionario,
    pendencias: Sequence[Pendencia],
    campos: Mapping[str, ValorExtraido],
) -> tuple[str | None, RegistroExecucao | None]:
    prompt = carregar_prompt("minuta_individual")
    publicas = [p for p in pendencias if p.codigo is not CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE]
    sistema = prompt.renderizar(
        servico=NOMES_SERVICO[entrada.servico.value],
        pendencias="\n".join(f"- {p.descricao}" for p in publicas) or "nenhuma",
        campos_informados=", ".join(sorted(campos)) or "nenhum",
    )
    trechos = tuple(
        TrechoAcervo(texto=f"[{f.indice}] {f.titulo}\n{f.trecho}", fonte=f.documento_id)
        for f in entrada.fontes
    )
    pedido = [delimitar_nao_confiavel(entrada.descricao or "(sem descrição)", "solicitacao")]
    pedido += [
        delimitar_nao_confiavel(c, f"complementacao {n}")
        for n, c in enumerate(_complementacoes(entrada), start=1)
    ]
    try:
        resposta = cliente.completar(
            [
                Mensagem(papel="system", conteudo=sistema),
                Mensagem(papel="user", conteudo=(*trechos, *pedido)),
            ],
            prompt_versao=prompt.prompt_versao,
        )
    except ErroLLM as erro:
        return None, erro.registro
    texto = resposta.texto.strip()
    citadas = {int(n) for n in _CITACAO.findall(texto)}
    if not texto or not citadas <= {f.indice for f in entrada.fontes}:
        LOGGER.warning("minuta_descartada", extra={"dados": {"motivo": "citacao_invalida_ou_vazia"}})
        return None, resposta.registro
    return texto, resposta.registro


def gerar_dicionario(entrada: EntradaDicionario, cliente: ClienteLLM | None = None) -> ResultadoDicionario:
    """Monta e valida o ``DicionarioResposta`` v1 (``versao=1``, ``aguardando_revisao``).

    Raises:
        pydantic.ValidationError: só se a entrada violar o contrato (ex.: protocolo fora do padrão).
    """
    campos = extrair_campos(_fontes_de_texto(entrada), entrada.campos_formulario)
    texto_classificacao = "\n".join(
        [
            entrada.descricao,
            *_complementacoes(entrada),
            *(p.texto for anexo in entrada.extraidos for p in anexo.partes),
        ]
    )  # classificar() delimita o texto inteiro como não confiável
    classificacao = classificar(texto_classificacao, cliente)
    registros: list[RegistroExecucao] = [classificacao.registro] if classificacao.registro else []

    verificacoes, pendencias = _verificacoes_e_pendencias(entrada, campos)
    vigentes = [f for f in entrada.fontes if not f.revogado]
    if pendencias:
        resultado = ResultadoProposto.COMPLEMENTACAO_NECESSARIA
    elif vigentes:
        resultado = ResultadoProposto.ORIENTACAO_FORNECIDA
    else:
        resultado = ResultadoProposto.ENCAMINHAR_HUMANO
        pendencias.append(_SEM_FUNDAMENTO)

    fontes = list(entrada.fontes)
    minuta: str | None = None
    if cliente is not None and entrada.fontes:
        minuta, registro = _minuta_llm(cliente, entrada, pendencias, campos)
        if registro is not None:
            registros.append(registro)
        if minuta is not None and not pendencias and not _CITACAO.search(minuta):
            LOGGER.info("minuta_sem_citacao", extra={"dados": {"fontes": len(fontes)}})
            minuta, fontes, resultado = None, [], ResultadoProposto.ENCAMINHAR_HUMANO
            pendencias.append(_SEM_FUNDAMENTO)
    minuta_por_llm = minuta is not None
    if minuta is None:
        minuta = _minuta_modelo(entrada.servico, pendencias, fontes)

    execucao = None
    if registros:
        prompt = registros[-1].prompt_versao_completa
        execucao = Execucao.model_validate(
            consolidar_execucao(entrada.execucao_id, registros, prompt_versao=prompt)
        )

    dicionario = DicionarioResposta(
        schema_version="1.0",
        protocolo=entrada.protocolo,
        categoria=entrada.servico,
        dados_extraidos={**campos, **registros_de_anexos(entrada.extraidos)},
        verificacoes=verificacoes,
        fontes=fontes,
        pendencias=pendencias,
        alertas=_alertas(entrada, classificacao),
        resultado_proposto=resultado,
        minuta_resposta=mascarar(minuta),
        campos_publicos=list(CAMPOS_PUBLICOS_PADRAO),
        versao=1,
        situacao=SituacaoSolicitacao.AGUARDANDO_REVISAO,
        execucao=execucao,
    )
    return ResultadoDicionario(dicionario, classificacao, tuple(registros), minuta_por_llm)
