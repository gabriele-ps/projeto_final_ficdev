"""Valida os lotes do acervo (docs/01 §9, docs/02 §13) antes da ingestão.

Uso:
    python scripts/validar_acervo.py                                  # todos de data/acervo/gemini
    python scripts/validar_acervo.py data/acervo/gemini/SEP03.json    # só os arquivos informados

Confere o JSON, o schema `contracts/schemas/acervo_gemini.v1.json` e o que o schema não expressa:
IDs únicos e com o prefixo do lote, referências (`documento_id`, `fatos_ids`) existentes, datas
reais e lote igual ao nome do arquivo. Regras do prompt de pesquisa que o contrato não exige
(docs/prompts/gemini-pesquisa-fontes.md) saem como AVISO e não reprovam.

Saída: 0 = válido (ou pasta sem lotes); 1 = há erros nos lotes; 2 = uso ou ambiente incorreto.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Iterable, Iterator
from datetime import date
from pathlib import Path
from typing import Any, NamedTuple, NoReturn

import jsonschema

RAIZ = Path(__file__).resolve().parents[1]
PASTA_LOTES = RAIZ / "data" / "acervo" / "gemini"
SCHEMA = RAIZ / "contracts" / "schemas" / "acervo_gemini.v1.json"

MAX_TRECHO_PROMPT = 600  # o prompt pede até 600; o schema tolera até 800
MIN_NAO_RESPONDIVEIS = 2

# O exemplo que casar com a regex do schema aparece na mensagem de erro de formato.
EXEMPLOS_DE_FORMATO = (
    "2026-12-31",
    "SEP07-DOC-001",
    "SEP07-FATO-001",
    "SEP07-RN-001",
    "https://exemplo.org/pagina",
    "tipo_licenca",
)
TIPOS = {
    "string": "texto",
    "null": "null",
    "array": "lista",
    "object": "objeto",
    "boolean": "true/false",
    "integer": "número inteiro",
}


class Problema(NamedTuple):
    """Um problema do lote: caminho do campo (vazio = arquivo inteiro) e o que corrigir."""

    campo: str
    mensagem: str


class Resultado(NamedTuple):
    """Erros reprovam o lote; avisos só orientam a revisão."""

    erros: list[Problema]
    avisos: list[Problema]


def _citar(valor: Any) -> str:
    """Valor como aparece no JSON, em uma linha e encurtado."""
    texto = json.dumps(valor, ensure_ascii=False)
    return texto if len(texto) <= 80 else texto[:77] + "..."


def _caminho(partes: Iterable[str | int]) -> str:
    """`["fatos", 3, "documento_id"]` vira `fatos[3].documento_id` (posição a partir de 0)."""
    return "".join(f"[{p}]" if isinstance(p, int) else f".{p}" for p in partes).lstrip(".")


def _seguro(texto: str) -> str:
    """Impede que conteúdo ou nome de lote vire outra linha ou comando do GitHub Actions no log.

    O runner aceita `::comando::` no início da linha e `##[comando]` em qualquer posição.
    Acentos e demais caracteres imprimíveis ficam como estão.
    """
    visivel = "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in texto)
    return visivel.replace("##[", "# #[")


def _emitir(texto: str) -> None:
    """Único ponto de saída do script: escreve uma linha saneada."""
    print(_seguro(texto))


class _Parser(argparse.ArgumentParser):
    """Saneia também o erro de uso, que repete em stderr os argumentos recebidos."""

    def error(self, message: str) -> NoReturn:
        super().error(_seguro(message))


# --- leitura -------------------------------------------------------------------------------


def _ler(caminho: Path) -> tuple[Any, list[Problema]]:
    """Lê o JSON; devolve os dados e os problemas de leitura (com problema fatal, dados = None)."""
    try:
        texto = caminho.read_bytes().decode("utf-8")
    except OSError as e:
        return None, [Problema("", f"não foi possível ler o arquivo: {e.strerror}")]
    except UnicodeDecodeError as e:
        return None, [Problema("", f"o arquivo não está em UTF-8 (byte {e.start}); salve como UTF-8")]
    if texto.startswith("\ufeff"):
        return None, [Problema("", "o arquivo tem BOM no início; salve como UTF-8 sem BOM")]
    if not texto.strip():
        return None, [Problema("", "o arquivo está vazio")]
    if texto.lstrip().startswith("```"):
        return None, [Problema("", "há marcação markdown (```) em volta do JSON; deixe só o objeto { ... }")]

    problemas: list[Problema] = []

    def montar(pares: list[tuple[str, Any]]) -> dict[str, Any]:
        objeto: dict[str, Any] = {}
        for chave, valor in pares:
            if chave in objeto:
                problemas.append(
                    Problema("", f"chave {_citar(chave)} repetida no mesmo objeto; só o último valor valeria")
                )
            objeto[chave] = valor
        return objeto

    def recusar(constante: str) -> None:
        raise ValueError(f"{constante} não existe em JSON; use null")

    try:
        return json.loads(texto, object_pairs_hook=montar, parse_constant=recusar), problemas
    except json.JSONDecodeError as e:
        return None, [Problema("", f"JSON malformado na linha {e.lineno}, coluna {e.colno}: {e.msg}")]
    except (ValueError, RecursionError) as e:
        return None, [Problema("", f"JSON malformado: {e}")]


# --- schema --------------------------------------------------------------------------------


def _mensagem_schema(erro: jsonschema.ValidationError) -> str:
    """Traduz o erro do jsonschema para quem vai corrigir o arquivo."""
    regra, valor = erro.validator_value, erro.instance
    match erro.validator:
        case "required":
            # O jsonschema gera um erro por campo ausente e só diz qual é na mensagem.
            ausente = next((c for c in regra if erro.message.startswith(f"{c!r} ")), "?")
            return f"campo obrigatório ausente: {ausente}"
        case "additionalProperties":
            extras = [c for c in valor if c not in erro.schema.get("properties", {})]
            return f"campo não previsto no contrato: {', '.join(_citar(c) for c in extras)}"
        case "type":
            tipos = [regra] if isinstance(regra, str) else regra
            return f"esperado {' ou '.join(TIPOS.get(t, t) for t in tipos)}, recebido {_citar(valor)}"
        case "const":
            return f"deve ser {_citar(regra)}, recebido {_citar(valor)}"
        case "enum":
            return f"valor {_citar(valor)} não permitido; use um de: {', '.join(map(str, regra))}"
        case "pattern":
            exemplo = next((x for x in EXEMPLOS_DE_FORMATO if re.search(regra, x)), None)
            formato = f"ex.: {exemplo}" if exemplo else f"regex {regra}"
            return f"valor {_citar(valor)} fora do formato esperado ({formato})"
        case "minLength":
            return f"texto com {len(valor)} caracteres; mínimo de {regra}"
        case "maxLength":
            return f"texto com {len(valor)} caracteres; máximo de {regra}"
        case "minItems":
            return f"lista com {len(valor)} item(ns); mínimo de {regra}"
        case "oneOf":
            # No contrato, oneOf é sempre "formato X ou null": explica o ramo que não é null.
            ramo = next((c for c in erro.context if c.validator_value != "null"), None)
            if ramo is not None:
                return f"{_mensagem_schema(ramo)}, ou use null"
    return erro.message[:300]


def _erros_schema(dados: Any, validador: jsonschema.Draft202012Validator) -> list[Problema]:
    erros = sorted(validador.iter_errors(dados), key=lambda e: list(e.absolute_path))
    return [Problema(_caminho(e.absolute_path), _mensagem_schema(e)) for e in erros]


# --- integridade ---------------------------------------------------------------------------
# Roda mesmo quando o schema falha, para mostrar tudo de uma vez; por isso tolera tipos errados.


def _itens(dados: dict[str, Any], colecao: str) -> Iterator[tuple[int, dict[str, Any]]]:
    lista = dados.get(colecao)
    if isinstance(lista, list):
        yield from ((i, item) for i, item in enumerate(lista) if isinstance(item, dict))


def _erros_ids(dados: dict[str, Any]) -> list[Problema]:
    """IDs únicos no lote e com o prefixo dele (o prefixo evita colisão entre lotes)."""
    erros = []
    lote = dados.get("lote")
    for colecao in ("documentos", "fatos", "regras_negocio_candidatas"):
        primeiro: dict[str, int] = {}
        for i, item in _itens(dados, colecao):
            id_ = item.get("id")
            if not isinstance(id_, str):
                continue
            campo = f"{colecao}[{i}].id"
            if id_ in primeiro:
                mensagem = f"ID {_citar(id_)} duplicado; já usado em {colecao}[{primeiro[id_]}]"
                erros.append(Problema(campo, mensagem))
            primeiro.setdefault(id_, i)
            # O `$` e o `\d` do schema deixam passar quebra de linha no fim e dígitos de outros alfabetos.
            estranhos = sorted({c for c in id_ if not (c.isascii() and c.isprintable())})
            if estranhos:
                codigos = ", ".join(f"U+{ord(c):04X}" for c in estranhos)
                mensagem = (
                    f"ID {_citar(id_)} tem caractere não permitido ({codigos}); use só A-Z, 0-9 e hífen"
                )
                erros.append(Problema(campo, mensagem))
            if isinstance(lote, str) and not id_.startswith(f"{lote}-"):
                erros.append(
                    Problema(campo, f"ID {_citar(id_)} deve começar com o lote: {_citar(lote + '-')}")
                )
    return erros


def _ids_de(dados: dict[str, Any], colecao: str) -> set[str] | None:
    """IDs da coleção, ou None se ela não é uma lista (o schema já acusa; evita erro em cascata)."""
    if not isinstance(dados.get(colecao), list):
        return None
    return {item["id"] for _, item in _itens(dados, colecao) if isinstance(item.get("id"), str)}


def _erros_referencias(dados: dict[str, Any]) -> list[Problema]:
    """Todo `documento_id` e todo item de `fatos_ids` aponta para algo do próprio lote."""
    erros = []
    documentos, fatos = _ids_de(dados, "documentos"), _ids_de(dados, "fatos")
    if documentos is not None:
        for colecao in (
            "fatos",
            "regras_negocio_candidatas",
            "campos_solicitacao_sugeridos",
            "canais_atendimento",
        ):
            for i, item in _itens(dados, colecao):
                ref = item.get("documento_id")
                if isinstance(ref, str) and ref not in documentos:
                    mensagem = f"{_citar(ref)} não existe em documentos deste lote"
                    erros.append(Problema(f"{colecao}[{i}].documento_id", mensagem))
    for colecao in ("faq", "perguntas_exemplo"):
        for i, item in _itens(dados, colecao):
            refs = item.get("fatos_ids")
            vistos: set[str] = set()
            for j, ref in enumerate(refs if isinstance(refs, list) else []):
                if not isinstance(ref, str):
                    continue
                campo = f"{colecao}[{i}].fatos_ids[{j}]"
                if fatos is not None and ref not in fatos:
                    erros.append(Problema(campo, f"{_citar(ref)} não existe em fatos deste lote"))
                if ref in vistos:
                    erros.append(Problema(campo, f"{_citar(ref)} repetido na mesma lista"))
                vistos.add(ref)
    return erros


def _data(valor: Any) -> date | None:
    """Data do calendário, ou None se o valor não for uma."""
    try:
        return date.fromisoformat(valor)
    except (TypeError, ValueError):
        return None


def _erros_datas(dados: dict[str, Any]) -> list[Problema]:
    """Datas no formato certo mas inexistentes no calendário (o schema só confere o formato)."""
    datas = {"data_pesquisa": dados.get("data_pesquisa")}
    for i, doc in _itens(dados, "documentos"):
        datas |= {f"documentos[{i}].{c}": doc.get(c) for c in ("data_publicacao", "data_acesso")}
        vigencia = doc.get("vigencia")
        if isinstance(vigencia, dict):
            datas |= {f"documentos[{i}].vigencia.{c}": vigencia.get(c) for c in ("inicio", "fim")}
    erros = []
    for campo, valor in datas.items():
        no_formato = isinstance(valor, str) and re.search(r"^\d{4}-\d{2}-\d{2}$", valor)
        if no_formato and _data(valor) is None:
            erros.append(Problema(campo, f"a data {_citar(valor)} não existe no calendário"))
    return erros


def _avisos(dados: dict[str, Any]) -> list[Problema]:
    """Regras do prompt de pesquisa e incoerências que o contrato não proíbe."""
    avisos = []
    for i, doc in _itens(dados, "documentos"):
        vigencia = doc.get("vigencia")
        if isinstance(vigencia, dict):
            inicio, fim = _data(vigencia.get("inicio")), _data(vigencia.get("fim"))
            if inicio and fim and fim < inicio:
                mensagem = f"fim ({fim}) anterior ao início ({inicio})"
                avisos.append(Problema(f"documentos[{i}].vigencia", mensagem))
    for colecao in ("fatos", "regras_negocio_candidatas"):
        for i, item in _itens(dados, colecao):
            trecho = item.get("trecho_literal")
            if isinstance(trecho, str) and len(trecho) > MAX_TRECHO_PROMPT:
                mensagem = f"{len(trecho)} caracteres; o prompt pede até {MAX_TRECHO_PROMPT}"
                avisos.append(Problema(f"{colecao}[{i}].trecho_literal", mensagem))
    for i, fato in _itens(dados, "fatos"):
        local = fato.get("localizacao")
        if isinstance(local, dict) and not any(local.values()):
            avisos.append(Problema(f"fatos[{i}].localizacao", "sem artigo, seção nem página"))
    for i, pergunta in _itens(dados, "perguntas_exemplo"):
        respondivel, refs = pergunta.get("respondivel"), pergunta.get("fatos_ids")
        if respondivel is True and refs == []:
            avisos.append(
                Problema(f"perguntas_exemplo[{i}]", "respondível, mas sem fatos_ids que a sustentem")
            )
        elif respondivel is False and refs:
            avisos.append(Problema(f"perguntas_exemplo[{i}]", "não respondível, mas cita fatos_ids"))
    sem_resposta = sum(p.get("respondivel") is False for _, p in _itens(dados, "perguntas_exemplo"))
    if sem_resposta < MIN_NAO_RESPONDIVEIS:
        mensagem = f"{sem_resposta} não respondível(is); o prompt pede ao menos {MIN_NAO_RESPONDIVEIS}"
        avisos.append(Problema("perguntas_exemplo", mensagem))
    return avisos


# --- comando -------------------------------------------------------------------------------


def validar_lote(caminho: Path, validador: jsonschema.Draft202012Validator) -> Resultado:
    """Valida um arquivo de lote. Não baixa documentos nem confere `trecho_literal` na fonte."""
    dados, erros = _ler(caminho)
    if dados is None and erros:
        return Resultado(erros, [])
    erros += _erros_schema(dados, validador)
    if not isinstance(dados, dict):
        return Resultado(erros, [])
    lote = dados.get("lote")
    if isinstance(lote, str) and caminho.name != f"{lote}.json":
        mensagem = f"{_citar(lote)} diverge do nome do arquivo; para este lote, use {_citar(lote + '.json')}"
        erros.append(Problema("lote", mensagem))
    erros += _erros_ids(dados) + _erros_referencias(dados) + _erros_datas(dados)
    return Resultado(erros, _avisos(dados))


def _rel(caminho: Path) -> str:
    """Caminho relativo à raiz quando possível (mensagens curtas no CI)."""
    absoluto = caminho.resolve()
    return absoluto.relative_to(RAIZ).as_posix() if absoluto.is_relative_to(RAIZ) else str(caminho)


def main(argv: list[str] | None = None) -> int:
    parser = _Parser(description="Valida os lotes JSON do acervo.")
    parser.add_argument("arquivos", nargs="*", type=Path, help="lotes (padrão: data/acervo/gemini/*.json)")
    arquivos: list[Path] = parser.parse_args(argv).arquivos

    if not arquivos:
        if not PASTA_LOTES.is_dir():
            _emitir(f"ERRO {_rel(PASTA_LOTES)}: pasta não encontrada")
            return 2
        # Sem glob("*.json"): no Linux ele ignoraria em silêncio um "SEP03.JSON".
        arquivos = sorted(p for p in PASTA_LOTES.iterdir() if p.suffix.lower() == ".json")
        if not arquivos:
            _emitir(f"acervo ok: nenhum lote em {_rel(PASTA_LOTES)}, nada a validar")
            return 0

    try:
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        _emitir(f"ERRO {_rel(SCHEMA)}: schema ilegível: {e}")
        return 2
    validador = jsonschema.Draft202012Validator(schema)

    total_erros = total_avisos = 0
    for arquivo in arquivos:
        resultado = validar_lote(arquivo, validador)
        for rotulo, problemas in (("ERRO", resultado.erros), ("AVISO", resultado.avisos)):
            for p in problemas:
                _emitir(f"{rotulo} {_rel(arquivo)}: {p.campo + ': ' if p.campo else ''}{p.mensagem}")
        total_erros += len(resultado.erros)
        total_avisos += len(resultado.avisos)
    situacao = "acervo com erros" if total_erros else "acervo ok"
    _emitir(f"{situacao}: {len(arquivos)} lote(s), {total_erros} erro(s), {total_avisos} aviso(s)")
    return 1 if total_erros else 0


if __name__ == "__main__":
    # Consoles do Windows (cp1252) não representam todo caractere que pode vir do JSON.
    sys.stdout.reconfigure(errors="backslashreplace")
    sys.exit(main())
