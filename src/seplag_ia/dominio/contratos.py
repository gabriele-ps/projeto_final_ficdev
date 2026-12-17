"""Contratos de dados entre squads (Pydantic v2): DicionarioResposta v1 (RF10, docs/01 §11).

Este módulo é a **fonte única** do contrato. O JSON Schema publicado em
``contracts/schemas/dicionario_resposta.v1.json`` é gerado daqui por ``scripts/gerar_schemas.py``;
um teste falha se os dois divergirem.

Só há validação estrutural (tipos, formatos, enums e a lista de campos públicos). Regras de negócio,
transições de estado e a decisão de publicar ficam nos serviços de domínio (CONTRIBUTING.md, regra 5).

Lista de permissão dos campos públicos (RF10): o solicitante só pode receber os campos em
:data:`CAMPOS_PUBLICOS_PERMITIDOS` que estiverem em ``campos_publicos`` da versão aprovada.
:func:`projetar_publico` aplica essa lista; nunca filtre por lista de bloqueio.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Any, Final, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

SCHEMA_VERSION: Final = "1.0"
PADRAO_PROTOCOLO: Final = r"^SEPLAG-\d{4}-\d{6}$"
PADRAO_IDENTIFICADOR: Final = r"^[a-z][a-z0-9_]*$"
"""Chaves de ``dados_extraidos`` e códigos de ``alertas`` (snake_case, sem acento)."""
PADRAO_PROMPT_VERSAO: Final = r"^[a-z][a-z0-9_]*@\d+\.\d+\.\d+$"
PADRAO_URL: Final = r"^https?://[^\s/]+"
"""Exige esquema http(s) e host não vazio (rejeita ``http://``)."""
_DATA_ISO: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_REFERENCIA_FONTE: Final = re.compile(r"\[(\d+)\]")
"""Marcador ``[n]`` de citação na minuta."""


class CodigoServico(StrEnum):
    """Serviços do catálogo (docs/01 §2); igual a ``CodigoServico`` do OpenAPI."""

    GERAL = "GERAL"
    SEP01 = "SEP01"
    SEP02 = "SEP02"
    SEP03 = "SEP03"
    SEP04 = "SEP04"
    SEP05 = "SEP05"
    SEP06 = "SEP06"
    SEP07 = "SEP07"
    SEP08 = "SEP08"
    SEP09 = "SEP09"
    SEP10 = "SEP10"


class SituacaoSolicitacao(StrEnum):
    """Estados da solicitação (docs/01 §10); igual a ``SituacaoSolicitacao`` do OpenAPI."""

    RECEBIDA = "recebida"
    EM_PROCESSAMENTO = "em_processamento"
    AGUARDANDO_REVISAO = "aguardando_revisao"
    APROVADA = "aprovada"
    RESPONDIDA = "respondida"
    AGUARDANDO_COMPLEMENTACAO = "aguardando_complementacao"
    ERRO_PROCESSAMENTO = "erro_processamento"
    REPROVADA = "reprovada"
    EM_CORRECAO = "em_correcao"
    CANCELADA_POR_DECURSO = "cancelada_por_decurso"
    CANCELADA = "cancelada"


class CodigoPendencia(StrEnum):
    """Códigos de pendência; igual a ``CodigoPendencia`` do OpenAPI (1.3.0, ADR-007).

    ``FUNDAMENTACAO_INSUFICIENTE`` é interna da minuta (sem evidência no acervo, RN06) e nunca vai
    ao solicitante: veja :data:`CODIGOS_PENDENCIA_PUBLICOS`.
    """

    DOC_AUSENTE = "DOC_AUSENTE"
    CAMPO_AUSENTE = "CAMPO_AUSENTE"
    DOC_ILEGIVEL = "DOC_ILEGIVEL"
    DOC_INVALIDO = "DOC_INVALIDO"
    INFORMACAO_DIVERGENTE = "INFORMACAO_DIVERGENTE"
    DESCRICAO_INSUFICIENTE = "DESCRICAO_INSUFICIENTE"
    FUNDAMENTACAO_INSUFICIENTE = "FUNDAMENTACAO_INSUFICIENTE"
    OUTRO = "OUTRO"


CODIGOS_PENDENCIA_PUBLICOS: Final[frozenset[CodigoPendencia]] = frozenset(CodigoPendencia) - {
    CodigoPendencia.FUNDAMENTACAO_INSUFICIENTE
}
"""Lista de permissão das pendências que podem ir ao solicitante (RF19, ``PendenciaPublica``)."""


class CampoPublico(StrEnum):
    """Campos do dicionário que podem ir ao solicitante (lista de permissão, RF10).

    ``protocolo``, ``categoria``, ``minuta_resposta`` e ``fontes`` são sempre publicados;
    ``pendencias`` é opcional. Qualquer outro campo nunca é público.
    """

    PROTOCOLO = "protocolo"
    CATEGORIA = "categoria"
    MINUTA_RESPOSTA = "minuta_resposta"
    FONTES = "fontes"
    PENDENCIAS = "pendencias"


class ResultadoProposto(StrEnum):
    """Resultado que a IA propõe; quem decide é o revisor humano."""

    ORIENTACAO_FORNECIDA = "orientacao_fornecida"
    COMPLEMENTACAO_NECESSARIA = "complementacao_necessaria"
    ENCAMINHAR_HUMANO = "encaminhar_humano"
    FORA_DE_COMPETENCIA = "fora_de_competencia"


class SituacaoVerificacao(StrEnum):
    """Resultado de uma verificação de regra feita por código (não pelo LLM)."""

    ATENDE = "atende"
    NAO_ATENDE = "nao_atende"
    NAO_VERIFICADO = "nao_verificado"


class DecisaoRevisao(StrEnum):
    """Decisão registrada pelo revisor humano (docs/01 §11)."""

    APROVADA = "aprovada"
    REPROVADA = "reprovada"
    CORRECAO = "correcao"


CAMPOS_PUBLICOS_PERMITIDOS: Final[tuple[str, ...]] = tuple(c.value for c in CampoPublico)
"""Lista de permissão: únicos campos que a projeção pública pode conter."""

CAMPOS_PUBLICOS_OBRIGATORIOS: Final[tuple[str, ...]] = (
    CampoPublico.PROTOCOLO.value,
    CampoPublico.CATEGORIA.value,
    CampoPublico.MINUTA_RESPOSTA.value,
    CampoPublico.FONTES.value,
)
"""Campos que ``campos_publicos`` sempre contém."""

TextoNaoVazio = Annotated[str, StringConstraints(min_length=1)]
Identificador = Annotated[str, StringConstraints(pattern=PADRAO_IDENTIFICADOR)]
ValorEscalar = str | int | float | bool | None


def _data_iso(valor: Any) -> Any:
    """Aceita só ``date`` (não ``datetime``) ou texto ``AAAA-MM-DD``, como ``format: date`` do schema.

    Sem isso o Pydantic aceitaria timestamps numéricos e textos com hora, que o schema rejeita.
    """
    if isinstance(valor, datetime):
        raise ValueError("esperada data sem hora (AAAA-MM-DD)")
    if isinstance(valor, date) or (isinstance(valor, str) and _DATA_ISO.fullmatch(valor)):
        return valor
    raise ValueError("data no formato AAAA-MM-DD")


DataIso = Annotated[date, BeforeValidator(_data_iso)]
"""Data de calendário com validação igual à do JSON Schema (``format: date``)."""


class _Fechado(BaseModel):
    """Base dos modelos: rejeita campos não previstos (``additionalProperties: false``).

    ``hide_input_in_errors`` evita que valores (possível PII de ``dados_extraidos``) apareçam em
    mensagens de ``ValidationError`` e, por consequência, em logs.
    """

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Origem(_Fechado):
    """De onde veio um valor extraído (RF02/RF03).

    ``arquivo_id`` nulo indica valor informado no formulário ou na descrição da solicitação.
    """

    arquivo_id: TextoNaoVazio | None = None
    pagina: Annotated[int, Field(ge=1)] | None = None
    linha: Annotated[int, Field(ge=1)] | None = None
    celula: TextoNaoVazio | None = Field(default=None, description="Ex.: B7 (planilhas).")
    trecho: str | None = Field(default=None, description="Trecho de apoio, já mascarado.")


class ValorExtraido(_Fechado):
    """Valor de um campo extraído, com a origem. CPF, e-mail e telefone chegam sempre mascarados.

    ``valor`` é escalar ou lista de escalares (ex.: linhas de planilha, dependentes).
    """

    valor: ValorEscalar | list[ValorEscalar]
    origem: Origem


class Verificacao(_Fechado):
    """Verificação de uma regra de negócio (ex.: RN02), executada pelo domínio."""

    regra: TextoNaoVazio
    situacao: SituacaoVerificacao
    detalhe: str = ""


class Citacao(_Fechado):
    """Fonte citada na minuta; mesmas chaves de ``Citacao`` do OpenAPI."""

    indice: int = Field(ge=1, description="Número [n] usado no texto.")
    documento_id: TextoNaoVazio
    chunk_id: TextoNaoVazio
    titulo: TextoNaoVazio
    url: Annotated[str, StringConstraints(pattern=PADRAO_URL), Field(json_schema_extra={"format": "uri"})]
    trecho: TextoNaoVazio
    pagina: Annotated[int, Field(ge=1)] | None = None
    data_acesso: DataIso = Field(description="Data de acesso à fonte (fuso America/Cuiaba).")
    revogado: bool = Field(default=False, description="RN07: norma revogada, contexto histórico.")


class FontePrazo(_Fechado):
    """Fonte de um prazo (mesmo formato de ``FonteDocumento``/``FontePrazo`` do OpenAPI)."""

    documento_id: TextoNaoVazio
    trecho: TextoNaoVazio
    url: (
        Annotated[str, StringConstraints(pattern=PADRAO_URL), Field(json_schema_extra={"format": "uri"})]
        | None
    ) = None


class Pendencia(_Fechado):
    """Algo que ainda falta para concluir o atendimento.

    ``prazo``, ``fonte_prazo`` e ``prazo_interno_simulacao`` são preenchidos **só pelo domínio**
    (ADR-007); a IA emite a pendência sem prazo. Com ``prazo``, é obrigatório **exatamente um**:
    ``fonte_prazo`` ou ``prazo_interno_simulacao = true`` (RN02: nenhum prazo sem fonte ou aviso).
    ``FUNDAMENTACAO_INSUFICIENTE`` nunca é publicada (:func:`projetar_publico`).
    """

    model_config = ConfigDict(
        extra="forbid",
        hide_input_in_errors=True,
        json_schema_extra={
            "allOf": [
                {
                    "if": {"required": ["prazo"], "properties": {"prazo": {"type": "string"}}},
                    "then": {
                        "anyOf": [
                            {"required": ["fonte_prazo"], "properties": {"fonte_prazo": {"type": "object"}}},
                            {
                                "required": ["prazo_interno_simulacao"],
                                "properties": {"prazo_interno_simulacao": {"const": True}},
                            },
                        ]
                    },
                },
                {
                    "not": {
                        "required": ["fonte_prazo", "prazo_interno_simulacao"],
                        "properties": {
                            "fonte_prazo": {"type": "object"},
                            "prazo_interno_simulacao": {"const": True},
                        },
                    }
                },
            ]
        },
    )

    codigo: CodigoPendencia
    descricao: TextoNaoVazio
    prazo: DataIso | None = Field(
        default=None, description="Data limite em America/Cuiaba; preenchida só pelo domínio (ADR-007)."
    )
    fonte_prazo: FontePrazo | None = Field(
        default=None, description="Fonte do prazo (RN02); preenchida só pelo domínio. A IA emite sem prazo."
    )
    prazo_interno_simulacao: bool | None = Field(
        default=None,
        description='true = prazo sem fonte legal ("prazo interno da simulação"); só o domínio preenche.',
    )

    @model_validator(mode="after")
    def _prazo_com_fonte(self) -> Pendencia:
        tem_fonte = self.fonte_prazo is not None
        simulacao = self.prazo_interno_simulacao is True
        if tem_fonte and simulacao:
            raise ValueError("pendência não pode ter fonte_prazo e prazo_interno_simulacao ao mesmo tempo")
        if self.prazo is not None and not (tem_fonte or simulacao):
            raise ValueError("prazo exige fonte_prazo ou prazo_interno_simulacao = true (RN02)")
        return self


class Revisao(_Fechado):
    """Última decisão humana sobre o dicionário. Nunca é preenchida pelo agente.

    ``data`` exige fuso horário. ``reprovada`` e ``correcao`` exigem justificativa com pelo menos
    5 caracteres além dos espaços (como o ``btrim`` do banco); o JSON Schema só consegue exigir
    ``minLength: 5`` sobre o texto bruto, então essa parte só o Pydantic impõe.
    """

    model_config = ConfigDict(
        extra="forbid",
        hide_input_in_errors=True,
        json_schema_extra={
            "allOf": [
                {
                    "if": {"properties": {"decisao": {"const": "aprovada"}}},
                    "then": {
                        "required": ["versao_aprovada"],
                        "properties": {"versao_aprovada": {"type": "integer"}},
                    },
                },
                {
                    "if": {"properties": {"decisao": {"enum": ["reprovada", "correcao"]}}},
                    "then": {
                        "required": ["justificativa"],
                        "properties": {"justificativa": {"type": "string", "minLength": 5}},
                    },
                },
            ]
        },
    )

    decisao: DecisaoRevisao
    revisor_id: TextoNaoVazio
    data: AwareDatetime
    justificativa: str | None = None
    versao_aprovada: Annotated[int, Field(ge=1)] | None = None

    @model_validator(mode="after")
    def _coerente_com_decisao(self) -> Revisao:
        if self.decisao is DecisaoRevisao.APROVADA and self.versao_aprovada is None:
            raise ValueError("decisao 'aprovada' exige versao_aprovada")
        if self.decisao is not DecisaoRevisao.APROVADA and len((self.justificativa or "").strip()) < 5:
            raise ValueError("decisao 'reprovada' ou 'correcao' exige justificativa (mín. 5 caracteres)")
        return self


class Execucao(_Fechado):
    """Metadados da execução da IA que gerou a versão (RF12); a auditoria completa fica em ``audit``."""

    execucao_id: TextoNaoVazio
    modelo: TextoNaoVazio
    prompt_versao: Annotated[str, StringConstraints(pattern=PADRAO_PROMPT_VERSAO)] = Field(
        description="nome@semver, ex.: minuta_individual@1.2.0"
    )
    tokens_entrada: Annotated[int, Field(ge=0)] | None = None
    tokens_saida: Annotated[int, Field(ge=0)] | None = None
    custo_usd: Annotated[float, Field(ge=0)] | None = None
    latencia_ms: Annotated[int, Field(ge=0)] | None = None


class DicionarioResposta(_Fechado):
    """Dicionário de resposta de uma solicitação, versão 1 do contrato (RF10, docs/01 §11).

    Contém dados internos (extração, verificações, alertas, revisão, execução) e a minuta. Só os
    campos listados em ``campos_publicos`` (e permitidos por :class:`CampoPublico`) podem ir ao
    solicitante, e só depois da aprovação humana: use :func:`projetar_publico`.
    """

    model_config = ConfigDict(
        extra="forbid",
        hide_input_in_errors=True,
        json_schema_extra={
            "allOf": [
                {
                    "if": {"properties": {"resultado_proposto": {"const": "orientacao_fornecida"}}},
                    "then": {
                        "properties": {
                            "fontes": {
                                "contains": {
                                    "not": {
                                        "required": ["revogado"],
                                        "properties": {"revogado": {"const": True}},
                                    }
                                }
                            }
                        }
                    },
                }
            ]
        },
    )

    schema_version: Literal["1.0"]
    protocolo: Annotated[str, StringConstraints(pattern=PADRAO_PROTOCOLO)]
    categoria: CodigoServico
    dados_extraidos: dict[Identificador, ValorExtraido] = Field(
        default_factory=dict,
        description="Interno. CPF, e-mail e telefone sempre mascarados (ex.: ***.230.123-**).",
        json_schema_extra={"additionalProperties": False},
    )
    verificacoes: list[Verificacao]
    fontes: list[Citacao]
    pendencias: list[Pendencia]
    alertas: list[Identificador] = Field(
        default_factory=list, description="Interno. Ex.: possivel_injecao_prompt, duplicidade."
    )
    resultado_proposto: ResultadoProposto
    minuta_resposta: TextoNaoVazio
    campos_publicos: list[CampoPublico] = Field(
        description=(
            "Lista de permissão do que vai ao solicitante. Sempre contém protocolo, categoria, "
            "minuta_resposta e fontes; pendencias é opcional."
        ),
        json_schema_extra={
            "uniqueItems": True,
            "allOf": [{"contains": {"const": c}} for c in CAMPOS_PUBLICOS_OBRIGATORIOS],
        },
    )
    versao: int = Field(ge=1)
    situacao: SituacaoSolicitacao
    revisao: Revisao | None = None
    execucao: Execucao | None = None

    @model_validator(mode="after")
    def _citacoes_coerentes(self) -> DicionarioResposta:
        """Regra 4 / RN06 (estrutural; só o Pydantic impõe as duas primeiras).

        * ``fontes[].indice`` é único;
        * todo ``[n]`` da ``minuta_resposta`` existe em ``fontes``;
        * ``orientacao_fornecida`` exige ao menos uma fonte não revogada (também no JSON Schema).
        """
        indices = [f.indice for f in self.fontes]
        if len(set(indices)) != len(indices):
            raise ValueError("fontes[].indice não pode se repetir")
        sem_fonte = sorted({int(n) for n in _REFERENCIA_FONTE.findall(self.minuta_resposta)} - set(indices))
        if sem_fonte:
            raise ValueError(f"minuta_resposta cita fontes inexistentes: {sem_fonte}")
        if self.resultado_proposto is ResultadoProposto.ORIENTACAO_FORNECIDA and not any(
            not f.revogado for f in self.fontes
        ):
            raise ValueError("orientacao_fornecida exige ao menos uma fonte não revogada")
        return self

    @field_validator("campos_publicos")
    @classmethod
    def _campos_publicos_validos(cls, valor: list[CampoPublico]) -> list[CampoPublico]:
        if len(set(valor)) != len(valor):
            raise ValueError("campos_publicos não pode ter itens repetidos")
        faltando = [c for c in CAMPOS_PUBLICOS_OBRIGATORIOS if c not in valor]
        if faltando:
            raise ValueError(f"campos_publicos precisa conter {', '.join(faltando)}")
        return valor


def projetar_publico(dicionario: DicionarioResposta | Mapping[str, Any]) -> dict[str, Any]:
    """Projeção pública do dicionário pela lista de permissão (RF10).

    Entrada: um :class:`DicionarioResposta` ou um ``dict`` (validado contra o contrato antes).
    Saída: ``dict`` JSON-serializável só com os campos de :data:`CAMPOS_PUBLICOS_PERMITIDOS` que
    estiverem em ``campos_publicos``, na ordem da lista de permissão. ``pendencias`` traz só os
    códigos de :data:`CODIGOS_PENDENCIA_PUBLICOS` (``FUNDAMENTACAO_INSUFICIENTE`` é interna, RF19).
    Erros: ``pydantic.ValidationError`` se a entrada não seguir o contrato. Instâncias também são
    revalidadas, para que um modelo criado com ``model_construct`` ou mutado depois falhe aqui em vez
    de gerar saída incompleta.

    Não decide se pode publicar (versão aprovada, situação): isso é do serviço de domínio.
    """
    if isinstance(dicionario, DicionarioResposta):
        dicionario = dicionario.model_dump(warnings=False)
    modelo = DicionarioResposta.model_validate(dicionario)
    pedidos = {str(c) for c in modelo.campos_publicos}
    campos = [c for c in CAMPOS_PUBLICOS_PERMITIDOS if c in pedidos]
    dados = modelo.model_dump(mode="json", include=set(campos))
    if CampoPublico.PENDENCIAS.value in dados:
        publicos = {c.value for c in CODIGOS_PENDENCIA_PUBLICOS}
        dados[CampoPublico.PENDENCIAS.value] = [
            p for p in dados[CampoPublico.PENDENCIAS.value] if p["codigo"] in publicos
        ]
    return {c: dados[c] for c in campos}
