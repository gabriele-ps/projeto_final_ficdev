"""Carregador de prompts versionados (arquivos ``.md`` com cabeçalho YAML restrito).

Formato e convenções: ``docs/ia/prompts.md``. Resumo:

* arquivo ``<nome>@<MAJOR.MINOR.PATCH>.md`` em ``src/seplag_ia/ia/prompts/``;
* cabeçalho entre linhas ``---`` com ``nome``, ``versao``, ``descricao``, ``modelo_sugerido``,
  ``variaveis`` e (opcional) ``changelog``;
* corpo com placeholders ``{{variavel}}``.

O cabeçalho usa um **subconjunto mínimo de YAML** (``chave: valor``, listas ``[a, b]`` ou
``- item``), analisado aqui mesmo: ``pyyaml`` está só no grupo ``dev``; a promoção depende do ADR #101.
O parser **recusa** (``ErroPrompt``) o que não entende: comentário na mesma linha, aspa sem par e
vírgula dentro de aspas em lista inline.

Renderização segura: a substituição é de passada única e literal. O conteúdo das variáveis nunca é
reinterpretado (um valor com ``{{outra}}`` ou ``{x}`` sai como texto). Variável faltando ou sobrando
é erro. Não use ``str.format`` com dados de usuário.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Annotated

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
ASPAS = "\"'"


def _valor_escalar(bruto: str, contexto: str = "cabeçalho") -> str:
    """Valor simples: entre aspas (sem a mesma aspa dentro) ou sem aspas e sem `` #`` de comentário.

    Raises:
        ErroPrompt: aspa sem par, texto depois da aspa de fechamento ou comentário inline.
    """
    valor = bruto.strip()
    if valor and valor[0] in ASPAS:
        if len(valor) < 2 or valor[-1] != valor[0] or valor[0] in valor[1:-1]:
            raise ErroPrompt(f"{contexto}: aspas sem par ou texto fora das aspas")
        return valor[1:-1]
    if valor and valor[-1] in ASPAS:
        raise ErroPrompt(f"{contexto}: aspas sem par")
    if valor.startswith("#") or " #" in valor:
        raise ErroPrompt(f"{contexto}: comentário na mesma linha não é suportado (use linha própria)")
    return valor


def _lista_inline(bruto: str, contexto: str) -> list[str]:
    """Lista ``[a, b]``; vírgula dentro de aspas não é suportada (vira erro de aspas sem par)."""
    miolo = bruto.strip()[1:-1].strip()
    return [_valor_escalar(p, contexto) for p in miolo.split(",")] if miolo else []


def analisar_cabecalho(texto: str) -> dict[str, str | list[str]]:
    """Converte o texto entre os ``---`` em ``dict`` (escalares como ``str``, listas como ``list[str]``).

    Aceita: ``chave: valor``, ``chave: [a, b]``, ``chave:`` seguida de linhas ``  - item``,
    linhas em branco e comentários ``#`` de linha inteira.

    Raises:
        ErroPrompt: linha fora do subconjunto, chave repetida ou item de lista sem chave.
    """
    resultado: dict[str, str | list[str]] = {}
    chave_lista: str | None = None
    for numero, linha in enumerate(texto.split("\n"), start=1):
        if not linha.strip() or linha.lstrip().startswith("#"):
            continue
        if linha.lstrip().startswith("- ") or linha.strip() == "-":
            if chave_lista is None:
                raise ErroPrompt(f"cabeçalho, linha {numero}: item de lista sem chave")
            lista = resultado[chave_lista]
            assert isinstance(lista, list)
            lista.append(_valor_escalar(linha.lstrip()[1:], f"cabeçalho, linha {numero}"))
            continue
        if linha[0].isspace() or ":" not in linha:
            raise ErroPrompt(f"cabeçalho, linha {numero}: formato não suportado")
        chave, _, valor = linha.partition(":")
        chave = chave.strip()
        if not _CHAVE.fullmatch(chave):
            raise ErroPrompt(f"cabeçalho, linha {numero}: nome de chave inválido")
        if chave in resultado:
            raise ErroPrompt(f"cabeçalho, linha {numero}: chave repetida '{chave}'")
        valor = valor.strip()
        chave_lista = None
        if valor == "":
            resultado[chave] = []
            chave_lista = chave
        elif valor.startswith("["):
            if not valor.endswith("]"):
                raise ErroPrompt(f"cabeçalho, linha {numero}: lista inline sem ']'")
            resultado[chave] = _lista_inline(valor, f"cabeçalho, linha {numero}")
        else:
            resultado[chave] = _valor_escalar(valor, f"cabeçalho, linha {numero}")
    return resultado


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
