"""Carregador de prompts versionados (arquivos ``.md`` com cabeçalho YAML).

Formato e convenções: ``docs/ia/prompts.md``. Resumo:

* arquivo ``<nome>@<MAJOR.MINOR.PATCH>.md`` em ``src/seplag_ia/ia/prompts/``;
* cabeçalho entre linhas ``---`` com ``nome``, ``versao``, ``descricao``, ``modelo_sugerido``,
  ``variaveis`` e (opcional) ``changelog``;
* corpo com placeholders ``{{variavel}}``.

O cabeçalho é YAML lido com ``yaml.safe_load`` (``pyyaml`` é dependência de produção desde o
ADR-010, #101), com uma regra a mais: chave repetida é erro. Os campos e tipos são validados por
:class:`CabecalhoPrompt`; YAML inválido, cabeçalho que não é mapeamento ou campo com tipo errado
viram ``ErroPrompt`` sem citar o valor.

Renderização segura: a substituição é de passada única e literal. O conteúdo das variáveis nunca é
reinterpretado (um valor com ``{{outra}}`` ou ``{x}`` sai como texto). Variável faltando ou sobrando
é erro. Não use ``str.format`` com dados de usuário.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator

DIRETORIO_PADRAO = Path(__file__).resolve().parent / "prompts"

PADRAO_NOME = r"[a-z][a-z0-9_]*"
PADRAO_SEMVER = r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"

_NOME = re.compile(PADRAO_NOME)
_SEMVER = re.compile(PADRAO_SEMVER)
_CHAVE = re.compile(r"[a-z][a-z0-9_]*")
_PLACEHOLDER = re.compile(r"\{\{(" + PADRAO_NOME + r")\}\}")


class ErroPrompt(Exception):
    """Prompt inexistente, cabeçalho inválido ou renderização com variáveis erradas."""


# ---------------------------------------------------------------------------- cabeçalho


TAMANHO_MAXIMO_BYTES = 256 * 1024  # prompts são texto curto; mais que isso é erro (ou arquivo errado)
BOM = chr(0xFEFF)


class _CarregadorSeguro(yaml.SafeLoader):
    """``yaml.SafeLoader`` que recusa chave repetida (o padrão do YAML é ficar com a última)."""


def _mapa_sem_repeticao(carregador: _CarregadorSeguro, no: yaml.MappingNode, deep: bool = False) -> dict:
    vistas: set[str] = set()
    for no_chave, _ in no.value:
        chave = carregador.construct_object(no_chave, deep=deep)
        if not isinstance(chave, str):
            raise ErroPrompt(f"cabeçalho, linha {no_chave.start_mark.line + 1}: nome de chave inválido")
        if chave in vistas:
            linha = no_chave.start_mark.line + 1
            raise ErroPrompt(f"cabeçalho, linha {linha}: chave repetida '{chave}'")
        vistas.add(chave)
    return carregador.construct_mapping(no, deep=deep)


_CarregadorSeguro.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapa_sem_repeticao)


def analisar_cabecalho(texto: str) -> dict[str, object]:
    """Converte o texto entre os ``---`` em ``dict`` com ``yaml.safe_load`` (ADR-010, #101).

    Usa o ``SafeLoader`` (sem construir objetos Python) com uma única regra a mais: chave repetida
    é erro. Os tipos não são convertidos aqui; quem valida é :class:`CabecalhoPrompt` (por exemplo,
    ``versao: 1.0`` vira número e é recusado lá).

    Raises:
        ErroPrompt: YAML inválido, cabeçalho que não é um mapeamento, chave repetida ou chave com
            nome inválido. A mensagem cita a linha, nunca o valor.
    """
    try:
        dados = yaml.load(texto, Loader=_CarregadorSeguro)  # noqa: S506 - SafeLoader + regra de chave
    except yaml.MarkedYAMLError as erro:
        marca = erro.problem_mark or erro.context_mark
        onde = f", linha {marca.line + 1}" if marca is not None else ""
        raise ErroPrompt(f"cabeçalho{onde}: YAML inválido") from None
    except yaml.YAMLError:
        raise ErroPrompt("cabeçalho: YAML inválido") from None
    if dados is None:
        return {}
    if not isinstance(dados, dict):
        raise ErroPrompt("cabeçalho: deve ser um mapeamento 'chave: valor'")
    for chave in dados:
        if not isinstance(chave, str) or not _CHAVE.fullmatch(chave):
            raise ErroPrompt("cabeçalho: nome de chave inválido")
    return dados


NomeVariavel = Annotated[str, StringConstraints(pattern=f"^{PADRAO_NOME}$")]


class CabecalhoPrompt(BaseModel):
    """Cabeçalho validado de um arquivo de prompt."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    nome: Annotated[str, StringConstraints(pattern=f"^{PADRAO_NOME}$")]
    versao: Annotated[str, StringConstraints(pattern=f"^{PADRAO_SEMVER}$")]
    descricao: Annotated[str, StringConstraints(min_length=1)]
    modelo_sugerido: Annotated[str, StringConstraints(min_length=1)]
    variaveis: list[Annotated[str, StringConstraints(pattern=f"^{PADRAO_NOME}$")]] = Field(
        default_factory=list
    )
    changelog: list[str] = Field(default_factory=list)

    @field_validator("variaveis")
    @classmethod
    def _sem_repeticao(cls, valor: list[str]) -> list[str]:
        if len(set(valor)) != len(valor):
            raise ValueError("variaveis repetidas")
        return valor


# ---------------------------------------------------------------------------- prompt


class PromptCarregado(BaseModel):
    """Prompt pronto para renderizar. ``prompt_versao`` (``nome@semver``) vai para a auditoria."""

    model_config = ConfigDict(frozen=True)

    cabecalho: CabecalhoPrompt
    corpo: str

    @property
    def nome(self) -> str:
        return self.cabecalho.nome

    @property
    def versao(self) -> str:
        return self.cabecalho.versao

    @property
    def modelo_sugerido(self) -> str:
        return self.cabecalho.modelo_sugerido

    @property
    def prompt_versao(self) -> str:
        """``nome@MAJOR.MINOR.PATCH``, o formato do contrato e de ``audit.chamada_llm``."""
        return f"{self.cabecalho.nome}@{self.cabecalho.versao}"

    def renderizar(self, **valores: str) -> str:
        """Substitui ``{{variavel}}`` pelos ``valores`` (texto literal, passada única).

        Raises:
            ErroPrompt: variável declarada sem valor, valor para variável não declarada,
                ou valor que não é ``str``. A mensagem cita só nomes de variáveis.
        """
        declaradas = set(self.cabecalho.variaveis)
        faltando = sorted(declaradas - valores.keys())
        sobrando = sorted(valores.keys() - declaradas)
        if faltando:
            raise ErroPrompt(f"variáveis faltando em {self.prompt_versao}: {', '.join(faltando)}")
        if sobrando:
            raise ErroPrompt(f"variáveis não declaradas em {self.prompt_versao}: {', '.join(sobrando)}")
        invalidas = sorted(k for k, v in valores.items() if not isinstance(v, str))
        if invalidas:
            raise ErroPrompt(f"valores devem ser str em {self.prompt_versao}: {', '.join(invalidas)}")
        # Uma única passada sobre o corpo: o texto inserido não é varrido de novo.
        return _PLACEHOLDER.sub(lambda m: valores[m.group(1)], self.corpo)


def _separar(texto: str, origem: str) -> tuple[str, str]:
    texto = texto.replace("\r\n", "\n").replace("\r", "\n").removeprefix(BOM)
    linhas = texto.split("\n")
    if not linhas or linhas[0].strip() != "---":
        raise ErroPrompt(f"{origem}: cabeçalho '---' ausente")
    for i in range(1, len(linhas)):
        if linhas[i].strip() == "---":
            return "\n".join(linhas[1:i]), "\n".join(linhas[i + 1 :]).strip("\n")
    raise ErroPrompt(f"{origem}: cabeçalho sem '---' de fechamento")


def carregar_arquivo(caminho: Path) -> PromptCarregado:
    """Lê e valida um arquivo de prompt.

    Raises:
        ErroPrompt: cabeçalho inválido, nome/versão diferentes do nome do arquivo, ou
            placeholders do corpo diferentes de ``variaveis``.
    """
    origem = caminho.name
    try:
        if caminho.stat().st_size > TAMANHO_MAXIMO_BYTES:
            raise ErroPrompt(f"{origem}: arquivo maior que {TAMANHO_MAXIMO_BYTES // 1024} KB")
        texto = caminho.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        raise ErroPrompt(f"{origem}: o arquivo não está em UTF-8") from None
    except OSError:
        raise ErroPrompt(f"{origem}: não foi possível ler o arquivo") from None
    texto_cab, corpo = _separar(texto, origem)
    try:
        cabecalho = CabecalhoPrompt.model_validate(analisar_cabecalho(texto_cab))
    except ValidationError as erro:
        campos = sorted({str(e["loc"][0]) if e["loc"] else "?" for e in erro.errors()})
        raise ErroPrompt(f"{origem}: cabeçalho inválido nos campos: {', '.join(campos)}") from None
    if caminho.stem != f"{cabecalho.nome}@{cabecalho.versao}":
        raise ErroPrompt(f"{origem}: nome do arquivo difere de nome@versao do cabeçalho")

    usados = set(_PLACEHOLDER.findall(corpo))
    if corpo.count("{{") != len(_PLACEHOLDER.findall(corpo)):
        raise ErroPrompt(f"{origem}: placeholder malformado no corpo (use {{{{variavel}}}})")
    if usados != set(cabecalho.variaveis):
        diferentes = sorted(usados ^ set(cabecalho.variaveis))
        raise ErroPrompt(f"{origem}: variaveis do cabeçalho e do corpo divergem: {', '.join(diferentes)}")
    return PromptCarregado(cabecalho=cabecalho, corpo=corpo)


def _tupla_semver(versao: str) -> tuple[int, int, int]:
    maior, menor, correcao = versao.split(".")
    return int(maior), int(menor), int(correcao)


def listar_versoes(nome: str, diretorio: Path | None = None) -> list[str]:
    """Versões disponíveis de ``nome``, da mais antiga para a mais recente (ordem SemVer)."""
    if not _NOME.fullmatch(nome):
        raise ErroPrompt("nome de prompt inválido")
    pasta = diretorio or DIRETORIO_PADRAO
    versoes = [
        arquivo.stem.partition("@")[2]
        for arquivo in pasta.glob(f"{nome}@*.md")
        if arquivo.is_file() and _SEMVER.fullmatch(arquivo.stem.partition("@")[2])
    ]
    return sorted(versoes, key=_tupla_semver)


def carregar_prompt(
    nome: str, versao: str | None = None, *, diretorio: Path | None = None
) -> PromptCarregado:
    """Carrega o prompt ``nome`` na ``versao`` pedida, ou na mais recente (SemVer) se ``None``.

    Args:
        nome: identificador ``snake_case`` (sem caminho).
        versao: ``MAJOR.MINOR.PATCH`` ou ``None``.
        diretorio: pasta alternativa (testes); padrão: ``ia/prompts``.

    Raises:
        ErroPrompt: nome/versão inválidos, prompt inexistente ou arquivo inválido.
    """
    if versao is not None and not _SEMVER.fullmatch(versao):
        raise ErroPrompt("versão inválida (use MAJOR.MINOR.PATCH)")
    versoes = listar_versoes(nome, diretorio)
    if not versoes:
        raise ErroPrompt(f"prompt '{nome}' não encontrado")
    if versao is None:
        versao = versoes[-1]
    elif versao not in versoes:
        raise ErroPrompt(f"prompt '{nome}' não tem a versão {versao} (disponíveis: {', '.join(versoes)})")
    return carregar_arquivo((diretorio or DIRETORIO_PADRAO) / f"{nome}@{versao}.md")
